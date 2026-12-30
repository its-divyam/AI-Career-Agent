"""Dashboard overview aggregation (Phase 5/6)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.application import Application
from app.models.job import (
    DailyReport,
    DiscoveryRun,
    Job,
    JobMatch,
    Notification,
    UserJobState,
)
from app.models.user import User
from app.services.application_status import ALLOWED_STATUSES, allowed_next_statuses
from app.services.source_health import source_health_summary
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _notification_dict(n: Notification) -> dict:
    return {
        "notification_id": str(n.id),
        "kind": n.kind,
        "title": n.title,
        "body": n.body,
        "link": n.link,
        "severity": n.severity,
        "is_read": bool(n.is_read),
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


@router.get("/overview")
async def dashboard_overview(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)

    saved_jobs = (await db.execute(
        select(func.count()).select_from(UserJobState).where(
            UserJobState.user_id == user.id, UserJobState.is_saved.is_(True)
        )
    )).scalar_one()
    excluded_jobs = (await db.execute(
        select(func.count()).select_from(UserJobState).where(
            UserJobState.user_id == user.id, UserJobState.is_excluded.is_(True)
        )
    )).scalar_one()

    matches = (await db.execute(
        select(JobMatch).where(JobMatch.user_id == user.id)
    )).scalars().all()
    match_classification = {
        "excellent": 0, "strong": 0, "moderate": 0, "low": 0,
        "needs_review": 0, "ineligible": 0, "unclassified": 0,
    }
    for m in matches:
        cls = m.classification or ""
        if cls == "Excellent Match":
            match_classification["excellent"] += 1
        elif cls == "Strong Match":
            match_classification["strong"] += 1
        elif cls == "Moderate Match":
            match_classification["moderate"] += 1
        elif cls == "Low Match":
            match_classification["low"] += 1
        elif cls == "Needs Review":
            match_classification["needs_review"] += 1
        elif cls == "Ineligible":
            match_classification["ineligible"] += 1
        else:
            match_classification["unclassified"] += 1

    apps = (await db.execute(
        select(Application, Job)
        .join(Job, Job.id == Application.job_id)
        .where(Application.user_id == user.id)
        .order_by(Application.updated_at.desc(), Application.created_at.desc())
    )).all()
    apps_by_status = {status: 0 for status in ALLOWED_STATUSES}
    for app, _job in apps:
        apps_by_status[app.status] = apps_by_status.get(app.status, 0) + 1
    pending_statuses = ("drafted", "needs_review")
    pending_review_items = [
        {
            "application_id": str(app.id),
            "job_id": str(app.job_id),
            "job_title": job.title,
            "company": job.company,
            "status": app.status,
            "updated_at": app.updated_at.isoformat() if app.updated_at else None,
            "allowed_next_statuses": allowed_next_statuses(app.status),
        }
        for app, job in apps
        if app.status in pending_statuses
    ][:10]
    pending_review_count = sum(
        1 for app, _job in apps if app.status in pending_statuses
    )

    # Top opportunities (excluding ineligible/closed).
    top_rows = (await db.execute(
        select(JobMatch, Job)
        .join(Job, Job.id == JobMatch.job_id)
        .where(JobMatch.user_id == user.id)
        .order_by(
            JobMatch.priority_score.desc().nullslast(),
            JobMatch.suitability_score.desc().nullslast(),
            JobMatch.match_score.desc(),
        )
        .limit(25)
    )).all()
    top_opportunities = []
    for match, job in top_rows:
        if match.classification == "Ineligible":
            continue
        if job.listing_status in ("expired", "closed"):
            continue
        breakdown = match.score_breakdown or {}
        reasons = list(breakdown.get("reasons") or [])
        if not reasons and isinstance(match.match_reasons, dict):
            if match.match_reasons.get("matched") is not None:
                reasons = [
                    f"{len(match.match_reasons.get('matched', []))} of "
                    f"{match.match_reasons.get('total_required', 0)} required skills matched"
                ]
        gap = match.skill_gap or {}
        missing = gap.get("missing") if isinstance(gap, dict) else []
        if not isinstance(missing, list):
            missing = []
        top_opportunities.append({
            "job_id": str(job.id),
            "title": job.title,
            "company": job.company,
            "location": job.location,
            "url": job.url,
            "source": job.source,
            "work_mode": job.work_mode,
            "match_score": match.match_score,
            "suitability_score": (
                match.suitability_score if match.suitability_score is not None else match.match_score
            ),
            "priority_score": match.priority_score,
            "classification": match.classification,
            "eligibility_status": match.eligibility_status,
            "main_reasons": reasons[:3],
            "skill_gaps": missing[:8],
        })
        if len(top_opportunities) >= 5:
            break

    # Upcoming deadlines from matched active jobs (next 7 days).
    deadline_rows = (await db.execute(
        select(Job, JobMatch)
        .join(JobMatch, JobMatch.job_id == Job.id)
        .where(
            JobMatch.user_id == user.id,
            Job.expires_at.isnot(None),
            Job.expires_at >= now,
            Job.expires_at <= now + timedelta(days=7),
        )
        .order_by(Job.expires_at.asc())
        .limit(10)
    )).all()
    upcoming_deadlines = [
        {
            "job_id": str(job.id),
            "title": job.title,
            "company": job.company,
            "expires_at": job.expires_at.isoformat() if job.expires_at else None,
            "url": job.url,
        }
        for job, _ in deadline_rows
    ]

    upcoming_interviews = []
    upcoming_followups = []
    for app, job in apps:
        interview = _aware(app.interview_at)
        if interview is not None and interview >= now - timedelta(days=1):
            if interview <= now + timedelta(days=30):
                upcoming_interviews.append({
                    "application_id": str(app.id),
                    "job_title": job.title,
                    "company": job.company,
                    "status": app.status,
                    "interview_at": interview.isoformat(),
                })
        follow = _aware(app.follow_up_at)
        if follow is not None and follow >= now - timedelta(days=1):
            if follow <= now + timedelta(days=30):
                upcoming_followups.append({
                    "application_id": str(app.id),
                    "job_title": job.title,
                    "company": job.company,
                    "status": app.status,
                    "follow_up_at": follow.isoformat(),
                })
    upcoming_interviews.sort(key=lambda x: x["interview_at"])
    upcoming_followups.sort(key=lambda x: x["follow_up_at"])

    latest_run = (await db.execute(
        select(DiscoveryRun)
        .where(DiscoveryRun.user_id == user.id)
        .order_by(DiscoveryRun.started_at.desc())
        .limit(1)
    )).scalar_one_or_none()
    latest_report = (await db.execute(
        select(DailyReport)
        .where(DailyReport.user_id == user.id)
        .order_by(DailyReport.report_date.desc())
        .limit(1)
    )).scalar_one_or_none()

    unread_count = (await db.execute(
        select(func.count()).select_from(Notification).where(
            Notification.user_id == user.id, Notification.is_read.is_(False)
        )
    )).scalar_one()
    recent_notifications = (await db.execute(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(5)
    )).scalars().all()

    health = await source_health_summary(db, user.id)
    failed_sources = [
        {
            "source": source,
            "last_error": entry.get("last_error"),
            "last_failure_at": entry.get("last_failure_at"),
            "error_count": entry.get("error_count", 0),
        }
        for source, entry in health.items()
        if entry.get("last_failure_at")
    ]

    return {
        "generated_at": now.isoformat(),
        "counts": {
            "saved_jobs": saved_jobs,
            "excluded_jobs": excluded_jobs,
            "matches_total": len(matches),
            "applications_total": len(apps),
            "pending_reviews": pending_review_count,
            "unread_notifications": unread_count,
        },
        "match_classification": match_classification,
        "applications_by_status": apps_by_status,
        "top_opportunities": top_opportunities,
        "pending_review_items": pending_review_items,
        "upcoming_deadlines": upcoming_deadlines,
        "upcoming_interviews": upcoming_interviews,
        "upcoming_followups": upcoming_followups,
        "latest_discovery": (
            {
                "run_id": str(latest_run.id),
                "run_date": latest_run.run_date.isoformat() if latest_run.run_date else None,
                "trigger": latest_run.trigger,
                "status": latest_run.status,
                "started_at": latest_run.started_at.isoformat() if latest_run.started_at else None,
                "finished_at": latest_run.finished_at.isoformat() if latest_run.finished_at else None,
                "stats": latest_run.stats or {},
                "error": latest_run.error,
            }
            if latest_run is not None else None
        ),
        "latest_daily_report": (
            {
                "report_id": str(latest_report.id),
                "report_date": (
                    latest_report.report_date.isoformat() if latest_report.report_date else None
                ),
                "metrics": latest_report.metrics or {},
                "updated_at": (
                    latest_report.updated_at.isoformat() if latest_report.updated_at else None
                ),
            }
            if latest_report is not None else None
        ),
        "recent_notifications": [_notification_dict(n) for n in recent_notifications],
        "source_issues": failed_sources,
    }
