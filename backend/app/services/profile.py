"""Deterministic candidate-profile extraction from the parsed resume (Phase 3).

The parsed resume is the primary source of truth. Nothing here invents facts:
missing values stay empty / None and are listed in `missing_fields`. Users can
correct the source resume via PATCH /resumes/{id} (parsed_json) and personal
facts (location, authorization, availability...) via job preferences.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone

from app.agents.skill_agent import normalize_skill

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_DEGREE_RULES: list[tuple[str, int, list[str]]] = [
    ("phd", 5, ["ph.d", "phd", "doctorate", "doctoral"]),
    ("master", 4, ["master", "m.tech", "mtech", "m.e.", "mba", "mca", "m.sc", "msc", "m.s."]),
    ("bachelor", 3, ["bachelor", "b.tech", "btech", "b.e.", "be ", "bca", "b.sc", "bsc", "b.s.", "b.com", "bcom", "undergraduate"]),
    ("diploma", 2, ["diploma", "polytechnic"]),
    ("high_school", 1, ["high school", "12th", "hsc", "senior secondary"]),
]

_LEARNABLE_WEEKS = {
    "python": "2-4 weeks", "sql": "1-2 weeks", "git": "1 week", "docker": "2 weeks",
    "kubernetes": "4-6 weeks", "aws": "3-5 weeks", "azure": "3-5 weeks",
    "gcp": "3-5 weeks", "pytorch": "3-4 weeks", "tensorflow": "3-4 weeks",
    "pandas": "1-2 weeks", "numpy": "1 week", "react": "2-4 weeks",
    "fastapi": "1-2 weeks", "django": "2-4 weeks", "flask": "1-2 weeks",
    "langchain": "2-3 weeks", "llamaindex": "2-3 weeks", "power bi": "2-3 weeks",
    "tableau": "2-3 weeks", "excel": "1 week", "machine learning": "4-8 weeks",
    "deep learning": "6-10 weeks", "nlp": "4-8 weeks", "llm": "3-5 weeks",
    "rag": "2-4 weeks", "mlops": "4-6 weeks", "spark": "4-6 weeks",
    # (normalized lowercase unless canonical form differs; keys also normalized on lookup)
}
_DEFAULT_LEARNABLE = "4-8 weeks"


def _as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _parse_month_year(token: str) -> tuple[int | None, int | None]:
    """Parse 'Jan 2023', '2023', '01/2023' etc -> (year, month)."""
    t = token.strip().lower().replace(",", " ")
    m = re.search(r"(\d{4})", t)
    if not m:
        return None, None
    year = int(m.group(1))
    month = None
    mm = re.search(r"\b([a-z]{3,9})\.?\s+\d{4}", t)
    if mm and mm.group(1) in _MONTHS:
        month = _MONTHS[mm.group(1)]
    else:
        mnum = re.search(r"\b(\d{1,2})[/-](\d{4})\b", t)
        myear = re.search(r"\b(\d{4})[/-](\d{1,2})\b", t)
        if mnum:
            val = int(mnum.group(1))
            if 1 <= val <= 12:
                month = val
        elif myear:
            val = int(myear.group(2))
            if 1 <= val <= 12:
                month = val
    return year, month


def _extract_range(entry: dict, now: date) -> tuple[date, date] | None:
    """Extract a (start, end) date range from an experience entry, if dated."""
    candidates = [
        entry.get("dates"), entry.get("duration"), entry.get("period"),
        entry.get("date_range"), entry.get("date"),
    ]
    start_token = entry.get("start_date") or entry.get("start") or entry.get("from")
    end_token = entry.get("end_date") or entry.get("end") or entry.get("to")
    if not (start_token and end_token):
        for field in candidates:
            text = _as_text(field)
            if not text:
                continue
            # Split on common range separators.
            parts = re.split(r"\s+(?:to|until)\s+|\s*[–—]\s*|\s+-\s+|\s*-\s*", text, maxsplit=1, flags=re.I)
            if len(parts) < 2:
                m = re.search(r"(\d{4})\s*[-–—]\s*(\d{4}|present|current|now)", text, re.I)
                if m:
                    parts = [m.group(1), m.group(2)]
            if len(parts) == 2:
                start_token, end_token = parts[0], parts[1]
                break
    if not (start_token and end_token):
        return None
    sy, sm = _parse_month_year(_as_text(start_token))
    if sy is None:
        return None
    end_text = _as_text(end_token).lower()
    if re.search(r"present|current|now|ongoing", end_text):
        ey, em = now.year, now.month
    else:
        ey, em = _parse_month_year(end_text)
        if ey is None:
            return None
    start = date(sy, sm or 1, 1)
    end_month = em or 12
    end = date(ey, end_month, 28)
    if end < start:
        return None
    return start, end


def _months_between(start: date, end: date) -> float:
    return max(0.0, (end.year - start.year) * 12 + (end.month - start.month) + 1)


def work_experience_months(experience: list[dict], now: date | None = None) -> float | None:
    """Total months of dated work experience (overlaps merged). None if undated."""
    now = now or datetime.now(timezone.utc).date()
    ranges: list[tuple[date, date]] = []
    for entry in experience:
        if not isinstance(entry, dict):
            continue
        rng = _extract_range(entry, now)
        if rng:
            ranges.append(rng)
    if not ranges:
        return None
    # Merge overlapping intervals before summing.
    ranges.sort()
    merged: list[list[date]] = []
    for start, end in ranges:
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1][1] = end
        else:
            merged.append([start, end])
    total = 0.0
    for start, end in merged:
        start_m = start.year * 12 + start.month
        end_m = end.year * 12 + end.month
        total += max(1, end_m - start_m + 1)
    return total


def _degree_info(education: list) -> tuple[str | None, int | None, str | None, str | None]:
    """Return (degree_text, level_rank, field, graduation_year)."""
    best: tuple[str | None, int | None, str | None, str | None] = (None, None, None, None)
    best_rank = -1
    for item in education:
        if isinstance(item, str):
            text = item
            item = {"institution": text}
        if not isinstance(item, dict):
            continue
        blob = " ".join(_as_text(item.get(k)) for k in (
            "degree", "field", "major", "specialization", "institution", "school", "college", "name", "education",
        )).lower()
        rank = 0
        degree_text = _as_text(item.get("degree")) or _as_text(item.get("qualification"))
        for name, r, keywords in _DEGREE_RULES:
            if any(kw in blob for kw in keywords):
                rank = r
                if not degree_text:
                    degree_text = name.replace("_", " ").title()
                break
        year = None
        for key in ("year", "graduation_year", "end_year", "end_date", "dates", "duration", "passed_out"):
            val = item.get(key)
            if val not in (None, ""):
                m = re.search(r"(19|20)\d{2}", str(val))
                if m:
                    year = int(m.group(0))
                    break
        field = _as_text(item.get("field") or item.get("major") or item.get("specialization") or item.get("branch")) or None
        if rank > best_rank:
            best_rank = rank
            best = (degree_text or None, rank or None, field, str(year) if year else None)
        elif rank == best_rank and best_rank >= 0:
            # Prefer the entry that carries a graduation year / field.
            if not best[3] and year:
                best = (best[0] or degree_text or None, best[1], best[2] or field, str(year))
            if not best[2] and field:
                best = (best[0], best[1], field, best[3])
    return best


def extract_candidate_profile(
    parsed_resume: dict | None,
    preferences: dict | None = None,
    *,
    now: date | None = None,
) -> dict:
    """Build a structured candidate profile from parsed resume + preferences."""
    parsed = parsed_resume if isinstance(parsed_resume, dict) else {}
    prefs = preferences or {}
    now = now or datetime.now(timezone.utc).date()
    contact = parsed.get("contact") if isinstance(parsed.get("contact"), dict) else {}

    skills: list[str] = []
    for raw in parsed.get("skills") or []:
        text = _as_text(raw)
        if text and text not in skills:
            skills.append(text)
    normalized_skills: list[str] = []
    for s in skills:
        norm = normalize_skill(s)
        if norm and norm not in normalized_skills:
            normalized_skills.append(norm)

    experience = [e for e in (parsed.get("experience") or []) if isinstance(e, dict)]
    internships: list[dict] = []
    work: list[dict] = []
    for entry in experience:
        title = " ".join(_as_text(entry.get(k)) for k in ("title", "role", "position")).lower()
        etype = _as_text(entry.get("type") or entry.get("employment_type")).lower()
        if "intern" in title or "intern" in etype:
            internships.append(entry)
        else:
            work.append(entry)

    # Years of experience: explicit value wins; else sum dated experience;
    # else an empty experience list means zero recorded experience.
    years_experience: float | None
    explicit_years = parsed.get("years_experience")
    if isinstance(explicit_years, (int, float)) and explicit_years >= 0:
        years_experience = float(explicit_years)
    else:
        dated = work_experience_months(experience, now)  # includes internships (dated work)
        if dated is not None:
            years_experience = round(dated / 12.0, 2)
        elif not experience:
            years_experience = 0.0
        else:
            years_experience = None

    education_raw = parsed.get("education") or []
    degree, degree_rank, field, graduation_year = _degree_info(education_raw)

    certifications: list[str] = []
    for item in parsed.get("certifications") or []:
        if isinstance(item, dict):
            text = _as_text(item.get("name") or item.get("title") or item.get("certification"))
        else:
            text = _as_text(item)
        if text and text not in certifications:
            certifications.append(text)

    achievements: list[str] = []
    for key in ("achievements", "awards"):
        for item in parsed.get(key) or []:
            if isinstance(item, dict):
                text = _as_text(item.get("title") or item.get("description") or item.get("name"))
            else:
                text = _as_text(item)
            if text and text not in achievements:
                achievements.append(text)

    projects = [p for p in (parsed.get("projects") or []) if isinstance(p, (dict, str))]

    name = _as_text(parsed.get("name") or parsed.get("full_name") or contact.get("name")) or None
    email = _as_text(parsed.get("email") or contact.get("email")) or None
    phone = _as_text(parsed.get("phone") or contact.get("phone")) or None
    links = parsed.get("links") if isinstance(parsed.get("links"), list) else []
    linkedin = _as_text(contact.get("linkedin") or parsed.get("linkedin")) or None
    location = (
        _as_text(contact.get("location") or parsed.get("location")
                 or prefs.get("candidate_location"))
        or None
    )

    profile = {
        "name": name,
        "email": email,
        "phone": phone,
        "linkedin": linkedin,
        "links": [str(x) for x in links if x],
        "location": location,
        "skills": skills,
        "normalized_skills": normalized_skills,
        "experience": experience,
        "work_experience": work,
        "internships": internships,
        "years_experience": years_experience,
        "education": education_raw,
        "degree": degree,
        "degree_level_rank": degree_rank,
        "degree_field": field,
        "graduation_year": int(graduation_year) if graduation_year else None,
        "projects": projects,
        "certifications": certifications,
        "achievements": achievements,
        "summary": _as_text(parsed.get("summary")) or None,
        # Personal facts come only from saved preferences / user corrections.
        "work_authorization": prefs.get("work_authorization"),
        "requires_sponsorship": prefs.get("requires_sponsorship"),
        "willing_to_relocate": prefs.get("willing_to_relocate"),
        "availability": prefs.get("availability"),
        "salary_expectation": prefs.get("salary_expectation"),
        "preferences": prefs,
    }
    missing: list[str] = []
    if not skills:
        missing.append("skills")
    if years_experience is None:
        missing.append("years_experience")
    if not degree:
        missing.append("degree")
    if not graduation_year:
        missing.append("graduation_year")
    if not location:
        missing.append("location")
    for field_name in ("work_authorization", "availability", "salary_expectation"):
        if not profile.get(field_name):
            missing.append(field_name)
    profile["missing_fields"] = missing
    return profile


def learnable_period(skill: str) -> str:
    key = skill.strip().lower()
    if key in _LEARNABLE_WEEKS:
        return _LEARNABLE_WEEKS[key]
    return _DEFAULT_LEARNABLE


def serialize_parsed_profile(resume, preferences: dict | None = None) -> dict:
    """Convenience wrapper used by the /profile endpoint."""
    import json as _json

    parsed = resume.parsed_json
    if isinstance(parsed, str):
        try:
            parsed = _json.loads(parsed)
        except ValueError:
            parsed = {}
    profile = extract_candidate_profile(parsed, preferences)
    profile["resume_id"] = str(resume.id)
    profile["resume_version"] = resume.version
    profile["target_role"] = resume.target_role
    return profile
