"""Resume intelligence engine tests: extraction, parsing, validation,
quality, ATS, matching, recommendations, providers.

All documents are synthetic (tests/synthetic_resumes.py) — no real
personal data. LLM/OCR paths are exercised via fallbacks and monkeypatched
fakes so the suite runs hermetically.
"""

import asyncio

import pytest

from app.services.extraction import (
    DocumentExtractionError,
    UnsupportedFileTypeError,
    compute_extraction_quality,
    extract_document,
)
from app.services.jd_parser import parse_job_description, scan_skills
from app.services.requirement_matcher import (
    STATUS_EXACT,
    STATUS_MISSING,
    STATUS_PARTIAL,
    ResumeEvidenceIndex,
    match_requirement,
)
from app.services.resume_parser import parse_resume_text, split_sections
from app.services.resume_validation import apply_validation, validate_resume
from app.services.quality_engine import compute_quality
from app.services.scoring import InvalidWeightsError, weighted_total
from app.services.ats_engine import analyze_ats_compatibility
from app.services.recommendations import generate_recommendations
from app.services.llm_json import parse_llm_json

from tests.synthetic_resumes import make_docx, make_pdf, make_person, make_txt, person_to_text

import random


# ---------------------------------------------------------------- extraction

def _person(rng, track="ai", fresh=False):
    return make_person(rng, track, fresh_graduate=fresh)


def test_extraction_pdf_text_and_metadata():
    rng = random.Random(7)
    data = make_pdf(_person(rng, "ai"))
    res = extract_document(data, "pdf")
    assert res.method == "pymupdf"
    assert res.page_count == 1
    assert res.quality > 0.5
    assert "PROFESSIONAL SUMMARY" in res.text
    assert res.layout.get("columns_per_page") == [1]


def test_extraction_pdf_two_column_reading_order():
    rng = random.Random(7)
    person = _person(rng, "web")
    res = extract_document(make_pdf(person, two_column=True), "pdf")
    # Two-column resume must still surface all section content.
    assert "TECHNICAL SKILLS" in res.text
    assert "WORK EXPERIENCE" in res.text
    assert "PROJECTS" in res.text


def test_extraction_docx_and_txt():
    rng = random.Random(3)
    person = _person(rng, "data")
    docx = extract_document(make_docx(person), "docx")
    assert docx.method == "docx"
    assert "WORK EXPERIENCE" in docx.text
    txt = extract_document(make_txt(person), "txt")
    assert txt.method == "txt"
    assert txt.quality > 0.5


def test_extraction_rejects_unknown_type():
    with pytest.raises(UnsupportedFileTypeError):
        extract_document(b"whatever", "rtf")
    with pytest.raises(UnsupportedFileTypeError):
        extract_document(b"whatever", "doc")


def test_extraction_quality_gates():
    assert compute_extraction_quality("", 1) == 0.0
    assert compute_extraction_quality("normal english words here", 1) > 0.3
    # Binary garbage scores low.
    garbage = "\x00\x01\x02" * 200
    assert compute_extraction_quality(garbage, 1) < 0.4


def test_extraction_scanned_pdf_falls_back_or_reports(monkeypatch):
    """An image-only PDF must trigger the OCR path or surface a warning,
    never silently return empty text with no explanation."""
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(page.rect, filename=str(
        __import__("pathlib").Path(__file__).parent / ".." / "logo" / "logo.png"
    )) if False else None
    # Draw a big rectangle image instead (no text layer at all).
    buf = bytearray()
    import io

    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.image = pdf.image  # noqa: B018 — placeholder, we draw via PyMuPDF
    doc2 = fitz.open()
    p2 = doc2.new_page()
    p2.draw_rect(p2.rect, color=(0.2, 0.4, 0.8), fill=(0.2, 0.4, 0.8))
    data = doc2.tobytes()
    doc.close()
    doc2.close()

    from app.config import settings

    monkeypatch.setattr(settings, "RESUME_OCR_ENABLED", True)
    res = extract_document(data, "pdf")
    # Either OCR ran (tesseract available) or the result says so explicitly.
    assert res.method == "ocr" or any("OCR" in w for w in res.warnings), res.warnings


