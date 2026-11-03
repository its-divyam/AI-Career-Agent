"""Security tests: every remediation from docs/security.md that is
testable without a live LLM/Redis — password policy, upload hardening,
deletion cascades (DB + vectors), audit trail, rate limits, headers,
timing-equalized login, and the production JWT-secret fail-fast."""

from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401 -- register all tables
import app.api.resume as resume_api
import app.api.auth as auth_api
from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models.application import Application, ApplicationEvent
from app.models.job import Job
from app.models.resume import Resume
from app.models.skill import SkillGapResult
from app.models.user import User
from app.utils.auth import create_access_token, hash_password
from app.utils.dependencies import get_current_user
from app.utils.limits import limiter

PARSED = {"name": "Test User", "skills": ["Python"], "experience": []}


@pytest.fixture
async def api(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password=hash_password("correct-horse")))
        s.add(Job(id="job-1", source="test", external_id="j1", title="AI Engineer",
                  company="Acme", raw_description="Python and Docker",
                  structured_requirements={"skills": ["Python", "Docker"]}))
        s.add(Resume(id="resume-a", user_id="user-a", parsed_json=PARSED,
                     ats_score=70, target_role="AI Engineer"))
        s.add(SkillGapResult(id="gap-1", user_id="user-a", resume_id="resume-a",
                             target_role="AI Engineer"))
        s.add(Application(id="app-1", user_id="user-a", job_id="job-1",
                          resume_id="resume-a", status="drafted"))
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
        yield client, Session

    app.dependency_overrides.clear()
    await engine.dispose()


# ---------------------------------------------------------------- §2 passwords

async def test_signup_rejects_short_password(api):
    client, _ = api
    r = await client.post("/auth/signup", json={"email": "new@t.t", "password": "short"})
    assert r.status_code == 422


async def test_signup_rejects_overlong_password(api):
    # bcrypt truncates/rejects >72 bytes; the policy fails fast instead.
    client, _ = api
    r = await client.post("/auth/signup", json={"email": "new@t.t", "password": "x" * 73})
    assert r.status_code == 422


async def test_signup_accepts_policy_password(api):
    client, _ = api
    r = await client.post("/auth/signup",
                          json={"email": "new@t.t", "password": "long-enough-pass"})
    assert r.status_code == 201, r.text
    assert "access_token" in r.json()


