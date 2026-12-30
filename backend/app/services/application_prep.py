"""Unified application preparation pipeline (Phase 4).

`prepare_application_package` runs the full deterministic workflow for one
application owned by a user:

  1. generate tailored resume + cover letter (LLM optional, template fallback)
  2. generate deterministic answers for common application questions
  3. verify all generated content against the original resume
  4. persist draft fields on the Application (status stays unchanged)
  5. upsert a single ResumeVariant row per application (original resume untouched)
  6. upsert ApplicationAnswer rows preserving any user edits
  7. render resume PDF + DOCX into GENERATED_DOCS_DIR/<user_id>/

Never changes Application.status and never submits anything: the explicit
human approval gate remains in the applications API.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.application_agent import generate_application_draft
from app.models.application import Application, ApplicationAnswer, ResumeVariant
from app.models.job import Job
from app.models.resume import Resume
from app.services.application_answers import (
    apply_verification_statuses,
    generate_application_answers,
    serialize_answer,
)
from app.services.content_verification import verify_generated_content
from app.services.documents import (
    resolve_document_path,
    save_resume_documents,
    user_docs_dir,
    safe_component,
)
from app.services.preferences import effective_preferences, get_preferences
from app.services.profile import extract_candidate_profile


class ApplicationNotFoundError(ValueError):
    pass


class DraftResumeNotParsedError(ValueError):
    pass


class DraftNotAllowedError(ValueError):
    def __init__(self, status: str):
        self.status = status
        super().__init__(f"Drafting is only allowed while status is 'drafted' (got '{status}')")


class DraftVariantNotFoundError(ValueError):
    pass


def job_to_dict(job: Job) -> dict:
    return {
        "id": str(job.id),
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "raw_description": job.raw_description,
        "structured_requirements": job.structured_requirements or {},
        "url": job.url,
        "source": job.source,
        "work_mode": job.work_mode,
        "employment_type": job.employment_type,
        "domain": job.domain,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "salary_currency": job.salary_currency,
    }


def parsed_resume_for(resume: Resume | None) -> dict:
    if resume is None or not resume.parsed_json:
        return {}
    parsed = resume.parsed_json
    if isinstance(parsed, str):
        import json

        try:
            parsed = json.loads(parsed)
        except ValueError:
            return {}
    return parsed if isinstance(parsed, dict) else {}


def serialize_variant(variant: ResumeVariant) -> dict:
    return {
        "variant_id": str(variant.id),
        "application_id": str(variant.application_id) if variant.application_id else None,
        "resume_id": str(variant.resume_id),
        "resume_version": variant.resume_version,
        "job_id": str(variant.job_id),
        "target_title": variant.target_title,
        "target_company": variant.target_company,
        "tailored_data": variant.tailored_data,
        "tailoring_decisions": variant.tailoring_decisions,
        "verification": variant.verification,
        "generation_method": variant.generation_method,
        "approval_status": variant.approval_status,
        "has_pdf": bool(variant.pdf_path),
        "has_docx": bool(variant.docx_path),
        "pdf_path": variant.pdf_path,
        "docx_path": variant.docx_path,
        "created_at": variant.created_at.isoformat() if variant.created_at else None,
        "updated_at": variant.updated_at.isoformat() if variant.updated_at else None,
    }


async def _load_owned_application(
    session: AsyncSession, *, user_id: str, application_id: str
) -> tuple[Application, Resume, Job]:
    app = (await session.execute(
        select(Application).where(
            Application.id == application_id, Application.user_id == user_id
        )
    )).scalar_one_or_none()
    if app is None:
        raise ApplicationNotFoundError(application_id)
    resume = (await session.execute(
        select(Resume).where(Resume.id == app.resume_id, Resume.user_id == user_id)
    )).scalar_one_or_none()
    if resume is None or not resume.parsed_json:
        raise DraftResumeNotParsedError(application_id)
    job = (await session.execute(select(Job).where(Job.id == app.job_id))).scalar_one_or_none()
    if job is None:
        raise ApplicationNotFoundError(application_id)
    return app, resume, job


async def get_or_create_variant(
    session: AsyncSession,
    *,
    app: Application,
    resume: Resume,
    job: Job,
) -> ResumeVariant:
    variant = (await session.execute(
        select(ResumeVariant)
        .where(
            ResumeVariant.application_id == app.id,
            ResumeVariant.user_id == app.user_id,
        )
        .order_by(ResumeVariant.created_at.asc())
        .limit(1)
    )).scalar_one_or_none()
    if variant is None:
        variant = ResumeVariant(
            user_id=app.user_id,
            resume_id=resume.id,
            resume_version=resume.version,
            job_id=job.id,
            application_id=app.id,
            target_title=job.title,
            target_company=job.company,
            generation_method="template",
            approval_status="draft",
        )
        session.add(variant)
        await session.flush()
    return variant


async def prepare_application_package(
    session: AsyncSession,
    *,
    user_id: str,
    application_id: str,
    allow_statuses: tuple[str, ...] = ("drafted",),
    generate_documents: bool = True,
) -> dict:
    """Run full application prep and persist drafts/answers/variant/docs.

    Commits are the caller's responsibility.
    """
    app, resume, job = await _load_owned_application(
        session, user_id=user_id, application_id=application_id
    )
    if allow_statuses and app.status not in allow_statuses:
        raise DraftNotAllowedError(app.status)

    parsed = parsed_resume_for(resume)
    job_dict = job_to_dict(job)

    prefs_row = await get_preferences(session, user_id)
    prefs = effective_preferences(prefs_row)
    profile = extract_candidate_profile(parsed, prefs)

    draft = await generate_application_draft(job_dict, parsed)
    cover_letter = draft["cover_letter"]
    tailored_resume = draft["tailored_resume"]
    tailoring_decisions = draft["tailoring_decisions"]
    method = draft["method"]

    answers = generate_application_answers(
        job_dict, parsed, profile=profile, preferences=prefs
    )
    verification = verify_generated_content(
        tailored_resume=tailored_resume,
        cover_letter=cover_letter,
        answers=answers,
        original_resume=parsed,
        job=job_dict,
        method=method,
        profile=profile,
    )
    apply_verification_statuses(answers, verification.get("answer_statuses") or {})

    # Persist draft fields; status is NOT changed here.
    app.draft_cover_letter = cover_letter
    app.draft_resume_json = tailored_resume

    variant = await get_or_create_variant(session, app=app, resume=resume, job=job)
    variant.target_title = job.title
    variant.target_company = job.company
    variant.tailored_data = tailored_resume
    variant.tailoring_decisions = tailoring_decisions
    variant.verification = verification
    variant.generation_method = method
    variant.approval_status = "draft"
    variant.resume_version = resume.version
    await session.flush()

    if generate_documents:
        paths = save_resume_documents(user_id, str(variant.id), tailored_resume)
        variant.pdf_path = paths["pdf_path"]
        variant.docx_path = paths["docx_path"]

    # Upsert answers while preserving user-edited content.
    existing_rows = (await session.execute(
        select(ApplicationAnswer).where(
            ApplicationAnswer.application_id == app.id,
            ApplicationAnswer.user_id == user_id,
        )
    )).scalars().all()
    by_key = {row.question_key: row for row in existing_rows}
    persisted: list[ApplicationAnswer] = []
    for entry in answers:
        key = entry["question_key"]
        row = by_key.get(key)
        if row is None:
            row = ApplicationAnswer(
                application_id=app.id,
                user_id=user_id,
                question_key=key,
                question=entry["question"],
                generated_answer=entry["generated_answer"],
                is_user_edited=False,
                verification_status=entry.get("verification_status", "verified"),
                verification_notes=entry.get("verification_notes") or [],
                position=entry.get("position", 0),
            )
            session.add(row)
            persisted.append(row)
        else:
            row.question = entry["question"]
            row.generated_answer = entry["generated_answer"]
            row.position = entry.get("position", row.position or 0)
            if not row.is_user_edited:
                row.verification_status = entry.get("verification_status", "verified")
                row.verification_notes = entry.get("verification_notes") or []
            else:
                row.verification_status = "user_edited"
                if entry.get("verification_notes"):
                    row.verification_notes = entry["verification_notes"]
            persisted.append(row)
    await session.flush()
    persisted.sort(key=lambda r: (r.position or 0, r.question_key))

    return {
        "application_id": str(app.id),
        "status": app.status,
        "method": method,
        "draft_cover_letter": app.draft_cover_letter,
        "draft_resume": app.draft_resume_json,
        "cover_letter": cover_letter,
        "tailored_resume": tailored_resume,
        "tailoring_decisions": tailoring_decisions,
        "verification": verification,
        "answers": [serialize_answer(row) for row in persisted],
        "variant_id": str(variant.id),
        "documents": {
            "resume_pdf": variant.pdf_path,
            "resume_docx": variant.docx_path,
        },
    }


async def refresh_verification(
    session: AsyncSession,
    *,
    app: Application,
    resume: Resume,
    job: Job,
    variant: ResumeVariant | None = None,
) -> dict:
    """Re-run content verification after user edits to draft content/answers.

    Updates the stored verification report on the application's variant and
    refreshes verification statuses for non-user-edited answers.
    """
    parsed = parsed_resume_for(resume)
    job_dict = job_to_dict(job)
    prefs_row = await get_preferences(session, app.user_id)
    prefs = effective_preferences(prefs_row)
    profile = extract_candidate_profile(parsed, prefs)
    rows = (await session.execute(
        select(ApplicationAnswer)
        .where(ApplicationAnswer.application_id == app.id, ApplicationAnswer.user_id == app.user_id)
        .order_by(ApplicationAnswer.position.asc())
    )).scalars().all()
    answer_dicts = []
    for row in rows:
        generated = row.generated_answer
        if row.is_user_edited and row.edited_answer is not None:
            generated = row.edited_answer
        answer_dicts.append({
            "question_key": row.question_key,
            "question": row.question,
            "generated_answer": generated,
            "verification_notes": list(row.verification_notes or []),
        })
    if variant is None:
        variant = (await session.execute(
            select(ResumeVariant)
            .where(ResumeVariant.application_id == app.id, ResumeVariant.user_id == app.user_id)
            .order_by(ResumeVariant.created_at.asc())
            .limit(1)
        )).scalar_one_or_none()
    tailored = app.draft_resume_json or (variant.tailored_data if variant else None)
    method = variant.generation_method if variant else "template"
    report = verify_generated_content(
        tailored_resume=tailored,
        cover_letter=app.draft_cover_letter,
        answers=answer_dicts,
        original_resume=parsed,
        job=job_dict,
        method=method,
        profile=profile,
    )
    statuses = report.get("answer_statuses") or {}
    for row in rows:
        info = statuses.get(row.question_key) or {}
        notes = list(info.get("notes") or [])
        if row.is_user_edited:
            row.verification_status = "user_edited"
            row.verification_notes = notes
        else:
            row.verification_status = info.get("status") or (
                "verified" if row.generated_answer else "needs_info"
            )
            row.verification_notes = notes
    if variant is not None:
        variant.verification = report
        if app.draft_resume_json is not None:
            variant.tailored_data = app.draft_resume_json
        variant.approval_status = "draft"
    await session.flush()
    return report


async def regenerate_application_documents(
    session: AsyncSession,
    *,
    user_id: str,
    application_id: str,
) -> dict:
    """Re-render PDF/DOCX from the stored variant (or draft resume fallback)."""
    app = (await session.execute(
        select(Application).where(
            Application.id == application_id, Application.user_id == user_id
        )
    )).scalar_one_or_none()
    if app is None:
        raise ApplicationNotFoundError(application_id)
    variant = (await session.execute(
        select(ResumeVariant)
        .where(
            ResumeVariant.application_id == app.id,
            ResumeVariant.user_id == user_id,
        )
        .order_by(ResumeVariant.created_at.asc())
        .limit(1)
    )).scalar_one_or_none()
    if variant is None:
        raise DraftVariantNotFoundError(application_id)
    tailored = variant.tailored_data
    if not tailored:
        raise DraftVariantNotFoundError(application_id)
    paths = save_resume_documents(user_id, str(variant.id), tailored)
    variant.pdf_path = paths["pdf_path"]
    variant.docx_path = paths["docx_path"]
    await session.flush()
    return {
        "application_id": str(app.id),
        "variant_id": str(variant.id),
        "documents": {
            "resume_pdf": variant.pdf_path,
            "resume_docx": variant.docx_path,
        },
    }


async def load_variant_document(
    session: AsyncSession,
    *,
    user_id: str,
    application_id: str,
    variant_id: str | None = None,
    fmt: str = "pdf",
) -> tuple[object, object]:
    """Return (variant, filesystem Path) for a stored resume variant document."""
    query = select(ResumeVariant).where(
        ResumeVariant.user_id == user_id,
        ResumeVariant.application_id == application_id,
    )
    if variant_id:
        query = query.where(ResumeVariant.id == variant_id)
    variant = (await session.execute(query)).scalars().first()
    if variant is None:
        raise DraftVariantNotFoundError(application_id)
    stored = variant.pdf_path if fmt == "pdf" else variant.docx_path
    path = resolve_document_path(user_id, stored)
    if path is None:
        raise DraftVariantNotFoundError(application_id)
    return variant, path


__all__ = [
    "ApplicationNotFoundError",
    "DraftNotAllowedError",
    "DraftResumeNotParsedError",
    "DraftVariantNotFoundError",
    "job_to_dict",
    "parsed_resume_for",
    "prepare_application_package",
    "regenerate_application_documents",
    "serialize_variant",
    "load_variant_document",
    "get_or_create_variant",
    "user_docs_dir",
    "safe_component",
]
