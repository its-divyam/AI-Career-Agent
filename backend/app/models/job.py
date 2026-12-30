import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    source: Mapped[str] = mapped_column(String, nullable=False)
    external_id: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    company: Mapped[str | None] = mapped_column(String, nullable=True)
    location: Mapped[str | None] = mapped_column(String, nullable=True)
    salary_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    raw_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    structured_requirements: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    # --- Phase 1 (automated discovery): freshness, attribution, dedup ---
    url: Mapped[str | None] = mapped_column(String, nullable=True)
    canonical_url: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    normalized_company: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    normalized_title: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    normalized_location: Mapped[str | None] = mapped_column(String, nullable=True)
    dedup_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    work_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)  # remote/hybrid/onsite/unknown
    employment_type: Mapped[str | None] = mapped_column(String(16), nullable=True)  # full_time/internship/...
    domain: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    experience_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    listing_status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default="active")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_source_update_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    job_matches = relationship("JobMatch", back_populates="job")
    applications = relationship("Application", back_populates="job")

    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_job_source_external"),)


class JobMatch(Base):
    __tablename__ = "job_matches"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False)
    job_id: Mapped[str] = mapped_column(String, ForeignKey("jobs.id"), nullable=False)
    match_score: Mapped[float] = mapped_column(Float, nullable=False)
    match_reasons: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    skill_gap: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    # --- Phase 3 (advanced matching) fields; nullable for backward compatibility ---
    suitability_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    priority_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification: Mapped[str | None] = mapped_column(String(24), nullable=True)
    eligibility_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    score_breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="job_matches")
    job = relationship("Job", back_populates="job_matches")


class UserJobPreference(Base):
    """Per-user job discovery preferences (Phase 1)."""

    __tablename__ = "user_job_preferences"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, unique=True, index=True)

    preferred_titles: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    domains: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    skills: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    locations: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    work_modes: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    employment_types: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    experience_levels: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    salary_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    excluded_companies: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    excluded_keywords: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    enabled_sources: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    freshness_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30, server_default="30")
    prioritize_recent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")

    # Candidate facts used for eligibility & application answers (never invented).
    candidate_location: Mapped[str | None] = mapped_column(String, nullable=True)
    work_authorization: Mapped[str | None] = mapped_column(String, nullable=True)
    requires_sponsorship: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    willing_to_relocate: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    availability: Mapped[str | None] = mapped_column(String, nullable=True)
    salary_expectation: Mapped[str | None] = mapped_column(String, nullable=True)

    notify_excellent_matches: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    notify_strong_matches: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    notify_pending_reviews: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    notify_deadlines: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    notify_source_failures: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    auto_discovery_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="job_preference")


class UserJobState(Base):
    """Per-user saved/excluded flags for a catalog job (Phase 5)."""

    __tablename__ = "user_job_states"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(String, ForeignKey("jobs.id"), nullable=False, index=True)
    is_saved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    is_excluded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    reason: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="job_states")

    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_user_job_state"),)


class DiscoveryRun(Base):
    """One discovery pipeline execution for a user. `run_key` makes scheduled
    runs idempotent so beat retries never duplicate work (Phase 1/6)."""

    __tablename__ = "discovery_runs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    run_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    run_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    trigger: Mapped[str] = mapped_column(String(16), nullable=False, default="scheduled")  # scheduled/manual
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")  # running/success/failed/skipped
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stats: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    user = relationship("User", back_populates="discovery_runs")
    source_runs = relationship(
        "JobSourceRun", back_populates="discovery_run", cascade="all, delete-orphan"
    )


class JobSourceRun(Base):
    """Per-source execution statistics & health (Phase 1/6)."""

    __tablename__ = "job_source_runs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    discovery_run_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("discovery_runs.id"), nullable=True, index=True
    )
    user_id: Mapped[str | None] = mapped_column(String, ForeignKey("users.id"), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    trigger: Mapped[str] = mapped_column(String(16), nullable=False, default="scheduled")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")  # success/partial/failed/skipped
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    jobs_fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    jobs_normalized: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    jobs_inserted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    jobs_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    jobs_duplicates: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    jobs_rejected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rate_limited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    discovery_run = relationship("DiscoveryRun", back_populates="source_runs")


class JobEligibility(Base):
    """Persisted eligibility assessment per user/job (Phase 3)."""

    __tablename__ = "job_eligibilities"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(String, ForeignKey("jobs.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # eligible/ineligible/needs_review
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    criteria: Mapped[list | None] = mapped_column(JSON, nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user = relationship("User", back_populates="job_eligibilities")

    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_job_eligibility_user_job"),)


class Notification(Base):
    """In-app notification (Phase 5). Extension point for email/webhook
    providers: see app/services/notifications.py."""

    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    link: Mapped[str | None] = mapped_column(String, nullable=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="info")
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    dedupe_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user = relationship("User", back_populates="notifications")

    __table_args__ = (UniqueConstraint("user_id", "dedupe_key", name="uq_notification_dedupe"),)


class DailyReport(Base):
    """Daily job-hunting summary, unique per user and day (Phase 6)."""

    __tablename__ = "daily_reports"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    report_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    markdown: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="daily_reports")

    __table_args__ = (UniqueConstraint("user_id", "report_date", name="uq_daily_report_user_date"),)
