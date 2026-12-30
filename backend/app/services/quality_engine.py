"""Resume Quality Score engine (resume-intelligence Phase 5).

Deterministic, job-independent resume evaluation. Same 0-100 scale as the
legacy ATS score it supersedes, but explainable: every category exposes
its weight, normalized score and the specific findings behind it.

Experience-aware by design: fresh graduates are never penalized for
lacking professional employment — the experience category redistributes
weight toward internships and projects when no formal employment exists.
"""

from __future__ import annotations

import re

from app.config import settings
from app.schemas.resume_canonical import CanonicalResume
from app.services.extraction import ExtractionResult
from app.services.resume_validation import validate_resume
from app.services.scoring import WeightedResult, parse_weights_from_env, weighted_total

ALGORITHM_ID = "resume-quality-1"

CATEGORY_LABELS = {
    "contact": "Contact information",
    "structure": "Resume structure and sections",
    "skills": "Skills presentation",
    "experience": "Work experience quality",
    "projects": "Project descriptions",
    "education": "Education and certifications",
    "impact": "Achievement and impact statements",
    "formatting": "Formatting and parsing compatibility",
}

DEFAULT_WEIGHTS = {
    "contact": 5.0,
    "structure": 15.0,
    "skills": 15.0,
    "experience": 20.0,
    "projects": 15.0,
    "education": 10.0,
    "impact": 10.0,
    "formatting": 10.0,
}

_QUANT_RE = re.compile(r"\d+\s?(?:%|percent|k\b|m\b|x\b|users|customers|records|ms|qps|rps|requests|lpa|₹|\$|\bstudents\b|\bprojects\b)", re.IGNORECASE)
_ACTION_VERB_RE = re.compile(
    r"^\s*(built|developed|designed|implemented|led|created|improved|reduced|increased|"
    r"automated|launched|migrated|optimized|delivered|architected|integrated|deployed|"
    r"managed|owned|scaled|shipped|analyzed|researched|mentored|streamlined)\b",
    re.IGNORECASE,
)
_WEAK_PHRASES = ("responsible for", "worked on", "helped with", "assisted in", "duties included",
                 "involved in", "participated in")


def quality_weights() -> dict[str, float]:
    return parse_weights_from_env(settings.QUALITY_WEIGHTS_JSON, CATEGORY_LABELS, DEFAULT_WEIGHTS)


def _score_contact(resume: CanonicalResume) -> tuple[float, list[str], list[str]]:
    details: list[str] = []
    warnings: list[str] = []
    checks = [
        bool(resume.contact.name),
        bool(resume.contact.email),
        bool(resume.contact.phone),
        bool(resume.contact.location),
    ]
    passed = sum(1 for c in checks if c)
    score = passed / len(checks)
    if resume.contact.name:
        details.append("Name present")
    else:
        warnings.append("Name missing")
    if resume.contact.email:
        details.append("Email present")
    else:
        warnings.append("Email missing — recruiters cannot reach you")
    if resume.contact.phone:
        details.append("Phone present")
    else:
        warnings.append("Phone number missing")
    if resume.contact.location:
        details.append("Location present")
    else:
        warnings.append("Location missing")
    if resume.contact.linkedin or resume.contact.github or resume.contact.portfolio:
        details.append("Professional link present")
    else:
        warnings.append("No LinkedIn/GitHub/portfolio link")
    return score, details, warnings


def _score_structure(resume: CanonicalResume) -> tuple[float, list[str], list[str]]:
    details: list[str] = []
    warnings: list[str] = []
    kinds_present = {s.kind for s in resume.sections if s.kind != "preamble"}
    core = ["experience", "education", "skills"]
    core_present = sum(1 for k in core if k in kinds_present)
    score = 0.4 + 0.2 * core_present / len(core)
    if "summary" in kinds_present:
        score += 0.2
        details.append("Professional summary present")
    else:
        warnings.append("No professional summary section")
    if core_present == len(core):
        score += 0.2
        details.append("All core sections found (experience, education, skills)")
    else:
        missing = [k for k in core if k not in kinds_present]
        warnings.append(f"Missing core sections: {', '.join(missing)}")
    if "projects" in kinds_present:
        score = min(1.0, score + 0.1)
        details.append("Projects section present")
    if resume.summary and len(resume.summary.split()) >= 8:
        score = min(1.0, score + 0.1)
    else:
        warnings.append("Summary is missing or too short")
    return min(1.0, score), details, warnings


