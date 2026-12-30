"""Resume parsing agent — backward-compatible façade over the new
resume-intelligence services.

The original implementation did everything inline (pdfplumber dump → one
LLM call → naive fallback → additive ATS score). The new pipeline lives in:

* app/services/extraction.py      — layout-aware extraction + OCR fallback
* app/services/resume_parser.py   — hybrid deterministic + LLM parsing
* app/services/quality_engine.py  — deterministic resume quality score
* app/services/ats_engine.py      — job-specific ATS compatibility

``parse_resume`` keeps its exact historical signature and return shape
``(parsed_dict, ats_score, ats_flags)`` so every existing caller (upload
route, RAG indexing, tests) keeps working. The score is now the
deterministic resume *quality* score — the same scale (0-100), the same
"resume-only, no job description" semantics, but explainable and
category-weighted instead of the old additive heuristic.
"""

import asyncio

import re

from app.services.extraction import (
    DocumentExtractionError,
    ExtractionResult,
    UnsupportedFileTypeError,
    extract_document,
    extract_text as _extract_text,
)
from app.services.quality_engine import compute_quality
from app.services.resume_parser import parse_resume_text
from app.services.resume_validation import apply_validation

__all__ = [
    "parse_resume",
    "extract_text",
    "extract_document",
    "ExtractionResult",
    "UnsupportedFileTypeError",
    "DocumentExtractionError",
    "_compute_ats_score",
    "_fallback_extract",
]


# ---------------------------------------------------------------------------
# Legacy implementations preserved verbatim (used by the LangGraph analysis
# graph and existing tests). New code should use the dedicated engines:
# app.services.quality_engine / app.services.resume_parser.
# ---------------------------------------------------------------------------


def _fallback_extract(text: str) -> dict:
    lines = text.strip().split("\n")
    contact = {}
    skills = []
    experience = []
    projects = []
    education = []

    for line in lines:
        line_stripped = line.strip()
        if not line_stripped:
            continue

        lower = line_stripped.lower()
        if "@" in line_stripped and not any(c.isdigit() for c in line_stripped):
            contact["email"] = line_stripped
        elif any(kw in lower for kw in ["university", "college", "institute", "bachelor", "master", "phd", "b.s.", "m.s."]):
            education.append({"institution": line_stripped, "degree": "", "year": ""})
        elif any(kw in lower for kw in ["experience", "employment", "work history"]):
            continue
        elif len(line_stripped.split()) <= 8 and not line_stripped.endswith("."):
            skills.append(line_stripped)

    return {
        "contact": contact,
        "skills": skills[:30],
        "experience": experience,
        "projects": projects,
        "education": education,
    }


def _compute_ats_score(parsed: dict) -> tuple[int, list[str]]:
    score = 50
    flags = []

    if parsed.get("contact", {}).get("email"):
        score += 10
    else:
        flags.append("missing contact email")

    if parsed.get("contact", {}).get("phone"):
        score += 5

    skills = parsed.get("skills", [])
    if len(skills) >= 5:
        score += 10
    elif len(skills) > 0:
        score += 5
    else:
        flags.append("no skills listed")

    experience = parsed.get("experience", [])
    if len(experience) >= 1:
        score += 10
    else:
        flags.append("no work experience listed")

    if parsed.get("education"):
        score += 5
    else:
        flags.append("no education section")

    for exp in experience:
        bullets = exp.get("bullets", [])
        has_quant = any(re.search(r"\d+", b) for b in bullets)
        if has_quant:
            score += 2
            break
    else:
        flags.append("missing quantified achievements")

    if not any("summary" in str(parsed.get("contact", "")).lower() for _ in [1]):
        flags.append("no summary section")

    return min(score, 100), flags


def extract_text(content: bytes, file_ext: str) -> str:
    """Raw text extraction (used by RAG indexing and tailoring)."""
    return _extract_text(content, file_ext)


async def parse_resume(content: bytes, file_ext: str) -> tuple[dict, int, list[str]]:
    """Parse a resume document.

    Returns the canonical parsed dict (JSON-serializable), the resume
    quality score 0-100 and a list of human-readable flags.
    """
    extraction = await asyncio.to_thread(extract_document, content, file_ext)
    parsed = await parse_resume_text(extraction.text, extraction=extraction)
    apply_validation(parsed)
    quality = compute_quality(parsed, extraction)
    data = parsed.model_dump()
    data["quality"] = quality.to_dict()
    ats_flags = [i["message"] for i in quality.issues if i.get("severity") in ("critical", "high", "medium")]
    return data, int(round(quality.total)), ats_flags
