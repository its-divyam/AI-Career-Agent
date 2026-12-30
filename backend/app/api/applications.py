import uuid
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.application import (
    Application,
    ApplicationAnswer,
    ApplicationEvent,
    ResumeVariant,
)
from app.models.job import Job, JobEligibility, JobMatch
from app.models.resume import Resume
from app.models.user import User
from app.schemas.application import (
    ApplicationAnswerPatch,
    ApplicationCreate,
    ApplicationPatch,
    ApplicationResponse,
    ResumeVariantPatch,
)
from app.schemas.tasks import TaskStatusResponse
from app.services.application_answers import serialize_answer
from app.services.application_prep import (
    ApplicationNotFoundError,
    DraftNotAllowedError,
    DraftResumeNotParsedError,
    DraftVariantNotFoundError,
    job_to_dict,
    load_variant_document,
    parsed_resume_for,
    prepare_application_package,
    refresh_verification,
    regenerate_application_documents,
    serialize_variant,
)
from app.services.application_status import (
    InvalidStatusError,
    InvalidTransitionError,
    allowed_next_statuses,
    validate_transition,
)
from app.services.documents import (
    document_media_type,
    render_answers_docx,
    render_answers_pdf,
    render_cover_letter_docx,
    render_cover_letter_pdf,
    render_resume_docx,
    render_resume_pdf,
    resolve_document_path,
    save_resume_documents,
)
from app.services.drafting import run_and_persist_draft
from app.tasks.analysis_tasks import draft_application_task
from app.utils.broker import broker_reachable
from app.utils.dependencies import get_current_user
from app.utils.limits import limiter

router = APIRouter(prefix="/applications", tags=["applications"])

ALLOWED_STATUSES = set(
    ("discovered", "shortlisted", "drafted", "needs_review", "approved", "applied",
     "interview", "assessment", "offer", "rejected", "withdrawn", "archived")
)

_TRACKING_FIELDS = (
    "job_url",
    "notes",
    "recruiter_name",
    "recruiter_email",
    "recruiter_phone",
    "interview_at",
    "follow_up_at",
    "rejection_reason",
)


def _record_event(
    db: AsyncSession,
    *,
    application: Application,
    user_id: str,
    from_status: str | None,
    to_status: str,
    actor: str = "user",
) -> None:
    """Append-only audit entry (security.md §8). Never called with a
    same-state transition — every row is a real, meaningful action."""
    db.add(ApplicationEvent(
        application_id=application.id,
        user_id=user_id,
        from_status=from_status,
        to_status=to_status,
        actor=actor,
    ))


def _to_response(app: Application) -> ApplicationResponse:
    return ApplicationResponse(
        application_id=str(app.id),
        status=app.status,
        draft_resume=app.draft_resume_json,
        draft_cover_letter=app.draft_cover_letter,
        user_id=str(app.user_id),
        job_id=str(app.job_id),
        resume_id=str(app.resume_id),
        resume_version=app.resume_version,
        job_url=app.job_url,
        notes=app.notes,
        recruiter_name=app.recruiter_name,
        recruiter_email=app.recruiter_email,
        recruiter_phone=app.recruiter_phone,
        interview_at=app.interview_at,
        follow_up_at=app.follow_up_at,
        rejection_reason=app.rejection_reason,
        approved_at=app.approved_at,
        applied_at=app.applied_at,
        created_at=app.created_at,
        updated_at=app.updated_at,
        allowed_next_statuses=allowed_next_statuses(app.status),
    )


