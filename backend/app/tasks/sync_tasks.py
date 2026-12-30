"""Aggregation-engine sync tasks (Phase 7).

Cadence defaults (never exceeding provider rate limits; per-source failure
isolation always applies):
  * ``career.sync_new_jobs``      — every SYNC_NEW_JOBS_EVERY_HOURS (default 6h)
  * ``career.verify_jobs``        — every SYNC_VERIFY_EVERY_HOURS (default 24h)
  * ``career.expire_jobs``        — daily

Idempotency: per-user sync runs carry a time-bucketed ``run_key`` so beat
retries never duplicate work. Catalog-level verification/expire tasks are
naturally idempotent (upsert + status refresh).
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone

from app.config import settings
from app.database import async_session as _default_session_maker
from app.services.discovery import run_discovery_for_all_users
from app.services.job_store import refresh_catalog_statuses
from app.services.job_sources import fetch_source_jobs, fetchable_source_names, get_adapter
from app.tasks.analysis_tasks import _run_coro, session_maker
from app.tasks.celery_app import celery_app

logger = logging.getLogger("skillgraph.sync_tasks")


def _sync_bucket(now: datetime) -> str:
    """Time-bucket key component for idempotent periodic sync runs."""
    hours = max(1, int(settings.SYNC_NEW_JOBS_EVERY_HOURS))
    bucket = (now.hour // hours) * hours
    return f"{now.date().isoformat()}T{bucket:02d}"


@celery_app.task(bind=True, name="career.sync_new_jobs", autoretry_for=(Exception,),
                 retry_backoff=True, retry_backoff_max=600, retry_jitter=True, max_retries=3)
def sync_new_jobs_task(self, now_iso: str | None = None) -> dict:
    """Incremental multi-source sync + AI matching for every active user.

    Same pipeline as daily discovery (fetch -> normalize -> dedup -> persist
    -> evaluate -> notify) on the shorter cadence.
    """
    now = datetime.now(timezone.utc)

    async def _run_impl() -> dict:
        run_key = f"sync:{_sync_bucket(now)}"
        async with session_maker() as session:
            try:
                summary = await run_discovery_for_all_users(
                    session,
                    trigger="scheduled",
                    now=now,
                    run_key=run_key,
                    per_source_limit=settings.SYNC_PER_SOURCE_LIMIT,
                    create_report=False,
                )
                await session.commit()
            except Exception:
                await session.rollback()
                raise
        logger.info(
            "new-job sync finished bucket=%s users=%s succeeded=%s failed=%s skipped=%s",
            run_key, summary.get("user_count"), summary.get("succeeded"),
            summary.get("failed"), summary.get("skipped"),
        )
        return summary

    return _run_coro(_run_impl())


@celery_app.task(bind=True, name="career.verify_jobs", autoretry_for=(Exception,),
                 retry_backoff=True, retry_backoff_max=600, retry_jitter=True, max_retries=3)
def verify_jobs_task(self) -> dict:
    """Verification pass: re-fetch each configured source (small limit) so
    stored listings get reconfirmed (last_checked_at refreshed) and changed
    postings are updated. One unavailable source never blocks the others."""
    async def _run() -> dict:
        results: list[dict] = []
        async with session_maker() as session:
            for source in fetchable_source_names():
                try:
                    adapter = get_adapter(source)
                except Exception:  # noqa: BLE001
                    continue
                if not adapter.credentials_configured():
                    results.append({"source": source, "status": "skipped"})
                    continue
                t0 = time.perf_counter()
                try:
                    fetched = await fetch_source_jobs(
                        source, {}, limit=settings.SYNC_PER_SOURCE_LIMIT
                    )
                    upserted = updated = duplicates = 0
                    from app.services.job_store import upsert_job

                    for record in fetched.get("jobs") or []:
                        try:
                            up = await upsert_job(session, record)
                        except Exception:  # noqa: BLE001 — per-record isolation
                            continue
                        upserted += 1
                        if up["status"] == "updated":
                            updated += 1
                        elif up["status"] == "duplicate":
                            duplicates += 1
                    await session.commit()
                    results.append({
                        "source": source,
                        "status": "failed" if fetched.get("error") else "success",
                        "error": fetched.get("error"),
                        "jobs_fetched": fetched.get("jobs") and len(fetched["jobs"]) or 0,
                        "updated": updated,
                        "duplicates": duplicates,
                        "duration_ms": int((time.perf_counter() - t0) * 1000),
                    })
                except Exception as exc:  # noqa: BLE001 — source isolation
                    await session.rollback()
                    results.append({
                        "source": source, "status": "failed", "error": str(exc)[:200],
                    })
        logger.info(
            "job verification finished sources=%s failed=%s",
            len(results), sum(1 for r in results if r.get("status") == "failed"),
        )
        return {"results": results}

    return _run_coro(_run())


@celery_app.task(bind=True, name="career.expire_jobs")
def expire_jobs_task(self) -> dict:
    """Daily expiry/staleness sweep over the whole catalog (dates only —
    nothing is deleted; providers' retention windows are respected by
    keeping rows bounded via JOB_STALE_AFTER_DAYS status transitions)."""
    async def _run() -> dict:
        async with session_maker() as session:
            try:
                changed = await refresh_catalog_statuses(session)
                await session.commit()
                return {"changed": changed}
            except Exception:
                await session.rollback()
                raise

    return _run_coro(_run())
