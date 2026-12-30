"""Weekly progress reports: metrics, markdown rendering, persistence.

Used by the Celery beat task (all users, Mondays 08:00 UTC) and the
on-demand POST /reports/weekly/generate endpoint (current user).

Phase 6 extends the metrics additively (week-over-week comparisons,
application conversion, job-source/domain trends, common skill gaps and
interview/offer progress) while preserving every legacy metric key and
markdown line.
"""

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.application import Application
from app.models.job import DiscoveryRun, Job, JobMatch
from app.models.report import ProgressReport
from app.models.resume import Resume
from app.models.skill import SkillGapResult

APP_STATUSES = ("drafted", "approved", "applied", "withdrawn")
ALL_PIPELINE_STATUSES = (
    "discovered", "shortlisted", "drafted", "needs_review", "approved",
    "applied", "assessment", "interview", "offer", "rejected", "withdrawn",
    "archived",
)
SUBMITTED_STATUSES = ("applied", "assessment", "interview", "offer")
# Minimum denominator before a ratio is shown (avoids misleading stats).
MIN_RATIO_SAMPLE = 3


def week_start_for(dt: datetime | None = None) -> date:
    """Monday (UTC) of the week containing `dt` (default: now)."""
    d = (dt or datetime.now(timezone.utc)).date()
    return d - timedelta(days=d.weekday())


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _week_bounds(week_start: date) -> tuple[datetime, datetime, datetime]:
    start = datetime.combine(week_start, time.min, tzinfo=timezone.utc)
    end = start + timedelta(days=7)
    prev_start = start - timedelta(days=7)
    return start, end, prev_start


def _in_range(dt: datetime | None, start: datetime, end: datetime) -> bool:
    aware = _aware(dt)
    return aware is not None and start <= aware < end


def _ratio(numerator: int, denominator: int) -> dict:
    reliable = denominator >= MIN_RATIO_SAMPLE
    return {
        "numerator": numerator,
        "denominator": denominator,
        "sample_size": denominator,
        "value": round(numerator / denominator, 4) if reliable and denominator else None,
        "percent": round(100.0 * numerator / denominator, 1) if reliable and denominator else None,
        "reliable": reliable,
    }


def _gap_skills(gap_obj) -> list[str]:
    if isinstance(gap_obj, dict):
        missing = gap_obj.get("missing")
        if missing is None and "required" in gap_obj:
            missing = gap_obj.get("missing", [])
        gap_obj = missing
    if not isinstance(gap_obj, list):
        return []
    out = []
    for item in gap_obj:
        text = str(item).strip()
        if text:
            out.append(text)
    return out


async def _activity_for_week(
    session: AsyncSession,
    user_id: str,
    apps: list[Application],
    matches: list[JobMatch],
    week_start: date,
) -> dict:
    start, end, _ = _week_bounds(week_start)
    return {
        "applications_created": sum(1 for a in apps if _in_range(a.created_at, start, end)),
        "applications_approved": sum(1 for a in apps if _in_range(a.approved_at, start, end)),
        "applications_submitted": sum(1 for a in apps if _in_range(a.applied_at, start, end)),
        "matches_created": sum(1 for m in matches if _in_range(m.created_at, start, end)),
    }


