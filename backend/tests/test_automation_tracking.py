"""Phase 5/6 tests: application lifecycle/tracking, dashboard overview,
daily & weekly reports, analytics, documents (PDF/DOCX + path guards),
scheduler helpers/beat schedule and the daily Celery tasks."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401 -- register all tables
import app.tasks.analysis_tasks as tasks_mod
from app.agents import application_agent
from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models.job import (
    DailyReport,
    DiscoveryRun,
    Job,
    JobMatch,
    JobSourceRun,
    Notification,
    UserJobPreference,
)
from app.models.resume import Resume
from app.models.user import User
from app.services import discovery as discovery_svc
from app.services import documents as docs
from app.services.application_status import (
    ALLOWED_STATUSES,
    InvalidStatusError,
    InvalidTransitionError,
    allowed_next_statuses,
    validate_transition,
)
from app.tasks.celery_app import (
    build_beat_schedule,
    celery_app,
    local_date_for,
    local_time_to_utc,
)
from app.utils.dependencies import get_current_user

PARSED = {
    "name": "Divyam Garg",
    "email": "divyam@example.test",
    "skills": ["Python", "Docker", "SQL"],
    "experience": [
        {
            "title": "AI Intern",
            "company": "OldCo",
            "start": "2025-01",
            "end": "2025-06",
            "description": "Built Python services for internal tools.",
        }
    ],
    "education": [
        {"degree": "B.Tech", "field": "Computer Science", "year": "2026"}
    ],
    "projects": [
        {
            "name": "RAG Chatbot",
            "description": "Built a Python and Docker RAG chatbot",
            "technologies": ["Python", "Docker"],
        }
    ],
}


async def _stub_llm(monkeypatch):
    async def _no_llm(job, resume):
        raise RuntimeError("LLM disabled in tests")

    monkeypatch.setattr(application_agent, "_llm_cover_letter", _no_llm)


async def _stub_rerank(monkeypatch):
    async def _no_rerank(*args, **kwargs):
        return None

    monkeypatch.setattr("app.graph.match_runner.rerank_jobs", _no_rerank)


@pytest.fixture
async def api(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "GENERATED_DOCS_DIR", str(tmp_path / "generated_docs"))
    monkeypatch.setattr(settings, "ADZUNA_APP_ID", "")
    monkeypatch.setattr(settings, "ADZUNA_APP_KEY", "")
    await _stub_llm(monkeypatch)
    await _stub_rerank(monkeypatch)

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    now = datetime.now(timezone.utc)
    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
        s.add(User(id="user-b", email="b@t.t", hashed_password="x"))
        s.add(Resume(
            id="resume-a", user_id="user-a", parsed_json=PARSED,
            ats_score=70, target_role="AI Engineer",
        ))
        s.add(Resume(
            id="resume-b-unparsed", user_id="user-b", parsed_json=None,
            ats_score=0, target_role="AI Engineer",
        ))
        s.add(Job(
            id="job-1", source="remotive", external_id="j1",
            title="AI Engineer", company="Acme", location="Remote",
            raw_description="Python and Docker for backend services.",
            structured_requirements={"skills": ["Python", "Docker"]},
            work_mode="remote", employment_type="full_time",
            domain="AI/ML", experience_level="entry",
            listing_status="active", posted_at=now,
            expires_at=now + timedelta(days=2),
            url="https://example.test/j1",
        ))
        s.add(Job(
            id="job-ineligible", source="arbeitnow", external_id="j2",
            title="Backend Engineer", company="Beta", location="Remote",
            raw_description="Java and Spring are mandatory. Python and Docker.",
            structured_requirements={"skills": ["Java", "Spring"]},
            work_mode="remote", employment_type="full_time",
            domain="Backend", experience_level="mid",
            listing_status="active", posted_at=now,
            url="https://example.test/j2",
        ))
        s.add(Job(
            id="job-review", source="remoteok", external_id="j3",
            title="Data Analyst", company="Gamma", location="Remote",
            raw_description="Must be authorized to work in India. SQL and Python.",
            structured_requirements={"skills": ["SQL", "Python"]},
            work_mode="remote", employment_type="full_time",
            domain="Data", experience_level="entry",
            listing_status="active", posted_at=now,
            url="https://example.test/j3",
        ))
        await s.commit()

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
        yield client, current, Session, tmp_path

    app.dependency_overrides.clear()
    await engine.dispose()


async def _create_app(client, job_id="job-1", resume_id="resume-a") -> str:
    r = await client.post(
        "/applications", json={"job_id": job_id, "resume_id": resume_id}
    )
    assert r.status_code == 200, r.text
    return r.json()["application_id"]


async def _patch(client, app_id: str, payload: dict):
    r = await client.patch(f"/applications/{app_id}", json=payload)
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------- state machine unit

def test_status_machine_invariants():
    assert {"drafted", "approved", "applied", "withdrawn"} <= set(ALLOWED_STATUSES)
    assert {"discovered", "shortlisted", "needs_review", "interview",
            "assessment", "offer", "rejected", "archived"} <= set(ALLOWED_STATUSES)

    # Same-state requests are no-op (no transition recorded).
    assert validate_transition("drafted", "drafted") is False
    assert validate_transition("applied", "applied") is False
    assert validate_transition("archived", "archived") is False

    # Happy path transitions.
    assert validate_transition("drafted", "approved") is True
    assert validate_transition("approved", "applied") is True
    assert validate_transition("applied", "interview") is True
    assert validate_transition("applied", "assessment") is True
    assert validate_transition("interview", "offer") is True
    assert validate_transition("offer", "withdrawn") is True
    assert validate_transition("rejected", "archived") is True

    # Human-approval invariant: applied is reachable ONLY from approved.
    for current in ALLOWED_STATUSES:
        if current in ("approved", "applied"):
            continue
        with pytest.raises(InvalidTransitionError) as exc:
            validate_transition(current, "applied")
        assert "approval" in str(exc.value).lower()
        assert "applied" not in allowed_next_statuses(current)

    assert "applied" in allowed_next_statuses("approved")
    assert allowed_next_statuses("archived") == []

    with pytest.raises(InvalidStatusError):
        validate_transition("drafted", "hired")
    with pytest.raises(InvalidStatusError):
        validate_transition("drafted", "bogus")
    with pytest.raises(InvalidTransitionError):
        validate_transition("offer", "applied")
    with pytest.raises(InvalidTransitionError):
        validate_transition("archived", "drafted")


# ------------------------------------------- application lifecycle + tracking

async def test_application_lifecycle_tracking_and_events(api):
    client, current, Session, _ = api
    app_id = await _create_app(client, job_id="job-1")

    r = await client.get(f"/applications/{app_id}")
    assert r.status_code == 200
    created = r.json()
    assert created["status"] == "drafted"
    assert created["approved_at"] is None and created["applied_at"] is None
    assert created["job_url"] == "https://example.test/j1"
    assert "approved" in created["allowed_next_statuses"]
    assert "applied" not in created["allowed_next_statuses"]

    events = (await client.get(f"/applications/{app_id}/events")).json()
    assert [(e["from_status"], e["to_status"], e["actor"]) for e in events] == [
        (None, "drafted", "user")
    ]
    assert events[0]["event_id"] and events[0]["created_at"]

    # Same-state PATCH is a no-op and does not create an event.
    r = await client.patch(f"/applications/{app_id}", json={"status": "drafted"})
    assert r.status_code == 200 and r.json()["status"] == "drafted"
    assert len((await client.get(f"/applications/{app_id}/events")).json()) == 1

    # Cannot skip approval; legacy invalid status still yields 400.
    r = await client.patch(f"/applications/{app_id}", json={"status": "applied"})
    assert r.status_code == 400
    assert "approval" in r.json()["detail"].lower()
    for bad in ("hired", "bogus"):
        r = await client.patch(f"/applications/{app_id}", json={"status": bad})
        assert r.status_code == 400
    current_app = (await client.get(f"/applications/{app_id}")).json()
    assert current_app["status"] == "drafted" and current_app["applied_at"] is None
    assert len((await client.get(f"/applications/{app_id}/events")).json()) == 1

    # Tracking fields are saved, partial updates preserve other fields, and
    # explicit nulls clear fields (model_fields_set).
    interview_at = (datetime.now(timezone.utc) + timedelta(days=3)).replace(microsecond=0)
    follow_up_at = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0)
    updated = await _patch(client, app_id, {
        "notes": "Follow up with recruiter on Friday",
        "recruiter_name": "Jane Doe",
        "recruiter_email": "jane@acme.test",
        "recruiter_phone": "+91-9000000000",
        "job_url": "https://acme.test/careers/1",
        "interview_at": interview_at.isoformat(),
        "follow_up_at": follow_up_at.isoformat(),
    })
    assert updated["notes"] == "Follow up with recruiter on Friday"
    assert updated["recruiter_name"] == "Jane Doe"
    assert updated["recruiter_email"] == "jane@acme.test"
    assert updated["recruiter_phone"] == "+91-9000000000"
    assert updated["job_url"] == "https://acme.test/careers/1"
    assert updated["interview_at"] and updated["follow_up_at"]
    assert updated["approved_at"] is None
    # Tracking-only edits never add lifecycle events.
    assert len((await client.get(f"/applications/{app_id}/events")).json()) == 1

    updated = await _patch(client, app_id, {"recruiter_name": "Jane Smith"})
    assert updated["recruiter_name"] == "Jane Smith"
    assert updated["notes"] == "Follow up with recruiter on Friday"

    cleared = await _patch(client, app_id, {"notes": None, "interview_at": None})
    assert cleared["notes"] is None and cleared["interview_at"] is None
    assert cleared["recruiter_name"] == "Jane Smith"
    assert cleared["follow_up_at"]

    # Approve -> apply -> interview -> offer is an explicit human sequence.
    approved = await _patch(client, app_id, {"status": "approved"})
    assert approved["status"] == "approved"
    assert approved["approved_at"] is not None and approved["applied_at"] is None
    assert "applied" in approved["allowed_next_statuses"]

    applied = await _patch(client, app_id, {"status": "applied"})
    assert applied["status"] == "applied"
    assert applied["applied_at"] is not None
    assert applied["approved_at"] is not None

    interviewed = await _patch(client, app_id, {"status": "interview"})
    assert interviewed["status"] == "interview"
    offer = await _patch(client, app_id, {"status": "offer"})
    assert offer["status"] == "offer"
    assert offer["applied_at"] is not None

    # Offer can not move back to applied/drafted.
    r = await client.patch(f"/applications/{app_id}", json={"status": "drafted"})
    assert r.status_code == 400
    archived = await _patch(client, app_id, {"status": "archived"})
    assert archived["status"] == "archived"
    assert archived["allowed_next_statuses"] == []
    r = await client.patch(f"/applications/{app_id}", json={"status": "drafted"})
    assert r.status_code == 400

    events = (await client.get(f"/applications/{app_id}/events")).json()
    assert [(e["from_status"], e["to_status"]) for e in events] == [
        (None, "drafted"),
        ("drafted", "approved"),
        ("approved", "applied"),
        ("applied", "interview"),
        ("interview", "offer"),
        ("offer", "archived"),
    ]
    assert all(e["actor"] == "user" for e in events)
    assert len({e["event_id"] for e in events}) == 6

    # needs_review branch, then withdrawal and archive, on a fresh application.
    app2 = await _create_app(client, job_id="job-1")
    assert app2 != app_id
    await _patch(client, app2, {"status": "needs_review", "notes": "Need to confirm eligibility"})
    await _patch(client, app2, {"status": "approved"})
    await _patch(client, app2, {"status": "applied"})
    withdrawn = await _patch(client, app2, {"status": "withdrawn"})
    assert withdrawn["status"] == "withdrawn"
    await _patch(client, app2, {"status": "archived"})
    events2 = (await client.get(f"/applications/{app2}/events")).json()
    assert [(e["from_status"], e["to_status"]) for e in events2] == [
        (None, "drafted"),
        ("drafted", "needs_review"),
        ("needs_review", "approved"),
        ("approved", "applied"),
        ("applied", "withdrawn"),
        ("withdrawn", "archived"),
    ]

    # Listing includes job info and the tracking fields.
    listing = (await client.get("/applications")).json()
    assert len(listing) == 2
    row = next(x for x in listing if x["application_id"] == app_id)
    assert row["job_title"] == "AI Engineer" and row["company"] == "Acme"
    assert row["notes"] is None and row["recruiter_name"] == "Jane Smith"

    # Ownership isolation.
    current["id"] = "user-b"
    assert (await client.get(f"/applications/{app_id}")).status_code == 404
    assert (await client.patch(
        f"/applications/{app_id}", json={"status": "archived"}
    )).status_code == 404
    assert (await client.get(f"/applications/{app_id}/events")).status_code == 404
    assert (await client.get("/applications")).json() == []


# ------------------------------------------------------------- dashboard API

async def test_dashboard_overview_aggregates_user_data(api):
    client, current, Session, _ = api
    today = datetime.now(timezone.utc).date()

    r = await client.post("/matches/run", json={"resume_id": "resume-a"})
    assert r.status_code == 200, r.text
    assert r.json()["count"] == 3

    assert (await client.patch(
        "/jobs/job-review/state", json={"is_saved": True}
    )).status_code == 200
    assert (await client.patch(
        "/jobs/job-ineligible/state",
        json={"is_excluded": True, "reason": "Not a fit"},
    )).status_code == 200

    app_id = await _create_app(client, job_id="job-1")
    interview_at = (datetime.now(timezone.utc) + timedelta(days=3)).replace(microsecond=0)
    follow_up_at = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0)
    await _patch(client, app_id, {
        "interview_at": interview_at.isoformat(),
        "follow_up_at": follow_up_at.isoformat(),
    })
    await _patch(client, app_id, {"status": "approved"})
    await _patch(client, app_id, {"status": "applied"})
    await _patch(client, app_id, {"status": "interview"})

    async with Session() as s:
        s.add(Notification(
            user_id="user-a", kind="match", title="New match",
            body="AI Engineer at Acme", link="/jobs/job-1",
            severity="info", is_read=False, dedupe_key="dash-notif-1",
        ))
        s.add(DiscoveryRun(
            user_id="user-a", run_key="manual:dashboard-test", run_date=today,
            trigger="manual", status="success",
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
            stats={"jobs_fetched": 5, "jobs_inserted": 2, "sources_succeeded": 1},
        ))
        s.add(JobSourceRun(
            user_id="user-a", source="remotive", trigger="manual",
            status="failed", started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc), error_message="provider timeout",
        ))
        await s.commit()

    daily = await client.post("/reports/daily/generate")
    assert daily.status_code == 200, daily.text
    report_id = daily.json()["report_id"]

    r = await client.get("/dashboard/overview")
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {
        "generated_at", "counts", "match_classification",
        "applications_by_status", "top_opportunities",
        "pending_review_items", "upcoming_deadlines", "upcoming_interviews",
        "upcoming_followups", "latest_discovery", "latest_daily_report",
        "recent_notifications", "source_issues",
    }
    assert body["counts"] == {
        "saved_jobs": 1, "excluded_jobs": 1, "matches_total": 3,
        "applications_total": 1, "pending_reviews": 0,
        "unread_notifications": 1,
    }
    mc = body["match_classification"]
    assert set(mc) == {
        "excellent", "strong", "moderate", "low",
        "needs_review", "ineligible", "unclassified",
    }
    assert sum(mc.values()) == 3
    assert mc["needs_review"] == 1 and mc["ineligible"] == 1
    assert mc["unclassified"] == 0

    assert set(body["applications_by_status"]) == set(ALLOWED_STATUSES)
    assert body["applications_by_status"]["interview"] == 1
    assert sum(body["applications_by_status"].values()) == 1

    top = body["top_opportunities"]
    assert len(top) == 2
    assert {x["job_id"] for x in top} == {"job-1", "job-review"}
    for item in top:
        assert set(item) == {
            "job_id", "title", "company", "location", "url", "source",
            "work_mode", "match_score", "suitability_score", "priority_score",
            "classification", "eligibility_status", "main_reasons", "skill_gaps",
        }
        assert item["classification"] != "Ineligible"
        assert item["eligibility_status"] in ("eligible", "needs_review")
        assert item["suitability_score"] is not None
        assert item["priority_score"] is not None
    assert body["pending_review_items"] == []

    deadlines = body["upcoming_deadlines"]
    assert len(deadlines) == 1 and deadlines[0]["job_id"] == "job-1"

    interviews = body["upcoming_interviews"]
    assert len(interviews) == 1
    assert interviews[0]["application_id"] == app_id
    assert interviews[0]["job_title"] == "AI Engineer"
    followups = body["upcoming_followups"]
    assert len(followups) == 1 and followups[0]["application_id"] == app_id

    latest = body["latest_discovery"]
    assert latest is not None
    assert latest["trigger"] == "manual" and latest["status"] == "success"
    assert latest["run_date"] == today.isoformat()
    assert latest["stats"]["jobs_fetched"] == 5

    latest_report = body["latest_daily_report"]
    assert latest_report is not None
    assert latest_report["report_id"] == report_id
    assert latest_report["report_date"] == today.isoformat()

    notifs = body["recent_notifications"]
    assert len(notifs) == 1 and notifs[0]["title"] == "New match"
    assert notifs[0]["is_read"] is False
    issues = body["source_issues"]
    assert len(issues) == 1
    assert issues[0]["source"] == "remotive"
    assert issues[0]["last_error"] == "provider timeout"
    assert issues[0]["error_count"] == 1

    # A drafted application shows in pending reviews with allowed actions.
    app2 = await _create_app(client, job_id="job-review")
    body2 = (await client.get("/dashboard/overview")).json()
    assert body2["counts"]["pending_reviews"] == 1
    assert body2["counts"]["applications_total"] == 2
    assert body2["applications_by_status"]["drafted"] == 1
    pending = body2["pending_review_items"]
    assert len(pending) == 1 and pending[0]["application_id"] == app2
    assert pending[0]["job_id"] == "job-review"
    assert pending[0]["job_title"] == "Data Analyst"
    assert "approved" in pending[0]["allowed_next_statuses"]
    assert "applied" not in pending[0]["allowed_next_statuses"]

    # Marking the notification read updates the unread counter.
    notif_id = await client.get("/notifications/unread-count")
    assert notif_id.json()["unread_count"] == 1
    nid = (await client.get("/notifications")).json()["notifications"][0]["notification_id"]
    assert (await client.patch(f"/notifications/{nid}/read")).status_code == 200
    body3 = (await client.get("/dashboard/overview")).json()
    assert body3["counts"]["unread_notifications"] == 0

    # Another user's dashboard is empty and isolated.
    current["id"] = "user-b"
    other = (await client.get("/dashboard/overview")).json()
    assert other["counts"] == {
        "saved_jobs": 0, "excluded_jobs": 0, "matches_total": 0,
        "applications_total": 0, "pending_reviews": 0,
        "unread_notifications": 0,
    }
    assert all(v == 0 for v in other["match_classification"].values())
    assert all(v == 0 for v in other["applications_by_status"].values())
    assert other["top_opportunities"] == []
    assert other["pending_review_items"] == []
    assert other["upcoming_deadlines"] == []
    assert other["upcoming_interviews"] == []
    assert other["upcoming_followups"] == []
    assert other["latest_discovery"] is None
    assert other["latest_daily_report"] is None
    assert other["recent_notifications"] == []
    assert other["source_issues"] == []


# ------------------------------------------------------------ daily reports

async def test_daily_report_api_generation_upsert_and_isolation(api):
    client, current, Session, _ = api
    today = datetime.now(timezone.utc).date()
    now = datetime.now(timezone.utc)

    assert (await client.post("/matches/run", json={"resume_id": "resume-a"})).status_code == 200
    app_id = await _create_app(client, job_id="job-1")
    await _patch(client, app_id, {"status": "approved"})
    await _patch(client, app_id, {"status": "applied"})

    async with Session() as s:
        run = DiscoveryRun(
            user_id="user-a",
            run_key=f"scheduled:{today.isoformat()}:user-a",
            run_date=today, trigger="scheduled", status="success",
            started_at=now, finished_at=now,
            stats={
                "jobs_fetched": 12, "jobs_normalized": 9,
                "jobs_inserted": 4, "jobs_updated": 2,
                "jobs_duplicates": 3, "jobs_rejected": 1,
                "jobs_rejected_preferences": 1,
                "sources_succeeded": 2, "sources_failed": 1,
                "excellent_matches": 1,
            },
        )
        s.add(run)
        await s.flush()
        s.add(JobSourceRun(
            discovery_run_id=run.id, user_id="user-a", source="arbeitnow",
            trigger="scheduled", status="failed", started_at=now,
            finished_at=now, error_message="timeout while fetching",
        ))
        await s.commit()

    r = await client.post(f"/reports/daily/generate?report_date={today.isoformat()}")
    assert r.status_code == 200, r.text
    report = r.json()
    report_id = report["report_id"]
    assert report["report_date"] == today.isoformat()
    metrics = report["metrics"]
    assert metrics["report_date"] == today.isoformat()
    assert metrics["jobs_discovered"] == 12
    assert metrics["jobs_normalized"] == 9
    assert metrics["unique_jobs_added"] == 4
    assert metrics["jobs_updated"] == 2
    assert metrics["duplicates_ignored"] == 3
    assert metrics["sources_succeeded"] == 2
    assert metrics["sources_failed"] == 1
    assert metrics["discovery_runs"] == 1
    assert metrics["jobs_rejected_preferences"] == 1
    assert metrics["jobs_rejected_eligibility"] == 1
    assert metrics["jobs_matching_profile"] == 2
    assert metrics["ineligible_matches"] == 1
    assert metrics["failed_sources"] == [{
        "source": "arbeitnow",
        "error": "timeout while fetching",
        "at": metrics["failed_sources"][0]["at"],
    }]
    assert metrics["failed_sources"][0]["at"]
    assert metrics["new_application_drafts"] == 1
    assert metrics["approved_applications"] == 1
    assert metrics["applications_submitted"] == 1
    assert metrics["pending_reviews"] == 0
    assert metrics["applications_by_status"] == {"applied": 1}
    assert len(metrics["upcoming_deadlines"]) == 1
    assert metrics["upcoming_deadlines"][0]["job_id"] == "job-1"
    assert len(metrics["top_opportunities"]) == 2
    assert {x["job_id"] for x in metrics["top_opportunities"]} == {"job-1", "job-review"}
    assert metrics["current_match_counts"]["evaluated"] == 3
    assert metrics["current_match_counts"]["ineligible"] == 1
    assert metrics["current_match_counts"]["needs_review"] == 1

    md = report["markdown"]
    assert md.startswith(f"# Daily Job-Hunting Report — {today.isoformat()}")
    assert "## Discovery" in md
    assert "## Applications" in md
    assert "## Failed Sources" in md
    assert "- arbeitnow: timeout while fetching" in md
    assert "## Upcoming Deadlines (next 7 days)" in md
    assert "## Top Opportunities" in md
    assert "AI Engineer" in md and "Acme" in md
    assert "https://example.test/j1" in md
    assert "Backend Engineer" not in md

    # Latest, by-date, by-id and list endpoints.
    latest = await client.get("/reports/daily/latest")
    assert latest.status_code == 200 and latest.json()["report_id"] == report_id
    by_date = await client.get(f"/reports/daily/{today.isoformat()}")
    assert by_date.status_code == 200 and by_date.json()["markdown"] == md
    by_id = await client.get(f"/reports/daily/{report_id}")
    assert by_id.status_code == 200 and by_id.json()["report_id"] == report_id
    assert (await client.get("/reports/daily/1999-01-01")).status_code == 404
    listing = (await client.get("/reports/daily")).json()
    assert len(listing) == 1
    assert listing[0]["report_id"] == report_id
    assert "markdown" not in listing[0]
    assert listing[0]["metrics"]["jobs_discovered"] == 12

    # Invalid date rejected.
    bad = await client.post("/reports/daily/generate?report_date=not-a-date")
    assert bad.status_code == 400

    # Re-generating the same day upserts the same report and refreshes metrics.
    app2 = await _create_app(client, job_id="job-review")
    r2 = await client.post(f"/reports/daily/generate?report_date={today.isoformat()}")
    assert r2.status_code == 200
    report2 = r2.json()
    assert report2["report_id"] == report_id
    assert report2["metrics"]["new_application_drafts"] == 2
    assert report2["metrics"]["pending_reviews"] == 1
    assert len((await client.get("/reports/daily")).json()) == 1
    async with Session() as s:
        rows = (await s.execute(
            select(DailyReport).where(DailyReport.user_id == "user-a")
        )).scalars().all()
        assert len(rows) == 1 and str(rows[0].id) == report_id
    assert app2

    # Ownership: another user can not read the report, sees an empty list,
    # and generating their own report is isolated.
    current["id"] = "user-b"
    assert (await client.get("/reports/daily")).json() == []
    assert (await client.get("/reports/daily/latest")).status_code == 404
    assert (await client.get(f"/reports/daily/{report_id}")).status_code == 404
    assert (await client.get(f"/reports/daily/{today.isoformat()}")).status_code == 404

    own = await client.post(f"/reports/daily/generate?report_date={today.isoformat()}")
    assert own.status_code == 200
    own_body = own.json()
    assert own_body["report_id"] != report_id
    assert own_body["metrics"]["jobs_discovered"] == 0
    assert own_body["metrics"]["top_opportunities"] == []
    assert own_body["metrics"]["failed_sources"] == []
    assert "No ranked opportunities yet" in own_body["markdown"]
    assert len((await client.get("/reports/daily")).json()) == 1


# ----------------------------------------------------- weekly report + analytics

async def test_weekly_report_extended_metrics_and_analytics(api):
    client, current, Session, _ = api
    today = datetime.now(timezone.utc).date()
    now = datetime.now(timezone.utc)

    assert (await client.post("/matches/run", json={"resume_id": "resume-a"})).status_code == 200

    async with Session() as s:
        s.add(DiscoveryRun(
            user_id="user-a", run_key="manual:analytics-test", run_date=today,
            trigger="manual", status="success", started_at=now, finished_at=now,
            stats={"jobs_fetched": 8, "jobs_inserted": 3, "sources_succeeded": 1},
        ))
        s.add(JobSourceRun(
            user_id="user-a", source="remotive", trigger="manual",
            status="success", started_at=now, finished_at=now,
            duration_ms=120, jobs_fetched=8, jobs_normalized=6,
            jobs_inserted=3, jobs_rejected=1,
        ))
        s.add(JobSourceRun(
            user_id="user-a", source="arbeitnow", trigger="manual",
            status="failed", started_at=now, finished_at=now,
            rate_limited=True, error_message="503 unavailable",
        ))
        await s.commit()

    # Pipeline: 4 applications across the 3 jobs.
    # app1: offer (with interview scheduled), app2: interview, app3: applied,
    # app4: rejected (after being applied).
    app1 = await _create_app(client, job_id="job-1")
    await _patch(client, app1, {"status": "approved"})
    await _patch(client, app1, {"status": "applied"})
    interview_at = (now + timedelta(days=4)).replace(microsecond=0)
    await _patch(client, app1, {
        "status": "interview", "interview_at": interview_at.isoformat(),
    })
    await _patch(client, app1, {"status": "offer"})

    app2 = await _create_app(client, job_id="job-ineligible")
    await _patch(client, app2, {"status": "approved"})
    await _patch(client, app2, {"status": "applied"})
    await _patch(client, app2, {"status": "interview"})

    app3 = await _create_app(client, job_id="job-review")
    await _patch(client, app3, {"status": "approved"})
    await _patch(client, app3, {"status": "applied"})

    app4 = await _create_app(client, job_id="job-1")
    await _patch(client, app4, {"status": "approved"})
    await _patch(client, app4, {"status": "applied"})
    await _patch(client, app4, {
        "status": "rejected", "rejection_reason": "Position filled",
    })
    rejected = (await client.get(f"/applications/{app4}")).json()
    assert rejected["status"] == "rejected"
    assert rejected["rejection_reason"] == "Position filled"

    r = await client.post("/reports/weekly/generate")
    assert r.status_code == 200, r.text
    body = r.json()
    report_id = body["report_id"]
    week_start = today - timedelta(days=today.weekday())
    assert body["week_start"] == week_start.isoformat()
    metrics = body["metrics"]

    # Legacy keys preserved.
    assert metrics["resumes"] == 1
    assert metrics["skill_gap_analyses"] == 0
    assert metrics["matches"] == 3
    assert metrics["avg_match_score"] is not None
    assert metrics["applications_total"] == 4
    assert metrics["jobs_in_catalog"] == 3
    for key in ("drafted", "approved", "applied", "withdrawn"):
        assert key in metrics["applications_by_status"]
    assert metrics["applications_by_status"]["offer"] == 1
    assert metrics["applications_by_status"]["interview"] == 1
    assert metrics["applications_by_status"]["applied"] == 1
    assert metrics["applications_by_status"]["rejected"] == 1

    # Extended Phase 6 keys.
    for key in (
        "week_over_week", "application_conversion", "application_activity",
        "most_successful_job_sources", "domain_trends", "common_skill_gaps",
        "skill_gap_total_events", "interview_offer_progress",
    ):
        assert key in metrics, key

    conv = metrics["application_conversion"]
    assert conv["applications_total"] == 4
    assert conv["approved_or_beyond"] == 4
    assert conv["submitted"] == 4
    assert conv["interviews"] == 2
    assert conv["offers"] == 1
    assert conv["rejections"] == 1
    assert conv["min_ratio_sample"] == 3
    assert conv["approval_rate"] == {
        "numerator": 4, "denominator": 4, "sample_size": 4,
        "value": 1.0, "percent": 100.0, "reliable": True,
    }
    assert conv["application_to_interview_ratio"] == {
        "numerator": 2, "denominator": 4, "sample_size": 4,
        "value": 0.5, "percent": 50.0, "reliable": True,
    }
    # Denominator below MIN_RATIO_SAMPLE -> ratio withheld, not misleading.
    assert conv["interview_to_offer_ratio"] == {
        "numerator": 1, "denominator": 2, "sample_size": 2,
        "value": None, "percent": None, "reliable": False,
    }

    progress = metrics["interview_offer_progress"]
    assert progress["submitted"] == 4
    assert progress["assessment"] == 0
    assert progress["interview"] == 2
    assert progress["offer"] == 1
    assert progress["rejected"] == 1
    assert progress["withdrawn"] == 0
    assert progress["current_status_counts"]["offer"] == 1

    wow = metrics["week_over_week"]
    assert wow["week_start"] == week_start.isoformat()
    assert wow["previous_report_available"] is False
    for key in ("resumes", "matches", "avg_match_score", "applications_total"):
        item = wow["deltas"][key]
        assert set(item) == {"current", "previous", "delta"}
        assert item["previous"] is None and item["delta"] is None
    assert wow["deltas"]["applications_total"]["current"] == 4
    assert wow["deltas"]["matches"]["current"] == 3

    activity = metrics["application_activity"]
    assert activity["week_start"] == week_start.isoformat()
    cur = activity["current_week"]
    assert cur["applications_created"] == 4
    assert cur["applications_approved"] == 4
    assert cur["applications_submitted"] == 4
    assert cur["matches_created"] == 3
    assert activity["previous_week"] == {
        "applications_created": 0, "applications_approved": 0,
        "applications_submitted": 0, "matches_created": 0,
    }
    act_deltas = wow["activity"]
    assert act_deltas["applications_created"]["current"] == 4
    assert act_deltas["applications_created"]["previous"] == 0

    sources = metrics["most_successful_job_sources"]
    assert [s["source"] for s in sources] == ["remotive", "arbeitnow", "remoteok"]
    by_source = {s["source"]: s for s in sources}
    assert by_source["remotive"]["matches"] == 1
    assert by_source["remotive"]["applications"] == 2
    assert by_source["remotive"]["submitted"] == 2
    assert by_source["remotive"]["interviews"] == 1
    assert by_source["remotive"]["offers"] == 1
    assert by_source["arbeitnow"]["applications"] == 1
    assert by_source["arbeitnow"]["submitted"] == 1
    assert by_source["arbeitnow"]["interviews"] == 1
    assert by_source["arbeitnow"]["offers"] == 0
    assert by_source["remoteok"]["interviews"] == 0

    domains = metrics["domain_trends"]
    assert [d["domain"] for d in domains] == ["AI/ML", "Backend", "Data"]
    by_domain = {d["domain"]: d for d in domains}
    assert by_domain["AI/ML"]["matches"] == 1
    assert by_domain["AI/ML"]["applications"] == 2
    assert by_domain["Backend"]["applications"] == 1
    assert by_domain["Data"]["matches"] == 1

    gaps = metrics["common_skill_gaps"]
    # "Spring" now normalizes to canonical "Spring Boot" (taxonomy v1)
    assert [g["skill"] for g in gaps] == ["Java", "Spring Boot"]
    assert all(g["count"] == 1 and g["from_matches"] == 1 and g["from_analyses"] == 0 for g in gaps)
    assert metrics["skill_gap_total_events"] == 2

    markdown = body["markdown"]
    assert markdown.startswith(f"# Weekly Progress Report — week of {week_start.isoformat()}")
    for heading in (
        "## Snapshot", "## Highlights", "## Week-over-Week",
        "## Application Conversion", "## Most Successful Job Sources",
        "## Domain Trends", "## Common Skill Gaps",
        "## Interview & Offer Progress",
    ):
        assert heading in markdown, heading
    assert "no previous report" in markdown

    # Weekly report endpoints + ownership.
    latest = await client.get("/reports/weekly/latest")
    assert latest.status_code == 200 and latest.json()["report_id"] == report_id
    detail = await client.get(f"/reports/weekly/{report_id}")
    assert detail.status_code == 200 and detail.json()["markdown"] == markdown
    weekly_list = (await client.get("/reports/weekly")).json()
    assert len(weekly_list) == 1 and weekly_list[0]["report_id"] == report_id
    assert "markdown" not in weekly_list[0]

    analytics = await client.get("/reports/analytics?days=30")
    assert analytics.status_code == 200, analytics.text
    data = analytics.json()
    assert data["range"] == {
        "days": 30,
        "start_date": (today - timedelta(days=29)).isoformat(),
        "end_date": today.isoformat(),
    }
    discovered = data["jobs_discovered_over_time"]
    assert len(discovered) == 30
    today_disc = next(x for x in discovered if x["date"] == today.isoformat())
    assert today_disc == {
        "date": today.isoformat(), "discovered": 8, "unique_added": 3,
    }
    submitted_series = data["applications_submitted_over_time"]
    assert len(submitted_series) == 30
    today_sub = next(x for x in submitted_series if x["date"] == today.isoformat())
    assert today_sub == {"date": today.isoformat(), "submitted": 4, "created": 4}
    matches_series = data["matches_created_over_time"]
    assert len(matches_series) == 30
    today_matches = next(x for x in matches_series if x["date"] == today.isoformat())
    assert today_matches == {"date": today.isoformat(), "matches": 3}

    dist = data["match_distribution"]
    assert dist["total"] == 3
    assert dist["counts"]["needs_review"] == 1
    assert dist["counts"]["ineligible"] == 1
    assert dist["counts"]["unclassified"] == 0
    assert sum(dist["counts"].values()) == 3
    assert dist["eligibility"] == {
        "eligible": 1, "needs_review": 1, "ineligible": 1, "unknown": 0,
    }

    status_dist = data["application_status_distribution"]
    assert status_dist["total"] == 4
    assert status_dist["counts"]["offer"] == 1
    assert status_dist["counts"]["interview"] == 1
    assert status_dist["counts"]["applied"] == 1
    assert status_dist["counts"]["rejected"] == 1
    assert status_dist["counts"]["drafted"] == 0
    assert sum(status_dist["counts"].values()) == 4

    aconv = data["conversion"]
    assert aconv == data["application_conversion"]
    assert aconv["applications_total"] == 4
    assert aconv["approved_or_beyond"] == 4
    assert aconv["submitted"] == 4
    assert aconv["interviews"] == 2
    assert aconv["offers"] == 1
    assert aconv["min_ratio_sample"] == 3
    assert aconv["reliable"] is True
    assert aconv["approval_rate"]["value"] == 1.0
    assert aconv["approval_rate"]["reliable"] is True
    assert aconv["application_to_interview_ratio"]["value"] == 0.5
    assert aconv["application_to_interview_ratio"]["reliable"] is True
    assert aconv["interview_to_offer_ratio"]["value"] is None
    assert aconv["interview_to_offer_ratio"]["reliable"] is False

    perf = {x["source"]: x for x in data["source_performance"]}
    assert set(perf) == {"remotive", "arbeitnow", "remoteok"}
    assert perf["remotive"]["jobs_fetched_total"] == 8
    assert perf["remotive"]["jobs_normalized_total"] == 6
    assert perf["remotive"]["jobs_stored_total"] == 3
    assert perf["remotive"]["jobs_rejected_total"] == 1
    assert perf["remotive"]["avg_duration_ms"] == 120.0
    assert perf["remotive"]["matches"] == 1
    assert perf["remotive"]["applications"] == 2
    assert perf["remotive"]["submitted"] == 2
    assert perf["remotive"]["interviews"] == 1
    assert perf["remotive"]["offers"] == 1
    assert perf["remotive"]["error_count"] == 0
    assert perf["arbeitnow"]["last_run"]["status"] == "failed"
    assert perf["arbeitnow"]["last_error"] == "503 unavailable"
    assert perf["arbeitnow"]["error_count"] == 1
    assert perf["arbeitnow"]["rate_limit_events"] == 1
    assert perf["arbeitnow"]["matches"] == 1
    assert perf["arbeitnow"]["applications"] == 1
    assert perf["arbeitnow"]["interviews"] == 1
    assert perf["remoteok"]["matches"] == 1
    assert perf["remoteok"]["applications"] == 1
    assert perf["remoteok"]["interviews"] == 0

    adomains = {x["domain"]: x for x in data["domain_distribution"]}
    assert set(adomains) == {"AI/ML", "Backend", "Data"}
    assert adomains["AI/ML"]["matches"] == 1
    assert adomains["AI/ML"]["applications"] == 2
    assert adomains["AI/ML"]["avg_match_score"] is not None

    agaps = data["skill_gap_frequency"]
    assert [g["skill"] for g in agaps] == ["Java", "Spring Boot"]
    assert all(g["count"] == 1 and g["from_matches"] == 1 and g["from_analyses"] == 0 for g in agaps)

    aiop = data["interview_offer_progress"]
    assert aiop == {
        "submitted": 4, "assessment": 0, "interview": 2,
        "offer": 1, "rejected": 1, "withdrawn": 0,
    }
    assert data["summary"] == {
        "applications_total": 4, "submitted_total": 4, "matches_total": 3,
    }

    # Other user: weekly reports hidden and analytics all zero/empty.
    current["id"] = "user-b"
    assert (await client.get("/reports/weekly")).json() == []
    assert (await client.get("/reports/weekly/latest")).status_code == 404
    assert (await client.get(f"/reports/weekly/{report_id}")).status_code == 404

    other = (await client.get("/reports/analytics?days=30")).json()
    assert other["summary"] == {
        "applications_total": 0, "submitted_total": 0, "matches_total": 0,
    }
    assert other["source_performance"] == []
    assert other["domain_distribution"] == []
    assert other["skill_gap_frequency"] == []
    assert other["match_distribution"]["total"] == 0
    assert other["application_status_distribution"]["total"] == 0
    assert other["conversion"]["applications_total"] == 0
    assert other["conversion"]["reliable"] is False
    assert all(x["discovered"] == 0 and x["unique_added"] == 0
               for x in other["jobs_discovered_over_time"])
    assert all(x["submitted"] == 0 and x["created"] == 0
               for x in other["applications_submitted_over_time"])
    assert all(x["matches"] == 0 for x in other["matches_created_over_time"])

    # Analytics validation: days bounds.
    assert (await client.get("/reports/analytics?days=0")).status_code == 422
    assert (await client.get("/reports/analytics?days=400")).status_code == 422


# ------------------------------------------------------------- documents unit

def test_document_rendering_sanitization_and_path_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "GENERATED_DOCS_DIR", str(tmp_path / "docs"))

    assert docs.sanitize_latin1("Hello — “world” • ₹500…") == 'Hello - "world" - INR 500...'
    assert docs.sanitize_latin1("café") == "café"
    assert docs.sanitize_latin1("中文") == "??"
    assert docs.sanitize_latin1(None) == ""
    assert docs.sanitize_latin1("a\x00b\tc\nd") == "ab\tc\nd"

    assert docs.safe_component("../../etc/passwd") == "etc_passwd"
    assert docs.safe_component("a/b") == "a_b"
    assert docs.safe_component("") == "user"
    assert docs.safe_component("..") == "user"
    assert docs.safe_component("._hidden_.") == "hidden"
    assert len(docs.safe_component("x" * 300)) == 120
    assert all(ch.isalnum() or ch in "._-" for ch in docs.safe_component("a b@c#d"))

    tailored = {
        "name": "Divyam Garg",
        "email": "divyam@example.test",
        "phone": "+91-9000000000",
        "location": "Pune, India",
        "summary": "AI engineer — building RAG systems with ₹ budget.",
        "skills": ["Python", "Docker", "SQL"],
        "experience": [{
            "title": "AI Intern", "company": "OldCo",
            "start": "2025-01", "end": "2025-06",
            "description": "Built Python services.",
            "bullets": ["Cut latency by 30%"],
        }],
        "projects": [{
            "name": "RAG Chatbot",
            "description": "Python + Docker chatbot",
            "technologies": ["Python", "Docker"],
            "link": "https://example.test/project",
        }],
        "education": [{
            "degree": "B.Tech", "field": "Computer Science",
            "institution": "MIT", "year": "2026", "gpa": "8.5",
        }],
        "certifications": [{
            "name": "AWS Certified", "issuer": "Amazon", "year": "2025",
        }],
    }
    sections = docs.resume_sections(tailored)
    titles = [t for t, _ in sections]
    assert titles == [
        "Professional Summary", "Skills", "Experience",
        "Projects", "Education", "Certifications",
    ]
    by_title = dict(sections)
    assert by_title["Skills"] == ["Python, Docker, SQL"]
    exp_lines = by_title["Experience"]
    assert any("AI Intern - OldCo" in line for line in exp_lines)
    assert "Cut latency by 30%" in " ".join(exp_lines)
    assert any("RAG Chatbot" in line for line in by_title["Projects"])
    assert "Technologies: Python, Docker" in by_title["Projects"]
    assert any("B.Tech in Computer Science - MIT" in line and "GPA: 8.5" in line
               for line in by_title["Education"])
    assert any("AWS Certified - Amazon (2025)" in line for line in by_title["Certifications"])

    pdf = docs.render_resume_pdf(tailored)
    assert pdf.startswith(b"%PDF") and len(pdf) > 1000
    docx = docs.render_resume_docx(tailored)
    assert docx.startswith(b"PK") and len(docx) > 1000

    cover_pdf = docs.render_cover_letter_pdf(
        "Dear Hiring Manager — I build ₹-aware systems.\n\nSincerely,\nDivyam"
    )
    assert cover_pdf.startswith(b"%PDF")
    cover_docx = docs.render_cover_letter_docx("Dear Hiring Manager\n\nSincerely,\nDivyam")
    assert cover_docx.startswith(b"PK")

    answers = [
        {"question": "Why do you want this role?", "generated_answer": "Because Python."},
        {"question": "Salary expectations?", "effective_answer": None},
    ]
    assert docs.render_answers_pdf(answers).startswith(b"%PDF")
    assert docs.render_answers_docx(answers).startswith(b"PK")

    # Unicode / emoji / empty content never crashes PDF rendering.
    weird = docs.render_resume_pdf({
        **tailored,
        "name": "Divyam 🚀 中文",
        "skills": ["Café", "JavaScript"],
        "summary": "Built 100% systems — ₹5L budget 🚀",
    })
    assert weird.startswith(b"%PDF")
    assert docs.render_resume_pdf({}).startswith(b"%PDF")
    assert docs.render_cover_letter_pdf("").startswith(b"%PDF")
    assert docs.resume_sections({"skills": "Python, SQL"}) == [("Skills", ["Python, SQL"])]

    # Saving is confined to the user's own directory.
    paths = docs.save_resume_documents("user-a", "variant/../../evil", tailored)
    assert paths["pdf_path"].startswith("user-a/")
    assert paths["pdf_path"].endswith(".pdf")
    assert paths["docx_path"].endswith(".docx")
    assert "/" not in paths["pdf_path"].split("/", 1)[1]
    pdf_file = tmp_path / "docs" / paths["pdf_path"]
    docx_file = tmp_path / "docs" / paths["docx_path"]
    assert pdf_file.is_file() and docx_file.is_file()
    assert pdf_file.read_bytes().startswith(b"%PDF")
    assert docx_file.read_bytes().startswith(b"PK")

    resolved = docs.resolve_document_path("user-a", paths["pdf_path"])
    assert resolved is not None and resolved.is_file()
    assert docs.resolve_document_path("user-a", None) is None
    assert docs.resolve_document_path("user-a", "user-a/missing.pdf") is None
    assert docs.resolve_document_path("user-a", "../outside.pdf") is None
    assert docs.resolve_document_path("user-b", paths["pdf_path"]) is None

    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"%PDF-1.4 outside")
    assert docs.resolve_document_path("user-a", str(outside)) is None

    user_dir = docs.user_docs_dir("../../weird user")
    assert user_dir.is_dir()
    assert user_dir.parent == (tmp_path / "docs").resolve() or user_dir.parent == tmp_path / "docs"


# ----------------------------------------------------- scheduler + Celery beat

def test_scheduler_helpers_and_beat_schedule():
    assert local_time_to_utc(7, 0, "Asia/Kolkata") == (1, 30)
    assert local_time_to_utc(21, 0, "Asia/Kolkata") == (15, 30)
    assert local_time_to_utc(7, 15, "UTC") == (7, 15)
    assert local_time_to_utc(7, 30, "Not/AZone") == (7, 30)

    now = datetime(2026, 12, 30, 20, 0, tzinfo=timezone.utc)
    assert local_date_for("Asia/Kolkata", now=now) == date(2026, 12, 31)
    assert local_date_for("UTC", now=now) == date(2026, 12, 30)
    assert local_date_for("Bad/Zone", now=now) == date(2026, 12, 30)

    custom = build_beat_schedule(SimpleNamespace(
        DAILY_DISCOVERY_ENABLED=True,
        DAILY_DISCOVERY_HOUR=7,
        DAILY_DISCOVERY_MINUTE=0,
        DAILY_DISCOVERY_TIMEZONE="Asia/Kolkata",
        DAILY_REPORT_ENABLED=True,
        DAILY_REPORT_HOUR=21,
        DAILY_REPORT_MINUTE=0,
        SYNC_NEW_JOBS_ENABLED=True,
        SYNC_NEW_JOBS_EVERY_HOURS=6,
        SYNC_VERIFY_ENABLED=True,
        SYNC_VERIFY_EVERY_HOURS=24,
        SYNC_EXPIRE_DAILY=True,
    ))
    assert custom["daily-job-discovery"]["task"] == "career.daily_job_discovery"
    assert custom["daily-job-discovery"]["schedule"].hour == {1}
    assert custom["daily-job-discovery"]["schedule"].minute == {30}
    assert custom["daily-job-reports"]["task"] == "career.daily_reports"
    assert custom["daily-job-reports"]["schedule"].hour == {15}
    assert custom["daily-job-reports"]["schedule"].minute == {30}
    weekly = custom["weekly-progress-reports"]
    assert weekly["task"] == "career.weekly_reports"
    assert weekly["schedule"].hour == {8}
    assert weekly["schedule"].minute == {0}
    assert weekly["schedule"].day_of_week == {1}  # Monday (unchanged, UTC)
    # Aggregation-engine sync tasks are scheduled from their own cadences.
    assert custom["sync-new-jobs"]["task"] == "career.sync_new_jobs"
    assert custom["verify-jobs"]["task"] == "career.verify_jobs"
    assert custom["expire-jobs"]["task"] == "career.expire_jobs"

    # Disabled flags remove daily jobs and the sync tasks; weekly reports remain.
    disabled = build_beat_schedule(SimpleNamespace(
        DAILY_DISCOVERY_ENABLED=False,
        DAILY_DISCOVERY_HOUR=7,
        DAILY_DISCOVERY_MINUTE=0,
        DAILY_DISCOVERY_TIMEZONE="Asia/Kolkata",
        DAILY_REPORT_ENABLED=False,
        DAILY_REPORT_HOUR=21,
        DAILY_REPORT_MINUTE=0,
        SYNC_NEW_JOBS_ENABLED=False,
        SYNC_VERIFY_ENABLED=False,
        SYNC_EXPIRE_DAILY=False,
    ))
    assert set(disabled) == {"weekly-progress-reports"}

    assert celery_app.conf.timezone == "UTC"
    assert celery_app.conf.enable_utc is True
    assert celery_app.conf.task_time_limit == 600
    assert celery_app.conf.task_soft_time_limit == 540
    assert celery_app.conf.task_acks_late is True
    assert {"daily-job-discovery", "daily-job-reports", "weekly-progress-reports"} <= set(
        celery_app.conf.beat_schedule
    )
    for task_name in (
        "career.daily_job_discovery", "career.daily_reports",
        "career.weekly_reports", "career.analyze_resume",
        "career.match_jobs", "career.draft_application",
    ):
        assert task_name in celery_app.tasks


# ------------------------------------------------------------- daily Celery tasks

@pytest.fixture
async def task_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "ADZUNA_APP_ID", "")
    monkeypatch.setattr(settings, "ADZUNA_APP_KEY", "")
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/tasks.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
        s.add(User(id="user-b", email="b@t.t", hashed_password="x"))
        s.add(Resume(
            id="resume-a", user_id="user-a", parsed_json=PARSED,
            ats_score=70, target_role="AI Engineer",
        ))
        # Unparsed resume stored as JSON null must not count as parsed.
        s.add(Resume(
            id="resume-b-unparsed", user_id="user-b", parsed_json=None,
            ats_score=0, target_role="AI Engineer",
        ))
        s.add(UserJobPreference(user_id="user-a", enabled_sources=["remotive"]))
        await s.commit()

    calls = []

    async def fake_fetch(source, prefs=None, limit=25, **kwargs):
        calls.append(source)
        return {
            "source": source,
            "jobs": [{
                "source": "remotive",
                "external_id": "task-job-1",
                "title": "AI Engineer",
                "company": "TaskCo",
                "location": "Remote",
                "description": "Python and Docker skills for backend services.",
                "url": "https://example.test/task-job-1",
            }],
            "error": None,
            "rejected": 0,
            "rate_limited": False,
            "attempts": 1,
        }

    monkeypatch.setattr(discovery_svc, "fetch_source_jobs", fake_fetch)
    monkeypatch.setattr(tasks_mod, "session_maker", Session)
    yield Session, calls, monkeypatch
    await engine.dispose()


async def test_daily_tasks_idempotent_and_user_isolated(task_env):
    Session, calls, monkeypatch = task_env

    # Scheduled discovery runs only for users with a parsed resume (user-a).
    first = tasks_mod.daily_job_discovery_task.apply(args=("2026-12-30",)).get()
    assert first["run_date"] == "2026-12-30"
    assert first["user_count"] == 1
    assert first["succeeded"] == 1 and first["failed"] == 0 and first["skipped"] == 0
    assert first["results"][0]["user_id"] == "user-a"
    assert first["results"][0]["status"] == "success"
    assert calls == ["remotive"]
    json.dumps(first)  # task payload is JSON-serializable

    async with Session() as s:
        runs = (await s.execute(select(DiscoveryRun))).scalars().all()
        assert len(runs) == 1
        run = runs[0]
        assert run.user_id == "user-a"
        assert run.run_key == "scheduled:2026-12-30:user-a"
        assert run.run_date == date(2026, 12, 30)
        assert run.status == "success"
        assert run.stats["jobs_inserted"] == 1
        assert run.stats["matches_evaluated"] == 1
        jobs = (await s.execute(select(Job))).scalars().all()
        assert len(jobs) == 1 and jobs[0].external_id == "task-job-1"
        matches = (await s.execute(select(JobMatch))).scalars().all()
        assert len(matches) == 1 and matches[0].user_id == "user-a"
        source_runs = (await s.execute(select(JobSourceRun))).scalars().all()
        assert len(source_runs) == 1 and source_runs[0].status == "success"
        reports = (await s.execute(select(DailyReport))).scalars().all()
        assert len(reports) == 1 and reports[0].user_id == "user-a"
        assert reports[0].report_date == date(2026, 12, 30)

    # Second trigger for the same date skips without fetching or duplicating.
    second = tasks_mod.daily_job_discovery_task.apply(args=("2026-12-30",)).get()
    assert second["user_count"] == 1
    assert second["succeeded"] == 0 and second["failed"] == 0 and second["skipped"] == 1
    assert second["results"][0]["skipped"] is True
    assert calls == ["remotive"]
    async with Session() as s:
        assert len((await s.execute(select(DiscoveryRun))).scalars().all()) == 1
        assert len((await s.execute(select(Job))).scalars().all()) == 1
        assert len((await s.execute(select(DailyReport))).scalars().all()) == 1

    # Daily reports fan out to all users (including user-b without a parsed
    # resume), upserting user-a's existing report rather than duplicating it.
    rep1 = tasks_mod.daily_reports_task.apply(args=("2026-12-30",)).get()
    assert rep1["report_date"] == "2026-12-30"
    assert rep1["user_count"] == 2
    assert rep1["generated"] == 2 and rep1["failed"] == 0
    assert {r["user_id"]: r["status"] for r in rep1["results"]} == {
        "user-a": "success", "user-b": "success",
    }
    json.dumps(rep1)
    async with Session() as s:
        rows = (await s.execute(select(DailyReport))).scalars().all()
        assert len(rows) == 2
        by_user = {r.user_id: r for r in rows}
        assert set(by_user) == {"user-a", "user-b"}
        assert by_user["user-a"].metrics["jobs_discovered"] == 1
        assert by_user["user-b"].metrics["jobs_discovered"] == 0
        report_ids = {r.user_id: str(r.id) for r in rows}

    rep2 = tasks_mod.daily_reports_task.apply(args=("2026-12-30",)).get()
    assert rep2["generated"] == 2 and rep2["failed"] == 0
    async with Session() as s:
        rows = (await s.execute(select(DailyReport))).scalars().all()
        assert len(rows) == 2
        assert {r.user_id: str(r.id) for r in rows} == report_ids

    # Per-user failure isolation: one user failing never blocks the other.
    orig_generate = tasks_mod.generate_daily_report

    async def flaky_generate(session, *, user_id, report_date=None, now=None):
        if user_id == "user-b":
            raise RuntimeError("report boom for user-b")
        return await orig_generate(
            session, user_id=user_id, report_date=report_date, now=now
        )

    monkeypatch.setattr(tasks_mod, "generate_daily_report", flaky_generate)
    rep3 = tasks_mod.daily_reports_task.apply(args=("2026-12-31",)).get()
    assert rep3["user_count"] == 2
    assert rep3["generated"] == 1 and rep3["failed"] == 1
    by_user_result = {r["user_id"]: r for r in rep3["results"]}
    assert by_user_result["user-a"]["status"] == "success"
    assert by_user_result["user-b"]["status"] == "failed"
    assert "report boom" in by_user_result["user-b"]["error"]
    async with Session() as s:
        rows = (await s.execute(
            select(DailyReport).where(DailyReport.report_date == date(2026, 12, 31))
        )).scalars().all()
        assert len(rows) == 1 and rows[0].user_id == "user-a"


async def test_daily_tasks_default_to_configured_local_date(task_env):
    Session, calls, monkeypatch = task_env
    fixed_local_date = date(2026, 12, 29)
    monkeypatch.setattr(
        tasks_mod, "local_date_for", lambda tz_name=None: fixed_local_date
    )

    result = tasks_mod.daily_job_discovery_task.apply(args=()).get()
    assert result["run_date"] == "2026-12-29"
    assert result["succeeded"] == 1

    reports = tasks_mod.daily_reports_task.apply(args=()).get()
    assert reports["report_date"] == "2026-12-29"
    assert reports["generated"] == 2

    async with Session() as s:
        runs = (await s.execute(select(DiscoveryRun))).scalars().all()
        assert [r.run_key for r in runs] == ["scheduled:2026-12-29:user-a"]
        daily_dates = {
            r.report_date for r in (await s.execute(select(DailyReport))).scalars().all()
        }
        assert daily_dates == {date(2026, 12, 29)}
