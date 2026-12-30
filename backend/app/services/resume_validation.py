"""Resume validation + confidence engine (resume-intelligence Phase 4).

An independent layer that never trusts a single source: confidence blends
extraction method reliability, evidence presence, schema validation and
cross-field consistency. Produces a transparent issue list the frontend
surfaces verbatim.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone

from app.schemas.resume_canonical import CanonicalResume, ValidationIssue
from app.services.date_utils import entry_date_range, merge_month_ranges, months_between

# Base reliability per extraction method (never blindly trust LLM scores).
_METHOD_RELIABILITY = {
    "user": 1.0,
    "regex": 0.95,
    "deterministic": 0.8,
    "llm": 0.55,
    "ocr": 0.5,
}

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_PHONE_RE = re.compile(r"^\+?[0-9][0-9\s.\-()]{7,17}$")


def _issue(code: str, severity: str, field: str | None, message: str, suggestion: str | None = None) -> ValidationIssue:
    return ValidationIssue(code=code, severity=severity, field=field, message=message, suggestion=suggestion)  # type: ignore[arg-type]


def field_confidence(value: object, evidence_confidence: float, method: str | None, verified: bool) -> float:
    """Blend extraction reliability with evidence and verification status."""
    if value in (None, "", [], {}):
        return 0.0
    base = evidence_confidence if evidence_confidence > 0 else _METHOD_RELIABILITY.get(method or "", 0.4)
    if verified:
        base = max(base, _METHOD_RELIABILITY.get(method or "deterministic", 0.6))
    if method == "llm" and not verified:
        base = min(base, 0.5)
    return round(max(0.0, min(1.0, base)), 3)


def validate_resume(resume: CanonicalResume, *, now: date | None = None) -> list[ValidationIssue]:
    """Return every validation problem found, with actionable suggestions."""
    now = now or datetime.now(timezone.utc).date()
    issues: list[ValidationIssue] = []
    contact = resume.contact

    if not contact.name:
        issues.append(_issue("missing_name", "medium", "contact.name",
                             "No name detected in the resume",
                             "Add your full name at the top of the resume"))
    if not contact.email:
        issues.append(_issue("missing_email", "high", "contact.email",
                             "No email address found",
                             "Add a professional email address to the header"))
    elif not _EMAIL_RE.match(contact.email):
        issues.append(_issue("invalid_email", "high", "contact.email",
                             f"Email address appears invalid: format check failed",
                             "Correct the email address"))
    if not contact.phone:
        issues.append(_issue("missing_phone", "medium", "contact.phone",
                             "No phone number found",
                             "Add a phone number with country code"))
    elif not _PHONE_RE.match(contact.phone):
        issues.append(_issue("invalid_phone", "medium", "contact.phone",
                             "Phone number format looks unusual",
                             "Use a standard format like +91 98765 43210"))
    if not contact.location:
        issues.append(_issue("missing_location", "low", "contact.location",
                             "No location detected", "Add your city and state/country"))

    if not resume.summary:
        issues.append(_issue("missing_summary", "medium", "summary",
                             "No professional summary detected",
                             "Add a 2-4 line summary tailored to your target role"))
    if not resume.skills:
        issues.append(_issue("missing_skills", "critical", "skills",
                             "No skills could be extracted",
                             "Add a Technical Skills section listing your tools and technologies"))
    if not resume.education_detailed:
        issues.append(_issue("missing_education", "high", "education",
                             "No education entries detected",
                             "Add your degree, institution and graduation year"))

    # --- experience checks -------------------------------------------------
    ranges: list[tuple[date, date]] = []
    seen_entries: set[tuple[str, str]] = set()
    for i, exp in enumerate(resume.experience_detailed):
        label = f"experience[{i}]"
        title = exp.title or "(untitled role)"
        if not exp.title:
            issues.append(_issue("experience_missing_title", "medium", f"{label}.title",
                                 "An experience entry has no job title",
                                 "Add the role title for this entry"))
        if not exp.company:
            issues.append(_issue("experience_missing_company", "medium", f"{label}.company",
                                 f"Experience entry '{title}' has no company name",
                                 "Add the company/organization name"))
        if exp.date_ambiguous:
            issues.append(_issue("experience_ambiguous_dates", "medium", f"{label}.dates",
                                 f"Employment dates for '{title}' are missing or partially parsed",
                                 "Use a clear format like 'Jan 2022 – Present'"))
        key = ((exp.title or "").lower(), (exp.company or "").lower())
        if key != ("", "") and key in seen_entries:
            issues.append(_issue("duplicate_experience", "medium", label,
                                 f"Possible duplicate experience entry: '{title}' at '{exp.company or '?'}'",
                                 "Merge or remove the duplicate entry"))
        seen_entries.add(key)
        rng = entry_date_range({
            "start_date": exp.start_date, "end_date": exp.end_date, "dates": exp.dates_raw,
        }, now)
        if rng:
            start, end = rng
            if end < start:
                issues.append(_issue("reversed_dates", "high", f"{label}.dates",
                                     f"End date precedes start date for '{title}'",
                                     "Correct the date order"))
            if start > now:
                issues.append(_issue("future_start_date", "high", f"{label}.dates",
                                     f"Start date for '{title}' is in the future",
                                     "Correct the start date"))
            if end.year - start.year > 40:
                issues.append(_issue("implausible_duration", "medium", f"{label}.dates",
                                     f"Employment span for '{title}' exceeds 40 years",
                                     "Verify the dates"))
            ranges.append(rng)

    # Overlapping full-time roles (informational — overlapping internships are normal)
    merged = merge_month_ranges(ranges)
    if len(ranges) > len(merged):
        issues.append(_issue("overlapping_experience", "low", "experience",
                             "Some experience entries overlap in time",
                             "Check concurrent roles are intentional"))

    # --- low extraction quality --------------------------------------------
    if resume.extraction.page_count > 0 and resume.extraction.quality < 0.35:
        issues.append(_issue("low_extraction_quality", "high", None,
                             "Text extraction quality is low — parsing may be unreliable",
                             "Re-export the resume as a text-based PDF or DOCX"))
    if any("OCR" in w for w in resume.extraction.warnings):
        issues.append(_issue("ocr_used", "info", None,
                             "Text was recovered via OCR; verify accuracy",
                             None))
    for exp in resume.experience_detailed:
        if exp.bullets and not any(re.search(r"\d", b) for b in exp.bullets):
            issues.append(_issue("no_quantified_bullets", "low", "experience",
                                 f"No quantified achievements in '{exp.title or 'an experience entry'}'",
                                 "Add measurable outcomes (%, ₹, users, latency)"))
            break

    return issues


def compute_resume_confidence(resume: CanonicalResume) -> dict[str, float]:
    """Field-level confidence map used by the frontend to flag weak fields."""
    contact = resume.contact
    conf: dict[str, float] = {
        "name": field_confidence(contact.name, contact.name_evidence.confidence,
                                 contact.name_evidence.method, contact.name_evidence.verified),
        "email": field_confidence(contact.email, contact.email_evidence.confidence,
                                  contact.email_evidence.method, contact.email_evidence.verified),
        "phone": field_confidence(contact.phone, contact.phone_evidence.confidence,
                                  contact.phone_evidence.method, contact.phone_evidence.verified),
        "summary": field_confidence(resume.summary, resume.summary_evidence.confidence,
                                    resume.summary_evidence.method, resume.summary_evidence.verified),
    }
    if resume.experience_detailed:
        avg = sum(e.evidence.confidence for e in resume.experience_detailed) / len(resume.experience_detailed)
        dated = sum(1 for e in resume.experience_detailed if not e.date_ambiguous)
        conf["experience"] = round(min(1.0, avg * (0.6 + 0.4 * dated / len(resume.experience_detailed))), 3)
    else:
        conf["experience"] = 0.0
    if resume.education_detailed:
        conf["education"] = round(sum(e.evidence.confidence for e in resume.education_detailed)
                                  / len(resume.education_detailed), 3)
    else:
        conf["education"] = 0.0
    if resume.skills_detailed:
        explicit = sum(1 for s in resume.skills_detailed if s.evidence_kind == "explicit_listed")
        conf["skills"] = round(0.5 + 0.5 * explicit / len(resume.skills_detailed), 3)
    else:
        conf["skills"] = 0.0
    if resume.projects_detailed:
        conf["projects"] = round(sum(p.evidence.confidence for p in resume.projects_detailed)
                                 / len(resume.projects_detailed), 3)
    else:
        conf["projects"] = 0.0
    return conf


def apply_validation(resume: CanonicalResume, *, now: date | None = None) -> CanonicalResume:
    """Run validation + confidence and store results on the resume (in place)."""
    issues = validate_resume(resume, now=now)
    conf = compute_resume_confidence(resume)
    resume.parsing_meta.issues = issues
    resume.parsing_meta.field_confidence = conf
    critical = sum(1 for i in issues if i.severity in ("critical", "high"))
    resume.parsing_meta.overall_confidence = round(
        max(0.0, min(1.0, 1.0 - critical * 0.08 - len(issues) * 0.01)), 3
    )
    return resume
