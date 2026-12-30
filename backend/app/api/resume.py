from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.user import User
from app.models.resume import Resume
from app.models.resume_intel import ResumeExtraction, ResumeRevision
from app.schemas.resume import ResumeUploadResponse, ResumePatch
from app.services.extraction import (
    DocumentExtractionError,
    UnsupportedFileTypeError,
)
from app.services.quality_engine import compute_quality
from app.services.resume_intel import (
    canonical_from_parsed,
    file_hash,
    save_resume_file,
)
from app.utils.dependencies import get_current_user
from app.utils.limits import limiter

router = APIRouter(prefix="/resumes", tags=["resumes"])


async def parse_resume(content: bytes, ext: str):
    """Module-level parse pipeline (monkeypatch point for tests).

    Returns ``(parsed, ats_score, ats_flags, extraction)``; legacy fakes
    that return the historical 3-tuple are still accepted by the route.
    """
    from app.services.extraction import extract_document
    from app.services.resume_parser import parse_resume_text
    from app.services.resume_validation import apply_validation

    extraction = extract_document(content, ext)
    parsed_model = await parse_resume_text(extraction.text, extraction=extraction)
    apply_validation(parsed_model)
    quality = compute_quality(parsed_model, extraction)
    parsed = parsed_model.model_dump()
    parsed["quality"] = quality.to_dict()
    ats_score = int(round(quality.total))
    ats_flags = [
        i["message"] for i in quality.issues if i.get("severity") in ("critical", "high", "medium")
    ]
    return parsed, ats_score, ats_flags, extraction


@router.get("")
async def list_resumes(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Resume).where(Resume.user_id == user.id).order_by(Resume.created_at.desc())
    )
    resumes = result.scalars().all()
    return [
        {
            "resume_id": r.id,
            "target_role": r.target_role,
            "ats_score": r.ats_score,
            "version": r.version,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in resumes
    ]


@router.post("", response_model=ResumeUploadResponse)
@limiter.limit(settings.RATE_LIMIT_LLM)
async def upload_resume(
    request: Request,
    file: UploadFile = File(...),
    target_role: str = Form(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided")

    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ("pdf", "docx", "txt"):
        raise HTTPException(status_code=400, detail="Only PDF, DOCX and TXT files are supported")

    # Stream with an enforced cap: never buffer an unbounded body in memory.
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=400,
                detail=f"File too large (max {settings.MAX_UPLOAD_SIZE_MB}MB)",
            )
        chunks.append(chunk)
    content = b"".join(chunks)
    if not content:
        raise HTTPException(status_code=400, detail="Empty file")

    # Validate magic bytes — the extension alone is attacker-controlled.
    if ext == "pdf" and not content.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="File content is not a valid PDF")
    if ext == "docx" and not content.startswith(b"PK\x03\x04"):
        raise HTTPException(status_code=400, detail="File content is not a valid DOCX archive")

    # Provision the resume id first so the original file can be stored
    # before parsing (reparse/extraction need the bytes later).
    resume = Resume(
        user_id=user.id,
        # Never trust the client path — keep the bare filename only.
        raw_file_url=file.filename.replace("\\", "/").rsplit("/", 1)[-1],
        target_role=target_role,
    )
    db.add(resume)
    await db.flush()
    resume_id = str(resume.id)
    saved_path = save_resume_file(user.id, resume_id, content, ext)

    try:
        result = await parse_resume(content, ext)
    except (UnsupportedFileTypeError, DocumentExtractionError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 — never leak internals
        raise HTTPException(status_code=422, detail="Could not process this document; try re-exporting it")
    # New pipeline returns (parsed, score, flags, extraction); legacy test
    # fakes still return the historical 3-tuple.
    if len(result) == 4:
        parsed, ats_score, ats_flags, extraction = result
    else:
        parsed, ats_score, ats_flags = result
        extraction = None

    resume.parsed_json = parsed
    resume.ats_score = ats_score
    resume.version = 1

    # Extraction metadata row (Phase 1 persistence).
    db.add(ResumeExtraction(
        resume_id=resume.id,
        user_id=user.id,
        file_name=resume.raw_file_url,
        file_type=ext,
        extraction_method=getattr(extraction, "method", None) or (parsed.get("extraction") or {}).get("method"),
        page_count=getattr(extraction, "page_count", 0) or (parsed.get("extraction") or {}).get("page_count", 0),
        quality=round(getattr(extraction, "quality", 0.0) or (parsed.get("extraction") or {}).get("quality", 0.0), 4),
        extracted_text=getattr(extraction, "text", None),
        layout_meta=(extraction.to_metadata() | {"file_hash": file_hash(content)}) if extraction else {"file_hash": file_hash(content)},
        warnings={"items": list(getattr(extraction, "warnings", []) or (parsed.get("extraction") or {}).get("warnings", []))},
        parser_provider="local",
        status="completed",
    ))
    db.add(ResumeRevision(
        resume_id=resume.id,
        user_id=user.id,
        resume_version=1,
        reason="upload",
        changes=None,
        snapshot=None,
    ))

    # Best-effort RAG indexing: must never fail the upload.
    try:
        from app.rag.store import index_resume

        rag_text = getattr(extraction, "text", None)
        if not rag_text:
            rag_text = extract_text(content, ext)
        await index_resume(user.id, resume_id, rag_text)
    except Exception:
        pass

    return ResumeUploadResponse(
        resume_id=resume_id,
        parsed=parsed,
        ats_score=ats_score,
        ats_flags=ats_flags,
    )


@router.get("/{resume_id}")
async def get_resume(
    resume_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id)
    )
    resume = result.scalar_one_or_none()
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    return {
        "resume_id": str(resume.id),
        "parsed": resume.parsed_json,
        "ats_score": resume.ats_score,
        "target_role": resume.target_role,
        "version": resume.version,
    }


@router.patch("/{resume_id}")
async def patch_resume(
    resume_id: str,
    body: ResumePatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id)
    )
    resume = result.scalar_one_or_none()
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    if body.parsed_json is not None:
        resume.parsed_json = body.parsed_json
    if body.target_role is not None:
        resume.target_role = body.target_role

    await db.flush()
    return {"resume_id": str(resume.id), "updated": True}


@router.delete("/{resume_id}")
async def delete_resume(
    resume_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a resume and everything derived from it (security.md §4):
    DB row, dependent gap results + application drafts (ORM cascade) and
    vector-store chunks."""
    result = await db.execute(
        select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id)
    )
    resume = result.scalar_one_or_none()
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    # Vector chunks first (best-effort): never leave embeddings behind.
    from app.rag.store import delete_resume_vectors

    await delete_resume_vectors(user.id, str(resume.id))

    # Intelligence tables + stored original file (explicit deletes so the
    # cleanup works even where FK cascades are not enforced, e.g. SQLite).
    from sqlalchemy import delete as sa_delete

    from app.models.resume_intel import (
        ATSAnalysis,
        ResumeExtraction,
        ResumeQualityAnalysis,
        ResumeRecommendation,
        ResumeRevision,
    )
    from app.services.resume_intel import resume_upload_path

    for table in (ResumeRecommendation, ResumeRevision, ResumeExtraction,
                  ResumeQualityAnalysis, ATSAnalysis):
        await db.execute(sa_delete(table).where(table.resume_id == resume.id))
    upload = resume_upload_path(user.id, str(resume.id),
                                (resume.raw_file_url or "").rsplit(".", 1)[-1])
    if upload.exists():
        try:
            upload.unlink()
        except OSError:
            pass

    await db.delete(resume)
    await db.flush()
    return {"resume_id": resume_id, "deleted": True}
