"""Per-user job discovery preferences (Phase 1.5)."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.schemas.preferences import PreferencesPatch
from app.services.job_sources import ADAPTERS
from app.services.preferences import (
    BOOL_FIELDS,
    LIST_FIELDS,
    apply_preference_patch,
    default_preferences,
    get_or_create_preferences,
    serialize_preferences,
)
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/preferences", tags=["preferences"])

VALID_WORK_MODES = {"remote", "hybrid", "onsite"}
VALID_EMPLOYMENT_TYPES = {"full_time", "internship", "part_time", "contract"}
VALID_EXPERIENCE_LEVELS = {"fresher", "entry", "mid", "senior", "lead", "internship"}
ALLOWED_SOURCES = {
    name for name, adapter in ADAPTERS.items()
    if adapter.supports_auto_fetch or name in ("manual", "email")
}


def _validate_and_normalize_patch(patch: dict, pref) -> dict:
    cleaned = dict(patch)

    # Explicit nulls on non-nullable switches are treated as "no change".
    for field in (*BOOL_FIELDS, "freshness_days"):
        if field in cleaned and cleaned[field] is None:
            cleaned.pop(field)

    if "work_modes" in cleaned:
        values = [str(v).strip().lower() for v in (cleaned["work_modes"] or [])]
        bad = [v for v in values if v not in VALID_WORK_MODES]
        if bad:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid work_modes: {bad}. Allowed: {sorted(VALID_WORK_MODES)}",
            )
        cleaned["work_modes"] = values

    if "employment_types" in cleaned:
        values = [
            str(v).strip().lower().replace("-", "_").replace(" ", "_")
            for v in (cleaned["employment_types"] or [])
        ]
        bad = [v for v in values if v not in VALID_EMPLOYMENT_TYPES]
        if bad:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid employment_types: {bad}. Allowed: {sorted(VALID_EMPLOYMENT_TYPES)}",
            )
        cleaned["employment_types"] = values

    if "experience_levels" in cleaned:
        values = [str(v).strip().lower() for v in (cleaned["experience_levels"] or [])]
        bad = [v for v in values if v not in VALID_EXPERIENCE_LEVELS]
        if bad:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid experience_levels: {bad}. Allowed: {sorted(VALID_EXPERIENCE_LEVELS)}",
            )
        cleaned["experience_levels"] = values

    if "enabled_sources" in cleaned:
        values = [str(v).strip().lower() for v in (cleaned["enabled_sources"] or [])]
        bad = [v for v in values if v not in ALLOWED_SOURCES]
        if bad:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown or non-fetchable sources: {bad}. Allowed: {sorted(ALLOWED_SOURCES)}",
            )
        cleaned["enabled_sources"] = values

    if "salary_currency" in cleaned and cleaned["salary_currency"] is not None:
        cleaned["salary_currency"] = cleaned["salary_currency"].strip().upper()[:8] or None

    # Salary range consistency across stored + patched values.
    new_min = cleaned.get("salary_min", pref.salary_min)
    new_max = cleaned.get("salary_max", pref.salary_max)
    if new_min is not None and new_max is not None and new_min > new_max:
        raise HTTPException(
            status_code=400,
            detail="salary_min cannot be greater than salary_max",
        )

    # Cap list lengths so a client cannot store unbounded JSON.
    for field in LIST_FIELDS:
        if field in cleaned and cleaned[field] is not None:
            if len(cleaned[field]) > 50:
                raise HTTPException(
                    status_code=400, detail=f"{field} accepts at most 50 entries"
                )
            cleaned[field] = [str(item)[:120] for item in cleaned[field]]

    for field in ("candidate_location", "work_authorization", "availability", "salary_expectation"):
        if field in cleaned and isinstance(cleaned[field], str):
            cleaned[field] = cleaned[field].strip() or None

    return cleaned


async def _apply_patch(user_id: str, body: PreferencesPatch, db: AsyncSession) -> dict:
    pref = await get_or_create_preferences(db, user_id)
    patch = body.model_dump(exclude_unset=True)
    patch = _validate_and_normalize_patch(patch, pref)
    apply_preference_patch(pref, patch)
    await db.flush()
    return serialize_preferences(pref)


@router.get("")
async def read_preferences(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    pref = await get_or_create_preferences(db, user.id)
    return serialize_preferences(pref)


@router.put("")
async def replace_preferences(
    body: PreferencesPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _apply_patch(user.id, body, db)


@router.patch("")
async def update_preferences(
    body: PreferencesPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _apply_patch(user.id, body, db)


@router.post("/reset")
async def reset_preferences(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    pref = await get_or_create_preferences(db, user.id)
    apply_preference_patch(pref, default_preferences())
    await db.flush()
    return serialize_preferences(pref)
