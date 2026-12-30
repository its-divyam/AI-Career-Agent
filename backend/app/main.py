import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.middleware import SlowAPIMiddleware
from slowapi.errors import RateLimitExceeded

from app.config import settings
from app.api import (
    auth,
    resume,
    resume_intel,
    skill_gap,
    health,
    jobs,
    applications,
    task_routes,
    reports,
    preferences,
    profile,
    discovery,
    sources,
    dashboard,
    notifications,
    portals,
)
from app.utils.limits import limiter
from app.utils import metrics

logger = logging.getLogger("skillgraph.access")
logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
# Always installed; enforcement is gated by limiter.enabled (env + runtime).
app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    # Env-driven (security.md §10) — a hardcoded localhost list silently
    # breaks real deployments and tempts people to allow "*".
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _route_pattern(request: Request) -> str:
    """Low-cardinality route label: the matched route path when known,
    else the raw path (health/middleware-unmatched)."""
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    return path or request.url.path


@app.middleware("http")
async def access_log_and_timing(request: Request, call_next):
    start = time.perf_counter()
    # Phase 4.5: correlation id — honor inbound, else mint one.
    request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:16]
    try:
        response = await call_next(request)
    except Exception:
        duration_s = time.perf_counter() - start
        metrics.observe_request(
            request.method, _route_pattern(request), 500, duration_s
        )
        logger.error(
            "%s %s -> 500 (%.1f ms) request_id=%s",
            request.method,
            request.url.path,
            duration_s * 1000,
            request_id,
        )
        raise
    duration_s = time.perf_counter() - start
    response.headers["X-Process-Time-Ms"] = f"{duration_s * 1000:.1f}"
    response.headers["X-Request-Id"] = request_id
    # Baseline security headers (security.md §10): the API returns JSON only,
    # so a strict CSP + no-sniff + frame-deny is safe for every response.
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault(
        "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
    )
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    metrics.observe_request(
        request.method, _route_pattern(request), response.status_code, duration_s
    )
    logger.info(
        "%s %s -> %s (%.1f ms) request_id=%s",
        request.method,
        request.url.path,
        response.status_code,
        duration_s * 1000,
        request_id,
    )
    return response


app.include_router(health.router)
app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(resume.router, prefix=settings.API_V1_PREFIX)
# Multi-segment intelligence routes first so they never shadow the
# single-segment /resumes/{resume_id} legacy routes.
app.include_router(resume_intel.router, prefix=settings.API_V1_PREFIX)
app.include_router(skill_gap.router, prefix=settings.API_V1_PREFIX)
app.include_router(jobs.router, prefix=settings.API_V1_PREFIX)
app.include_router(applications.router, prefix=settings.API_V1_PREFIX)
app.include_router(task_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(reports.router, prefix=settings.API_V1_PREFIX)
app.include_router(preferences.router, prefix=settings.API_V1_PREFIX)
app.include_router(profile.router, prefix=settings.API_V1_PREFIX)
app.include_router(discovery.router, prefix=settings.API_V1_PREFIX)
app.include_router(sources.router, prefix=settings.API_V1_PREFIX)
app.include_router(dashboard.router, prefix=settings.API_V1_PREFIX)
app.include_router(notifications.router, prefix=settings.API_V1_PREFIX)
app.include_router(portals.router, prefix=settings.API_V1_PREFIX)
