"""Deterministic application answers (Phase 4.4).

Generates drafts for the common job-application questions using ONLY facts
present in the parsed resume and the user's saved job preferences. Personal
facts that are unknown (salary expectation, availability, relocation,
sponsorship, missing experience/projects) are never invented: the answer is
left empty and marked ``needs_info`` for the user to fill in.
"""

from __future__ import annotations

from app.services.profile import extract_candidate_profile

COMMON_QUESTIONS: list[dict[str, str]] = [
    {"key": "why_company", "question": "Why do you want to work at this company?"},
    {"key": "why_suitable", "question": "Why are you a good fit for this role?"},
    {"key": "relevant_experience", "question": "Describe your most relevant experience."},
    {"key": "strongest_skills", "question": "What are your strongest relevant skills?"},
    {"key": "relevant_project", "question": "Describe a relevant project you have worked on."},
    {"key": "salary_expectations", "question": "What are your salary expectations?"},
    {"key": "availability", "question": "When are you available to start?"},
    {"key": "willing_to_relocate", "question": "Are you willing to relocate?"},
    {"key": "require_sponsorship", "question": "Will you require visa sponsorship?"},
]

_QUESTION_BY_KEY = {q["key"]: q for q in COMMON_QUESTIONS}


def _clean_list(values) -> list[str]:
    if isinstance(values, str):
        values = [v.strip() for v in values.split(",")]
    if not isinstance(values, list):
        return []
    out: list[str] = []
    for value in values:
        text = str(value).strip()
        if text and text not in out:
            out.append(text)
    return out


def _job_skills(job: dict) -> list[str]:
    reqs = job.get("structured_requirements") or {}
    return _clean_list(reqs.get("skills") or [])


def _matched_skills(job: dict, resume_skills: list[str]) -> list[str]:
    job_lower = {s.lower() for s in _job_skills(job)}
    matched = [s for s in resume_skills if s.lower() in job_lower]
    return matched or resume_skills


def _entry_sentence(entry) -> str | None:
    if isinstance(entry, str):
        text = entry.strip()
        return text[:400] if text else None
    if not isinstance(entry, dict):
        return None
    role = str(entry.get("role") or entry.get("title") or entry.get("position") or "").strip()
    org = str(
        entry.get("company") or entry.get("employer") or entry.get("organization") or ""
    ).strip()
    dates = str(
        entry.get("dates") or entry.get("duration") or entry.get("period") or ""
    ).strip()
    parts: list[str] = []
    if role and org:
        parts.append(f"{role} at {org}")
    elif role:
        parts.append(role)
    elif org:
        parts.append(f"work at {org}")
    if dates:
        parts.append(f"({dates})")
    head = " ".join(parts).strip()
    desc = entry.get("description") or entry.get("summary")
    if not desc and isinstance(entry.get("bullets"), list):
        desc = " ".join(str(b) for b in entry["bullets"][:2] if b)
    desc_text = str(desc).strip().rstrip(".") if desc else ""
    if head and desc_text:
        return f"{head}: {desc_text[:260]}"
    if head:
        return head
    if desc_text:
        return desc_text[:260]
    return None


def _project_sentence(entry) -> str | None:
    if isinstance(entry, str):
        text = entry.strip()
        return text[:300] if text else None
    if not isinstance(entry, dict):
        return None
    name = str(
        entry.get("name") or entry.get("title") or entry.get("project") or ""
    ).strip()
    desc = entry.get("description") or entry.get("summary")
    desc_text = str(desc).strip().rstrip(".") if desc else ""
    if name and desc_text:
        return f"{name}: {desc_text[:280]}"
    if name:
        return name
    if desc_text:
        return desc_text[:280]
    return None


