"""Personalized job recommendation engine (aggregation Phase 8).

Deliberately separate from:
  * ``JobMatch.match_score``     — the legacy pure skill-overlap score, and
  * ``suitability_score``        — the deterministic eligibility weighting, and
  * the ATS compatibility score  — job-fit against a specific JD.

This engine ranks *which jobs to show the user first*. It consumes the
existing intelligence (ATS engine, requirement matcher, candidate profile,
preferences, eligibility) — never a disconnected re-implementation.

Score = Σ(component weight × normalized component) × 100, deterministic.

Sensitive personal attributes (gender, age, ethnicity, marital status, ...)
are never inputs — by construction the profile fields consumed here are
professional facts only.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.job import Job
from app.models.portal import JobRecommendation
from app.services.ats_engine import analyze_ats_compatibility

logger = logging.getLogger("skillgraph.recommendation")

ALGORITHM_ID = "recommendation-1"

WEIGHTS = {
    "ats_compatibility": 0.35,
    "required_skill_coverage": 0.20,
    "experience_eligibility": 0.15,
    "preference_fit": 0.15,
    "freshness": 0.10,
    "internship_alignment": 0.05,
}

_FRESH_DAYS_FULL = 14.0  # a listing this young scores full freshness


@dataclass
class RecommendationResult:
    score: float
    components: dict[str, float]
    reasons: list[str]
    matched_skills: list[str] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    ats_total: float | None = None
    algorithm: str = ALGORITHM_ID

    def to_dict(self) -> dict:
        return {
            "score": round(self.score, 1),
            "components": {k: round(v, 3) for k, v in self.components.items()},
            "reasons": self.reasons,
            "matched_skills": self.matched_skills,
            "missing_skills": self.missing_skills,
            "warnings": self.warnings,
            "ats_total": self.ats_total,
            "algorithm": self.algorithm,
        }


def _norm_skills(values) -> set[str]:
    from app.agents.skill_agent import normalize_skill

    return {normalize_skill(str(s)) for s in (values or []) if str(s).strip()}


def _location_fit(job: Job, prefs: dict) -> tuple[float, str | None]:
    """Location/work-mode preference fit in [0, 1] with an explanation."""
    work_mode = (job.work_mode or "unknown").lower()
    preferred_modes = {str(m).lower() for m in (prefs.get("work_modes") or [])}
    locations = [str(l).lower() for l in (prefs.get("locations") or []) if str(l).strip()]
    job_loc = (job.normalized_location or job.location or "").lower()
    willing_relocate = bool(prefs.get("willing_to_relocate"))

    mode_fit = 0.6
    mode_reason = None
    if work_mode == "remote":
        mode_fit = 1.0
    elif preferred_modes and work_mode in preferred_modes:
        mode_fit = 1.0
        mode_reason = f"Matches your preferred work mode ({work_mode})"
    elif preferred_modes and work_mode not in preferred_modes:
        mode_fit = 0.35
        mode_reason = f"Work mode is {work_mode}, outside your preferences"

    loc_fit = 0.6
    loc_reason = None
    if work_mode == "remote":
        loc_fit = 1.0
    elif not locations:
        loc_fit = 0.7
    elif any(loc and loc in job_loc for loc in locations):
        loc_fit = 1.0
        loc_reason = "Located in one of your preferred locations"
    elif willing_relocate:
        loc_fit = 0.6
    else:
        loc_fit = 0.2
        loc_reason = "Outside your preferred locations"

    return 0.5 * mode_fit + 0.5 * loc_fit, loc_reason or mode_reason


def _employment_fit(job: Job, prefs: dict) -> tuple[float, str | None]:
    etype = (job.employment_type or "unknown").lower()
    preferred = {str(t).lower() for t in (prefs.get("employment_types") or [])}
    if not preferred:
        return 0.7, None
    if etype in preferred:
        reason = "Employment type matches your preference" if etype != "unknown" else None
        return 1.0, reason
    # Internships are a positive for entry-level candidates even when unnamed.
    if etype == "internship" and "full_time" in preferred:
        experience_years = prefs.get("_candidate_years")
        if isinstance(experience_years, (int, float)) and experience_years <= 1:
            return 0.7, "Internship — relevant for early-career candidates"
    return 0.3, f"Employment type is {etype}, outside your preferences"


def _freshness(job: Job, now: datetime) -> float:
    posted = job.posted_at
    if posted is None:
        return 0.55  # unknown freshness: neutral-ish, never invented
    if posted.tzinfo is None:
        from datetime import timezone as _tz

        posted = posted.replace(tzinfo=_tz.utc)
    age_days = max(0.0, (now - posted).total_seconds() / 86400.0)
    return max(0.0, min(1.0, 1.0 - age_days / _FRESH_DAYS_FULL))


async def compute_recommendation(
    job: Job,
    profile: dict,
    prefs: dict,
    *,
    ats_total: float | None = None,
    ats_result=None,
    eligibility: dict | None = None,
    now: datetime | None = None,
) -> RecommendationResult:
    """Compute the deterministic personalized recommendation for one job."""
    now = now or datetime.now(timezone.utc)
    reasons: list[str] = []
    warnings: list[str] = []

    resume_skills = _norm_skills(profile.get("normalized_skills") or profile.get("skills"))
    stored = job.structured_requirements if isinstance(job.structured_requirements, dict) else {}
    jd_required = _norm_skills(stored.get("required_skills") or stored.get("skills"))
    jd_preferred = _norm_skills(stored.get("preferred_skills") or [])
    matched = sorted(resume_skills & jd_required)
    missing = sorted(jd_required - resume_skills)
    matched_preferred = sorted(resume_skills & jd_preferred)

    # 1) ATS compatibility (normalized). Falls back to skill coverage when
    # the ATS engine did not run — never fabricated.
    if ats_total is not None:
        ats_component = max(0.0, min(1.0, ats_total / 100.0))
        if ats_total >= 70:
            reasons.append(f"Strong job-specific ATS compatibility ({ats_total:.0f}/100)")
        elif ats_total < 40:
            warnings.append(f"Low job-specific ATS compatibility ({ats_total:.0f}/100)")
    else:
        ats_component = (len(matched) / len(jd_required)) if jd_required else 0.5
    if matched:
        reasons.append(
            f"Matches {len(matched)} required skill(s): {', '.join(matched[:6])}"
            + ("…" if len(matched) > 6 else "")
        )
    elif jd_required:
        warnings.append("No required skills of this job appear on your resume")

    # 2) Required skill coverage (incl. preferred as a small bonus signal).
    coverage = (len(matched) / len(jd_required)) if jd_required else 0.5
    if matched_preferred:
        coverage = min(1.0, coverage + 0.05 * len(matched_preferred))
        reasons.append(
            f"Also covers preferred skills: {', '.join(sorted(matched_preferred)[:4])}"
        )

    # 3) Experience eligibility from the deterministic eligibility result.
    exp_component = 0.6
    if eligibility is not None:
        status = (eligibility.get("status") or "").lower()
        if status == "eligible":
            exp_component = 1.0
        elif status == "needs_review":
            exp_component = 0.6
            warnings.append("Eligibility needs review — verify the requirements yourself")
        elif status == "ineligible":
            exp_component = 0.1
            warnings.append("Marked ineligible against this job's stated criteria")
    else:
        years = profile.get("years_experience")
        min_years = (stored.get("experience") or {}).get("min_years")
        if isinstance(years, (int, float)) and isinstance(min_years, (int, float)):
            ratio = years / max(1.0, float(min_years))
            exp_component = min(1.0, ratio)
            if ratio < 0.6:
                warnings.append(f"{years} years vs {min_years}+ years required")

    # 4) Preference fit (location/work-mode + employment type).
    prefs = dict(prefs or {})
    prefs["_candidate_years"] = profile.get("years_experience")
    loc_fit, loc_reason = _location_fit(job, prefs)
    emp_fit, emp_reason = _employment_fit(job, prefs)
    preference_component = 0.6 * loc_fit + 0.4 * emp_fit
    if loc_reason:
        reasons.append(loc_reason)
    if emp_reason:
        reasons.append(emp_reason)

    # 5) Freshness.
    fresh = _freshness(job, now)
    if fresh >= 0.9:
        reasons.append("Posted recently")

    # 6) Internship alignment.
    internship_component = 0.5
    etype = (job.employment_type or "").lower()
    if etype == "internship":
        internship_component = 1.0
        if isinstance(profile.get("years_experience"), (int, float)) and profile["years_experience"] <= 2:
            reasons.append("Internship well-aligned with an early-career profile")
    elif etype == "full_time":
        internship_component = 0.8

    components = {
        "ats_compatibility": ats_component,
        "required_skill_coverage": coverage,
        "experience_eligibility": exp_component,
        "preference_fit": preference_component,
        "freshness": fresh,
        "internship_alignment": internship_component,
    }
    score = sum(WEIGHTS[k] * v for k, v in components.items()) * 100.0

    ats_match = ats_result
    return RecommendationResult(
        score=max(0.0, min(100.0, score)),
        components=components,
        reasons=reasons,
        matched_skills=matched,
        missing_skills=missing,
        warnings=warnings,
        ats_total=ats_total,
        algorithm=ALGORITHM_ID,
    )


async def run_ats_for_job(
    parsed_resume: dict,
    job: Job,
    preferences: dict | None = None,
) -> tuple[float | None, object | None]:
    """Deterministic ATS compatibility for a catalog job (no LLM, no semantic
    network calls — safe inside sync loops). Returns (total, analysis|None)."""
    try:
        analysis = await analyze_ats_compatibility(
            parsed_resume,
            job.title or "",
            job.raw_description or "",
            existing_structured=job.structured_requirements,
            use_llm=False,
            use_semantic=False,
            preferences=preferences,
        )
        return analysis.total, analysis
    except Exception as exc:  # noqa: BLE001 — ATS is additive to ranking
        logger.warning("ATS analysis failed for job %s: %s", job.id, type(exc).__name__)
        return None, None


async def persist_recommendation(
    db: AsyncSession,
    *,
    user_id: str,
    job: Job,
    result: RecommendationResult,
    now: datetime | None = None,
) -> JobRecommendation:
    """Upsert one JobRecommendation row (idempotent per user+job)."""
    now = now or datetime.now(timezone.utc)
    row = (await db.execute(
        select(JobRecommendation).where(
            JobRecommendation.user_id == user_id, JobRecommendation.job_id == job.id
        )
    )).scalar_one_or_none()
    if row is None:
        row = JobRecommendation(user_id=user_id, job_id=job.id)
        db.add(row)
    row.score = round(result.score, 2)
    row.ats_total = result.ats_total
    row.algorithm = result.algorithm
    row.reasons = {"items": result.reasons, "components": {
        k: round(v, 3) for k, v in result.components.items()
    }}
    row.matched_skills = {"items": result.matched_skills}
    row.missing_skills = {"items": result.missing_skills}
    row.warnings = {"items": result.warnings}
    row.status = "active"
    row.updated_at = now
    return row


def recommendation_to_dict(row: JobRecommendation) -> dict:
    return {
        "recommendation_id": str(row.id),
        "job_id": str(row.job_id),
        "score": row.score,
        "ats_total": row.ats_total,
        "algorithm": row.algorithm,
        "reasons": (row.reasons or {}).get("items", []),
        "components": (row.reasons or {}).get("components", {}),
        "matched_skills": (row.matched_skills or {}).get("items", []),
        "missing_skills": (row.missing_skills or {}).get("items", []),
        "warnings": (row.warnings or {}).get("items", []),
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
