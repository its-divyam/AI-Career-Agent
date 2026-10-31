"""Celery tasks wrapping the shared services.

Tasks own their DB session (workers are separate processes) and return
JSON-serializable payloads that always include user_id for ownership
checks on the status endpoint.
"""

import asyncio
import concurrent.futures

from app.database import async_session as _default_session_maker
from app.models.user import User
from app.services.analysis import run_and_persist_analysis
from app.services.drafting import run_and_persist_draft
from app.services.matching import run_and_persist_matches
from app.services.reports import generate_weekly_report
from app.tasks.celery_app import celery_app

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
