"""Resume intelligence API: extraction, quality, ATS, recommendations.

Mounted under the same ``/resumes`` prefix family as the existing router;
all paths are multi-segment so they cannot shadow the legacy single-segment
``GET/PATCH/DELETE /resumes/{resume_id}`` routes. Authentication and
per-user ownership follow the existing conventions exactly.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.job import Job
from app.models.resume_intel import ResumeExtraction, ResumeRevision
from app.schemas.resume_intel import (
    ATSAnalyzeRequest,
    ExtractionPatch,
    ExtractionResponse,
    ReparseRequest,
)
from app.schemas.tasks import TaskStatusResponse
from app.services.jd_parser import parse_job_description
from app.services.resume_intel import (
    ResumeFileUnavailableError,
    ResumeIntelError,
    analyze_ats,
    analyze_quality,
    apply_extraction_patch,
    canonical_from_parsed,
    list_recommendations,
    reparse_resume,
)
from app.tasks.celery_app import celery_app
from app.tasks.resume_intel_tasks import (
    ats_analyze_task,
    quality_analyze_task,
    reparse_resume_task,
)
from app.utils.broker import broker_reachable
from app.utils.dependencies import get_current_user
from app.utils.limits import limiter
from app.models.user import User

logger = logging.getLogger("skillgraph.resume_intel_api")

router = APIRouter(tags=["resume-intelligence"])


async def _require_owned_resume(db: AsyncSession, user_id: str, resume_id: str) -> None:
    from app.models.resume import Resume

    row = await db.execute(
        select(Resume.id).where(Resume.id == resume_id, Resume.user_id == user_id)
    )
    if row.scalars().first() is None:
        raise _not_found()


async def _dispatch(task, inline_coro, *args, **kwargs) -> TaskStatusResponse:
    """Enqueue when the broker is up; otherwise run inline (same shape)."""
    if broker_reachable():
        try:
            async_result = task.delay(*args, **kwargs)
            return TaskStatusResponse(task_id=async_result.id, status="PENDING")
        except Exception:  # noqa: BLE001 — fall through to inline
            pass
    import uuid

    result = await inline_coro
    return TaskStatusResponse(
        task_id=str(uuid.uuid4()), status="SUCCESS", result=result
    )


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Resume not found")


def _map_intel_error(exc: Exception) -> HTTPException:
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail="Resource not found")
    if isinstance(exc, ResumeFileUnavailableError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, ResumeIntelError):
        return HTTPException(status_code=400, detail=str(exc))
    logger.error("resume intelligence error: %s", type(exc).__name__)
    return HTTPException(status_code=500, detail="Analysis failed; please retry")


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------


@router.post("/resumes/{resume_id}/reparse", response_model=TaskStatusResponse, status_code=202)
@limiter.limit(settings.RATE_LIMIT_LLM)
async def reparse(
    request: Request,
    resume_id: str,
    body: ReparseRequest | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Re-run extraction + parsing for a stored resume (new version)."""
    await _require_owned_resume(db, user.id, resume_id)
    use_llm = bool(body.use_llm) if body else True
    return await _dispatch(
        reparse_resume_task,
        _inline_reparse(db, user.id, resume_id, use_llm),
        user.id, resume_id, use_llm,
    )


async def _inline_reparse(db: AsyncSession, user_id: str, resume_id: str, use_llm: bool) -> dict:
    try:
        return await reparse_resume(db, user_id=user_id, resume_id=resume_id, use_llm=use_llm)
    except (KeyError, ResumeIntelError) as exc:
        raise _map_intel_error(exc) from exc