def _serialize_event(e: ApplicationEvent) -> dict:
    return {
        "event_id": str(e.id),
        "from_status": e.from_status,
        "to_status": e.to_status,
        "actor": e.actor,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


async def _get_owned_app(
    db: AsyncSession, *, application_id: str, user_id: str
) -> Application:
    app = (await db.execute(
        select(Application).where(
            Application.id == application_id, Application.user_id == user_id
        )
    )).scalar_one_or_none()
    if app is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return app


async def _load_events(db: AsyncSession, app: Application) -> list[dict]:
    events = (await db.execute(
        select(ApplicationEvent)
        .where(
            ApplicationEvent.application_id == app.id,
            ApplicationEvent.user_id == app.user_id,
        )
        .order_by(ApplicationEvent.created_at.asc())
    )).scalars().all()
    return [_serialize_event(e) for e in events]


async def _load_answers(db: AsyncSession, app: Application) -> list[ApplicationAnswer]:
    rows = (await db.execute(
        select(ApplicationAnswer)
        .where(
            ApplicationAnswer.application_id == app.id,
            ApplicationAnswer.user_id == app.user_id,
        )
    )).scalars().all()
    return sorted(rows, key=lambda r: (r.position or 0, r.question_key))


async def _load_variant(
    db: AsyncSession, app: Application, variant_id: str | None = None
) -> ResumeVariant | None:
    query = select(ResumeVariant).where(
        ResumeVariant.user_id == app.user_id,
        ResumeVariant.application_id == app.id,
    )
    if variant_id:
        query = query.where(ResumeVariant.id == variant_id)
    query = query.order_by(ResumeVariant.created_at.asc())
    if variant_id:
        return (await db.execute(query)).scalar_one_or_none()
    return (await db.execute(query.limit(1))).scalar_one_or_none()


@router.post("", response_model=ApplicationResponse)
async def create_application(
    body: ApplicationCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    job = (await db.execute(select(Job).where(Job.id == body.job_id))).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    resume = (
        await db.execute(
            select(Resume).where(Resume.id == body.resume_id, Resume.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    app = Application(
        user_id=user.id,
        job_id=job.id,
        resume_id=resume.id,
        resume_version=resume.version,
        status="drafted",
        job_url=job.url,
    )
    db.add(app)
    await db.flush()
    _record_event(
        db, application=app, user_id=user.id,
        from_status=None, to_status="drafted", actor="user",
    )
    await db.flush()
    return _to_response(app)


@router.get("")
async def list_applications(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Application, Job)
        .join(Job, Job.id == Application.job_id)
        .where(Application.user_id == user.id)
        .order_by(Application.created_at.desc())
    )
    return [
        {
            **_to_response(app).model_dump(),
            "job_id": str(job.id),
            "job_title": job.title,
            "company": job.company,
            "job_url": app.job_url or job.url,
            "created_at": app.created_at.isoformat() if app.created_at else None,
        }
        for app, job in result.all()
    ]


@router.get("/{application_id}", response_model=ApplicationResponse)
async def get_application(
    application_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    app = await _get_owned_app(db, application_id=application_id, user_id=user.id)
    return _to_response(app)


@router.patch("/{application_id}", response_model=ApplicationResponse)
async def patch_application(
    application_id: str,
    body: ApplicationPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    app = await _get_owned_app(db, application_id=application_id, user_id=user.id)
    fields_set = body.model_fields_set

    # Validate status before mutating anything else so a rejected transition
    # never leaves partial edits behind.
    transition_needed = False
    if body.status is not None:
        try:
            transition_needed = validate_transition(app.status, body.status)
        except (InvalidStatusError, InvalidTransitionError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    if body.draft_cover_letter is not None:
        app.draft_cover_letter = body.draft_cover_letter
    if body.draft_resume is not None:
        app.draft_resume_json = body.draft_resume

    for field in _TRACKING_FIELDS:
        if field in fields_set:
            setattr(app, field, getattr(body, field))

    if body.draft_cover_letter is not None or body.draft_resume is not None:
        # Keep verification / variant in sync with manual edits.
        resume = (await db.execute(
            select(Resume).where(Resume.id == app.resume_id, Resume.user_id == user.id)
        )).scalar_one_or_none()
        job = (await db.execute(select(Job).where(Job.id == app.job_id))).scalar_one_or_none()
        if resume is not None and job is not None:
            await refresh_verification(db, app=app, resume=resume, job=job)
        else:
            variant = await _load_variant(db, app)
            if variant is not None and body.draft_resume is not None:
                variant.tailored_data = body.draft_resume
                variant.approval_status = "draft"

    if body.status is not None and transition_needed:
        now = datetime.now(timezone.utc)
        if body.status == "approved":
            app.approved_at = now
        if body.status == "applied":
            app.applied_at = now
            if app.approved_at is None:
                app.approved_at = now
        _record_event(
            db, application=app, user_id=user.id,
            from_status=app.status, to_status=body.status, actor="user",
        )
        app.status = body.status

    await db.flush()
    return _to_response(app)


@router.get("/{application_id}/events")
async def list_application_events(
    application_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Immutable lifecycle audit trail (who approved/applied, when)."""
    app = await _get_owned_app(db, application_id=application_id, user_id=user.id)
    return await _load_events(db, app)


@router.post("/{application_id}/draft", response_model=TaskStatusResponse, status_code=202)
@limiter.limit(settings.RATE_LIMIT_LLM)
async def draft_application(
    request: Request,
    application_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Enqueue LLM drafting (202 + poll) or run inline when broker is down.

    Fills draft_cover_letter + draft_resume only; status stays "drafted"
    until the human PATCHes it to "approved".
    """
    result = await db.execute(
        select(Application, Resume)
        .join(Resume, Resume.id == Application.resume_id)
        .where(
            Application.id == application_id, Application.user_id == user.id
        )
    )
    row = result.first()
    if row is None:
        raise HTTPException(status_code=404, detail="Application not found")
    app, resume = row
    if app.status != "drafted":
        raise HTTPException(
            status_code=400,
            detail=f"Drafting is only allowed while status is 'drafted' (got '{app.status}')",
        )
    if not resume.parsed_json:
        raise HTTPException(status_code=400, detail="Resume has not been parsed yet")

    if broker_reachable():
        try:
            async_result = draft_application_task.delay(user.id, application_id)
            return TaskStatusResponse(task_id=async_result.id, status="PENDING")
        except Exception:
            pass
    # Broker unavailable: same work, inline, same shape.
    try:
        payload = await run_and_persist_draft(
            db, user_id=user.id, application_id=application_id
        )
    except ApplicationNotFoundError:
        raise HTTPException(status_code=404, detail="Application not found")
    except DraftResumeNotParsedError:
        raise HTTPException(status_code=400, detail="Resume has not been parsed yet")
    except DraftNotAllowedError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return TaskStatusResponse(
        task_id=str(uuid.uuid4()),
        status="SUCCESS",
        result={"user_id": user.id, **payload},
    )


@router.post("/{application_id}/prepare")
@limiter.limit(settings.RATE_LIMIT_LLM)
async def prepare_application(
    request: Request,
    application_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Run the full application preparation workflow inline (Phase 4.7)."""
    try:
        result = await prepare_application_package(
            db,
            user_id=user.id,
            application_id=application_id,
            allow_statuses=("drafted",),
            generate_documents=True,
        )
    except ApplicationNotFoundError:
        raise HTTPException(status_code=404, detail="Application not found")
    except DraftResumeNotParsedError:
        raise HTTPException(status_code=400, detail="Resume has not been parsed yet")
    except DraftNotAllowedError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"user_id": user.id, **result}


@router.get("/{application_id}/review")
async def review_application(
    application_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Complete review package for the human approval interface (Phase 5.4)."""
    app = await _get_owned_app(db, application_id=application_id, user_id=user.id)
    job = (await db.execute(select(Job).where(Job.id == app.job_id))).scalar_one_or_none()
    resume = (await db.execute(
        select(Resume).where(Resume.id == app.resume_id, Resume.user_id == user.id)
    )).scalar_one_or_none()
    variant = await _load_variant(db, app)
    answers = await _load_answers(db, app)
    events = await _load_events(db, app)

    match = (await db.execute(
        select(JobMatch)
        .where(JobMatch.user_id == user.id, JobMatch.job_id == app.job_id)
        .order_by(JobMatch.created_at.desc())
        .limit(1)
    )).scalar_one_or_none()
    eligibility = (await db.execute(
        select(JobEligibility).where(
            JobEligibility.user_id == user.id, JobEligibility.job_id == app.job_id
        )
    )).scalar_one_or_none()

    verification = variant.verification if variant is not None else None
    tailored_resume = (
        variant.tailored_data if variant is not None and variant.tailored_data
        else app.draft_resume_json
    )
    prefix = settings.API_V1_PREFIX
    variant_id = str(variant.id) if variant is not None else None
    documents = {
        "resume_pdf_available": bool(variant and variant.pdf_path),
        "resume_docx_available": bool(variant and variant.docx_path),
        "resume_pdf_url": (
            f"{prefix}/applications/{app.id}/documents/resume?format=pdf"
            if tailored_resume else None
        ),
        "resume_docx_url": (
            f"{prefix}/applications/{app.id}/documents/resume?format=docx"
            if tailored_resume else None
        ),
        "cover_letter_pdf_url": (
            f"{prefix}/applications/{app.id}/documents/cover_letter?format=pdf"
            if app.draft_cover_letter else None
        ),
        "cover_letter_docx_url": (
            f"{prefix}/applications/{app.id}/documents/cover_letter?format=docx"
            if app.draft_cover_letter else None
        ),
        "answers_pdf_url": (
            f"{prefix}/applications/{app.id}/documents/answers?format=pdf"
            if answers else None
        ),
        "answers_docx_url": (
            f"{prefix}/applications/{app.id}/documents/answers?format=docx"
            if answers else None
        ),
    }

    return {
        "application": _to_response(app).model_dump(),
        "job": (
            {
                **job_to_dict(job),
                "posted_at": job.posted_at.isoformat() if job.posted_at else None,
                "created_at": job.created_at.isoformat() if job.created_at else None,
                "listing_status": job.listing_status,
            }
            if job is not None else None
        ),
        "match": (
            {
                "match_id": str(match.id),
                "match_score": match.match_score,
                "suitability_score": match.suitability_score,
                "priority_score": match.priority_score,
                "classification": match.classification,
                "eligibility_status": match.eligibility_status,
                "match_reasons": match.match_reasons,
                "skill_gap": match.skill_gap,
                "score_breakdown": match.score_breakdown,
                "evaluated_at": match.evaluated_at.isoformat() if match.evaluated_at else None,
            }
            if match is not None else None
        ),
        "eligibility": (
            {
                "status": eligibility.status,
                "confidence": eligibility.confidence,
                "criteria": eligibility.criteria,
                "explanation": eligibility.explanation,
                "evaluated_at": (
                    eligibility.evaluated_at.isoformat() if eligibility.evaluated_at else None
                ),
            }
            if eligibility is not None else None
        ),
        "original_resume": (
            {
                "resume_id": str(resume.id),
                "version": resume.version,
                "target_role": resume.target_role,
                "ats_score": resume.ats_score,
                "parsed_json": parsed_resume_for(resume),
            }
            if resume is not None else None
        ),
        "tailored_resume": tailored_resume,
        "cover_letter": app.draft_cover_letter,
        "tailoring_decisions": variant.tailoring_decisions if variant is not None else None,
        "verification": verification,
        "warnings": list((verification or {}).get("warnings") or []),
        "answers": [serialize_answer(a) for a in answers],
        "variant": serialize_variant(variant) if variant is not None else None,
        "variant_id": variant_id,
        "documents": documents,
        "external_application_url": app.job_url or (job.url if job is not None else None),
        "events": events,
        "allowed_next_statuses": allowed_next_statuses(app.status),
        "editable": {
            "draft_cover_letter": True,
            "draft_resume": True,
            "answers": True,
            "tracking": True,
        },
    }


@router.get("/{application_id}/answers")
async def list_answers(
    application_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    app = await _get_owned_app(db, application_id=application_id, user_id=user.id)
    rows = await _load_answers(db, app)
    return {
        "application_id": str(app.id),
        "answers": [serialize_answer(r) for r in rows],
    }


@router.patch("/{application_id}/answers/{question_key}")
async def patch_answer(
    application_id: str,
    question_key: str,
    body: ApplicationAnswerPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    app = await _get_owned_app(db, application_id=application_id, user_id=user.id)
    row = (await db.execute(
        select(ApplicationAnswer).where(
            ApplicationAnswer.application_id == app.id,
            ApplicationAnswer.user_id == user.id,
            ApplicationAnswer.question_key == question_key,
        )
    )).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Answer not found")

    if body.edited_answer is None:
        row.edited_answer = None
        row.is_user_edited = False
    else:
        row.edited_answer = body.edited_answer
        row.is_user_edited = True
        row.verification_status = "user_edited"

    resume = (await db.execute(
        select(Resume).where(Resume.id == app.resume_id, Resume.user_id == user.id)
    )).scalar_one_or_none()
    job = (await db.execute(select(Job).where(Job.id == app.job_id))).scalar_one_or_none()
    if resume is not None and job is not None:
        await refresh_verification(db, app=app, resume=resume, job=job)
    else:
        await db.flush()
    await db.refresh(row)
    return serialize_answer(row)


@router.get("/{application_id}/variants")
async def list_variants(
    application_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    app = await _get_owned_app(db, application_id=application_id, user_id=user.id)
    variants = (await db.execute(
        select(ResumeVariant)
        .where(
            ResumeVariant.user_id == user.id,
            ResumeVariant.application_id == app.id,
        )
        .order_by(ResumeVariant.created_at.asc())
    )).scalars().all()
    return {
        "application_id": str(app.id),
        "variants": [serialize_variant(v) for v in variants],
    }


@router.get("/{application_id}/variants/{variant_id}")
async def get_variant(
    application_id: str,
    variant_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    app = await _get_owned_app(db, application_id=application_id, user_id=user.id)
    variant = await _load_variant(db, app, variant_id=variant_id)
    if variant is None:
        raise HTTPException(status_code=404, detail="Resume variant not found")
    return serialize_variant(variant)


@router.patch("/{application_id}/variants/{variant_id}")
async def patch_variant(
    application_id: str,
    variant_id: str,
    body: ResumeVariantPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    app = await _get_owned_app(db, application_id=application_id, user_id=user.id)
    variant = await _load_variant(db, app, variant_id=variant_id)
    if variant is None:
        raise HTTPException(status_code=404, detail="Resume variant not found")
    if body.approval_status is None:
        raise HTTPException(status_code=400, detail="approval_status is required")
    if body.approval_status not in ("draft", "approved", "rejected"):
        raise HTTPException(
            status_code=400,
            detail="Invalid approval_status. Allowed: ['approved', 'draft', 'rejected']",
        )
    variant.approval_status = body.approval_status
    await db.flush()
    return serialize_variant(variant)


@router.get("/{application_id}/variants/{variant_id}/download")
async def download_variant(
    application_id: str,
    variant_id: str,
    format: str = Query("pdf"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    fmt = (format or "pdf").lower()
    if fmt not in ("pdf", "docx"):
        raise HTTPException(status_code=400, detail="format must be 'pdf' or 'docx'")
    app = await _get_owned_app(db, application_id=application_id, user_id=user.id)
    variant = await _load_variant(db, app, variant_id=variant_id)
    if variant is None:
        raise HTTPException(status_code=404, detail="Resume variant not found")
    stored = variant.pdf_path if fmt == "pdf" else variant.docx_path
    path = resolve_document_path(user.id, stored)
    if path is None and variant.tailored_data:
        paths = save_resume_documents(user.id, str(variant.id), variant.tailored_data)
        variant.pdf_path = paths["pdf_path"]
        variant.docx_path = paths["docx_path"]
        await db.flush()
        stored = variant.pdf_path if fmt == "pdf" else variant.docx_path
        path = resolve_document_path(user.id, stored)
    if path is None:
        raise HTTPException(status_code=404, detail="Document not generated yet")
    return FileResponse(
        path,
        media_type=document_media_type(fmt),
        filename=f"resume_{variant.id}.{fmt}",
    )


@router.post("/{application_id}/regenerate-documents")
async def regenerate_documents(
    application_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        result = await regenerate_application_documents(
            db, user_id=user.id, application_id=application_id
        )
    except ApplicationNotFoundError:
        raise HTTPException(status_code=404, detail="Application not found")
    except DraftVariantNotFoundError:
        raise HTTPException(status_code=400, detail="No prepared resume variant to render")
    prefix = settings.API_V1_PREFIX
    docs = result["documents"]
    result["document_urls"] = {
        "resume_pdf": f"{prefix}/applications/{application_id}/documents/resume?format=pdf",
        "resume_docx": f"{prefix}/applications/{application_id}/documents/resume?format=docx",
    }
    result["documents"] = docs
    return result


@router.get("/{application_id}/documents/{doc_type}")
async def download_document(
    application_id: str,
    doc_type: str,
    format: str = Query("pdf"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Download resume / cover_letter / answers as PDF or DOCX."""
    fmt = (format or "pdf").lower()
    if fmt not in ("pdf", "docx"):
        raise HTTPException(status_code=400, detail="format must be 'pdf' or 'docx'")
    if doc_type not in ("resume", "cover_letter", "answers"):
        raise HTTPException(status_code=404, detail="Unknown document type")
    app = await _get_owned_app(db, application_id=application_id, user_id=user.id)

    filename_stem = f"{doc_type}_{app.id}"
    if doc_type == "resume":
        variant = await _load_variant(db, app)
        if variant is not None:
            stored = variant.pdf_path if fmt == "pdf" else variant.docx_path
            path = resolve_document_path(user.id, stored)
            if path is None and variant.tailored_data:
                paths = save_resume_documents(user.id, str(variant.id), variant.tailored_data)
                variant.pdf_path = paths["pdf_path"]
                variant.docx_path = paths["docx_path"]
                await db.flush()
                path = resolve_document_path(
                    user.id, variant.pdf_path if fmt == "pdf" else variant.docx_path
                )
            if path is not None:
                return FileResponse(
                    path,
                    media_type=document_media_type(fmt),
                    filename=f"resume_{app.id}.{fmt}",
                )
        if not app.draft_resume_json:
            raise HTTPException(status_code=404, detail="No tailored resume available")
        content = (
            render_resume_pdf(app.draft_resume_json)
            if fmt == "pdf" else render_resume_docx(app.draft_resume_json)
        )
    elif doc_type == "cover_letter":
        if not app.draft_cover_letter:
            raise HTTPException(status_code=404, detail="No cover letter available")
        content = (
            render_cover_letter_pdf(app.draft_cover_letter)
            if fmt == "pdf" else render_cover_letter_docx(app.draft_cover_letter)
        )
    else:  # answers
        rows = await _load_answers(db, app)
        items = [serialize_answer(r) for r in rows]
        if not items:
            raise HTTPException(status_code=404, detail="No application answers available")
        content = (
            render_answers_pdf(items) if fmt == "pdf" else render_answers_docx(items)
        )
    filename = f"{filename_stem}.{fmt}"
    media_type = document_media_type(fmt)
    headers = {
        "Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{quote(filename)}"
    }
    return Response(content=content, media_type=media_type, headers=headers)
