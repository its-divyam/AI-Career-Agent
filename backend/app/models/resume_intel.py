"""Resume intelligence persistence (resume-intelligence Phases: DB).

Additive tables only — no existing table is altered destructively:

* ``resume_extractions``      — raw extracted text + extraction metadata
* ``resume_quality_analyses`` — deterministic resume quality runs (history)
* ``ats_analyses``            — job-specific ATS runs (history, per job)
* ``resume_recommendations``  — evidence-based recommendations per resume
* ``resume_revisions``        — audit trail of user corrections
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ResumeExtraction(Base):
    """One document extraction run for a resume (text + metadata)."""

    __tablename__ = "resume_extractions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    resume_id: Mapped[str] = mapped_column(
        String, ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    file_name: Mapped[str | None] = mapped_column(String, nullable=True)
    file_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    extraction_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quality: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    layout_meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    warnings: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    parser_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="local")
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="completed", server_default="completed"
    )  # pending|extracting|parsing|validating|completed|failed
    task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, onupdate=utcnow)

    resume = relationship("Resume")


class ResumeQualityAnalysis(Base):
    """Job-independent Resume Quality Score run (history preserved)."""

    __tablename__ = "resume_quality_analyses"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    resume_id: Mapped[str] = mapped_column(
        String, ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    total: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    issues: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    recommendations: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    algorithm: Mapped[str] = mapped_column(String(48), nullable=False, default="resume-quality-1")
    resume_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    resume = relationship("Resume")


class ATSAnalysis(Base):
    """Job-specific ATS compatibility run for one resume + one job."""

    __tablename__ = "ats_analyses"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    resume_id: Mapped[str] = mapped_column(
        String, ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    job_id: Mapped[str | None] = mapped_column(String, ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    job_title: Mapped[str | None] = mapped_column(String, nullable=True)
    job_description_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    total: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    requirement_matches: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    missing_required: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    missing_preferred: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    warnings: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    algorithm: Mapped[str] = mapped_column(String(48), nullable=False, default="ats-compatibility-1")
    resume_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    llm_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    resume = relationship("Resume")
    job = relationship("Job")


class ResumeRecommendation(Base):
    """Persisted improvement recommendations (quality- or ATS-scoped)."""

    __tablename__ = "resume_recommendations"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    resume_id: Mapped[str] = mapped_column(
        String, ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    ats_analysis_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("ats_analyses.id", ondelete="CASCADE"), nullable=True, index=True
    )
    quality_analysis_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("resume_quality_analyses.id", ondelete="CASCADE"), nullable=True, index=True
    )
    importance: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    issue: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    section: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resolved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (Index("ix_resume_recs_resume_importance", "resume_id", "importance"),)


class ResumeRevision(Base):
    """Audit trail of user corrections to a parsed resume.

    ``changes`` holds {field_path: {"before": ..., "after": ...}} so any
    analysis can be traced back to what the user overrode.
    """

    __tablename__ = "resume_revisions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    resume_id: Mapped[str] = mapped_column(
        String, ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    resume_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reason: Mapped[str] = mapped_column(String(32), nullable=False, default="user_edit")
    # user_edit | reparse | tailoring | upload
    changes: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    resume = relationship("Resume")
