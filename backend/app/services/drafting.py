"""Shared drafting service used by the sync route AND the Celery task.

Single implementation so both paths behave identically.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.application_agent import generate_application_draft
from app.models.application import Application
from app.models.job import Job
from app.models.resume import Resume


class ApplicationNotFoundError(ValueError):
    pass


class DraftResumeNotParsedError(ValueError):
    pass


class DraftNotAllowedError(ValueError):
    def __init__(self, status: str):
        self.status = status
        super().__init__(f"Drafting is only allowed while status is 'drafted' (got '{status}')")


async def run_and_persist_draft(
    session: AsyncSession,
    *,
    user_id: str,
    application_id: str,
) -> dict:
    """Generate cover letter + tailored resume and persist them as drafts.

    Status stays "drafted" — the human approval gate (PATCH → approved)
    is unchanged. Commits are the caller's job.
    """
    result = await session.execute(
        select(Application).where(
            Application.id == application_id, Application.user_id == user_id
        )
    )
    app = result.scalar_one_or_none()
    if app is None:
        raise ApplicationNotFoundError(application_id)
    if app.status != "drafted":
        raise DraftNotAllowedError(app.status)

    resume = (
        await session.execute(
            select(Resume).where(Resume.id == app.resume_id, Resume.user_id == user_id)
        )
    ).scalar_one_or_none()
    if resume is None or not resume.parsed_json:
        raise DraftResumeNotParsedError(application_id)

    job = (
        await session.execute(select(Job).where(Job.id == app.job_id))
    ).scalar_one_or_none()
    if job is None:
        raise ApplicationNotFoundError(application_id)

    draft = await generate_application_draft(
        {
            "title": job.title,
            "company": job.company,
            "raw_description": job.raw_description,
            "structured_requirements": job.structured_requirements,
        },
        resume.parsed_json,
    )

    app.draft_cover_letter = draft["cover_letter"]
    app.draft_resume_json = draft["tailored_resume"]
    await session.flush()

    return {
        "application_id": str(app.id),
        "status": app.status,
        "method": draft["method"],
        "draft_cover_letter": app.draft_cover_letter,
        "draft_resume": app.draft_resume_json,
    }
