"""Evidence-based requirement matching (resume-intelligence Phase 7).

One matching engine shared by ATS scoring, job matching and skill-gap
analysis. For each requirement it returns a status with concrete resume
evidence — never a bare keyword verdict.

Statuses:
  exact_match            — canonical skill explicitly listed / dated use
  strong_contextual_match— demonstrated in experience/projects prose
  partial_match          — related-but-not-identical evidence, or inferred
  missing                — no supporting evidence anywhere
  insufficient_evidence  — ambiguous token, needs user confirmation

Semantic layer: requirement phrasing without a canonical skill hit is
compared against experience/project bullet text using the existing
embedding infrastructure (ChromaDB + Ollama) when available; semantic
similarity alone never proves a qualification — it only *locates*
candidate evidence, which must then carry real skill/keyword support.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from app.agents.skill_agent import find_skills_in_text, normalize_skill
from app.data.skill_taxonomy import SKILLS

logger = logging.getLogger("skillgraph.matcher")

STATUS_EXACT = "exact_match"
STATUS_STRONG = "strong_contextual_match"
STATUS_PARTIAL = "partial_match"
STATUS_MISSING = "missing"
STATUS_INSUFFICIENT = "insufficient_evidence"

MATCH_SCORES = {
    STATUS_EXACT: 1.0,
    STATUS_STRONG: 0.8,
    STATUS_PARTIAL: 0.45,
    STATUS_MISSING: 0.0,
    STATUS_INSUFFICIENT: 0.15,
}

_STOP = {
    "experience", "experienced", "strong", "good", "knowledge", "understanding",
    "familiarity", "proficiency", "proficient", "with", "using", "plus", "required",
    "requirements", "preferred", "must", "should", "have", "has", "and", "the",
    "in", "of", "for", "to", "a", "an", "or", "skills", "skill", "years", "year",
}


@dataclass
class ResumeEvidenceIndex:
    """Pre-indexed resume text zones for fast, explainable matching."""

    skills_canonical: set[str] = field(default_factory=set)
    skills_raw: dict[str, str] = field(default_factory=dict)  # canonical -> listed form
    experience_text: str = ""
    project_text: str = ""
    education_text: str = ""
    certification_text: str = ""
    full_text: str = ""
    # canonical skill -> list of (zone, snippet) demonstrations
    demonstrations: dict[str, list[tuple[str, str]]] = field(default_factory=dict)

    @staticmethod
    def _coerce_dict(parsed) -> dict:
        """Return parsed_json as a dict even if legacy rows stored a JSON string."""
        import json as _json

        if isinstance(parsed, dict):
            return parsed
        if isinstance(parsed, str):
            try:
                value = _json.loads(parsed)
                return value if isinstance(value, dict) else {}
            except ValueError:
                return {}
        return {}

    @classmethod
    def from_parsed(cls, parsed: dict) -> "ResumeEvidenceIndex":
        parsed = cls._coerce_dict(parsed)
        idx = cls()
        skills = parsed.get("skills_detailed") or []
        if skills:
            for s in skills:
                if not isinstance(s, dict):
                    continue
                canonical = normalize_skill(str(s.get("canonical_name") or s.get("name") or ""))
                if canonical:
                    idx.skills_canonical.add(canonical)
                    idx.skills_raw.setdefault(canonical, str(s.get("name") or canonical))
        else:
            for s in parsed.get("skills") or []:
                canonical = normalize_skill(str(s))
                if canonical:
                    idx.skills_canonical.add(canonical)
                    idx.skills_raw.setdefault(canonical, str(s))

        def _bullets(entries) -> list[str]:
            out: list[str] = []
            for e in entries or []:
                if isinstance(e, dict):
                    out.extend(str(b) for b in e.get("bullets") or [])
                    desc = e.get("description")
                    if desc:
                        out.append(str(desc))
            return out

        exp_parts: list[str] = []
        for e in parsed.get("experience") or []:
            if isinstance(e, dict):
                head = " ".join(str(e.get(k)) for k in ("title", "company") if e.get(k))
                exp_parts.append(head)
                exp_parts.extend(str(b) for b in e.get("bullets") or [])
        idx.experience_text = "\n".join(p for p in exp_parts if p)

        proj_parts: list[str] = []
        for p in parsed.get("projects") or []:
            if isinstance(p, dict):
                proj_parts.append(str(p.get("name") or ""))
                proj_parts.append(str(p.get("description") or ""))
        idx.project_text = "\n".join(p for p in proj_parts if p.strip())

        edu_parts: list[str] = []
        for e in parsed.get("education") or []:
            if isinstance(e, dict):
                edu_parts.append(" ".join(str(e.get(k)) for k in ("institution", "degree", "field", "year") if e.get(k)))
        idx.education_text = "\n".join(p for p in edu_parts if p.strip())

        cert_parts: list[str] = []
        for key in ("certifications", "achievements"):
            for c in parsed.get(key) or []:
                if isinstance(c, dict):
                    cert_parts.append(str(c.get("name") or ""))
                    if c.get("detail"):
                        cert_parts.append(str(c["detail"]))
                elif isinstance(c, str):
                    cert_parts.append(c)
        idx.certification_text = "\n".join(p for p in cert_parts if p.strip())

        idx.full_text = "\n".join([
            idx.experience_text, idx.project_text, idx.education_text,
            idx.certification_text, " ".join(sorted(idx.skills_canonical)),
        ])

        # demonstrations: where each canonical skill actually appears
        for canonical in idx.skills_canonical:
            demos: list[tuple[str, str]] = []
            for zone_name, zone_text in (
                ("experience", idx.experience_text),
                ("projects", idx.project_text),
                ("education", idx.education_text),
                ("certifications", idx.certification_text),
            ):
                for line in zone_text.split("\n"):
                    if any(m.canonical == canonical for m in find_skills_in_text(line, include_ambiguous=True)):
                        demos.append((zone_name, line.strip()[:280]))
            idx.demonstrations[canonical] = demos
        return idx


def _requirement_tokens(requirement: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9+#.]+", requirement.lower())
    return [t for t in tokens if t not in _STOP and len(t) > 1]


def _token_coverage(requirement: str, evidence_text: str) -> float:
    tokens = _requirement_tokens(requirement)
    if not tokens:
        return 0.0
    hay = evidence_text.lower()
    hits = sum(1 for t in tokens if t in hay)
    return hits / len(tokens)


@dataclass
class RequirementMatch:
    requirement: str
    status: str
    match_type: str  # canonical | alias | fuzzy | semantic | none
    confidence: float
    evidence_text: str | None
    evidence_section: str | None
    evidence_kind: str | None  # explicit_listed | experience | project | ...
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "requirement": self.requirement,
            "status": self.status,
            "match_type": self.match_type,
            "confidence": round(self.confidence, 3),
            "evidence_text": self.evidence_text,
            "evidence_section": self.evidence_section,
            "evidence_kind": self.evidence_kind,
            "warnings": self.warnings,
            "score": MATCH_SCORES[self.status],
        }


def match_requirement(
    requirement: str,
    index: ResumeEvidenceIndex,
    *,
    semantic_fn=None,
) -> RequirementMatch:
    """Match one JD requirement against indexed resume evidence.

    ``semantic_fn(text) -> list[(section, snippet, similarity)]`` is an
    optional async-unsafe helper supplied by the ATS engine; it may only
    *locate* candidate evidence, never grant a match by itself.
    """
    req = (requirement or "").strip()
    if not req:
        return RequirementMatch(req, STATUS_MISSING, "none", 0.0, None, None, None,
                                warnings=["empty requirement"])

    # 1) canonical skill named directly in the requirement?
    req_matches = find_skills_in_text(req, include_ambiguous=True)
    canonical_hits = [m for m in req_matches if m.canonical in index.skills_canonical]
    for m in canonical_hits:
        demos = index.demonstrations.get(m.canonical) or []
        listed = index.skills_raw.get(m.canonical)
        if demos:
            zone, snippet = demos[0]
            kind = "experience" if zone == "experience" else zone.rstrip("s") if zone.endswith("s") else zone
            return RequirementMatch(
                req, STATUS_EXACT, "canonical", 0.95, snippet, zone, kind,
            )
        return RequirementMatch(
            req, STATUS_EXACT, "canonical", 0.85, listed or m.canonical, "skills", "explicit_listed",
        )

    # 2) fuzzy canonical equality: requirement phrase normalizes to a known skill
    canonical = normalize_skill(req)
    if canonical and canonical in index.skills_canonical:
        demos = index.demonstrations.get(canonical) or []
        if demos:
            zone, snippet = demos[0]
            return RequirementMatch(req, STATUS_EXACT, "canonical", 0.9, snippet, zone, zone)
        return RequirementMatch(req, STATUS_EXACT, "canonical", 0.8,
                                index.skills_raw.get(canonical), "skills", "explicit_listed")

    # 3) contextual: search experience/projects for the skill tokens
    for zone_name, zone_text in (("experience", index.experience_text),
                                 ("projects", index.project_text)):
        if not zone_text:
            continue
        coverage = _token_coverage(req, zone_text)
        zone_matches = find_skills_in_text(req, include_ambiguous=False)
        # evidence = lines mentioning any of the requirement's distinctive tokens
        best_line, best_cov = None, 0.0
        tokens = _requirement_tokens(req)
        for line in zone_text.split("\n"):
            line_l = line.lower()
            if not line_l.strip():
                continue
            hits = sum(1 for t in tokens if t in line_l)
            cov = hits / len(tokens) if tokens else 0.0
            if cov > best_cov:
                best_cov, best_line = cov, line
        if best_cov >= 0.7 and (zone_matches or best_cov >= 0.85):
            return RequirementMatch(
                req, STATUS_STRONG, "contextual", min(0.85, 0.5 + 0.35 * best_cov),
                best_line.strip()[:280], zone_name, "experience" if zone_name == "experience" else "project",
            )
        if best_cov >= 0.45:
            return RequirementMatch(
                req, STATUS_PARTIAL, "contextual", 0.35 + 0.2 * best_cov,
                best_line.strip()[:280], zone_name, "experience" if zone_name == "experience" else "project",
                warnings=["Related evidence only — confirm depth of experience"],
            )

    # 4) semantic search: locate candidate evidence (never proves by itself)
    if semantic_fn is not None:
        try:
            candidates = semantic_fn(req) or []
        except Exception:  # noqa: BLE001 — semantic layer is optional
            candidates = []
        best = None
        for section, snippet, similarity in candidates:
            coverage = _token_coverage(req, snippet)
            if coverage >= 0.5 and similarity >= 0.55:
                score = 0.5 * similarity + 0.5 * coverage
                if best is None or score > best[0]:
                    best = (score, section, snippet, similarity)
        if best is not None:
            score, section, snippet, similarity = best
            return RequirementMatch(
                req, STATUS_PARTIAL, "semantic", min(0.6, score),
                snippet.strip()[:280], section, "inferred",
                warnings=["Semantic match only — verify with concrete skill evidence"],
            )

    # 5) nothing found
    if req_matches and any(m.ambiguous for m in req_matches):
        return RequirementMatch(req, STATUS_INSUFFICIENT, "none", 0.1, None, None, None,
                                warnings=["Ambiguous requirement term — needs confirmation"])
    return RequirementMatch(req, STATUS_MISSING, "none", 0.0, None, None, None)
