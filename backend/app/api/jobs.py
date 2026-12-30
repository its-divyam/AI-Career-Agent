"""Jobs catalog, matching and legitimate job-import endpoints.

Legacy endpoints (`/jobs/ingest`, `/jobs/external/search`,
`/jobs/external/import`, `/matches/run`, `/matches`) keep their existing
contracts. Phase 2 adds manual/bulk/CSV/email imports; Phase 3/5 add
recommended/saved/excluded views, per-user job state and analysis.
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.job_agent import job_requirements
from app.config import settings
from app.database import get_db
from app.models.application import Application
from app.models.job import Job, JobEligibility, JobMatch, UserJobState
from app.models.user import User
from app.schemas.job import (
    EmailImportRequest,
    ExternalJobImportRequest,
    ExternalJobSearchRequest,
    ExternalJobSearchResponse,
    JobBulkImportRequest,
    JobDetail,
    JobImportRequest,
    JobIngestRequest,
    JobMatchItem,
    JobSearchResponse,
    JobStatePatch,
    MatchRunRequest,
)
from app.services.analysis import ResumeNotFoundError, ResumeNotParsedError
from app.services.discovery import latest_parsed_resume
from app.services.eligibility import analyze_skill_gap, evaluate_and_score
from app.services.email_import import parse_email_jobs
from app.services.job_sources import UNSUPPORTED_PLATFORMS, search_external
from app.services.job_store import (
    external_id_for_manual,
    upsert_job,
    validate_job_record,
)
from app.services.matching import (
    JobNotFoundError,
    job_requirements as matching_job_requirements,
    parsed_resume_dict,
    run_and_persist_matches,
)
from app.services.normalization import JobValidationError
from app.services.preferences import effective_preferences, get_preferences
from app.services.profile import extract_candidate_profile
from app.utils.dependencies import get_current_user
from app.utils.limits import limiter

router = APIRouter(tags=["jobs"])

# Platforms accepted for attribution on manual/bulk/email imports: the
# pending-authorization providers (no automated fetching) plus the ones with
# no adapter path at all. LinkedIn/Naukri/Indeed stay importable by hand —
# a pending partner API never blocks manual import attribution.
IMPORT_SOURCES = {
    "manual", "email", "linkedin", "naukri", "indeed",
    *UNSUPPORTED_PLATFORMS.keys(),
}
MAX_BULK_JOBS = 500
MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_EMAIL_BYTES = 2 * 1024 * 1024

_CLASSIFICATION_ALIASES = {
    "excellent": "Excellent Match",
    "excellent match": "Excellent Match",
    "strong": "Strong Match",
    "strong match": "Strong Match",
    "moderate": "Moderate Match",
    "moderate match": "Moderate Match",
    "low": "Low Match",
    "low match": "Low Match",
    "needs_review": "Needs Review",
    "needs review": "Needs Review",
    "ineligible": "Ineligible",
}

_SORT_ALIASES = {
    "match": "match",
    "match_score": "match",
    "highest_match": "match",
    "score": "match",
    "suitability": "match",
    "priority": "priority",
    "priority_score": "priority",
    "highest_priority": "priority",
    "newest": "newest",
    "recent": "newest",
    "posted_at": "newest",
    "date": "newest",
    "deadline": "deadline",
    "expires_at": "deadline",
    "company": "company",
    "title": "title",
}


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Legacy ingest helpers (preserved contracts)
# ---------------------------------------------------------------------------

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
    url: str | None = None,
    posted_at: str | None = None,
) -> Job:
    """Shared by manual ingest and external import. Raises 409 on dedup hit."""
    existing = await db.execute(
        select(Job).where(Job.source == source, Job.external_id == external_id)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Job already ingested")

    # LLM extraction with deterministic fallback; never fails the request.
    skills = await job_requirements(title, raw_description or "")

    raw = {
        "source": source,
        "external_id": external_id,
        "title": title,
        "company": company,
        "location": location,
        "raw_description": raw_description,
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_currency": salary_currency,
        "url": url,
        "posted_at": posted_at,
        "skills": skills,
    }
    try:
        result = await upsert_job(db, raw)
    except JobValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return result["job"]


def _job_detail(job: Job) -> JobDetail:
    return JobDetail(
        job_id=str(job.id),
        source=job.source,
        external_id=job.external_id,
        title=job.title,
        company=job.company,
        location=job.location,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        raw_description=job.raw_description,
        structured_requirements=job.structured_requirements,
        url=job.url,
        posted_at=_iso(job.posted_at),
        expires_at=_iso(job.expires_at),
        work_mode=job.work_mode,
        employment_type=job.employment_type,
        domain=job.domain,
        experience_level=job.experience_level,
        listing_status=job.listing_status,
        last_checked_at=_iso(job.last_checked_at),
    )


# ---------------------------------------------------------------------------
# Import-channel helpers (manual / bulk / CSV / email)
# ---------------------------------------------------------------------------

def _derive_title_from_url(url: str | None) -> str | None:
    if not url:
        return None
    try:
        parts = urlsplit(str(url).strip())
    except ValueError:
        return None
    skip = {
        "job", "jobs", "careers", "career", "apply", "application",
        "applications", "positions", "position", "opening", "openings",
        "view", "details", "remote", "en", "us", "in", "www", "index.html",
    }
    segments = [seg for seg in (parts.path or "").split("/") if seg]
    for segment in reversed(segments):
        low = segment.lower()
        if low in skip or re.fullmatch(r"[0-9a-f\-]{6,}", low) or low.isdigit():
            continue
        words = [w for w in re.split(r"[-_+%]+", segment) if w and not w.isdigit()]
        if not words:
            continue
        decoded = " ".join(words).strip()
        if len(decoded) < 3:
            continue
        return " ".join(w.capitalize() if w.islower() else w for w in decoded.split())[:120]
    return None


def _resolve_import_source(source: str | None) -> str:
    name = (source or "manual").strip().lower()[:32] or "manual"
    if name in IMPORT_SOURCES:
        return name
    allowed = ", ".join(sorted(IMPORT_SOURCES))
    raise ValueError(
        f"Unsupported import source '{name}'. Allowed: {allowed}. "
        "Fetchable job boards are collected by automated discovery."
    )


def _parse_bool(value) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y", "on"}:
        return True
    if text in {"false", "0", "no", "n", "off"}:
        return False
    return None


def _float_or_none(value) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _build_import_record(data: dict, *, default_source: str = "manual") -> dict:
    """Validate one import record and convert it to the `upsert_job` shape."""
    if not isinstance(data, dict):
        raise ValueError("job record must be an object")
    source = _resolve_import_source(data.get("source") or default_source)
    title = str(data.get("title") or "").strip()
    url = data.get("url")
    if not title:
        derived = _derive_title_from_url(url)
        if not derived:
            raise ValueError(
                "title is required (or provide a job URL with a readable slug)"
            )
        title = derived
    company = data.get("company")
    description = (
        data.get("description")
        if data.get("description") is not None
        else data.get("raw_description")
    )
    external_id = str(data.get("external_id") or "").strip()
    if not external_id:
        external_id = external_id_for_manual(url, title, company)
    return {
        "source": source,
        "external_id": external_id,
        "title": title,
        "company": company,
        "location": data.get("location"),
        "description": description,
        "url": url,
        "salary_min": _float_or_none(data.get("salary_min")),
        "salary_max": _float_or_none(data.get("salary_max")),
        "salary_currency": data.get("salary_currency"),
        "posted_at": data.get("posted_at") or None,
        "expires_at": data.get("expires_at") or None,
        "work_mode": data.get("work_mode") or None,
        "employment_type": data.get("employment_type") or None,
        "remote": _parse_bool(data.get("remote")),
    }


async def _import_one(
    db: AsyncSession,
    data: dict,
    *,
    default_source: str = "manual",
) -> dict:
    raw = _build_import_record(data, default_source=default_source)
    async with db.begin_nested():
        result = await upsert_job(db, raw)
    job: Job = result["job"]
    return {
        "job_id": str(job.id),
        "status": result["status"],
        "dedup_reason": result.get("dedup_reason"),
        "title": job.title,
        "company": job.company,
        "source": job.source,
        "external_id": job.external_id,
        "url": job.url,
    }


def _summarize_import(results: list[dict], errors: list[dict], total: int) -> dict:
    return {
        "total": total,
        "processed": len(results) + len(errors),
        "inserted": sum(1 for r in results if r["status"] == "inserted"),
        "updated": sum(1 for r in results if r["status"] == "updated"),
        "duplicates": sum(1 for r in results if r["status"] == "duplicate"),
        "rejected": len(errors),
        "results": results,
        "errors": errors,
    }


async def _import_many(
    db: AsyncSession,
    rows: list[dict],
    *,
    default_source: str = "manual",
    max_jobs: int = MAX_BULK_JOBS,
) -> dict:
    if len(rows) > max_jobs:
        raise HTTPException(
            status_code=400, detail=f"At most {max_jobs} jobs per import request"
        )
    results: list[dict] = []
    errors: list[dict] = []
    for index, row in enumerate(rows):
        try:
            results.append(await _import_one(db, row, default_source=default_source))
        except (ValueError, JobValidationError) as exc:
            errors.append({"index": index, "error": str(exc)[:300]})
        except SQLAlchemyError as exc:  # noqa: BLE001 — isolate one bad row
            errors.append({"index": index, "error": f"could not store job: {str(exc)[:200]}"})
    return _summarize_import(results, errors, len(rows))


def _csv_rows(raw_bytes: bytes) -> list[dict]:
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("CSV file has no header row")
    rows: list[dict] = []
    for raw_row in reader:
        row = {
            (str(k).strip().lower() if k is not None else ""): (
                v.strip() if isinstance(v, str) else v
            )
            for k, v in raw_row.items()
            if k is not None
        }
        if not any(isinstance(v, str) and v.strip() for v in row.values()):
            continue
        if not row.get("description") and row.get("raw_description"):
            row["description"] = row["raw_description"]
        rows.append(row)
    return rows


async def _import_email_text(db: AsyncSession, text: str, max_jobs: int) -> dict:
    records = parse_email_jobs(text, max_jobs=max_jobs)
    summary = await _import_many(db, records, default_source="email", max_jobs=max_jobs)
    summary["parsed"] = len(records)
    return summary


# ---------------------------------------------------------------------------
# Per-user job card helpers
# ---------------------------------------------------------------------------

def _skill_gaps_for(match: JobMatch | None) -> list[str]:
    if match is None:
        return []
    breakdown = match.score_breakdown if isinstance(match.score_breakdown, dict) else {}
    gap = breakdown.get("skill_gap") if isinstance(breakdown.get("skill_gap"), dict) else None
    if gap and gap.get("missing") is not None:
        return list(gap.get("missing") or [])
    return list((match.skill_gap or {}).get("missing") or [])


def _matched_skills_for(match: JobMatch | None) -> list[str]:
    if match is None:
        return []
    breakdown = match.score_breakdown if isinstance(match.score_breakdown, dict) else {}
    gap = breakdown.get("skill_gap") if isinstance(breakdown.get("skill_gap"), dict) else None
    if gap and gap.get("matched") is not None:
        return list(gap.get("matched") or [])
    return list((match.match_reasons or {}).get("matched") or [])


def _match_reason_lines(match: JobMatch | None) -> list[str]:
    if match is None:
        return []
    breakdown = match.score_breakdown if isinstance(match.score_breakdown, dict) else {}
    reasons = breakdown.get("reasons")
    if isinstance(reasons, list) and reasons:
        return [str(r) for r in reasons]
    reasons_dict = match.match_reasons or {}
    matched = reasons_dict.get("matched", [])
    total = reasons_dict.get("total_required", 0)
    lines = [f"{len(matched)} of {total} required skills matched"]
    lines.extend(f"Matched: {m}" for m in matched)
    return lines


def _job_card(
    job: Job,
    *,
    match: JobMatch | None = None,
    eligibility: JobEligibility | None = None,
    state: UserJobState | None = None,
    application: Application | None = None,
) -> dict:
    breakdown = match.score_breakdown if match and isinstance(match.score_breakdown, dict) else None
    eligibility_status = (
        eligibility.status if eligibility is not None
        else (match.eligibility_status if match is not None else None)
    )
    return {
        "job_id": str(job.id),
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "work_mode": job.work_mode,
        "employment_type": job.employment_type,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "salary_currency": job.salary_currency,
        "posted_at": _iso(job.posted_at),
        "expires_at": _iso(job.expires_at),
        "source": job.source,
        "url": job.url,
        "domain": job.domain,
        "experience_level": job.experience_level,
        "listing_status": job.listing_status,
        "discovered_at": _iso(job.created_at),
        "last_checked_at": _iso(job.last_checked_at),
        "match_score": match.match_score if match is not None else None,
        "suitability_score": match.suitability_score if match is not None else None,
        "priority_score": match.priority_score if match is not None else None,
        "classification": match.classification if match is not None else None,
        "eligibility_status": eligibility_status,
        "skill_gaps": _skill_gaps_for(match),
        "matched_skills": _matched_skills_for(match),
        "match_reasons": _match_reason_lines(match),
        "score_breakdown": breakdown,
        "explanation": breakdown.get("summary") if breakdown else None,
        "is_saved": bool(state.is_saved) if state is not None else False,
        "is_excluded": bool(state.is_excluded) if state is not None else False,
        "excluded_reason": state.reason if state is not None and state.is_excluded else None,
        "application_status": application.status if application is not None else None,
        "application_id": str(application.id) if application is not None else None,
    }


async def _latest_applications(
    db: AsyncSession, user_id: str, job_ids: list[str]
) -> dict[str, Application]:
    if not job_ids:
        return {}
    rows = (await db.execute(
        select(Application)
        .where(Application.user_id == user_id, Application.job_id.in_(job_ids))
        .order_by(Application.updated_at.desc(), Application.created_at.desc())
    )).scalars().all()
    latest: dict[str, Application] = {}
    for app in rows:
        latest.setdefault(app.job_id, app)
    return latest


async def _match_maps(
    db: AsyncSession, user_id: str, job_ids: list[str]
) -> tuple[dict[str, JobMatch], dict[str, JobEligibility]]:
    if not job_ids:
        return {}, {}
    matches = (await db.execute(
        select(JobMatch).where(JobMatch.user_id == user_id, JobMatch.job_id.in_(job_ids))
    )).scalars().all()
    eligs = (await db.execute(
        select(JobEligibility).where(
            JobEligibility.user_id == user_id, JobEligibility.job_id.in_(job_ids)
        )
    )).scalars().all()
    # If legacy duplicate rows exist, keep the most recently evaluated/updated.
    match_map: dict[str, JobMatch] = {}
    for m in matches:
        prev = match_map.get(m.job_id)
        if prev is None or (m.evaluated_at or m.updated_at or m.created_at) > (
            prev.evaluated_at or prev.updated_at or prev.created_at
        ):
            match_map[m.job_id] = m
    elig_map = {e.job_id: e for e in eligs}
    return match_map, elig_map


# ---------------------------------------------------------------------------
# Legacy + discovery-facing endpoints
# ---------------------------------------------------------------------------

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
        url=body.url,
        posted_at=body.posted_at,
    )
    return _job_detail(job)


# ---------------------------------------------------------------------------
# Legitimate import channels (Phase 2.2)
# ---------------------------------------------------------------------------

@router.post("/jobs/import")
@limiter.limit(settings.RATE_LIMIT_LLM)
async def import_job(
    request: Request,
    body: JobImportRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    data = body.model_dump()
    try:
        return await _import_one(db, data)
    except (ValueError, JobValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/jobs/import/bulk")
@limiter.limit(settings.RATE_LIMIT_LLM)
async def import_jobs_bulk(
    request: Request,
    body: JobBulkImportRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if len(body.jobs) > MAX_BULK_JOBS:
        raise HTTPException(
            status_code=400,
            detail=f"At most {MAX_BULK_JOBS} jobs per import request",
        )
    return await _import_many(db, body.jobs)


@router.post("/jobs/import/csv")
@limiter.limit(settings.RATE_LIMIT_LLM)
async def import_jobs_csv(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    raw_bytes = await file.read(MAX_CSV_BYTES + 1)
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="CSV file is empty")
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise HTTPException(status_code=400, detail="CSV file is too large (max 5 MB)")
    try:
        rows = _csv_rows(raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if len(rows) > MAX_BULK_JOBS:
        raise HTTPException(
            status_code=400,
            detail=f"At most {MAX_BULK_JOBS} jobs per CSV import",
        )
    return await _import_many(db, rows)


@router.post("/jobs/import/email")
@limiter.limit(settings.RATE_LIMIT_LLM)
async def import_email_jobs(
    request: Request,
    body: EmailImportRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    text = (body.text if body.text is not None else body.raw_email) or ""
    if not text.strip():
        raise HTTPException(status_code=400, detail="Email text is empty")
    return await _import_email_text(db, text, body.max_jobs)


@router.post("/jobs/import/email/file")
@limiter.limit(settings.RATE_LIMIT_LLM)
async def import_email_jobs_file(
    request: Request,
    file: UploadFile = File(...),
    max_jobs: int = Query(default=25, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    raw_bytes = await file.read(MAX_EMAIL_BYTES + 1)
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Email file is empty")
    if len(raw_bytes) > MAX_EMAIL_BYTES:
        raise HTTPException(status_code=400, detail="Email file is too large (max 2 MB)")
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    if not text.strip():
        raise HTTPException(status_code=400, detail="Email file is empty")
    return await _import_email_text(db, text, max_jobs)


# ---------------------------------------------------------------------------
# Catalog + discovery views
# ---------------------------------------------------------------------------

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


def _filter_cards(cards: list[dict], filters: dict) -> list[dict]:
    out: list[dict] = []
    eligibility = (filters.get("eligibility") or "").strip().lower()
    if eligibility in {"all", "any"}:
        eligibility = ""
    classification = (filters.get("classification") or "").strip().lower()
    if classification in {"all", "any"}:
        classification = ""
    classification = _CLASSIFICATION_ALIASES.get(classification, classification).lower()
    domain = (filters.get("domain") or "").strip().lower()
    location = (filters.get("location") or "").strip().lower()
    work_mode = (filters.get("work_mode") or "").strip().lower()
    experience = (filters.get("experience_level") or "").strip().lower()
    employment = (filters.get("employment_type") or "").strip().lower()
    source = (filters.get("source") or "").strip().lower()
    app_status = (filters.get("application_status") or "").strip().lower()
    if app_status in {"all", "any"}:
        app_status = ""
    saved_only = filters.get("saved")
    min_score = filters.get("min_score")
    max_score = filters.get("max_score")
    min_salary = filters.get("min_salary")
    posted_within_days = filters.get("posted_within_days")

    cutoff = None
    if posted_within_days:
        cutoff = (_utcnow() - timedelta(days=int(posted_within_days))).isoformat()

    for card in cards:
        score = card["suitability_score"] if card["suitability_score"] is not None else card["match_score"]
        if min_score is not None and (score is None or score < min_score):
            continue
        if max_score is not None and (score is None or score > max_score):
            continue
        card_elig = (card.get("eligibility_status") or "").lower()
        if eligibility and card_elig != eligibility:
            continue
        if classification:
            if (card.get("classification") or "").lower() != classification:
                continue
        if domain and (card.get("domain") or "").lower() != domain:
            continue
        if location:
            loc_text = (card.get("location") or "").lower()
            if location not in loc_text and not (location == "remote" and card.get("work_mode") == "remote"):
                continue
        if work_mode and (card.get("work_mode") or "").lower() != work_mode:
            continue
        if experience and (card.get("experience_level") or "").lower() != experience:
            continue
        if employment and (card.get("employment_type") or "").lower() != employment:
            continue
        if source and (card.get("source") or "").lower() != source:
            continue
        if app_status:
            current_app = (card.get("application_status") or "").lower()
            if app_status in {"none", "not_applied"}:
                if current_app:
                    continue
            elif current_app != app_status:
                continue
        if saved_only is True and not card.get("is_saved"):
            continue
        if saved_only is False and card.get("is_saved"):
            continue
        if min_salary is not None:
            effective_salary = (
                card["salary_max"] if card.get("salary_max") is not None
                else card.get("salary_min")
            )
            if effective_salary is None or effective_salary < min_salary:
                continue
        if cutoff is not None:
            posted = card.get("posted_at") or card.get("discovered_at")
            if not posted or posted < cutoff:
                continue
        out.append(card)
    return out


def _sort_cards(cards: list[dict], sort: str) -> list[dict]:
    key = _SORT_ALIASES.get((sort or "match").strip().lower())
    if key is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown sort '{sort}'. Allowed: {sorted(set(_SORT_ALIASES.values()))}",
        )

    def score(card: dict) -> float:
        value = card["suitability_score"] if card["suitability_score"] is not None else card["match_score"]
        return float(value or 0.0)

    if key == "match":
        return sorted(
            cards,
            key=lambda c: (
                -score(c),
                -(c["priority_score"] or 0.0),
                _newest_key(c.get("discovered_at")),
                (c.get("title") or "").lower(),
            ),
        )
    if key == "priority":
        return sorted(
            cards,
            key=lambda c: (
                -(c["priority_score"] or 0.0),
                -score(c),
                (c.get("title") or "").lower(),
            ),
        )
    if key == "newest":
        return sorted(
            cards,
            key=lambda c: (
                _newest_key(c.get("posted_at") or c.get("discovered_at")),
                -score(c),
            ),
        )
    if key == "deadline":
        return sorted(
            cards,
            key=lambda c: (
                c.get("expires_at") is None,
                c.get("expires_at") or "",
                -score(c),
            ),
        )
    if key == "company":
        return sorted(
            cards,
            key=lambda c: (
                (c.get("company") or "~").lower(),
                (c.get("title") or "").lower(),
            ),
        )
    # title
    return sorted(cards, key=lambda c: (c.get("title") or "").lower())


def _newest_key(value: str | None) -> tuple[int, float]:
    """Sort helper: newest ISO timestamp first, missing timestamps last."""
    if not value:
        return (1, 0.0)
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return (1, 0.0)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (0, -dt.timestamp())


@router.get("/jobs/recommended")
async def recommended_jobs(
    min_score: float | None = Query(default=None, ge=0, le=100),
    max_score: float | None = Query(default=None, ge=0, le=100),
    eligibility: str | None = Query(default=None),
    classification: str | None = Query(default=None),
    domain: str | None = Query(default=None),
    location: str | None = Query(default=None),
    work_mode: str | None = Query(default=None),
    experience_level: str | None = Query(default=None),
    employment_type: str | None = Query(default=None),
    source: str | None = Query(default=None),
    application_status: str | None = Query(default=None),
    min_salary: float | None = Query(default=None, ge=0),
    posted_within_days: int | None = Query(default=None, ge=1, le=3650),
    saved: bool | None = Query(default=None),
    include_excluded: bool = Query(default=False),
    sort: str = Query(default="match"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Ranked per-user job recommendations with filtering, sorting and paging."""
    rows = (await db.execute(
        select(Job, JobMatch, JobEligibility, UserJobState)
        .join(JobMatch, JobMatch.job_id == Job.id)
        .outerjoin(
            JobEligibility,
            and_(JobEligibility.job_id == Job.id, JobEligibility.user_id == user.id),
        )
        .outerjoin(
            UserJobState,
            and_(UserJobState.job_id == Job.id, UserJobState.user_id == user.id),
        )
        .where(JobMatch.user_id == user.id)
    )).all()

    job_ids = [str(job.id) for job, *_ in rows]
    apps = await _latest_applications(db, user.id, job_ids)
    cards: list[dict] = []
    for job, match, elig, state in rows:
        if not include_excluded and state is not None and state.is_excluded:
            continue
        cards.append(_job_card(
            job, match=match, eligibility=elig, state=state,
            application=apps.get(job.id),
        ))

    cards = _filter_cards(cards, {
        "min_score": min_score,
        "max_score": max_score,
        "eligibility": eligibility,
        "classification": classification,
        "domain": domain,
        "location": location,
        "work_mode": work_mode,
        "experience_level": experience_level,
        "employment_type": employment_type,
        "source": source,
        "application_status": application_status,
        "min_salary": min_salary,
        "posted_within_days": posted_within_days,
        "saved": saved,
    })
    cards = _sort_cards(cards, sort)
    total = len(cards)
    return {"jobs": cards[offset: offset + limit], "total": total}