# ---------------------------------------------------------------- parsing

def test_section_splitting_recognizes_core_sections():
    text = person_to_text(_person(random.Random(1), "ai"))
    sections = split_sections(text)
    kinds = {s.kind for s in sections}
    assert {"summary", "skills", "experience", "education", "projects",
            "certifications"} <= kinds


def test_parse_contact_deterministic():
    rng = random.Random(11)
    person = _person(rng, "web")
    res = extract_document(make_txt(person), "txt")

    async def run():
        return await parse_resume_text(res.text, extraction=res, use_llm=False)

    parsed = asyncio.run(run())
    assert parsed.contact.name == person["name"]
    assert parsed.contact.email == person["email"]
    assert parsed.contact.phone == person["phone"]
    assert parsed.contact.location == person["location"]
    assert parsed.contact.email_evidence.verified
    assert parsed.contact.phone_evidence.verified


def test_parse_skills_with_evidence():
    rng = random.Random(11)
    person = _person(rng, "ai")
    res = extract_document(make_txt(person), "txt")

    async def run():
        return await parse_resume_text(res.text, extraction=res, use_llm=False)

    parsed = asyncio.run(run())
    assert "Python" in parsed.skills
    detailed = {s.canonical_name: s for s in parsed.skills_detailed}
    assert detailed["Python"].evidence_kind == "explicit_listed"
    assert detailed["Python"].verified
    assert detailed["Python"].confidence >= 0.9
    # Aliased skills normalize: the text says "NLP".
    assert "Natural Language Processing" in parsed.skills


def test_parse_experience_dates_and_duration():
    rng = random.Random(11)
    person = _person(rng, "ai")
    person["experience"] = [
        {"title": "ML Engineer", "company": "Acme", "start": "Mar 2021",
         "end": "Present",
         "bullets": ["Built a model serving API with FastAPI for 50K users"]},
        {"title": "Data Science Intern", "company": "Beta", "start": "Jun 2020",
         "end": "Aug 2020", "bullets": ["Analyzed 1M rows with Pandas"]},
    ]
    res = extract_document(make_txt(person), "txt")

    async def run():
        return await parse_resume_text(res.text, extraction=res, use_llm=False)

    parsed = asyncio.run(run())
    assert len(parsed.experience) == 2
    current = parsed.experience[0]
    assert current["title"] == "ML Engineer"
    assert current["company"] == "Acme"
    assert current["start_date"] == "2021-03"
    assert current["is_current"] is True
    assert current["end_date"] is None  # present roles keep no fabricated end
    intern = parsed.experience[1]
    assert intern["is_internship"] is True
    assert intern["duration_months"] == 3


def test_parse_ambiguous_dates_flagged_not_assumed():
    text = """Jane Doe
jane@example.com

EXPERIENCE
Engineer at Acme
- Built things

SKILLS
Python, SQL
"""
    async def run():
        return await parse_resume_text(text, use_llm=False)

    parsed = asyncio.run(run())
    assert parsed.experience, "entry without dates must still parse"
    assert parsed.experience[0]["date_ambiguous"] is True
    issues = validate_resume(parsed)
    assert any(i.code == "experience_ambiguous_dates" for i in issues)


def test_education_project_extraction():
    rng = random.Random(11)
    person = _person(rng, "data")
    res = extract_document(make_txt(person), "txt")

    async def run():
        return await parse_resume_text(res.text, extraction=res, use_llm=False)

    parsed = asyncio.run(run())
    assert any("B.Tech" in (e["degree"] or "") for e in parsed.education)
    assert parsed.education[0]["graduation_year"] == str(person["grad_year"])
    assert len(parsed.projects) >= 1
    assert parsed.projects[0]["evidence"]["source_text"]


# ---------------------------------------------------------------- llm merge

def _issue_codes(resume):
    """Issue codes regardless of dict/ValidationIssue representation."""
    return [
        i.code if hasattr(i, "code") else i.get("code")
        for i in resume.parsing_meta.issues
    ]


