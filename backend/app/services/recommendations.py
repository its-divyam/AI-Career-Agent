"""Evidence-based recommendation engine (resume-intelligence Phase 8).

Every recommendation cites real findings from the resume/JD analysis.
Rules of the road:
  * never suggest adding a skill the candidate does not possess — unknown
    skills are framed as "develop", known-but-hidden ones as "present better";
  * every item names its evidence, section and expected benefit;
  * deterministic priorities (critical > high > medium > low).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas.resume_canonical import CanonicalResume
from app.services.ats_engine import ATSAnalysis
from app.services.quality_engine import WeightedResult

PRIORITIES = ("critical", "high", "medium", "low")

_QUANT_RE = re.compile(r"\d+\s?(?:%|percent|k\b|m\b|x\b|users|records|ms|qps|rps|lpa|₹|\$)", re.IGNORECASE)
_ACTION_VERB_RE = re.compile(
    r"^\s*(built|developed|designed|implemented|led|created|improved|reduced|increased|"
    r"automated|launched|migrated|optimized|delivered|architected|integrated|deployed|"
    r"managed|owned|scaled|shipped|analyzed|researched|mentored|streamlined)\b",
    re.IGNORECASE,
)


@dataclass
class Recommendation:
    issue: str
    importance: str  # critical | high | medium | low
    explanation: str
    evidence: str | None
    suggested_correction: str
    expected_benefit: str
    section: str | None

    def to_dict(self) -> dict:
        return {
            "issue": self.issue,
            "importance": self.importance,
            "explanation": self.explanation,
            "evidence": self.evidence,
            "suggested_correction": self.suggested_correction,
            "expected_benefit": self.expected_benefit,
            "section": self.section,
        }


def _order(item: Recommendation) -> tuple[int, int]:
    return (PRIORITIES.index(item.importance), 0)


def _from_quality_issues(resume: CanonicalResume, quality: WeightedResult) -> list[Recommendation]:
    out: list[Recommendation] = []
    for issue in quality.issues:
        importance = {"critical": "critical", "high": "high", "medium": "medium",
                      "low": "low", "info": "low"}.get(issue["severity"], "low")
        out.append(Recommendation(
            issue=issue["message"],
            importance=importance,
            explanation=issue["message"] + (f" (field: {issue['field']})" if issue.get("field") else ""),
            evidence=None,
            suggested_correction=issue.get("suggestion") or "Review and correct this field",
            expected_benefit="Improves parsing reliability and recruiter reachability",
            section=issue.get("field"),
        ))
    return out


def _hidden_skills(resume: CanonicalResume) -> list[Recommendation]:
    """Skills demonstrated in prose but missing from the listed skills section."""
    out: list[Recommendation] = []
    listed = {
        s.canonical_name for s in resume.skills_detailed
        if s.evidence_kind == "explicit_listed"
    }
    for s in resume.skills_detailed:
        if s.evidence_kind in ("experience", "project") and s.canonical_name not in listed:
            out.append(Recommendation(
                issue=f"{s.canonical_name} is demonstrated but not listed in your skills section",
                importance="medium",
                explanation=(
                    f"'{s.canonical_name}' appears in your "
                    f"{s.evidence_kind} content ({s.source_section or 'body'}) but not in a skills list, "
                    "so keyword-driven ATS filters may miss it."
                ),
                evidence=s.source_text,
                suggested_correction=f"Add '{s.canonical_name}' to your skills section.",
                expected_benefit="Improves keyword screening pass rate",
                section="skills",
            ))
    return out


def _weak_bullets(resume: CanonicalResume) -> list[Recommendation]:
    out: list[Recommendation] = []
    for e in resume.experience_detailed:
        if not e.bullets:
            continue
        weak = [b for b in e.bullets if not _ACTION_VERB_RE.search(b) or not _QUANT_RE.search(b)]
        if weak:
            out.append(Recommendation(
                issue=f"Strengthen {len(weak)} achievement bullet(s) in '{e.title or 'a role'}'",
                importance="high" if len(weak) == len(e.bullets) else "medium",
                explanation="Bullets without action verbs or measurable outcomes read as duties, not achievements.",
                evidence=weak[0][:200],
                suggested_correction=(
                    "Rewrite as: action verb + what you built + measurable result "
                    "(e.g. 'Reduced query latency 40% by adding caching for 5K daily users')."
                ),
                expected_benefit="Stronger impact signal for recruiters and ATS achievement parsing",
                section="experience",
            ))
            break
    for p in resume.projects_detailed:
        if p.description and not _QUANT_RE.search(p.description) and not p.outcomes:
            out.append(Recommendation(
                issue=f"Add measurable outcomes to project '{p.name or 'untitled'}'",
                importance="medium",
                explanation="Projects without outcomes don't demonstrate effectiveness.",
                evidence=(p.description or "")[:200],
                suggested_correction="Add scale/impact: users served, data size, accuracy, latency, adoption.",
                expected_benefit="Makes project evidence concrete for job-specific matching",
                section="projects",
            ))
            break
    return out


def _jd_recommendations(analysis: ATSAnalysis) -> list[Recommendation]:
    out: list[Recommendation] = []
    for m in analysis.requirement_matches:
        if m.status == "missing":
            is_required = m.requirement in analysis.missing_required
            out.append(Recommendation(
                issue=(
                    f"{'Required' if is_required else 'Preferred'} skill not evidenced: {m.requirement}"
                ),
                importance="high" if is_required else "medium",
                explanation=(
                    "The job description lists this as a "
                    f"{'mandatory requirement' if is_required else 'nice-to-have'} and your resume has no "
                    "supporting evidence for it. This is a genuine gap to develop — do not claim it "
                    "without real experience."
                ),
                evidence=None,
                suggested_correction=(
                    f"Build concrete experience with {m.requirement} (course project, contribution, "
                    "or work assignment) before adding it to your resume."
                ),
                expected_benefit="Closes a scored requirement gap honestly",
                section="skills",
            ))
        elif m.status == "insufficient_evidence":
            out.append(Recommendation(
                issue=f"Requirement needs clearer evidence: {m.requirement}",
                importance="medium",
                explanation="An ambiguous term matched your resume but the evidence is too thin to score.",
                evidence=m.evidence_text,
                suggested_correction=f"Mention {m.requirement} explicitly with a concrete example.",
                expected_benefit="Converts an unverifiable claim into scored evidence",
                section=None,
            ))
        elif m.status == "partial_match":
            out.append(Recommendation(
                issue=f"Partial evidence for requirement: {m.requirement}",
                importance="medium",
                explanation="Related experience exists but doesn't directly demonstrate this requirement.",
                evidence=m.evidence_text,
                suggested_correction=(
                    f"Make the connection explicit: name {m.requirement} in the bullet describing this work."
                ),
                expected_benefit="Upgrades a partial match to a full match in ATS scoring",
                section=m.evidence_section,
            ))
    return out


def generate_recommendations(
    resume: CanonicalResume,
    quality: WeightedResult,
    analysis: ATSAnalysis | None = None,
) -> list[dict]:
    """Merge recommendation sources, prioritize, and serialize."""
    items: list[Recommendation] = []
    items.extend(_from_quality_issues(resume, quality))
    items.extend(_hidden_skills(resume))
    items.extend(_weak_bullets(resume))
    if analysis is not None:
        items.extend(_jd_recommendations(analysis))

    # Deduplicate by issue text, keep the highest importance occurrence.
    best: dict[str, Recommendation] = {}
    for item in items:
        key = item.issue
        if key not in best or PRIORITIES.index(item.importance) < PRIORITIES.index(best[key].importance):
            best[key] = item
    ordered = sorted(best.values(), key=_order)
    return [r.to_dict() for r in ordered]