async def compute_metrics(
    session: AsyncSession,
    user_id: str,
    week_start: date | None = None,
) -> dict:
    week_start = week_start or week_start_for()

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

    # ---- Phase 6 additive metrics (ownership-scoped) -------------------
    apps = (await session.execute(
        select(Application).where(Application.user_id == user_id)
    )).scalars().all()
    matches = (await session.execute(
        select(JobMatch).where(JobMatch.user_id == user_id)
    )).scalars().all()

    approved_or_beyond = sum(
        1 for a in apps
        if a.approved_at is not None
        or a.status in ("approved", "applied", "assessment", "interview", "offer")
    )
    submitted_count = sum(
        1 for a in apps
        if a.applied_at is not None or a.status in SUBMITTED_STATUSES
    )
    interview_count = sum(
        1 for a in apps
        if a.interview_at is not None or a.status in ("interview", "offer")
    )
    offer_count = sum(1 for a in apps if a.status == "offer")
    rejection_count = sum(1 for a in apps if a.status == "rejected")

    conversion = {
        "applications_total": len(apps),
        "approved_or_beyond": approved_or_beyond,
        "submitted": submitted_count,
        "interviews": interview_count,
        "offers": offer_count,
        "rejections": rejection_count,
        "approval_rate": _ratio(approved_or_beyond, len(apps)),
        "application_to_interview_ratio": _ratio(interview_count, submitted_count),
        "interview_to_offer_ratio": _ratio(offer_count, interview_count),
        "min_ratio_sample": MIN_RATIO_SAMPLE,
    }
    interview_offer_progress = {
        "submitted": submitted_count,
        "assessment": sum(1 for a in apps if a.status == "assessment"),
        "interview": interview_count,
        "offer": offer_count,
        "rejected": rejection_count,
        "withdrawn": sum(1 for a in apps if a.status == "withdrawn"),
        "current_status_counts": {
            status: sum(1 for a in apps if a.status == status)
            for status in ALL_PIPELINE_STATUSES
        },
    }

    current_activity = await _activity_for_week(session, user_id, apps, matches, week_start)
    prev_week = week_start - timedelta(days=7)
    previous_activity = await _activity_for_week(
        session, user_id, apps, matches, prev_week
    )
    app_activity = {
        "week_start": week_start.isoformat(),
        "previous_week_start": prev_week.isoformat(),
        "current_week": current_activity,
        "previous_week": previous_activity,
    }

    prev_report = (await session.execute(
        select(ProgressReport).where(
            ProgressReport.user_id == user_id,
            ProgressReport.week_start == prev_week,
        )
    )).scalar_one_or_none()
    prev_metrics = prev_report.metrics if prev_report is not None else None

    def _delta(current, previous):
        if previous is None:
            return {"current": current, "previous": None, "delta": None}
        delta = current - previous if isinstance(current, (int, float)) and isinstance(previous, (int, float)) else None
        return {"current": current, "previous": previous, "delta": delta}

    week_over_week = {
        "week_start": week_start.isoformat(),
        "previous_week_start": prev_week.isoformat(),
        "previous_report_available": prev_report is not None,
        "deltas": {
            "resumes": _delta(
                resumes, prev_metrics.get("resumes") if isinstance(prev_metrics, dict) else None
            ),
            "matches": _delta(
                matches_count, prev_metrics.get("matches") if isinstance(prev_metrics, dict) else None
            ),
            "avg_match_score": _delta(
                round(float(avg_score), 1) if avg_score is not None else None,
                prev_metrics.get("avg_match_score") if isinstance(prev_metrics, dict) else None,
            ),
            "applications_total": _delta(
                applications_total,
                prev_metrics.get("applications_total") if isinstance(prev_metrics, dict) else None,
            ),
        },
        "activity": {
            key: {
                "current": current_activity[key],
                "previous": previous_activity[key],
                "delta": current_activity[key] - previous_activity[key],
            }
            for key in current_activity
        },
    }

    # Per-source performance for jobs this user has matched/applied to.
    match_job_rows = (await session.execute(
        select(JobMatch, Job)
        .join(Job, Job.id == JobMatch.job_id)
        .where(JobMatch.user_id == user_id)
    )).all()
    source_stats: dict[str, dict] = {}
    domain_stats: dict[str, dict] = {}
    gap_counts: dict[str, dict] = {}

    def _source_entry(name: str) -> dict:
        return source_stats.setdefault(name, {
            "source": name, "matches": 0, "score_sum": 0.0,
            "excellent_matches": 0, "strong_matches": 0,
            "applications": 0, "submitted": 0, "interviews": 0, "offers": 0,
        })

    def _domain_entry(name: str) -> dict:
        return domain_stats.setdefault(name, {
            "domain": name, "matches": 0, "score_sum": 0.0,
            "excellent_matches": 0, "strong_matches": 0, "applications": 0,
        })

    for match, job in match_job_rows:
        source = job.source or "unknown"
        s = _source_entry(source)
        s["matches"] += 1
        score = match.suitability_score if match.suitability_score is not None else match.match_score
        try:
            score_val = float(score or 0.0)
        except (TypeError, ValueError):
            score_val = 0.0
        s["score_sum"] += score_val
        if match.classification == "Excellent Match":
            s["excellent_matches"] += 1
        elif match.classification == "Strong Match":
            s["strong_matches"] += 1
        domain = job.domain or "Uncategorized"
        d = _domain_entry(domain)
        d["matches"] += 1
        d["score_sum"] += score_val
        if match.classification == "Excellent Match":
            d["excellent_matches"] += 1
        elif match.classification == "Strong Match":
            d["strong_matches"] += 1
        # Skill gaps once per matched job.
        per_match_gaps: set[str] = set()
        for g in _gap_skills(match.skill_gap):
            per_match_gaps.add(g)
        breakdown = match.score_breakdown if isinstance(match.score_breakdown, dict) else {}
        rich_gap = breakdown.get("skill_gap")
        if isinstance(rich_gap, dict):
            for g in _gap_skills(rich_gap):
                per_match_gaps.add(g)
        for g in per_match_gaps:
            key = g.strip().lower()
            if not key:
                continue
            entry = gap_counts.setdefault(key, {"skill": g.strip(), "count": 0})
            entry["count"] += 1

    app_job_ids = {str(a.job_id) for a in apps}
    job_meta: dict[str, tuple[str, str]] = {}
    if app_job_ids:
        for job_id, source, domain in (await session.execute(
            select(Job.id, Job.source, Job.domain).where(Job.id.in_(app_job_ids))
        )).all():
            job_meta[str(job_id)] = (source or "unknown", domain or "Uncategorized")

    for app in apps:
        source, domain = job_meta.get(str(app.job_id), ("unknown", "Uncategorized"))
        s = _source_entry(source)
        d = _domain_entry(domain)
        s["applications"] += 1
        d["applications"] += 1
        if app.applied_at is not None or app.status in SUBMITTED_STATUSES:
            s["submitted"] += 1
        if app.interview_at is not None or app.status in ("interview", "offer"):
            s["interviews"] += 1
        if app.status == "offer":
            s["offers"] += 1

    most_successful_sources = []
    for s in source_stats.values():
        matches_n = s["matches"]
        most_successful_sources.append({
            "source": s["source"],
            "matches": matches_n,
            "avg_match_score": round(s["score_sum"] / matches_n, 1) if matches_n else None,
            "excellent_matches": s["excellent_matches"],
            "strong_matches": s["strong_matches"],
            "applications": s["applications"],
            "submitted": s["submitted"],
            "interviews": s["interviews"],
            "offers": s["offers"],
        })
    most_successful_sources.sort(
        key=lambda x: (-x["applications"], -x["submitted"], -x["matches"], x["source"])
    )

    domain_trends = []
    for d in domain_stats.values():
        matches_n = d["matches"]
        domain_trends.append({
            "domain": d["domain"],
            "matches": matches_n,
            "avg_match_score": round(d["score_sum"] / matches_n, 1) if matches_n else None,
            "excellent_matches": d["excellent_matches"],
            "strong_matches": d["strong_matches"],
            "applications": d["applications"],
        })
    domain_trends.sort(key=lambda x: (-x["matches"], x["domain"]))

    # Skill-gap records from dedicated skill-gap analyses (one count per
    # analysis row per skill) merged with match-derived gaps.
    for gap_row in (await session.execute(
        select(SkillGapResult).where(SkillGapResult.user_id == user_id)
    )).scalars().all():
        seen_in_analysis: set[str] = set()
        for g in _gap_skills(gap_row.missing):
            key = g.strip().lower()
            if not key or key in seen_in_analysis:
                continue
            seen_in_analysis.add(key)
            entry = gap_counts.setdefault(key, {"skill": g.strip(), "count": 0})
            entry["analysis_count"] = entry.get("analysis_count", 0) + 1

    common_skill_gaps = []
    for entry in gap_counts.values():
        count = max(int(entry.get("count", 0)), int(entry.get("analysis_count", 0)))
        if count <= 0:
            continue
        common_skill_gaps.append({
            "skill": entry["skill"],
            "count": count,
            "from_matches": int(entry.get("count", 0)),
            "from_analyses": int(entry.get("analysis_count", 0)),
        })
    common_skill_gaps.sort(key=lambda x: (-x["count"], x["skill"].lower()))
    common_skill_gaps = common_skill_gaps[:10]
    total_gap_events = sum(x["count"] for x in common_skill_gaps)

    return {
        "resumes": resumes,
        "skill_gap_analyses": gaps,
        "matches": matches_count,
        "avg_match_score": round(float(avg_score), 1) if avg_score is not None else None,
        "applications_total": applications_total,
        "applications_by_status": by_status,
        "jobs_in_catalog": catalog_size,
        # Additive Phase 6 sections
        "week_over_week": week_over_week,
        "application_conversion": conversion,
        "application_activity": app_activity,
        "most_successful_job_sources": most_successful_sources,
        "domain_trends": domain_trends,
        "common_skill_gaps": common_skill_gaps,
        "skill_gap_total_events": total_gap_events,
        "interview_offer_progress": interview_offer_progress,
    }


