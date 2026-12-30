"""AI/template content verification against the source resume (Phase 4.6).

Deterministic checks that compare generated application content (tailored
resume, cover letter, answers) against the original resume so unsupported
claims are surfaced for human review before anything is shown as final.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from app.agents.job_agent import extract_job_skills
from app.agents.skill_agent import normalize_skill

_IDENTITY_FIELDS = ("name", "full_name", "email", "phone", "location")
_FACT_LIST_FIELDS = (
    "experience", "education", "certifications", "projects", "achievements",
    "awards", "languages", "publications",
)
_METRIC_RE = re.compile(
    r"\b\d+(?:\.\d+)?\+?\s*(?:%|percent|years?|yrs?|months?|weeks?)\b",
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_UNCERTAIN_RE = re.compile(
    r"\b(extensive|proven|demonstrated|significant|successful)\s+"
    r"(experience|track record|results?|achievements?)\b",
    re.IGNORECASE,
)


def _flatten(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, dict):
        return " ".join(_flatten(v) for v in value.values())
    if isinstance(value, list):
        return " ".join(_flatten(v) for v in value)
    return str(value)


def _canonical_multiset(items) -> list[str]:
    if not isinstance(items, list):
        return []
    return sorted(
        json.dumps(item, sort_keys=True, default=str) for item in items
    )


def _mention(text_lower: str, token: str) -> bool:
    token = token.strip().lower()
    if not token:
        return False
    return re.search(
        r"(?<![a-z0-9+#])" + re.escape(token) + r"(?![a-z0-9+#])", text_lower
    ) is not None


def _skill_evidenced(skill: str, orig_skills_norm: set[str], corpus_lower: str) -> bool:
    low = normalize_skill(skill).lower()
    if low in orig_skills_norm:
        return True
    if _mention(corpus_lower, skill.lower()):
        return True
    return _mention(corpus_lower, low)


def _warning(warn_type: str, severity: str, location: str, message: str, **extra) -> dict:
    return {
        "type": warn_type,
        "severity": severity,
        "location": location,
        "message": message,
        **extra,
    }


def _extract_numeric_claims(text: str) -> list[str]:
    return [m.group(0) for m in _METRIC_RE.finditer(text or "")]


def _extract_years(text: str) -> list[str]:
    return [m.group(0) for m in _YEAR_RE.finditer(text or "")]


def _check_text_claims(
    *,
    text: str | None,
    location: str,
    candidate_skills: list[str],
    orig_skills_norm: set[str],
    corpus_lower: str,
    warnings: list[dict],
    allowed_source_lower: str,
    strip_phrases: list[str] | None = None,
) -> None:
    if not text or not text.strip():
        return
    text_l = text.lower()
    skill_text = text
    for phrase in strip_phrases or []:
        if phrase and len(phrase.strip()) >= 2:
            skill_text = re.sub(
                re.escape(phrase.strip()), " ", skill_text, flags=re.IGNORECASE
            )
    skill_text_l = skill_text.lower()

    # 1. Skill claims: any canonical skill mentioned in generated text must be
    # evidenced in the original resume. Job title/company mentions are not
    # candidate skill claims, so they are stripped before this check.
    mentioned_skills = extract_job_skills("", skill_text)
    for skill in candidate_skills:
        if skill not in mentioned_skills:
            mentioned_skills.append(skill)
    for skill in mentioned_skills:
        if _mention(skill_text_l, skill.lower()) and not _skill_evidenced(
            skill, orig_skills_norm, corpus_lower
        ):
            warnings.append(_warning(
                "unsupported_skill_claim",
                "high",
                location,
                f"'{skill}' is mentioned in the generated {location.replace('_', ' ')} "
                "but is not present in the original resume.",
                skill=skill,
            ))

    # 2. Numeric / metric claims (percentages, years of experience, etc.).
    for claim in _extract_numeric_claims(text):
        core = claim.lower().replace("+", "").strip()
        if core not in allowed_source_lower:
            warnings.append(_warning(
                "unsupported_metric",
                "high",
                location,
                f"Metric claim '{claim.strip()}' in {location.replace('_', ' ')} "
                "is not supported by the original resume.",
                claim=claim.strip(),
            ))

    # 3. Dates / years not present in the resume.
    for year in _extract_years(text):
        if year not in allowed_source_lower:
            warnings.append(_warning(
                "unsupported_date",
                "high",
                location,
                f"Year '{year}' in {location.replace('_', ' ')} does not appear in "
                "the original resume.",
                date=year,
            ))

    # 4. Vague/uncertain claims that are not verbatim in the source resume.
    for match in _UNCERTAIN_RE.finditer(text):
        phrase = match.group(0)
        if phrase.lower() not in allowed_source_lower:
            warnings.append(_warning(
                "uncertain_claim",
                "medium",
                location,
                f"Wording '{phrase}' in {location.replace('_', ' ')} is not directly "
                "supported by the original resume — review before submitting.",
                phrase=phrase,
            ))


def verify_generated_content(
    *,
    tailored_resume: dict | None,
    cover_letter: str | None,
    answers: list[dict] | None = None,
    original_resume: dict | None,
    job: dict | None = None,
    method: str = "template",
    profile: dict | None = None,
) -> dict:
    """Verify generated content against the original resume.

    Returns a verification report with warnings, per-answer statuses and a
    clear separation between verified facts and generated wording.
    """
    original = original_resume or {}
    tailored = tailored_resume or {}
    job = job or {}
    answers = answers or []
    warnings: list[dict] = []
    verified_facts: list[str] = []

    orig_skills = [str(s) for s in (original.get("skills") or []) if str(s).strip()]
    orig_skills_norm = {normalize_skill(s).lower() for s in orig_skills}
    corpus = _flatten(original)
    corpus_lower = corpus.lower()

    pref_facts = ""
    if isinstance(profile, dict):
        prefs = profile.get("preferences") or {}
        pref_parts = []
        for key in (
            "candidate_location", "work_authorization", "availability",
            "salary_expectation",
        ):
            val = prefs.get(key)
            if val:
                pref_parts.append(str(val))
        if prefs.get("salary_min") is not None:
            pref_parts.append(str(prefs.get("salary_min")))
        if prefs.get("salary_max") is not None:
            pref_parts.append(str(prefs.get("salary_max")))
        if prefs.get("requires_sponsorship") is not None:
            pref_parts.append(
                "requires sponsorship" if prefs.get("requires_sponsorship") else "no sponsorship required"
            )
        if prefs.get("willing_to_relocate") is not None:
            pref_parts.append(
                "willing to relocate" if prefs.get("willing_to_relocate") else "not willing to relocate"
            )
        pref_facts = " ".join(pref_parts)
    allowed_source_lower = f"{corpus_lower} {pref_facts.lower()}"
    job_company = str(job.get("company") or "")
    allowed_source_lower += f" {job_company.lower()} {str(job.get('title') or '').lower()}"

    # --- 1. Tailored resume structural integrity -------------------------
    tailored_skills = [str(s) for s in (tailored.get("skills") or []) if str(s).strip()]
    added_skills = [s for s in tailored_skills if s.lower() not in {x.lower() for x in orig_skills}]
    if added_skills:
        warnings.append(_warning(
            "unsupported_skill",
            "high",
            "tailored_resume.skills",
            "Tailored resume lists skills that are not in the original resume: "
            + ", ".join(added_skills),
            skills=added_skills,
        ))
    else:
        verified_facts.append("All tailored resume skills exist in the original resume.")
    removed_skills = [s for s in orig_skills if s.lower() not in {x.lower() for x in tailored_skills}]
    if removed_skills:
        warnings.append(_warning(
            "removed_skill",
            "info",
            "tailored_resume.skills",
            "Skills omitted from the tailored resume: " + ", ".join(removed_skills),
            skills=removed_skills,
        ))

    for field in _FACT_LIST_FIELDS:
        orig_items = original.get(field)
        tail_items = tailored.get(field)
        if orig_items in (None, []) and tail_items in (None, []):
            continue
        if not isinstance(orig_items, list) or not isinstance(tail_items, list):
            if orig_items != tail_items:
                warnings.append(_warning(
                    f"modified_{field}",
                    "high",
                    f"tailored_resume.{field}",
                    f"Tailored resume changed '{field}' content; only reordering is allowed.",
                ))
            continue
        if _canonical_multiset(orig_items) != _canonical_multiset(tail_items):
            warnings.append(_warning(
                f"modified_{field}",
                "high",
                f"tailored_resume.{field}",
                f"Tailored resume edited or added '{field}' entries; only reordering is allowed.",
            ))
        else:
            verified_facts.append(
                f"'{field}' entries are unchanged from the original resume"
                + (" (reordered only)." if orig_items != tail_items else ".")
            )

    for field in _IDENTITY_FIELDS:
        if original.get(field) != tailored.get(field):
            if field in tailored and tailored.get(field) not in (None, ""):
                warnings.append(_warning(
                    "modified_identity",
                    "high",
                    f"tailored_resume.{field}",
                    f"Tailored resume changed personal field '{field}'.",
                ))

    # --- 2. Textual claims: summary, cover letter, answers ----------------
    candidate_skills = list(dict.fromkeys(
        list(job.get("structured_requirements", {}).get("skills") or [])
        + orig_skills
    ))
    strip_phrases = [
        str(job.get("title") or ""),
        str(job.get("company") or ""),
    ]
    # Also strip company names/roles from the resume itself so a job title
    # that doubles as a skill word ("AI Engineer") is not treated as a claim.
    if job_company:
        strip_phrases.append(job_company)

    _check_text_claims(
        text=tailored.get("summary"),
        location="summary",
        candidate_skills=candidate_skills,
        orig_skills_norm=orig_skills_norm,
        corpus_lower=corpus_lower,
        warnings=warnings,
        allowed_source_lower=allowed_source_lower,
        strip_phrases=strip_phrases,
    )
    _check_text_claims(
        text=cover_letter,
        location="cover_letter",
        candidate_skills=candidate_skills,
        orig_skills_norm=orig_skills_norm,
        corpus_lower=corpus_lower,
        warnings=warnings,
        allowed_source_lower=allowed_source_lower,
        strip_phrases=strip_phrases,
    )

    answer_statuses: dict[str, dict] = {}
    for answer in answers:
        key = str(answer.get("question_key") or "")
        generated = answer.get("generated_answer")
        before = len(warnings)
        if generated:
            _check_text_claims(
                text=generated,
                location=f"answer:{key}",
                candidate_skills=candidate_skills,
                orig_skills_norm=orig_skills_norm,
                corpus_lower=corpus_lower,
                warnings=warnings,
                allowed_source_lower=allowed_source_lower,
                strip_phrases=strip_phrases,
            )
        new_warnings = warnings[before:]
        high_or_medium = [
            w for w in new_warnings if w.get("severity") in ("high", "medium")
        ]
        notes = [w["message"] for w in new_warnings]
        if not generated:
            status = "needs_info"
            # ensure explanation note
            if not notes:
                notes = list(answer.get("verification_notes") or [])
                if not notes:
                    notes = ["Missing information — please fill this in manually."]
        elif high_or_medium:
            status = "flagged"
        else:
            status = "verified"
        answer_statuses[key] = {"status": status, "notes": notes}

    high_medium = [w for w in warnings if w.get("severity") in ("high", "medium")]
    overall = "flagged" if high_medium else "verified"

    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "status": overall,
        "warnings": warnings,
        "answer_statuses": answer_statuses,
        "verified_facts": verified_facts,
        "generated_wording": {
            "summary": "Rewritten from existing resume facts and target role.",
            "cover_letter": (
                "LLM-generated draft wording — facts must match the resume."
                if method == "llm"
                else "Template-generated draft wording from resume facts."
            ),
            "answers": "Draft answers generated from resume and saved preferences.",
        },
        "source_facts": {
            "skills": len(orig_skills),
            "experience": len(original.get("experience") or []),
            "projects": len(original.get("projects") or []),
            "education": len(original.get("education") or []),
        },
        "method": method,
    }
