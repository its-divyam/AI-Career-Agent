"""Resume intelligence orchestration service.

Glue between the engines (extraction, parsing, validation, quality, ATS,
recommendations) and persistence. Every public function enforces user
ownership and is safe to call from the API layer or a Celery task.
"""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.skill_agent import normalize_skill
from app.config import settings
from app.models.resume import Resume
from app.models.resume_intel import (
    ATSAnalysis,
    ResumeExtraction,
    ResumeQualityAnalysis,
    ResumeRecommendation,
    ResumeRevision,
)
from app.schemas.resume_canonical import CanonicalResume
from app.services.ats_engine import analyze_ats_compatibility
from app.services.extraction import ExtractionResult, extract_document
from app.services.quality_engine import compute_quality
from app.services.recommendations import generate_recommendations
from app.services.resume_parser import parse_resume_text
from app.services.resume_validation import apply_validation
from app.services.scoring import InvalidWeightsError

logger = logging.getLogger("skillgraph.resume_intel")


class ResumeIntelError(ValueError):
    """Base class: message is safe to surface to the API caller."""


class ResumeFileUnavailableError(ResumeIntelError):
    pass


async def _resume_for_user(db: AsyncSession, user_id: str, resume_id: str) -> Resume:
    row = await db.get(Resume, resume_id)
    if row is None or row.user_id != user_id:
        # Indistinguishable 404: never leak other users' resumes.
        raise KeyError("resume not found")
    return row

def resume_upload_path(user_id: str, resume_id: str, ext: str) -> Path:
    safe_ext = re.sub(r"[^a-z0-9]", "", (ext or "").lower())[:8] or "bin"
    return Path(settings.UPLOADS_DIR) / user_id / f"{resume_id}.{safe_ext}"


def save_resume_file(user_id: str, resume_id: str, content: bytes, ext: str) -> Path:
    """Persist the original upload under the app's data dir (local only)."""
    path = resume_upload_path(user_id, resume_id, ext)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def load_resume_file(user_id: str, resume_id: str, ext: str) -> bytes | None:
    path = resume_upload_path(user_id, resume_id, ext)
    if not path.exists():
        return None
    try:
        return path.read_bytes()
    except OSError:
        return None


def file_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def canonical_from_parsed(parsed) -> CanonicalResume | None:
    """Rebuild the validated canonical schema from stored parsed_json."""
    if isinstance(parsed, str):
        import json

        try:
            parsed = json.loads(parsed)
        except ValueError:
            return None
    if not isinstance(parsed, dict):
        return None
    try:
        return CanonicalResume.model_validate(parsed)
    except Exception:  # noqa: BLE001 — legacy rows lack the new fields
        return None


# ---------------------------------------------------------------------------
# Extraction + parsing
# ---------------------------------------------------------------------------


async def extract_and_parse(
    db: AsyncSession,
    *,
    user_id: str,
    resume: Resume,
    content: bytes | None = None,
    ext: str | None = None,
    use_llm: bool = True,
    provider: str = "local",
) -> tuple[CanonicalResume, ResumeExtraction]:
    """Full pipeline: extract -> parse -> validate -> persist extraction row.

    Updates ``resume.parsed_json`` in place (caller commits).
    """
    if content is None:
        file_ext = (ext or (resume.raw_file_url or "").rsplit(".", 1)[-1]).lower()
        content = load_resume_file(user_id, str(resume.id), file_ext)
        ext = file_ext
        if content is None:
            raise ResumeFileUnavailableError(
                "Original file not stored for this resume; upload the file again to re-extract"
            )
    ext = (ext or "pdf").lower()

    extraction: ExtractionResult = extract_document(content, ext)
    parsed = await parse_resume_text(extraction.text, extraction=extraction, use_llm=use_llm)
    apply_validation(parsed)

    now = datetime.now(timezone.utc)
    row = ResumeExtraction(
        resume_id=resume.id,
        user_id=user_id,
        file_name=(resume.raw_file_url or None),
        file_type=ext,
        extraction_method=extraction.method,
        page_count=extraction.page_count,
        quality=round(extraction.quality, 4),
        extracted_text=extraction.text,
        layout_meta=extraction.to_metadata(),
        warnings={"items": extraction.warnings},
        parser_provider=provider,
        status="completed",
        created_at=now,
    )
    db.add(row)

    resume.parsed_json = parsed.model_dump()
    return parsed, row


