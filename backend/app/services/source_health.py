"""Per-source health aggregation from JobSourceRun history (Phase 2/6)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.job import JobSourceRun

MAX_RUNS_PER_SOURCE = 100


async def source_health_summary(session: AsyncSession, user_id: str) -> dict[str, dict]:
    """Aggregate recent source-run telemetry per source for one user."""
    rows = (await session.execute(
        select(JobSourceRun)
        .where(JobSourceRun.user_id == user_id)
        .order_by(JobSourceRun.started_at.desc())
        .limit(1000)
    )).scalars().all()

    summary: dict[str, dict] = {}
    for run in rows:
        entry = summary.get(run.source)
        if entry is None:
            entry = {
                "runs": 0,
                "last_run": None,
                "last_run_at": None,
                "last_success_at": None,
                "last_failure_at": None,
                "last_error": None,
                "jobs_fetched_total": 0,
                "jobs_normalized_total": 0,
                "jobs_stored_total": 0,
                "jobs_rejected_total": 0,
                "rate_limit_events": 0,
                "error_count": 0,
                "durations": [],
            }
            summary[run.source] = entry
        if entry["runs"] >= MAX_RUNS_PER_SOURCE:
            continue
        entry["runs"] += 1
        started = run.started_at.isoformat() if run.started_at else None
        if entry["last_run_at"] is None:
            entry["last_run_at"] = started
            entry["last_run"] = {
                "status": run.status,
                "trigger": run.trigger,
                "started_at": started,
                "finished_at": run.finished_at.isoformat() if run.finished_at else None,
                "duration_ms": run.duration_ms,
                "jobs_fetched": run.jobs_fetched,
                "jobs_normalized": run.jobs_normalized,
                "jobs_inserted": run.jobs_inserted,
                "jobs_updated": run.jobs_updated,
                "jobs_duplicates": run.jobs_duplicates,
                "jobs_rejected": run.jobs_rejected,
                "rate_limited": run.rate_limited,
                "error_message": run.error_message,
            }
        if run.status in ("success", "partial") and entry["last_success_at"] is None:
            entry["last_success_at"] = run.finished_at.isoformat() if run.finished_at else started
        if run.status == "failed":
            entry["error_count"] += 1
            if entry["last_failure_at"] is None:
                entry["last_failure_at"] = run.finished_at.isoformat() if run.finished_at else started
                entry["last_error"] = run.error_message
        entry["jobs_fetched_total"] += int(run.jobs_fetched or 0)
        entry["jobs_normalized_total"] += int(run.jobs_normalized or 0)
        entry["jobs_stored_total"] += int(run.jobs_inserted or 0) + int(run.jobs_updated or 0)
        entry["jobs_rejected_total"] += int(run.jobs_rejected or 0)
        if run.rate_limited:
            entry["rate_limit_events"] += 1
        if run.duration_ms is not None:
            entry["durations"].append(int(run.duration_ms))

    out: dict[str, dict] = {}
    for source, entry in summary.items():
        durations = entry.pop("durations")
        entry["avg_duration_ms"] = round(sum(durations) / len(durations), 1) if durations else None
        out[source] = entry
    return out
