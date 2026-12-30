"""Request/response schemas for the resume intelligence API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class ReparseRequest(BaseModel):
    use_llm: bool = True


class ExtractionPatch(BaseModel):
    """User corrections to extracted fields (audited, trusted)."""

    contact: dict[str, str | None] | None = None
    summary: str | None = None
    skills: list[str] | None = None

    @field_validator("contact")
    @classmethod
    def _contact_keys(cls, v):
        if v is None:
            return v
        allowed = {"name", "email", "phone", "location"}
        unknown = set(v) - allowed
        if unknown:
            raise ValueError(f"unsupported contact fields: {sorted(unknown)}")
        return v

    @field_validator("skills")
    @classmethod
    def _skills_cap(cls, v):
        if v is None:
            return v
        if len(v) > 80:
            raise ValueError("too many skills (max 80)")
        return v


class QualityAnalyzeRequest(BaseModel):
    pass


class ATSAnalyzeRequest(BaseModel):
    job_id: str | None = None
    job_title: str | None = None
    job_description: str | None = None
    use_llm: bool = True
    use_semantic: bool = True
    reuse_latest: bool = True

    @field_validator("job_description")
    @classmethod
    def _jd_cap(cls, v):
        if v is not None and len(v) > 30000:
            raise ValueError("job_description too long (max 30000 chars)")
        return v


class ExtractionResponse(BaseModel):
    resume_id: str
    extraction_id: str | None = None
    status: str
    file_type: str | None = None
    extraction_method: str | None = None
    page_count: int = 0
    quality: float = 0.0
    parser_provider: str = "local"
    warnings: list[str] = Field(default_factory=list)
    layout: dict[str, Any] = Field(default_factory=dict)
    extracted_text: str | None = None
    created_at: str | None = None
    error: str | None = None


class RevisionResponse(BaseModel):
    id: str
    resume_version: int
    reason: str
    changes: Any = None
    created_at: str | None = None
