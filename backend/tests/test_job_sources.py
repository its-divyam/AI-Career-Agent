"""Unit tests for external job source adapters (no network — httpx stubbed)."""

from types import SimpleNamespace

import httpx
import pytest

import app.services.job_sources as js


REMOTIVE_PAYLOAD = {
    "jobs": [
        {
            "id": 101,
            "url": "https://remotive.example/j/101",
            "title": "Machine Learning Engineer",
            "company_name": "Acme <b>AI</b>",
            "candidate_required_location": "Worldwide",
            "publication_date": "2026-09-01T10:00:00",
            "description": "<p>Build <b>Python</b> pipelines.</p>",
        },
        {
            "id": 102,
            "url": "https://remotive.example/j/102",
            "title": "Sales Manager",
            "company_name": "SalesCo",
            "candidate_required_location": "US only",
            "publication_date": "not-a-date",
            "description": "Sell things",
        },
    ]
}

ARBEITNOW_PAYLOAD = {
    "data": [
        {
            "slug": "backend-dev-1",
            "company_name": "EuroSoft",
            "title": "Backend Developer",
            "description": "Node.js and SQL required",
            "location": "Berlin",
            "remote": False,
            "tags": ["backend", "node"],
            "posted_at": 1725148800,
        },
        {
            "slug": "remote-data-1",
            "company_name": "DataCorp",
            "title": "Data Analyst",
            "description": "Python, pandas",
            "location": "",
            "remote": True,
            "tags": ["data"],
            "posted_at": None,
        },
    ]
}

REMOTEOK_PAYLOAD = [
    {"legal": "notice, no id"},
    {
        "id": "9001",
        "position": "Senior React Developer",
        "company": "Reactify",
        "location": "Anywhere",
        "description": "TypeScript and React",
        "url": "https://remoteok.example/9001",
        "date": "2026-09-10T00:00:00.000Z",
        "tags": ["react", "typescript"],
    },
]


class StubResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}", request=None, response=None
            )

    def json(self):
        return self._payload


class StubClient:
    """Routes URL prefixes to canned payloads."""

    def __init__(self, routes):
        self.routes = routes

    async def get(self, url, params=None, headers=None):
        for prefix, payload in self.routes.items():
            if url.startswith(prefix):
                if isinstance(payload, Exception):
                    raise payload
                if isinstance(payload, tuple):
                    return StubResponse(payload[0], payload[1])
                return StubResponse(payload)
        raise httpx.RequestError(f"unexpected url {url}", request=None)


def _patch_client(monkeypatch, routes):
    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return StubClient(routes)

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(js, "httpx", SimpleNamespace(AsyncClient=FakeAsyncClient))


def test_strip_html():
    assert js.strip_html("<p>Hello <b>world</b></p>") == "Hello world"
    assert js.strip_html(None) == ""
    assert js.strip_html("a &amp; b") == "a & b"


async def test_remotive_adapter_normalizes_and_filters(monkeypatch):
    client = StubClient({"https://remotive.com": REMOTIVE_PAYLOAD})
    items = await js._search_remotive(client, "python", "", 10)
    assert len(items) == 2
    first = items[0]
    assert first["source"] == "remotive"
    assert first["external_id"] == "101"
    assert first["company"] == "Acme AI"
    assert first["description"] == "Build Python pipelines."
    assert first["posted_at"] is not None
    # Location filter drops the US-only job.
    worldwide = await js._search_remotive(client, "", "worldwide", 10)
    assert [i["external_id"] for i in worldwide] == ["101"]


async def test_arbeitnow_adapter_client_side_keyword_filter(monkeypatch):
    client = StubClient({"https://www.arbeitnow.com": ARBEITNOW_PAYLOAD})
    items = await js._search_arbeitnow(client, "node.js", "", 10)
    assert [i["external_id"] for i in items] == ["backend-dev-1"]
    assert items[0]["url"] == "https://www.arbeitnow.com/job/backend-dev-1"

    remote = await js._search_arbeitnow(client, "", "anywhere", 10)
    # remote=True jobs pass any location filter.
    assert [i["external_id"] for i in remote] == ["remote-data-1"]


async def test_remoteok_adapter_skips_legal_notice(monkeypatch):
    client = StubClient({"https://remoteok.com": REMOTEOK_PAYLOAD})
    items = await js._search_remoteok(client, "react", "", 10)
    assert [i["external_id"] for i in items] == ["9001"]
    assert items[0]["company"] == "Reactify"


async def test_search_external_partial_failure(monkeypatch):
    routes = {
        "https://remotive.com": REMOTIVE_PAYLOAD,
        "https://www.arbeitnow.com": RuntimeError("arbeitnow down"),
        "https://remoteok.com": REMOTEOK_PAYLOAD,
    }
    _patch_client(monkeypatch, routes)
    out = await js.search_external(keywords="", location="", limit=10)
    assert "arbeitnow down" in out["errors"]["arbeitnow"]
    sources = {r["source"] for r in out["results"]}
    assert sources == {"remotive", "remoteok"}


async def test_search_external_respects_limit(monkeypatch):
    _patch_client(
        monkeypatch,
        {"https://remotive.com": REMOTIVE_PAYLOAD, "https://remoteok.com": []},
    )
    out = await js.search_external(sources=["remotive"], limit=1)
    assert len(out["results"]) == 1
    assert out["errors"] == {}
