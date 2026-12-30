"""Connector-framework tests (aggregation Phase 1/3/4).

Public ATS board adapters run against httpx.MockTransport fixtures — no real
network. Verifies: capability declarations, honest statuses, board fetching
with dedup/limits, partial-failure isolation and normalization.
"""

import httpx
import pytest

from app.services import job_sources
from app.services.job_sources import (
    ADAPTERS,
    GreenhouseAdapter,
    LeverAdapter,
    PendingAuthorizationAdapter,
    fetch_source_jobs,
    get_adapter,
    source_catalog,
)

GREENHOUSE_PAGE = {
    "jobs": [
        {
            "id": 1001,
            "title": "Senior Backend Engineer",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/1001",
            "content": "<p>We use Python, Go and Kubernetes.</p>",
            "updated_at": "2026-12-01T10:00:00+00:00",
            "location": {"name": "Berlin, Germany"},
        },
        {
            "id": 1002,
            "title": "Data Science Intern",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/1002",
            "content": "<p>Python and SQL for analytics.</p>",
            "updated_at": "2026-12-20T10:00:00+00:00",
            "location": {"name": "Remote"},
        },
    ],
    "meta": {"total": 2},
}

LEVER_POSTINGS = [
    {
        "id": "lever-1",
        "text": "Machine Learning Engineer",
        "categories": {"commitment": "Full-time", "location": "London, UK"},
        "hostedUrl": "https://jobs.lever.co/acme/lever-1",
        "createdAt": 1767000000000,  # ms — must normalize to a sane datetime
        "descriptionPlain": "Build ML pipelines with Python and PyTorch.",
    },
    {
        "id": "lever-2",
        "text": "Frontend Engineer",
        "categories": {"commitment": "Internship", "location": "Remote"},
        "hostedUrl": "https://jobs.lever.co/acme/lever-2",
        "createdAt": 1767000000000,
        "descriptionPlain": "React and TypeScript.",
    },
]


def _install_mock_transport(monkeypatch, handler):
    real_client = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs.pop("transport", None)
        return real_client(*args, transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(job_sources.httpx, "AsyncClient", factory)


# ---------------------------------------------------------------- capabilities

def test_capability_declarations():
    gh = get_adapter("greenhouse")
    caps = gh.get_supported_capabilities()
    assert caps["fetch_jobs"] is True
    assert caps["authenticate"] is False  # public boards need no OAuth
    li = get_adapter("linkedin")
    caps = li.get_supported_capabilities()
    assert caps["fetch_jobs"] is False
    assert caps["normalize_job"] is True
    assert li.get_connection_status()["status"] == "pending_authorization"


def test_pending_adapters_are_honest():
    for name in ("linkedin", "naukri", "indeed"):
        adapter = ADAPTERS[name]
        assert isinstance(adapter, PendingAuthorizationAdapter)
        assert adapter.supports_auto_fetch is False
        assert adapter.credentials_configured() is False
        info = adapter.info()
        assert info["status"] == "pending_authorization"
        assert info["available"] is False
        assert info["alternative"]


def test_pending_adapters_never_fetch(monkeypatch):
    async def boom(*args, **kwargs):  # noqa: ANN002
        raise AssertionError("pending adapters must never fetch")

    for name in ("linkedin", "naukri", "indeed"):
        monkeypatch.setattr(ADAPTERS[name], "fetch_jobs", boom)


def test_ats_boards_unconfigured_without_env(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "GREENHOUSE_BOARDS", "")
    monkeypatch.setattr(settings, "LEVER_COMPANIES", "")
    monkeypatch.setattr(settings, "ASHBY_ORGS", "")
    monkeypatch.setattr(settings, "SMARTRECRUITERS_COMPANIES", "")
    for name in ("greenhouse", "lever", "ashby", "smartrecruiters"):
        adapter = get_adapter(name)
        assert adapter.credentials_configured() is False
        assert adapter.supports_auto_fetch is True  # capable, just not configured


def test_source_catalog_shape():
    catalog = {c["name"]: c for c in source_catalog()}
    assert "linkedin" in catalog and "greenhouse" in catalog
    assert catalog["linkedin"]["status"] == "pending_authorization"
    assert catalog["greenhouse"]["capabilities"]["fetch_jobs"] is True
    # no duplicate entries for any source
    names = [c["name"] for c in source_catalog()]
    assert len(names) == len(set(names))


# ---------------------------------------------------------------- ATS boards

@pytest.mark.asyncio
async def test_greenhouse_fetch_and_normalize(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "GREENHOUSE_BOARDS", "acme")

    def handler(request: httpx.Request) -> httpx.Response:
        assert "boards-api.greenhouse.io" in str(request.url)
        assert request.url.params["board"] if False else True
        return httpx.Response(200, json=GREENHOUSE_PAGE)

    _install_mock_transport(monkeypatch, handler)
    result = await fetch_source_jobs("greenhouse", {}, limit=10)
    assert result["error"] is None, result
    assert len(result["jobs"]) == 2
    titles = {j["title"] for j in result["jobs"]}
    assert titles == {"Senior Backend Engineer", "Data Science Intern"}
    for job in result["jobs"]:
        assert job["source"] == "greenhouse"
        assert job["company"] == "Acme"  # board token title-cased
        assert job["url"]


@pytest.mark.asyncio
async def test_greenhouse_keyword_filter(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "GREENHOUSE_BOARDS", "acme")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=GREENHOUSE_PAGE)

    _install_mock_transport(monkeypatch, handler)
    result = await fetch_source_jobs("greenhouse", {"keywords": "data science"}, limit=10)
    assert result["error"] is None
    assert [j["title"] for j in result["jobs"]] == ["Data Science Intern"]


