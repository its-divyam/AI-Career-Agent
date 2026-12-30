"""Source management + health information (Phase 2.4 / 6.4).

Credentials are environment-only and are never returned here — the API only
reports whether a source is configured (boolean).
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.services.job_sources import (
    ADAPTERS,
    SOURCE_INFO,
    UNSUPPORTED_PLATFORMS,
    get_adapter,
    source_catalog,
)
from app.services.preferences import (
    effective_preferences,
    get_or_create_preferences,
)
from app.services.source_health import source_health_summary
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/sources", tags=["sources"])


class SourceToggleRequest(BaseModel):
    enabled: bool


def _merged_sources(catalog: list[dict], health: dict[str, dict], enabled: set[str]) -> list[dict]:
    merged: list[dict] = []
    for info in catalog:
        name = info["name"]
        h = health.get(name, {})
        fetchable = bool(info.get("supports_auto_fetch"))
        merged.append({
            **info,
            "enabled": (name in enabled) if fetchable else False,
            "last_run": h.get("last_run"),
            "last_run_at": h.get("last_run_at"),
            "last_success_at": h.get("last_success_at"),
            "last_failure_at": h.get("last_failure_at"),
            "last_error": h.get("last_error"),
            "jobs_fetched_total": h.get("jobs_fetched_total", 0),
            "jobs_normalized_total": h.get("jobs_normalized_total", 0),
            "jobs_stored_total": h.get("jobs_stored_total", 0),
            "jobs_rejected_total": h.get("jobs_rejected_total", 0),
            "rate_limit_events": h.get("rate_limit_events", 0),
            "error_count": h.get("error_count", 0),
            "avg_duration_ms": h.get("avg_duration_ms"),
        })
    return merged


@router.get("")
async def list_sources(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    pref = await get_or_create_preferences(db, user.id)
    prefs = effective_preferences(pref)
    enabled = set(prefs.get("enabled_sources") or [])
    health = await source_health_summary(db, user.id)
    sources = _merged_sources(source_catalog(), health, enabled)
    return {
        "sources": sources,
        "enabled_sources": sorted(enabled),
        "fetchable_sources": [
            name for name, adapter in ADAPTERS.items() if adapter.supports_auto_fetch
        ],
        "unsupported_platforms": list(UNSUPPORTED_PLATFORMS.keys()),
    }


@router.patch("/{source_name}")
async def toggle_source(
    source_name: str,
    body: SourceToggleRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    name = source_name.strip().lower()
    adapter = ADAPTERS.get(name)
    if adapter is None:
        known = name in SOURCE_INFO
        if not known:
            raise HTTPException(status_code=404, detail="Source not found")
        raise HTTPException(
            status_code=400,
            detail=f"{name} has no legitimate automated integration; use manual/email import instead",
        )
    if not adapter.supports_auto_fetch:
        if adapter.kind == "pending_authorization":
            raise HTTPException(
                status_code=400,
                detail=(
                    f"{name} is awaiting provider authorization; use manual/email "
                    "import until a partner API is available"
                ),
            )
        raise HTTPException(
            status_code=400,
            detail=f"{name} is an import channel and is always available via /jobs/import",
        )
    pref = await get_or_create_preferences(db, user.id)
    current = list(pref.enabled_sources or [])
    if body.enabled and name not in current:
        current.append(name)
    if not body.enabled:
        current = [s for s in current if s != name]
    pref.enabled_sources = current
    await db.flush()
    return {"source": name, "enabled": body.enabled, "enabled_sources": current}


@router.get("/{source_name}/health")
async def source_health(
    source_name: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    name = source_name.strip().lower()
    catalog = {item["name"]: item for item in source_catalog()}
    if name not in catalog:
        raise HTTPException(status_code=404, detail="Source not found")
    health = await source_health_summary(db, user.id)
    entry = health.get(name, {})
    adapter = ADAPTERS.get(name)
    adapter_health = None
    if adapter is not None and adapter.supports_auto_fetch:
        adapter_health = await adapter.health_check()
    return {
        "source": name,
        "info": catalog[name],
        "adapter": adapter_health,
        "history": entry,
    }
