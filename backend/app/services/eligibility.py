"""Eligibility engine, transparent suitability/priority scoring and skill gaps (Phase 3).

Deterministic and LLM-free. Criteria are classified as meets / does_not_meet /
unknown; only confirmed failures of *blocking* mandatory criteria make a job
ineligible, while unresolved blocking unknowns produce "Needs Review".
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from app.agents.job_agent import extract_job_skills
from app.agents.skill_agent import normalize_skill
from app.config import settings
from app.services.preferences import effective_preferences
from app.services.profile import learnable_period

ELIGIBLE = "eligible"
INELIGIBLE = "ineligible"
NEEDS_REVIEW = "needs_review"

MEETS = "meets"
DOES_NOT_MEET = "does_not_meet"
UNKNOWN = "unknown"

EXCELLENT = "Excellent Match"
STRONG = "Strong Match"
MODERATE = "Moderate Match"
LOW = "Low Match"
INELIGIBLE_LABEL = "Ineligible"
NEEDS_REVIEW_LABEL = "Needs Review"
CLASSIFICATIONS = (
    EXCELLENT, STRONG, MODERATE, LOW, INELIGIBLE_LABEL, NEEDS_REVIEW_LABEL,
)

COUNTRIES = {
    "india": ["india", "indian", "in"],
    "united states": ["united states", "usa", "u.s.", "us only", " us,", " us ", "america"],
    "united kingdom": ["united kingdom", "uk", "u.k.", "britain", "england"],
    "canada": ["canada", "canadian"],
    "germany": ["germany", "german"],
    "australia": ["australia", "australian"],
    "singapore": ["singapore"],
    "united arab emirates": ["united arab emirates", "uae", "dubai", "abu dhabi"],
    "europe": ["europe", "european union", "eu"],
}

_CERT_KEYWORDS = [
    "aws certified", "aws certification", "azure certification", "az-900", "az-104",
    "gcp certification", "google cloud certification", "pmp", "cissp", "ccna",
    "scrum master", "tensorflow developer certificate", "databricks certification",
    "kubernetes certification", "cka", "security+", "comptia",
]


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _job_text(job) -> tuple[str, str, str]:
    title = (_get(job, "title") or "").strip()
    desc = (_get(job, "raw_description") or _get(job, "description") or "").strip()
    loc = (_get(job, "location") or "").strip()
    return title, desc, loc


def _skills_from_requirements(job, requirements: list[str] | None) -> list[str]:
    reqs = job.get("structured_requirements") if isinstance(job, dict) else _get(job, "structured_requirements")
    if requirements is None:
        if isinstance(reqs, dict) and reqs.get("skills"):
            requirements = [str(s) for s in reqs["skills"]]
        else:
            title, desc, _ = _job_text(job)
            requirements = extract_job_skills(title, desc)
    out: list[str] = []
    for s in requirements:
        norm = normalize_skill(str(s))
        if norm and norm not in out:
            out.append(norm)
    return out


def _extract_preferred_skill_text(title: str, desc: str) -> str:
    snippets: list[str] = []
    pattern = re.compile(
        r"(?:preferred|nice[- ]to[- ]have|good[- ]to[- ]have|bonus|added advantage|plus(?:es)?)"
        r"[^.\n]{0,80}?[:\-]?\s*([^\n]{0,300})",
        re.IGNORECASE,
    )
    for m in pattern.finditer(desc):
        snippets.append(m.group(0))
    return "\n".join(snippets)


def _extract_mandatory_skills(title: str, desc: str) -> list[str]:
    """Skills explicitly marked mandatory ("must have X", "X is required")."""
    snippets: list[str] = []
    patterns = [
        r"(?:must\s+(?:have|know|possess)|mandatory(?:\s+skills?)?|required\s+skills?|requirements?)\s*[:\-]?\s*([^\n]{0,250})",
        r"([^\n.]{0,120}?)\s+(?:is|are)\s+(?:mandatory|required)",
        r"(?:proficiency|experience|expertise)\s+(?:in|with)\s+([^\n.]{0,120}?)\s+(?:is|are)\s+(?:mandatory|required)",
    ]
    for pattern in patterns:
        for m in re.finditer(pattern, desc, re.IGNORECASE):
            snippets.append(m.group(0))
        for m in re.finditer(pattern, title, re.IGNORECASE):
            snippets.append(m.group(0))
    text = "\n".join(snippets)
    if not text:
        return []
    found = extract_job_skills("", text)
    return [normalize_skill(s) for s in found]


def _extract_min_years(title: str, desc: str) -> float | None:
    text = f"{title}\n{desc}".lower()
    values: list[float] = []
    for m in re.finditer(
        r"(\d+(?:\.\d+)?)\s*(?:\+|plus)?\s*(?:-|–|to)?\s*(?:\d+(?:\.\d+)?)?\s*\+?\s*(?:years?|yrs?)\b",
        text,
    ):
        try:
            val = float(m.group(1))
        except ValueError:
            continue
        if 0 <= val <= 30:
            # Ignore phrases like "in the last 5 years" / "over the past 3 years".
            prefix = text[max(0, m.start() - 22):m.start()]
            if re.search(r"(last|past|next|over the)\s*$", prefix):
                continue
            values.append(val)
    return min(values) if values else None


def _extract_degree_requirement(desc: str) -> tuple[str | None, int | None]:
    text = desc.lower()
    if re.search(r"\b(ph\.?d|doctorate|doctoral)\b", text):
        return "phd", 5
    if re.search(r"\b(master|m\.?tech|m\.?e\.?|mba|mca|m\.?sc|m\.?s\.?)\b", text):
        return "master", 4
    if re.search(
        r"\b(bachelor|b\.?tech|b\.?e\.?|bca|b\.?sc|b\.?s\.?|b\.?com|undergraduate|graduation|degree)\b",
        text,
    ):
        return "bachelor", 3
    if re.search(r"\b(diploma|polytechnic)\b", text):
        return "diploma", 2
    return None, None


def _extract_graduation_restriction(desc: str) -> dict:
    text = desc.lower()
    years: set[int] = set()
    range_pair: list[int] | None = None
    patterns = [
        r"(?:graduating|graduation)\s*(?:year|batch)?\s*(?:in|of|:)?\s*((?:19|20)\d{2}(?:\s*(?:-|–|to|/|,|\bor\b)\s*(?:19|20)\d{2})?)",
        r"((?:19|20)\d{2})\s*(?:-|–|/|to)\s*((?:19|20)\d{2})\s*(?:batch|graduates?|passouts?|passed out)",
        r"(?:class of|batch of)\s*((?:19|20)\d{2})",
        r"((?:19|20)\d{2})\s*batch\b",
        r"final[- ]year\s+(?:students?|graduates?)",
    ]
    for pat in patterns:
        for m in re.finditer(pat, text):
            found = re.findall(r"(?:19|20)\d{2}", m.group(0))
            if len(found) >= 2:
                y1, y2 = sorted(int(y) for y in found[:2])
                years.update(range(y1, y2 + 1))
                range_pair = [y1, y2]
            elif found:
                years.add(int(found[0]))
    final_year = bool(re.search(r"final[- ]year\s+(?:students?|graduates?)", text))
    return {
        "graduation_years": sorted(years),
        "graduation_year_range": range_pair,
        "final_year_only": final_year,
    }


def _extract_cert_requirements(desc: str) -> dict:
    text = desc.lower()
    named: list[str] = []
    for cert in _CERT_KEYWORDS:
        if cert in text and re.search(
            r"(?:required|mandatory|must\s+(?:have|hold|possess)|certification)", text
        ):
            # Only treat as mandatory when the posting explicitly demands it.
            if re.search(
                r"(?:must\s+(?:have|hold|possess)|required|mandatory)[^.\n]{0,60}" + re.escape(cert)
                + r"|" + re.escape(cert) + r"[^.\n]{0,60}(?:required|mandatory)",
                text,
            ):
                named.append(cert.title())
    generic = bool(re.search(
        r"(?:certification|professional certificate)\s+(?:is\s+)?(?:required|mandatory)|"
        r"must\s+(?:have|hold|possess)\s+(?:a\s+)?(?:relevant\s+|valid\s+)?certification",
        text,
    ))
    return {"certifications": named, "certification_required": generic}


def _extract_work_authorization(desc: str, location: str) -> dict:
    text = f"{desc}\n{location}".lower()
    required_country = None
    # "must be authorized to work in X"
    m = re.search(
        r"(?:authori[sz]ed|eligible|legally\s+(?:able|permitted))\s+to\s+work\s+in\s+([a-z .]+)",
        text,
    )
    if not m:
        m = re.search(r"work\s+authori[sz]ation\s+(?:in|for)\s+([a-z .]+)", text)
    region = (m.group(1) if m else "").strip(" .,\n")[:40]
    if region:
        for country, aliases in COUNTRIES.items():
            if any(alias.strip() in region for alias in aliases):
                required_country = country
                break
        if required_country is None and len(region) >= 3:
            required_country = region

    # Explicit location restrictions in remote listings.
    location_restriction = None
    loc_text = location.lower()
    for country, aliases in COUNTRIES.items():
        for alias in aliases:
            alias_c = alias.strip()
            if not alias_c or len(alias_c) < 2:
                continue
            if re.search(r"\b" + re.escape(alias_c) + r"(?:\s+only)?\b", loc_text):
                # Only an explicit "... only" marker in the location is a
                # blocking restriction; a plain onsite city/country is scored
                # by the non-blocking job_location criterion instead.
                if "only" in loc_text:
                    location_restriction = country
            if re.search(
                r"(?:must\s+(?:be\s+)?(?:based|located|residing|resident)\s+in|"
                r"only\s+(?:candidates?\s+)?(?:based|located|residing)\s+in|"
                r"open\s+to\s+candidates?\s+in)\s+" + re.escape(country),
                text,
            ):
                location_restriction = location_restriction or country
    # "Remote - India" / "Remote (India)" location formats.
    if not location_restriction and "remote" in loc_text:
        for country, aliases in COUNTRIES.items():
            if any(re.search(r"\b" + re.escape(a.strip()) + r"\b", loc_text) for a in aliases if len(a.strip()) > 2):
                location_restriction = country
                break
    no_sponsorship = bool(re.search(
        r"(?:no|not\s+(?:able|available|offering|offer|provide|providing)|unable\s+to\s+provide|cannot\s+provide)\s+(?:visa\s+|work\s+)?sponsorship|"
        r"sponsorship\s+(?:is\s+)?not\s+(?:available|provided|offered)",
        text,
    ))
    return {
        "work_authorization_country": required_country,
        "location_restriction": location_restriction,
        "no_sponsorship": no_sponsorship,
    }


def extract_job_constraints(job, requirements: list[str] | None = None) -> dict:
    title, desc, loc = _job_text(job)
    all_skills = _skills_from_requirements(job, requirements)
    pref_text = _extract_preferred_skill_text(title, desc)
    preferred_from_text = [normalize_skill(s) for s in extract_job_skills("", pref_text)] if pref_text else []
    req_structured = _get(job, "structured_requirements") or {}
    if isinstance(req_structured, dict):
        req_skills = req_structured.get("required_skills") or req_structured.get("skills")
        pref_skills = req_structured.get("preferred_skills")
    else:
        req_skills, pref_skills = None, None
    if isinstance(req_skills, list) and req_skills:
        required = [normalize_skill(str(s)) for s in req_skills if str(s).strip()]
    else:
        required = [s for s in all_skills if s not in preferred_from_text]
        if not required:
            required = list(all_skills)
    preferred = []
    for s in (pref_skills or preferred_from_text or []):
        norm = normalize_skill(str(s))
        if norm and norm not in required and norm not in preferred:
            preferred.append(norm)
    mandatory = []
    if isinstance(req_structured, dict):
        for s in req_structured.get("mandatory_skills") or []:
            norm = normalize_skill(str(s))
            if norm and norm not in mandatory:
                mandatory.append(norm)
    if not mandatory:
        for s in _extract_mandatory_skills(title, desc):
            if s not in mandatory:
                mandatory.append(s)
    min_years = _extract_min_years(title, desc)
    text_l = f"{title}\n{desc}".lower()
    fresher_explicit = bool(re.search(
        r"\b(fresher|freshers|entry[- ]level|no prior experience|recent graduate|fresh graduate|0\s*[-–to]+\s*[12]\s*years?)\b",
        text_l,
    ))
    degree_text, degree_rank = _extract_degree_requirement(desc)
    grad = _extract_graduation_restriction(desc)
    certs = _extract_cert_requirements(desc)
    auth = _extract_work_authorization(desc, loc)
    employment_type = (_get(job, "employment_type") or "unknown")
    if employment_type == "unknown":
        if re.search(r"\bintern(?:ship|s)?\b", title.lower()):
            employment_type = "internship"
        elif re.search(r"\bfull[- ]time\b", text_l):
            employment_type = "full_time"
    work_mode = _get(job, "work_mode") or "unknown"
    if work_mode == "unknown":
        if re.search(r"\bremote\b", f"{title} {loc}".lower()):
            work_mode = "remote"
        elif re.search(r"\bhybrid\b", f"{title} {desc[:500]} {loc}".lower()):
            work_mode = "hybrid"
        elif loc.strip():
            work_mode = "onsite"
    salary_min = _get(job, "salary_min")
    salary_max = _get(job, "salary_max")
    raw = {
        "required_skills": required,
        "preferred_skills": preferred,
        "mandatory_skills": mandatory,
        "min_years_experience": min_years,
        "fresher_explicit": fresher_explicit,
        "internship": employment_type == "internship",
        "employment_type": employment_type,
        "degree_requirement": degree_text,
        "degree_rank_required": degree_rank,
        "graduation_years": grad["graduation_years"],
        "graduation_year_range": grad["graduation_year_range"],
        "final_year_only": grad["final_year_only"],
        "required_certifications": certs["certifications"],
        "certification_required": certs["certification_required"],
        "work_authorization_country": auth["work_authorization_country"],
        "location_restriction": auth["location_restriction"],
        "no_sponsorship": auth["no_sponsorship"],
        "work_mode": work_mode,
        "location": loc or None,
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_currency": _get(job, "salary_currency"),
        "expires_at": _get(job, "expires_at"),
        "listing_status": _get(job, "listing_status") or "active",
        "experience_level": _get(job, "experience_level") or "unknown",
    }
    return raw


def _crit(key: str, label: str, status: str, *, blocking: bool = False,
          requirement=None, candidate=None, explanation: str = "", importance: str = "normal") -> dict:
    return {
        "key": key,
        "label": label,
        "status": status,
        "blocking": blocking,
        "requirement": requirement,
        "candidate": candidate,
        "explanation": explanation,
        "importance": importance,
    }


def _candidate_location_matches(job_location: str | None, candidate_location: str | None) -> bool | None:
    if not job_location or not candidate_location:
        return None
    jl, cl = job_location.lower(), candidate_location.lower()
    if cl in jl or jl in cl:
        return True
    # Country-level match.
    for country, aliases in COUNTRIES.items():
        j_has = country in jl or any(re.search(r"\b" + re.escape(a.strip()) + r"\b", jl) for a in aliases if len(a.strip()) > 2)
        c_has = country in cl or any(re.search(r"\b" + re.escape(a.strip()) + r"\b", cl) for a in aliases if len(a.strip()) > 2)
        if j_has and c_has:
            return True
    # City-level token match.
    j_tokens = {t for t in re.split(r"[^a-z]+", jl) if len(t) > 2}
    c_tokens = {t for t in re.split(r"[^a-z]+", cl) if len(t) > 2}
    if j_tokens & c_tokens:
        return True
    return False


def _country_match(pref_value: str | None, required: str) -> bool:
    if not pref_value:
        return False
    val = pref_value.lower()
    if required.lower() in val:
        return True
    for country, aliases in COUNTRIES.items():
        if country == required or required in aliases:
            if any(alias.strip() in val for alias in aliases if len(alias.strip()) > 1):
                return True
            if country in val:
                return True
    return False


def evaluate_eligibility(
    job,
    profile: dict,
    preferences: dict | None = None,
    *,
    now: datetime | None = None,
    requirements: list[str] | None = None,
) -> dict:
    """Evaluate every eligibility criterion for a candidate/job pair."""
    prefs = preferences or profile.get("preferences") or effective_preferences(None)
    now = now or datetime.now(timezone.utc)
    c = extract_job_constraints(job, requirements)
    criteria: list[dict] = []

    have_skills = {normalize_skill(s) for s in profile.get("normalized_skills") or profile.get("skills") or []}
    required = [normalize_skill(s) for s in c["required_skills"]]
    matched = [s for s in required if s in have_skills]
    missing = [s for s in required if s not in have_skills]

    # 1. Technical skills (general) — drives score; not a hard disqualifier.
    if not required:
        criteria.append(_crit(
            "required_skills", "Required technical skills", UNKNOWN,
            requirement=None, candidate=len(have_skills),
            explanation="Job posting does not list explicit technical skill requirements.",
        ))
    elif missing:
        criteria.append(_crit(
            "required_skills", "Required technical skills", DOES_NOT_MEET,
            requirement=required, candidate=matched,
            explanation=f"Missing {len(missing)} of {len(required)} listed skills: {', '.join(missing[:6])}.",
        ))
    else:
        criteria.append(_crit(
            "required_skills", "Required technical skills", MEETS,
            requirement=required, candidate=matched,
            explanation=f"All {len(required)} listed skills are present on the resume.",
        ))

    # 2. Explicitly mandatory skills — blocking.
    mandatory = [normalize_skill(s) for s in c["mandatory_skills"]]
    if mandatory:
        mand_missing = [s for s in mandatory if s not in have_skills]
        if mand_missing:
            criteria.append(_crit(
                "mandatory_skills", "Mandatory skills", DOES_NOT_MEET, blocking=True,
                requirement=mandatory, candidate=[s for s in mandatory if s in have_skills],
                explanation=f"Missing explicitly mandatory skill(s): {', '.join(mand_missing)}.",
            ))
        else:
            criteria.append(_crit(
                "mandatory_skills", "Mandatory skills", MEETS, blocking=True,
                requirement=mandatory, candidate=mandatory,
                explanation="All explicitly mandatory skills are present on the resume.",
            ))

    # 3. Required years of experience.
    min_years = c["min_years_experience"]
    cand_years = profile.get("years_experience")
    if min_years is not None:
        req_text = f"minimum {min_years:g} year(s) of experience"
        if cand_years is None:
            criteria.append(_crit(
                "experience_years", "Years of experience", UNKNOWN, blocking=True,
                requirement=min_years, candidate=None,
                explanation="Resume does not state dated work experience; please confirm your experience.",
            ))
        elif cand_years + 0.25 < min_years:
            criteria.append(_crit(
                "experience_years", "Years of experience", DOES_NOT_MEET, blocking=True,
                requirement=req_text, candidate=cand_years,
                explanation=f"Requires {min_years:g}+ years; profile shows about {cand_years:g} year(s).",
            ))
        else:
            criteria.append(_crit(
                "experience_years", "Years of experience", MEETS, blocking=True,
                requirement=req_text, candidate=cand_years,
                explanation=f"Profile experience ({cand_years:g} yr) meets the {min_years:g}-year requirement.",
            ))
    else:
        criteria.append(_crit(
            "experience_years", "Years of experience", UNKNOWN,
            requirement="not specified", candidate=cand_years,
            explanation="No specific years-of-experience requirement stated.",
        ))

    # 4. Fresher eligibility.
    if c["fresher_explicit"]:
        if cand_years is None:
            criteria.append(_crit(
                "fresher_eligibility", "Fresher eligibility", UNKNOWN,
                explanation="Posting targets freshers but the resume has no dated experience.",
            ))
        elif cand_years <= 1.0:
            criteria.append(_crit(
                "fresher_eligibility", "Fresher eligibility", MEETS,
                requirement="fresher / entry-level", candidate=cand_years,
                explanation="Posting is open to freshers and your experience is entry-level.",
            ))
        else:
            criteria.append(_crit(
                "fresher_eligibility", "Fresher eligibility", DOES_NOT_MEET,
                requirement="fresher / entry-level", candidate=cand_years,
                explanation=f"Posting targets freshers; profile shows about {cand_years:g} year(s).",
            ))
    else:
        criteria.append(_crit(
            "fresher_eligibility", "Fresher eligibility", UNKNOWN,
            requirement="not specified", candidate=cand_years,
            explanation="Posting does not restrict to freshers.",
        ))

    # 5. Internship vs full-time.
    if c["internship"]:
        student_or_fresher = (cand_years is not None and cand_years <= 1.0) or (
            profile.get("graduation_year") is not None and profile["graduation_year"] >= now.year
        )
        if cand_years is None and not profile.get("graduation_year"):
            criteria.append(_crit(
                "internship_eligibility", "Internship eligibility", UNKNOWN,
                explanation="Could not confirm student/fresher status for this internship.",
            ))
        elif student_or_fresher:
            criteria.append(_crit(
                "internship_eligibility", "Internship eligibility", MEETS,
                requirement="internship", candidate=cand_years,
                explanation="Internship is compatible with entry-level/student status.",
            ))
        else:
            criteria.append(_crit(
                "internship_eligibility", "Internship eligibility", DOES_NOT_MEET,
                requirement="internship", candidate=cand_years,
                explanation="This is an internship, which may not match your experience level.",
            ))
    else:
        criteria.append(_crit(
            "internship_eligibility", "Internship eligibility", UNKNOWN,
            requirement="not an internship", explanation="Not an internship posting.",
        ))

    # 6. Degree requirement.
    req_rank = c["degree_rank_required"]
    cand_rank = profile.get("degree_level_rank")
    if req_rank:
        if not cand_rank:
            criteria.append(_crit(
                "degree", "Degree requirement", UNKNOWN, blocking=True,
                requirement=c["degree_requirement"], candidate=None,
                explanation="Posting requires a degree but none was found on the resume; confirm your education.",
            ))
        elif cand_rank >= req_rank:
            criteria.append(_crit(
                "degree", "Degree requirement", MEETS, blocking=True,
                requirement=c["degree_requirement"], candidate=profile.get("degree"),
                explanation="Education level meets the stated degree requirement.",
            ))
        else:
            criteria.append(_crit(
                "degree", "Degree requirement", DOES_NOT_MEET, blocking=True,
                requirement=c["degree_requirement"], candidate=profile.get("degree"),
                explanation="Stated degree requirement is higher than the education on the resume.",
            ))
    else:
        criteria.append(_crit(
            "degree", "Degree requirement", UNKNOWN, requirement="not specified",
            candidate=profile.get("degree"), explanation="No specific degree requirement stated.",
        ))

    # 7. Graduation-year restrictions.
    grad_years = c["graduation_years"]
    if grad_years or c["final_year_only"]:
        gy = profile.get("graduation_year")
        if gy is None:
            criteria.append(_crit(
                "graduation_year", "Graduation year", UNKNOWN, blocking=True,
                requirement=grad_years or "final-year student", candidate=None,
                explanation="Posting restricts graduation year/batch; your graduation year is not on the resume.",
            ))
        elif grad_years and gy not in grad_years:
            criteria.append(_crit(
                "graduation_year", "Graduation year", DOES_NOT_MEET, blocking=True,
                requirement=grad_years, candidate=gy,
                explanation=f"Posting targets graduation years {grad_years}; profile shows {gy}.",
            ))
        elif c["final_year_only"] and gy < now.year:
            criteria.append(_crit(
                "graduation_year", "Graduation year", DOES_NOT_MEET, blocking=True,
                requirement="final-year student", candidate=gy,
                explanation="Posting is limited to final-year students.",
            ))
        else:
            criteria.append(_crit(
                "graduation_year", "Graduation year", MEETS, blocking=True,
                requirement=grad_years or "final-year student", candidate=gy,
                explanation="Graduation year fits the posting's batch restriction.",
            ))
    else:
        criteria.append(_crit(
            "graduation_year", "Graduation year", UNKNOWN, requirement="not specified",
            candidate=profile.get("graduation_year"), explanation="No graduation-year restriction stated.",
        ))

    # 8. Mandatory certifications.
    candidate_certs = [str(x).lower() for x in profile.get("certifications") or []]
    req_certs = c["required_certifications"]
    if req_certs:
        missing_certs = [cert for cert in req_certs if not any(cert.lower() in cc or cc in cert.lower() for cc in candidate_certs)]
        if missing_certs:
            criteria.append(_crit(
                "certifications", "Mandatory certifications", DOES_NOT_MEET, blocking=True,
                requirement=req_certs, candidate=profile.get("certifications") or [],
                explanation=f"Required certification(s) not found on resume: {', '.join(missing_certs)}.",
            ))
        else:
            criteria.append(_crit(
                "certifications", "Mandatory certifications", MEETS, blocking=True,
                requirement=req_certs, candidate=profile.get("certifications"),
                explanation="Required certifications are listed on the resume.",
            ))
    elif c["certification_required"]:
        if candidate_certs:
            criteria.append(_crit(
                "certifications", "Mandatory certifications", MEETS, blocking=True,
                requirement="relevant certification", candidate=profile.get("certifications"),
                explanation="Posting asks for a certification; the resume lists one.",
            ))
        else:
            criteria.append(_crit(
                "certifications", "Mandatory certifications", UNKNOWN, blocking=True,
                requirement="relevant certification", candidate=[],
                explanation="Posting requires a certification but none was found on the resume.",
            ))
    else:
        criteria.append(_crit(
            "certifications", "Mandatory certifications", UNKNOWN, requirement="not specified",
            explanation="No mandatory certification stated.",
        ))

    # 9. Location restriction (explicitly stated) — blocking.
    loc_restriction = c["location_restriction"]
    cand_loc = profile.get("location") or prefs.get("candidate_location")
    if loc_restriction:
        if _country_match(cand_loc, loc_restriction):
            criteria.append(_crit(
                "location_restriction", "Location restriction", MEETS, blocking=True,
                requirement=loc_restriction, candidate=cand_loc,
                explanation=f"Your location ({cand_loc}) satisfies the {loc_restriction} restriction.",
            ))
        elif prefs.get("willing_to_relocate") is True:
            criteria.append(_crit(
                "location_restriction", "Location restriction", MEETS, blocking=True,
                requirement=loc_restriction, candidate=cand_loc,
                explanation=f"You indicated willingness to relocate to {loc_restriction}.",
            ))
        elif not cand_loc:
            criteria.append(_crit(
                "location_restriction", "Location restriction", UNKNOWN, blocking=True,
                requirement=loc_restriction, candidate=None,
                explanation="Posting restricts location; add your location in preferences to confirm eligibility.",
            ))
        else:
            criteria.append(_crit(
                "location_restriction", "Location restriction", DOES_NOT_MEET, blocking=True,
                requirement=loc_restriction, candidate=cand_loc,
                explanation=f"Posting is restricted to {loc_restriction}; your location is {cand_loc}.",
            ))
    else:
        criteria.append(_crit(
            "location_restriction", "Location restriction", UNKNOWN, requirement="none stated",
            candidate=cand_loc, explanation="No explicit location restriction stated.",
        ))

    # 10. Work authorization (when stated) — blocking.
    auth_country = c["work_authorization_country"]
    if auth_country or c["no_sponsorship"]:
        auth_value = prefs.get("work_authorization")
        requires_sponsor = prefs.get("requires_sponsorship")
        if c["no_sponsorship"] and requires_sponsor is True:
            criteria.append(_crit(
                "work_authorization", "Work authorization", DOES_NOT_MEET, blocking=True,
                requirement="no sponsorship available", candidate="requires sponsorship",
                explanation="Posting does not offer visa sponsorship and you indicated you require sponsorship.",
            ))
        elif auth_country:
            if not auth_value:
                criteria.append(_crit(
                    "work_authorization", "Work authorization", UNKNOWN, blocking=True,
                    requirement=f"authorized to work in {auth_country}", candidate=None,
                    explanation="Posting requires work authorization; add it in preferences to confirm.",
                ))
            elif _country_match(auth_value, auth_country):
                criteria.append(_crit(
                    "work_authorization", "Work authorization", MEETS, blocking=True,
                    requirement=auth_country, candidate=auth_value,
                    explanation=f"Your work authorization ({auth_value}) matches {auth_country}.",
                ))
            else:
                criteria.append(_crit(
                    "work_authorization", "Work authorization", DOES_NOT_MEET, blocking=True,
                    requirement=auth_country, candidate=auth_value,
                    explanation=f"Posting requires authorization in {auth_country}; profile shows {auth_value}.",
                ))
        else:
            criteria.append(_crit(
                "work_authorization", "Work authorization", MEETS, blocking=False,
                requirement="no sponsorship", candidate=requires_sponsor,
                explanation="No sponsorship available; you did not indicate requiring sponsorship.",
            ))
    else:
        criteria.append(_crit(
            "work_authorization", "Work authorization", UNKNOWN, requirement="not specified",
            explanation="No work-authorization requirement stated.",
        ))

    # 11. Job location / work mode (soft, non-blocking unless explicitly restricted above).
    work_mode = c["work_mode"]
    if work_mode == "remote":
        if loc_restriction:
            loc_status = MEETS if (_country_match(cand_loc, loc_restriction) or prefs.get("willing_to_relocate") is True) else (
                UNKNOWN if not cand_loc else DOES_NOT_MEET
            )
        else:
            loc_status = MEETS
        criteria.append(_crit(
            "job_location", "Location & work mode", loc_status,
            requirement="remote", candidate=cand_loc,
            explanation="Remote role with no location restriction." if loc_status == MEETS else "Remote role has a location restriction.",
        ))
    elif work_mode in ("hybrid", "onsite"):
        match = _candidate_location_matches(c["location"], cand_loc)
        if match is True:
            status, expl = MEETS, f"{work_mode.title()} role in {c['location']} matches your location."
        elif match is False and prefs.get("willing_to_relocate") is True:
            status, expl = MEETS, f"{work_mode.title()} role in {c['location']}; you are willing to relocate."
        elif match is False:
            status, expl = DOES_NOT_MEET, f"{work_mode.title()} role in {c['location']} differs from your location ({cand_loc})."
        else:
            status, expl = UNKNOWN, f"{work_mode.title()} role; location compatibility could not be confirmed."
        criteria.append(_crit(
            "job_location", "Location & work mode", status,
            requirement=f"{work_mode} - {c['location'] or 'unspecified'}", candidate=cand_loc,
            explanation=expl,
        ))
    else:
        criteria.append(_crit(
            "job_location", "Location & work mode", UNKNOWN,
            requirement="unspecified", candidate=cand_loc,
            explanation="Work mode/location not specified in the posting.",
        ))

    # 12. Employment type (preference-based, non-blocking).
    emp_type = c["employment_type"]
    pref_types = [str(x).lower() for x in (prefs.get("employment_types") or [])]
    if emp_type == "unknown":
        criteria.append(_crit(
            "employment_type", "Employment type", UNKNOWN, requirement="unspecified",
            candidate=pref_types, explanation="Employment type not specified in the posting.",
        ))
    elif not pref_types or emp_type in pref_types:
        criteria.append(_crit(
            "employment_type", "Employment type", MEETS, requirement=emp_type,
            candidate=pref_types, explanation=f"Employment type ({emp_type}) matches your preferences.",
        ))
    else:
        criteria.append(_crit(
            "employment_type", "Employment type", DOES_NOT_MEET, requirement=emp_type,
            candidate=pref_types, explanation=f"Posting is {emp_type}; your preferences list {', '.join(pref_types)}.",
        ))

    # 13. Salary requirement (when both sides provide numbers).
    pref_min = prefs.get("salary_min")
    pref_max = prefs.get("salary_max")
    job_min, job_max = c["salary_min"], c["salary_max"]
    if job_min is None and job_max is None:
        criteria.append(_crit(
            "salary", "Salary expectations", UNKNOWN, requirement="not disclosed",
            explanation="Posting does not disclose salary.",
        ))
    elif pref_min is None and pref_max is None:
        criteria.append(_crit(
            "salary", "Salary expectations", UNKNOWN, requirement=(job_min, job_max),
            explanation="No salary preference configured.",
        ))
    else:
        job_currency = (c.get("salary_currency") or "").upper()
        pref_currency = (prefs.get("salary_currency") or "").upper()
        comparable = (not job_currency or not pref_currency or job_currency == pref_currency)
        if comparable and pref_min is not None and job_max is not None and job_max < pref_min:
            criteria.append(_crit(
                "salary", "Salary expectations", DOES_NOT_MEET, requirement=(job_min, job_max),
                candidate=(pref_min, pref_max),
                explanation="Offered salary range is below your minimum expectation.",
            ))
        elif comparable and pref_max is not None and job_min is not None and job_min > pref_max:
            criteria.append(_crit(
                "salary", "Salary expectations", DOES_NOT_MEET, requirement=(job_min, job_max),
                candidate=(pref_min, pref_max),
                explanation="Offered salary range is above your maximum preference.",
            ))
        else:
            criteria.append(_crit(
                "salary", "Salary expectations", MEETS if comparable else UNKNOWN,
                requirement=(job_min, job_max), candidate=(pref_min, pref_max),
                explanation="Offered salary is compatible with your preferences." if comparable else "Currency differs; salary was not compared.",
            ))

    # 14. Application deadline / job availability.
    expires = c["expires_at"]
    if isinstance(expires, str):
        try:
            expires = datetime.fromisoformat(expires.replace("Z", "+00:00"))
        except ValueError:
            expires = None
    if expires is not None:
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires < now:
            criteria.append(_crit(
                "deadline", "Application deadline", DOES_NOT_MEET, blocking=True,
                requirement=expires.isoformat(), explanation="The application deadline has passed.",
            ))
        else:
            days_left = (expires - now).days
            criteria.append(_crit(
                "deadline", "Application deadline", MEETS, blocking=False,
                requirement=expires.isoformat(),
                explanation=f"Application deadline is in {days_left} day(s).",
            ))
    else:
        criteria.append(_crit(
            "deadline", "Application deadline", UNKNOWN, requirement="not stated",
            explanation="No application deadline stated.",
        ))

    listing_status = (c["listing_status"] or "active").lower()
    if listing_status in ("expired", "closed", "removed"):
        criteria.append(_crit(
            "availability", "Job availability", DOES_NOT_MEET, blocking=True,
            requirement=listing_status, explanation=f"Listing is marked {listing_status}.",
        ))
    else:
        criteria.append(_crit(
            "availability", "Job availability", MEETS, blocking=False,
            requirement=listing_status, explanation="Listing is active.",
        ))

    # Overall eligibility result.
    blocking_failures = [x for x in criteria if x["blocking"] and x["status"] == DOES_NOT_MEET]
    blocking_unknowns = [x for x in criteria if x["blocking"] and x["status"] == UNKNOWN]
    if blocking_failures:
        status = INELIGIBLE
        explanation = "Not eligible: " + " ".join(x["explanation"] for x in blocking_failures[:3])
    elif blocking_unknowns:
        status = NEEDS_REVIEW
        explanation = "Needs review — essential information is unknown: " + " ".join(
            x["explanation"] for x in blocking_unknowns[:3]
        )
    else:
        status = ELIGIBLE
        unmet_non_blocking = [x for x in criteria if x["status"] == DOES_NOT_MEET]
        if unmet_non_blocking:
            explanation = "Eligible. Note: " + " ".join(x["explanation"] for x in unmet_non_blocking[:2])
        else:
            explanation = "Eligible — all stated mandatory requirements are met."

    important = [x for x in criteria if x["importance"] != "low" and not (
        x["requirement"] in (None, "not specified", "none stated", "unspecified", "not disclosed", "not stated")
        and x["status"] == UNKNOWN
    )]
    considered = important or criteria
    known = sum(1 for x in considered if x["status"] != UNKNOWN)
    confidence = round(known / len(considered), 3) if considered else 0.5
    return {
        "status": status,
        "confidence": confidence,
        "criteria": criteria,
        "blocking_failures": [x["key"] for x in blocking_failures],
        "blocking_unknowns": [x["key"] for x in blocking_unknowns],
        "explanation": explanation,
        "constraints": c,
        "evaluated_at": now.isoformat(),
    }


def job_is_excluded_by_preferences(job, preferences: dict) -> str | None:
    """Return the exclusion reason if a job matches excluded companies/keywords."""
    company = (_get(job, "company") or "").lower()
    title = (_get(job, "title") or "").lower()
    desc = (_get(job, "raw_description") or _get(job, "description") or "").lower()
    for excluded in preferences.get("excluded_companies") or []:
        token = str(excluded).strip().lower()
        if token and (token in company or company == token):
            return f"excluded company: {excluded}"
    for keyword in preferences.get("excluded_keywords") or []:
        token = str(keyword).strip().lower()
        if token and (token in title or token in desc):
            return f"excluded keyword: {keyword}"
    return None


def analyze_skill_gap(job, profile: dict, requirements: list[str] | None = None,
                      constraints: dict | None = None) -> dict:
    c = constraints or extract_job_constraints(job, requirements)
    have = {normalize_skill(s) for s in profile.get("normalized_skills") or profile.get("skills") or []}
    required = [normalize_skill(s) for s in c["required_skills"]]
    preferred = [normalize_skill(s) for s in c["preferred_skills"]]
    matched = [s for s in required if s in have]
    missing = [s for s in required if s not in have]
    preferred_matched = [s for s in preferred if s in have]
    preferred_missing = [s for s in preferred if s not in have]

    # Skills evidenced by existing projects (never added to the resume).
    project_text_parts: list[str] = []
    for p in profile.get("projects") or []:
        if isinstance(p, dict):
            parts = [str(p.get(k) or "") for k in ("name", "description", "summary", "tech_stack", "technologies")]
            flat: list[str] = []
            for part in parts:
                if isinstance(part, list):
                    flat.extend(str(x) for x in part)
                else:
                    flat.append(part)
            project_text_parts.append(" ".join(flat))
        else:
            project_text_parts.append(str(p))
    exp_text_parts: list[str] = []
    for e in profile.get("experience") or []:
        if isinstance(e, dict):
            bullets = e.get("bullets") or []
            if isinstance(bullets, list):
                exp_text_parts.append(" ".join(str(b) for b in bullets))
            exp_text_parts.append(" ".join(str(e.get(k) or "") for k in ("title", "role", "company", "description")))
    project_text = "\n".join(project_text_parts)
    project_skills = [normalize_skill(s) for s in extract_job_skills("", project_text)] if project_text.strip() else []
    # Keep only canonical unique names.
    project_skills = list(dict.fromkeys(project_skills))
    demonstrated = [s for s in project_skills if s in required or s in preferred or s in have]
    experience_skills = [normalize_skill(s) for s in extract_job_skills("", "\n".join(exp_text_parts))] if exp_text_parts else []
    experience_skills = list(dict.fromkeys(experience_skills))
    learnable = [
        {"skill": s, "estimated_time": learnable_period(s)}
        for s in missing + preferred_missing
    ]
    relevant_projects: list[str] = []
    for p in profile.get("projects") or []:
        if isinstance(p, dict):
            pname = str(p.get("name") or p.get("title") or "Project")
            blob = " ".join(str(p.get(k) or "") for k in ("name", "description", "tech_stack"))
        else:
            pname, blob = str(p)[:60], str(p)
        if required or preferred:
            if any(skill.lower() in blob.lower() for skill in required + preferred):
                relevant_projects.append(pname)
        elif profile.get("projects"):
            relevant_projects.append(pname)
    parts = []
    if matched:
        parts.append(f"Matched {len(matched)} of {len(required)} required skills ({', '.join(matched[:6])}).")
    if missing:
        parts.append(f"Missing required skills: {', '.join(missing[:6])}.")
    if preferred_missing:
        parts.append(f"Preferred skills to highlight/learn: {', '.join(preferred_missing[:5])}.")
    if demonstrated:
        parts.append(f"Demonstrated in projects/experience: {', '.join(demonstrated[:6])}.")
    if not parts:
        parts.append("No explicit skill requirements were found in this posting.")
    return {
        "required": required,
        "preferred": preferred,
        "matched": matched,
        "missing": missing,
        "preferred_matched": preferred_matched,
        "preferred_missing": preferred_missing,
        "project_demonstrated": demonstrated,
        "project_skills": project_skills,
        "experience_skills": experience_skills,
        "relevant_projects": relevant_projects,
        "learnable": learnable,
        "explanation": " ".join(parts),
    }


def _role_relevance(job, profile: dict, prefs: dict) -> tuple[float, str]:
    title = (_get(job, "title") or "").lower()
    domain = _get(job, "domain") or "Other"
    pref_domains = [d.lower() for d in (prefs.get("domains") or [])]
    pref_titles = [str(t).lower() for t in (prefs.get("preferred_titles") or [])]
    target_role = (profile.get("target_role") or "").lower()
    title_tokens = {t for t in re.split(r"[^a-z0-9+#]+", title) if len(t) > 1}

    def overlap(a: str, b: str) -> float:
        ta = {t for t in re.split(r"[^a-z0-9+#]+", a.lower()) if len(t) > 1}
        tb = {t for t in re.split(r"[^a-z0-9+#]+", b.lower()) if len(t) > 1}
        if not ta or not tb:
            return 0.0
        return len(ta & tb) / len(ta)

    best_title_overlap = 0.0
    for pt in pref_titles + ([target_role] if target_role else []):
        best_title_overlap = max(best_title_overlap, overlap(title, pt))
    domain_match = domain.lower() in pref_domains if pref_domains else True
    if pref_titles and best_title_overlap >= 0.5:
        return 100.0, f"Title closely matches your preferred role ({best_title_overlap:.0%} overlap)."
    if domain_match and not pref_domains:
        return 95.0, f"Role domain ({domain}) is relevant."
    if domain_match and pref_titles and best_title_overlap > 0:
        return 90.0, f"Role domain ({domain}) and title overlap with your preferences."
    if domain_match:
        return 88.0, f"Role domain ({domain}) matches your preferred domains."
    if best_title_overlap >= 0.5:
        return 80.0, "Title matches your preferred role even though the domain differs."
    if target_role and overlap(title, target_role) >= 0.5:
        return 75.0, "Title overlaps with your resume target role."
    if domain == "Other":
        return 40.0, "Role domain could not be mapped to your preferred domains."
    return 55.0, f"Role domain ({domain}) is outside your preferred domains."


def _experience_score(constraints: dict, profile: dict) -> tuple[float, str]:
    min_years = constraints.get("min_years_experience")
    cand_years = profile.get("years_experience")
    if min_years is not None:
        if cand_years is None:
            return 60.0, "Experience duration unknown; not treated as a failure."
        if cand_years >= min_years:
            return 100.0, f"{cand_years:g} year(s) of experience meets the {min_years:g}-year requirement."
        ratio = cand_years / max(min_years, 1.0)
        score = max(10.0, round(70.0 * ratio, 1))
        return score, f"{cand_years:g} year(s) vs {min_years:g} required."
    if constraints.get("fresher_explicit"):
        if cand_years is None:
            return 60.0, "Fresher role; experience duration unknown."
        return (100.0, "Fresher/entry-level role fits your experience.") if cand_years <= 1.0 else (55.0, "Role targets freshers; you have more experience.")
    if constraints.get("internship"):
        if cand_years is None:
            return 60.0, "Internship; student/fresher status unknown."
        return (100.0, "Internship fits entry-level experience.") if cand_years <= 1.0 else (50.0, "Internship may be below your experience level.")
    return 78.0, "No specific experience requirement stated; treated as compatible."


def _education_score(constraints: dict, profile: dict) -> tuple[float, str]:
    req_rank = constraints.get("degree_rank_required")
    cand_rank = profile.get("degree_level_rank")
    if req_rank:
        if not cand_rank:
            return 60.0, "Degree requirement stated, but education is unknown on the resume."
        if cand_rank >= req_rank:
            return 100.0, "Education meets the stated degree requirement."
        return 20.0, "Education level is below the stated requirement."
    if cand_rank:
        return 85.0, "No specific degree requirement stated; your education is a plus."
    return 60.0, "No degree requirement stated and no education details on the resume."


def _location_score(constraints: dict, profile: dict, prefs: dict, eligibility: dict) -> tuple[float, str]:
    work_mode = constraints.get("work_mode") or "unknown"
    cand_loc = profile.get("location") or prefs.get("candidate_location")
    loc_restriction = constraints.get("location_restriction")
    if work_mode == "remote":
        if loc_restriction:
            if _country_match(cand_loc, loc_restriction):
                return 100.0, f"Remote role open to candidates in {loc_restriction}."
            if prefs.get("willing_to_relocate") is True:
                return 90.0, f"Remote role restricted to {loc_restriction}, and you are willing to relocate."
            if not cand_loc:
                return 55.0, f"Remote role restricted to {loc_restriction}; your location is unknown."
            return 25.0, f"Remote role is restricted to {loc_restriction}."
        return 100.0, "Remote role with no location restriction."
    if work_mode in ("hybrid", "onsite"):
        match = _candidate_location_matches(constraints.get("location"), cand_loc)
        if match is True:
            return 100.0, f"{work_mode.title()} role matches your location."
        if prefs.get("willing_to_relocate") is True:
            return 88.0, f"{work_mode.title()} role in another location; you are willing to relocate."
        if match is False:
            return 35.0, f"{work_mode.title()} role location differs from yours."
        return 60.0, "Location compatibility unknown."
    return 55.0, "Work mode/location not specified."


def _employment_score(constraints: dict, prefs: dict) -> tuple[float, str]:
    emp_type = constraints.get("employment_type") or "unknown"
    pref_types = [str(x).lower() for x in (prefs.get("employment_types") or [])]
    if emp_type == "unknown":
        return 60.0, "Employment type not specified."
    if not pref_types or emp_type in pref_types:
        return 100.0, f"{emp_type.replace('_', ' ').title()} matches your preferences."
    return 25.0, f"{emp_type.replace('_', ' ').title()} is not in your preferred employment types."


def _freshness_score(job, prefs: dict, now: datetime) -> tuple[float, str]:
    posted = _get(job, "posted_at")
    if isinstance(posted, str):
        try:
            posted = datetime.fromisoformat(posted.replace("Z", "+00:00"))
        except ValueError:
            posted = None
    if posted is not None and posted.tzinfo is None:
        posted = posted.replace(tzinfo=timezone.utc)
    expires = _get(job, "expires_at")
    if isinstance(expires, str):
        try:
            expires = datetime.fromisoformat(expires.replace("Z", "+00:00"))
        except ValueError:
            expires = None
    if expires is not None:
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires < now:
            return 0.0, "Listing has expired."
    prioritize_recent = prefs.get("prioritize_recent", True)
    if posted is None:
        return 50.0, "Posting date not provided (not fabricated); freshness unknown."
    age_days = max(0, (now - posted).days)
    freshness_days = int(prefs.get("freshness_days") or 30)
    if not prioritize_recent:
        return 65.0, "Posting is dated; recency prioritization is turned off."
    if age_days <= 7:
        return 100.0, f"Posted {age_days} day(s) ago — very fresh."
    if age_days <= 30:
        return 80.0, f"Posted {age_days} day(s) ago."
    if age_days <= max(freshness_days, 30):
        return 60.0, f"Posted {age_days} day(s) ago."
    if age_days <= settings.JOB_STALE_AFTER_DAYS:
        return 35.0, f"Posted {age_days} day(s) ago — older listing."
    return 15.0, f"Posted {age_days} day(s) ago — stale listing."


def _deadline_urgency(job, now: datetime) -> float:
    expires = _get(job, "expires_at")
    if isinstance(expires, str):
        try:
            expires = datetime.fromisoformat(expires.replace("Z", "+00:00"))
        except ValueError:
            expires = None
    if expires is None:
        return 50.0
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    days = (expires - now).days
    if days < 0:
        return 0.0
    if days <= 3:
        return 100.0
    if days <= 7:
        return 90.0
    if days <= 14:
        return 75.0
    if days <= 30:
        return 60.0
    return 40.0


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


def score_job(
    job,
    profile: dict,
    preferences: dict | None = None,
    *,
    eligibility: dict | None = None,
    now: datetime | None = None,
    requirements: list[str] | None = None,
) -> dict:
    """Compute suitability, priority, classification, breakdown and explanations."""
    prefs = preferences or profile.get("preferences") or effective_preferences(None)
    now = now or datetime.now(timezone.utc)
    eligibility = eligibility or evaluate_eligibility(
        job, profile, prefs, now=now, requirements=requirements
    )
    constraints = eligibility["constraints"]
    gap = analyze_skill_gap(job, profile, requirements, constraints)

    weights_raw = {
        "skill": settings.MATCH_WEIGHT_SKILL,
        "role": settings.MATCH_WEIGHT_ROLE,
        "experience": settings.MATCH_WEIGHT_EXPERIENCE,
        "education": settings.MATCH_WEIGHT_EDUCATION,
        "location": settings.MATCH_WEIGHT_LOCATION,
        "employment": settings.MATCH_WEIGHT_EMPLOYMENT,
        "freshness": settings.MATCH_WEIGHT_FRESHNESS,
    }
    total_w = sum(max(0.0, float(w)) for w in weights_raw.values())
    if total_w <= 0:
        total_w = 1.0
    weights = {k: round(max(0.0, float(v)) / total_w, 4) for k, v in weights_raw.items()}

    required = constraints["required_skills"]
    if required:
        matched_count = len([s for s in required if s in set(gap["matched"])])
        # General skills overlap; partial credit when preferred skills also match.
        skill_base = 100.0 * matched_count / len(required)
        if gap["preferred"]:
            pref_ratio = len(gap["preferred_matched"]) / len(gap["preferred"])
            skill_base = 0.9 * skill_base + 0.1 * (100.0 * pref_ratio)
        skill_score = round(_clamp(skill_base), 1)
        skill_reason = (
            f"Matched {matched_count} of {len(required)} required skills"
            + (f"; missing: {', '.join(gap['missing'][:5])}" if gap["missing"] else ".")
        )
    else:
        skill_score = 50.0
        skill_reason = "No explicit technical skills listed in the posting."

    role_score, role_reason = _role_relevance(job, profile, prefs)
    exp_score, exp_reason = _experience_score(constraints, profile)
    edu_score, edu_reason = _education_score(constraints, profile)
    loc_score, loc_reason = _location_score(constraints, profile, prefs, eligibility)
    emp_score, emp_reason = _employment_score(constraints, prefs)
    fresh_score, fresh_reason = _freshness_score(job, prefs, now)

    components = {
        "skill": {"score": round(skill_score, 1), "weight": weights["skill"], "reason": skill_reason},
        "role": {"score": round(role_score, 1), "weight": weights["role"], "reason": role_reason},
        "experience": {"score": round(exp_score, 1), "weight": weights["experience"], "reason": exp_reason},
        "education": {"score": round(edu_score, 1), "weight": weights["education"], "reason": edu_reason},
        "location": {"score": round(loc_score, 1), "weight": weights["location"], "reason": loc_reason},
        "employment": {"score": round(emp_score, 1), "weight": weights["employment"], "reason": emp_reason},
        "freshness": {"score": round(fresh_score, 1), "weight": weights["freshness"], "reason": fresh_reason},
    }
    for comp in components.values():
        comp["weighted"] = round(comp["score"] * comp["weight"], 2)
    suitability = round(sum(c["weighted"] for c in components.values()), 1)

    # Non-blocking preference mismatches nudge suitability down slightly.
    penalty = 0.0
    for crit in eligibility["criteria"]:
        if crit["status"] == DOES_NOT_MEET and not crit["blocking"] and crit["key"] == "salary":
            penalty += 10.0
    suitability = round(_clamp(suitability - penalty), 1)

    eligibility_status = eligibility["status"]
    if eligibility_status == INELIGIBLE:
        suitability = round(min(suitability, settings.MATCH_INELIGIBLE_CAP), 1)
    classification = classify(suitability, eligibility_status)

    # Priority is a separate metric: suitability + confidence + freshness +
    # deadline urgency + role relevance.
    deadline = _deadline_urgency(job, now)
    confidence = _clamp(float(eligibility["confidence"]) * 100.0)
    priority = (
        0.55 * suitability
        + 0.15 * fresh_score
        + 0.15 * confidence
        + 0.10 * deadline
        + 0.05 * role_score
    )
    if eligibility_status == INELIGIBLE:
        priority = min(priority, 25.0)
    priority = round(_clamp(priority), 1)

    main_reasons = [role_reason, skill_reason, exp_reason, loc_reason]
    # Keep the most decision-relevant reasons, deduplicated.
    deduped_reasons: list[str] = []
    for r in main_reasons:
        if r and r not in deduped_reasons:
            deduped_reasons.append(r)

    breakdown = {
        "weights": weights,
        "components": components,
        "eligibility": {
            "status": eligibility_status,
            "confidence": eligibility["confidence"],
            "explanation": eligibility["explanation"],
            "blocking_failures": eligibility["blocking_failures"],
            "blocking_unknowns": eligibility["blocking_unknowns"],
        },
        "skill_gap": gap,
        "freshness": fresh_score,
        "deadline_urgency": deadline,
        "priority_formula": {
            "suitability": 0.55, "freshness": 0.15, "confidence": 0.15,
            "deadline_urgency": 0.10, "role": 0.05,
        },
        "reasons": deduped_reasons,
        "summary": _summarize(suitability, classification, deduped_reasons),
    }
    return {
        "suitability_score": suitability,
        "priority_score": priority,
        "classification": classification,
        "eligibility_status": eligibility_status,
        "eligibility": eligibility,
        "score_breakdown": breakdown,
        "skill_gap_detail": gap,
        "reasons": deduped_reasons,
        "explanation": breakdown["summary"],
        "evaluated_at": now.isoformat(),
    }


def classify(suitability: float, eligibility_status: str) -> str:
    if eligibility_status == INELIGIBLE:
        return INELIGIBLE_LABEL
    if eligibility_status == NEEDS_REVIEW:
        return NEEDS_REVIEW_LABEL
    if suitability >= settings.MATCH_THRESHOLD_EXCELLENT:
        return EXCELLENT
    if suitability >= settings.MATCH_THRESHOLD_STRONG:
        return STRONG
    if suitability >= settings.MATCH_THRESHOLD_MODERATE:
        return MODERATE
    return LOW


def _summarize(suitability: float, classification: str, reasons: list[str]) -> str:
    reason_text = " ".join(reasons[:3])
    return f"{classification} — suitability {suitability:.1f}%. {reason_text}".strip()


def evaluate_and_score(
    job,
    profile: dict,
    preferences: dict | None = None,
    *,
    now: datetime | None = None,
    requirements: list[str] | None = None,
) -> dict:
    """Convenience: evaluate eligibility then compute scores (single pass)."""
    prefs = preferences or profile.get("preferences") or effective_preferences(None)
    now = now or datetime.now(timezone.utc)
    eligibility = evaluate_eligibility(job, profile, prefs, now=now, requirements=requirements)
    return score_job(job, profile, prefs, eligibility=eligibility, now=now, requirements=requirements)
