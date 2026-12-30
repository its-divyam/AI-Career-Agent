"""In-app notifications + provider extension point (Phase 5).

No email/Gmail integration is required. Notifications are persisted for the
dashboard; future providers (email/webhook/push) can implement
`NotificationProvider.send` and register with `register_provider`.
Deduplication uses the `(user_id, dedupe_key)` unique constraint so repeated
discovery runs never spam the same alert.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.application import Application
from app.models.job import Job, JobMatch, Notification

logger = logging.getLogger("skillgraph.notifications")


class NotificationProvider:
    """Extension point for external notification channels."""

    name = "base"

    async def send(self, notification: Notification) -> None:  # pragma: no cover - interface
        raise NotImplementedError


_providers: list[NotificationProvider] = []


def register_provider(provider: NotificationProvider) -> None:
    if provider not in _providers:
        _providers.append(provider)


async def create_notification(
    session: AsyncSession,
    user_id: str,
    *,
    kind: str,
    title: str,
    body: str | None = None,
    link: str | None = None,
    severity: str = "info",
    dedupe_key: str | None = None,
) -> Notification | None:
    """Create a dashboard notification; returns None when deduplicated."""
    if dedupe_key:
        existing = (await session.execute(
            select(Notification).where(
                Notification.user_id == user_id,
                Notification.dedupe_key == dedupe_key,
            )
        )).scalar_one_or_none()
        if existing is not None:
            return None
    notif = Notification(
        user_id=user_id,
        kind=kind[:32],
        title=title[:240],
        body=body,
        link=link,
        severity=severity,
        dedupe_key=dedupe_key[:160] if dedupe_key else None,
    )
    session.add(notif)
    await session.flush()
    for provider in list(_providers):
        try:
            await provider.send(notif)
        except Exception:  # noqa: BLE001 — a channel failure must not break discovery
            logger.warning("notification provider %s failed for kind=%s", provider.name, kind)
    return notif


async def notify_matches(
    session: AsyncSession,
    user_id: str,
    matches: list[tuple[Job, dict]],
    prefs: dict,
    *,
    now: datetime | None = None,
) -> int:
    """Create notifications for new excellent/strong matches (deduped daily)."""
    now = now or datetime.now(timezone.utc)
    day = now.date().isoformat()
    created = 0
    excellent = [(j, m) for j, m in matches if m.get("classification") == "Excellent Match"]
    strong = [(j, m) for j, m in matches if m.get("classification") == "Strong Match"]
    if prefs.get("notify_excellent_matches", True):
        for job, match in excellent[:5]:
            n = await create_notification(
                session, user_id,
                kind="excellent_match",
                title=f"Excellent match: {job.title}" + (f" at {job.company}" if job.company else ""),
                body=(
                    f"Suitability {match.get('suitability_score')}% · priority {match.get('priority_score')}. "
                    f"{(match.get('reasons') or [''])[0]}"
                ),
                link=f"/jobs/{job.id}",
                severity="success",
                dedupe_key=f"excellent:{job.id}:{day}",
            )
            created += 1 if n else 0
    if prefs.get("notify_strong_matches", True):
        for job, match in strong[:5]:
            n = await create_notification(
                session, user_id,
                kind="strong_match",
                title=f"Strong match: {job.title}" + (f" at {job.company}" if job.company else ""),
                body=f"Suitability {match.get('suitability_score')}% · priority {match.get('priority_score')}.",
                link=f"/jobs/{job.id}",
                dedupe_key=f"strong:{job.id}:{day}",
            )
            created += 1 if n else 0
    return created


async def notify_internship_match(
    session: AsyncSession,
    user_id: str,
    job: Job,
    recommendation,
    prefs: dict,
    *,
    now: datetime | None = None,
) -> int:
    """Alert for high-compatibility internships (aggregation Phase 11).

    Deduped per job (no daily component: one alert per internship ever) and
    opt-out via the internships notification preference when present.
    """
    if prefs.get("notify_internships", True) is False:
        return 0
    reasons = list((recommendation.reasons or []))[:2]
    body = f"Recommendation score {recommendation.score:.0f}/100."
    if reasons:
        body += " " + " ".join(reasons)
    n = await create_notification(
        session, user_id,
        kind="internship_match",
        title=f"Internship match: {job.title}" + (f" at {job.company}" if job.company else ""),
        body=body,
        link=f"/jobs/{job.id}",
        severity="info",
        dedupe_key=f"internship:{job.id}",
    )
    return 1 if n else 0


async def notify_source_failure(
    session: AsyncSession,
    user_id: str,
    source: str,
    error: str,
    prefs: dict,
    *,
    now: datetime | None = None,
) -> Notification | None:
    if not prefs.get("notify_source_failures", True):
        return None
    now = now or datetime.now(timezone.utc)
    day = now.date().isoformat()
    return await create_notification(
        session, user_id,
        kind="source_failure",
        title=f"Job source failed: {source}",
        body=(error or "Unknown error")[:500],
        link="/reports",
        severity="warning",
        dedupe_key=f"source_failure:{source}:{day}",
    )


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def generate_reminder_notifications(
    session: AsyncSession,
    user_id: str,
    prefs: dict,
    *,
    now: datetime | None = None,
) -> int:
    """Deadline, interview and follow-up reminders (deduped per item/day)."""
    now = now or datetime.now(timezone.utc)
    day = now.date().isoformat()
    created = 0

    if prefs.get("notify_deadlines", True):
        rows = (await session.execute(
            select(Job, JobMatch)
            .join(JobMatch, JobMatch.job_id == Job.id)
            .where(
                JobMatch.user_id == user_id,
                Job.expires_at.isnot(None),
                Job.expires_at >= now,
                Job.expires_at <= now + timedelta(days=5),
            )
        )).all()
        for job, _match in rows[:10]:
            days_left = max(0, (_aware(job.expires_at) - now).days)
            n = await create_notification(
                session, user_id,
                kind="deadline",
                title=f"Application deadline soon: {job.title}",
                body=f"{job.company or 'Company'} closes in {days_left} day(s).",
                link=f"/jobs/{job.id}",
                severity="warning",
                dedupe_key=f"deadline:{job.id}:{day}",
            )
            created += 1 if n else 0

    apps = (await session.execute(
        select(Application).where(Application.user_id == user_id)
    )).scalars().all()
    for app in apps:
        interview = _aware(app.interview_at)
        if interview is not None and now <= interview <= now + timedelta(days=3):
            label = interview.date().isoformat()
            n = await create_notification(
                session, user_id,
                kind="interview_reminder",
                title="Upcoming interview",
                body=f"Interview scheduled on {label} (application {app.id}).",
                link="/applications",
                severity="info",
                dedupe_key=f"interview:{app.id}:{label}",
            )
            created += 1 if n else 0
        follow = _aware(app.follow_up_at)
        if follow is not None and now - timedelta(days=1) <= follow <= now + timedelta(days=2):
            label = follow.date().isoformat()
            n = await create_notification(
                session, user_id,
                kind="follow_up_reminder",
                title="Follow-up reminder",
                body=f"Follow up on your application ({app.status}).",
                link="/applications",
                severity="info",
                dedupe_key=f"followup:{app.id}:{label}",
            )
            created += 1 if n else 0

    if prefs.get("notify_pending_reviews", True):
        pending = [a for a in apps if a.status in ("drafted", "needs_review")]
        if pending:
            n = await create_notification(
                session, user_id,
                kind="pending_review",
                title=f"{len(pending)} application package(s) awaiting your review",
                body="Review the tailored resume, cover letter and answers before approving.",
                link="/applications",
                severity="info",
                dedupe_key=f"pending_reviews:{len(pending)}:{day}",
            )
            created += 1 if n else 0
    return created


async def notify_pending_review(
    session: AsyncSession, user_id: str, application_id: str, title: str
) -> Notification | None:
    return await create_notification(
        session, user_id,
        kind="pending_review",
        title=f"Ready for review: {title}",
        body="A prepared application package is waiting for your approval.",
        link="/applications",
        severity="info",
        dedupe_key=f"pending_review:{application_id}",
    )