def _fmt_ratio(section: dict) -> str:
    if not section.get("reliable") or section.get("value") is None:
        return (
            f"not enough data (n={section.get('sample_size', 0)}; "
            f"needs at least {MIN_RATIO_SAMPLE})"
        )
    pct = section.get("percent")
    return f"{pct}% ({section.get('numerator')}/{section.get('denominator')})"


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

    wow = metrics.get("week_over_week")
    if isinstance(wow, dict):
        lines += ["## Week-over-Week", ""]
        deltas = wow.get("deltas") or {}
        for key in ("resumes", "matches", "avg_match_score", "applications_total"):
            item = deltas.get(key) or {}
            prev = item.get("previous")
            delta = item.get("delta")
            if prev is None:
                lines.append(f"- {key.replace('_', ' ')}: {item.get('current')} (no previous report)")
            else:
                sign = "+" if isinstance(delta, (int, float)) and delta > 0 else ""
                lines.append(
                    f"- {key.replace('_', ' ')}: {item.get('current')} "
                    f"(previous {prev}, change {sign}{delta})"
                )
        activity = wow.get("activity") or {}
        for key in ("applications_created", "applications_submitted", "matches_created"):
            item = activity.get(key) or {}
            lines.append(
                f"- {key.replace('_', ' ')} this week: {item.get('current')} "
                f"(previous week {item.get('previous')})"
            )
        lines.append("")

    conversion = metrics.get("application_conversion")
    if isinstance(conversion, dict):
        lines += [
            "## Application Conversion",
            "",
            f"- Approval rate: {_fmt_ratio(conversion.get('approval_rate') or {})}",
            f"- Application-to-interview ratio: {_fmt_ratio(conversion.get('application_to_interview_ratio') or {})}",
            f"- Interview-to-offer ratio: {_fmt_ratio(conversion.get('interview_to_offer_ratio') or {})}",
            "",
        ]

    sources = metrics.get("most_successful_job_sources") or []
    if sources:
        lines += ["## Most Successful Job Sources", ""]
        for s in sources[:5]:
            lines.append(
                f"- {s.get('source')}: {s.get('matches', 0)} matches, "
                f"{s.get('applications', 0)} applications, {s.get('submitted', 0)} submitted"
            )
        lines.append("")

    domains = metrics.get("domain_trends") or []
    if domains:
        lines += ["## Domain Trends", ""]
        for d in domains[:5]:
            lines.append(
                f"- {d.get('domain')}: {d.get('matches', 0)} matches "
                f"(avg score {d.get('avg_match_score')}%)"
            )
        lines.append("")

    gaps = metrics.get("common_skill_gaps") or []
    if gaps:
        lines += ["## Common Skill Gaps", ""]
        for g in gaps[:5]:
            lines.append(f"- {g.get('skill')}: {g.get('count', 0)} mention(s)")
        lines.append("")

    progress = metrics.get("interview_offer_progress")
    if isinstance(progress, dict):
        lines += [
            "## Interview & Offer Progress",
            "",
            f"- Submitted: {progress.get('submitted', 0)}",
            f"- Interviews: {progress.get('interview', 0)}",
            f"- Offers: {progress.get('offer', 0)}",
            f"- Rejections: {progress.get('rejected', 0)}",
            "",
        ]
    return "\n".join(lines)


