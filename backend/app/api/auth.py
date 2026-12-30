from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.user import User
from app.schemas.auth import AuthSignup, AuthLogin, AuthResponse
from app.utils.auth import hash_password, verify_password, create_access_token
from app.utils.dependencies import get_current_user
from app.utils.limits import limiter

router = APIRouter(prefix="/auth", tags=["auth"])

# Burned when the email doesn't exist so login stays timing-uniform
# (an early "no such user" return would be a user-enumeration oracle).
_DUMMY_HASH = hash_password("timing-equalizer-not-a-real-password")


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def signup(
    request: Request,
    body: AuthSignup,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.email == body.email))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")

    user = User(email=body.email, hashed_password=hash_password(body.password))
    db.add(user)
    await db.flush()

    token = create_access_token(str(user.id))
    return AuthResponse(user_id=str(user.id), email=user.email, access_token=token)


@router.post("/login", response_model=AuthResponse)
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def login(
    request: Request,
    body: AuthLogin,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.email == body.email))
    user = result.scalar_one_or_none()
    if user is None:
        # Always run bcrypt against *something* so response time does not
        # reveal whether the email is registered (timing-equalized login).
        verify_password(body.password, _DUMMY_HASH)
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not verify_password(body.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = create_access_token(str(user.id))
    return AuthResponse(user_id=str(user.id), email=user.email, access_token=token)


@router.delete("/account")
async def delete_account(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete the account and ALL associated data (security.md §4):
    resumes, parsed content, application drafts + audit events, matches,
    gap analyses, skills, weekly reports, and vector-store embeddings.
    The JWT becomes invalid immediately (the row is gone)."""
    from app.rag.store import delete_user_vectors
    from sqlalchemy import delete as sa_delete
    from app.models.job import JobSourceRun

    await delete_user_vectors(user.id)
    user_id = str(user.id)  # capture before the flush below deletes the row

    # Standalone source-run rows have no discovery_run parent; remove by user.
    await db.execute(sa_delete(JobSourceRun).where(JobSourceRun.user_id == user_id))

    # ORM cascades (User → resumes → gap results/applications → events,
    # plus preferences, job states, discovery runs, eligibilities,
    # notifications, daily reports, resume variants, application answers,
    # user_skills, job_matches, progress_reports) remove the rows.
    await db.delete(user)
    await db.flush()
    return {"user_id": user_id, "deleted": True}
