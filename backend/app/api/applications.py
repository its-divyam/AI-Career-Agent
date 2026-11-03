import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.user import User
from app.models.resume import Resume
from app.models.job import Job
from app.models.application import Application, ApplicationEvent
from app.schemas.application import (
    ApplicationCreate,
    ApplicationPatch,
    ApplicationResponse,
)
from app.schemas.tasks import TaskStatusResponse
from app.services.drafting import (
    ApplicationNotFoundError,
    DraftNotAllowedError,
    DraftResumeNotParsedError,
    run_and_persist_draft,
)
from app.tasks.analysis_tasks import draft_application_task
from app.utils.broker import broker_reachable
from app.utils.dependencies import get_current_user
from app.utils.limits import limiter

router = APIRouter(prefix="/applications", tags=["applications"])

ALLOWED_STATUSES = {"drafted", "approved", "applied", "withdrawn"}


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
    )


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
    result = await db.execute(
        select(Application).where(
            Application.id == application_id, Application.user_id == user.id
        )
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    return _to_response(app)


@router.patch("/{application_id}", response_model=ApplicationResponse)
async def patch_application(
    application_id: str,
    body: ApplicationPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Application).where(
            Application.id == application_id, Application.user_id == user.id
        )
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")

    if body.draft_cover_letter is not None:
        app.draft_cover_letter = body.draft_cover_letter
    if body.draft_resume is not None:
        app.draft_resume_json = body.draft_resume
    if body.status is not None:
        if body.status not in ALLOWED_STATUSES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status. Allowed: {sorted(ALLOWED_STATUSES)}",
            )
        now = datetime.now(timezone.utc)
        if body.status == "approved" and app.status != "approved":
            app.approved_at = now
        if body.status == "applied" and app.status != "applied":
            app.applied_at = now
        # Audit trail: `applied` here is always an explicit user PATCH —
        # no code path lets an agent set it (security.md §6/§8).
        if body.status != app.status:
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
    result = await db.execute(
        select(Application).where(
            Application.id == application_id, Application.user_id == user.id
        )
    )
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Application not found")

    events = (await db.execute(
        select(ApplicationEvent)
        .where(
            ApplicationEvent.application_id == application_id,
            ApplicationEvent.user_id == user.id,
        )
        .order_by(ApplicationEvent.created_at.asc())
    )).scalars().all()
    return [
        {
            "event_id": str(e.id),
            "from_status": e.from_status,
            "to_status": e.to_status,
            "actor": e.actor,
            "created_at": e.created_at.isoformat() if e.created_at else None,
        }
        for e in events
    ]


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
