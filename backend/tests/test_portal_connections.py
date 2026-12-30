"""Connected-portals OAuth tests (aggregation Phases 2/13).

All provider calls run against mocks — the suite never needs real
credentials. Verifies: signed-state CSRF, code exchange, encrypted token
storage, refresh, revocation, disconnect, user isolation, and honest
capability reporting.
"""

from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401 -- register all tables
import app.api.portals as portals_api
from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models.portal import JobSourceConnection
from app.models.user import User
from app.services import portal_connections as pc
from app.services.token_crypto import decrypt_token, encrypt_token
from app.utils.dependencies import get_current_user

import time


@pytest.fixture
async def api(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
        s.add(User(id="user-b", email="b@t.t", hashed_password="x"))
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


# ---------------------------------------------------------------- token crypto

def test_token_crypto_roundtrip():
    token = "ya29.secret-token-value"
    sealed = encrypt_token(token)
    assert sealed != token
    assert "secret" not in sealed
    assert decrypt_token(sealed) == token
    assert encrypt_token(None) is None
    assert decrypt_token(None) is None
    assert decrypt_token("garbage-not-fernet") is None


# ---------------------------------------------------------------- state/CSRF

def test_state_roundtrip_and_csrf(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "test-client-id")
    p = pc.get_provider("linkedin")
    url, state = pc.build_authorization_url(p, "user-a", "http://cb")
    assert "client_id=" in url and "state=" in url
    assert pc.validate_state(state, p) == "user-a"

    # Tampered payload
    payload_b64, sig = state.rsplit(".", 1)
    tampered = (payload_b64[:-4] + "AAAA") + "." + sig
    with pytest.raises(pc.PortalStateError):
        pc.validate_state(tampered, p)
    # Tampered signature
    with pytest.raises(pc.PortalStateError):
        pc.validate_state(payload_b64 + "." + ("0" * len(sig)), p)
    # Wrong provider
    with pytest.raises(pc.PortalStateError):
        pc.validate_state(state, pc.get_provider("indeed"))
    # Garbage
    with pytest.raises(pc.PortalStateError):
        pc.validate_state("nonsense", p)
    with pytest.raises(pc.PortalStateError):
        pc.validate_state("", p)


def test_state_expiry(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "test-client-id")
    p = pc.get_provider("linkedin")
    _, state = pc.build_authorization_url(p, "user-a", "http://cb")
    real_time = time.time
    monkeypatch.setattr(pc.time, "time", lambda: real_time() + pc.STATE_TTL_SECONDS + 5)
    with pytest.raises(pc.PortalStateError):
        pc.validate_state(state, p)


def test_authorization_url_requires_credentials(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "")
    p = pc.get_provider("linkedin")
    with pytest.raises(pc.PortalNotConfiguredError):
        pc.build_authorization_url(p, "user-a", "http://cb")


def test_provider_registry_honesty():
    """Connection must never imply job access the provider does not grant."""
    linkedin = pc.get_provider("linkedin")
    assert linkedin.supports_job_retrieval is False
    assert linkedin.supports_saved_jobs_sync is False
    assert linkedin.scopes == ["openid", "profile", "email"]  # identity only
    for name in ("indeed", "naukri"):
        p = pc.get_provider(name)
        assert p.authorization_url is None  # no candidate OAuth program
        assert p.supports_job_retrieval is False
    catalog = {c["provider"]: c for c in pc.provider_catalog()}
    assert catalog["linkedin"]["capabilities"]["job_retrieval"] is False
    assert catalog["linkedin"]["capabilities"]["authenticate"] is True
    assert catalog["naukri"]["connectable"] is False


# ---------------------------------------------------------------- API flows

async def test_list_portals_shows_honest_statuses(api):
    client, Session = api
    r = await client.get("/portals")
    assert r.status_code == 200
    body = r.json()
    by_provider = {p["provider"]: p for p in body["portals"]}
    assert by_provider["linkedin"]["status"] == "not_connected"
    assert by_provider["linkedin"]["capabilities"]["job_retrieval"] is False
    assert by_provider["naukri"]["capabilities"]["authenticate"] is False


async def test_connect_naukri_returns_pending_not_fake(api):
    client, Session = api
    r = await client.post("/portals/naukri/connect")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "pending_authorization"
    assert body.get("authorization_url") is None
    assert body["alternatives"]
    # nothing was persisted as connected
    async with Session() as s:
        rows = (await s.execute(select(JobSourceConnection))).scalars().all()
        assert rows == []


async def test_connect_linkedin_requires_client_id(api, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "")
    client, _ = api
    r = await client.post("/portals/linkedin/connect")
    assert r.status_code == 400
    assert "LINKEDIN_CLIENT_ID" in r.json()["detail"]


async def test_connect_linkedin_builds_oauth_url(api, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "test-client-id")
    client, _ = api
    r = await client.post("/portals/linkedin/connect")
    assert r.status_code == 200
    body = r.json()
    assert body["authorization_url"].startswith("https://www.linkedin.com/oauth/v2/authorization")
    assert "state=" in body["authorization_url"]


async def test_callback_success_stores_encrypted_token(api, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "id")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "secret")
    client, Session = api

    _, state = pc.build_authorization_url(pc.get_provider("linkedin"), "user-a", "http://cb")

    async def fake_exchange(provider, code, redirect_uri):
        assert provider.name == "linkedin"
        return {"access_token": "at-secret", "refresh_token": "rt-secret", "expires_in": 3600}

    monkeypatch.setattr(portals_api, "exchange_code", fake_exchange)
    r = await client.get(f"/portals/linkedin/callback?code=abc&state={state}")
    assert r.status_code == 200, r.text
    body = r.json()
    # Honesty: member OAuth does not grant job data.
    assert body["status"] == "connected_no_job_access"
    assert body["connected"] is True
    # tokens stored encrypted, never returned
    assert "at-secret" not in r.text
    async with Session() as s:
        conn = (await s.execute(select(JobSourceConnection))).scalar_one()
        assert conn.provider == "linkedin"
        assert conn.user_id == "user-a"
        assert "at-secret" not in (conn.access_token_encrypted or "")
        assert decrypt_token(conn.access_token_encrypted) == "at-secret"
        assert decrypt_token(conn.refresh_token_encrypted) == "rt-secret"
        assert conn.status == "connected_no_job_access"