@router.get("/resumes/{resume_id}/extraction", response_model=ExtractionResponse)
async def get_extraction(
    resume_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    exists = await db.execute(
        select(ResumeExtraction.id).where(
            ResumeExtraction.resume_id == resume_id, ResumeExtraction.user_id == user.id
        )
    )
    row_id = exists.scalars().first()
    if row_id is None:
        raise _not_found()
    row = await db.get(ResumeExtraction, row_id)
    return ExtractionResponse(
        resume_id=str(row.resume_id),
        extraction_id=str(row.id),
        status=row.status,
        file_type=row.file_type,
        extraction_method=row.extraction_method,
        page_count=row.page_count,
        quality=row.quality,
        parser_provider=row.parser_provider,
        warnings=(row.warnings or {}).get("items", []),
        layout=row.layout_meta or {},
        extracted_text=row.extracted_text,
        created_at=row.created_at.isoformat() if row.created_at else None,
        error=row.error,
    )


@router.patch("/resumes/{resume_id}/extraction")
async def patch_extraction(
    resume_id: str,
    body: ExtractionPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Apply user corrections to the parsed resume (audited revision)."""
    from app.models.resume import Resume

    row = await db.execute(
        select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id)
    )
    resume = row.scalar_one_or_none()
    if resume is None:
        raise _not_found()

    canonical = canonical_from_parsed(resume.parsed_json)
    if canonical is None:
        raise HTTPException(status_code=400, detail="Resume has no parsed data to correct")

    patch = body.model_dump(exclude_none=True)
    if not patch:
        raise HTTPException(status_code=400, detail="No changes supplied")
    changes = apply_extraction_patch(canonical, patch)
    if not changes:
        return {"resume_id": resume_id, "updated": False, "changes": []}

    before_snapshot = resume.parsed_json if isinstance(resume.parsed_json, dict) else None
    resume.version = (resume.version or 1) + 1
    resume.parsed_json = canonical.model_dump()
    db.add(ResumeRevision(
        resume_id=resume.id,
        user_id=user.id,
        resume_version=resume.version,
        reason="user_edit",
        changes={"changes": changes},
        snapshot=before_snapshot,
    ))
    await db.flush()
    return {
        "resume_id": resume_id,
        "updated": True,
        "version": resume.version,
        "changes": changes,
        "hint": "Run quality/ATS analysis again to refresh scores",
    }


@router.get("/resumes/{resume_id}/revisions")
async def list_revisions(
    resume_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    exists = await db.execute(
        select(ResumeRevision.id).where(
            ResumeRevision.resume_id == resume_id, ResumeRevision.user_id == user.id
        )
    )
    if exists.scalars().first() is None:
        raise _not_found()
    rows = (await db.execute(
        select(ResumeRevision)
        .where(ResumeRevision.resume_id == resume_id, ResumeRevision.user_id == user.id)
        .order_by(ResumeRevision.created_at.desc())
        .limit(50)
    )).scalars().all()
    return [
        {
            "id": str(r.id),
            "resume_version": r.resume_version,
            "reason": r.reason,
            "changes": r.changes,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Quality
# ---------------------------------------------------------------------------


@router.get("/resumes/{resume_id}/quality")
async def get_quality(
    resume_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.models.resume_intel import ResumeQualityAnalysis

    row = (await db.execute(
        select(ResumeQualityAnalysis)
        .where(
            ResumeQualityAnalysis.resume_id == resume_id,
            ResumeQualityAnalysis.user_id == user.id,
        )
        .order_by(ResumeQualityAnalysis.created_at.desc())
        .limit(1)
    )).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="No quality analysis yet; run POST /resumes/{id}/quality")
    return {
        "analysis_id": str(row.id),
        "resume_id": str(row.resume_id),
        "total": row.total,
        "breakdown": row.breakdown,
        "issues": (row.issues or {}).get("items", []),
        "recommendations": (row.recommendations or {}).get("items", []),
        "algorithm": row.algorithm,
        "resume_version": row.resume_version,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.post("/resumes/{resume_id}/quality", response_model=TaskStatusResponse, status_code=202)
@limiter.limit(settings.RATE_LIMIT_LLM)
async def run_quality(
    request: Request,
    resume_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _require_owned_resume(db, user.id, resume_id)
    return await _dispatch(
        quality_analyze_task,
        _inline_quality(db, user.id, resume_id),
        user.id, resume_id,
    )


async def _inline_quality(db: AsyncSession, user_id: str, resume_id: str) -> dict:
    try:
        return await analyze_quality(db, user_id=user_id, resume_id=resume_id)
    except (KeyError, ResumeIntelError) as exc:
        raise _map_intel_error(exc) from exc


# ---------------------------------------------------------------------------
# ATS
# ---------------------------------------------------------------------------


@router.post("/resumes/{resume_id}/ats/analyze", response_model=TaskStatusResponse, status_code=202)
@limiter.limit(settings.RATE_LIMIT_LLM)
async def run_ats(
    request: Request,
    resume_id: str,
    body: ATSAnalyzeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _require_owned_resume(db, user.id, resume_id)
    if not body.job_id and not (body.job_description or "").strip():
        raise HTTPException(status_code=400, detail="job_id or job_description is required")
    return await _dispatch(
        ats_analyze_task,
        _inline_ats(db, user.id, resume_id, body),
        user.id, resume_id, body.job_id, body.job_title, body.job_description,
        body.use_llm, body.use_semantic,
    )


async def _inline_ats(
    db: AsyncSession, user_id: str, resume_id: str, body: ATSAnalyzeRequest
) -> dict:
    try:
        return await analyze_ats(
            db, user_id=user_id, resume_id=resume_id,
            job_id=body.job_id, job_title=body.job_title,
            job_description=body.job_description,
            use_llm=body.use_llm, use_semantic=body.use_semantic,
            reuse_latest=body.reuse_latest,
        )
    except (KeyError, ResumeIntelError) as exc:
        raise _map_intel_error(exc) from exc


@router.get("/resumes/{resume_id}/ats/history")
async def ats_history(
    resume_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.models.resume_intel import ATSAnalysis

    rows = (await db.execute(
        select(ATSAnalysis)
        .where(ATSAnalysis.resume_id == resume_id, ATSAnalysis.user_id == user.id)
        .order_by(ATSAnalysis.created_at.desc())
        .limit(50)
    )).scalars().all()
    # Ownership enforced above; empty list when the resume doesn't exist
    # or belongs to someone else (indistinguishable by design).
    return [
        {
            "analysis_id": str(r.id),
            "job_id": str(r.job_id) if r.job_id else None,
            "job_title": r.job_title,
            "total": r.total,
            "algorithm": r.algorithm,
            "resume_version": r.resume_version,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.get("/resumes/{resume_id}/ats/{analysis_id}")
async def get_ats(
    resume_id: str,
    analysis_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.models.resume_intel import ATSAnalysis

    row = await db.get(ATSAnalysis, analysis_id)
    if row is None or row.user_id != user.id or str(row.resume_id) != resume_id:
        raise _not_found()
    return {
        "analysis_id": str(row.id),
        "resume_id": str(row.resume_id),
        "job_id": str(row.job_id) if row.job_id else None,
        "job_title": row.job_title,
        "total": row.total,
        "breakdown": row.breakdown,
        "requirement_matches": (row.requirement_matches or {}).get("items", []),
        "missing_required": (row.missing_required or {}).get("items", []),
        "missing_preferred": (row.missing_preferred or {}).get("items", []),
        "warnings": (row.warnings or {}).get("items", []),
        "algorithm": row.algorithm,
        "resume_version": row.resume_version,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/resumes/{resume_id}/recommendations")
async def recommendations(
    resume_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return {"resume_id": resume_id, "recommendations": await list_recommendations(
            db, user_id=user.id, resume_id=resume_id
        )}
    except KeyError as exc:
        raise _not_found() from exc


# ---------------------------------------------------------------------------
# JD requirements
# ---------------------------------------------------------------------------


@router.post("/jobs/{job_id}/requirements/analyze")
@limiter.limit(settings.RATE_LIMIT_LLM)
async def analyze_job_requirements(
    request: Request,
    job_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Parse a stored job's description into structured requirements and
    cache the result on the job row (existing structured_requirements column)."""
    job = await db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    parsed = await parse_job_description(
        job.title or "", job.raw_description or "",
        existing_structured=job.structured_requirements,
        use_llm=True,
    )
    job.structured_requirements = parsed
    await db.flush()
    return {
        "job_id": str(job.id),
        "title": parsed.get("title"),
        "employment_type": parsed.get("employment_type"),
        "experience": parsed.get("experience"),
        "required_skills": parsed.get("required_skills"),
        "preferred_skills": parsed.get("preferred_skills"),
        "education": parsed.get("education"),
        "certifications": parsed.get("certifications"),
        "responsibilities": parsed.get("responsibilities"),
        "llm_used": parsed.get("llm_used", False),
    }