def _score_skills(resume: CanonicalResume) -> tuple[float, list[str], list[str]]:
    details: list[str] = []
    warnings: list[str] = []
    detailed = resume.skills_detailed
    count = len(detailed)
    explicit = sum(1 for s in detailed if s.evidence_kind == "explicit_listed")
    # Healthy resumes list 8+ skills in a dedicated section.
    volume = min(1.0, count / 10.0)
    presentation = min(1.0, explicit / max(1, count)) if count else 0.0
    score = 0.65 * volume + 0.35 * presentation
    if count >= 8:
        details.append(f"{count} skills identified")
    elif count > 0:
        warnings.append(f"Only {count} skills identified — aim for 8+ relevant skills")
    else:
        warnings.append("No skills section detected")
    if count and presentation >= 0.9:
        details.append("Skills listed in a dedicated skills section")
    if count and presentation < 0.6:
        warnings.append("Many skills only appear in prose — group them in a skills section")
    categories = {s.category for s in detailed}
    if {"programming_language", "framework"} & categories:
        details.append("Core technical categories present")
    return score, details, warnings


def _has_dated(entries: list) -> bool:
    return any(not e.date_ambiguous for e in entries)


def _score_experience(resume: CanonicalResume) -> tuple[float, list[str], list[str], bool]:
    """Returns (score, details, warnings, has_any_experience)."""
    details: list[str] = []
    warnings: list[str] = []
    entries = resume.experience_detailed
    if not entries:
        # Experience-aware rule: fresh graduates are scored on what exists.
        details.append("No formal employment listed — weight flows to projects and education")
        return 0.5, details, warnings, False

    score = 0.0
    dated = _has_dated(entries)
    if dated:
        score += 0.25
        details.append("Employment dates parsed")
    else:
        warnings.append("Employment dates missing or unparsable — use 'Mon YYYY – Mon YYYY'")
    with_company = sum(1 for e in entries if e.company)
    with_title = sum(1 for e in entries if e.title)
    score += 0.2 * (with_company / len(entries)) + 0.15 * (with_title / len(entries))
    if with_title == len(entries):
        details.append("All roles have titles")
    if with_company == len(entries):
        details.append("All roles have companies")
    quantified = any(any(_QUANT_RE.search(b) for b in e.bullets) for e in entries)
    if quantified:
        score += 0.2
        details.append("Quantified achievements found in experience")
    else:
        warnings.append("No measurable outcomes in experience bullets (%, scale, users)")
    bullets = sum(len(e.bullets) for e in entries)
    if bullets >= 3:
        score += 0.2
        details.append(f"{bullets} experience bullets")
    else:
        warnings.append("Fewer than 3 experience bullets — describe your impact per role")
    return min(1.0, score), details, warnings, True


def _score_projects(resume: CanonicalResume) -> tuple[float, list[str], list[str]]:
    details: list[str] = []
    warnings: list[str] = []
    projects = resume.projects_detailed
    if not projects:
        warnings.append("No projects section — valuable for every experience level")
        return 0.4, details, warnings
    score = 0.4
    details.append(f"{len(projects)} projects found")
    with_desc = sum(1 for p in projects if p.description and len(p.description) > 40)
    score += 0.3 * (with_desc / len(projects))
    if with_desc == len(projects):
        details.append("All projects described")
    else:
        warnings.append("Some projects lack a meaningful description")
    with_tech = sum(1 for p in projects if p.technologies)
    score += 0.15 * (with_tech / len(projects))
    if with_tech < len(projects):
        warnings.append("List the technologies used for each project")
    with_outcome = sum(1 for p in projects if p.outcomes)
    if with_outcome:
        score += 0.15
        details.append("Projects include measurable outcomes")
    return min(1.0, score), details, warnings


def _score_education(resume: CanonicalResume) -> tuple[float, list[str], list[str]]:
    details: list[str] = []
    warnings: list[str] = []
    edu = resume.education_detailed
    certs = resume.certifications
    if not edu and not certs:
        warnings.append("No education or certifications found")
        return 0.3, details, warnings
    score = 0.4 if certs else 0.0
    if certs:
        details.append(f"{len(certs)} certifications listed")
    if edu:
        score += 0.4
        details.append("Education present")
        with_degree = any(e.degree for e in edu)
        with_inst = any(e.institution for e in edu)
        with_year = any(e.graduation_year for e in edu)
        score += 0.1 * with_degree + 0.05 * with_inst + 0.05 * with_year
        if not with_year:
            warnings.append("Graduation year missing — add it to avoid ATS filtering")
    else:
        warnings.append("No education section detected")
    return min(1.0, score), details, warnings


