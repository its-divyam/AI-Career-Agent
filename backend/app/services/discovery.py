"""Automated per-user job discovery pipeline (Phase 1).

Pipeline steps:
  1. Load user preferences + latest parsed resume
  2. Fetch from enabled sources (isolated per-source failures + retries)
  3. Normalize / validate / deduplicate every record via `upsert_job`
  4. Filter expired listings (only when reliable dates exist)
  5. Apply preference exclusions
  6. Evaluate eligibility + suitability/priority scores (deterministic)
  7. Persist JobMatch + JobEligibility, create deduped notifications
  8. Upsert the daily discovery report

Scheduled runs use `run_key = scheduled:{date}:{user_id}` so beat retries or
overlapping triggers never duplicate a completed run (crashed/stale running
rows are recovered, failed rows are retried).
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.job_agent import score_match
from app.config import settings
from app.models.job import (
    DiscoveryRun,
    Job,
    JobEligibility,
    JobMatch,
    JobSourceRun,
)
from app.models.resume import Resume
from app.services.daily_reports import generate_daily_report
from app.services.eligibility import job_is_excluded_by_preferences
from app.services.job_sources import (
    ADAPTERS,
    fetch_source_jobs,
    get_adapter,
)
from app.services.job_store import refresh_job_status, upsert_job
from app.services.matching import (
    job_requirements,
    parsed_resume_dict,
    persist_job_evaluation,
)
from app.services.normalization import JobValidationError
from app.services.notifications import (
    generate_reminder_notifications,
    notify_matches,
    notify_source_failure,
)
from app.services.preferences import (
    active_user_ids,
    effective_preferences,
    get_or_create_preferences,
)
from app.services.profile import extract_candidate_profile

logger = logging.getLogger("skillgraph.discovery")

STALE_RUNNING_MINUTES = 60

_CLASS_STAT_KEYS = {
    "Excellent Match": "excellent_matches",
    "Strong Match": "strong_matches",
    "Moderate Match": "moderate_matches",
    "Low Match": "low_matches",
    "Needs Review": "needs_review",
    "Ineligible": "ineligible",
}


class NoParsedResumeError(ValueError):
    """Raised when a user has no parsed resume to match against."""


class DiscoveryNotFoundError(ValueError):
    """Raised when a requested discovery run does not exist for the user."""


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _empty_stats() -> dict:
    return {
        "jobs_fetched": 0,
        "jobs_normalized": 0,
        "jobs_inserted": 0,
        "jobs_updated": 0,
        "jobs_duplicates": 0,
        "jobs_rejected": 0,
        "jobs_rejected_preferences": 0,
        "jobs_filtered_expired": 0,
        "sources_succeeded": 0,
        "sources_failed": 0,
        "sources_skipped": 0,
        "matches_evaluated": 0,
        "matches_created": 0,
        "matches_updated": 0,
        "excellent_matches": 0,
        "strong_matches": 0,
        "moderate_matches": 0,
        "low_matches": 0,
        "needs_review": 0,
        "ineligible": 0,
        "evaluation_errors": 0,
        "notifications_created": 0,
        "recommendations_computed": 0,
        "recommendation_errors": 0,
        "internship_alerts": 0,
    }


async def latest_parsed_resume(session: AsyncSession, user_id: str) -> Resume | None:
    # JSON columns may store Python None as JSON 'null' (not SQL NULL), so
    # filtering in SQL with IS NOT NULL is unreliable across backends. Filter
    # on the deserialized value instead.
    rows = (await session.execute(
        select(Resume)
        .where(Resume.user_id == user_id)
        .order_by(Resume.created_at.desc(), Resume.version.desc())
    )).scalars().all()
    for resume in rows:
        if resume.parsed_json:
            return resume
    return None


def make_run_key(trigger: str, run_date: date, user_id: str, explicit: str | None = None) -> str:
    if explicit:
        return str(explicit)[:128]
    if trigger == "scheduled":
        return f"scheduled:{run_date.isoformat()}:{user_id}"[:128]
    return (
        f"manual:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}:"
        f"{uuid.uuid4().hex[:8]}:{user_id}"
    )[:128]


async def _claim_run(
    session: AsyncSession,
    *,
    user_id: str,
    trigger: str,
    run_date: date,
    run_key: str,
    now: datetime,
) -> tuple[DiscoveryRun, str]:
    """Create or claim a DiscoveryRun. Returns (run, state)."""
    existing = (await session.execute(
        select(DiscoveryRun).where(DiscoveryRun.run_key == run_key)
    )).scalar_one_or_none()
    if existing is not None:
        if trigger == "scheduled":
            if existing.status == "success":
                return existing, "already_completed"
            if existing.status == "running":
                started = _aware(existing.started_at)
                if started is not None and (now - started) < timedelta(minutes=STALE_RUNNING_MINUTES):
                    return existing, "already_running"
            # Failed or stale-running scheduled run: retry in place.
            await session.execute(
                delete(JobSourceRun).where(JobSourceRun.discovery_run_id == existing.id)
            )
            existing.status = "running"
            existing.started_at = now
            existing.finished_at = None
            existing.error = None
            existing.stats = None
            existing.trigger = trigger
            existing.run_date = run_date
            await session.flush()
            return existing, "retry"
        # Manual run with an explicit duplicate key: idempotent skip.
        return existing, "already_completed"

    run = DiscoveryRun(
        user_id=user_id,
        run_key=run_key,
        run_date=run_date,
        trigger=trigger,
        status="running",
        started_at=now,
    )
    try:
        async with session.begin_nested():
            session.add(run)
            await session.flush()
    except IntegrityError:
        existing = (await session.execute(
            select(DiscoveryRun).where(DiscoveryRun.run_key == run_key)
        )).scalar_one_or_none()
        if existing is None:
            raise
        return existing, "already_completed"
    return run, "created"


def _fetched_count(fetched: dict) -> int:
    jobs = fetched.get("jobs") or []
    rejected = int(fetched.get("rejected") or 0)
    return len(jobs) + max(0, rejected)


async def run_discovery_for_user(
    session: AsyncSession,
    *,
    user_id: str,
    trigger: str = "manual",
    run_date: date | None = None,
    run_key: str | None = None,
    now: datetime | None = None,
    fetch_fn=None,
    per_source_limit: int | None = None,
    create_report: bool = True,
) -> dict:
    """Run the complete discovery pipeline for one user.

    `fetch_fn(source, prefs, limit)` can override network fetching (tests).
    Raises NoParsedResumeError when the user has no parsed resume.
    Provider failures, malformed records and evaluation errors are isolated.
    """
    now = _aware(now) or datetime.now(timezone.utc)
    run_date = run_date or now.date()
    trigger = "scheduled" if trigger == "scheduled" else "manual"

    resume = await latest_parsed_resume(session, user_id)
    if resume is None:
        raise NoParsedResumeError("No parsed resume is available for this user")

    pref_row = await get_or_create_preferences(session, user_id)
    prefs = effective_preferences(pref_row)
    parsed = parsed_resume_dict(resume.parsed_json)
    profile = extract_candidate_profile(parsed, prefs)
    resume_skills = [str(s) for s in (parsed.get("skills") or [])]

    key = make_run_key(trigger, run_date, user_id, run_key)
    run, claim_state = await _claim_run(
        session, user_id=user_id, trigger=trigger, run_date=run_date,
        run_key=key, now=now,
    )
    if claim_state in ("already_completed", "already_running"):
        return {
            "run_id": str(run.id),
            "run_key": run.run_key,
            "run_date": run.run_date.isoformat(),
            "status": "skipped",
            "trigger": trigger,
            "skipped": True,
            "reason": claim_state,
            "existing_status": run.status,
            "stats": run.stats or {},
            "sources": [],
            "error": None,
        }

    stats = _empty_stats()
    source_summaries: list[dict] = []
    processed_jobs: dict[str, Job] = {}
    limit = int(per_source_limit or settings.DAILY_DISCOVERY_LIMIT_PER_SOURCE)

    try:
        enabled_sources = [
            s for s in (prefs.get("enabled_sources") or [])
            if s in ADAPTERS and ADAPTERS[s].supports_auto_fetch
        ]
        enabled_sources = list(dict.fromkeys(enabled_sources))

        # --- Fetch + normalize + upsert (per-source isolated) ---
        for source in enabled_sources:
            adapter = get_adapter(source)
            source_run = JobSourceRun(
                discovery_run_id=run.id,
                user_id=user_id,
                source=source,
                trigger=trigger,
                status="running",
                started_at=now,
            )
            session.add(source_run)
            await session.flush()

            if not adapter.credentials_configured():
                reason = (
                    f"not configured (set ADZUNA_APP_ID and ADZUNA_APP_KEY)"
                    if source == "adzuna"
                    else None
                )
                if reason is None:
                    health = await adapter.health_check()
                    reason = str(health.get("message") or "not configured")
                source_run.status = "skipped"
                source_run.error_message = reason
                source_run.finished_at = now
                source_run.duration_ms = 0
                stats["sources_skipped"] += 1
                source_summaries.append({
                    "source": source, "status": "skipped",
                    "error": reason,
                    "jobs_fetched": 0, "jobs_inserted": 0, "jobs_updated": 0,
                    "jobs_duplicates": 0, "jobs_rejected": 0,
                    "rate_limited": False, "attempts": 0,
                })
                await session.flush()
                continue

            t0 = time.perf_counter()
            try:
                if fetch_fn is not None:
                    fetched = await fetch_fn(source, prefs, limit)
                else:
                    fetched = await fetch_source_jobs(source, prefs, limit=limit)
            except Exception as exc:  # noqa: BLE001 — provider isolation contract
                fetched = {
                    "source": source,
                    "jobs": [],
                    "error": str(exc)[:300] or exc.__class__.__name__,
                    "rejected": 0,
                    "rate_limited": False,
                    "attempts": 1,
                }

            jobs = list(fetched.get("jobs") or [])
            error = fetched.get("error")
            source_run.error_message = str(error)[:500] if error else None
            source_run.jobs_fetched = _fetched_count(fetched)
            source_run.jobs_rejected = max(0, int(fetched.get("rejected") or 0))
            source_run.rate_limited = bool(fetched.get("rate_limited"))

            for record in jobs:
                try:
                    up = await upsert_job(session, record, now=now)
                except JobValidationError:
                    source_run.jobs_rejected += 1
                    continue
                except Exception as exc:  # noqa: BLE001 — one bad record never sinks the batch
                    logger.warning("upsert failed for source %s: %s", source, str(exc)[:200])
                    source_run.jobs_rejected += 1
                    continue
                source_run.jobs_normalized += 1
                status = up["status"]
                if status == "inserted":
                    source_run.jobs_inserted += 1
                elif status == "updated":
                    source_run.jobs_updated += 1
                else:
                    source_run.jobs_duplicates += 1
                job_obj = up["job"]
                processed_jobs[str(job_obj.id)] = job_obj

            source_run.duration_ms = int((time.perf_counter() - t0) * 1000)
            source_run.finished_at = now
            if error:
                source_run.status = "failed"
                stats["sources_failed"] += 1
                await notify_source_failure(session, user_id, source, str(error), prefs, now=now)
            elif source_run.jobs_rejected > 0 and source_run.jobs_normalized > 0:
                source_run.status = "partial"
                stats["sources_succeeded"] += 1
            elif source_run.jobs_rejected > 0 and source_run.jobs_normalized == 0:
                source_run.status = "partial"
                stats["sources_succeeded"] += 1
            else:
                source_run.status = "success"
                stats["sources_succeeded"] += 1

            stats["jobs_fetched"] += source_run.jobs_fetched
            stats["jobs_normalized"] += source_run.jobs_normalized
            stats["jobs_inserted"] += source_run.jobs_inserted
            stats["jobs_updated"] += source_run.jobs_updated
            stats["jobs_duplicates"] += source_run.jobs_duplicates
            stats["jobs_rejected"] += source_run.jobs_rejected

            source_summaries.append({
                "source": source,
                "status": source_run.status,
                "error": source_run.error_message,
                "jobs_fetched": source_run.jobs_fetched,
                "jobs_normalized": source_run.jobs_normalized,
                "jobs_inserted": source_run.jobs_inserted,
                "jobs_updated": source_run.jobs_updated,
                "jobs_duplicates": source_run.jobs_duplicates,
                "jobs_rejected": source_run.jobs_rejected,
                "rate_limited": source_run.rate_limited,
                "attempts": int(fetched.get("attempts") or 0),
            })
            await session.flush()

        # --- Evaluate unique jobs from this run ---
        notify_pairs: list[tuple[Job, dict]] = []
        for job in processed_jobs.values():
            refresh_job_status(job, now)
            if job.listing_status in ("expired", "closed", "removed"):
                stats["jobs_filtered_expired"] += 1
                continue

            excluded_reason = job_is_excluded_by_preferences(job, prefs)
            if excluded_reason:
                stats["jobs_rejected_preferences"] += 1
                await session.execute(
                    delete(JobMatch).where(
                        JobMatch.user_id == user_id, JobMatch.job_id == job.id
                    )
                )
                await session.execute(
                    delete(JobEligibility).where(
                        JobEligibility.user_id == user_id, JobEligibility.job_id == job.id
                    )
                )
                continue

            try:
                reqs = job_requirements(job)
                legacy_score, legacy_reasons, legacy_gap = score_match(resume_skills, reqs)
                async with session.begin_nested():
                    match, advanced, created = await persist_job_evaluation(
                        session,
                        user_id=user_id,
                        job=job,
                        profile=profile,
                        preferences=prefs,
                        resume_skills=resume_skills,
                        legacy={
                            "match_score": legacy_score,
                            "match_reasons": legacy_reasons,
                            "skill_gap": legacy_gap,
                        },
                        now=now,
                        requirements=reqs,
                    )
            except Exception as exc:  # noqa: BLE001 — isolate per-job failures
                logger.warning("evaluation failed for job %s: %s", job.id, str(exc)[:200])
                stats["evaluation_errors"] += 1
                continue

            stats["matches_evaluated"] += 1
            if created:
                stats["matches_created"] += 1
            else:
                stats["matches_updated"] += 1
            class_key = _CLASS_STAT_KEYS.get(advanced["classification"])
            if class_key:
                stats[class_key] += 1
            notify_pairs.append((job, advanced))

            # --- Personalized recommendation (aggregation Phase 8) ---
            # Separate ranking signal persisted alongside (never replacing)
            # the legacy match score and eligibility.
            try:
                from app.services.recommendation_engine import (
                    compute_recommendation,
                    persist_recommendation,
                    run_ats_for_job,
                )

                ats_total, ats_result = await run_ats_for_job(parsed, job, prefs)
                rec = await compute_recommendation(
                    job, profile, prefs,
                    ats_total=ats_total, ats_result=ats_result,
                    eligibility=advanced.get("eligibility"), now=now,
                )
                await persist_recommendation(
                    session, user_id=user_id, job=job, result=rec, now=now
                )
                stats["recommendations_computed"] += 1
                if (job.employment_type or "") == "internship" and rec.score >= 50:
                    from app.services.notifications import notify_internship_match

                    stats["internship_alerts"] += await notify_internship_match(
                        session, user_id, job, rec, prefs, now=now
                    )
            except Exception as exc:  # noqa: BLE001 — ranking is additive
                logger.warning(
                    "recommendation failed for job %s: %s", job.id, str(exc)[:200]
                )
                stats["recommendation_errors"] += 1

        # --- Notifications ---
        try:
            stats["notifications_created"] += await notify_matches(
                session, user_id, notify_pairs, prefs, now=now
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("match notifications failed for user %s: %s", user_id, str(exc)[:200])
        try:
            await generate_reminder_notifications(session, user_id, prefs, now=now)
        except Exception as exc:  # noqa: BLE001
            logger.warning("reminder notifications failed for user %s: %s", user_id, str(exc)[:200])

        run.status = "success"
        run.finished_at = now
        run.error = None
        run.stats = dict(stats)
        await session.flush()

        # --- Daily report (upserted; never fails the run) ---
        if create_report:
            try:
                report = await generate_daily_report(
                    session, user_id=user_id, report_date=run_date, now=now
                )
                stats["daily_report_id"] = str(report.id)
                run.stats = dict(stats)
                await session.flush()
            except Exception as exc:  # noqa: BLE001
                logger.warning("daily report failed for user %s: %s", user_id, str(exc)[:200])
                stats["daily_report_error"] = str(exc)[:200]
                run.stats = dict(stats)
                await session.flush()

        return {
            "run_id": str(run.id),
            "run_key": run.run_key,
            "run_date": run.run_date.isoformat(),
            "status": "success",
            "trigger": trigger,
            "skipped": False,
            "stats": stats,
            "sources": source_summaries,
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001 — record failure for monitoring
        logger.exception("discovery failed for user %s", user_id)
        error_text = (str(exc) or exc.__class__.__name__)[:1000]
        try:
            await session.rollback()
        except Exception:  # noqa: BLE001
            pass
        try:
            failed = (await session.execute(
                select(DiscoveryRun).where(DiscoveryRun.run_key == key)
            )).scalar_one_or_none()
            if failed is None:
                failed = DiscoveryRun(
                    user_id=user_id,
                    run_key=key,
                    run_date=run_date,
                    trigger=trigger,
                )
                session.add(failed)
            failed.status = "failed"
            failed.started_at = failed.started_at or now
            failed.finished_at = now
            failed.error = error_text
            failed.stats = stats
            await session.flush()
            return {
                "run_id": str(failed.id),
                "run_key": failed.run_key,
                "run_date": run_date.isoformat(),
                "status": "failed",
                "trigger": trigger,
                "skipped": False,
                "stats": stats,
                "sources": source_summaries,
                "error": error_text,
            }
        except Exception:  # noqa: BLE001
            logger.exception("could not persist discovery failure for user %s", user_id)
            return {
                "run_id": None,
                "run_key": key,
                "run_date": run_date.isoformat(),
                "status": "failed",
                "trigger": trigger,
                "skipped": False,
                "stats": stats,
                "sources": source_summaries,
                "error": error_text,
            }


async def run_discovery_for_all_users(
    session: AsyncSession,
    *,
    trigger: str = "scheduled",
    run_date: date | None = None,
    now: datetime | None = None,
    fetch_fn=None,
    commit: bool = True,
    run_key: str | None = None,
    per_source_limit: int | None = None,
    create_report: bool = True,
) -> dict:
    """Scheduled discovery fan-out across active users (parsed resume + enabled).

    Commits per user so a failure for one user never discards another's work.
    ``run_key`` lets callers bucket runs (e.g. six-hourly sync) so beat
    retries stay idempotent without colliding with the daily discovery key.
    """
    now = _aware(now) or datetime.now(timezone.utc)
    run_date = run_date or now.date()
    user_ids = await active_user_ids(session, require_resume=True)
    results: list[dict] = []
    succeeded = failed = skipped = 0

    for uid in user_ids:
        try:
            res = await run_discovery_for_user(
                session, user_id=uid, trigger=trigger, run_date=run_date,
                now=now, fetch_fn=fetch_fn, run_key=run_key,
                per_source_limit=per_source_limit, create_report=create_report,
            )
            if commit:
                await session.commit()
            results.append({"user_id": uid, **res})
            if res["status"] == "success":
                succeeded += 1
            elif res.get("skipped"):
                skipped += 1
            else:
                failed += 1
        except NoParsedResumeError:
            if commit:
                await session.rollback()
            skipped += 1
            results.append({
                "user_id": uid, "status": "skipped", "reason": "no_parsed_resume",
                "skipped": True,
            })
        except Exception as exc:  # noqa: BLE001
            if commit:
                await session.rollback()
            failed += 1
            logger.exception("discovery task failed for user %s", uid)
            results.append({
                "user_id": uid, "status": "failed",
                "error": str(exc)[:300], "skipped": False,
            })

    return {
        "run_date": run_date.isoformat(),
        "user_count": len(user_ids),
        "succeeded": succeeded,
        "failed": failed,
        "skipped": skipped,
        "results": results,
    }
