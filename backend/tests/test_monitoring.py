"""Monitoring surface tests: health checks, timing header, rate limiter toggle."""

from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.api.health as health_api
import app.models  # noqa: F401
from app.database import Base, get_db
from app.main import app
from app.utils.limits import limiter
from app.models.user import User
from app.utils.dependencies import get_current_user


@pytest.fixture
async def api(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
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
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()
    await engine.dispose()


async def test_health_reports_components_and_never_500s(api, monkeypatch):
    async def fake_ok():
        return "ok"

    async def fake_down():
        return "unreachable (LLM features will use fallbacks)"

    monkeypatch.setattr(health_api, "_check_database", fake_ok)
    monkeypatch.setattr(health_api, "_check_ollama", fake_down)
    monkeypatch.setattr(health_api, "broker_reachable", lambda timeout=1.0: False)

    r = await api.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "degraded"
    assert body["components"]["database"] == "ok"
    assert "sync fallback" in body["components"]["redis"]
    assert "fallbacks" in body["components"]["ollama"]


async def test_health_degraded_when_db_down(api, monkeypatch):
    async def fake_db_down():
        return "error: connection refused"

    monkeypatch.setattr(health_api, "_check_database", fake_db_down)
    monkeypatch.setattr(health_api, "_check_ollama", lambda: _ok())
    monkeypatch.setattr(health_api, "broker_reachable", lambda timeout=1.0: True)

    r = await api.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "degraded"


async def _ok():
    return "ok"


async def test_openapi_spec_route_is_served_dynamically(api):
    r = await api.get("/docs/openapi.json")
    assert r.status_code == 200
    assert "openapi" in r.json()


async def test_timing_header_present(api):
    r = await api.get("/health")
    assert "x-process-time-ms" in r.headers


async def test_rate_limiter_returns_429_when_enabled(api):
    was_enabled = limiter.enabled
    limiter.enabled = True
    try:
        hit_limit = False
        # Login carries an explicit @limiter.limit(10/minute) decorator.
        for _ in range(15):
            r = await api.post(
                "/api/v1/auth/login",
                json={"email": "nobody@example.com", "password": "wrong-password"},
            )
            if r.status_code == 429:
                hit_limit = True
                break
        assert hit_limit, "expected a 429 from the 10/minute login limit"
    finally:
        limiter.enabled = False
    assert was_enabled is False  # conftest keeps the suite limited-off by default
