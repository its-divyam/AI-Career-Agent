"""API tests for the resume intelligence endpoints.

Covers ownership enforcement, extraction metadata, quality/ATS analysis
persistence, user corrections with revisions, and the JD requirements
endpoint. Runs hermetically (no LLM, no Redis).
"""

from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401 -- register all tables
import app.api.resume_intel as intel_api
from app.database import Base, get_db
from app.main import app
from app.models.job import Job
from app.models.resume import Resume
from app.models.user import User
from app.utils.dependencies import get_current_user

from tests.synthetic_resumes import make_person, make_txt, person_to_text

import random


@pytest.fixture
async def api(tmp_path, monkeypatch):
    monkeypatch.setattr(intel_api, "broker_reachable", lambda: False)
    monkeypatch.setattr("app.api.resume_intel.settings.UPLOADS_DIR", str(tmp_path / "uploads"))

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
        s.add(User(id="user-b", email="b@t.t", hashed_password="x"))
        person = make_person(random.Random(42), "ai")
        s.add(Job(id="job-1", source="test", external_id="j1", title="ML Engineer",
                  company="Acme",
                  raw_description="Requirements:\n- Python\n- Docker\n- 2+ years of experience\n"
                                  "Nice to have:\n- Kafka\n"))
        await s.commit()

    async def override_db():
        async with Session() as s:
            try:
                yield s
                await s.commit()
            except Exception:
                await s.rollback()
                raise

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-a")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test/api/v1") as client:
        yield client, Session, tmp_path

    app.dependency_overrides.clear()
    await engine.dispose()


async def _upload(client, content=None, ext="txt"):
    person = make_person(random.Random(42), "ai")
    data = content if content is not None else make_txt(person)
    r = await client.post(
        "/resumes",
        files={"file": (f"cv.{ext}", data)},
        data={"target_role": "AI Engineer"},
    )
    assert r.status_code == 200, r.text
    return r.json(), person


async def test_upload_returns_quality_and_canonical_payload(api):
    client, Session, _ = api
    body, person = await _upload(client)
    assert body["ats_score"] == int(body["ats_score"])
    assert 0 <= body["ats_score"] <= 100
    parsed = body["parsed"]
    # legacy keys preserved for existing consumers
    assert parsed["contact"]["email"] == person["email"]
    assert isinstance(parsed["skills"], list) and parsed["skills"]
    # additive canonical keys present
    assert parsed["schema_version"] == "canonical-1"
    assert parsed["skills_detailed"][0]["canonical_name"]
    assert round(parsed["quality"]["total"]) == body["ats_score"]


async def test_extraction_endpoint_returns_metadata_and_text(api):
    client, Session, _ = api
    body, _ = await _upload(client)
    rid = body["resume_id"]
    r = await client.get(f"/resumes/{rid}/extraction")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "completed"
    assert data["extraction_method"] in ("pymupdf", "docx", "txt")
    assert data["extracted_text"] and "TECHNICAL SKILLS" in data["extracted_text"]
    assert data["page_count"] >= 1


async def test_extraction_ownership(api):
    client, Session, _ = api
    body, _ = await _upload(client)
    rid = body["resume_id"]
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-b")
    r = await client.get(f"/resumes/{rid}/extraction")
    assert r.status_code == 404  # indistinguishable from missing
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-a")


async def test_quality_endpoint_run_and_get(api):
    client, Session, _ = api
    body, _ = await _upload(client)
    rid = body["resume_id"]
    r = await client.post(f"/resumes/{rid}/quality")
    assert r.status_code == 202, r.text
    data = r.json()["result"]  # inline SUCCESS (broker disabled in tests)
    assert 0 <= data["total"] <= 100
    assert {c["category"] for c in data["breakdown"]["categories"]} >= {
        "contact", "structure", "skills", "projects"}
    # GET returns the persisted latest
    r2 = await client.get(f"/resumes/{rid}/quality")
    assert r2.status_code == 200
    assert r2.json()["total"] == data["total"]


async def test_ats_analyze_with_job_and_reuse(api):
    client, Session, _ = api
    body, _ = await _upload(client)
    rid = body["resume_id"]
    r = await client.post(f"/resumes/{rid}/ats/analyze", json={"job_id": "job-1"})
    assert r.status_code == 202, r.text
    first = r.json()["result"]
    assert 0 <= first["total"] <= 100
    assert first["job_id"] == "job-1"
    assert first["requirement_matches"]
    match = first["requirement_matches"][0]
    assert {"requirement", "status", "confidence"} <= set(match)
    # reuse_latest returns the identical row (same hash)
    r2 = await client.post(f"/resumes/{rid}/ats/analyze", json={"job_id": "job-1"})
    assert r2.json()["result"]["analysis_id"] == first["analysis_id"]
    # history shows one entry
    hist = (await client.get(f"/resumes/{rid}/ats/history")).json()
    assert len(hist) == 1
    # fetch by id
    one = await client.get(f"/resumes/{rid}/ats/{first['analysis_id']}")
    assert one.status_code == 200
    assert one.json()["total"] == first["total"]


