"""Shared matching service used by the sync route AND the Celery task.

Legacy behavior is preserved:
  * `JobMatch.match_score` stays the pure skill-overlap score from the
    matching graph (`run_matching`).
  * Response payloads keep their existing keys.

Phase 3 additions (all stored alongside the legacy fields):
  * suitability_score / priority_score / classification / eligibility_status
  * transparent score_breakdown (weights, component scores, eligibility, gaps)
  * a persisted JobEligibility row per user/job.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.job_agent import score_match
from app.graph.match_runner import run_matching
from app.agents.job_agent import extract_job_skills
from app.models.job import Job, JobEligibility, JobMatch
from app.models.resume import Resume
from app.services.analysis import ResumeNotFoundError
from app.services.eligibility import evaluate_and_score
from app.services.preferences import effective_preferences, get_preferences
from app.services.profile import extract_candidate_profile


class JobNotFoundError(ValueError):
    pass


def job_requirements(job: Job) -> list[str]:
    stored = (job.structured_requirements or {}).get("skills")
    if stored:
        return list(stored)
    return extract_job_skills(job.title or "", job.raw_description or "")


def parsed_resume_dict(parsed) -> dict:
    """Return parsed_json as a dict even if legacy rows stored a JSON string."""
    if isinstance(parsed, dict):
        return parsed
    if isinstance(parsed, str):
        try:
            value = json.loads(parsed)
            return value if isinstance(value, dict) else {}
        except ValueError:
            return {}
    return {}


async def persist_job_evaluation(
    session: AsyncSession,
    *,
    user_id: str,
    job: Job,
    profile: dict,
    preferences: dict,
    resume_skills: list[str],
    legacy: dict | None = None,
    now: datetime | None = None,
    requirements: list[str] | None = None,
) -> tuple[JobMatch, dict, bool]:
    """Evaluate one job and upsert JobMatch + JobEligibility.

    Returns (match, advanced_result, created).
    """
    now = now or datetime.now(timezone.utc)
    reqs = list(requirements) if requirements is not None else job_requirements(job)

    if legacy is None:
        legacy_score, legacy_reasons, legacy_gap = score_match(resume_skills, reqs)
    else:
        legacy_score = legacy.get("match_score", 0.0)
        legacy_reasons = dict(legacy.get("match_reasons") or {})
        legacy_gap = dict(legacy.get("skill_gap") or {})

    advanced = evaluate_and_score(job, profile, preferences, now=now, requirements=reqs)

    existing = (await session.execute(
        select(JobMatch)
        .where(JobMatch.user_id == user_id, JobMatch.job_id == job.id)
        .limit(1)
    )).scalar_one_or_none()
    if existing is None:
        match = JobMatch(user_id=user_id, job_id=job.id)
        session.add(match)
        created = True
    else:
        match = existing
        created = False
    match.match_score = legacy_score
    match.match_reasons = legacy_reasons
    # Keep the legacy dict shape ({"missing": [...]}) while the richer skill
    # gap lives in score_breakdown["skill_gap"].
    match.skill_gap = legacy_gap
    match.suitability_score = advanced["suitability_score"]
    match.priority_score = advanced["priority_score"]
    match.classification = advanced["classification"]
    match.eligibility_status = advanced["eligibility_status"]
    match.score_breakdown = advanced["score_breakdown"]
    match.evaluated_at = now
    match.updated_at = now

    elig = (await session.execute(
        select(JobEligibility).where(
            JobEligibility.user_id == user_id, JobEligibility.job_id == job.id
        )
    )).scalar_one_or_none()
    if elig is None:
        elig = JobEligibility(user_id=user_id, job_id=job.id, status=advanced["eligibility_status"])
        session.add(elig)
    elig.status = advanced["eligibility_status"]
    elig.confidence = float(advanced["eligibility"].get("confidence") or 0.0)
    elig.criteria = advanced["eligibility"].get("criteria")
    elig.explanation = advanced["eligibility"].get("explanation")
    elig.evaluated_at = now

    await session.flush()
    return match, advanced, created


async def run_and_persist_matches(
    session: AsyncSession,
    *,
    user_id: str,
    resume_id: str,
    job_id: str | None = None,
    top_n: int = 20,
) -> dict:
    """Score jobs via the match graph and refresh persisted JobMatches.

    Returns {"matches": [...], "count": n} with JSON-serializable dicts.
    """
    result = await session.execute(
        select(Resume).where(Resume.id == resume_id, Resume.user_id == user_id)
    )
    resume = result.scalar_one_or_none()
    if resume is None:
        raise ResumeNotFoundError(resume_id)
    if not resume.parsed_json:
        from app.services.analysis import ResumeNotParsedError

        raise ResumeNotParsedError(resume_id)

    parsed = parsed_resume_dict(resume.parsed_json)
    resume_skills = parsed.get("skills", [])
    pref_row = await get_preferences(session, user_id)
    prefs = effective_preferences(pref_row)
    profile = extract_candidate_profile(parsed, prefs)
    now = datetime.now(timezone.utc)

    job_query = select(Job)
    if job_id:
        job_query = job_query.where(Job.id == job_id)
    jobs = (await session.execute(job_query)).scalars().all()
    if job_id and not jobs:
        raise JobNotFoundError(job_id)

    job_inputs = [{"job_id": str(j.id), "requirements": job_requirements(j)} for j in jobs]
    jobs_meta = {
        str(j.id): {"title": j.title, "company": j.company, "location": j.location}
        for j in jobs
    }
    scored = await run_matching(
        user_id, str(resume.id), resume_skills, job_inputs, top_n, jobs_meta=jobs_meta
    )

    by_id = {str(j.id): j for j in jobs}
    matches = []
    for s in scored:
        reasons = dict(s.get("match_reasons") or {})
        if s.get("rank") is not None:
            reasons["rank"] = s["rank"]
        job = by_id[s["job_id"]]
        match, advanced, _created = await persist_job_evaluation(
            session,
            user_id=user_id,
            job=job,
            profile=profile,
            preferences=prefs,
            resume_skills=resume_skills,
            legacy={
                "match_score": s["match_score"],
                "match_reasons": reasons,
                "skill_gap": s["skill_gap"],
            },
            now=now,
            requirements=job_requirements(job),
        )
        matched = reasons.get("matched", [])
        total = reasons.get("total_required", 0)
        matches.append({
            "job_id": s["job_id"],
            "title": job.title,
            "company": job.company,
            "match_score": s["match_score"],
            "rank": s.get("rank"),
            "match_reasons": [f"{len(matched)} of {total} required skills matched"]
            + [f"Matched: {m}" for m in matched],
            "skill_gap": list((s.get("skill_gap", {}) or {}).get("missing", [])),
            # Phase 3 additive fields
            "suitability_score": advanced["suitability_score"],
            "priority_score": advanced["priority_score"],
            "classification": advanced["classification"],
            "eligibility_status": advanced["eligibility_status"],
            "score_breakdown": advanced["score_breakdown"],
            "explanation": advanced["explanation"],
        })
    await session.flush()
    return {"matches": matches, "count": len(matches)}