def _salary_answer(prefs: dict) -> str | None:
    explicit = prefs.get("salary_expectation")
    if isinstance(explicit, str) and explicit.strip():
        return f"My salary expectation is {explicit.strip()}."
    smin, smax = prefs.get("salary_min"), prefs.get("salary_max")
    currency = str(prefs.get("salary_currency") or "").strip()
    if smin is not None and smax is not None:
        return f"My salary expectation is {smin} to {smax} {currency}.".replace("  ", " ")
    if smin is not None:
        return f"My salary expectation is {smin} {currency}.".replace("  ", " ")
    if smax is not None:
        return f"My salary expectation is up to {smax} {currency}.".replace("  ", " ")
    return None


def generate_application_answers(
    job: dict,
    parsed_resume: dict,
    *,
    profile: dict | None = None,
    preferences: dict | None = None,
) -> list[dict]:
    """Return one draft entry per common question (deterministic, no LLM).

    Each entry: ``question_key, question, generated_answer, verification_notes,
    position``. ``generated_answer`` is None when required information is
    missing from the resume/preferences.
    """
    job = job or {}
    parsed = parsed_resume if isinstance(parsed_resume, dict) else {}
    prefs = preferences or {}
    profile = profile or extract_candidate_profile(parsed, prefs)

    title = str(job.get("title") or "").strip()
    company = str(job.get("company") or "").strip()
    role_label = title or "this role"
    company_label = company or "your team"

    resume_skills = _clean_list(parsed.get("skills") or [])
    relevant_skills = _matched_skills(job, resume_skills)[:8]
    skills_text = ", ".join(relevant_skills)
    experience = parsed.get("experience") or []
    projects = parsed.get("projects") or []

    answers: dict[str, tuple[str | None, list[str]]] = {}

    # --- why_company ---
    if skills_text:
        answers["why_company"] = (
            f"I am interested in the {role_label} position at {company_label} "
            f"because the role aligns with my background in {skills_text}. "
            "I would welcome the opportunity to contribute these skills to the team.",
            [],
        )
    else:
        answers["why_company"] = (
            f"I am interested in the {role_label} position at {company_label} "
            "and would welcome the opportunity to contribute to the team.",
            [],
        )

    # --- why_suitable ---
    suitable_parts = []
    if skills_text:
        suitable_parts.append(
            f"I believe I am a good fit for the {role_label} role because my "
            f"background includes {skills_text}."
        )
    else:
        suitable_parts.append(
            f"I am interested in the {role_label} role and believe my background "
            "matches the position's requirements."
        )
    if isinstance(experience, list) and experience:
        sentence = _entry_sentence(experience[0])
        if sentence:
            suitable_parts.append(f"My experience includes {sentence}.")
    answers["why_suitable"] = (" ".join(suitable_parts), [])

    # --- relevant_experience ---
    exp_sentences = []
    if isinstance(experience, list):
        for entry in experience[:2]:
            sentence = _entry_sentence(entry)
            if sentence:
                exp_sentences.append(sentence)
    if exp_sentences:
        body = " ".join(s if s.endswith(".") else s + "." for s in exp_sentences)
        answers["relevant_experience"] = (
            f"My relevant experience includes: {body}",
            [],
        )
    else:
        answers["relevant_experience"] = (
            None,
            ["No experience entries found in your resume — add details manually if applicable."],
        )

    # --- strongest_skills ---
    if relevant_skills:
        answers["strongest_skills"] = (
            f"My strongest relevant skills include {skills_text}.",
            [],
        )
    else:
        answers["strongest_skills"] = (
            None,
            ["No skills found in your resume — add them to your resume or fill this in manually."],
        )

    # --- relevant_project ---
    project_sentences = []
    if isinstance(projects, list):
        for entry in projects[:2]:
            sentence = _project_sentence(entry)
            if sentence:
                project_sentences.append(sentence)
    if project_sentences:
        body = " ".join(s if s.endswith(".") else s + "." for s in project_sentences)
        answers["relevant_project"] = (
            f"One relevant project from my resume: {body}",
            [],
        )
    else:
        answers["relevant_project"] = (
            None,
            ["No projects found in your resume — add one or fill this in manually."],
        )

    # --- personal facts strictly from saved preferences ---
    salary = _salary_answer(prefs)
    if salary:
        answers["salary_expectations"] = (salary, [])
    else:
        answers["salary_expectations"] = (
            None,
            ["Salary expectation not set — add it in Job Preferences or fill this in manually."],
        )

    availability = prefs.get("availability")
    if isinstance(availability, str) and availability.strip():
        answers["availability"] = (
            f"I am available to start {availability.strip()}.",
            [],
        )
        if not availability.strip().lower().startswith(("immediately", "asap", "now")):
            # Keep the sentence grammatical for dates/durations.
            answers["availability"] = (
                f"My availability to start is: {availability.strip()}.",
                [],
            )
    else:
        answers["availability"] = (
            None,
            ["Availability not set — add it in Job Preferences or fill this in manually."],
        )

    relocate = prefs.get("willing_to_relocate")
    if relocate is True:
        answers["willing_to_relocate"] = ("Yes, I am willing to relocate.", [])
    elif relocate is False:
        answers["willing_to_relocate"] = ("No, I am not willing to relocate.", [])
    else:
        answers["willing_to_relocate"] = (
            None,
            ["Relocation preference not set — update it in Job Preferences or fill this in manually."],
        )

    sponsorship = prefs.get("requires_sponsorship")
    if sponsorship is True:
        answers["require_sponsorship"] = (
            "Yes, I require visa sponsorship to work in this location.",
            [],
        )
    elif sponsorship is False:
        answers["require_sponsorship"] = (
            "No, I do not require visa sponsorship.",
            [],
        )
    else:
        answers["require_sponsorship"] = (
            None,
            ["Sponsorship requirement not set — update it in Job Preferences or fill this in manually."],
        )

    result: list[dict] = []
    for position, meta in enumerate(COMMON_QUESTIONS):
        key = meta["key"]
        generated, notes = answers.get(key, (None, ["Missing information — fill in manually."]))
        result.append({
            "question_key": key,
            "question": meta["question"],
            "generated_answer": generated,
            "verification_notes": notes,
            "position": position,
        })
    return result


