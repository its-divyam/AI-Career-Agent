import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, String, Integer, DateTime, ForeignKey, JSON, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False)
    job_id: Mapped[str] = mapped_column(String, ForeignKey("jobs.id"), nullable=False)
    resume_id: Mapped[str] = mapped_column(String, ForeignKey("resumes.id"), nullable=False)
    resume_version: Mapped[int] = mapped_column(Integer, default=1)
    draft_resume_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    draft_cover_letter: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String, default="drafted")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    # --- Phase 5: application tracking ---
    job_url: Mapped[str | None] = mapped_column(String, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recruiter_name: Mapped[str | None] = mapped_column(String, nullable=True)
    recruiter_email: Mapped[str | None] = mapped_column(String, nullable=True)
    recruiter_phone: Mapped[str | None] = mapped_column(String, nullable=True)
    interview_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    follow_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    user = relationship("User", back_populates="applications")
    job = relationship("Job", back_populates="applications")
    resume = relationship("Resume", back_populates="applications")
    events = relationship("ApplicationEvent", back_populates="application",
                          cascade="all, delete-orphan")
    answers = relationship("ApplicationAnswer", back_populates="application",
                           cascade="all, delete-orphan",
                           order_by="ApplicationAnswer.position")


class ApplicationEvent(Base):
    """Immutable audit trail of application lifecycle transitions
    (security.md §8): who approved/applied, when, and from which state."""

    __tablename__ = "application_events"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    application_id: Mapped[str] = mapped_column(String, ForeignKey("applications.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    from_status: Mapped[str | None] = mapped_column(String, nullable=True)  # None on creation
    to_status: Mapped[str] = mapped_column(String, nullable=False)
    # "user" = explicit human action (approve/apply/withdraw), "agent" = automated.
    actor: Mapped[str] = mapped_column(String, default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    application = relationship("Application", back_populates="events")


class ApplicationAnswer(Base):
    """Generated + user-editable application answers (Phase 4)."""

    __tablename__ = "application_answers"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    application_id: Mapped[str] = mapped_column(String, ForeignKey("applications.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    question_key: Mapped[str] = mapped_column(String(64), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    generated_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    edited_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_user_edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    # verified | needs_info | flagged | user_edited
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="verified")
    verification_notes: Mapped[list | None] = mapped_column(JSON, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    application = relationship("Application", back_populates="answers")
    user = relationship("User", back_populates="application_answers")

    __table_args__ = (
        UniqueConstraint("application_id", "question_key", name="uq_application_answer_question"),
    )


class ResumeVariant(Base):
    """Job-specific tailored resume; the original Resume row is never mutated (Phase 4)."""

    __tablename__ = "resume_variants"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    resume_id: Mapped[str] = mapped_column(String, ForeignKey("resumes.id"), nullable=False, index=True)
    resume_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    job_id: Mapped[str] = mapped_column(String, ForeignKey("jobs.id"), nullable=False, index=True)
    application_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("applications.id"), nullable=True, index=True
    )
    target_title: Mapped[str | None] = mapped_column(String, nullable=True)
    target_company: Mapped[str | None] = mapped_column(String, nullable=True)
    tailored_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    tailoring_decisions: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    verification: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    generation_method: Mapped[str] = mapped_column(String(16), nullable=False, default="template")
    pdf_path: Mapped[str | None] = mapped_column(String, nullable=True)
    docx_path: Mapped[str | None] = mapped_column(String, nullable=True)
    # draft | approved | rejected
    approval_status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    resume = relationship("Resume", back_populates="variants")
    user = relationship("User", back_populates="resume_variants")