@router.get("/jobs/saved")
async def saved_jobs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.execute(
        select(Job, UserJobState)
        .join(UserJobState, UserJobState.job_id == Job.id)
        .where(UserJobState.user_id == user.id, UserJobState.is_saved.is_(True))
        .order_by(UserJobState.updated_at.desc())
    )).all()
    job_ids = [str(job.id) for job, _ in rows]
    matches, eligs = await _match_maps(db, user.id, job_ids)
    apps = await _latest_applications(db, user.id, job_ids)
    cards = [
        _job_card(
            job,
            match=matches.get(job.id),
            eligibility=eligs.get(job.id),
            state=state,
            application=apps.get(job.id),
        )
        for job, state in rows
    ]
    return {"jobs": cards[offset: offset + limit], "total": len(cards)}


@router.get("/jobs/excluded")
async def excluded_jobs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.execute(
        select(Job, UserJobState)
        .join(UserJobState, UserJobState.job_id == Job.id)
        .where(UserJobState.user_id == user.id, UserJobState.is_excluded.is_(True))
        .order_by(UserJobState.updated_at.desc())
    )).all()
    job_ids = [str(job.id) for job, _ in rows]
    matches, eligs = await _match_maps(db, user.id, job_ids)
    apps = await _latest_applications(db, user.id, job_ids)
    cards = []
    for job, state in rows:
        card = _job_card(
            job,
            match=matches.get(job.id),
            eligibility=eligs.get(job.id),
            state=state,
            application=apps.get(job.id),
        )
        card["excluded_at"] = _iso(state.updated_at)
        cards.append(card)
    return {"jobs": cards[offset: offset + limit], "total": len(cards)}


