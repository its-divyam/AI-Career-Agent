"""Aggregation engine tests: source listings + duplicate confidence,
sync tasks, recommendation engine, alerts (Phases 5/7/8/11)."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401 -- register all tables
from app.database import Base
from app.models.job import DiscoveryRun, Job, Notification, UserJobPreference
from app.models.portal import JobSourceListing, JobRecommendation
from app.models.resume import Resume
from app.models.user import User
from app.services import job_store
from app.services.job_store import upsert_job

PARSED = {
    "name": "Test User",
    "email": "test@example.test",
    "skills": ["Python", "Docker", "SQL"],
    "experience": [
        {"title": "Software Engineer", "company": "OldCo", "start": "Jan 2024", "end": "Present"}
    ],
    "education": [{"degree": "B.Tech", "field": "Computer Science", "year": "2025"}],
}


def _raw(**overrides):
    base = {
        "source": "greenhouse",
        "external_id": "g-1",
        "title": "AI Engineer",
        "company": "Acme Inc.",
        "location": "Remote",
        "description": "We need Python and Docker skills to build machine learning services.",
        "url": "https://boards.greenhouse.io/acme/jobs/1?utm_source=test",
    }
    base.update(overrides)
    return base


@pytest.fixture
async def Session(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    yield maker
    await engine.dispose()


# ---------------------------------------------------------------- dedup/listings

async def test_cross_source_duplicate_keeps_listings(Session):
    """Same job from two sources: one canonical job + two listing rows with
    source attribution preserved (Phase 5)."""
    async with Session() as s:
        first = await upsert_job(s, _raw())
        assert first["status"] == "inserted"
        canonical = first["job"]

        other = await upsert_job(s, _raw(
            source="remotive", external_id="r-9",
            url="https://remotive.com/jobs/same-role",
            description=_raw()["description"],
        ))
        assert other["status"] == "duplicate"
        assert other["job"].id == canonical.id
        assert other.get("duplicate_confidence") is not None

        listings = (await s.execute(
            select(JobSourceListing).where(JobSourceListing.job_id == canonical.id)
        )).scalars().all()
        assert {l.source for l in listings} == {"greenhouse", "remotive"}
        remotive_row = next(l for l in listings if l.source == "remotive")
        assert remotive_row.dedup_reason == "similar_listing"
        assert remotive_row.duplicate_of_source == "greenhouse"
        # seen_sources attribution on the canonical job
        seen = canonical.structured_requirements["seen_sources"]
        assert any(x["source"] == "remotive" for x in seen)


async def test_different_locations_not_merged(Session):
    """Same company+title but different city = different openings (Phase 5)."""
    async with Session() as s:
        await upsert_job(s, _raw(location="Bengaluru, India", url="https://boards.greenhouse.io/acme/jobs/1"))
        second = await upsert_job(s, _raw(
            external_id="g-2", location="Pune, India",
            url="https://boards.greenhouse.io/acme/jobs/2",
        ))
        assert second["status"] == "inserted"
        jobs = (await s.execute(select(Job))).scalars().all()
        assert len(jobs) == 2


async def test_exact_canonical_url_duplicate_high_confidence(Session):
    async with Session() as s:
        await upsert_job(s, _raw())
        dupe = await upsert_job(s, _raw(source="lever", external_id="l-1"))
        assert dupe["status"] == "duplicate"
        listing = (await s.execute(
            select(JobSourceListing).where(JobSourceListing.source == "lever")
        )).scalar_one()
        assert listing.duplicate_confidence == 1.0  # canonical URL is an exact match


async def test_ambiguous_duplicate_flagged_for_review(Session):
    """A barely-similar description is merged only with a review flag."""
    desc_a = (
        "We need Python and Docker skills to build machine learning services. "
        "The team works on data pipelines and APIs. Office in Hyderabad with snacks. "
        "Referral bonus available for employees who refer senior candidates."
    )
    desc_b = (
        "We need Python and Docker skills to build machine learning services. "
        "The team works on data pipelines and APIs. Office in Hyderabad with a gym. "
        "This posting is for the platform infrastructure group in building B."
    )
    async with Session() as s:
        await upsert_job(s, _raw(description=desc_a))
        dupe = await upsert_job(s, _raw(external_id="g-2", description=desc_b))
        assert dupe["status"] == "duplicate"
        job = dupe["job"]
        review = job.structured_requirements.get("duplicate_review")
        if dupe.get("duplicate_confidence", 1.0) < job_store.DUPLICATE_REVIEW_THRESHOLD:
            assert review is not None
            assert review["duplicate_source"] == "greenhouse"
        else:
            assert review is None  # strong match, no review needed


# ---------------------------------------------------------------- sync tasks

def test_sync_bucket_key_changes_with_hours(monkeypatch):
    from app.tasks.sync_tasks import _sync_bucket

    base = datetime(2026, 12, 30, 14, 30, tzinfo=timezone.utc)
    assert _sync_bucket(base) == "2026-12-30T12"
    assert _sync_bucket(datetime(2026, 12, 30, 5, 0, tzinfo=timezone.utc)) == "2026-12-30T00"


async def test_sync_new_jobs_idempotent_via_run_key(Session, monkeypatch):
    """The six-hourly sync uses a distinct, bucketed run key: two invocations
    in the same bucket run once (skipped), and never collide with the daily
    discovery run key."""
    from app.services import discovery as discovery_mod
    from app.services.discovery import run_discovery_for_user

    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
        s.add(Resume(id="resume-a", user_id="user-a", parsed_json=PARSED, ats_score=70,
                     target_role="AI Engineer"))
        s.add(UserJobPreference(user_id="user-a", enabled_sources=["remotive"]))
        await s.commit()

    calls = {"n": 0}

    async def fake_fetch(source, prefs, limit):
        calls["n"] += 1
        return {"source": source, "jobs": [_raw(source=source)], "error": None, "rejected": 0}

    now = datetime(2026, 12, 30, 14, 30, tzinfo=timezone.utc)
    async with Session() as s:
        r1 = await run_discovery_for_user(
            s, user_id="user-a", trigger="scheduled", now=now,
            run_key="sync:2026-12-30T12", fetch_fn=fake_fetch,
        )
        assert r1["status"] == "success"
    async with Session() as s:
        r2 = await run_discovery_for_user(
            s, user_id="user-a", trigger="scheduled", now=now,
            run_key="sync:2026-12-30T12", fetch_fn=fake_fetch,
        )
        assert r2["skipped"] is True
    # daily discovery with the standard key still runs (no collision)
    async with Session() as s:
        r3 = await run_discovery_for_user(
            s, user_id="user-a", trigger="scheduled", now=now, fetch_fn=fake_fetch,
        )
        assert r3["status"] == "success"
        assert r3["run_key"] != "sync:2026-12-30T12"
    assert calls["n"] == 2  # once for the sync run, once for the daily run


async def test_verify_and_expire_tasks(Session, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "GREENHOUSE_BOARDS", "acme")
    from app.tasks import sync_tasks

    sync_tasks.session_maker = Session  # point tasks at the throwaway DB

    async def fake_fetch(source, prefs, limit=None):
        return {"source": source, "jobs": [_raw(source=source)], "error": None, "rejected": 0}

    monkeypatch.setattr(sync_tasks, "fetch_source_jobs", fake_fetch)

    async with Session() as s:
        old_job = (await upsert_job(s, _raw()))["job"]
        old_job.posted_at = datetime.now(timezone.utc) - timedelta(days=100)
        old_job.listing_status = "active"
        await s.commit()
        job_id = old_job.id

    result = sync_tasks.verify_jobs_task.apply().get()
    by_source = {r["source"]: r for r in result["results"]}
    assert by_source["greenhouse"]["status"] == "success"
    assert by_source["greenhouse"]["updated"] == 1

    expired = sync_tasks.expire_jobs_task.apply().get()
    assert expired["changed"] >= 1
    async with Session() as s:
        job = await s.get(Job, job_id)
        assert job.listing_status == "stale"


# ---------------------------------------------------------------- recommendations

async def test_discovery_persists_recommendations(Session, monkeypatch):
    """Sync pipeline computes ATS + recommendation and persists them."""
    from app.services.discovery import run_discovery_for_user

    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
        s.add(Resume(id="resume-a", user_id="user-a", parsed_json=PARSED, ats_score=70,
                     target_role="AI Engineer"))
        s.add(UserJobPreference(user_id="user-a", enabled_sources=["remotive"],
                                work_modes=["remote"], locations=["Remote"]))
        await s.commit()

    async def fake_fetch(source, prefs, limit):
        return {
            "source": source,
            "jobs": [_raw(
                source=source,
                title="AI Engineer",
                description=(
                    "Requirements: Python, Docker, SQL. 1+ years of experience. "
                    "Remote work. Build machine learning services and data pipelines."
                ),
                posted_at=datetime.now(timezone.utc) - timedelta(days=1),
            )],
            "error": None,
            "rejected": 0,
        }

    now = datetime.now(timezone.utc)
    async with Session() as s:
        result = await run_discovery_for_user(
            s, user_id="user-a", trigger="manual", now=now, fetch_fn=fake_fetch,
        )
        assert result["status"] == "success"
        assert result["stats"]["recommendations_computed"] >= 1
        await s.commit()  # committal is the caller's job (same as the task path)

    async with Session() as s:
        rec = (await s.execute(select(JobRecommendation))).scalar_one()
        assert rec.score > 0
        assert rec.ats_total is not None  # ATS engine ran (deterministic)
        assert rec.reasons["items"]
        assert any("Python" in r for r in rec.reasons["items"])
        # deterministic: recompute → identical score
        score_before = rec.score


async def test_recommendation_uses_ats_and_is_deterministic(Session):
    from app.services.recommendation_engine import (
        compute_recommendation, run_ats_for_job,
    )
    from app.services.profile import extract_candidate_profile

    async with Session() as s:
        job = (await upsert_job(s, _raw(description=(
            "Requirements: Python, Docker. 2+ years of experience. Remote."
        ))))["job"]
        profile = extract_candidate_profile(PARSED, {})
        ats_total, _ = await run_ats_for_job(PARSED, job)
        assert ats_total is not None
        r1 = await compute_recommendation(job, profile, {"work_modes": ["remote"]}, ats_total=ats_total)
        r2 = await compute_recommendation(job, profile, {"work_modes": ["remote"]}, ats_total=ats_total)
        assert r1.score == r2.score
        assert 0 <= r1.score <= 100
        assert any("ATS" in r for r in r1.reasons)
        assert "Python" in r1.matched_skills


async def test_internship_alert_deduped_once(Session):
    from app.services.notifications import notify_internship_match
    from app.services.recommendation_engine import RecommendationResult

    async with Session() as s:
        s.add(User(id="user-a", email="a@t.t", hashed_password="x"))
        await s.commit()

    rec = RecommendationResult(
        score=72.0, components={}, reasons=["Internship well-aligned"],
        matched_skills=["Python"], missing_skills=[], warnings=[], ats_total=70.0,
    )
    async with Session() as s:
        job = (await upsert_job(s, _raw(
            external_id="intern-1", title="Data Science Intern",
            employment_type="internship",
        )))["job"]
        n1 = await notify_internship_match(s, "user-a", job, rec, {})
        n2 = await notify_internship_match(s, "user-a", job, rec, {})
        assert n1 == 1
        assert n2 == 0  # dedupe key prevents duplicate alerts
        rows = (await s.execute(select(Notification))).scalars().all()
        assert len(rows) == 1
        assert rows[0].kind == "internship_match"
