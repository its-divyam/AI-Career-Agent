from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.user import User
from app.models.skill import SkillGapResult
from app.schemas.skill import SkillGapRequest, SkillGapResponse
from app.utils.dependencies import get_current_user
from app.utils.limits import limiter
from app.agents.interview_agent import generate_interview_questions
from app.services.analysis import (
    ResumeNotFoundError,
    ResumeNotParsedError,
    run_and_persist_analysis,
)

router = APIRouter(prefix="/skill-gap", tags=["skill-gap"])


@router.get("")
async def list_skill_gaps(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(SkillGapResult).where(SkillGapResult.user_id == user.id).order_by(SkillGapResult.created_at.desc())
    )
    gaps = result.scalars().all()
    return [
        {
            "id": g.id,
            "resume_id": g.resume_id,
            "target_role": g.target_role,
            "have": g.have,
            "missing": g.missing,
            "recommendations": g.recommendations,
            "interview_questions": g.interview_questions,
            "created_at": g.created_at.isoformat() if g.created_at else None,
        }
        for g in gaps
    ]


@router.post("", response_model=SkillGapResponse)
@limiter.limit(settings.RATE_LIMIT_LLM)
async def skill_gap(
    request: Request,
    body: SkillGapRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Analysis runs on the LangGraph pipeline (retrieve -> ATS -> gap
    # with retry + quality gate) and persists the result. Shape unchanged.
    try:
        gap_result = await run_and_persist_analysis(
            db, user_id=user.id, resume_id=body.resume_id, target_role=body.target_role
        )
    except ResumeNotFoundError:
        raise HTTPException(status_code=404, detail="Resume not found")
    except ResumeNotParsedError:
        raise HTTPException(status_code=400, detail="Resume has not been parsed yet")

    return SkillGapResponse(
        have=gap_result["have"],
        missing=gap_result["missing"],
        recommendations=gap_result["recommendations"],
    )


@router.post("/{gap_id}/interview-questions")
@limiter.limit(settings.RATE_LIMIT_LLM)
async def interview_questions(
    request: Request,
    gap_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Phase 4.2: generate interview prep from a persisted skill-gap result.

    Questions are grounded in the result's missing skills; persisted on the
    row so a refresh shows the same set. Ownership-checked."""
    result = await db.execute(
        select(SkillGapResult).where(
            SkillGapResult.id == gap_id, SkillGapResult.user_id == user.id
        )
    )
    gap = result.scalar_one_or_none()
    if not gap:
        raise HTTPException(status_code=404, detail="Skill gap result not found")

    missing = list(gap.missing or [])
    generated = await generate_interview_questions(missing, gap.target_role)

    gap.interview_questions = generated
    await db.commit()
    return {
        "skill_gap_id": str(gap.id),
        "target_role": gap.target_role,
        **generated,
    }
