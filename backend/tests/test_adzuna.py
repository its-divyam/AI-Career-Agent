"""Phase 4.6: env-gated Adzuna adapter — skip-without-credentials + parsing."""

import httpx
import pytest

from app.config import settings
from app.services.job_sources import (
    SOURCES,
    _search_adzuna,
    adzuna_configured,
    search_external,
)


class TestConfigGate:
    def test_adzuna_in_sources(self):
        assert "adzuna" in SOURCES

    def test_configured_reflects_env(self, monkeypatch):
        monkeypatch.setattr(settings, "ADZUNA_APP_ID", "")
        monkeypatch.setattr(settings, "ADZUNA_APP_KEY", "")
        assert adzuna_configured() is False
        monkeypatch.setattr(settings, "ADZUNA_APP_ID", "id")
        assert adzuna_configured() is False  # key still missing
        monkeypatch.setattr(settings, "ADZUNA_APP_KEY", "key")
        assert adzuna_configured() is True


class TestSearchExternalGate:
    @pytest.mark.asyncio
    async def test_default_fanout_skips_adzuna_without_keys(self, monkeypatch):
        monkeypatch.setattr(settings, "ADZUNA_APP_ID", "")
        monkeypatch.setattr(settings, "ADZUNA_APP_KEY", "")

        called: list[str] = []

        async def fake_adapter(source):
            called.append(source)
            return []

        class FakeClient:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def get(self, url, **k):
                raise RuntimeError("network should not be hit in this test")

        monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
        # Every adapter errors out instantly (FakeClient.get raises) — that
        # is fine; the point is adzuna never appears in errors or results.
        out = await search_external(keywords="python", limit=5)
        assert "adzuna" not in out["errors"]

    @pytest.mark.asyncio
    async def test_explicit_request_without_keys_returns_config_error(self, monkeypatch):
        monkeypatch.setattr(settings, "ADZUNA_APP_ID", "")
        monkeypatch.setattr(settings, "ADZUNA_APP_KEY", "")

        class FakeClient:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def get(self, *a, **k):
                raise AssertionError("must not hit the network")

        monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
        out = await search_external(keywords="python", sources=["adzuna"])
        assert out["results"] == []
        assert "not configured" in out["errors"]["adzuna"]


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


class TestAdzunaParsing:
    @pytest.mark.asyncio
    async def test_normalizes_payload(self, monkeypatch):
        monkeypatch.setattr(settings, "ADZUNA_APP_ID", "id")
        monkeypatch.setattr(settings, "ADZUNA_APP_KEY", "key")
        payload = {"results": [{
            "id": 42,
            "title": "Python Developer",
            "description": "<p>Build APIs</p>",
            "company": {"display_name": "Acme Ltd"},
            "location": {"display_name": "London"},
            "created": "2026-10-01T10:00:00Z",
            "salary_min": 50000,
            "salary_max": 70000,
            "redirect_url": "https://example.com/job/42",
        }]}
        out = await _search_adzuna(_fake_client(payload), "python", "london", 10)
        assert len(out) == 1
        j = out[0]
        assert j["source"] == "adzuna"
        assert j["external_id"] == "42"
        assert j["company"] == "Acme Ltd"
        assert j["location"] == "London"
        assert j["salary_min"] == 50000.0
        assert j["url"] == "https://example.com/job/42"
        assert j["description"] == "Build APIs"

    @pytest.mark.asyncio
    async def test_missing_fields_tolerated(self, monkeypatch):
        monkeypatch.setattr(settings, "ADZUNA_APP_ID", "id")
        monkeypatch.setattr(settings, "ADZUNA_APP_KEY", "key")
        # Legal-notice style entry without id, plus a title-less one.
        payload = {"results": [
            {"id": None, "title": "Nope"},
            {"id": 7, "title": "", "description": "x"},
            {"id": 8, "title": "Data Engineer"},
        ]}
        out = await _search_adzuna(_fake_client(payload), "", "", 10)
        assert [j["external_id"] for j in out] == ["8"]
        assert out[0]["company"] is None
        assert out[0]["salary_min"] is None

    @pytest.mark.asyncio
    async def test_http_error_propagates_to_partial_failure(self, monkeypatch):
        """A 401 from Adzuna lands in errors, never sinks other sources."""
        monkeypatch.setattr(settings, "ADZUNA_APP_ID", "id")
        monkeypatch.setattr(settings, "ADZUNA_APP_KEY", "key")

        class DeadClient:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def get(self, url, **k):
                if "adzuna" in url:
                    raise httpx.HTTPStatusError(
                        "401", request=None, response=None
                    )
                raise RuntimeError("other source down too")

        monkeypatch.setattr(httpx, "AsyncClient", DeadClient)
        out = await search_external(keywords="python", sources=["adzuna", "remotive"])
        assert "adzuna" in out["errors"]
        assert "remotive" in out["errors"]
        assert out["results"] == []