def _match_classifications(matches: list[JobMatch]) -> dict:
    counts = {
        "excellent": 0, "strong": 0, "moderate": 0, "low": 0,
        "needs_review": 0, "ineligible": 0, "unclassified": 0,
    }
    for m in matches:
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
        else:
            counts["unclassified"] += 1
    return counts


async def compute_analytics(
    session: AsyncSession,
    *,
    user_id: str,
    days: int = 30,
    now: datetime | None = None,
) -> dict:
    """Analytics from persisted per-user data with explicit sample sizes."""
    from app.services.source_health import source_health_summary

    now = _aware(now) or datetime.now(timezone.utc)
    days = max(1, min(int(days), 365))
    end_date = now.date()
    start_date = end_date - timedelta(days=days - 1)
    start_dt = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=timezone.utc)
    day_keys = [(start_date + timedelta(days=i)).isoformat() for i in range(days)]
    discovered = {d: 0 for d in day_keys}
    unique_added = {d: 0 for d in day_keys}
    matches_created = {d: 0 for d in day_keys}
    apps_created = {d: 0 for d in day_keys}
    apps_submitted = {d: 0 for d in day_keys}

    runs = (await session.execute(
        select(DiscoveryRun).where(DiscoveryRun.user_id == user_id)
    )).scalars().all()
    for run in runs:
        if run.run_date is None:
            continue
        key = run.run_date.isoformat()
        if key not in discovered:
            continue
        stats = run.stats or {}
        try:
            discovered[key] += int(stats.get("jobs_fetched") or 0)
            unique_added[key] += int(stats.get("jobs_inserted") or 0)
        except (TypeError, ValueError):
            pass

    matches = (await session.execute(
        select(JobMatch).where(JobMatch.user_id == user_id)
    )).scalars().all()
    for m in matches:
        created = _aware(m.created_at)
        if created is not None and start_dt <= created < end_dt:
            key = created.date().isoformat()
            if key in matches_created:
                matches_created[key] += 1

    apps = (await session.execute(
        select(Application).where(Application.user_id == user_id)
    )).scalars().all()
    for app in apps:
        created = _aware(app.created_at)
        if created is not None and start_dt <= created < end_dt:
            key = created.date().isoformat()
            if key in apps_created:
                apps_created[key] += 1
        applied = _aware(app.applied_at)
        if applied is not None and start_dt <= applied < end_dt:
            key = applied.date().isoformat()
            if key in apps_submitted:
                apps_submitted[key] += 1

    apps_by_status = {status: 0 for status in ALL_PIPELINE_STATUSES}
    for app in apps:
        apps_by_status[app.status] = apps_by_status.get(app.status, 0) + 1

    approved_or_beyond = sum(
        1 for a in apps
        if a.approved_at is not None
        or a.status in ("approved", "applied", "assessment", "interview", "offer")
    )
    submitted_count = sum(
        1 for a in apps
        if a.applied_at is not None or a.status in SUBMITTED_STATUSES
    )
    interview_count = sum(
        1 for a in apps
        if a.interview_at is not None or a.status in ("interview", "offer")
    )
    offer_count = sum(1 for a in apps if a.status == "offer")
    conversion = {
        "applications_total": len(apps),
        "approved_or_beyond": approved_or_beyond,
        "submitted": submitted_count,
        "interviews": interview_count,
        "offers": offer_count,
        "approval_rate": _ratio(approved_or_beyond, len(apps)),
        "application_to_interview_ratio": _ratio(interview_count, submitted_count),
        "interview_to_offer_ratio": _ratio(offer_count, interview_count),
        "min_ratio_sample": MIN_RATIO_SAMPLE,
        "reliable": submitted_count >= MIN_RATIO_SAMPLE,
    }

    # Per-user source performance: health telemetry + matched/applied counts.
    health = await source_health_summary(session, user_id)
    source_counts: dict[str, dict] = {}

    def _src(name: str) -> dict:
        return source_counts.setdefault(name, {
            "source": name, "matches": 0, "applications": 0,
            "submitted": 0, "interviews": 0, "offers": 0,
        })

    match_job_rows = (await session.execute(
        select(JobMatch, Job)
        .join(Job, Job.id == JobMatch.job_id)
        .where(JobMatch.user_id == user_id)
    )).all()
    domain_stats: dict[str, dict] = {}
    for match, job in match_job_rows:
        src = _src(job.source or "unknown")
        src["matches"] += 1
        domain = job.domain or "Uncategorized"
        d = domain_stats.setdefault(domain, {
            "domain": domain, "matches": 0, "score_sum": 0.0,
            "excellent_matches": 0, "strong_matches": 0, "applications": 0,
        })
        d["matches"] += 1
        score = match.suitability_score if match.suitability_score is not None else match.match_score
        try:
            score_val = float(score or 0.0)
        except (TypeError, ValueError):
            score_val = 0.0
        d["score_sum"] += score_val
        if match.classification == "Excellent Match":
            d["excellent_matches"] += 1
        elif match.classification == "Strong Match":
            d["strong_matches"] += 1

    app_job_ids = {str(a.job_id) for a in apps}
    job_meta: dict[str, tuple[str, str]] = {}
    if app_job_ids:
        for job_id, source, domain in (await session.execute(
            select(Job.id, Job.source, Job.domain).where(Job.id.in_(app_job_ids))
        )).all():
            job_meta[str(job_id)] = (source or "unknown", domain or "Uncategorized")
    for app in apps:
        source, domain = job_meta.get(str(app.job_id), ("unknown", "Uncategorized"))
        src = _src(source)
        d = domain_stats.setdefault(domain, {
            "domain": domain, "matches": 0, "score_sum": 0.0,
            "excellent_matches": 0, "strong_matches": 0, "applications": 0,
        })
        src["applications"] += 1
        d["applications"] += 1
        if app.applied_at is not None or app.status in SUBMITTED_STATUSES:
            src["submitted"] += 1
        if app.interview_at is not None or app.status in ("interview", "offer"):
            src["interviews"] += 1
        if app.status == "offer":
            src["offers"] += 1

    source_names = sorted(set(source_counts) | set(health))
    source_performance = []
    for name in source_names:
        h = health.get(name, {})
        c = source_counts.get(name, {
            "matches": 0, "applications": 0, "submitted": 0,
            "interviews": 0, "offers": 0,
        })
        source_performance.append({
            "source": name,
            "runs": h.get("runs", 0),
            "last_run": h.get("last_run"),
            "last_run_at": h.get("last_run_at"),
            "last_success_at": h.get("last_success_at"),
            "last_failure_at": h.get("last_failure_at"),
            "last_error": h.get("last_error"),
            "jobs_fetched_total": h.get("jobs_fetched_total", 0),
            "jobs_normalized_total": h.get("jobs_normalized_total", 0),
            "jobs_stored_total": h.get("jobs_stored_total", 0),
            "jobs_rejected_total": h.get("jobs_rejected_total", 0),
            "error_count": h.get("error_count", 0),
            "rate_limit_events": h.get("rate_limit_events", 0),
            "avg_duration_ms": h.get("avg_duration_ms"),
            "matches": c["matches"],
            "applications": c["applications"],
            "submitted": c["submitted"],
            "interviews": c["interviews"],
            "offers": c["offers"],
        })
    source_performance.sort(
        key=lambda x: (-x["jobs_fetched_total"], -x["matches"], x["source"])
    )

    domain_distribution = []
    for d in domain_stats.values():
        matches_n = d["matches"]
        domain_distribution.append({
            "domain": d["domain"],
            "matches": matches_n,
            "avg_match_score": round(d["score_sum"] / matches_n, 1) if matches_n else None,
            "excellent_matches": d["excellent_matches"],
            "strong_matches": d["strong_matches"],
            "applications": d["applications"],
        })
    domain_distribution.sort(key=lambda x: (-x["matches"], x["domain"]))

    gap_counts: dict[str, dict] = {}
    for match, _job in match_job_rows:
        per_match: set[str] = set()
        for g in _gap_skills(match.skill_gap):
            per_match.add(g)
        breakdown = match.score_breakdown if isinstance(match.score_breakdown, dict) else {}
        rich_gap = breakdown.get("skill_gap")
        if isinstance(rich_gap, dict):
            for g in _gap_skills(rich_gap):
                per_match.add(g)
        for g in per_match:
            key = g.strip().lower()
            if not key:
                continue
            entry = gap_counts.setdefault(key, {"skill": g.strip(), "count": 0})
            entry["count"] += 1
    for gap_row in (await session.execute(
        select(SkillGapResult).where(SkillGapResult.user_id == user_id)
    )).scalars().all():
        seen: set[str] = set()
        for g in _gap_skills(gap_row.missing):
            key = g.strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            entry = gap_counts.setdefault(key, {"skill": g.strip(), "count": 0})
            entry["analysis_count"] = entry.get("analysis_count", 0) + 1
    skill_gap_frequency = []
    for entry in gap_counts.values():
        count = max(int(entry.get("count", 0)), int(entry.get("analysis_count", 0)))
        if count <= 0:
            continue
        skill_gap_frequency.append({
            "skill": entry["skill"],
            "count": count,
            "from_matches": int(entry.get("count", 0)),
            "from_analyses": int(entry.get("analysis_count", 0)),
        })
    skill_gap_frequency.sort(key=lambda x: (-x["count"], x["skill"].lower()))

    classification = _match_classifications(matches)
    eligibility_counts: dict[str, int] = {"eligible": 0, "needs_review": 0, "ineligible": 0, "unknown": 0}
    for m in matches:
        status = m.eligibility_status or "unknown"
        eligibility_counts[status] = eligibility_counts.get(status, 0) + 1

    return {
        "range": {
            "days": days,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        },
        "jobs_discovered_over_time": [
            {"date": d, "discovered": discovered[d], "unique_added": unique_added[d]}
            for d in day_keys
        ],
        "applications_submitted_over_time": [
            {"date": d, "submitted": apps_submitted[d], "created": apps_created[d]}
            for d in day_keys
        ],
        "matches_created_over_time": [
            {"date": d, "matches": matches_created[d]} for d in day_keys
        ],
        "match_distribution": {
            "counts": classification,
            "total": len(matches),
            "eligibility": eligibility_counts,
        },
        "application_status_distribution": {
            "counts": apps_by_status,
            "total": len(apps),
        },
        "source_performance": source_performance,
        "domain_distribution": domain_distribution,
        "skill_gap_frequency": skill_gap_frequency,
        "conversion": conversion,
        "application_conversion": conversion,
        "interview_offer_progress": {
            "submitted": submitted_count,
            "assessment": apps_by_status.get("assessment", 0),
            "interview": interview_count,
            "offer": offer_count,
            "rejected": apps_by_status.get("rejected", 0),
            "withdrawn": apps_by_status.get("withdrawn", 0),
        },
        "summary": {
            "applications_total": len(apps),
            "submitted_total": submitted_count,
            "matches_total": len(matches),
        },
    }


async def generate_weekly_report(
    session: AsyncSession, *, user_id: str, week_start: date | None = None
) -> ProgressReport:
    """Compute metrics + markdown and upsert the report for the week."""
    week_start = week_start or week_start_for()
    metrics = await compute_metrics(session, user_id, week_start=week_start)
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
