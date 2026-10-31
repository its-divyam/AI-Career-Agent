"""Endpoint tests for the application drafting agent (broker-down sync path)."""

from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401 -- register all tables
from app.database import Base, get_db
from app.main import app
from app.models.application import Application
from app.models.job import Job
from app.models.resume import Resume
from app.models.user import User
from app.utils.dependencies import get_current_user

PARSED = {
    "name": "Divyam Garg",
    "skills": ["Python", "Docker", "SQL"],
    "experience": [{"company": "OldCo"}],
}


@pytest.fixture
async def api(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
        s.add(User(id="user-b", email="b@t.t", hashed_password="x"))
        s.add(Job(id="job-1", source="test", external_id="j1", title="AI Engineer",
                  company="Acme", raw_description="Python and Docker",
                  structured_requirements={"skills": ["Python", "Docker"]}))
        s.add(Resume(id="resume-a", user_id="user-a", parsed_json=PARSED,
                     ats_score=70, target_role="AI Engineer"))
        s.add(Resume(id="resume-empty", user_id="user-a", parsed_json=None,
                     ats_score=0, target_role="AI Engineer"))
        s.add(Application(id="app-1", user_id="user-a", job_id="job-1",
                          resume_id="resume-a", status="drafted"))
        s.add(Application(id="app-approved", user_id="user-a", job_id="job-1",
                          resume_id="resume-a", status="approved"))
        s.add(Application(id="app-unparsed", user_id="user-a", job_id="job-1",
                          resume_id="resume-empty", status="drafted"))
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


async def test_draft_sync_fallback_persists_and_keeps_status(api, monkeypatch):
    import app.api.applications as apps_api

    monkeypatch.setattr(apps_api, "broker_reachable", lambda: False)
    client, _, _ = api

    r = await client.post("/applications/app-1/draft")
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["status"] == "SUCCESS"
    result = body["result"]
    assert result["user_id"] == "user-a"
    assert result["method"] in ("template", "llm")
    assert "AI Engineer" in result["draft_cover_letter"]
    # Human gate intact: still drafted until PATCH approved.
    assert result["status"] == "drafted"
    assert result["draft_resume"]["experience"] == PARSED["experience"]

    # Persisted on the row.
    detail = (await client.get("/applications/app-1")).json()
    assert detail["draft_cover_letter"]
    assert detail["status"] == "drafted"


async def test_draft_blocked_after_approval(api, monkeypatch):
    import app.api.applications as apps_api

    monkeypatch.setattr(apps_api, "broker_reachable", lambda: False)
    client, _, _ = api
    r = await client.post("/applications/app-approved/draft")
    assert r.status_code == 400


async def test_draft_requires_parsed_resume(api, monkeypatch):
    import app.api.applications as apps_api

    monkeypatch.setattr(apps_api, "broker_reachable", lambda: False)
    client, _, _ = api
    r = await client.post("/applications/app-unparsed/draft")
    assert r.status_code == 400


async def test_draft_is_owner_isolated(api, monkeypatch):
    import app.api.applications as apps_api

    monkeypatch.setattr(apps_api, "broker_reachable", lambda: False)
    client, current, _ = api
    current["id"] = "user-b"
    r = await client.post("/applications/app-1/draft")
    assert r.status_code == 404
