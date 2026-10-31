from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.report import ProgressReport
from app.models.user import User
from app.services.reports import generate_weekly_report
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/reports", tags=["reports"])


def _report_summary(r: ProgressReport) -> dict:
    return {
        "report_id": str(r.id),
        "week_start": r.week_start.isoformat(),
        "metrics": r.metrics,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def _report_detail(r: ProgressReport) -> dict:
    return {**_report_summary(r), "markdown": r.markdown}


@router.post("/weekly/generate")
async def generate_report_now(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    report = await generate_weekly_report(db, user_id=user.id)
    return _report_detail(report)


@router.get("/weekly/latest")
async def latest_report(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ProgressReport)
        .where(ProgressReport.user_id == user.id)
        .order_by(ProgressReport.week_start.desc())
        .limit(1)
    )
    report = result.scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=404, detail="No reports yet")
    return _report_detail(report)


@router.get("/weekly")
async def list_reports(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ProgressReport)
        .where(ProgressReport.user_id == user.id)
        .order_by(ProgressReport.week_start.desc())
    )
    return [_report_summary(r) for r in result.scalars().all()]


@router.get("/weekly/{report_id}")
async def get_report(
    report_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ProgressReport).where(
            ProgressReport.id == report_id, ProgressReport.user_id == user.id
        )
    )
    report = result.scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return _report_detail(report)