def apply_verification_statuses(answers: list[dict], answer_statuses: dict) -> list[dict]:
    """Merge content-verification results into generated answer entries."""
    for answer in answers:
        key = answer.get("question_key")
        info = (answer_statuses or {}).get(key) or {}
        if answer.get("generated_answer"):
            answer["verification_status"] = info.get("status") or "verified"
            answer["verification_notes"] = list(info.get("notes") or [])
        else:
            answer["verification_status"] = "needs_info"
            notes = list(info.get("notes") or [])
            if not notes:
                notes = list(answer.get("verification_notes") or [])
            if not notes:
                notes = ["Missing information — please fill this in manually."]
            answer["verification_notes"] = notes
    return answers


def serialize_answer(answer, *, status: str | None = None, notes: list | None = None) -> dict:
    """API representation of a persisted ApplicationAnswer."""
    generated = getattr(answer, "generated_answer", None)
    edited = getattr(answer, "edited_answer", None)
    is_edited = bool(getattr(answer, "is_user_edited", False))
    effective = edited if is_edited and edited is not None else generated
    return {
        "id": str(getattr(answer, "id", "") or ""),
        "question_key": getattr(answer, "question_key", ""),
        "question": getattr(answer, "question", ""),
        "generated_answer": generated,
        "edited_answer": edited,
        "is_user_edited": is_edited,
        "effective_answer": effective,
        "verification_status": status if status is not None else getattr(answer, "verification_status", "verified"),
        "verification_notes": notes if notes is not None else list(getattr(answer, "verification_notes", None) or []),
        "position": getattr(answer, "position", 0),
        "updated_at": getattr(answer, "updated_at", None).isoformat()
        if getattr(answer, "updated_at", None)
        else None,
    }
