"""Candidate profile extracted from the parsed resume (Phase 3.1)."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.services.discovery import latest_parsed_resume
from app.services.preferences import effective_preferences, get_preferences
from app.services.profile import serialize_parsed_profile
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("")
async def get_profile(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    resume = await latest_parsed_resume(db, user.id)
    if resume is None:
        raise HTTPException(status_code=404, detail="No parsed resume found")
    pref = await get_preferences(db, user.id)
    prefs = effective_preferences(pref)
    profile = serialize_parsed_profile(resume, prefs)
    # Correcting resume facts stays explicit: PATCH /resumes/{resume_id} with
    # parsed_json updates the source of truth; personal facts live in preferences.
    profile["edit_hint"] = (
        "Correct resume facts via PATCH /resumes/{resume_id} (parsed_json) "
        "and personal facts via PATCH /preferences."
    )
    return profile