@router.get("/jobs/{job_id}")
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


@router.patch("/jobs/{job_id}/state")
async def update_job_state(
    job_id: str,
    body: JobStatePatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if body.is_saved is None and body.is_excluded is None and body.reason is None:
        raise HTTPException(status_code=400, detail="No state fields provided")
    job = (await db.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    state = (await db.execute(
        select(UserJobState).where(
            UserJobState.user_id == user.id, UserJobState.job_id == job.id
        )
    )).scalar_one_or_none()
    if state is None:
        state = UserJobState(user_id=user.id, job_id=job.id)
        db.add(state)
    now = _utcnow()
    if body.is_saved is not None:
        state.is_saved = body.is_saved
    if body.is_excluded is not None:
        state.is_excluded = body.is_excluded
        if body.is_excluded:
            state.reason = body.reason if body.reason is not None else (state.reason or "Excluded by user")
        else:
            state.reason = body.reason
    elif body.reason is not None:
        state.reason = body.reason
    state.updated_at = now
    if state.created_at is None:
        state.created_at = now
    await db.flush()
    return {
        "job_id": str(job.id),
        "is_saved": bool(state.is_saved),
        "is_excluded": bool(state.is_excluded),
        "reason": state.reason,
        "updated_at": _iso(state.updated_at),
    }


@router.get("/jobs/{job_id}/analysis")
async def job_analysis(
    job_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Per-user match, eligibility, skill gap and application analysis."""
    job = (await db.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    match = (await db.execute(
        select(JobMatch)
        .where(JobMatch.user_id == user.id, JobMatch.job_id == job.id)
        .order_by(JobMatch.evaluated_at.desc(), JobMatch.created_at.desc())
        .limit(1)
    )).scalar_one_or_none()
    eligibility = (await db.execute(
        select(JobEligibility).where(
            JobEligibility.user_id == user.id, JobEligibility.job_id == job.id
        )
    )).scalar_one_or_none()
    state = (await db.execute(
        select(UserJobState).where(
            UserJobState.user_id == user.id, UserJobState.job_id == job.id
        )
    )).scalar_one_or_none()
    apps = await _latest_applications(db, user.id, [str(job.id)])
    application = apps.get(job.id)

    card = _job_card(
        job, match=match, eligibility=eligibility, state=state, application=application
    )

    # If the job has not been evaluated for this user yet, compute a read-only
    # deterministic preview from their parsed resume (never persisted here).
    preview: dict | None = None
    requirements = matching_job_requirements(job)
    stored_breakdown = match.score_breakdown if match and isinstance(match.score_breakdown, dict) else None
    if stored_breakdown is None:
        resume = await latest_parsed_resume(db, user.id)
        if resume is not None:
            pref_row = await get_preferences(db, user.id)
            prefs = effective_preferences(pref_row)
            profile = extract_candidate_profile(parsed_resume_dict(resume.parsed_json), prefs)
            try:
                preview = evaluate_and_score(job, profile, prefs, requirements=requirements)
            except Exception:  # noqa: BLE001 — analysis preview must not fail the request
                preview = None

    breakdown = stored_breakdown or (preview["score_breakdown"] if preview else None)
    elig_block: dict | None = None
    if eligibility is not None:
        elig_block = {
            "status": eligibility.status,
            "confidence": eligibility.confidence,
            "criteria": eligibility.criteria or [],
            "explanation": eligibility.explanation,
            "evaluated_at": _iso(eligibility.evaluated_at),
        }
    elif preview is not None:
        elig_block = {
            "status": preview["eligibility_status"],
            "confidence": preview["eligibility"]["confidence"],
            "criteria": preview["eligibility"]["criteria"],
            "explanation": preview["eligibility"]["explanation"],
            "evaluated_at": preview["evaluated_at"],
        }
    elif breakdown and isinstance(breakdown.get("eligibility"), dict):
        elig_block = {
            "status": breakdown["eligibility"].get("status"),
            "confidence": breakdown["eligibility"].get("confidence"),
            "criteria": [],
            "explanation": breakdown["eligibility"].get("explanation"),
            "evaluated_at": _iso(match.evaluated_at) if match is not None else None,
        }
    elif match is not None and match.eligibility_status:
        # Legacy matches (pre-Phase-3 runs) only carry the status column.
        elig_block = {
            "status": match.eligibility_status,
            "confidence": None,
            "criteria": [],
            "explanation": None,
            "evaluated_at": _iso(match.evaluated_at),
        }

    match_block: dict | None = None
    if match is not None:
        match_block = {
            "match_id": str(match.id),
            "match_score": match.match_score,
            "suitability_score": match.suitability_score,
            "priority_score": match.priority_score,
            "classification": match.classification,
            "eligibility_status": match.eligibility_status,
            "skill_gap": _skill_gaps_for(match),
            "matched_skills": _matched_skills_for(match),
            "match_reasons": _match_reason_lines(match),
            "score_breakdown": breakdown,
            "explanation": (breakdown or {}).get("summary"),
            "evaluated_at": _iso(match.evaluated_at),
            "persisted": True,
        }
    elif preview is not None:
        match_block = {
            "match_id": None,
            "match_score": None,
            "suitability_score": preview["suitability_score"],
            "priority_score": preview["priority_score"],
            "classification": preview["classification"],
            "eligibility_status": preview["eligibility_status"],
            "skill_gap": list(preview["skill_gap_detail"].get("missing") or []),
            "matched_skills": list(preview["skill_gap_detail"].get("matched") or []),
            "match_reasons": list(preview["reasons"]),
            "score_breakdown": preview["score_breakdown"],
            "explanation": preview["explanation"],
            "evaluated_at": preview["evaluated_at"],
            "persisted": False,
        }

    skill_gap_detail = None
    if breakdown and isinstance(breakdown.get("skill_gap"), dict):
        skill_gap_detail = breakdown["skill_gap"]
    elif preview is not None:
        skill_gap_detail = preview["skill_gap_detail"]
    else:
        resume = await latest_parsed_resume(db, user.id)
        if resume is not None:
            pref_row = await get_preferences(db, user.id)
            prefs = effective_preferences(pref_row)
            profile = extract_candidate_profile(parsed_resume_dict(resume.parsed_json), prefs)
            try:
                skill_gap_detail = analyze_skill_gap(job, profile, requirements)
            except Exception:  # noqa: BLE001
                skill_gap_detail = None

    recommendation_block = None
    from app.models.portal import JobRecommendation
    from app.services.recommendation_engine import recommendation_to_dict

    rec_row = (await db.execute(
        select(JobRecommendation).where(
            JobRecommendation.user_id == user.id, JobRecommendation.job_id == job.id
        )
    )).scalar_one_or_none()
    if rec_row is not None:
        recommendation_block = recommendation_to_dict(rec_row)

    return {
        "job": card,
        "job_detail": _job_detail(job).model_dump(),
        "match": match_block,
        "eligibility": elig_block,
        "skill_gap": skill_gap_detail,
        "recommendation": recommendation_block,
        "state": {
            "is_saved": bool(state.is_saved) if state is not None else False,
            "is_excluded": bool(state.is_excluded) if state is not None else False,
            "reason": state.reason if state is not None else None,
        },
        "application": (
            {
                "application_id": str(application.id),
                "status": application.status,
                "resume_id": application.resume_id,
                "resume_version": application.resume_version,
                "approved_at": _iso(application.approved_at),
                "applied_at": _iso(application.applied_at),
            }
            if application is not None else None
        ),
        "match_reasons": list((breakdown or {}).get("reasons") or []),
        "explanation": (breakdown or {}).get("summary"),
    }


# ---------------------------------------------------------------------------
# Matching (legacy + additive fields)
# ---------------------------------------------------------------------------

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
        count=result.get("count", len(result["matches"])),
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
            # Phase 3 additive fields
            "suitability_score": match.suitability_score,
            "priority_score": match.priority_score,
            "classification": match.classification,
            "eligibility_status": match.eligibility_status,
            "score_breakdown": match.score_breakdown,
            "evaluated_at": _iso(match.evaluated_at),
        })
    return items