def _score_impact(resume: CanonicalResume) -> tuple[float, list[str], list[str]]:
    details: list[str] = []
    warnings: list[str] = []
    bullets: list[str] = []
    for e in resume.experience_detailed:
        bullets.extend(e.bullets)
    for p in resume.projects_detailed:
        if p.description:
            bullets.extend(re.split(r"(?<=[.!?])\s+", p.description)[:4])
    if not bullets:
        warnings.append("No achievement statements to evaluate")
        return 0.4, details, warnings
    action = sum(1 for b in bullets if _ACTION_VERB_RE.search(b))
    quant = sum(1 for b in bullets if _QUANT_RE.search(b))
    weak = sum(1 for b in bullets if any(p in b.lower() for p in _WEAK_PHRASES))
    score = 0.4 * (action / len(bullets)) + 0.4 * (quant / len(bullets)) + 0.2 * (1 - min(1.0, weak / len(bullets)))
    if action / len(bullets) >= 0.5:
        details.append("Strong action verbs used")
    else:
        warnings.append("Start achievement statements with action verbs (Built, Led, Reduced...)")
    if quant / len(bullets) >= 0.3:
        details.append("Impact statements include measurable outcomes")
    else:
        warnings.append("Add measurable outcomes to achievement statements")
    if weak:
        warnings.append("Replace weak phrasing like 'responsible for' / 'worked on'")
    return min(1.0, score), details, warnings


def _score_formatting(resume: CanonicalResume, extraction: ExtractionResult | None) -> tuple[float, list[str], list[str]]:
    details: list[str] = []
    warnings: list[str] = []
    quality = resume.extraction.quality if extraction is None else extraction.quality
    score = 0.4 + 0.6 * max(0.0, min(1.0, quality))
    if resume.extraction.method:
        details.append(f"Extracted via {resume.extraction.method}")
    if quality >= 0.7:
        details.append("Clean, parser-friendly text extraction")
    else:
        warnings.append("Text extraction quality is low — avoid tables/text boxes/columns for critical content")
    for w in resume.extraction.warnings:
        warnings.append(w)
    low_conf = [f for f, c in resume.parsing_meta.field_confidence.items() if c < 0.5]
    if low_conf:
        warnings.append(f"Low-confidence fields: {', '.join(low_conf)}")
    return min(1.0, score), details, warnings


def compute_quality(
    resume: CanonicalResume,
    extraction: ExtractionResult | None = None,
) -> WeightedResult:
    """Compute the deterministic Resume Quality Score (0-100)."""
    issues = validate_resume(resume)

    contact_score, contact_details, contact_warn = _score_contact(resume)
    structure_score, structure_details, structure_warn = _score_structure(resume)
    skills_score, skills_details, skills_warn = _score_skills(resume)
    exp_score, exp_details, exp_warn, has_experience = _score_experience(resume)
    proj_score, proj_details, proj_warn = _score_projects(resume)
    edu_score, edu_details, edu_warn = _score_education(resume)
    impact_score, impact_details, impact_warn = _score_impact(resume)
    fmt_score, fmt_details, fmt_warn = _score_formatting(resume, extraction)

    weights = quality_weights()

    # Experience-aware redistribution: without formal employment, the 20
    # experience points flow to projects (10) and education (10) instead of
    # punishing fresh graduates with a zero.
    if not has_experience and not resume.experience_detailed:
        weights = dict(weights)
        weights["experience"] = 0.0
        weights["projects"] = weights.get("projects", 15.0) + 10.0
        weights["education"] = weights.get("education", 10.0) + 10.0

    scores = {
        "contact": contact_score,
        "structure": structure_score,
        "skills": skills_score,
        "experience": exp_score,
        "projects": proj_score,
        "education": edu_score,
        "impact": impact_score,
        "formatting": fmt_score,
    }
    details = {
        "contact": contact_details, "structure": structure_details, "skills": skills_details,
        "experience": exp_details, "projects": proj_details, "education": edu_details,
        "impact": impact_details, "formatting": fmt_details,
    }
    warnings_map = {
        "contact": contact_warn, "structure": structure_warn, "skills": skills_warn,
        "experience": exp_warn, "projects": proj_warn, "education": edu_warn,
        "impact": impact_warn, "formatting": fmt_warn,
    }
    result = weighted_total(
        scores=scores, weights=weights, labels=CATEGORY_LABELS,
        details=details, warnings=warnings_map, algorithm=ALGORITHM_ID,
        issues=[i.model_dump() for i in issues],
    )
    return result
