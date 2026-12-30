from pydantic import BaseModel, ConfigDict, Field


class PreferencesPatch(BaseModel):
    """Partial preferences update. Only provided fields are changed."""

    model_config = ConfigDict(extra="forbid")

    preferred_titles: list[str] | None = None
    domains: list[str] | None = None
    skills: list[str] | None = None
    locations: list[str] | None = None
    work_modes: list[str] | None = None
    employment_types: list[str] | None = None
    experience_levels: list[str] | None = None
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default=None, max_length=8)
    excluded_companies: list[str] | None = None
    excluded_keywords: list[str] | None = None
    enabled_sources: list[str] | None = None
    freshness_days: int | None = Field(default=None, ge=1, le=365)
    prioritize_recent: bool | None = None

    # Personal facts used for eligibility + application answers.
    candidate_location: str | None = Field(default=None, max_length=200)
    work_authorization: str | None = Field(default=None, max_length=120)
    requires_sponsorship: bool | None = None
    willing_to_relocate: bool | None = None
    availability: str | None = Field(default=None, max_length=200)
    salary_expectation: str | None = Field(default=None, max_length=200)

    notify_excellent_matches: bool | None = None
    notify_strong_matches: bool | None = None
    notify_pending_reviews: bool | None = None
    notify_deadlines: bool | None = None
    notify_source_failures: bool | None = None
    auto_discovery_enabled: bool | None = None
