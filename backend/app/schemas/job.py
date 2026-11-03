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


class JobSearchResponse(BaseModel):
    status: str
    matches: list[JobMatchItem]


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