async def test_login_unknown_email_still_runs_bcrypt(api, monkeypatch):
    """Timing-equalized login: the dummy hash path must execute bcrypt so
    response time does not reveal whether the email is registered."""
    calls = []
    real_verify = auth_api.verify_password

    def spy(plain, hashed):
        calls.append(hashed)
        return real_verify(plain, hashed)

    monkeypatch.setattr(auth_api, "verify_password", spy)

    client, _ = api
    r = await client.post("/auth/login",
                          json={"email": "ghost@t.t", "password": "whatever123"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid email or password"
    assert len(calls) == 1 and calls[0] == auth_api._DUMMY_HASH


async def test_login_wrong_password_same_error_as_unknown_email(api):
    client, _ = api
    r1 = await client.post("/auth/login",
                           json={"email": "a@t.t", "password": "wrong-password"})
    r2 = await client.post("/auth/login",
                           json={"email": "ghost@t.t", "password": "wrong-password"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["detail"] == r2.json()["detail"]


# ------------------------------------------------------------- §10 upload hardening

def _upload(client, filename, content, target_role="AI Engineer"):
    return client.post("/resumes", files={"file": (filename, content)},
                       data={"target_role": target_role})


async def test_upload_rejects_fake_pdf(api):
    client, _ = api
    r = await _upload(client, "cv.pdf", b"<html>not a pdf</html>")
    assert r.status_code == 400
    assert "not a valid PDF" in r.json()["detail"]


async def test_upload_rejects_fake_docx(api):
    client, _ = api
    r = await _upload(client, "cv.docx", b"plain text pretending")
    assert r.status_code == 400
    assert "not a valid DOCX" in r.json()["detail"]


async def test_upload_rejects_unsupported_extension(api):
    client, _ = api
    r = await _upload(client, "cv.exe", b"MZ binary")
    assert r.status_code == 400


async def test_upload_rejects_oversize_file(api, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 0)
    client, _ = api
    r = await _upload(client, "cv.pdf", b"%PDF-1.4 " + b"x" * 100)
    assert r.status_code == 400
    assert "too large" in r.json()["detail"].lower()


async def test_upload_rejects_empty_file(api):
    client, _ = api
    r = await _upload(client, "cv.pdf", b"")
    assert r.status_code == 400
    assert "Empty" in r.json()["detail"]


async def test_upload_strips_path_from_filename(api, monkeypatch):
    """The stored filename must be the bare name, never a client path."""
    monkeypatch.setattr(resume_api, "parse_resume", _fake_parse)
    import app.rag.store as rag_store
    monkeypatch.setattr(rag_store, "index_resume", _fake_index)

    client, Session = api
    r = await _upload(client, "..\\..\\secrets\\cv.pdf", b"%PDF-1.4 fake")
    assert r.status_code == 200, r.text

    async with Session() as s:
        resume = (await s.execute(
            select(Resume).where(Resume.id != "resume-a")
        )).scalars().first()
        assert resume is not None
        assert resume.raw_file_url == "cv.pdf"


async def _fake_parse(content, ext):
    return dict(PARSED), 80, []


async def _fake_index(user_id, resume_id, text):
    return None


# ---------------------------------------------------------------- §7 rate limits

async def test_llm_endpoint_rate_limited_when_enabled(api, monkeypatch):
    import app.api.applications as apps_api
    monkeypatch.setattr(apps_api, "broker_reachable", lambda: False)

    client, _ = api
    was_enabled = limiter.enabled
    limiter.enabled = True
    try:
        hit_limit = False
        for _ in range(15):
            r = await client.post("/applications/app-1/draft")
            if r.status_code == 429:
                hit_limit = True
                break
        assert hit_limit, "expected a 429 from the 10/minute LLM limit"
    finally:
        limiter.enabled = False
        if hasattr(limiter, "reset"):
            limiter.reset()
    assert was_enabled is False


# ---------------------------------------------------------------- §4 deletion

async def test_resume_delete_removes_dependents_and_vectors(api, monkeypatch):
    calls = []

    async def spy_delete_vectors(user_id, resume_id):
        calls.append((user_id, resume_id))
        return 1

    import app.rag.store as rag_store
    monkeypatch.setattr(rag_store, "delete_resume_vectors", spy_delete_vectors)

    client, Session = api
    # dependent rows seeded in fixture: gap-1 + app-1 hang off resume-a
    r = await client.delete("/resumes/resume-a")
    assert r.status_code == 200, r.text
    assert calls == [("user-a", "resume-a")], "vectors must be deleted"

    async with Session() as s:
        assert (await s.execute(select(Resume))).scalars().all() == []
        assert (await s.execute(select(SkillGapResult))).scalars().all() == []
        assert (await s.execute(select(Application))).scalars().all() == []


async def test_resume_delete_scoped_to_owner(api):
    # user-b's token must not touch user-a's resume: override current user.
    client, _ = api
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-b")
    try:
        r = await client.delete("/resumes/resume-a")
        assert r.status_code == 404
    finally:
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-a")


async def test_account_delete_removes_everything_and_vectors(api, monkeypatch):
    calls = []

    async def spy_delete_user_vectors(user_id):
        calls.append(user_id)
        return 3

    import app.rag.store as rag_store
    monkeypatch.setattr(rag_store, "delete_user_vectors", spy_delete_user_vectors)

    client, Session = api
    # Use the real auth dependency (the fixture override would bypass JWT).
    app.dependency_overrides.pop(get_current_user, None)
    token = create_access_token("user-a")
    try:
        r = await client.delete("/auth/account",
                                headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200, r.text
        assert r.json()["deleted"] is True
    finally:
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-a")

    assert calls == ["user-a"], "account vectors must be deleted"
    async with Session() as s:
        for model in (User, Resume, SkillGapResult, Application, ApplicationEvent):
            rows = (await s.execute(select(model))).scalars().all()
            assert rows == [], f"{model.__name__} rows survived account deletion"


async def test_account_delete_requires_auth(api):
    client, _ = api
    app.dependency_overrides.pop(get_current_user, None)
    try:
        r = await client.delete("/auth/account")
        assert r.status_code == 401  # HTTPBearer rejects missing header
    finally:
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-a")


# ---------------------------------------------------------------- §8 audit trail

async def test_application_events_recorded_and_listed(api):
    client, Session = api

    # Creation records a null -> drafted event.
    r = await client.post("/applications", json={"resume_id": "resume-a", "job_id": "job-1"})
    assert r.status_code == 200, r.text
    app_id = r.json()["application_id"]

    # Status transition records drafted -> approved.
    r = await client.patch(f"/applications/{app_id}", json={"status": "approved"})
    assert r.status_code == 200, r.text

    # Same-state PATCH must NOT add a no-op event.
    r = await client.patch(f"/applications/{app_id}", json={"status": "approved"})
    assert r.status_code == 200

    r = await client.get(f"/applications/{app_id}/events")
    assert r.status_code == 200
    events = r.json()
    assert len(events) == 2
    assert events[0]["from_status"] is None and events[0]["to_status"] == "drafted"
    assert events[1]["from_status"] == "drafted" and events[1]["to_status"] == "approved"
    assert all(e["actor"] == "user" for e in events)


async def test_events_hidden_from_other_users(api):
    client, _ = api
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-b")
    try:
        r = await client.get("/applications/app-1/events")
        assert r.status_code == 404
    finally:
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-a")


# ---------------------------------------------------------------- §10 headers/CORS

async def test_security_headers_present(api):
    client, _ = api
    r = await client.get("/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert r.headers["Referrer-Policy"] == "no-referrer"


async def test_cors_allowlisted_origin_reflected(api):
    client, _ = api
    r = await client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"


async def test_cors_rejects_unknown_origin(api):
    client, _ = api
    r = await client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


# ---------------------------------------------------------------- §3 JWT secret

def test_production_refuses_default_jwt_secret():
    """ENV=production with the shipped default secret must fail at import."""
    import os
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if k != "ENV"}
    env["ENV"] = "production"
    # Force the default explicitly: the developer's local .env must not
    # mask the check (env vars override dotenv in pydantic-settings).
    env["JWT_SECRET_KEY"] = "change-me-in-production-use-a-real-secret"
    proc = subprocess.run(
        [sys.executable, "-c", "import app.config"],
        capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__)),
        env=env, timeout=60,
    )
    assert proc.returncode != 0, "production import must fail with default secret"
    assert "JWT_SECRET_KEY" in (proc.stderr + proc.stdout)


def test_production_accepts_custom_jwt_secret():
    import os
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if k != "ENV"}
    env["ENV"] = "production"
    env["JWT_SECRET_KEY"] = "a-real-random-secret-value-1234567890"
    proc = subprocess.run(
        [sys.executable, "-c", "import app.config"],
        capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__)),
        env=env, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
