"""Manual discovery triggers and discovery-run history (Phase 1)."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.job import DiscoveryRun, JobSourceRun
from app.models.user import User
from app.services.discovery import (
    NoParsedResumeError,
    run_discovery_for_user,
)
from app.utils.dependencies import get_current_user
from app.utils.limits import limiter

router = APIRouter(prefix="/discovery", tags=["discovery"])


def _run_summary(run: DiscoveryRun) -> dict:
    return {
        "run_id": str(run.id),
        "run_key": run.run_key,
        "run_date": run.run_date.isoformat() if run.run_date else None,
        "trigger": run.trigger,
        "status": run.status,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "stats": run.stats or {},
        "error": run.error,
    }


def _source_run_dict(sr: JobSourceRun) -> dict:
    return {
        "source_run_id": str(sr.id),
        "source": sr.source,
        "trigger": sr.trigger,
        "status": sr.status,
        "started_at": sr.started_at.isoformat() if sr.started_at else None,
        "finished_at": sr.finished_at.isoformat() if sr.finished_at else None,
        "duration_ms": sr.duration_ms,
        "jobs_fetched": sr.jobs_fetched,
        "jobs_normalized": sr.jobs_normalized,
        "jobs_inserted": sr.jobs_inserted,
        "jobs_updated": sr.jobs_updated,
        "jobs_duplicates": sr.jobs_duplicates,
        "jobs_rejected": sr.jobs_rejected,
        "rate_limited": sr.rate_limited,
        "error_message": sr.error_message,
    }


@router.post("/run")
@limiter.limit(settings.RATE_LIMIT_SEARCH)
async def trigger_discovery(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Run the discovery pipeline for the current user right now."""
    try:
        result = await run_discovery_for_user(db, user_id=user.id, trigger="manual")
    except NoParsedResumeError:
        raise HTTPException(
            status_code=400,
            detail="Upload and parse a resume before running job discovery",
        )
    return result


@router.get("/runs")
async def list_discovery_runs(
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.execute(
        select(DiscoveryRun)
        .where(DiscoveryRun.user_id == user.id)
        .order_by(DiscoveryRun.started_at.desc())
        .limit(limit)
    )).scalars().all()
    return [_run_summary(r) for r in rows]


@router.get("/latest")
async def latest_discovery_run(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    run = (await db.execute(
        select(DiscoveryRun)
        .where(DiscoveryRun.user_id == user.id)
        .order_by(DiscoveryRun.started_at.desc())
        .limit(1)
    )).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="No discovery runs yet")
    return _run_summary(run)


@router.get("/runs/{run_id}")
async def get_discovery_run(
    run_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    run = (await db.execute(
        select(DiscoveryRun).where(
            DiscoveryRun.id == run_id, DiscoveryRun.user_id == user.id
        )
    )).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="Discovery run not found")
    sources = (await db.execute(
        select(JobSourceRun)
        .where(JobSourceRun.discovery_run_id == run.id)
        .order_by(JobSourceRun.started_at.asc())
    )).scalars().all()
    return {**_run_summary(run), "sources": [_source_run_dict(s) for s in sources]}
