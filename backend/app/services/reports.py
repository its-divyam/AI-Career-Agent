"""Weekly progress reports: metrics, markdown rendering, persistence.

Used by the Celery beat task (all users, Mondays 08:00 UTC) and the
on-demand POST /reports/weekly/generate endpoint (current user).
"""

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.application import Application
from app.models.job import Job, JobMatch
from app.models.report import ProgressReport
from app.models.resume import Resume
from app.models.skill import SkillGapResult

APP_STATUSES = ("drafted", "approved", "applied", "withdrawn")


def week_start_for(dt: datetime | None = None) -> date:
    """Monday (UTC) of the week containing `dt` (default: now)."""
    d = (dt or datetime.now(timezone.utc)).date()
    return d - timedelta(days=d.weekday())


async def compute_metrics(session: AsyncSession, user_id: str) -> dict:
    resumes = (
        await session.execute(
            select(func.count()).select_from(Resume).where(Resume.user_id == user_id)
        )
    ).scalar_one()

    gaps = (
        await session.execute(
            select(func.count())
            .select_from(SkillGapResult)
            .where(SkillGapResult.user_id == user_id)
        )
    ).scalar_one()

    match_rows = (
        await session.execute(
            select(func.count(), func.avg(JobMatch.match_score)).where(
                JobMatch.user_id == user_id
            )
        )
    ).one()
    matches_count, avg_score = match_rows[0], match_rows[1]

    status_rows = (
        await session.execute(
            select(Application.status, func.count())
            .where(Application.user_id == user_id)
            .group_by(Application.status)
        )
    ).all()
    by_status = {s: 0 for s in APP_STATUSES}
    for status, count in status_rows:
        by_status[status] = count
    applications_total = sum(by_status.values())

    catalog_size = (
        await session.execute(select(func.count()).select_from(Job))
    ).scalar_one()

    return {
        "resumes": resumes,
        "skill_gap_analyses": gaps,
        "matches": matches_count,
        "avg_match_score": round(float(avg_score), 1) if avg_score is not None else None,
        "applications_total": applications_total,
        "applications_by_status": by_status,
        "jobs_in_catalog": catalog_size,
    }


def render_markdown(metrics: dict, week_start: date) -> str:
    by_status = metrics.get("applications_by_status") or {}
    avg = metrics.get("avg_match_score")
    lines = [
        f"# Weekly Progress Report — week of {week_start.isoformat()}",
        "",
        "## Snapshot",
        f"- Resumes on file: {metrics.get('resumes', 0)}",
        f"- Skill-gap analyses: {metrics.get('skill_gap_analyses', 0)}",
        f"- Job matches: {metrics.get('matches', 0)}"
        + (f" (avg score {avg}%)" if avg is not None else ""),
        f"- Applications: {metrics.get('applications_total', 0)} total",
    ]
    for status in APP_STATUSES:
        lines.append(f"  - {status}: {by_status.get(status, 0)}")
    lines += [
        f"- Jobs in catalog: {metrics.get('jobs_in_catalog', 0)}",
        "",
        "## Highlights",
    ]
    highlights = []
    if metrics.get("applications_by_status", {}).get("applied", 0):
        highlights.append(
            f"{by_status['applied']} application(s) marked applied — nice follow-through."
        )
    if metrics.get("matches", 0):
        highlights.append(
            f"You have {metrics['matches']} scored match(es); "
            "review the top ones and import more external jobs if the catalog feels thin."
        )
    if metrics.get("skill_gap_analyses", 0):
        highlights.append(
            f"{metrics['skill_gap_analyses']} skill-gap analysis run(s) on file — "
            "pick one missing skill and start a project this week."
        )
    if not highlights:
        highlights.append(
            "Quiet week — upload a resume or run a skill-gap analysis to get started."
        )
    lines += [f"- {h}" for h in highlights]
    lines.append("")
    return "\n".join(lines)


async def generate_weekly_report(
    session: AsyncSession, *, user_id: str, week_start: date | None = None
) -> ProgressReport:
    """Compute metrics + markdown and upsert the report for the week."""
    week_start = week_start or week_start_for()
    metrics = await compute_metrics(session, user_id)
    markdown = render_markdown(metrics, week_start)

    result = await session.execute(
        select(ProgressReport).where(
            ProgressReport.user_id == user_id,
            ProgressReport.week_start == week_start,
        )
    )
    report = result.scalar_one_or_none()
    if report is None:
        report = ProgressReport(
            user_id=user_id, week_start=week_start, metrics=metrics, markdown=markdown
        )
        session.add(report)
    else:
        report.metrics = metrics
        report.markdown = markdown
    await session.flush()
    return report
