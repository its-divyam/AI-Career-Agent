from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.user import User
from app.models.resume import Resume
from app.schemas.resume import ResumeUploadResponse, ResumePatch
from app.utils.dependencies import get_current_user
from app.utils.limits import limiter
from app.agents.resume_agent import extract_text, parse_resume

router = APIRouter(prefix="/resumes", tags=["resumes"])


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
    if ext not in ("pdf", "docx"):
        raise HTTPException(status_code=400, detail="Only PDF and DOCX files are supported")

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

    parsed, ats_score, ats_flags = await parse_resume(content, ext)

    resume = Resume(
        user_id=user.id,
        # Never trust the client path — keep the bare filename only.
        raw_file_url=file.filename.replace("\\", "/").rsplit("/", 1)[-1],
        parsed_json=parsed,
        ats_score=ats_score,
        target_role=target_role,
    )
    db.add(resume)
    await db.flush()

    # Best-effort RAG indexing: must never fail the upload.
    try:
        from app.rag.store import index_resume

        await index_resume(user.id, str(resume.id), extract_text(content, ext))
    except Exception:
        pass

    return ResumeUploadResponse(
        resume_id=str(resume.id),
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

    await db.delete(resume)
    await db.flush()
    return {"resume_id": resume_id, "deleted": True}