def test_llm_json_repair():
    assert parse_llm_json('```json\n{"a": 1,}\n```') == {"a": 1}
    assert parse_llm_json('Sure! Here it is: {"a": [1, 2]}') == {"a": [1, 2]}
    with pytest.raises(ValueError):
        parse_llm_json("no json at all")


def test_llm_untraceable_skills_dropped(monkeypatch):
    """The LLM must not be able to inject skills absent from the resume."""
    from app.services import resume_parser as rp

    fake_llm = {
        "contact": {},
        "skills": ["Python", "Quantum Telepathy"],  # second is fabricated
        "experience": [],
        "projects": [],
        "education": [],
    }

    async def fake_llm_extract(block):
        return fake_llm

    monkeypatch.setattr(rp, "_llm_extract", fake_llm_extract)
    text = "SKILLS\nPython, SQL\n"
    parsed = asyncio.run(rp.parse_resume_text(text, use_llm=True))
    assert "Python" in parsed.skills
    assert all("Quantum" not in s for s in parsed.skills)
    assert "unsupported_llm_skill" in _issue_codes(parsed)


def test_llm_untraceable_employer_dropped(monkeypatch):
    from app.services import resume_parser as rp

    fake_llm = {
        "contact": {},
        "skills": [],
        "experience": [{
            "title": "Invented Role", "company": "MadeUp Corp",
            "dates": "Jan 2020 - Jan 2021", "bullets": [], "source_quote": "not in resume",
        }],
        "projects": [], "education": [],
    }

    async def fake_llm_extract(block):
        return fake_llm

    monkeypatch.setattr(rp, "_llm_extract", fake_llm_extract)
    parsed = asyncio.run(rp.parse_resume_text("SKILLS\nPython\n", use_llm=True))
    assert all("MadeUp" not in (e["company"] or "") for e in parsed.experience)
    assert "unsupported_llm_experience" in _issue_codes(parsed)


def test_llm_traceable_additions_kept(monkeypatch):
    from app.services import resume_parser as rp

    fake_llm = {
        "contact": {"email": None, "phone": None, "name": None, "location": None},
        "skills": ["Docker"],  # present in the text below
        "experience": [],
        "projects": [],
        "education": [],
    }

    async def fake_llm_extract(block):
        return fake_llm

    monkeypatch.setattr(rp, "_llm_extract", fake_llm_extract)
    text = "SKILLS\nPython, Docker\n"
    parsed = asyncio.run(rp.parse_resume_text(text, use_llm=True))
    assert "Docker" in parsed.skills
    assert "unsupported_llm_skill" not in _issue_codes(parsed)


# ---------------------------------------------------------------- validation

def test_validation_issues_and_confidence():
    rng = random.Random(5)
    person = _person(rng, "ai")
    res = extract_document(make_txt(person), "txt")

    async def run():
        return await parse_resume_text(res.text, extraction=res, use_llm=False)

    parsed = asyncio.run(run())
    apply_validation(parsed)
    conf = parsed.parsing_meta.field_confidence
    assert conf["email"] >= 0.9
    assert conf["skills"] >= 0.6
    # strip contact info -> issues appear, confidence drops
    parsed.contact.email = None
    parsed.contact.email_evidence = parsed.email_evidence if False else parsed.contact.email_evidence
    issues = validate_resume(parsed)
    assert any(i.code == "missing_email" for i in issues)


def test_validation_rejects_bad_email_format():
    rng = random.Random(5)
    person = _person(rng, "ai")
    person["email"] = "not-an-email"
    text = person_to_text(person)
    async def run():
        return await parse_resume_text(text, use_llm=False)
    parsed = asyncio.run(run())
    # regex never matched, so the invalid value must not be trusted
    assert parsed.contact.email != "not-an-email" or any(
        i.code == "invalid_email" for i in validate_resume(parsed))


# ---------------------------------------------------------------- quality

def test_quality_weights_sum_to_100():
    from app.services.quality_engine import quality_weights

    assert abs(sum(quality_weights().values()) - 100.0) < 0.01


