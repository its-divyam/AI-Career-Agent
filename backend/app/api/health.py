"""Health checks: DB / Redis / Ollama with short timeouts. Never 500s."""

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text

from app.config import settings
from app.database import engine
from app.utils import metrics
from app.utils.broker import broker_reachable

router = APIRouter(tags=["health"])


async def _check_database() -> str:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return "ok"
    except Exception as exc:  # noqa: BLE001
        return f"error: {str(exc)[:120]}"


async def _check_ollama() -> str:
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{settings.LLM_BASE_URL}/api/tags")
        return "ok" if resp.status_code == 200 else f"error: HTTP {resp.status_code}"
    except Exception:  # noqa: BLE001
        return "unreachable (LLM features will use fallbacks)"


@router.get("/health")
async def health():
    components = {
        "database": await _check_database(),
        "redis": "ok" if broker_reachable(timeout=1.0) else "unreachable (sync fallback active)",
        "ollama": await _check_ollama(),
    }
    if components["database"] != "ok":
        status = "degraded"
    elif components["redis"] != "ok" or components["ollama"] != "ok":
        status = "degraded"
    else:
        status = "ok"
    return {"status": status, "components": components}


@router.get("/metrics")
async def prometheus_metrics():
    """Phase 4.5: Prometheus text exposition (in-process counters/histograms)."""
    return PlainTextResponse(
        metrics.render_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


@router.get("/docs/openapi.json")
async def openapi_spec(request: Request):
    # Served from the live app — no static file to go stale or go missing.
    return JSONResponse(request.app.openapi())
