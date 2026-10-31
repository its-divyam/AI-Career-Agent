"""Tests for weekly progress reports: metrics, markdown, upsert, endpoints."""

from datetime import date, datetime, timezone
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.database import Base, get_db
from app.main import app
from app.models.application import Application
from app.models.job import Job, JobMatch
from app.models.report import ProgressReport
from app.models.resume import Resume
from app.models.skill import SkillGapResult
from app.models.user import User
from app.services.reports import (
    compute_metrics,
    generate_weekly_report,
    render_markdown,
    week_start_for,
)
from app.utils.dependencies import get_current_user


def test_week_start_is_monday():
    # 2026-10-19 is a Monday.
    assert week_start_for(datetime(2026, 10, 19, tzinfo=timezone.utc)) == date(2026, 10, 19)
    # Sunday belongs to the preceding Monday.
    assert week_start_for(datetime(2026, 10, 25, 12, tzinfo=timezone.utc)) == date(2026, 10, 19)


def test_render_markdown_includes_metrics():
    md = render_markdown(
        {
            "resumes": 2,
            "skill_gap_analyses": 1,
            "matches": 3,
            "avg_match_score": 66.7,
            "applications_total": 2,
            "applications_by_status": {"drafted": 1, "approved": 1, "applied": 0, "withdrawn": 0},
            "jobs_in_catalog": 5,
        },
        date(2026, 10, 19),
    )
    assert "week of 2026-10-19" in md
    assert "Resumes on file: 2" in md
    assert "avg score 66.7%" in md
    assert "applied: 0" in md
    assert "approved: 1" in md


@pytest.fixture
async def env(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
        s.add(User(id="user-b", email="b@t.t", hashed_password="x"))
        s.add(Job(id="job-1", source="test", external_id="j1", title="AI Engineer"))
        s.add(Resume(id="r-1", user_id="user-a", parsed_json={"skills": ["Python"]},
                     ats_score=70, target_role="AI Engineer"))
        s.add(SkillGapResult(user_id="user-a", resume_id="r-1", target_role="AI Engineer",
                             have=["Python"], missing=["Docker"], recommendations=[]))
        s.add(JobMatch(user_id="user-a", job_id="job-1", match_score=80.0))
        s.add(JobMatch(user_id="user-a", job_id="job-1", match_score=60.0))
        s.add(Application(id="app-1", user_id="user-a", job_id="job-1",
                          resume_id="r-1", status="drafted"))
        s.add(Application(id="app-2", user_id="user-a", job_id="job-1",
                          resume_id="r-1", status="applied"))
        await s.commit()
    yield Session
    await engine.dispose()


async def test_compute_metrics_math(env):
    async with env() as s:
        m = await compute_metrics(s, "user-a")
    assert m["resumes"] == 1
    assert m["skill_gap_analyses"] == 1
    assert m["matches"] == 2
    assert m["avg_match_score"] == 70.0
    assert m["applications_total"] == 2
    assert m["applications_by_status"]["drafted"] == 1
    assert m["applications_by_status"]["applied"] == 1
    assert m["jobs_in_catalog"] == 1


async def test_generate_upserts_same_week(env):
    async with env() as s:
        first = await generate_weekly_report(s, user_id="user-a")
        await s.commit()
        first_id = str(first.id)
        again = await generate_weekly_report(s, user_id="user-a")
        await s.commit()
        assert str(again.id) == first_id
        rows = (await s.execute(
            __import__("sqlalchemy").select(ProgressReport).where(
                ProgressReport.user_id == "user-a"
            )
        )).scalars().all()
        assert len(rows) == 1


@pytest.fixture
async def api(env):
    Session = env
    async def override_db():
        async with Session() as s:
            try:
                yield s
                await s.commit()
            except Exception:
                await s.rollback()
                raise

    current = {"id": "user-a"}
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=current["id"])
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test/api/v1") as client:
        yield client, current
    app.dependency_overrides.clear()


async def test_report_endpoints_auth_and_isolation(api):
    client, current = api

    r = await client.get("/reports/weekly/latest")
    assert r.status_code == 404

    r = await client.post("/reports/weekly/generate")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["markdown"]
    assert body["metrics"]["resumes"] == 1

    r = await client.get("/reports/weekly/latest")
    assert r.status_code == 200

    r = await client.get("/reports/weekly")
    assert r.status_code == 200
    assert len(r.json()) == 1
    report_id = r.json()[0]["report_id"]

    r = await client.get(f"/reports/weekly/{report_id}")
    assert r.status_code == 200

    current["id"] = "user-b"
    assert (await client.get("/reports/weekly")).json() == []
    r = await client.get(f"/reports/weekly/{report_id}")
    assert r.status_code == 404


async def test_weekly_reports_task_generates_for_all_users(env, monkeypatch):
    import app.tasks.analysis_tasks as tasks

    monkeypatch.setattr(tasks, "session_maker", env)
    result = tasks.weekly_reports_task.apply()
    assert result.result["user_count"] == 2
    assert result.result["generated"] == 2
