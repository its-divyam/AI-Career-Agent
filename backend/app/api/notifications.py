"""In-app notifications API (Phase 5.7)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.job import Notification
from app.models.user import User
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationPatch(BaseModel):
    is_read: bool = True


def _serialize(n: Notification) -> dict:
    return {
        "notification_id": str(n.id),
        "kind": n.kind,
        "title": n.title,
        "body": n.body,
        "link": n.link,
        "severity": n.severity,
        "is_read": bool(n.is_read),
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


async def _unread_count(db: AsyncSession, user_id: str) -> int:
    return (await db.execute(
        select(func.count()).select_from(Notification).where(
            Notification.user_id == user_id, Notification.is_read.is_(False)
        )
    )).scalar_one()


@router.get("")
async def list_notifications(
    unread_only: bool = Query(False),
    kind: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conditions = [Notification.user_id == user.id]
    if unread_only:
        conditions.append(Notification.is_read.is_(False))
    if kind:
        conditions.append(Notification.kind == kind.strip().lower())
    total = (await db.execute(
        select(func.count()).select_from(Notification).where(*conditions)
    )).scalar_one()
    rows = (await db.execute(
        select(Notification)
        .where(*conditions)
        .order_by(Notification.created_at.desc())
        .limit(limit)
        .offset(offset)
    )).scalars().all()
    return {
        "notifications": [_serialize(n) for n in rows],
        "total": total,
        "unread_count": await _unread_count(db, user.id),
        "limit": limit,
        "offset": offset,
    }


@router.get("/unread-count")
async def unread_count(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    total = (await db.execute(
        select(func.count()).select_from(Notification).where(Notification.user_id == user.id)
    )).scalar_one()
    unread = await _unread_count(db, user.id)
    return {"unread_count": unread, "total": total}


@router.post("/read-all")
async def mark_all_read(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    await db.flush()
    return {"marked_read": result.rowcount or 0, "unread_count": 0}


@router.patch("/{notification_id}")
async def patch_notification(
    notification_id: str,
    body: NotificationPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    notif = (await db.execute(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == user.id
        )
    )).scalar_one_or_none()
    if notif is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    notif.is_read = body.is_read
    await db.flush()
    return _serialize(notif)


@router.patch("/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    notif = (await db.execute(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == user.id
        )
    )).scalar_one_or_none()
    if notif is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    notif.is_read = True
    await db.flush()
    return _serialize(notif)
