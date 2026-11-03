"""Phase 4.3: salary context — adapter extraction, persistence, API shape."""

import httpx
import pytest
from types import SimpleNamespace
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401 -- register all tables
from app.database import Base, get_db
from app.main import app
from app.models.job import Job
from app.models.user import User
from app.services.job_sources import (
    _parse_salary,
    _search_arbeitnow,
    _search_remoteok,
    _search_remotive,
)
from app.utils.dependencies import get_current_user


class TestParseSalary:
    def test_numeric_string_coerced(self):
        assert _parse_salary("120000") == 120000.0

    def test_float_passes(self):
        assert _parse_salary(80000.5) == 80000.5

    def test_zero_rejected(self):
        assert _parse_salary(0) is None

    def test_negative_rejected(self):
        assert _parse_salary(-5) is None

    def test_garbage_rejected(self):
        assert _parse_salary("competitive") is None

    def test_none_rejected(self):
        assert _parse_salary(None) is None


def _fake_client(payload) -> httpx.AsyncClient:
    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return payload

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, *a, **k):
            return FakeResponse()

    return FakeClient()


class TestAdapterSalaryExtraction:
    @pytest.mark.asyncio
    async def test_remotive_salary_fields(self):
        payload = {"jobs": [{
            "id": 1, "title": "AI Engineer", "company_name": "Acme",
            "candidate_required_location": "Worldwide",
            "description": "Build things", "url": "https://x", "publication_date": None,
            "salary_min": 90000, "salary_max": 130000, "salary_currency": "USD",
        }]}
        out = await _search_remotive(_fake_client(payload), "", "", 10)
        assert out[0]["salary_min"] == 90000.0
        assert out[0]["salary_max"] == 130000.0
        assert out[0]["salary_currency"] == "USD"

    @pytest.mark.asyncio
    async def test_remotive_missing_salary_is_none(self):
        payload = {"jobs": [{
            "id": 1, "title": "Engineer", "company_name": "Acme",
            "candidate_required_location": "Worldwide", "description": "x",
            "url": "https://x", "publication_date": None,
        }]}
        out = await _search_remotive(_fake_client(payload), "", "", 10)
        assert out[0]["salary_min"] is None
        assert out[0]["salary_max"] is None
        assert out[0]["salary_currency"] is None

    @pytest.mark.asyncio
    async def test_remoteok_salary_defaults_to_usd(self):
        payload = [{
            "id": "abc", "position": "Backend Dev", "company": "Acme",
            "location": "Remote", "description": "x", "url": "https://x",
            "date": None, "salary_min": 100000, "salary_max": 150000,
        }]
        out = await _search_remoteok(_fake_client(payload), "", "", 10)
        assert out[0]["salary_min"] == 100000.0
        assert out[0]["salary_currency"] == "USD"

    @pytest.mark.asyncio
    async def test_arbeitnow_has_no_salary_shape(self):
        """Arbeitnow exposes no salary fields; adapter must still emit the keys."""
        payload = {"data": [{
            "slug": "s1", "title": "Dev", "company_name": "Acme", "location": "Berlin",
            "description": "x", "remote": False, "tags": [], "posted_at": 0,
        }]}
        out = await _search_arbeitnow(_fake_client(payload), "", "", 10)
        assert out[0]["salary_min"] is None
        assert out[0]["salary_currency"] is None


# --- Endpoint/persistence tests --------------------------------------------


@pytest.fixture
async def api(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
        s.add(Job(id="job-old", source="manual", external_id="old", title="Legacy",
                  company=None, location=None))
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


async def test_import_persists_salary(api, monkeypatch):
    import app.api.jobs as jobs_api

    async def _fake_req(t, d):
        return ["Python"]

    monkeypatch.setattr(jobs_api, "job_requirements", _fake_req)
    client, Session = api

    r = await client.post("/jobs/external/import", json={
        "source": "remoteok", "external_id": "rk-1", "title": "Backend Dev",
        "company": "Acme", "location": "Remote", "description": "x",
        "salary_min": 100000, "salary_max": 150000, "salary_currency": "USD",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["salary_min"] == 100000.0
    assert body["salary_max"] == 150000.0
    assert body["salary_currency"] == "USD"

    # Detail endpoint round-trips it.
    detail = (await client.get(f"/jobs/{body['job_id']}")).json()
    assert detail["salary_min"] == 100000.0

    # List endpoint shows it.
    listed = (await client.get("/jobs")).json()
    row = next(j for j in listed if j["job_id"] == body["job_id"])
    assert row["salary_max"] == 150000.0


async def test_legacy_job_shows_no_salary(api, monkeypatch):
    import app.api.jobs as jobs_api

    async def _fake_req(t, d):
        return []

    monkeypatch.setattr(jobs_api, "job_requirements", _fake_req)
    client, _ = api
    detail = (await client.get("/jobs/job-old")).json()
    assert detail["salary_min"] is None
    assert detail["salary_max"] is None


async def test_manual_ingest_still_works_without_salary(api, monkeypatch):
    import app.api.jobs as jobs_api

    async def _fake_req(t, d):
        return ["SQL"]

    monkeypatch.setattr(jobs_api, "job_requirements", _fake_req)
    client, _ = api
    r = await client.post("/jobs/ingest", json={"title": "Data Engineer"})
    assert r.status_code == 200
    assert r.json()["salary_min"] is None
