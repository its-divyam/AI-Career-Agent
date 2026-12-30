from datetime import datetime

from pydantic import BaseModel, Field


class JobSearchRequest(BaseModel):
    resume_id: str
    target_role: str
    location: str = ""
    filters: dict = {}


class JobMatchItem(BaseModel):
    job_id: str
    title: str
    company: str | None = None
    match_score: float
    rank: int | None = None
    match_reasons: list[str] = []
    skill_gap: list[str] = []
    # Phase 3 additive fields (optional for backward compatibility)
    suitability_score: float | None = None
    priority_score: float | None = None
    classification: str | None = None
    eligibility_status: str | None = None
    score_breakdown: dict | None = None
    explanation: str | None = None


class JobSearchResponse(BaseModel):
    status: str
    matches: list[JobMatchItem]
    count: int = 0


class JobDetail(BaseModel):
    job_id: str
    source: str
    title: str
    company: str | None = None
    location: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    raw_description: str | None = None
    structured_requirements: dict | None = None
    # Phase 1/2 additive metadata
    external_id: str | None = None
    url: str | None = None
    posted_at: str | None = None
    expires_at: str | None = None
    work_mode: str | None = None
    employment_type: str | None = None
    domain: str | None = None
    experience_level: str | None = None
    listing_status: str | None = None
    last_checked_at: str | None = None


class JobIngestRequest(BaseModel):
    source: str = "manual"
    external_id: str | None = None
    title: str
    company: str | None = None
    location: str | None = None
    raw_description: str | None = None


class MatchRunRequest(BaseModel):
    resume_id: str
    job_id: str | None = None
    top_n: int = 20


class ExternalJobSearchRequest(BaseModel):
    keywords: str = ""
    location: str = ""
    sources: list[str] | None = None
    limit: int = Field(default=10, ge=1, le=25)


class ExternalJobItem(BaseModel):
    source: str
    external_id: str
    title: str
    company: str | None = None
    location: str | None = None
    description: str | None = None
    url: str | None = None
    posted_at: datetime | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None


class ExternalJobSearchResponse(BaseModel):
    results: list[ExternalJobItem]
    errors: dict[str, str] = {}


class ExternalJobImportRequest(BaseModel):
    source: str
    external_id: str
    title: str
    company: str | None = None
    location: str | None = None
    description: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    url: str | None = None
    posted_at: str | None = None


class JobImportRequest(BaseModel):
    """Manual/import-channel job listing (Phase 2.2).

    `title` may be omitted when a job URL is supplied; a readable title is
    derived from the URL slug instead of inventing content.
    """

    source: str = "manual"
    external_id: str | None = None
    title: str | None = None
    company: str | None = None
    location: str | None = None
    description: str | None = None
    raw_description: str | None = None
    url: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    posted_at: str | None = None
    expires_at: str | None = None
    work_mode: str | None = None
    employment_type: str | None = None
    remote: bool | None = None


class JobBulkImportRequest(BaseModel):
    jobs: list[dict] = Field(default_factory=list)


class EmailImportRequest(BaseModel):
    text: str | None = None
    raw_email: str | None = None
    max_jobs: int = Field(default=25, ge=1, le=50)


class JobStatePatch(BaseModel):
    is_saved: bool | None = None
    is_excluded: bool | None = None
    reason: str | None = Field(default=None, max_length=300)