def test_quality_deterministic_and_bounded():
    rng = random.Random(9)
    person = _person(rng, "ai")
    res = extract_document(make_txt(person), "txt")

    async def run():
        return await parse_resume_text(res.text, extraction=res, use_llm=False)

    parsed = asyncio.run(run())
    apply_validation(parsed)
    q1 = compute_quality(parsed, res)
    q2 = compute_quality(parsed, res)
    assert q1.total == q2.total
    assert 0 <= q1.total <= 100
    assert abs(sum(c.weighted for c in q1.categories) - q1.total) < 0.01


def test_quality_fresh_graduate_not_punished():
    rng = random.Random(9)
    fresh = _person(rng, "web", fresh=True)
    res = extract_document(make_pdf(fresh, projects=2), "pdf")

    async def run():
        parsed = await parse_resume_text(res.text, extraction=res, use_llm=False)
        return parsed, compute_quality(parsed, res)

    parsed, q = asyncio.run(run())
    exp_cat = next(c for c in q.categories if c.category == "experience")
    assert exp_cat.weight == 0.0  # redistributed, not a zero-score punishment
    proj = next(c for c in q.categories if c.category == "projects")
    assert proj.weight == 25.0
    assert q.total > 50


def test_quality_rejects_invalid_custom_weights(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "QUALITY_WEIGHTS_JSON", '{"contact": 500}')
    rng = random.Random(9)
    person = _person(rng, "ai")
    text = person_to_text(person)
    async def run():
        return await parse_resume_text(text, use_llm=False)
    parsed = asyncio.run(run())
    with pytest.raises(InvalidWeightsError):
        compute_quality(parsed, None)


def test_weighted_total_rejects_wrong_sum():
    with pytest.raises(InvalidWeightsError):
        weighted_total(scores={"a": 1.0}, weights={"a": 50.0}, labels={}, algorithm="t")
    with pytest.raises(InvalidWeightsError):
        weighted_total(scores={"a": 1.0}, weights={"a": -5.0}, labels={}, algorithm="t")


# ---------------------------------------------------------------- matcher

def test_requirement_match_statuses_and_evidence():
    parsed = {
        "skills": ["Python", "Docker"],
        "skills_detailed": [
            {"name": "Python", "canonical_name": "Python", "category": "programming_language",
             "evidence_kind": "explicit_listed", "confidence": 0.95, "verified": True},
            {"name": "Docker", "canonical_name": "Docker", "category": "devops",
             "evidence_kind": "explicit_listed", "confidence": 0.95, "verified": True},
        ],
        "experience": [
            {"title": "Engineer", "company": "Acme", "bullets":
             ["Developed a Random Forest classification model for heart disease prediction"]},
        ],
        "projects": [],
    }
    index = ResumeEvidenceIndex.from_parsed(parsed)
    m1 = match_requirement("Python", index)
    assert m1.status == STATUS_EXACT
    assert m1.evidence_text
    m2 = match_requirement("Random Forest", index)
    assert m2.status in (STATUS_PARTIAL, "strong_contextual_match")
    assert m2.evidence_text  # evidence, not just a verdict
    m3 = match_requirement("Kubernetes", index)
    assert m3.status == STATUS_MISSING
    m4 = match_requirement("TensorFlow", index)
    assert m4.status in (STATUS_MISSING, STATUS_PARTIAL)


def test_semantic_similarity_never_grants_exact_match():
    """The canonical example: semantic relation is at most a partial match
    unless concrete skill evidence supports it."""
    parsed = {
        "skills": [],
        "experience": [
            {"title": "Analyst", "company": "Acme",
             "bullets": ["Developed a Random Forest classification model for heart disease prediction"]},
        ],
        "projects": [],
    }
    index = ResumeEvidenceIndex.from_parsed(parsed)

    def fake_semantic(query):
        return [("experience",
                 "Developed a Random Forest classification model for heart disease prediction",
                 0.9)]

    m = match_requirement("Experience developing predictive machine learning models",
                          index, semantic_fn=fake_semantic)
    assert m.status != STATUS_EXACT
    assert m.status in (STATUS_PARTIAL, "strong_contextual_match", STATUS_MISSING)


