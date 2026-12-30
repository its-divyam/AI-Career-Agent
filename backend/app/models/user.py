import uuid
from datetime import datetime, timezone

from sqlalchemy import String, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    resumes = relationship("Resume", back_populates="user", cascade="all, delete-orphan")
    user_skills = relationship("UserSkill", back_populates="user", cascade="all, delete-orphan")
    skill_gap_results = relationship("SkillGapResult", back_populates="user", cascade="all, delete-orphan")
    job_matches = relationship("JobMatch", back_populates="user", cascade="all, delete-orphan")
    applications = relationship("Application", back_populates="user", cascade="all, delete-orphan")
    progress_reports = relationship("ProgressReport", back_populates="user", cascade="all, delete-orphan")
    job_preference = relationship(
        "UserJobPreference", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    job_states = relationship("UserJobState", back_populates="user", cascade="all, delete-orphan")
    discovery_runs = relationship("DiscoveryRun", back_populates="user", cascade="all, delete-orphan")
    job_eligibilities = relationship("JobEligibility", back_populates="user", cascade="all, delete-orphan")
    notifications = relationship("Notification", back_populates="user", cascade="all, delete-orphan")
    daily_reports = relationship("DailyReport", back_populates="user", cascade="all, delete-orphan")
    resume_variants = relationship("ResumeVariant", back_populates="user", cascade="all, delete-orphan")
    application_answers = relationship("ApplicationAnswer", back_populates="user", cascade="all, delete-orphan")
