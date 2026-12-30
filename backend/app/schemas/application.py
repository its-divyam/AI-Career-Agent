from datetime import datetime

from pydantic import BaseModel


class ApplicationCreate(BaseModel):
    resume_id: str
    job_id: str


class ApplicationPatch(BaseModel):
    draft_cover_letter: str | None = None
    draft_resume: dict | None = None
    status: str | None = None
    # Phase 5 tracking fields (all optional; omitted fields stay unchanged).
    job_url: str | None = None
    notes: str | None = None
    recruiter_name: str | None = None
    recruiter_email: str | None = None
    recruiter_phone: str | None = None
    interview_at: datetime | None = None
    follow_up_at: datetime | None = None
    rejection_reason: str | None = None


class ApplicationAnswerPatch(BaseModel):
    edited_answer: str | None = None


class ResumeVariantPatch(BaseModel):
    approval_status: str | None = None


class ApplicationResponse(BaseModel):
    application_id: str
    status: str
    draft_resume: dict | None = None
    draft_cover_letter: str | None = None
    # Additive Phase 5 tracking fields (backward compatible).
    user_id: str | None = None
    job_id: str | None = None
    resume_id: str | None = None
    resume_version: int | None = None
    job_url: str | None = None
    notes: str | None = None
    recruiter_name: str | None = None
    recruiter_email: str | None = None
    recruiter_phone: str | None = None
    interview_at: datetime | None = None
    follow_up_at: datetime | None = None
    rejection_reason: str | None = None
    approved_at: datetime | None = None
    applied_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    allowed_next_statuses: list[str] | None = None
