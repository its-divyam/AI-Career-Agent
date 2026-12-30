"""Shared drafting service used by the sync route AND the Celery task.

Single implementation so both paths behave identically. Delegates to the
Phase 4 application-prep pipeline (tailored resume, cover letter, answers,
verification, resume variant + PDF/DOCX) while preserving the legacy result
keys and human approval gate (status stays "drafted").
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.application_prep import (
    ApplicationNotFoundError,
    DraftNotAllowedError,
    DraftResumeNotParsedError,
    prepare_application_package,
)

__all__ = [
    "ApplicationNotFoundError",
    "DraftResumeNotParsedError",
    "DraftNotAllowedError",
    "run_and_persist_draft",
]


async def run_and_persist_draft(
    session: AsyncSession,
    *,
    user_id: str,
    application_id: str,
) -> dict:
    """Generate the full application package and persist drafts.

    Status stays "drafted" — the human approval gate (PATCH → approved)
    is unchanged. Commits are the caller's job.
    """
    return await prepare_application_package(
        session,
        user_id=user_id,
        application_id=application_id,
        allow_statuses=("drafted",),
        generate_documents=True,
    )