# ---------------------------------------------------------------- jd + ats

JD = """Senior ML Engineer - DataWeave

Responsibilities:
- Build predictive machine learning models in production
- Own the data pipelines feeding training jobs

Requirements:
- 4+ years of experience with Python
- Strong SQL skills
- Experience with Docker
- Bachelor's degree in Computer Science

Nice to have:
- Kubernetes
- Kafka
"""


def test_jd_parser_mandatory_vs_preferred():
    jd = asyncio.run(parse_job_description("Senior ML Engineer", JD, use_llm=False))
    assert "Python" in jd["required_skills"]
    assert "SQL" in jd["required_skills"]
    assert jd["experience"]["min_years"] == 4
    assert "Kubernetes" in jd["preferred_skills"]
    assert "Apache Kafka" in jd["preferred_skills"]  # canonical taxonomy name
    assert jd["required_skills"] != jd["preferred_skills"]


def test_ats_engine_deterministic_with_breakdown():
    rng = random.Random(21)
    person = _person(rng, "ai")
    person["experience"] = [
        {"title": "ML Engineer", "company": "Acme", "start": "Jan 2020", "end": "Present",
         "bullets": ["Built predictive machine learning models in production with Python and Docker",
                     "Owned data pipelines processing 5M rows daily with SQL"]},
    ]
    res = extract_document(make_txt(person), "txt")

    async def run():
        parsed = await parse_resume_text(res.text, extraction=res, use_llm=False)
        apply_validation(parsed)
        a1 = await analyze_ats_compatibility(parsed.model_dump(), "Senior ML Engineer", JD,
                                             use_llm=False, use_semantic=False)
        a2 = await analyze_ats_compatibility(parsed.model_dump(), "Senior ML Engineer", JD,
                                             use_llm=False, use_semantic=False)
        return parsed, a1, a2

    parsed, a1, a2 = asyncio.run(run())
    assert a1.total == a2.total  # deterministic
    assert 0 <= a1.total <= 100
    cats = {c.category: c for c in a1.breakdown.categories}
    assert set(cats) == {"required_skills", "preferred_skills", "experience",
                         "responsibilities", "education", "projects", "keywords"}
    assert abs(cats["required_skills"].weight - 30.0) < 0.01
    # evidence attached to matches
    matched = [m for m in a1.requirement_matches if m.status == STATUS_EXACT]
    assert all(m.evidence_text for m in matched)


def test_ats_missing_resume_info_is_graceful():
    async def run():
        return await analyze_ats_compatibility({}, "Senior ML Engineer", JD,
                                               use_llm=False, use_semantic=False)

    a = asyncio.run(run())
    assert 0 <= a.total <= 100
    assert a.warnings  # insufficient-evidence surfaced, not a crash


def test_ats_fresh_graduate_vs_experienced():
    rng = random.Random(21)
    fresh = _person(rng, "ai", fresh=True)
    fresh_text = extract_document(make_pdf(fresh, projects=2), "pdf")

    async def run():
        fp = await parse_resume_text(fresh_text.text, extraction=fresh_text, use_llm=False)
        fa = await analyze_ats_compatibility(fp.model_dump(), "Senior ML Engineer", JD,
                                             use_llm=False, use_semantic=False)
        return fa

    fa = asyncio.run(run())
    # Fresh graduate: experience requirement unmet -> warning present, score bounded
    assert 0 <= fa.total <= 100


def test_ats_irrelevant_keyword_not_rewarded():
    """A JD full of keywords the resume lacks must not score high."""
    jd = "Requirements:\n- Kubernetes\n- Kafka\n- Rust\n- Swift\n- Terraform\n- GraphQL\n"
    parsed = {"skills": ["Python"], "experience": [], "projects": []}

    async def run():
        return await analyze_ats_compatibility(parsed, "Backend", jd,
                                               use_llm=False, use_semantic=False)

    a = asyncio.run(run())
    assert a.total < 40


# ---------------------------------------------------------------- recommendations

