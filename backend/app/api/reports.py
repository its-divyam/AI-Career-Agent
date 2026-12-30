from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.job import DailyReport
from app.models.report import ProgressReport
from app.models.user import User
from app.services.daily_reports import generate_daily_report
from app.services.reports import (
    compute_analytics,
    generate_weekly_report,
)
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


def _daily_summary(r: DailyReport) -> dict:
    return {
        "report_id": str(r.id),
        "report_date": r.report_date.isoformat(),
        "metrics": r.metrics or {},
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


def _daily_detail(r: DailyReport) -> dict:
    return {**_daily_summary(r), "markdown": r.markdown}


# ------------------------------------------------------------------ weekly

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


# ------------------------------------------------------------------- daily

@router.get("/daily")
async def list_daily_reports(
    limit: int = Query(30, ge=1, le=365),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(DailyReport)
        .where(DailyReport.user_id == user.id)
        .order_by(DailyReport.report_date.desc())
        .limit(limit)
    )
    return [_daily_summary(r) for r in result.scalars().all()]


@router.get("/daily/latest")
async def latest_daily_report(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    report = (await db.execute(
        select(DailyReport)
        .where(DailyReport.user_id == user.id)
        .order_by(DailyReport.report_date.desc())
        .limit(1)
    )).scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=404, detail="No daily reports yet")
    return _daily_detail(report)


@router.post("/daily/generate")
async def generate_daily_report_now(
    report_date: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rd = None
    if report_date:
        try:
            rd = date.fromisoformat(report_date)
        except ValueError:
            raise HTTPException(status_code=400, detail="report_date must be YYYY-MM-DD")
    report = await generate_daily_report(db, user_id=user.id, report_date=rd)
    return _daily_detail(report)


@router.get("/daily/{report_ref}")
async def get_daily_report(
    report_ref: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fetch a daily report by report_id or ISO report_date (YYYY-MM-DD)."""
    report = (await db.execute(
        select(DailyReport).where(
            DailyReport.user_id == user.id, DailyReport.id == report_ref
        )
    )).scalar_one_or_none()
    if report is None:
        try:
            rd = date.fromisoformat(report_ref)
        except ValueError:
            rd = None
        if rd is not None:
            report = (await db.execute(
                select(DailyReport).where(
                    DailyReport.user_id == user.id, DailyReport.report_date == rd
                )
            )).scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=404, detail="Daily report not found")
    return _daily_detail(report)


# --------------------------------------------------------------- analytics

@router.get("/analytics")
async def analytics(
    days: int = Query(30, ge=1, le=365),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    data = await compute_analytics(
        db, user_id=user.id, days=days, now=datetime.now(timezone.utc)
    )
    return data
