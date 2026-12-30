"""Celery application + beat schedule (Phase 1 / 6.5).

Beat itself runs in UTC. Daily discovery/report schedules are configured in
`DAILY_DISCOVERY_TIMEZONE` (default Asia/Kolkata) and converted to UTC at
startup. Weekly reports remain Monday 08:00 UTC for backward compatibility.

Note: the conversion uses the current local UTC offset of the configured
zone (e.g. Asia/Kolkata has no DST). For zones observing DST the fixed UTC
time shifts by an hour across DST transitions — restart the worker/beat on
DST changes or run beat with a zone-specific schedule if exact local time is
critical.
"""

import logging
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from celery import Celery
from celery.schedules import crontab

from app.config import settings

logger = logging.getLogger("skillgraph.tasks")


def resolve_timezone(name: str | None) -> ZoneInfo:
    """Resolve an IANA timezone name, falling back to UTC with a warning."""
    try:
        return ZoneInfo(str(name or "UTC"))
    except (ZoneInfoNotFoundError, ValueError):
        logger.warning("Unknown timezone %r; falling back to UTC", name)
        return ZoneInfo("UTC")


def local_time_to_utc(
    hour: int, minute: int, tz_name: str | None, *, now: datetime | None = None
) -> tuple[int, int]:
    """Convert a daily local wall-clock time to (utc_hour, utc_minute)."""
    tz = resolve_timezone(tz_name)
    hour = int(hour) % 24
    minute = int(minute) % 60
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    local_day = now.astimezone(tz).date()
    local_dt = datetime.combine(local_day, time(hour=hour, minute=minute), tzinfo=tz)
    utc_dt = local_dt.astimezone(timezone.utc)
    return utc_dt.hour, utc_dt.minute


def local_date_for(tz_name: str | None, *, now: datetime | None = None):
    """Return the current calendar date in the configured timezone."""
    tz = resolve_timezone(tz_name)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(tz).date()


def build_beat_schedule(settings_obj=settings) -> dict:
    schedule: dict = {}

    if getattr(settings_obj, "DAILY_DISCOVERY_ENABLED", True):
        hour, minute = local_time_to_utc(
            settings_obj.DAILY_DISCOVERY_HOUR,
            settings_obj.DAILY_DISCOVERY_MINUTE,
            settings_obj.DAILY_DISCOVERY_TIMEZONE,
        )
        schedule["daily-job-discovery"] = {
            "task": "career.daily_job_discovery",
            "schedule": crontab(hour=hour, minute=minute),
        }

    if getattr(settings_obj, "DAILY_REPORT_ENABLED", True):
        hour, minute = local_time_to_utc(
            settings_obj.DAILY_REPORT_HOUR,
            settings_obj.DAILY_REPORT_MINUTE,
            settings_obj.DAILY_DISCOVERY_TIMEZONE,
        )
        schedule["daily-job-reports"] = {
            "task": "career.daily_reports",
            "schedule": crontab(hour=hour, minute=minute),
        }

    # Mondays 08:00 UTC — weekly progress reports for every user (unchanged).
    schedule["weekly-progress-reports"] = {
        "task": "career.weekly_reports",
        "schedule": crontab(day_of_week="monday", hour=8, minute=0),
    }

    # --- Aggregation engine sync (Phase 7) ---
    if getattr(settings_obj, "SYNC_NEW_JOBS_ENABLED", True):
        every = max(1, int(getattr(settings_obj, "SYNC_NEW_JOBS_EVERY_HOURS", 6)))
        # crontab supports step values; run at :15 past the hour every N hours
        # (offset from the daily discovery run at :00).
        schedule["sync-new-jobs"] = {
            "task": "career.sync_new_jobs",
            "schedule": crontab(hour=f"*/{every}", minute=15),
        }
    if getattr(settings_obj, "SYNC_VERIFY_ENABLED", True):
        every = max(1, int(getattr(settings_obj, "SYNC_VERIFY_EVERY_HOURS", 24)))
        schedule["verify-jobs"] = {
            "task": "career.verify_jobs",
            "schedule": crontab(hour=f"*/{every}", minute=45),
        }
    if getattr(settings_obj, "SYNC_EXPIRE_DAILY", True):
        schedule["expire-jobs"] = {
            "task": "career.expire_jobs",
            "schedule": crontab(hour=2, minute=30),
        }
    return schedule


celery_app = Celery(
    "career_agent",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)

celery_app.conf.update(
    task_track_started=True,
    task_time_limit=600,
    task_soft_time_limit=540,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    timezone="UTC",
    enable_utc=True,
    # Fail fast when Redis is unreachable: the API falls back to running
    # the same work synchronously instead of hanging on retries.
    broker_transport_options={
        "socket_timeout": 3,
        "socket_connect_timeout": 3,
        "retry_on_timeout": False,
    },
    result_backend_transport_options={
        "socket_timeout": 3,
        "socket_connect_timeout": 3,
        "retry_on_timeout": False,
        "retry_policy": {"max_retries": 1, "interval_start": 0, "interval_step": 0},
    },
    redis_socket_timeout=3,
    redis_socket_connect_timeout=3,
    redis_retry_on_timeout=False,
    # Run a beat-enabled worker: celery -A app.tasks.celery_app worker -B ...
    beat_schedule=build_beat_schedule(settings),
)