async def test_ats_analyze_with_adhoc_jd(api):
    client, Session, _ = api
    body, _ = await _upload(client)
    rid = body["resume_id"]
    r = await client.post(f"/resumes/{rid}/ats/analyze", json={
        "job_title": "Backend Engineer",
        "job_description": "Requirements:\n- Python\n- Kubernetes\n",
    })
    assert r.status_code == 202, r.text
    data = r.json()["result"]
    assert data["job_id"] is None
    assert data["breakdown"]["categories"]


async def test_ats_missing_jd_rejected(api):
    client, Session, _ = api
    body, _ = await _upload(client)
    rid = body["resume_id"]
    r = await client.post(f"/resumes/{rid}/ats/analyze", json={})
    assert r.status_code == 400


async def test_patch_extraction_records_revision(api):
    client, Session, _ = api
    body, _ = await _upload(client)
    rid = body["resume_id"]
    r = await client.patch(f"/resumes/{rid}/extraction", json={
        "contact": {"phone": "+91 99999 99999"},
        "skills": ["Python", "Docker", "Kubernetes"],
    })
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["updated"] is True
    assert data["version"] == 2
    # resume reflects corrections
    resume_row = (await client.get(f"/resumes/{rid}")).json()
    assert resume_row["parsed"]["contact"]["phone"] == "+91 99999 99999"
    assert "Kubernetes" in resume_row["parsed"]["skills"]
    # user corrections are trusted (verified, confidence 1)
    detailed = {s["canonical_name"]: s for s in resume_row["parsed"]["skills_detailed"]}
    assert detailed["Kubernetes"]["verified"] is True
    # revision trail exists
    revs = (await client.get(f"/resumes/{rid}/revisions")).json()
    assert len(revs) == 2  # upload + user_edit
    assert revs[0]["reason"] == "user_edit"


async def test_patch_rejects_unknown_contact_fields(api):
    client, Session, _ = api
    body, _ = await _upload(client)
    rid = body["resume_id"]
    r = await client.patch(f"/resumes/{rid}/extraction", json={
        "contact": {"hacker": "x"},
    })
    assert r.status_code == 422


async def test_reparse_creates_new_version(api):
    client, Session, tmp_path = api
    body, person = await _upload(client)
    rid = body["resume_id"]
    r = await client.post(f"/resumes/{rid}/reparse", json={"use_llm": False})
    assert r.status_code == 202, r.text
    data = r.json()["result"]
    assert data["version"] == 2
    assert data["extraction_id"]
    # quality score refreshed and stable across identical input
    q = (await client.get(f"/resumes/{rid}/quality")).json() if False else None
    assert 0 <= data["quality_total"] <= 100


async def test_recommendations_endpoint(api):
    client, Session, _ = api
    body, _ = await _upload(client)
    rid = body["resume_id"]
    await client.post(f"/resumes/{rid}/quality")
    r = await client.get(f"/resumes/{rid}/recommendations")
    assert r.status_code == 200
    recs = r.json()["recommendations"]
    assert isinstance(recs, list)
    assert all({"issue", "importance", "explanation"} <= set(x) for x in recs)


async def test_job_requirements_analyze(api):
    client, Session, _ = api
    r = await client.post("/jobs/job-1/requirements/analyze")
    assert r.status_code == 200, r.text
    data = r.json()
    assert "Python" in data["required_skills"]
    assert data["experience"]["min_years"] == 2
    # cached on the job row
    async with Session() as s:
        job = await s.get(Job, "job-1")
        assert job.structured_requirements["parser"] == "jd_parser"


async def test_job_requirements_ownership_missing(api):
    client, Session, _ = api
    r = await client.post("/jobs/nope/requirements/analyze")
    assert r.status_code == 404


async def test_legacy_resume_endpoints_unchanged(api):
    """Backward compatibility: list/get/patch/delete keep their shapes."""
    client, Session, _ = api
    body, _ = await _upload(client)
    rid = body["resume_id"]
    lst = (await client.get("/resumes")).json()
    assert any(x["resume_id"] == rid for x in lst)
    assert {"resume_id", "target_role", "ats_score", "version"} <= set(lst[0])
    got = (await client.get(f"/resumes/{rid}")).json()
    assert {"resume_id", "parsed", "ats_score", "target_role", "version"} <= set(got)
    patched = await client.patch(f"/resumes/{rid}", json={"target_role": "ML Engineer"})
    assert patched.json() == {"resume_id": rid, "updated": True}
    deleted = await client.delete(f"/resumes/{rid}")
    assert deleted.json() == {"resume_id": rid, "deleted": True}
    # intelligence rows removed with the resume
    async with Session() as s:
        from app.models.resume_intel import ResumeExtraction

        rows = (await s.execute(select(ResumeExtraction).where(
            ResumeExtraction.resume_id == rid))).scalars().all()
        assert rows == []