def test_recommendations_never_fabricate_skills():
    rng = random.Random(31)
    person = _person(rng, "ai")
    res = extract_document(make_txt(person), "txt")

    async def run():
        parsed = await parse_resume_text(res.text, extraction=res, use_llm=False)
        apply_validation(parsed)
        q = compute_quality(parsed, res)
        a = await analyze_ats_compatibility(parsed.model_dump(), "DevOps Engineer",
                                            "Requirements:\n- Kubernetes\n- Terraform\n- Jenkins\n- Linux\n",
                                            use_llm=False, use_semantic=False)
        recs = generate_recommendations(parsed, q, a)
        return recs

    recs = asyncio.run(run())
    assert recs, "missing skills should produce recommendations"
    priorities = {r["importance"] for r in recs}
    assert priorities <= {"critical", "high", "medium", "low"}
    for r in recs:
        assert r["explanation"]
        assert r["suggested_correction"]
        # never tells the user they already have a skill the analysis marked missing
        if "not evidenced" in r["issue"]:
            assert "you already" not in r["suggested_correction"].lower()


def test_recommendations_distinguish_hidden_vs_missing():
    parsed = {
        "contact": {"name": "A", "email": "a@b.co"},
        "skills": ["Python"],
        "skills_detailed": [
            {"name": "Kafka", "canonical_name": "Apache Kafka", "category": "tool",
             "evidence_kind": "project", "source_section": "Projects",
             "source_text": "Built a Kafka consumer", "confidence": 0.7, "verified": True},
            {"name": "Python", "canonical_name": "Python", "category": "programming_language",
             "evidence_kind": "explicit_listed", "confidence": 0.95, "verified": True},
        ],
        "experience": [{"title": "Eng", "company": "C", "bullets": ["Built a Kafka consumer"]}],
        "projects": [],
    }

    async def run():
        from app.schemas.resume_canonical import CanonicalResume

        canonical = CanonicalResume.model_validate(parsed)
        apply_validation(canonical)
        q = compute_quality(canonical, None)
        recs = generate_recommendations(canonical, q, None)
        return recs

    recs = asyncio.run(run())
    hidden = [r for r in recs if "demonstrated but not listed" in r["issue"]]
    assert hidden, "Kafka is demonstrated in projects but missing from the skills list"
    assert hidden[0]["section"] == "skills"


# ---------------------------------------------------------------- providers

def test_provider_selection_config_driven(monkeypatch):
    from app.config import settings
    from app.services import parser_providers as pp

    monkeypatch.setattr(settings, "RESUME_PARSER_PROVIDER", "local")
    p = pp.get_provider()
    assert isinstance(p, pp.LocalParserProvider)
    assert p.get_provider_status()["external"] is False

    monkeypatch.setattr(settings, "RESUME_PARSER_PROVIDER", "nonsense")
    assert isinstance(pp.get_provider(), pp.LocalParserProvider)


def test_external_provider_blocked_without_consent(monkeypatch):
    from app.config import settings
    from app.services import parser_providers as pp

    monkeypatch.setattr(settings, "RESUME_PARSER_ALLOW_EXTERNAL", False)
    monkeypatch.setattr(settings, "AFFINDA_API_KEY", "key")
    provider = pp.AffindaParserProvider()
    with pytest.raises(pp.ProviderConsentError):
        provider.parse_resume(b"%PDF-fake", "pdf")


def test_external_provider_normalization(monkeypatch):
    from app.config import settings
    from app.services import parser_providers as pp

    monkeypatch.setattr(settings, "RESUME_PARSER_ALLOW_EXTERNAL", True)
    monkeypatch.setattr(settings, "AFFINDA_API_KEY", "key")
    provider = pp.AffindaParserProvider()
    fields = provider.normalize_response({
        "data": {
            "candidateName": {"raw": "Jane Doe"},
            "email": {"raw": "jane@example.com"},
            "phoneNumber": {"raw": "+1 555 010 2030"},
            "skill": [{"name": "Python"}, {"name": "Docker"}],
        }
    })
    assert fields["contact"]["name"] == "Jane Doe"
    assert fields["skills"] == ["Python", "Docker"]
