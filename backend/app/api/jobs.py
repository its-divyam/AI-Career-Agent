import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.user import User
from app.models.job import Job, JobMatch
from app.schemas.job import (
    ExternalJobImportRequest,
    ExternalJobSearchRequest,
    ExternalJobSearchResponse,
    JobDetail,
    JobIngestRequest,
    JobMatchItem,
    JobSearchResponse,
    MatchRunRequest,
)
from app.utils.dependencies import get_current_user
from app.utils.limits import limiter
from app.agents.job_agent import job_requirements
from app.services.analysis import ResumeNotFoundError, ResumeNotParsedError
from app.services.job_sources import search_external
from app.services.matching import JobNotFoundError, run_and_persist_matches

router = APIRouter(tags=["jobs"])


async def _ingest_job_record(
    db: AsyncSession,
    *,
    source: str,
    external_id: str,
    title: str,
    company: str | None,
    location: str | None,
    raw_description: str | None,
    salary_min: float | None = None,
    salary_max: float | None = None,
    salary_currency: str | None = None,
) -> Job:
    """Shared by manual ingest and external import. Raises 409 on dedup hit."""
    existing = await db.execute(
        select(Job).where(Job.source == source, Job.external_id == external_id)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Job already ingested")

    # LLM extraction with deterministic fallback; never fails the request.
    skills = await job_requirements(title, raw_description or "")

    job = Job(
        source=source,
        external_id=external_id,
        title=title,
        company=company,
        location=location,
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency=salary_currency,
        raw_description=raw_description,
        structured_requirements={"skills": skills},
    )
    db.add(job)
    await db.flush()
    return job


def _job_detail(job: Job) -> JobDetail:
    return JobDetail(
        job_id=str(job.id),
        source=job.source,
        title=job.title,
        company=job.company,
        location=job.location,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        raw_description=job.raw_description,
        structured_requirements=job.structured_requirements,
    )


@router.post("/jobs/ingest", response_model=JobDetail)
@limiter.limit(settings.RATE_LIMIT_LLM)
async def ingest_job(
    request: Request,
    body: JobIngestRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    external_id = body.external_id or uuid.uuid4().hex
    job = await _ingest_job_record(
        db,
        source=body.source,
        external_id=external_id,
        title=body.title,
        company=body.company,
        location=body.location,
        raw_description=body.raw_description,
    )
    return _job_detail(job)


@router.post("/jobs/external/search", response_model=ExternalJobSearchResponse)
@limiter.limit(settings.RATE_LIMIT_SEARCH)
async def search_external_jobs(
    request: Request,
    body: ExternalJobSearchRequest,
    user: User = Depends(get_current_user),
):
    raw = await search_external(
        keywords=body.keywords,
        location=body.location,
        sources=body.sources,
        limit=body.limit,
    )
    return ExternalJobSearchResponse(**raw)


@router.post("/jobs/external/import", response_model=JobDetail)
@limiter.limit(settings.RATE_LIMIT_LLM)
async def import_external_job(
    request: Request,
    body: ExternalJobImportRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    job = await _ingest_job_record(
        db,
        source=body.source,
        external_id=body.external_id,
        title=body.title,
        company=body.company,
        location=body.location,
        raw_description=body.description,
        salary_min=body.salary_min,
        salary_max=body.salary_max,
        salary_currency=body.salary_currency,
    )
    return _job_detail(job)


@router.get("/jobs")
async def list_jobs(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Job).order_by(Job.created_at.desc()))
    return [
        {
            "job_id": str(j.id),
            "source": j.source,
            "title": j.title,
            "company": j.company,
            "location": j.location,
            "salary_min": j.salary_min,
            "salary_max": j.salary_max,
            "salary_currency": j.salary_currency,
        }
        for j in result.scalars().all()
    ]


@router.get("/jobs/{job_id}", response_model=JobDetail)
async def get_job(
    job_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Job).where(Job.id == job_id))
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return _job_detail(job)


@router.post("/matches/run", response_model=JobSearchResponse)
@limiter.limit(settings.RATE_LIMIT_LLM)
async def run_matches(
    request: Request,
    body: MatchRunRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        result = await run_and_persist_matches(
            db,
            user_id=user.id,
            resume_id=body.resume_id,
            job_id=body.job_id,
            top_n=body.top_n,
        )
    except ResumeNotFoundError:
        raise HTTPException(status_code=404, detail="Resume not found")
    except ResumeNotParsedError:
        raise HTTPException(status_code=400, detail="Resume has not been parsed yet")
    except JobNotFoundError:
        raise HTTPException(status_code=404, detail="Job not found")

    return JobSearchResponse(
        status="ok",
        matches=[JobMatchItem(**m) for m in result["matches"]],
    )


@router.get("/matches")
async def list_matches(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(JobMatch, Job)
        .join(Job, Job.id == JobMatch.job_id)
        .where(JobMatch.user_id == user.id)
        .order_by(JobMatch.match_score.desc())
    )
    items = []
    for match, job in result.all():
        reasons = match.match_reasons or {}
        matched = reasons.get("matched", [])
        total = reasons.get("total_required", 0)
        gap = (match.skill_gap or {}).get("missing", [])
        items.append({
            "match_id": str(match.id),
            "job_id": str(job.id),
            "title": job.title,
            "company": job.company,
            "location": job.location,
            "match_score": match.match_score,
            "rank": reasons.get("rank"),
            "match_reasons": [f"{len(matched)} of {total} required skills matched"]
            + [f"Matched: {m}" for m in matched],
            "skill_gap": list(gap),
            "created_at": match.created_at.isoformat() if match.created_at else None,
        })
    return items
