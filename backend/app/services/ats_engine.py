"""Job-specific ATS compatibility engine (resume-intelligence Phase 6).

Deterministic, explainable, evidence-based. Compares a parsed resume with
one job description and returns a 0-100 score with a per-category weighted
breakdown (weights validated by app.services.scoring) plus per-requirement
match evidence. LLM output is never the score's basis: the engine is fully
computable without any LLM.

Default weights (configurable via ATS_WEIGHTS_JSON):
  required_skills 30 | preferred_skills 10 | experience 20 |
  responsibilities 15 | education 10 | projects 10 | keywords 5
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.config import settings
from app.services.jd_parser import parse_job_description, requirements_from_job
from app.services.profile import extract_candidate_profile
from app.services.requirement_matcher import (
    MATCH_SCORES,
    ResumeEvidenceIndex,
    RequirementMatch,
    match_requirement,
)
from app.services.scoring import WeightedResult, parse_weights_from_env, weighted_total

ALGORITHM_ID = "ats-compatibility-1"

CATEGORY_LABELS = {
    "required_skills": "Required skills match",
    "preferred_skills": "Preferred skills match",
    "experience": "Relevant experience",
    "responsibilities": "Job responsibilities alignment",
    "education": "Education and qualifications",
    "projects": "Relevant projects",
    "keywords": "Keyword/context alignment",
}

DEFAULT_WEIGHTS = {
    "required_skills": 30.0,
    "preferred_skills": 10.0,
    "experience": 20.0,
    "responsibilities": 15.0,
    "education": 10.0,
    "projects": 10.0,
    "keywords": 5.0,
}


def ats_weights() -> dict[str, float]:
    return parse_weights_from_env(settings.ATS_WEIGHTS_JSON, CATEGORY_LABELS, DEFAULT_WEIGHTS)


@dataclass
class ATSAnalysis:
    total: float
    breakdown: WeightedResult
    requirement_matches: list[RequirementMatch]
    missing_required: list[str]
    missing_preferred: list[str]
    warnings: list[str]

    def to_dict(self) -> dict:
        return {
            "total": round(self.total, 1),
            "breakdown": self.breakdown.to_dict(),
            "requirement_matches": [m.to_dict() for m in self.requirement_matches],
            "missing_required": self.missing_required,
            "missing_preferred": self.missing_preferred,
            "warnings": self.warnings,
        }


async def _build_semantic_fn(index: ResumeEvidenceIndex, queries: list[str]):
    """Precompute two batched embedding passes (resume lines + JD queries)
    and return a fast in-memory semantic locator (cosine similarity), or
    None when embeddings are unavailable. Uses the existing Ollama embedding
    infrastructure — no new vector store, no per-query network calls, never
    blocks the event loop.
    """
    try:
        import numpy as np

        from app.rag.embeddings import ollama_embed
    except Exception:  # noqa: BLE001 — semantic layer optional
        return None

    lines: list[tuple[str, str]] = []
    for zone in ("experience", "projects"):
        text = index.experience_text if zone == "experience" else index.project_text
        for line in text.split("\n"):
            line = line.strip()
            if len(line) > 25:
                lines.append((zone, line))
    if not lines or not queries:
        return None

    try:
        texts = [t for _, t in lines]
        vectors = np.asarray(await ollama_embed(texts), dtype=float)
        qvectors = np.asarray(await ollama_embed(queries), dtype=float)
        if vectors.size == 0 or qvectors.size == 0:
            return None
        norms = np.linalg.norm(vectors, axis=1)
        norms[norms == 0] = 1.0
        vectors = vectors / norms[:, None]
        qnorms = np.linalg.norm(qvectors, axis=1)
        qnorms[qnorms == 0] = 1.0
        qvectors = qvectors / qnorms[:, None]
        sims_by_query = qvectors @ vectors.T  # (n_queries, n_lines)
    except Exception:  # noqa: BLE001 — Ollama down: deterministic path only
        return None

    query_index = {q: i for i, q in enumerate(queries)}

    def semantic_fn(query: str) -> list[tuple[str, str, float]]:
        row = sims_by_query[query_index.get(query)]
        if row is None:
            return []
        ranked = sorted(zip(lines, row), key=lambda p: -float(p[1]))[:5]
        return [(zone, text, float(sim)) for (zone, text), sim in ranked if sim > 0.3]

    return semantic_fn


def _experience_score(
    index: ResumeEvidenceIndex,
    jd: dict,
    profile: dict,
    requirement_matches: list[RequirementMatch],
) -> tuple[float, list[str], list[str]]:
    details: list[str] = []
    warnings: list[str] = []
    years = profile.get("years_experience")
    min_years = (jd.get("experience") or {}).get("min_years")

    score = 0.0
    if years is not None:
        if min_years is None:
            # No stated requirement: reward demonstrable experience lightly.
            score = 0.7 if years > 0 else 0.5
            details.append("No explicit experience requirement stated")
            if years > 0:
                details.append(f"{years} years of dated experience found")
        else:
            ratio = years / max(1.0, float(min_years))
            score = min(1.0, ratio)
            if ratio >= 1.0:
                details.append(f"{years} years meets the {min_years}+ years requirement")
            elif ratio >= 0.6:
                score = max(score, 0.55)
                warnings.append(f"{years} years vs {min_years}+ required — close but below the bar")
            else:
                warnings.append(f"{years} years vs {min_years}+ years required")
    else:
        score = 0.4
        warnings.append("Experience could not be determined from dates — add clear date ranges")

    # Relevant-domain evidence: matched requirement count feeds relevance.
    strong = sum(1 for m in requirement_matches if m.status in ("exact_match", "strong_contextual_match"))
    total_reqs = max(1, len(requirement_matches))
    relevance = min(1.0, strong / max(1, min(8, total_reqs)))
    score = 0.6 * score + 0.4 * relevance
    return min(1.0, score), details, warnings


def _responsibilities_score(
    jd: dict,
    index: ResumeEvidenceIndex,
) -> tuple[float, list[str], list[str]]:
    details: list[str] = []
    warnings: list[str] = []
    responsibilities = jd.get("responsibilities") or []
    if not responsibilities:
        return 0.5, ["No explicit responsibilities in the JD"], []
    aligned = 0
    evidence_examples: list[str] = []
    for resp in responsibilities:
        coverage_tokens = [t for t in re.findall(r"[a-z0-9+#.]{3,}", resp.lower())]
        best = 0.0
        for line in index.full_text.split("\n"):
            if not line.strip():
                continue
            line_l = line.lower()
            hits = sum(1 for t in coverage_tokens if t in line_l)
            cov = hits / max(1, len(coverage_tokens))
            if cov > best:
                best = cov
        if best >= 0.45:
            aligned += 1
            if len(evidence_examples) < 3:
                evidence_examples.append(resp[:120])
    score = aligned / len(responsibilities)
    if aligned:
        details.append(f"{aligned}/{len(responsibilities)} responsibilities backed by resume evidence")
    else:
        warnings.append("Resume shows little alignment with listed responsibilities")
    return min(1.0, score), details, warnings


def _education_score(jd: dict, index: ResumeEvidenceIndex) -> tuple[float, list[str], list[str]]:
    details: list[str] = []
    warnings: list[str] = []
    jd_edu = jd.get("education") or []
    jd_certs = jd.get("certifications") or []
    if not jd_edu and not jd_certs:
        return 0.75, ["No explicit education requirement in the JD"], []
    resume_edu = index.education_text.lower()
    resume_certs = index.certification_text.lower()
    checks = 0
    passed = 0
    for req in jd_edu:
        checks += 1
        tokens = [t for t in re.findall(r"[a-z0-9.+#]{3,}", req.lower()) if t not in
                  {"years", "experience", "degree", "equivalent", "field", "related"}]
        hits = sum(1 for t in tokens if t in resume_edu)
        if tokens and hits / len(tokens) >= 0.5:
            passed += 1
    for cert in jd_certs:
        checks += 1
        tokens = [t for t in re.findall(r"[a-z0-9.+#]{3,}", cert.lower())]
        hits = sum(1 for t in tokens if t in resume_certs)
        if tokens and hits / len(tokens) >= 0.4:
            passed += 1
    if not checks:
        return 0.6, [], []
    score = passed / checks
    if score < 1.0:
        warnings.append("Not all stated education/certification requirements are evidenced")
    else:
        details.append("Education/certification requirements evidenced")
    return score, details, warnings


def _projects_score(
    jd: dict,
    index: ResumeEvidenceIndex,
    requirement_matches: list[RequirementMatch],
) -> tuple[float, list[str], list[str]]:
    details: list[str] = []
    warnings: list[str] = []
    if not index.project_text.strip():
        warnings.append("No projects on the resume")
        return 0.5, details, warnings
    project_matches = [m for m in requirement_matches if m.evidence_kind == "project"]
    jd_skills = (jd.get("required_skills") or []) + (jd.get("preferred_skills") or [])
    if not jd_skills:
        return 0.6, ["JD lists no discrete skills to relate projects to"], []
    relevant = sum(1 for s in jd_skills if s in index.project_text.lower())
    score = min(1.0, 0.3 + 0.7 * (relevant / len(jd_skills)))
    if project_matches:
        details.append(f"{len(project_matches)} JD requirements evidenced in projects")
    if relevant:
        details.append(f"{relevant}/{len(jd_skills)} JD skills appear in project work")
    else:
        warnings.append("Projects do not touch the JD's key skills")
    return min(1.0, score), details, warnings


def _keywords_score(jd: dict, index: ResumeEvidenceIndex) -> tuple[float, list[str], list[str]]:
    details: list[str] = []
    warnings: list[str] = []
    jd_text = " ".join([
        jd.get("title") or "", " ".join(jd.get("responsibilities") or []),
    ]).lower()
    tokens = {t for t in re.findall(r"[a-z0-9+#.]{3,}", jd_text)
              if t not in {"and", "the", "for", "with", "you", "your", "will", "our", "are", "role"}}
    if not tokens:
        return 0.5, ["JD text too thin for keyword alignment"], []
    resume_l = index.full_text.lower()
    hits = sum(1 for t in tokens if t in resume_l)
    score = hits / len(tokens)
    if score >= 0.5:
        details.append(f"{hits}/{len(tokens)} JD context terms appear in the resume")
    else:
        warnings.append("Resume wording differs from the JD's terminology")
    return min(1.0, score), details, warnings


async def analyze_ats_compatibility(
    parsed_resume: dict,
    job_title: str,
    job_description: str,
    *,
    existing_structured: dict | None = None,
    use_llm: bool = True,
    use_semantic: bool = True,
    preferences: dict | None = None,
) -> ATSAnalysis:
    """Score one resume against one job description. Deterministic core."""
    jd = await parse_job_description(
        job_title or "", job_description or "",
        existing_structured=existing_structured, use_llm=use_llm,
    )

    index = ResumeEvidenceIndex.from_parsed(parsed_resume)
    profile = extract_candidate_profile(parsed_resume, preferences)

    all_reqs = list(dict.fromkeys(
        [str(r) for r in (jd.get("required_skills") or [])]
        + [str(r) for r in (jd.get("preferred_skills") or [])]
    ))
    semantic_fn = await _build_semantic_fn(index, all_reqs) if use_semantic else None

    matches: list[RequirementMatch] = []
    seen: set[str] = set()
    warnings: list[str] = []
    for req in jd.get("required_skills") or []:
        if req in seen:
            continue
        seen.add(req)
        matches.append(match_requirement(req, index, semantic_fn=semantic_fn))
    preferred: list[RequirementMatch] = []
    for req in jd.get("preferred_skills") or []:
        if req in seen:
            continue
        seen.add(req)
        preferred.append(match_requirement(req, index, semantic_fn=semantic_fn))

    # Duplicate keyword guard: each requirement scored once (seen set above).
    all_matches = matches + preferred

    required_score = (
        sum(MATCH_SCORES[m.status] for m in matches) / len(matches) if matches else 0.0
    )
    if not matches:
        warnings.append("JD lists no identifiable required skills — required-skills score is neutral-zero")

    preferred_score = (
        sum(MATCH_SCORES[m.status] for m in preferred) / len(preferred) if preferred else 0.5
    )
    if not preferred:
        details_pref = ["No preferred skills listed in the JD — neutral 0.5"]
    else:
        details_pref = [f"{sum(1 for m in preferred if m.status == 'exact_match')} of {len(preferred)} preferred skills matched exactly"]

    exp_score, exp_details, exp_warnings = _experience_score(index, jd, profile, all_matches)
    resp_score, resp_details, resp_warnings = _responsibilities_score(jd, index)
    edu_score, edu_details, edu_warnings = _education_score(jd, index)
    proj_score, proj_details, proj_warnings = _projects_score(jd, index, all_matches)
    kw_score, kw_details, kw_warnings = _keywords_score(jd, index)

    warnings.extend(exp_warnings + resp_warnings + edu_warnings + proj_warnings + kw_warnings)
    for m in all_matches:
        warnings.extend(m.warnings)

    scores = {
        "required_skills": required_score,
        "preferred_skills": preferred_score,
        "experience": exp_score,
        "responsibilities": resp_score,
        "education": edu_score,
        "projects": proj_score,
        "keywords": kw_score,
    }
    details = {
        "required_skills": [f"{sum(1 for m in matches if m.status == 'exact_match')} of {len(matches)} required skills matched exactly"],
        "preferred_skills": details_pref,
        "experience": exp_details,
        "responsibilities": resp_details,
        "education": edu_details,
        "projects": proj_details,
        "keywords": kw_details,
    }
    cat_warnings = {
        "required_skills": [],
        "preferred_skills": [],
        "experience": exp_warnings,
        "responsibilities": resp_warnings,
        "education": edu_warnings,
        "projects": proj_warnings,
        "keywords": kw_warnings,
    }
    breakdown = weighted_total(
        scores=scores, weights=ats_weights(), labels=CATEGORY_LABELS,
        details=details, warnings=cat_warnings, algorithm=ALGORITHM_ID,
    )

    missing_required = [m.requirement for m in matches if m.status in ("missing", "insufficient_evidence")]
    missing_preferred = [m.requirement for m in preferred if m.status in ("missing", "insufficient_evidence")]

    return ATSAnalysis(
        total=breakdown.total,
        breakdown=breakdown,
        requirement_matches=all_matches,
        missing_required=missing_required,
        missing_preferred=missing_preferred,
        warnings=warnings,
    )
