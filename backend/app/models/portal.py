"""Aggregation-engine models: portal connections, source listings,
recommendations.

Additive tables only — existing job/eligibility/match tables are untouched.

* ``job_source_connections`` — per-user OAuth connections to job portals.
  Tokens are stored **encrypted**; a connection never implies job-data
  access (status is honest: ``connected_no_job_access`` when a provider
  authenticates but grants no job retrieval).
* ``job_source_listings`` — source-level provenance for every ingested
  listing, including cross-source duplicates of one canonical job.
* ``job_recommendations`` — persisted personalized recommendation per
  user/job, separate from the legacy match score and from ATS compatibility.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class JobSourceConnection(Base):
    """A user's connection to one job portal (aggregation Phase 2)."""

    __tablename__ = "job_source_connections"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)

    # pending_authorization | connected | connected_no_job_access |
    # disconnected | error
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="disconnected")

    scopes: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    granted_scopes: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # OAuth tokens, encrypted at rest (never logged, never returned).
    access_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    refresh_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    external_account_label: Mapped[str | None] = mapped_column(String, nullable=True)
    authorized_capabilities: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, onupdate=utcnow)

    user = relationship("User")

    __table_args__ = (UniqueConstraint("user_id", "provider", name="uq_portal_user_provider"),)


class JobSourceListing(Base):
    """One (source, external listing) observation of a canonical job."""

    __tablename__ = "job_source_listings"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    job_id: Mapped[str] = mapped_column(
        String, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[str | None] = mapped_column(String, nullable=True)
    canonical_url: Mapped[str | None] = mapped_column(String, nullable=True)
    company: Mapped[str | None] = mapped_column(String, nullable=True)
    title: Mapped[str | None] = mapped_column(String, nullable=True)
    listing_status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    duplicate_of_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    duplicate_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    dedup_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job = relationship("Job")

    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_listing_source_external"),
        Index("ix_listings_job_source", "job_id", "source"),
    )


class JobRecommendation(Base):
    """Personalized, evidence-based recommendation per user/job.

    Distinct identifiers and semantics from ``JobMatch`` (legacy skill-overlap
    score) and from ATS compatibility: this is the ranked "why this job for
    you" signal shown in discovery.
    """

    __tablename__ = "job_recommendations"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(
        String, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )

    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    ats_total: Mapped[float | None] = mapped_column(Float, nullable=True)
    algorithm: Mapped[str] = mapped_column(String(48), nullable=False, default="recommendation-1")

    reasons: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    matched_skills: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    missing_skills: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    warnings: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, onupdate=utcnow)

    user = relationship("User")
    job = relationship("Job")

    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_recommendation_user_job"),
    )
