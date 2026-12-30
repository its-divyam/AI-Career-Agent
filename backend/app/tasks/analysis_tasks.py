"""Celery tasks wrapping the shared services.

Tasks own their DB session (workers are separate processes) and return
JSON-serializable payloads that always include user_id for ownership
checks on the status endpoint.
"""

import asyncio
import concurrent.futures
import logging
from datetime import date, datetime, timezone

from app.config import settings
from app.database import async_session as _default_session_maker
from app.models.user import User
from app.services.analysis import run_and_persist_analysis
from app.services.daily_reports import generate_daily_report
from app.services.discovery import run_discovery_for_all_users
from app.services.drafting import run_and_persist_draft
from app.services.matching import run_and_persist_matches
from app.services.preferences import active_user_ids
from app.services.reports import generate_weekly_report
from app.tasks.celery_app import celery_app, local_date_for

logger = logging.getLogger("skillgraph.tasks")

# Indirection so tests can point tasks at a throwaway DB.
session_maker = _default_session_maker


def _run_coro(coro):
    """Drive a coroutine from sync task code.

    asyncio.run() in the common case; a fresh thread when already inside
    a running loop (eager .apply() in async tests).
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


@celery_app.task(bind=True, name="career.analyze_resume")
def analyze_resume_task(self, user_id: str, resume_id: str, target_role: str) -> dict:
    async def _run() -> dict:
        async with session_maker() as session:
            try:
                result = await run_and_persist_analysis(
                    session, user_id=user_id, resume_id=resume_id, target_role=target_role
                )
                await session.commit()
            except Exception:
                await session.rollback()
                raise
            return {"user_id": user_id, "resume_id": resume_id, **result}

    return _run_coro(_run())


@celery_app.task(bind=True, name="career.match_jobs")
def match_jobs_task(
    self,
    user_id: str,
    resume_id: str,
    job_id: str | None = None,
    top_n: int = 20,
) -> dict:
    async def _run() -> dict:
        async with session_maker() as session:
            try:
                result = await run_and_persist_matches(
                    session, user_id=user_id, resume_id=resume_id,
                    job_id=job_id, top_n=top_n,
                )
                await session.commit()
            except Exception:
                await session.rollback()
                raise
            return {"user_id": user_id, "resume_id": resume_id, **result}

    return _run_coro(_run())


@celery_app.task(bind=True, name="career.draft_application")
def draft_application_task(self, user_id: str, application_id: str) -> dict:
    async def _run() -> dict:
        async with session_maker() as session:
            try:
                result = await run_and_persist_draft(
                    session, user_id=user_id, application_id=application_id
                )
                await session.commit()
            except Exception:
                await session.rollback()
                raise
            return {"user_id": user_id, **result}

    return _run_coro(_run())


def _parse_task_date(value: str | None, tz_name: str | None) -> date:
    if value:
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        return date.fromisoformat(str(value))
    return local_date_for(tz_name)


@celery_app.task(
    bind=True,
    name="career.daily_job_discovery",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=3,
)
def daily_job_discovery_task(self, run_date: str | None = None) -> dict:
    """Beat-scheduled: run idempotent daily discovery for every active user.

    Scheduled runs use a per-user/per-day `run_key`, so broker/task retries
    or duplicate triggers skip already completed runs and recover stale
    running rows instead of duplicating work.
    """

    async def _run() -> dict:
        rd = _parse_task_date(run_date, settings.DAILY_DISCOVERY_TIMEZONE)
        now = datetime.now(timezone.utc)
        async with session_maker() as session:
            try:
                summary = await run_discovery_for_all_users(
                    session,
                    trigger="scheduled",
                    run_date=rd,
                    now=now,
                    commit=True,
                )
            except Exception:
                await session.rollback()
                raise
        logger.info(
            "daily job discovery finished date=%s users=%s succeeded=%s failed=%s skipped=%s",
            summary.get("run_date"),
            summary.get("user_count"),
            summary.get("succeeded"),
            summary.get("failed"),
            summary.get("skipped"),
        )
        return summary

    return _run_coro(_run())


@celery_app.task(
    bind=True,
    name="career.daily_reports",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=3,
)
def daily_reports_task(self, report_date: str | None = None) -> dict:
    """Beat-scheduled: upsert today's daily report for every active user.

    Idempotent: one DailyReport row per (user, report_date); re-running
    refreshes metrics instead of creating duplicates.
    """

    async def _run() -> dict:
        rd = _parse_task_date(report_date, settings.DAILY_DISCOVERY_TIMEZONE)
        now = datetime.now(timezone.utc)
        async with session_maker() as session:
            try:
                user_ids = await active_user_ids(session, require_resume=False)
            except Exception:
                await session.rollback()
                raise
            generated = failed = 0
            results: list[dict] = []
            for uid in user_ids:
                try:
                    report = await generate_daily_report(
                        session, user_id=uid, report_date=rd, now=now
                    )
                    await session.commit()
                    generated += 1
                    results.append({
                        "user_id": uid,
                        "status": "success",
                        "report_id": str(report.id),
                    })
                except Exception as exc:  # noqa: BLE001 — isolate per-user failures
                    await session.rollback()
                    failed += 1
                    logger.warning(
                        "daily report failed for user %s: %s", uid, str(exc)[:200]
                    )
                    results.append({
                        "user_id": uid,
                        "status": "failed",
                        "error": str(exc)[:200],
                    })
        logger.info(
            "daily reports finished date=%s users=%s generated=%s failed=%s",
            rd.isoformat(), len(user_ids), generated, failed,
        )
        return {
            "report_date": rd.isoformat(),
            "user_count": len(user_ids),
            "generated": generated,
            "failed": failed,
            "results": results,
        }

    return _run_coro(_run())


@celery_app.task(bind=True, name="career.weekly_reports")
def weekly_reports_task(self) -> dict:
    """Beat-scheduled: generate/refresh this week's report for every user."""

    async def _run() -> dict:
        from sqlalchemy import select

        async with session_maker() as session:
            user_ids = (await session.execute(select(User.id))).scalars().all()
            generated = 0
            for uid in user_ids:
                try:
                    await generate_weekly_report(session, user_id=uid)
                    await session.commit()
                    generated += 1
                except Exception:
                    await session.rollback()
            return {"user_count": len(user_ids), "generated": generated}

    return _run_coro(_run())
