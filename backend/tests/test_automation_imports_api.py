"""API tests for imports, jobs discovery views, preferences, profile, sources, notifications."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.api.discovery as discovery_api
import app.models  # noqa: F401 -- register all tables
from app.database import Base, get_db
from app.main import app
from app.models.job import (
    DiscoveryRun,
    Job,
    JobEligibility,
    JobMatch,
    Notification,
    UserJobState,
)
from app.models.resume import Resume
from app.models.user import User
from app.services.discovery import NoParsedResumeError
from app.utils.dependencies import get_current_user

PARSED = {
    "name": "Divyam Garg",
    "email": "divyam@example.test",
    "skills": ["Python", "Docker", "SQL"],
    "experience": [
        {"title": "AI Intern", "company": "OldCo", "start": "2025-01", "end": "2025-06"}
    ],
    "education": [{"degree": "B.Tech", "field": "Computer Science", "year": "2026"}],
}


@pytest.fixture
async def api(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "ADZUNA_APP_ID", "")
    monkeypatch.setattr(settings, "ADZUNA_APP_KEY", "")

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
            id="job-excellent", source="remotive", external_id="j1",
            title="AI Engineer", company="Acme", location="Remote",
            raw_description="Python and Docker", work_mode="remote",
            employment_type="full_time", domain="AI/ML", experience_level="entry",
            listing_status="active", created_at=now,
            structured_requirements={"skills": ["Python", "Docker"]},
        ))
        s.add(Job(
            id="job-moderate", source="arbeitnow", external_id="j2",
            title="Data Analyst", company="Beta", location="Pune, India",
            raw_description="SQL and Python", work_mode="onsite",
            employment_type="full_time", domain="Data", experience_level="entry",
            listing_status="active", created_at=now,
            structured_requirements={"skills": ["SQL", "Python"]},
        ))
        s.add(Job(
            id="job-low", source="remoteok", external_id="j3",
            title="Java Developer", company="Gamma", location="Remote",
            raw_description="Java Spring", work_mode="remote",
            employment_type="full_time", domain="Other", experience_level="mid",
            listing_status="active", created_at=now,
            structured_requirements={"skills": ["Java"]},
        ))
        s.add(JobMatch(
            user_id="user-a", job_id="job-excellent",
            match_score=100.0, suitability_score=88.0, priority_score=90.0,
            classification="Excellent Match", eligibility_status="eligible",
            match_reasons={"matched": ["Python", "Docker"], "total_required": 2},
            skill_gap={"missing": []},
            score_breakdown={"summary": "Excellent fit", "reasons": ["Great match"],
                             "skill_gap": {"missing": [], "matched": ["Python", "Docker"]}},
            evaluated_at=now,
        ))
        s.add(JobMatch(
            user_id="user-a", job_id="job-moderate",
            match_score=100.0, suitability_score=60.0, priority_score=55.0,
            classification="Moderate Match", eligibility_status="eligible",
            match_reasons={"matched": ["SQL", "Python"], "total_required": 2},
            skill_gap={"missing": []},
            score_breakdown={"summary": "Moderate fit", "reasons": ["Transferable skills"],
                             "skill_gap": {"missing": [], "matched": ["SQL", "Python"]}},
            evaluated_at=now,
        ))
        s.add(JobMatch(
            user_id="user-a", job_id="job-low",
            match_score=0.0, suitability_score=20.0, priority_score=20.0,
            classification="Ineligible", eligibility_status="ineligible",
            match_reasons={"matched": [], "total_required": 1},
            skill_gap={"missing": ["Java"]},
            score_breakdown={"summary": "Ineligible", "reasons": ["Missing Java"],
                             "skill_gap": {"missing": ["Java"], "matched": []}},
            evaluated_at=now,
        ))
        s.add(UserJobState(
            user_id="user-a", job_id="job-low", is_saved=True, is_excluded=False,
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
        yield client, current, Session

    app.dependency_overrides.clear()
    await engine.dispose()


# -------------------------------------------------------------------- imports

async def test_manual_import_derives_title_and_dedups(api):
    client, _, _ = api
    r = await client.post("/jobs/import", json={
        "source": "linkedin",
        "url": "https://www.linkedin.com/jobs/view/senior-ml-engineer-123456?trk=x",
        "company": "Acme",
        "location": "Remote",
        "description": "Python and Docker",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "inserted"
    assert body["source"] == "linkedin"
    assert "Senior" in body["title"] and "Engineer" in body["title"]
    assert body["external_id"].startswith("manual-")
    assert body["dedup_reason"] is None

    # Exact re-import updates the same row.
    r2 = await client.post("/jobs/import", json={
        "source": "linkedin",
        "url": "https://www.linkedin.com/jobs/view/senior-ml-engineer-123456?trk=x",
        "title": "Senior ML Engineer",
        "company": "Acme",
        "description": "Python, Docker and ML",
    })
    assert r2.status_code == 200
    assert r2.json()["status"] == "updated"
    assert r2.json()["job_id"] == body["job_id"]

    # Same URL via another import source is deduplicated by canonical URL.
    r3 = await client.post("/jobs/import", json={
        "source": "manual",
        "title": "Senior ML Engineer",
        "company": "Acme",
        "url": "https://www.linkedin.com/jobs/view/senior-ml-engineer-123456?utm_source=x",
        "description": "Python, Docker and ML",
    })
    assert r3.status_code == 200
    assert r3.json()["status"] == "duplicate"
    assert r3.json()["dedup_reason"] == "canonical_url"
    assert r3.json()["job_id"] == body["job_id"]


async def test_manual_import_validation_and_source_allowlist(api):
    client, _, _ = api
    # Missing title and unreadable URL.
    r = await client.post("/jobs/import", json={"company": "Acme"})
    assert r.status_code == 400
    # Fetchable job boards are not import sources.
    r = await client.post("/jobs/import", json={
        "source": "remotive", "title": "ML Engineer"
    })
    assert r.status_code == 400
    assert "Unsupported import source" in r.json()["detail"]
    # Unsupported platform names are allowed as manual import channels.
    r = await client.post("/jobs/import", json={
        "source": "naukri", "title": "Data Scientist", "company": "Acme",
        "description": "Python SQL",
    })
    assert r.status_code == 200
    assert r.json()["source"] == "naukri"


async def test_bulk_csv_and_email_imports(api):
    client, _, _ = api
    bulk = await client.post("/jobs/import/bulk", json={"jobs": [
        {"title": "ML Engineer", "company": "Acme", "url": "https://e.test/1",
         "description": "Python"},
        {"title": "Data Engineer", "company": "Beta", "url": "https://e.test/2",
         "description": "SQL"},
        {"company": "NoTitle"},
    ]})
    assert bulk.status_code == 200, bulk.text
    b = bulk.json()
    assert b["total"] == 3 and b["processed"] == 3
    assert b["inserted"] == 2 and b["rejected"] == 1
    assert b["errors"][0]["index"] == 2

    too_many = await client.post("/jobs/import/bulk", json={"jobs": [{}] * 501})
    assert too_many.status_code == 400

    csv_data = (
        "title,company,location,description,url\n"
        "Backend Engineer,Acme,Remote,Python and FastAPI,https://e.test/be\n"
        ",BrokenCo,,,\n"
    ).encode()
    r = await client.post(
        "/jobs/import/csv",
        files={"file": ("jobs.csv", csv_data, "text/csv")},
    )
    assert r.status_code == 200, r.text
    summary = r.json()
    assert summary["total"] == 2 and summary["inserted"] == 1 and summary["rejected"] == 1

    empty_csv = await client.post(
        "/jobs/import/csv", files={"file": ("jobs.csv", b"", "text/csv")}
    )
    assert empty_csv.status_code == 400

    html_email = """<html><body>
    <h2>Your job alert</h2>
    <a href="https://jobs.example.test/ml-engineer-42">Machine Learning Engineer</a>
    Company: Acme Labs
    Location: Remote
    We need Python, Docker and ML experience.
    </body></html>"""
    r = await client.post("/jobs/import/email", json={"text": html_email})
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["parsed"] == 1 and e["inserted"] == 1
    assert e["results"][0]["source"] == "email"
    assert e["results"][0]["title"] == "Machine Learning Engineer"
    assert e["results"][0]["company"] == "Acme Labs"

    r = await client.post(
        "/jobs/import/email/file?max_jobs=1",
        files={"file": ("alert.eml", html_email.encode(), "message/rfc822")},
    )
    assert r.status_code == 200
    assert r.json()["parsed"] == 1

    empty_email = await client.post("/jobs/import/email", json={"text": "   "})
    assert empty_email.status_code == 400


# ----------------------------------------------------------- recommended views

async def test_recommended_filters_sorting_paging_and_ownership(api):
    client, current, _ = api
    r = await client.get("/jobs/recommended")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 3
    assert [j["job_id"] for j in body["jobs"]][0] == "job-excellent"
    assert body["jobs"][0]["is_saved"] is False

    r = await client.get("/jobs/recommended?min_score=70")
    assert [j["job_id"] for j in r.json()["jobs"]] == ["job-excellent"]

    r = await client.get("/jobs/recommended?classification=moderate")
    assert [j["job_id"] for j in r.json()["jobs"]] == ["job-moderate"]

    r = await client.get("/jobs/recommended?eligibility=eligible&sort=priority")
    assert [j["job_id"] for j in r.json()["jobs"]] == ["job-excellent", "job-moderate"]

    r = await client.get("/jobs/recommended?sort=company")
    assert [j["company"] for j in r.json()["jobs"]] == ["Acme", "Beta", "Gamma"]

    r = await client.get("/jobs/recommended?sort=title&limit=1&offset=1")
    assert r.json()["total"] == 3
    assert len(r.json()["jobs"]) == 1

    r = await client.get("/jobs/recommended?sort=priority")
    assert [j["job_id"] for j in r.json()["jobs"]] == [
        "job-excellent", "job-moderate", "job-low"
    ]

    r = await client.get("/jobs/recommended?sort=bogus")
    assert r.status_code == 400

    r = await client.get("/jobs/recommended?saved=true")
    assert [j["job_id"] for j in r.json()["jobs"]] == ["job-low"]

    r = await client.get("/jobs/recommended?work_mode=remote&source=remotive")
    assert [j["job_id"] for j in r.json()["jobs"]] == ["job-excellent"]

    # Ownership: user-b sees none of user-a's matches.
    current["id"] = "user-b"
    r = await client.get("/jobs/recommended")
    assert r.json() == {"jobs": [], "total": 0}


async def test_job_state_saved_excluded_and_ownership(api):
    client, current, _ = api
    r = await client.patch("/jobs/job-excellent/state", json={})
    assert r.status_code == 400

    r = await client.patch("/jobs/job-excellent/state", json={"is_saved": True})
    assert r.status_code == 200
    assert r.json()["is_saved"] is True

    saved = (await client.get("/jobs/saved")).json()
    saved_ids = {j["job_id"] for j in saved["jobs"]}
    assert {"job-excellent", "job-low"} <= saved_ids
    assert saved["total"] == len(saved["jobs"])

    r = await client.patch("/jobs/job-moderate/state", json={
        "is_excluded": True, "reason": "Not interested",
    })
    assert r.status_code == 200
    assert r.json()["is_excluded"] is True and r.json()["reason"] == "Not interested"

    rec = (await client.get("/jobs/recommended")).json()
    assert "job-moderate" not in {j["job_id"] for j in rec["jobs"]}
    rec_all = (await client.get("/jobs/recommended?include_excluded=true")).json()
    assert "job-moderate" in {j["job_id"] for j in rec_all["jobs"]}

    excluded = (await client.get("/jobs/excluded")).json()
    assert excluded["total"] == 1
    assert excluded["jobs"][0]["job_id"] == "job-moderate"
    assert excluded["jobs"][0]["excluded_reason"] == "Not interested"
    assert excluded["jobs"][0]["excluded_at"]

    # Un-exclude clears the flag.
    r = await client.patch("/jobs/job-moderate/state", json={"is_excluded": False})
    assert r.json()["is_excluded"] is False
    assert (await client.get("/jobs/excluded")).json()["total"] == 0

    r = await client.patch("/jobs/missing-job/state", json={"is_saved": True})
    assert r.status_code == 404

    current["id"] = "user-b"
    assert (await client.get("/jobs/saved")).json() == {"jobs": [], "total": 0}
    assert (await client.get("/jobs/excluded")).json() == {"jobs": [], "total": 0}
    assert (await client.patch(
        "/jobs/job-excellent/state", json={"is_saved": False}
    )).json()["is_saved"] is False


async def test_job_analysis_stored_and_preview(api):
    client, current, Session = api
    r = await client.get("/jobs/job-excellent/analysis")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["match"]["persisted"] is True
    assert body["match"]["suitability_score"] == 88.0
    assert body["eligibility"]["status"] == "eligible"
    assert body["state"]["is_saved"] is False
    assert body["skill_gap"]["missing"] == []

    # Preview for an un-evaluated job (read-only, never persisted).
    async with Session() as s:
        s.add(Job(
            id="job-preview", source="manual", external_id="pv-1",
            title="Python Developer", company="PreviewCo", location="Remote",
            raw_description="Python and Docker", work_mode="remote",
            structured_requirements={"skills": ["Python", "Docker"]},
        ))
        await s.commit()

    r = await client.get("/jobs/job-preview/analysis")
    assert r.status_code == 200
    body = r.json()
    assert body["match"]["persisted"] is False
    assert body["match"]["suitability_score"] is not None
    assert body["eligibility"]["status"] in ("eligible", "needs_review", "ineligible")
    assert body["skill_gap"] is not None

    async with Session() as s:
        stored = (await s.execute(
            select(JobMatch).where(JobMatch.job_id == "job-preview")
        )).scalars().all()
        assert stored == []

    # user-b has no parsed resume -> preview unavailable, no crash.
    current["id"] = "user-b"
    r = await client.get("/jobs/job-preview/analysis")
    assert r.status_code == 200
    assert r.json()["match"] is None

    assert (await client.get("/jobs/nope/analysis")).status_code == 404


# -------------------------------------------------------- preferences/profile

async def test_preferences_crud_validation_and_reset(api):
    client, current, _ = api
    r = await client.get("/preferences")
    assert r.status_code == 200
    prefs = r.json()
    assert prefs["enabled_sources"] == ["remotive", "arbeitnow", "remoteok", "adzuna"]
    assert prefs["freshness_days"] == 30

    r = await client.patch("/preferences", json={
        "preferred_titles": ["AI Engineer", "AI Engineer", " ML Engineer "],
        "work_modes": ["remote", "hybrid"],
        "employment_types": ["full-time", "internship"],
        "candidate_location": "  Pune, India  ",
        "availability": "Immediately",
        "requires_sponsorship": False,
        "salary_min": 500000,
        "salary_max": 1500000,
        "enabled_sources": ["remotive", "email", "manual"],
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["preferred_titles"] == ["AI Engineer", "ML Engineer"]
    assert body["employment_types"] == ["full_time", "internship"]
    assert body["candidate_location"] == "Pune, India"
    assert body["requires_sponsorship"] is False
    assert body["enabled_sources"] == ["remotive", "email", "manual"]

    for payload in [
        {"work_modes": ["teleport"]},
        {"employment_types": ["gig"]},
        {"experience_levels": ["wizard"]},
        {"enabled_sources": ["linkedin"]},
        {"salary_min": 2000, "salary_max": 1000},
        {"unknown_field": 1},
        {"preferred_titles": ["x"] * 51},
    ]:
        r = await client.patch("/preferences", json=payload)
        assert r.status_code in (400, 422), (payload, r.status_code, r.text)

    # Explicit null booleans are ignored, not stored as null.
    r = await client.patch("/preferences", json={"notify_deadlines": None})
    assert r.status_code == 200 and r.json()["notify_deadlines"] is True

    r = await client.post("/preferences/reset")
    assert r.status_code == 200
    reset = r.json()
    assert reset["preferred_titles"] == []
    assert reset["enabled_sources"] == ["remotive", "arbeitnow", "remoteok", "adzuna"]
    assert reset["candidate_location"] is None

    # Preferences are per-user.
    current["id"] = "user-b"
    r = await client.get("/preferences")
    assert r.json()["preferred_titles"] == []
    assert r.json()["preference_id"] != prefs["preference_id"]


async def test_profile_extraction_and_missing_resume(api):
    client, current, _ = api
    r = await client.get("/profile")
    assert r.status_code == 200, r.text
    profile = r.json()
    assert profile["resume_id"] == "resume-a"
    assert profile["skills"] == ["Python", "Docker", "SQL"]
    assert profile["degree"] == "B.Tech"
    assert profile["graduation_year"] == 2026
    assert "work_authorization" in profile["missing_fields"]
    assert "edit_hint" in profile

    current["id"] = "user-b"
    assert (await client.get("/profile")).status_code == 404


# ------------------------------------------------------------ sources/discovery

async def test_sources_list_toggle_health_and_unsupported(api, monkeypatch):
    client, _, _ = api
    from app.config import settings

    r = await client.get("/sources")
    assert r.status_code == 200
    body = r.json()
    names = {s["name"]: s for s in body["sources"]}
    assert {"remotive", "arbeitnow", "remoteok", "adzuna", "email",
            "greenhouse", "lever", "ashby", "smartrecruiters"} <= set(names)
    # Only the platforms with no adapter path at all remain "unsupported";
    # LinkedIn/Naukri/Indeed are pending-authorization adapters now.
    assert set(body["unsupported_platforms"]) == {"foundit", "wellfound", "cutshort"}
    assert names["linkedin"]["supports_auto_fetch"] is False
    assert names["linkedin"]["status"] == "pending_authorization"
    assert names["linkedin"]["alternative"]
    assert names["linkedin"]["capabilities"]["fetch_jobs"] is False
    assert names["greenhouse"]["capabilities"]["fetch_jobs"] is True
    assert names["greenhouse"]["configured"] is False  # no boards configured in tests
    assert names["adzuna"]["configured"] is False
    assert names["adzuna"]["status"] == "needs_configuration"
    assert names["email"]["enabled"] is False
    assert "remotive" in body["enabled_sources"]

    r = await client.patch("/sources/remotive", json={"enabled": False})
    assert r.status_code == 200
    assert "remotive" not in r.json()["enabled_sources"]
    r = await client.patch("/sources/remotive", json={"enabled": True})
    assert "remotive" in r.json()["enabled_sources"]

    r = await client.patch("/sources/linkedin", json={"enabled": True})
    assert r.status_code == 400
    assert (await client.patch("/sources/manual", json={"enabled": True})).status_code == 400
    assert (await client.patch("/sources/unknown", json={"enabled": True})).status_code == 404

    r = await client.get("/sources/remotive/health")
    assert r.status_code == 200
    assert r.json()["adapter"]["ok"] is True
    assert r.json()["history"] == {}

    r = await client.get("/sources/adzuna/health")
    assert r.status_code == 200
    assert r.json()["adapter"]["configured"] is False
    assert (await client.get("/sources/linkedin/health")).status_code == 200
    assert (await client.get("/sources/nope/health")).status_code == 404

    # Credential values must never be exposed (variable names are fine).
    monkeypatch.setattr(settings, "ADZUNA_APP_ID", "fake-app-id-123")
    monkeypatch.setattr(settings, "ADZUNA_APP_KEY", "fake-secret-key-456")
    leak_check = await client.get("/sources")
    assert leak_check.status_code == 200
    assert "fake-app-id-123" not in leak_check.text
    assert "fake-secret-key-456" not in leak_check.text
    health_leak_check = await client.get("/sources/adzuna/health")
    assert "fake-secret-key-456" not in health_leak_check.text


async def test_discovery_api_runs_and_ownership(api, monkeypatch):
    client, current, Session = api
    now = datetime.now(timezone.utc)

    async def fake_run(db, *, user_id, trigger="manual"):
        return {
            "run_id": "run-fake", "run_key": "manual:x", "run_date": "2026-12-30",
            "status": "success", "trigger": trigger, "skipped": False,
            "stats": {"jobs_inserted": 1}, "sources": [], "error": None,
        }

    monkeypatch.setattr(discovery_api, "run_discovery_for_user", fake_run)
    r = await client.post("/discovery/run")
    assert r.status_code == 200
    assert r.json()["run_id"] == "run-fake" and r.json()["trigger"] == "manual"

    async def no_resume(db, *, user_id, trigger="manual"):
        raise NoParsedResumeError("none")

    monkeypatch.setattr(discovery_api, "run_discovery_for_user", no_resume)
    r = await client.post("/discovery/run")
    assert r.status_code == 400

    async with Session() as s:
        s.add(DiscoveryRun(
            id="run-a", user_id="user-a", run_key="manual:test:a",
            run_date=now.date(), trigger="manual", status="success",
            started_at=now, finished_at=now, stats={"jobs_inserted": 2},
        ))
        s.add(DiscoveryRun(
            id="run-b", user_id="user-b", run_key="manual:test:b",
            run_date=now.date(), trigger="manual", status="success",
            started_at=now, finished_at=now, stats={},
        ))
        await s.commit()

    runs = (await client.get("/discovery/runs")).json()
    assert [x["run_id"] for x in runs] == ["run-a"]
    latest = (await client.get("/discovery/latest")).json()
    assert latest["run_id"] == "run-a"
    detail = (await client.get("/discovery/runs/run-a")).json()
    assert detail["sources"] == []
    assert (await client.get("/discovery/runs/run-b")).status_code == 404

    current["id"] = "user-b"
    runs_b = (await client.get("/discovery/runs")).json()
    assert [x["run_id"] for x in runs_b] == ["run-b"]


async def test_discovery_latest_404_without_runs(api):
    client, _, _ = api
    assert (await client.get("/discovery/latest")).status_code == 404


# ---------------------------------------------------------------- notifications

async def test_notifications_list_read_and_ownership(api):
    client, current, Session = api
    async with Session() as s:
        s.add(Notification(
            id="n1", user_id="user-a", kind="excellent_match",
            title="Great match", body="body", link="/jobs/job-excellent",
            severity="success", is_read=False,
        ))
        s.add(Notification(
            id="n2", user_id="user-a", kind="source_failure",
            title="Source failed", severity="warning", is_read=True,
        ))
        s.add(Notification(
            id="n3", user_id="user-b", kind="excellent_match",
            title="Other user", is_read=False,
        ))
        await s.commit()

    r = await client.get("/notifications")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    assert body["unread_count"] == 1
    assert {n["notification_id"] for n in body["notifications"]} == {"n1", "n2"}

    r = await client.get("/notifications?unread_only=true")
    assert [n["notification_id"] for n in r.json()["notifications"]] == ["n1"]
    r = await client.get("/notifications?kind=source_failure")
    assert [n["notification_id"] for n in r.json()["notifications"]] == ["n2"]

    r = await client.get("/notifications/unread-count")
    assert r.json() == {"unread_count": 1, "total": 2}

    r = await client.patch("/notifications/n1/read")
    assert r.status_code == 200 and r.json()["is_read"] is True
    r = await client.patch("/notifications/n1", json={"is_read": False})
    assert r.status_code == 200 and r.json()["is_read"] is False

    # Ownership: user-a cannot touch user-b's notification.
    r = await client.patch("/notifications/n3/read")
    assert r.status_code == 404
    r = await client.patch("/notifications/n3", json={"is_read": True})
    assert r.status_code == 404

    r = await client.post("/notifications/read-all")
    assert r.status_code == 200
    assert r.json()["unread_count"] == 0
    assert (await client.get("/notifications/unread-count")).json()["unread_count"] == 0

    current["id"] = "user-b"
    assert (await client.get("/notifications")).json()["unread_count"] == 1
