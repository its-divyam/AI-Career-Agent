"""Daily job-hunting reports (Phase 6): metrics, markdown, upsert."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.application import Application
from app.models.job import (
    DailyReport,
    DiscoveryRun,
    Job,
    JobMatch,
    JobSourceRun,
)
from app.services.preferences import effective_preferences, get_preferences


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _on_date(dt: datetime | None, target: date) -> bool:
    dt = _aware(dt)
    return dt is not None and dt.date() == target


def _class_counts(matches: list[JobMatch], report_date: date | None) -> dict:
    counts = {
        "excellent": 0, "strong": 0, "moderate": 0, "low": 0,
        "needs_review": 0, "ineligible": 0, "evaluated": 0,
    }
    for m in matches:
        if report_date is not None:
            if not _on_date(m.evaluated_at, report_date):
                continue
        counts["evaluated"] += 1
        cls = m.classification or ""
        if cls == "Excellent Match":
            counts["excellent"] += 1
        elif cls == "Strong Match":
            counts["strong"] += 1
        elif cls == "Moderate Match":
            counts["moderate"] += 1
        elif cls == "Low Match":
            counts["low"] += 1
        elif cls == "Needs Review":
            counts["needs_review"] += 1
        elif cls == "Ineligible":
            counts["ineligible"] += 1
    return counts


async def compute_daily_metrics(
    session: AsyncSession,
    user_id: str,
    report_date: date | None = None,
    *,
    now: datetime | None = None,
) -> dict:
    now = now or datetime.now(timezone.utc)
    report_date = report_date or now.date()

    runs = (await session.execute(
        select(DiscoveryRun).where(DiscoveryRun.user_id == user_id)
    )).scalars().all()
    day_runs = [r for r in runs if r.run_date == report_date]
    stats_sum = {
        "jobs_fetched": 0,
        "jobs_normalized": 0,
        "jobs_inserted": 0,
        "jobs_updated": 0,
        "jobs_duplicates": 0,
        "jobs_rejected": 0,
        "jobs_rejected_preferences": 0,
        "sources_succeeded": 0,
        "sources_failed": 0,
    }
    for run in day_runs:
        s = run.stats or {}
        for key in stats_sum:
            try:
                stats_sum[key] += int(s.get(key) or 0)
            except (TypeError, ValueError):
                pass

    matches = (await session.execute(
        select(JobMatch).where(JobMatch.user_id == user_id)
    )).scalars().all()
    day_counts = _class_counts(matches, report_date)
    current_counts = _class_counts(matches, None)

    apps = (await session.execute(
        select(Application).where(Application.user_id == user_id)
    )).scalars().all()
    apps_by_status: dict[str, int] = {}
    for app in apps:
        apps_by_status[app.status] = apps_by_status.get(app.status, 0) + 1
    new_drafts = sum(1 for a in apps if _on_date(a.created_at, report_date))
    approved_today = sum(1 for a in apps if _on_date(a.approved_at, report_date))
    applied_today = sum(1 for a in apps if _on_date(a.applied_at, report_date))
    pending_review = sum(1 for a in apps if a.status in ("drafted", "needs_review"))

    source_runs = (await session.execute(
        select(JobSourceRun).where(JobSourceRun.user_id == user_id)
    )).scalars().all()
    failed_sources = []
    for sr in source_runs:
        if sr.status == "failed" and _on_date(sr.started_at, report_date):
            failed_sources.append({
                "source": sr.source,
                "error": (sr.error_message or "unknown error")[:200],
                "at": sr.started_at.isoformat() if sr.started_at else None,
            })

    # Upcoming deadlines from matched active jobs (next 7 days).
    deadline_rows = (await session.execute(
        select(Job, JobMatch)
        .join(JobMatch, JobMatch.job_id == Job.id)
        .where(
            JobMatch.user_id == user_id,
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
        }
        for job, _ in deadline_rows
    ]

    # Top relevant opportunities (current ranked matches, excluding ineligible).
    top_rows = (await session.execute(
        select(JobMatch, Job)
        .join(Job, Job.id == JobMatch.job_id)
        .where(JobMatch.user_id == user_id)
        .order_by(
            JobMatch.priority_score.desc().nullslast(),
            JobMatch.suitability_score.desc().nullslast(),
            JobMatch.match_score.desc(),
        )
        .limit(25)
    )).all()
    top_opportunities = []
    for match, job in top_rows:
        if match.classification in ("Ineligible",):
            continue
        if job.listing_status in ("expired", "closed"):
            continue
        breakdown = match.score_breakdown or {}
        reasons = list(breakdown.get("reasons") or [])
        if not reasons:
            mr = match.match_reasons or {}
            if mr.get("matched") is not None:
                reasons = [f"{len(mr.get('matched', []))} of {mr.get('total_required', 0)} required skills matched"]
        gap = (match.skill_gap or {}).get("missing", [])
        if isinstance(match.skill_gap, dict) and "missing" not in match.skill_gap and "required" in match.skill_gap:
            gap = match.skill_gap.get("missing", [])
        top_opportunities.append({
            "job_id": str(job.id),
            "title": job.title,
            "company": job.company,
            "location": job.location,
            "suitability_score": match.suitability_score if match.suitability_score is not None else match.match_score,
            "priority_score": match.priority_score,
            "match_score": match.match_score,
            "classification": match.classification,
            "eligibility_status": match.eligibility_status,
            "main_reasons": reasons[:3],
            "skill_gaps": list(gap)[:8],
            "url": job.url,
            "source": job.source,
        })
        if len(top_opportunities) >= 5:
            break

    return {
        "report_date": report_date.isoformat(),
        "jobs_discovered": stats_sum["jobs_fetched"],
        "jobs_normalized": stats_sum["jobs_normalized"],
        "unique_jobs_added": stats_sum["jobs_inserted"],
        "jobs_updated": stats_sum["jobs_updated"],
        "duplicates_ignored": stats_sum["jobs_duplicates"],
        "jobs_rejected_eligibility": day_counts["ineligible"] if day_counts["evaluated"] else stats_sum["jobs_rejected"],
        "jobs_rejected_preferences": stats_sum["jobs_rejected_preferences"],
        "jobs_matching_profile": max(
            0, day_counts["evaluated"] - day_counts["ineligible"]
        ),
        "excellent_matches": day_counts["excellent"],
        "strong_matches": day_counts["strong"],
        "moderate_matches": day_counts["moderate"],
        "low_matches": day_counts["low"],
        "needs_review_matches": day_counts["needs_review"],
        "ineligible_matches": day_counts["ineligible"],
        "discovery_runs": len(day_runs),
        "sources_succeeded": stats_sum["sources_succeeded"],
        "sources_failed": stats_sum["sources_failed"],
        "failed_sources": failed_sources,
        "new_application_drafts": new_drafts,
        "pending_reviews": pending_review,
        "approved_applications": approved_today,
        "applications_submitted": applied_today,
        "applications_by_status": apps_by_status,
        "upcoming_deadlines": upcoming_deadlines,
        "top_opportunities": top_opportunities,
        "current_match_counts": current_counts,
    }


def render_daily_markdown(metrics: dict, report_date: date) -> str:
    lines = [
        f"# Daily Job-Hunting Report — {report_date.isoformat()}",
        "",
        "## Discovery",
        f"- Jobs discovered: {metrics.get('jobs_discovered', 0)}",
        f"- Unique jobs added: {metrics.get('unique_jobs_added', 0)}",
        f"- Duplicate jobs ignored: {metrics.get('duplicates_ignored', 0)}",
        f"- Rejected by eligibility filters: {metrics.get('jobs_rejected_eligibility', 0)}",
        f"- Jobs matching your profile: {metrics.get('jobs_matching_profile', 0)}",
        f"- Excellent matches: {metrics.get('excellent_matches', 0)}",
        f"- Strong matches: {metrics.get('strong_matches', 0)}",
        f"- Moderate matches: {metrics.get('moderate_matches', 0)}",
        f"- Needs review: {metrics.get('needs_review_matches', 0)}",
        f"- Failed source integrations: {metrics.get('sources_failed', 0)}",
        "",
        "## Applications",
        f"- New application drafts: {metrics.get('new_application_drafts', 0)}",
        f"- Pending reviews: {metrics.get('pending_reviews', 0)}",
        f"- Approved applications: {metrics.get('approved_applications', 0)}",
        f"- Applications submitted: {metrics.get('applications_submitted', 0)}",
        "",
    ]
    failed = metrics.get("failed_sources") or []
    if failed:
        lines.append("## Failed Sources")
        for item in failed:
            lines.append(f"- {item.get('source')}: {item.get('error')}")
        lines.append("")
    deadlines = metrics.get("upcoming_deadlines") or []
    if deadlines:
        lines.append("## Upcoming Deadlines (next 7 days)")
        for d in deadlines:
            lines.append(
                f"- {d.get('title')} at {d.get('company') or 'Unknown'} — closes {str(d.get('expires_at'))[:10]}"
            )
        lines.append("")
    top = metrics.get("top_opportunities") or []
    if top:
        lines.append("## Top Opportunities")
        for item in top:
            score = item.get("suitability_score")
            score_text = f"{score}%" if score is not None else "n/a"
            lines.append(
                f"- **{item.get('title')}** at {item.get('company') or 'Unknown'} — "
                f"{item.get('classification') or 'Match'} ({score_text}, {item.get('eligibility_status') or 'unknown'})"
            )
            if item.get("main_reasons"):
                lines.append(f"  - Why: {'; '.join(item['main_reasons'][:2])}")
            if item.get("skill_gaps"):
                lines.append(f"  - Skill gaps: {', '.join(item['skill_gaps'][:5])}")
            if item.get("url"):
                lines.append(f"  - Link: {item['url']}")
        lines.append("")
    else:
        lines.append("## Top Opportunities")
        lines.append("No ranked opportunities yet — configure preferences and run discovery.")
        lines.append("")
    return "\n".join(lines)


async def generate_daily_report(
    session: AsyncSession,
    *,
    user_id: str,
    report_date: date | None = None,
    now: datetime | None = None,
) -> DailyReport:
    now = now or datetime.now(timezone.utc)
    report_date = report_date or now.date()
    metrics = await compute_daily_metrics(session, user_id, report_date, now=now)
    markdown = render_daily_markdown(metrics, report_date)
    existing = (await session.execute(
        select(DailyReport).where(
            DailyReport.user_id == user_id,
            DailyReport.report_date == report_date,
        )
    )).scalar_one_or_none()
    if existing is None:
        report = DailyReport(
            user_id=user_id,
            report_date=report_date,
            metrics=metrics,
            markdown=markdown,
        )
        session.add(report)
    else:
        existing.metrics = metrics
        existing.markdown = markdown
        report = existing
    await session.flush()
    return report
