"""Canonical resume schema (resume-intelligence Phase 2).

The stored ``Resume.parsed_json`` keeps its legacy keys (``contact``,
``skills`` as a plain string list, ``experience``/``projects``/``education``
with their historical fields) so every existing consumer — candidate
profile extraction, matching, eligibility, tailoring — keeps working
unchanged. This schema *extends* that shape additively:

* every important field carries evidence (source section, source text,
  confidence, verified flag),
* skills gain ``skills_detailed`` with canonical names + categories,
* experience gains normalized dates / ambiguity flags,
* sections, extraction metadata and parsing metadata are recorded.

Validation guarantees: the LLM can only *fill gaps*; anything it returns
must be traceable to the source text before it is accepted (see
app.services.resume_parser).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = "canonical-1"

EvidenceKind = Literal[
    "explicit_listed",   # listed in a skills/summary section
    "experience",        # demonstrated inside a work-experience entry
    "project",           # demonstrated inside a project entry
    "education",         # tied to education
    "certification",     # tied to a certification
    "inferred",          # contextual inference — never full credit
]


class FieldEvidence(BaseModel):
    """Where a value came from and how much we trust it."""

    model_config = ConfigDict(extra="ignore")

    source_section: str | None = None
    source_text: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    verified: bool = False
    method: str | None = None  # regex | deterministic | llm | user | ocr

    def merge_stronger(self, other: "FieldEvidence") -> "FieldEvidence":
        return other if other.confidence > self.confidence else self


class SkillEvidence(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    canonical_name: str
    category: str = "general"
    evidence_kind: EvidenceKind = "explicit_listed"
    source_section: str | None = None
    source_text: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    verified: bool = False


class ExperienceEvidence(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str | None = None
    company: str | None = None
    location: str | None = None
    employment_type: str | None = None  # full_time | internship | contract | ...
    is_internship: bool = False
    is_current: bool = False
    start_date: str | None = None   # normalized YYYY-MM or YYYY
    end_date: str | None = None
    dates_raw: str | None = None
    date_ambiguous: bool = False
    duration_months: int | None = None
    bullets: list[str] = Field(default_factory=list)
    skills_used: list[str] = Field(default_factory=list)
    evidence: FieldEvidence = Field(default_factory=FieldEvidence)


class ProjectEvidence(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    description: str | None = None
    technologies: list[str] = Field(default_factory=list)
    outcomes: list[str] = Field(default_factory=list)
    links: list[str] = Field(default_factory=list)
    evidence: FieldEvidence = Field(default_factory=FieldEvidence)


class EducationEvidence(BaseModel):
    model_config = ConfigDict(extra="ignore")

    institution: str | None = None
    degree: str | None = None
    field: str | None = None
    graduation_year: str | None = None
    gpa: str | None = None
    evidence: FieldEvidence = Field(default_factory=FieldEvidence)


class SimpleItemEvidence(BaseModel):
    """Certifications / achievements / publications / languages entries."""

    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    detail: str | None = None
    evidence: FieldEvidence = Field(default_factory=FieldEvidence)


class SectionInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    heading: str
    kind: str = "other"  # summary | skills | experience | education | projects | ...
    text: str = ""
    order: int = 0


class ContactBlock(BaseModel):
    """Legacy keys (name/email/phone/location/linkedin) plus richer extras."""

    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    linkedin: str | None = None
    github: str | None = None
    portfolio: str | None = None

    name_evidence: FieldEvidence = Field(default_factory=FieldEvidence)
    email_evidence: FieldEvidence = Field(default_factory=FieldEvidence)
    phone_evidence: FieldEvidence = Field(default_factory=FieldEvidence)
    location_evidence: FieldEvidence = Field(default_factory=FieldEvidence)


class ValidationIssue(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str
    severity: Literal["critical", "high", "medium", "low", "info"]
    field: str | None = None
    message: str
    suggestion: str | None = None


class ParsingMeta(BaseModel):
    model_config = ConfigDict(extra="ignore")

    parser_version: str = "2.0"
    taxonomy_version: str = "taxonomy-1"
    llm_used: bool = False
    llm_provider: str | None = None
    llm_model: str | None = None
    issues: list[ValidationIssue] = Field(default_factory=list)
    field_confidence: dict[str, float] = Field(default_factory=dict)
    overall_confidence: float | None = None


class ExtractionMeta(BaseModel):
    model_config = ConfigDict(extra="ignore")

    method: str | None = None
    page_count: int = 0
    quality: float = 0.0
    warnings: list[str] = Field(default_factory=list)
    layout: dict[str, Any] = Field(default_factory=dict)


class CanonicalResume(BaseModel):
    """Validated canonical resume. ``model_dump(exclude_none=False)`` yields
    the JSON-serializable dict stored in ``Resume.parsed_json``."""

    model_config = ConfigDict(extra="ignore")

    schema_version: str = SCHEMA_VERSION

    # Legacy-compatible core
    contact: ContactBlock = Field(default_factory=ContactBlock)
    summary: str | None = None
    skills: list[str] = Field(default_factory=list)
    experience: list[dict] = Field(default_factory=list)
    projects: list[dict] = Field(default_factory=list)
    education: list[dict] = Field(default_factory=list)

    # Additive structured detail
    summary_evidence: FieldEvidence = Field(default_factory=FieldEvidence)
    skills_detailed: list[SkillEvidence] = Field(default_factory=list)
    experience_detailed: list[ExperienceEvidence] = Field(default_factory=list)
    projects_detailed: list[ProjectEvidence] = Field(default_factory=list)
    education_detailed: list[EducationEvidence] = Field(default_factory=list)
    certifications: list[dict] = Field(default_factory=list)
    achievements: list[dict] = Field(default_factory=list)
    publications: list[dict] = Field(default_factory=list)
    languages: list[dict] = Field(default_factory=list)
    sections: list[SectionInfo] = Field(default_factory=list)

    # Metadata
    extraction: ExtractionMeta = Field(default_factory=ExtractionMeta)
    parsing_meta: ParsingMeta = Field(default_factory=ParsingMeta)

    @field_validator("skills")
    @classmethod
    def _skills_unique(cls, v: list[str]) -> list[str]:
        seen: list[str] = []
        for s in v:
            s = str(s).strip()
            if s and s not in seen:
                seen.append(s)
        return seen


def experience_to_legacy(entry: ExperienceEvidence) -> dict:
    """Render one experience entry in the legacy dict shape + additive fields."""
    duration = None
    if entry.duration_months is not None:
        years = entry.duration_months // 12
        months = entry.duration_months % 12
        parts = []
        if years:
            parts.append(f"{years} yr")
        if months or not parts:
            parts.append(f"{months} mo")
        duration = " ".join(parts)
    return {
        "title": entry.title,
        "company": entry.company,
        "location": entry.location,
        "duration": entry.dates_raw or duration,
        "bullets": entry.bullets,
        # additive
        "start_date": entry.start_date,
        "end_date": entry.end_date,
        "dates_raw": entry.dates_raw,
        "is_current": entry.is_current,
        "is_internship": entry.is_internship,
        "employment_type": entry.employment_type,
        "date_ambiguous": entry.date_ambiguous,
        "duration_months": entry.duration_months,
        "skills_used": entry.skills_used,
        "evidence": entry.evidence.model_dump(),
    }


def project_to_legacy(entry: ProjectEvidence) -> dict:
    return {
        "name": entry.name,
        "description": entry.description,
        "tech_stack": entry.technologies,
        # additive
        "technologies": entry.technologies,
        "outcomes": entry.outcomes,
        "links": entry.links,
        "evidence": entry.evidence.model_dump(),
    }


def education_to_legacy(entry: EducationEvidence) -> dict:
    return {
        "institution": entry.institution,
        "degree": entry.degree,
        "year": entry.graduation_year,
        # additive
        "graduation_year": entry.graduation_year,
        "field": entry.field,
        "gpa": entry.gpa,
        "evidence": entry.evidence.model_dump(),
    }