async def test_callback_rejects_bad_state(api, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "id")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "secret")
    client, Session = api

    async def boom(*a, **k):  # noqa: ANN002
        raise AssertionError("exchange must not run for invalid state")

    monkeypatch.setattr(pc, "exchange_code", boom)
    r = await client.get("/portals/linkedin/callback?code=abc&state=tampered.bogus")
    assert r.status_code == 400
    async with Session() as s:
        rows = (await s.execute(select(JobSourceConnection))).scalars().all()
        assert rows == []


async def test_callback_provider_error_surfaces(api):
    client, _ = api
    r = await client.get("/portals/linkedin/callback?code=x&state=y&error=user_cancelled")
    assert r.status_code == 400
    assert "user_cancelled" in r.json()["detail"]


async def test_disconnect_revokes_and_clears_tokens(api, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "id")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "secret")
    client, Session = api

    _, state = pc.build_authorization_url(pc.get_provider("linkedin"), "user-a", "http://cb")

    async def fake_exchange(provider, code, redirect_uri):
        return {"access_token": "at", "expires_in": 10}

    monkeypatch.setattr(
        portals_api, "exchange_code", fake_exchange
    )
    await client.get(f"/portals/linkedin/callback?code=abc&state={state}")

    revoked = []

    async def fake_revoke(provider, token):
        revoked.append((provider.name, token))
        return True

    monkeypatch.setattr(portals_api, "revoke_token", fake_revoke)
    r = await client.post("/portals/linkedin/disconnect")
    assert r.status_code == 200
    assert r.json()["status"] == "disconnected"
    assert revoked and revoked[0][0] == "linkedin" and revoked[0][1] == "at"
    async with Session() as s:
        conn = (await s.execute(select(JobSourceConnection))).scalar_one()
        assert conn.status == "disconnected"
        assert conn.access_token_encrypted is None
        assert conn.refresh_token_encrypted is None


async def test_disconnect_user_isolation(api, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "id")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "secret")
    client, Session = api

    _, state = pc.build_authorization_url(pc.get_provider("linkedin"), "user-a", "http://cb")
    monkeypatch.setattr(pc, "exchange_code", lambda p, c, r: {"access_token": "at"})
    await client.get(f"/portals/linkedin/callback?code=abc&state={state}")

    # user-b has no connection: same indistinguishable 404 contract
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-b")
    r = await client.post("/portals/linkedin/disconnect")
    assert r.status_code == 404
    # user-b cannot even see the connection exists
    r = await client.get("/portals/linkedin/status")
    assert r.status_code == 200
    assert r.json()["connected"] is False
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="user-a")


async def test_refresh_flow(api, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "id")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "secret")
    client, Session = api

    _, state = pc.build_authorization_url(pc.get_provider("linkedin"), "user-a", "http://cb")

    async def fake_exchange(provider, code, redirect_uri):
        return {"access_token": "at-1", "refresh_token": "rt", "expires_in": 10}

    monkeypatch.setattr(
        portals_api, "exchange_code", fake_exchange
    )
    await client.get(f"/portals/linkedin/callback?code=abc&state={state}")

    async def fake_refresh(provider, refresh_token):
        assert refresh_token == "rt"
        return {"access_token": "at-2", "expires_in": 3600}

    monkeypatch.setattr(portals_api, "refresh_access_token", fake_refresh)
    r = await client.post("/portals/linkedin/refresh")
    assert r.status_code == 200
    assert "at-1" not in r.text
    async with Session() as s:
        conn = (await s.execute(select(JobSourceConnection))).scalar_one()
        assert decrypt_token(conn.access_token_encrypted) == "at-2"
        # refresh token preserved when the response omits it
        assert decrypt_token(conn.refresh_token_encrypted) == "rt"


async def test_refresh_without_connection_404(api):
    client, _ = api
    r = await client.post("/portals/linkedin/refresh")
    assert r.status_code == 404


async def test_unknown_provider_404(api):
    client, _ = api
    assert (await client.post("/portals/nope/connect")).status_code == 404
    assert (await client.get("/portals/nope/status")).status_code == 404
