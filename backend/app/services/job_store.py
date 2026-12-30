"""Job persistence: normalization, validation, deduplication and freshness (Phase 1/2).

All sources — built-in adapters, manual URL/description import, bulk CSV/JSON
and job-alert email imports — flow through `upsert_job` so they share the
same normalization and dedup guarantees.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.job_agent import extract_job_skills
from app.config import settings
from app.models.job import Job
from app.services.normalization import (
    JobValidationError,
    description_similarity,
    normalize_job_record,
)

DEDUP_SIMILARITY_THRESHOLD = 0.55
DUPLICATE_REVIEW_THRESHOLD = 0.75  # below this, ambiguous merges get human review


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def validate_job_record(raw: dict) -> dict:
    """Normalize + validate a raw listing; raises JobValidationError."""
    record = normalize_job_record(raw)
    # Normalization already enforces source/external_id/title; extra guard:
    if len(record["title"]) < 2:
        raise JobValidationError("title is too short")
    return record


def _listing_status_for(record: dict, now: datetime) -> str:
    expires = _aware(record.get("expires_at"))
    if expires is not None and expires < now:
        return "expired"
    return "active"


async def _find_duplicate(
    session: AsyncSession, record: dict, now: datetime
) -> tuple[Job | None, str | None, float | None]:
    """Return (existing_job, reason, confidence) when the record duplicates a stored job.

    Confidence is deterministic (1.0 exact ids, 0.95 dedup hash, otherwise a
    weighted company/title/location/description match) and drives the
    manual-review flag for ambiguous merges.
    """
    # 1. Exact source + external id is handled separately by the caller.
    # 2. Canonical URL match.
    canonical = record.get("canonical_url")
    if canonical:
        found = (await session.execute(
            select(Job).where(Job.canonical_url == canonical).limit(1)
        )).scalar_one_or_none()
        if found is not None:
            return found, "canonical_url", 1.0

    dedup_hash = record.get("dedup_hash")
    norm_company = record.get("normalized_company")
    norm_title = record.get("normalized_title")
    candidates: list[Job] = []
    if dedup_hash:
        candidates.extend((await session.execute(
            select(Job).where(Job.dedup_hash == dedup_hash).limit(10)
        )).scalars().all())
    if norm_company and norm_title:
        candidates.extend((await session.execute(
            select(Job).where(
                Job.normalized_company == norm_company,
                Job.normalized_title == norm_title,
            ).limit(10)
        )).scalars().all())
    seen_ids: set[str] = set()
    new_desc = record.get("raw_description") or ""
    new_loc = record.get("normalized_location") or ""
    best: tuple[Job, str, float] | None = None
    for cand in candidates:
        if str(cand.id) in seen_ids:
            continue
        seen_ids.add(str(cand.id))
        c_company = cand.normalized_company or ""
        c_title = cand.normalized_title or ""
        c_loc = cand.normalized_location or ""
        if not (norm_company and norm_title and c_company == norm_company and c_title == norm_title):
            continue
        # Location compatibility: equal, or both missing; different cities/onsite
        # locations are treated as separate vacancies.
        if c_loc and new_loc and c_loc != new_loc:
            continue
        if bool(c_loc) != bool(new_loc):
            # One listing has a location and the other does not: only merge
            # with strong description evidence.
            pass
        old_desc = cand.raw_description or ""
        if not old_desc.strip() or not new_desc.strip():
            # Never merge based on company+title alone when descriptions are
            # missing — could be two genuinely different vacancies.
            continue
        similarity = description_similarity(old_desc, new_desc)
        if similarity >= DEDUP_SIMILARITY_THRESHOLD:
            confidence = min(1.0, 0.5 + 0.45 * similarity + (0.05 if c_loc and new_loc else 0.0))
            if best is None or confidence > best[2]:
                best = (cand, "similar_listing", round(confidence, 3))
    if best is not None:
        return best
    return None, None, None


async def _upsert_listing(
    session: AsyncSession,
    *,
    job: Job,
    source: str,
    external_id: str,
    record: dict,
    now: datetime,
    duplicate_of_source: str | None = None,
    duplicate_confidence: float | None = None,
    dedup_reason: str | None = None,
) -> None:
    """Record source-level provenance for this listing (Phase 5).

    Cross-source duplicates keep their own listing row pointing at the
    canonical job — source attribution is preserved, never overwritten.
    """
    from app.models.portal import JobSourceListing

    listing = (await session.execute(
        select(JobSourceListing).where(
            JobSourceListing.source == source,
            JobSourceListing.external_id == external_id,
        )
    )).scalar_one_or_none()
    if listing is None:
        listing = JobSourceListing(
            job_id=job.id, source=source, external_id=external_id, first_seen_at=now
        )
        session.add(listing)
    elif str(listing.job_id) != str(job.id):
        # The same external listing now resolves to a different canonical job
        # (a merge decision changed): repoint it.
        listing.job_id = job.id
    listing.url = record.get("url") or listing.url
    listing.canonical_url = record.get("canonical_url") or listing.canonical_url
    listing.company = record.get("company") or listing.company
    listing.title = record.get("title") or listing.title
    listing.listing_status = _listing_status_for(record, now)
    listing.duplicate_of_source = duplicate_of_source
    listing.duplicate_confidence = duplicate_confidence
    listing.dedup_reason = dedup_reason
    listing.last_seen_at = now


def _apply_record_to_job(job: Job, record: dict, now: datetime, *, is_new: bool) -> None:
    """Copy normalized record fields onto a Job row."""
    job.title = record["title"]
    job.company = record.get("company")
    job.location = record.get("location")
    job.salary_min = record.get("salary_min")
    job.salary_max = record.get("salary_max")
    job.salary_currency = record.get("salary_currency")
    job.raw_description = record.get("raw_description")
    job.url = record.get("url")
    job.canonical_url = record.get("canonical_url")
    job.posted_at = record.get("posted_at")
    job.expires_at = record.get("expires_at")
    job.work_mode = record.get("work_mode")
    job.employment_type = record.get("employment_type")
    job.domain = record.get("domain")
    job.experience_level = record.get("experience_level")
    job.normalized_company = record.get("normalized_company")
    job.normalized_title = record.get("normalized_title")
    job.normalized_location = record.get("normalized_location")
    job.dedup_hash = record.get("dedup_hash")
    job.listing_status = _listing_status_for(record, now)
    job.last_checked_at = now
    job.last_source_update_at = now
    job.updated_at = now
    if is_new:
        job.created_at = now


async def upsert_job(
    session: AsyncSession,
    raw: dict,
    *,
    now: datetime | None = None,
) -> dict:
    """Insert or update a normalized job, deduplicating safely.

    Returns {"status": "inserted"|"updated"|"duplicate", "job": Job,
             "dedup_reason": str|None, "changes": list[str]}
    """
    now = now or _utcnow()
    precomputed_skills: list[str] | None = None
    raw_skills = raw.get("skills") if isinstance(raw, dict) else None
    if isinstance(raw_skills, (list, tuple)):
        cleaned = [str(s).strip() for s in raw_skills if str(s).strip()]
        if cleaned:
            precomputed_skills = list(dict.fromkeys(cleaned))
    record = validate_job_record(raw)
    source = record["source"]
    external_id = record["external_id"]

    existing = (await session.execute(
        select(Job).where(Job.source == source, Job.external_id == external_id)
    )).scalar_one_or_none()

    changes: list[str] = []
    if existing is not None:
        # Same source & id: refresh the listing once a source re-confirms it.
        old_values = {
            "title": existing.title, "company": existing.company, "location": existing.location,
            "raw_description": existing.raw_description, "url": existing.url,
            "salary_min": existing.salary_min, "salary_max": existing.salary_max,
            "posted_at": existing.posted_at, "expires_at": existing.expires_at,
        }
        previous_seen = existing.last_checked_at
        # Only overwrite optional fields when the new record actually carries data
        # (prevents a minimal re-send from wiping stored details).
        merged = dict(record)
        for key in ("company", "location", "raw_description", "url", "posted_at",
                    "expires_at", "salary_min", "salary_max", "salary_currency"):
            if merged.get(key) in (None, ""):
                merged[key] = old_values.get(key if key != "raw_description" else "raw_description")
                if key == "url":
                    merged["url"] = old_values["url"]
        # Re-normalize fields if we restored missing values.
        if merged.get("raw_description") != record.get("raw_description") or merged.get("company") != record.get("company") or merged.get("location") != record.get("location"):
            merged = normalize_job_record({**merged, "source": source, "external_id": external_id})
        reqs = dict(existing.structured_requirements or {})
        if precomputed_skills:
            reqs["skills"] = precomputed_skills
        elif not reqs.get("skills"):
            reqs = {**reqs, "skills": extract_job_skills(merged["title"], merged.get("raw_description") or "")}
        _apply_record_to_job(existing, merged, now, is_new=False)
        existing.structured_requirements = reqs
        for key, old in old_values.items():
            if getattr(existing, key) != old:
                changes.append(key)
        await _upsert_listing(
            session, job=existing, source=source, external_id=external_id,
            record=merged, now=now,
        )
        await session.flush()
        return {
            "status": "updated",
            "job": existing,
            "dedup_reason": None,
            "changes": changes,
            "reconfirmed": previous_seen is not None,
        }

    dup, reason, confidence = await _find_duplicate(session, record, now)
    if dup is not None:
        # Cross-source duplicate: keep the original row (source attribution),
        # record where else it was seen and refresh freshness metadata.
        reqs = dict(dup.structured_requirements or {})
        seen = list(reqs.get("seen_sources") or [])
        seen_entry = {"source": source, "external_id": external_id, "url": record.get("url")}
        if not any(s.get("source") == source and s.get("external_id") == external_id for s in seen):
            seen.append(seen_entry)
        reqs["seen_sources"] = seen[-10:]
        # Ambiguous merges (moderate confidence) are flagged for human review
        # instead of silently accepted.
        if confidence is not None and confidence < DUPLICATE_REVIEW_THRESHOLD:
            reqs["duplicate_review"] = {
                "confidence": confidence,
                "reason": reason,
                "duplicate_source": source,
                "duplicate_external_id": external_id,
            }
        else:
            reqs.pop("duplicate_review", None)
        if not reqs.get("skills"):
            reqs["skills"] = precomputed_skills or extract_job_skills(dup.title, dup.raw_description or "")
        dup.structured_requirements = reqs
        dup.last_checked_at = now
        dup.last_source_update_at = now
        dup.updated_at = now
        if dup.listing_status == "expired" and _listing_status_for(record, now) == "active":
            dup.listing_status = "active"
        # Fill missing optional details without overwriting the original source's.
        if not dup.canonical_url and record.get("canonical_url"):
            dup.canonical_url = record["canonical_url"]
        if not dup.url and record.get("url"):
            dup.url = record["url"]
        await _upsert_listing(
            session, job=dup, source=source, external_id=external_id,
            record=record, now=now,
            duplicate_of_source=str(dup.source), duplicate_confidence=confidence,
            dedup_reason=reason,
        )
        await session.flush()
        return {
            "status": "duplicate",
            "job": dup,
            "dedup_reason": reason,
            "duplicate_confidence": confidence,
            "changes": ["last_checked_at"],
        }

    job = Job(source=source, external_id=external_id)
    _apply_record_to_job(job, record, now, is_new=True)
    skills = precomputed_skills or extract_job_skills(record["title"], record.get("raw_description") or "")
    job.structured_requirements = {"skills": skills, "source_attribution": source}
    session.add(job)
    await session.flush()
    await _upsert_listing(
        session, job=job, source=source, external_id=external_id,
        record=record, now=now,
    )
    return {"status": "inserted", "job": job, "dedup_reason": None, "changes": []}


def external_id_for_manual(url: str | None, title: str, company: str | None = None) -> str:
    """Stable synthetic external id for manual imports (URL-based when present)."""
    basis = (url or "") .strip().lower()
    if not basis:
        basis = f"{title.strip().lower()}|{(company or '').strip().lower()}"
    digest = hashlib.sha256(basis.encode("utf-8")).hexdigest()[:20]
    return f"manual-{digest}"


def refresh_job_status(job: Job, now: datetime | None = None) -> str:
    """Update listing_status from expires_at / posting age; never invents dates."""
    now = now or _utcnow()
    expires = _aware(job.expires_at)
    if expires is not None and expires < now:
        job.listing_status = "expired"
    elif job.listing_status in ("expired", "closed") and (expires is None or expires >= now):
        job.listing_status = "active"
    elif job.listing_status == "active":
        posted = _aware(job.posted_at)
        if posted is not None and posted < now - timedelta(days=settings.JOB_STALE_AFTER_DAYS):
            job.listing_status = "stale"
    return job.listing_status


async def refresh_catalog_statuses(session: AsyncSession, *, now: datetime | None = None) -> int:
    """Mark expired/stale listings where reliable dates are available."""
    now = now or _utcnow()
    jobs = (await session.execute(select(Job))).scalars().all()
    changed = 0
    for job in jobs:
        before = job.listing_status
        after = refresh_job_status(job, now)
        if after != before:
            changed += 1
    if changed:
        await session.flush()
    return changed


def job_to_detail(job: Job) -> dict:
    return {
        "job_id": str(job.id),
        "source": job.source,
        "external_id": job.external_id,
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "salary_currency": job.salary_currency,
        "raw_description": job.raw_description,
        "structured_requirements": job.structured_requirements,
        "url": job.url,
        "posted_at": job.posted_at.isoformat() if job.posted_at else None,
        "expires_at": job.expires_at.isoformat() if job.expires_at else None,
        "work_mode": job.work_mode,
        "employment_type": job.employment_type,
        "domain": job.domain,
        "experience_level": job.experience_level,
        "listing_status": job.listing_status,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "last_checked_at": job.last_checked_at.isoformat() if job.last_checked_at else None,
        "last_source_update_at": (
            job.last_source_update_at.isoformat() if job.last_source_update_at else None
        ),
    }
