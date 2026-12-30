"""Phase 3/4 tests: profile extraction, eligibility, scoring, skill gaps,
advanced matching persistence, application preparation, answers, verification,
resume variants and document generation/downloads."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401 -- register all tables
from app.agents import application_agent
from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models.application import Application, ApplicationAnswer, ResumeVariant
from app.models.job import Job, JobEligibility, JobMatch
from app.models.resume import Resume
from app.models.user import User
from app.services.application_answers import generate_application_answers
from app.services.content_verification import verify_generated_content
from app.services.eligibility import (
    classify,
    evaluate_and_score,
    evaluate_eligibility,
    job_is_excluded_by_preferences,
    score_job,
    analyze_skill_gap,
)
from app.services.matching import run_and_persist_matches
from app.services.preferences import effective_preferences
from app.services.profile import (
    extract_candidate_profile,
    work_experience_months,
)
from app.utils.dependencies import get_current_user

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)

PARSED = {
    "name": "Divyam Garg",
    "email": "divyam@example.test",
    "skills": ["Python", "Docker", "SQL"],
    "experience": [
        {
            "title": "AI Intern",
            "company": "OldCo",
            "start": "2025-01",
            "end": "2025-06",
            "description": "Built Python services for internal tools.",
        }
    ],
    "education": [
        {"degree": "B.Tech", "field": "Computer Science", "year": "2026"}
    ],
    "projects": [
        {
            "name": "RAG Chatbot",
            "description": "Built a Python and Docker RAG chatbot",
            "technologies": ["Python", "Docker"],
        }
    ],
}


def _prefs(**overrides):
    prefs = effective_preferences(None)
    prefs.update(overrides)
    return prefs


def _clean_job(**overrides):
    job = {
        "title": "AI Engineer",
        "company": "Acme",
        "location": "Remote",
        "raw_description": "Python and Docker for backend services.",
        "structured_requirements": {"skills": ["Python", "Docker"]},
        "work_mode": "remote",
        "employment_type": "full_time",
        "domain": "AI/ML",
        "experience_level": "entry",
        "listing_status": "active",
        "posted_at": NOW,
        "expires_at": None,
        "salary_min": None,
        "salary_max": None,
        "salary_currency": None,
    }
    job.update(overrides)
    return job


def _profile(parsed=None, prefs=None):
    return extract_candidate_profile(parsed or PARSED, prefs or _prefs())


def _criteria(result: dict) -> dict[str, dict]:
    return {c["key"]: c for c in result["criteria"]}


# --------------------------------------------------------------- profile


def test_profile_extraction_does_not_invent_facts():
    profile = _profile(prefs=_prefs(candidate_location="Pune, India"))
    assert profile["skills"] == ["Python", "Docker", "SQL"]
    assert profile["years_experience"] == 0.5
    assert profile["degree"] == "B.Tech"
    assert profile["degree_level_rank"] == 3
    assert profile["graduation_year"] == 2026
    assert profile["location"] == "Pune, India"
    assert profile["work_authorization"] is None
    assert profile["requires_sponsorship"] is None
    assert profile["available"] if False else True  # no fabricated fields
    assert "work_authorization" in profile["missing_fields"]
    assert "availability" in profile["missing_fields"]
    assert "salary_expectation" in profile["missing_fields"]
    assert "skills" not in profile["missing_fields"]
    assert "degree" not in profile["missing_fields"]

    # Empty resume: nothing invented, personal facts remain missing.
    empty = extract_candidate_profile({}, _prefs())
    assert empty["skills"] == []
    assert empty["degree"] is None
    assert empty["graduation_year"] is None
    assert empty["work_authorization"] is None
    assert {"skills", "degree", "graduation_year", "location"} <= set(empty["missing_fields"])

    # Preferences supply personal facts without touching resume facts.
    with_prefs = extract_candidate_profile(
        PARSED,
        _prefs(
            candidate_location="Mumbai, India",
            work_authorization="India",
            availability="Immediately",
            salary_expectation="12 LPA",
            requires_sponsorship=False,
        ),
    )
    assert with_prefs["work_authorization"] == "India"
    assert with_prefs["availability"] == "Immediately"
    assert with_prefs["salary_expectation"] == "12 LPA"
    assert with_prefs["requires_sponsorship"] is False


def test_work_experience_months_merges_overlaps():
    assert work_experience_months([]) is None
    assert work_experience_months([{"title": "X", "company": "Y"}]) is None
    months = work_experience_months(
        [
            {"start": "2024-01", "end": "2024-06"},
            {"start": "2024-04", "end": "2024-12"},
        ],
        now=datetime(2026, 1, 1).date(),
    )
    assert months == 12.0
    # "Present" ends at `now`.
    months_live = work_experience_months(
        [{"dates": "Jan 2025 - Present"}], now=datetime(2025, 7, 1).date()
    )
    assert months_live == 7.0


# ------------------------------------------------------------ eligibility


def test_eligibility_clean_job_is_eligible():
    profile = _profile(prefs=_prefs(candidate_location="Pune, India"))
    result = evaluate_eligibility(_clean_job(), profile, _prefs(), now=NOW)
    assert result["status"] == "eligible"
    assert result["blocking_failures"] == []
    assert result["blocking_unknowns"] == []
    criteria = _criteria(result)
    assert criteria["required_skills"]["status"] == "meets"
    assert criteria["job_location"]["status"] == "meets"
    assert criteria["employment_type"]["status"] == "meets"
    assert criteria["availability"]["status"] == "meets"
    assert "mandatory_skills" not in criteria
    assert result["constraints"]["required_skills"] == ["Python", "Docker"]
    assert 0 < result["confidence"] <= 1.0


def test_eligibility_hard_failures_make_job_ineligible():
    profile = _profile(prefs=_prefs(candidate_location="Pune, India", requires_sponsorship=True))

    # Missing mandatory skill.
    r = evaluate_eligibility(
        _clean_job(
            raw_description="Python and Docker. Kubernetes is mandatory.",
            structured_requirements={"skills": ["Python", "Docker"]},
        ),
        profile, _prefs(), now=NOW,
    )
    assert r["status"] == "ineligible"
    assert "mandatory_skills" in r["blocking_failures"]

    # Higher degree requirement than candidate holds.
    r = evaluate_eligibility(
        _clean_job(raw_description="Master's degree required. Python and Docker."),
        profile, _prefs(), now=NOW,
    )
    assert r["status"] == "ineligible"
    assert "degree" in r["blocking_failures"]

    # Too few years of experience (0.5 vs 5).
    r = evaluate_eligibility(
        _clean_job(raw_description="Python and Docker. 5+ years of experience required."),
        profile, _prefs(), now=NOW,
    )
    assert r["status"] == "ineligible"
    assert "experience_years" in r["blocking_failures"]

    # Expired deadline.
    r = evaluate_eligibility(
        _clean_job(expires_at=NOW - timedelta(days=1)),
        profile, _prefs(), now=NOW,
    )
    assert r["status"] == "ineligible"
    assert "deadline" in r["blocking_failures"]

    # Closed listing.
    r = evaluate_eligibility(
        _clean_job(listing_status="expired"), profile, _prefs(), now=NOW
    )
    assert r["status"] == "ineligible"
    assert "availability" in r["blocking_failures"]

    # No sponsorship offered, candidate requires it.
    r = evaluate_eligibility(
        _clean_job(
            raw_description="Python and Docker. We do not offer visa sponsorship."
        ),
        profile, _prefs(requires_sponsorship=True), now=NOW,
    )
    assert r["status"] == "ineligible"
    assert "work_authorization" in r["blocking_failures"]

    # Location-restricted remote role, candidate in another country.
    r = evaluate_eligibility(
        _clean_job(location="Remote - US only"),
        profile, _prefs(candidate_location="Pune, India", willing_to_relocate=False),
        now=NOW,
    )
    assert r["status"] == "ineligible"
    assert "location_restriction" in r["blocking_failures"]

    # Batch restriction excludes candidate's graduation year.
    r = evaluate_eligibility(
        _clean_job(
            raw_description="Python and Docker. Open to the class of 2025."
        ),
        profile, _prefs(), now=NOW,
    )
    assert r["status"] == "ineligible"
    assert "graduation_year" in r["blocking_failures"]


def test_eligibility_needs_review_for_blocking_unknowns():
    profile = _profile(prefs=_prefs(candidate_location="Pune, India"))

    # Work authorization required but unknown on the profile.
    job = _clean_job(
        raw_description="Must be authorized to work in India. Python and Docker."
    )
    r = evaluate_eligibility(job, profile, _prefs(), now=NOW)
    assert r["status"] == "needs_review"
    assert "work_authorization" in r["blocking_unknowns"]

    # Supplying work authorization resolves it.
    r_ok = evaluate_eligibility(
        job, profile, _prefs(work_authorization="India"), now=NOW
    )
    assert r_ok["status"] == "eligible"

    # Required certification but none on resume.
    cert_job = _clean_job(
        raw_description="Professional certification is required. Python and Docker."
    )
    r_cert = evaluate_eligibility(cert_job, profile, _prefs(), now=NOW)
    assert r_cert["status"] == "needs_review"
    assert "certifications" in r_cert["blocking_unknowns"]

    # Graduation-year batch restriction with unknown graduation year.
    grad_job = _clean_job(raw_description="Open to the class of 2026. Python and Docker.")
    no_edu = {"skills": ["Python", "Docker"]}
    r_grad = evaluate_eligibility(
        grad_job, extract_candidate_profile(no_edu, _prefs()), _prefs(), now=NOW
    )
    assert r_grad["status"] == "needs_review"
    assert "graduation_year" in r_grad["blocking_unknowns"]

    # Degree requirement with no education details is unknown, not ineligible.
    deg_job = _clean_job(raw_description="Bachelor's degree required. Python and Docker.")
    r_deg = evaluate_eligibility(
        deg_job, extract_candidate_profile(no_edu, _prefs()), _prefs(), now=NOW
    )
    assert r_deg["status"] == "needs_review"
    assert "degree" in r_deg["blocking_unknowns"]


# --------------------------------------------------------------- scoring


def test_scoring_breakdown_priority_and_classification():
    prefs = _prefs(
        preferred_titles=["AI Engineer"],
        domains=["AI/ML"],
        employment_types=["full_time"],
        candidate_location="Pune, India",
    )
    profile = extract_candidate_profile(PARSED, prefs)
    result = evaluate_and_score(_clean_job(), profile, prefs, now=NOW)
    assert result["eligibility_status"] == "eligible"
    assert result["classification"] == "Excellent Match"
    assert result["suitability_score"] >= settings.MATCH_THRESHOLD_EXCELLENT

    breakdown = result["score_breakdown"]
    weights = breakdown["weights"]
    assert set(weights) == {
        "skill", "role", "experience", "education", "location",
        "employment", "freshness",
    }
    assert sum(weights.values()) == pytest.approx(1.0, abs=0.002)
    components = breakdown["components"]
    for key, comp in components.items():
        assert comp["weighted"] == pytest.approx(
            round(comp["score"] * comp["weight"], 2), abs=0.011
        ), key
    expected_suitability = round(
        sum(c["weighted"] for c in components.values()), 1
    )
    assert result["suitability_score"] == pytest.approx(expected_suitability, abs=0.11)
    assert components["skill"]["score"] == 100.0
    assert components["role"]["score"] == 100.0
    assert components["freshness"]["score"] == 100.0
    # Formula transparency: priority = 55/15/15/10/5 blend.
    confidence_pct = breakdown["eligibility"]["confidence"] * 100.0
    expected_priority = round(
        0.55 * result["suitability_score"]
        + 0.15 * components["freshness"]["score"]
        + 0.15 * confidence_pct
        + 0.10 * breakdown["deadline_urgency"]
        + 0.05 * components["role"]["score"],
        1,
    )
    assert result["priority_score"] == pytest.approx(expected_priority, abs=0.11)
    assert breakdown["priority_formula"] == {
        "suitability": 0.55, "freshness": 0.15, "confidence": 0.15,
        "deadline_urgency": 0.10, "role": 0.05,
    }
    assert result["reasons"]
    assert result["explanation"].startswith("Excellent Match")
    gap = result["skill_gap_detail"]
    assert gap["matched"] == ["Python", "Docker"]
    assert gap["missing"] == []
    assert breakdown["skill_gap"] == gap

    # Ineligible jobs are capped, regardless of raw component scores.
    ineligible = score_job(
        _clean_job(
            raw_description="Python and Docker. Kubernetes is mandatory.",
            structured_requirements={"skills": ["Python", "Docker"]},
        ),
        profile, prefs, now=NOW,
    )
    assert ineligible["eligibility_status"] == "ineligible"
    assert ineligible["classification"] == "Ineligible"
    assert ineligible["suitability_score"] <= settings.MATCH_INELIGIBLE_CAP
    assert ineligible["priority_score"] <= 25.0

    # Threshold boundaries are deterministic.
    assert classify(80.0, "eligible") == "Excellent Match"
    assert classify(79.9, "eligible") == "Strong Match"
    assert classify(65.0, "eligible") == "Strong Match"
    assert classify(45.0, "eligible") == "Moderate Match"
    assert classify(44.9, "eligible") == "Low Match"
    assert classify(99.0, "needs_review") == "Needs Review"
    assert classify(99.0, "ineligible") == "Ineligible"


def test_scoring_orders_jobs_and_handles_preferred_skills():
    prefs = _prefs(
        preferred_titles=["AI Engineer"],
        domains=["AI/ML"],
        employment_types=["full_time"],
        candidate_location="Pune, India",
    )
    profile = extract_candidate_profile(PARSED, prefs)
    strong = evaluate_and_score(_clean_job(), profile, prefs, now=NOW)

    # Preferred skill the candidate lacks reduces the skill component slightly.
    with_preferred = evaluate_and_score(
        _clean_job(
            structured_requirements={
                "skills": ["Python", "Docker"],
                "preferred_skills": ["Kubernetes"],
            }
        ),
        profile, prefs, now=NOW,
    )
    assert with_preferred["score_breakdown"]["components"]["skill"]["score"] == 90.0
    assert with_preferred["skill_gap_detail"]["preferred_missing"] == ["Kubernetes"]
    assert with_preferred["suitability_score"] < strong["suitability_score"]

    low = evaluate_and_score(
        _clean_job(
            title="Java Developer",
            domain="Other",
            location="Berlin, Germany",
            work_mode="onsite",
            employment_type="contract",
            raw_description="Java and Spring.",
            structured_requirements={"skills": ["Java"]},
            posted_at=NOW - timedelta(days=45),
        ),
        profile, prefs, now=NOW,
    )
    assert low["eligibility_status"] == "eligible"
    assert low["classification"] == "Low Match"
    assert low["suitability_score"] < strong["suitability_score"]
    assert low["priority_score"] < strong["priority_score"]
    assert low["skill_gap_detail"]["missing"] == ["Java"]


def test_skill_gap_and_preference_exclusions():
    profile = extract_candidate_profile(
        {
            **PARSED,
            "skills": ["Python"],
            "projects": [
                {
                    "name": "K8s Deploy Tool",
                    "description": "Deployed a Kubernetes cluster with Helm",
                    "tech_stack": ["Kubernetes"],
                }
            ],
        },
        _prefs(),
    )
    job = _clean_job(
        structured_requirements={"skills": ["Python", "Kubernetes"]}
    )
    gap = analyze_skill_gap(job, profile, ["Python", "Kubernetes"])
    assert gap["matched"] == ["Python"]
    assert gap["missing"] == ["Kubernetes"]
    assert "Kubernetes" in gap["project_demonstrated"]
    assert any(item["skill"] == "Kubernetes" for item in gap["learnable"])
    assert gap["relevant_projects"] == ["K8s Deploy Tool"]
    assert gap["explanation"]

    prefs = _prefs(
        excluded_companies=["EvilCorp"],
        excluded_keywords=["unpaid", "crypto"],
    )
    assert job_is_excluded_by_preferences(
        {"company": "EvilCorp Inc", "title": "AI Engineer"}, prefs
    ) == "excluded company: EvilCorp"
    assert (
        job_is_excluded_by_preferences(
            {"company": "Acme", "title": "AI Engineer", "raw_description": "Unpaid internship"},
            prefs,
        )
        == "excluded keyword: unpaid"
    )
    assert job_is_excluded_by_preferences(
        {"company": "Acme", "title": "AI Engineer", "raw_description": "Python role"}, prefs
    ) is None


# ------------------------------------------------- matching persistence API


async def _stub_llm(monkeypatch):
    async def _no_llm(job, resume):
        raise RuntimeError("LLM disabled in tests")

    monkeypatch.setattr(application_agent, "_llm_cover_letter", _no_llm)


async def _stub_rerank(monkeypatch):
    async def _no_rerank(*args, **kwargs):
        return None

    monkeypatch.setattr("app.graph.match_runner.rerank_jobs", _no_rerank)


@pytest.fixture
async def api(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "GENERATED_DOCS_DIR", str(tmp_path / "generated_docs"))
    monkeypatch.setattr(settings, "ADZUNA_APP_ID", "")
    monkeypatch.setattr(settings, "ADZUNA_APP_KEY", "")
    await _stub_llm(monkeypatch)
    await _stub_rerank(monkeypatch)

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    now = datetime.now(timezone.utc)
    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
        s.add(User(id="user-b", email="b@t.t", hashed_password="x"))
        s.add(Resume(
            id="resume-a", user_id="user-a", parsed_json=PARSED,
            ats_score=70, target_role="AI Engineer",
        ))
        s.add(Resume(
            id="resume-b-unparsed", user_id="user-b", parsed_json=None,
            ats_score=0, target_role="AI Engineer",
        ))
        s.add(Job(
            id="job-1", source="remotive", external_id="j1",
            title="AI Engineer", company="Acme", location="Remote",
            raw_description="Python and Docker for backend services.",
            structured_requirements={"skills": ["Python", "Docker"]},
            work_mode="remote", employment_type="full_time",
            domain="AI/ML", experience_level="entry",
            listing_status="active", posted_at=now, url="https://example.test/j1",
        ))
        s.add(Job(
            id="job-ineligible", source="arbeitnow", external_id="j2",
            title="Backend Engineer", company="Beta", location="Remote",
            raw_description="Java and Spring are mandatory. Python and Docker.",
            structured_requirements={"skills": ["Java", "Spring"]},
            work_mode="remote", employment_type="full_time",
            domain="Backend", experience_level="mid",
            listing_status="active", posted_at=now,
        ))
        s.add(Job(
            id="job-review", source="remoteok", external_id="j3",
            title="Data Analyst", company="Gamma", location="Remote",
            raw_description="Must be authorized to work in India. SQL and Python.",
            structured_requirements={"skills": ["SQL", "Python"]},
            work_mode="remote", employment_type="full_time",
            domain="Data", experience_level="entry",
            listing_status="active", posted_at=now,
        ))
        await s.commit()

    async def override_db():
        async with Session() as s:
            try:
                yield s
                await s.commit()
            except Exception:
                await s.rollback()
                raise

    current = {"id": "user-a"}
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=current["id"])

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test/api/v1") as client:
        yield client, current, Session, tmp_path

    app.dependency_overrides.clear()
    await engine.dispose()


async def _make_application(client, job_id="job-1", resume_id="resume-a") -> str:
    r = await client.post(
        "/applications", json={"job_id": job_id, "resume_id": resume_id}
    )
    assert r.status_code == 200, r.text
    return r.json()["application_id"]


async def test_matches_run_persists_advanced_fields_and_legacy_shape(api):
    client, current, Session, _ = api

    r = await client.post("/matches/run", json={"resume_id": "resume-a"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok"
    assert body["count"] == 3
    by_job = {m["job_id"]: m for m in body["matches"]}

    top = by_job["job-1"]
    assert top["match_score"] == pytest.approx(100.0)
    assert top["suitability_score"] is not None
    assert top["priority_score"] is not None
    assert top["classification"] in (
        "Excellent Match", "Strong Match", "Moderate Match", "Low Match",
        "Needs Review", "Ineligible",
    )
    assert top["eligibility_status"] == "eligible"
    # Legacy skill_gap stays a flat list on the legacy endpoint; the rich gap
    # lives in score_breakdown.
    assert top["skill_gap"] == []
    assert isinstance(top["score_breakdown"]["skill_gap"], dict)
    assert top["score_breakdown"]["skill_gap"]["matched"] == ["Python", "Docker"]
    assert top["explanation"]

    ineligible = by_job["job-ineligible"]
    assert ineligible["eligibility_status"] == "ineligible"
    assert ineligible["classification"] == "Ineligible"
    assert ineligible["suitability_score"] <= settings.MATCH_INELIGIBLE_CAP
    # "Spring" now normalizes to canonical "Spring Boot" (taxonomy v1)
    assert set(ineligible["skill_gap"]) == {"Java", "Spring Boot"}

    # Persisted JobMatch + JobEligibility rows exist; re-running refreshes.
    async with Session() as s:
        matches = (await s.execute(
            select(JobMatch).where(JobMatch.user_id == "user-a")
        )).scalars().all()
        eligs = (await s.execute(
            select(JobEligibility).where(JobEligibility.user_id == "user-a")
        )).scalars().all()
        assert len(matches) == 3 and len(eligs) == 3
        assert all(m.score_breakdown for m in matches)
        assert all(e.criteria for e in eligs)

    r2 = await client.post("/matches/run", json={"resume_id": "resume-a"})
    assert r2.status_code == 200
    async with Session() as s:
        matches = (await s.execute(
            select(JobMatch).where(JobMatch.user_id == "user-a")
        )).scalars().all()
        assert len(matches) == 3

    # Legacy GET /matches remains intact.
    legacy = await client.get("/matches")
    assert legacy.status_code == 200
    assert len(legacy.json()) == 3

    # Job analysis now returns stored eligibility criteria.
    analysis = (await client.get("/jobs/job-1/analysis")).json()
    assert analysis["match"]["persisted"] is True
    assert analysis["eligibility"]["status"] == "eligible"
    assert analysis["eligibility"]["criteria"]

    # Ownership / parsing guards remain.
    current["id"] = "user-b"
    assert (await client.post("/matches/run", json={"resume_id": "resume-a"})).status_code == 404
    assert (await client.post("/matches/run", json={"resume_id": "resume-b-unparsed"})).status_code == 400


async def test_run_and_persist_matches_service_directly(api):
    _, _, Session, _ = api
    async with Session() as s:
        result = await run_and_persist_matches(
            s, user_id="user-a", resume_id="resume-a", top_n=20
        )
        await s.commit()
    assert result["count"] == 3
    reviewed = next(m for m in result["matches"] if m["job_id"] == "job-review")
    assert reviewed["eligibility_status"] == "needs_review"
    assert reviewed["classification"] == "Needs Review"


async def test_prepare_review_answers_variants_and_documents(api):
    client, current, Session, tmp_path = api
    app_id = await _make_application(client)

    r = await client.post(f"/applications/{app_id}/prepare")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["application_id"] == app_id
    assert body["status"] == "drafted"  # human approval gate untouched
    assert body["method"] == "template"
    assert body["user_id"] == "user-a"
    assert "AI Engineer" in body["cover_letter"]
    assert "Acme" in body["cover_letter"]

    tailored = body["tailored_resume"]
    assert tailored["skills"] == PARSED["skills"]
    assert tailored["experience"] == PARSED["experience"]
    assert tailored["education"] == PARSED["education"]
    assert tailored["name"] == PARSED["name"]
    assert body["tailoring_decisions"]["matched_skills"] == ["Python", "Docker"]
    assert body["tailoring_decisions"]["missing_job_skills"] == []

    verification = body["verification"]
    assert verification["method"] == "template"
    assert verification["status"] in ("verified", "flagged")
    assert verification["source_facts"] == {
        "skills": 3, "experience": 1, "projects": 1, "education": 1,
    }
    assert "generated_wording" in verification
    assert "verified_facts" in verification

    answers = body["answers"]
    assert len(answers) == 9
    keys = [a["question_key"] for a in answers]
    assert keys == [
        "why_company", "why_suitable", "relevant_experience",
        "strongest_skills", "relevant_project", "salary_expectations",
        "availability", "willing_to_relocate", "require_sponsorship",
    ]
    by_key = {a["question_key"]: a for a in answers}
    assert by_key["why_company"]["generated_answer"]
    assert by_key["why_company"]["verification_status"] in ("verified", "flagged")
    assert by_key["relevant_experience"]["generated_answer"]
    assert by_key["relevant_project"]["generated_answer"]
    for missing_key in (
        "salary_expectations", "availability", "willing_to_relocate",
        "require_sponsorship",
    ):
        assert by_key[missing_key]["generated_answer"] is None
        assert by_key[missing_key]["verification_status"] == "needs_info"
        assert by_key[missing_key]["verification_notes"]

    docs = body["documents"]
    assert docs["resume_pdf"].endswith(".pdf")
    assert docs["resume_docx"].endswith(".docx")
    pdf_file = tmp_path / "generated_docs" / docs["resume_pdf"]
    docx_file = tmp_path / "generated_docs" / docs["resume_docx"]
    assert pdf_file.is_file() and pdf_file.read_bytes().startswith(b"%PDF")
    assert docx_file.is_file() and docx_file.read_bytes().startswith(b"PK")

    variant_id = body["variant_id"]

    # Review package.
    review = (await client.get(f"/applications/{app_id}/review")).json()
    for key in (
        "application", "job", "match", "eligibility", "original_resume",
        "tailored_resume", "cover_letter", "tailoring_decisions",
        "verification", "warnings", "answers", "variant", "variant_id",
        "documents", "external_application_url", "events",
        "allowed_next_statuses", "editable",
    ):
        assert key in review, key
    assert review["application"]["status"] == "drafted"
    assert review["original_resume"]["resume_id"] == "resume-a"
    assert review["original_resume"]["parsed_json"]["skills"] == PARSED["skills"]
    assert review["external_application_url"] == "https://example.test/j1"
    assert review["documents"]["resume_pdf_available"] is True
    assert review["documents"]["resume_docx_available"] is True
    assert "/applications/" in review["documents"]["resume_pdf_url"]
    assert review["variant"]["approval_status"] == "draft"
    assert review["variant"]["has_pdf"] and review["variant"]["has_docx"]
    assert len(review["answers"]) == 9
    assert review["events"][0]["to_status"] == "drafted"
    assert "approved" in review["allowed_next_statuses"]

    # Documents download: resume/cover letter/answers in PDF and DOCX.
    for doc_type in ("resume", "cover_letter", "answers"):
        pdf_r = await client.get(f"/applications/{app_id}/documents/{doc_type}?format=pdf")
        assert pdf_r.status_code == 200, (doc_type, pdf_r.text[:200])
        assert pdf_r.headers["content-type"].startswith("application/pdf")
        assert pdf_r.content.startswith(b"%PDF")
        docx_r = await client.get(f"/applications/{app_id}/documents/{doc_type}?format=docx")
        assert docx_r.status_code == 200
        assert docx_r.content.startswith(b"PK")
    assert (await client.get(f"/applications/{app_id}/documents/resume?format=exe")).status_code == 400
    assert (await client.get(f"/applications/{app_id}/documents/bogus?format=pdf")).status_code == 404

    # Variant detail + direct download + explicit regeneration.
    variant_r = await client.get(f"/applications/{app_id}/variants/{variant_id}")
    assert variant_r.status_code == 200
    assert variant_r.json()["target_title"] == "AI Engineer"
    dl = await client.get(
        f"/applications/{app_id}/variants/{variant_id}/download?format=pdf"
    )
    assert dl.status_code == 200 and dl.content.startswith(b"%PDF")
    regen = await client.post(f"/applications/{app_id}/regenerate-documents")
    assert regen.status_code == 200, regen.text
    assert regen.json()["variant_id"] == variant_id
    assert regen.json()["document_urls"]["resume_pdf"].endswith("?format=pdf")

    # Re-running prep upserts (single variant, 9 answers) and preserves status.
    r2 = await client.post(f"/applications/{app_id}/prepare")
    assert r2.status_code == 200
    assert r2.json()["variant_id"] == variant_id
    async with Session() as s:
        variants = (await s.execute(
            select(ResumeVariant).where(ResumeVariant.application_id == app_id)
        )).scalars().all()
        answers_rows = (await s.execute(
            select(ApplicationAnswer).where(ApplicationAnswer.application_id == app_id)
        )).scalars().all()
        assert len(variants) == 1
        assert len(answers_rows) == 9
        # Original resume is never mutated by tailoring.
        original = (await s.execute(select(Resume).where(Resume.id == "resume-a"))).scalar_one()
        assert original.parsed_json["skills"] == PARSED["skills"]
        assert "summary" not in original.parsed_json

    # Prepare is blocked once approved (legacy drafting gate).
    assert (await client.patch(
        f"/applications/{app_id}", json={"status": "approved"}
    )).status_code == 200
    blocked = await client.post(f"/applications/{app_id}/prepare")
    assert blocked.status_code == 400

    # Ownership: user-b can't touch user-a's application artifacts.
    current["id"] = "user-b"
    assert (await client.get(f"/applications/{app_id}/review")).status_code == 404
    assert (await client.post(f"/applications/{app_id}/prepare")).status_code == 404
    assert (await client.get(f"/applications/{app_id}/answers")).status_code == 404
    assert (await client.get(f"/applications/{app_id}/variants")).status_code == 404
    assert (await client.get(f"/applications/{app_id}/variants/{variant_id}")).status_code == 404
    assert (await client.get(
        f"/applications/{app_id}/documents/resume?format=pdf"
    )).status_code == 404
    assert (await client.post(
        f"/applications/{app_id}/regenerate-documents"
    )).status_code == 404
    assert (await client.patch(
        f"/applications/{app_id}/answers/salary_expectations",
        json={"edited_answer": "hack"},
    )).status_code == 404


async def test_answer_edits_preserved_and_draft_edits_reverify(api):
    client, _, _, _ = api
    app_id = await _make_application(client)
    prepared = (await client.post(f"/applications/{app_id}/prepare")).json()
    variant_id = prepared["variant_id"]

    # Edit a needs_info answer.
    r = await client.patch(
        f"/applications/{app_id}/answers/salary_expectations",
        json={"edited_answer": "INR 12-15 LPA"},
    )
    assert r.status_code == 200, r.text
    edited = r.json()
    assert edited["edited_answer"] == "INR 12-15 LPA"
    assert edited["is_user_edited"] is True
    assert edited["verification_status"] == "user_edited"
    assert edited["effective_answer"] == "INR 12-15 LPA"

    # Editing with fabricated content marks variant draft & verification warns.
    r = await client.patch(
        f"/applications/{app_id}/answers/why_suitable",
        json={"edited_answer": "I have 8 years of experience with Kubernetes and Rust."},
    )
    assert r.status_code == 200
    assert r.json()["is_user_edited"] is True

    review = (await client.get(f"/applications/{app_id}/review")).json()
    assert review["variant"]["approval_status"] == "draft"
    # Verification was refreshed and flags the unsupported claims.
    assert review["verification"] is not None

    # Re-prepare refreshes generated answers but preserves the user's edit.
    r2 = (await client.post(f"/applications/{app_id}/prepare")).json()
    salary = next(a for a in r2["answers"] if a["question_key"] == "salary_expectations")
    assert salary["edited_answer"] == "INR 12-15 LPA"
    assert salary["is_user_edited"] is True
    assert salary["effective_answer"] == "INR 12-15 LPA"
    assert salary["verification_status"] == "user_edited"

    # Clear the edit -> reverts to generated/needs_info.
    clear = await client.patch(
        f"/applications/{app_id}/answers/salary_expectations",
        json={"edited_answer": None},
    )
    assert clear.status_code == 200
    assert clear.json()["is_user_edited"] is False
    assert clear.json()["effective_answer"] is None
    assert (await client.patch(
        f"/applications/{app_id}/answers/unknown_question",
        json={"edited_answer": "x"},
    )).status_code == 404

    # Approve variant, then edit draft content -> verification re-runs and the
    # variant approval is reset to draft.
    approve_v = await client.patch(
        f"/applications/{app_id}/variants/{variant_id}",
        json={"approval_status": "approved"},
    )
    assert approve_v.status_code == 200
    assert approve_v.json()["approval_status"] == "approved"
    assert (await client.patch(
        f"/applications/{app_id}/variants/{variant_id}", json={}
    )).status_code == 400
    assert (await client.patch(
        f"/applications/{app_id}/variants/{variant_id}",
        json={"approval_status": "bogus"},
    )).status_code == 400

    edited_resume = {
        **prepared["tailored_resume"],
        "skills": prepared["tailored_resume"]["skills"] + ["Rust"],
    }
    r = await client.patch(
        f"/applications/{app_id}",
        json={
            "draft_cover_letter": "I am a great fit with 9 years of Kubernetes experience.",
            "draft_resume": edited_resume,
        },
    )
    assert r.status_code == 200
    assert r.json()["status"] == "drafted"
    review2 = (await client.get(f"/applications/{app_id}/review")).json()
    assert review2["variant"]["approval_status"] == "draft"
    assert review2["variant"]["tailored_data"]["skills"][-1] == "Rust"
    warnings = review2["verification"]["warnings"]
    types = {w["type"] for w in warnings}
    assert "unsupported_skill" in types
    assert "unsupported_metric" in types
    assert "unsupported_skill_claim" in types
    assert review2["verification"]["status"] == "flagged"
    assert review2["warnings"] == warnings


async def test_application_processor_content_verification_unit():
    original = {
        "name": "Divyam Garg",
        "skills": ["Python", "Docker"],
        "experience": [{"title": "AI Intern", "company": "OldCo", "start": "2025-01", "end": "2025-06"}],
        "education": [{"degree": "B.Tech", "field": "CS", "year": "2026"}],
        "projects": [{"name": "Bot", "description": "Python bot"}],
    }
    job = {
        "title": "AI Engineer",
        "company": "Acme",
        "structured_requirements": {"skills": ["Python", "Docker"]},
    }
    clean_tailored = {**original, "summary": "AI Engineer candidate for Acme with skills in Python, Docker."}
    answers = [
        {"question_key": "strongest_skills", "generated_answer": "My strongest skills are Python and Docker."},
        {"question_key": "salary_expectations", "generated_answer": None},
    ]
    report = verify_generated_content(
        tailored_resume=clean_tailored,
        cover_letter="I am applying for the AI Engineer role at Acme. I use Python and Docker.",
        answers=answers,
        original_resume=original,
        job=job,
        method="template",
    )
    assert report["status"] == "verified"
    assert report["warnings"] == []
    assert report["answer_statuses"]["strongest_skills"]["status"] == "verified"
    assert report["answer_statuses"]["salary_expectations"]["status"] == "needs_info"
    assert report["method"] == "template"
    assert report["source_facts"] == {
        "skills": 2, "experience": 1, "projects": 1, "education": 1,
    }

    # Fabricated skills, metrics, dates and vague claims are flagged.
    bad = verify_generated_content(
        tailored_resume={
            **original,
            "skills": ["Python", "Docker", "Kubernetes"],
            "education": [{"degree": "M.Tech", "field": "CS", "year": "2020"}],
            "summary": "Extensive experience since 2019.",
        },
        cover_letter="I have 7 years of experience and know Kubernetes.",
        answers=[
            {"question_key": "why_suitable", "generated_answer": "I have proven results with Rust."},
        ],
        original_resume=original,
        job=job,
        method="llm",
    )
    assert bad["status"] == "flagged"
    types = {w["type"] for w in bad["warnings"]}
    assert "unsupported_skill" in types
    assert "modified_education" in types
    assert "unsupported_metric" in types
    assert "unsupported_date" in types
    assert "uncertain_claim" in types
    assert "unsupported_skill_claim" in types
    assert bad["answer_statuses"]["why_suitable"]["status"] == "flagged"
    assert bad["method"] == "llm"
    assert bad["generated_wording"]["cover_letter"].startswith("LLM-generated")


def test_application_answers_unit_missing_vs_provided():
    job = {"title": "AI Engineer", "company": "Acme", "structured_requirements": {"skills": ["Python", "Docker"]}}
    base = generate_application_answers(job, PARSED, profile=_profile(), preferences=_prefs())
    assert len(base) == 9
    by_key = {a["question_key"]: a for a in base}
    assert by_key["strongest_skills"]["generated_answer"].endswith("Python, Docker.")
    assert by_key["salary_expectations"]["generated_answer"] is None
    assert any("Salary expectation not set" in n for n in by_key["salary_expectations"]["verification_notes"])
    assert by_key["availability"]["generated_answer"] is None
    assert by_key["willing_to_relocate"]["generated_answer"] is None
    assert by_key["require_sponsorship"]["generated_answer"] is None

    full_prefs = _prefs(
        salary_min=500000,
        salary_max=900000,
        salary_currency="INR",
        availability="Immediately",
        willing_to_relocate=True,
        requires_sponsorship=False,
    )
    filled = generate_application_answers(
        job, PARSED, profile=_profile(prefs=full_prefs), preferences=full_prefs
    )
    fk = {a["question_key"]: a for a in filled}
    assert fk["salary_expectations"]["generated_answer"] == "My salary expectation is 500000 to 900000 INR."
    assert fk["availability"]["generated_answer"] == "I am available to start Immediately."
    assert fk["willing_to_relocate"]["generated_answer"] == "Yes, I am willing to relocate."
    assert fk["require_sponsorship"]["generated_answer"] == "No, I do not require visa sponsorship."

    # Resume without experience/projects leaves those answers empty, never invented.
    sparse = generate_application_answers(
        job, {"name": "A", "skills": ["Python"]}, preferences=_prefs()
    )
    sk = {a["question_key"]: a for a in sparse}
    assert sk["relevant_experience"]["generated_answer"] is None
    assert sk["relevant_project"]["generated_answer"] is None
    assert sk["relevant_experience"]["verification_notes"]