async def reparse_resume(
    db: AsyncSession,
    *,
    user_id: str,
    resume_id: str,
    use_llm: bool = True,
    reason: str = "reparse",
) -> dict:
    """Re-run the pipeline for an existing resume, snapshotting the old parse."""
    resume = await _resume_for_user(db, user_id, resume_id)
    before = resume.parsed_json if isinstance(resume.parsed_json, dict) else None

    parsed, extraction_row = await extract_and_parse(
        db, user_id=user_id, resume=resume, use_llm=use_llm
    )

    resume.version = (resume.version or 1) + 1
    quality = compute_quality(parsed, None)
    resume.ats_score = int(round(quality.total))

    db.add(ResumeRevision(
        resume_id=resume.id,
        user_id=user_id,
        resume_version=resume.version,
        reason=reason,
        changes={"field": "parsed_json", "note": "full reparse"},
        snapshot=before,
    ))
    await db.flush()
    return {
        "resume_id": str(resume.id),
        "version": resume.version,
        "extraction_id": str(extraction_row.id),
        "extraction": extraction_row.layout_meta,
        "quality_total": quality.total,
    }


# ---------------------------------------------------------------------------
# Quality
# ---------------------------------------------------------------------------


async def analyze_quality(
    db: AsyncSession,
    *,
    user_id: str,
    resume_id: str,
    persist_recommendations: bool = True,
) -> dict:
    resume = await _resume_for_user(db, user_id, resume_id)
    canonical = canonical_from_parsed(resume.parsed_json)
    if canonical is None:
        raise ResumeIntelError("Resume has no parseable data; upload or reparse first")

    try:
        quality = compute_quality(canonical, None)
    except InvalidWeightsError as exc:
        raise ResumeIntelError(str(exc)) from exc

    recs = generate_recommendations(canonical, quality, None)
    row = ResumeQualityAnalysis(
        resume_id=resume.id,
        user_id=user_id,
        total=round(quality.total, 1),
        breakdown=quality.to_dict(),
        issues={"items": quality.issues},
        recommendations={"items": recs},
        algorithm=quality.algorithm,
        resume_version=resume.version or 1,
    )
    db.add(row)
    if persist_recommendations:
        await _persist_recommendations(
            db, user_id=user_id, resume_id=resume.id, items=recs,
            quality_analysis_id=row.id,
        )
    # Keep the legacy column in sync (it is the score the list endpoint shows).
    resume.ats_score = int(round(quality.total))
    await db.flush()
    return {
        "analysis_id": str(row.id),
        "resume_id": str(resume.id),
        "total": row.total,
        "breakdown": row.breakdown,
        "issues": quality.issues,
        "recommendations": recs,
        "algorithm": quality.algorithm,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


# ---------------------------------------------------------------------------
# ATS
# ---------------------------------------------------------------------------


async def analyze_ats(
    db: AsyncSession,
    *,
    user_id: str,
    resume_id: str,
    job_id: str | None = None,
    job_title: str | None = None,
    job_description: str | None = None,
    use_llm: bool = True,
    use_semantic: bool = True,
    preferences: dict | None = None,
    reuse_latest: bool = True,
) -> dict:
    resume = await _resume_for_user(db, user_id, resume_id)
    canonical = canonical_from_parsed(resume.parsed_json)
    if canonical is None:
        raise ResumeIntelError("Resume has no parseable data; upload or reparse first")

    # Job context: prefer the stored Job row; allow ad-hoc JDs.
    stored_job = None
    if job_id:
        from app.models.job import Job

        stored_job = await db.get(Job, job_id)
        if stored_job is None:
            raise KeyError("job not found")
        job_title = job_title or stored_job.title
        job_description = job_description or stored_job.raw_description
        existing_structured = stored_job.structured_requirements
    else:
        existing_structured = None
    if not (job_description or "").strip():
        raise ResumeIntelError("job_description required when no job_id is given")

    jd_hash = file_hash(f"{job_title or ''}\n{job_description}".encode())

    if reuse_latest:
        latest = (await db.execute(
            select(ATSAnalysis)
            .where(
                ATSAnalysis.resume_id == resume.id,
                ATSAnalysis.user_id == user_id,
                ATSAnalysis.job_description_hash == jd_hash,
                ATSAnalysis.algorithm == "ats-compatibility-1",
            )
            .order_by(ATSAnalysis.created_at.desc())
            .limit(1)
        )).scalar_one_or_none()
        if latest is not None and latest.resume_version == (resume.version or 1):
            return _ats_row_to_dict(latest)

    try:
        analysis = await analyze_ats_compatibility(
            canonical.model_dump(),
            job_title or "",
            job_description or "",
            existing_structured=existing_structured,
            use_llm=use_llm,
            use_semantic=use_semantic,
            preferences=preferences,
        )
    except InvalidWeightsError as exc:
        raise ResumeIntelError(str(exc)) from exc

    row = ATSAnalysis(
        resume_id=resume.id,
        user_id=user_id,
        job_id=stored_job.id if stored_job is not None else None,
        job_title=job_title,
        job_description_hash=jd_hash,
        total=round(analysis.total, 1),
        breakdown=analysis.breakdown.to_dict(),
        requirement_matches={"items": [m.to_dict() for m in analysis.requirement_matches]},
        missing_required={"items": analysis.missing_required},
        missing_preferred={"items": analysis.missing_preferred},
        warnings={"items": analysis.warnings},
        algorithm=analysis.breakdown.algorithm,
        resume_version=resume.version or 1,
        llm_used=False,  # deterministic engine; refined below when LLM ran
        created_at=datetime.now(timezone.utc),
    )
    db.add(row)

    recs = generate_recommendations(canonical, compute_quality(canonical, None), analysis)
    await _persist_recommendations(
        db, user_id=user_id, resume_id=resume.id, items=recs,
        ats_analysis_id=row.id,
    )
    await db.flush()
    result = _ats_row_to_dict(row)
    result["recommendations"] = recs
    return result


def _ats_row_to_dict(row: ATSAnalysis) -> dict:
    return {
        "analysis_id": str(row.id),
        "resume_id": str(row.resume_id),
        "job_id": str(row.job_id) if row.job_id else None,
        "job_title": row.job_title,
        "total": row.total,
        "breakdown": row.breakdown,
        "requirement_matches": (row.requirement_matches or {}).get("items", []),
        "missing_required": (row.missing_required or {}).get("items", []),
        "missing_preferred": (row.missing_preferred or {}).get("items", []),
        "warnings": (row.warnings or {}).get("items", []),
        "algorithm": row.algorithm,
        "resume_version": row.resume_version,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


# ---------------------------------------------------------------------------
# Recommendations + revisions
# ---------------------------------------------------------------------------


async def _persist_recommendations(
    db: AsyncSession,
    *,
    user_id: str,
    resume_id: str,
    items: list[dict],
    ats_analysis_id: str | None = None,
    quality_analysis_id: str | None = None,
) -> None:
    for item in items[:50]:  # bounded: recommendations are capped
        db.add(ResumeRecommendation(
            resume_id=resume_id,
            user_id=user_id,
            ats_analysis_id=ats_analysis_id,
            quality_analysis_id=quality_analysis_id,
            importance=item.get("importance", "medium"),
            issue=item.get("issue", ""),
            payload=item,
            section=item.get("section"),
        ))


async def list_recommendations(
    db: AsyncSession, *, user_id: str, resume_id: str
) -> list[dict]:
    await _resume_for_user(db, user_id, resume_id)
    rows = (await db.execute(
        select(ResumeRecommendation)
        .where(ResumeRecommendation.resume_id == resume_id, ResumeRecommendation.user_id == user_id)
        .order_by(ResumeRecommendation.created_at.desc())
        .limit(100)
    )).scalars().all()
    out: list[dict] = []
    seen_issues: set[str] = set()
    for r in rows:
        if r.issue in seen_issues:
            continue
        seen_issues.add(r.issue)
        payload = dict(r.payload or {})
        payload.update({
            "id": str(r.id),
            "importance": r.importance,
            "section": r.section,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        })
        out.append(payload)
    # Newest analysis first already; order by priority for display.
    priority = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    out.sort(key=lambda x: priority.get(x.get("importance", "low"), 3))
    return out


def apply_extraction_patch(
    canonical: CanonicalResume,
    patch: dict,
) -> list[dict]:
    """Apply user corrections to the canonical resume (in place).

    Returns a change log [{path, before, after}]. Corrected fields get
    confidence 1.0 and verified=True — the user is the ground truth.
    """
    changes: list[dict] = []

    def set_field(path: str, current, new):
        if current != new:
            changes.append({"path": path, "before": current, "after": new})
        return new

    contact_patch = patch.get("contact") or {}
    if "name" in contact_patch:
        canonical.contact.name = set_field("contact.name", canonical.contact.name, contact_patch["name"])
        canonical.contact.name_evidence.confidence = 1.0
        canonical.contact.name_evidence.verified = True
        canonical.contact.name_evidence.method = "user"
    if "email" in contact_patch:
        canonical.contact.email = set_field("contact.email", canonical.contact.email, contact_patch["email"])
        canonical.contact.email_evidence.confidence = 1.0
        canonical.contact.email_evidence.verified = True
        canonical.contact.email_evidence.method = "user"
    if "phone" in contact_patch:
        canonical.contact.phone = set_field("contact.phone", canonical.contact.phone, contact_patch["phone"])
        canonical.contact.phone_evidence.confidence = 1.0
        canonical.contact.phone_evidence.verified = True
        canonical.contact.phone_evidence.method = "user"
    if "location" in contact_patch:
        canonical.contact.location = set_field("contact.location", canonical.contact.location, contact_patch["location"])
        canonical.contact.location_evidence.confidence = 1.0
        canonical.contact.location_evidence.verified = True
        canonical.contact.location_evidence.method = "user"
    if "summary" in patch:
        canonical.summary = set_field("summary", canonical.summary, patch["summary"])
        canonical.summary_evidence.confidence = 1.0
        canonical.summary_evidence.verified = True
        canonical.summary_evidence.method = "user"

    skills_patch = patch.get("skills")
    if skills_patch is not None and isinstance(skills_patch, list):
        cleaned: list[str] = []
        detailed = list(canonical.skills_detailed)
        kept = []
        for s in skills_patch:
            name = str(s).strip()
            if not name:
                continue
            canonical_name = normalize_skill(name)
            if canonical_name in cleaned:
                continue
            cleaned.append(canonical_name)
            existing = next(
                (d for d in detailed if d.canonical_name == canonical_name), None
            )
            if existing is not None:
                existing.verified = True
                existing.confidence = 1.0
                existing.evidence_kind = "explicit_listed"
                kept.append(existing)
            else:
                from app.agents.skill_agent import skill_category

                from app.schemas.resume_canonical import SkillEvidence

                kept.append(SkillEvidence(
                    name=name[:60], canonical_name=canonical_name,
                    category=skill_category(canonical_name),
                    evidence_kind="explicit_listed", source_section="user correction",
                    confidence=1.0, verified=True,
                ))
        changes.append({
            "path": "skills", "before": canonical.skills, "after": cleaned,
        })
        canonical.skills = cleaned
        canonical.skills_detailed = kept

    canonical.parsing_meta.issues = []
    return changes