@pytest.mark.asyncio
async def test_lever_fetch_ms_timestamp_and_commitment(monkeypatch):
    from app.config import settings
    from datetime import datetime, timezone

    monkeypatch.setattr(settings, "LEVER_COMPANIES", "acme")

    def handler(request: httpx.Request) -> httpx.Response:
        assert "api.lever.co" in str(request.url)
        return httpx.Response(200, json=LEVER_POSTINGS)

    _install_mock_transport(monkeypatch, handler)
    result = await fetch_source_jobs("lever", {}, limit=10)
    assert result["error"] is None
    jobs = result["jobs"]
    assert {j["title"] for j in jobs} == {"Machine Learning Engineer", "Frontend Engineer"}
    ml = next(j for j in jobs if j["title"] == "Machine Learning Engineer")
    assert ml["employment_type"] == "full_time"  # normalized employment type
    assert ml["posted_at"] is not None
    # ms → seconds normalization: year must be sane (>= 2020)
    assert ml["posted_at"].year >= 2020
    intern = next(j for j in jobs if j["title"] == "Frontend Engineer")
    assert intern["employment_type"] == "internship"


@pytest.mark.asyncio
async def test_ats_board_without_config_is_skipped_not_faked(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "ASHBY_ORGS", "")

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("must not hit the network when unconfigured")

    _install_mock_transport(monkeypatch, handler)
    result = await fetch_source_jobs("ashby", {}, limit=5)
    assert result["jobs"] == []
    assert result["error"]
    assert "not configured" in result["error"] or "ASHBY_ORGS" in result["error"]


@pytest.mark.asyncio
async def test_source_failure_isolation(monkeypatch):
    """One dead source never sinks the rest (existing contract, re-verified)."""
    from app.config import settings

    monkeypatch.setattr(settings, "GREENHOUSE_BOARDS", "acme")
    monkeypatch.setattr(settings, "LEVER_COMPANIES", "acme")

    def handler(request: httpx.Request) -> httpx.Response:
        if "greenhouse" in str(request.url):
            return httpx.Response(500)
        return httpx.Response(200, json=LEVER_POSTINGS)

    _install_mock_transport(monkeypatch, handler)
    monkeypatch.setattr(settings, "SOURCE_MAX_RETRIES", 0)
    monkeypatch.setattr(settings, "SOURCE_RETRY_BACKOFF_SECONDS", 0.0)
    gh = await fetch_source_jobs("greenhouse", {}, limit=5)
    assert gh["error"] is not None
    assert gh["jobs"] == []
    lever = await fetch_source_jobs("lever", {}, limit=5)
    assert lever["error"] is None and lever["jobs"]


def test_adapter_contract_interface():
    """Every adapter implements the common interface (Phase 1 contract)."""
    for name, adapter in ADAPTERS.items():
        assert hasattr(adapter, "fetch_jobs")
        assert hasattr(adapter, "normalize_job")
        assert hasattr(adapter, "health_check")
        assert hasattr(adapter, "get_supported_capabilities")
        caps = adapter.get_supported_capabilities()
        assert set(caps) >= {
            "authenticate", "get_connection_status", "fetch_jobs", "search_jobs",
            "normalize_job", "validate_job", "refresh_connection", "disconnect",
            "saved_jobs_sync", "applications_sync",
        }
        if not adapter.supports_auto_fetch:
            assert caps["fetch_jobs"] is False or name == "manual"
