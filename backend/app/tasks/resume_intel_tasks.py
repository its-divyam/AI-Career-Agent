"""Celery tasks for resume intelligence (Phase: background processing).

Heavy work — OCR, LLM parsing, third-party providers, semantic analysis —
runs off the request path. Tasks own their DB session (workers are separate
processes) and always include ``user_id`` in their result so the existing
``/tasks/{task_id}`` ownership check works.

Progress states are published via ``update_state`` with the pipeline stage
names: EXTRACTING → PARSING → VALIDATING → ANALYZING → completed.
"""

from __future__ import annotations

import asyncio
import logging

from app.config import settings
from app.database import async_session as _default_session_maker
from app.tasks.analysis_tasks import _run_coro, session_maker  # reuse helpers
from app.tasks.celery_app import celery_app

logger = logging.getLogger("skillgraph.resume_intel_tasks")


@celery_app.task(bind=True, name="career.reparse_resume")
def reparse_resume_task(self, user_id: str, resume_id: str, use_llm: bool = True) -> dict:
    async def _run() -> dict:
        from app.services.resume_intel import reparse_resume

        async with session_maker() as session:
            try:
                self.update_state(state="EXTRACTING", meta={"user_id": user_id, "stage": "EXTRACTING"})
                result = await reparse_resume(
                    session, user_id=user_id, resume_id=resume_id, use_llm=use_llm,
                )
                await session.commit()
                return {"user_id": user_id, "resume_id": resume_id, **result}
            except Exception:
                await session.rollback()
                raise

    return _run_coro(_run())


@celery_app.task(bind=True, name="career.ats_analyze")
def ats_analyze_task(
    self,
    user_id: str,
    resume_id: str,
    job_id: str | None = None,
    job_title: str | None = None,
    job_description: str | None = None,
    use_llm: bool = True,
    use_semantic: bool = True,
) -> dict:
    async def _run() -> dict:
        from app.services.resume_intel import analyze_ats

        async with session_maker() as session:
            try:
                self.update_state(state="ANALYZING", meta={"user_id": user_id, "stage": "ANALYZING"})
                result = await analyze_ats(
                    session, user_id=user_id, resume_id=resume_id,
                    job_id=job_id, job_title=job_title, job_description=job_description,
                    use_llm=use_llm, use_semantic=use_semantic,
                )
                await session.commit()
                return {"user_id": user_id, "resume_id": resume_id, **result}
            except Exception:
                await session.rollback()
                raise

    return _run_coro(_run())


@celery_app.task(bind=True, name="career.quality_analyze")
def quality_analyze_task(self, user_id: str, resume_id: str) -> dict:
    async def _run() -> dict:
        from app.services.resume_intel import analyze_quality

        async with session_maker() as session:
            try:
                self.update_state(state="ANALYZING", meta={"user_id": user_id, "stage": "ANALYZING"})
                result = await analyze_quality(session, user_id=user_id, resume_id=resume_id)
                await session.commit()
                return {"user_id": user_id, "resume_id": resume_id, **result}
            except Exception:
                await session.rollback()
                raise

    return _run_coro(_run())
