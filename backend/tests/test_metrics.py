"""Phase 4.5: /metrics endpoint, Prometheus rendering, X-Request-Id."""

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.database import Base
from app.main import app
from app.utils import metrics


class TestRenderPrometheus:
    def setup_method(self):
        metrics.reset()

    def test_empty_registry_is_valid_exposition(self):
        out = metrics.render_prometheus()
        assert "skillgraph_requests_total" in out
        assert "# TYPE skillgraph_requests_total counter" in out
        assert "# TYPE skillgraph_request_duration_seconds histogram" in out

    def test_counter_and_histogram_labels(self):
        metrics.observe_request("GET", "/health", 200, 0.012)
        metrics.observe_request("GET", "/health", 200, 0.3)
        metrics.observe_request("POST", "/api/v1/auth/login", 429, 0.001)
        out = metrics.render_prometheus()
        assert 'skillgraph_requests_total{method="GET",route="/health",status="200"} 2' in out
        assert 'status="429"' in out
        # 0.012 falls in le=0.05; 0.3 in le=0.5; both counted in +Inf.
        assert 'skillgraph_request_duration_seconds_bucket{route="/health",le="0.05"} 1' in out
        assert 'skillgraph_request_duration_seconds_bucket{route="/health",le="0.5"} 2' in out
        assert 'skillgraph_request_duration_seconds_count{route="/health"} 2' in out

    def test_sum_accumulates_seconds(self):
        metrics.observe_request("GET", "/x", 200, 0.25)
        metrics.observe_request("GET", "/x", 200, 0.75)
        out = metrics.render_prometheus()
        assert 'skillgraph_request_duration_seconds_sum{route="/x"} 1.000000' in out

    def test_reset_clears(self):
        metrics.observe_request("GET", "/x", 200, 0.01)
        metrics.reset()
        out = metrics.render_prometheus()
        assert 'route="/x"' not in out


async def test_metrics_endpoint_serves_prometheus_text():
    metrics.reset()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/metrics")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/plain")
        assert "skillgraph_requests_total" in r.text
        # The in-flight scrape isn't counted yet (renders before the
        # middleware records it) — the next scrape shows the first one.
        r2 = await client.get("/metrics")
        assert 'route="/metrics"' in r2.text


async def test_request_id_header_minted_and_echoed():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/health")
        minted = r.headers.get("x-request-id")
        assert minted  # minted when absent
        r2 = await client.get("/health", headers={"X-Request-Id": "corr-42"})
        assert r2.headers.get("x-request-id") == "corr-42"  # honored
