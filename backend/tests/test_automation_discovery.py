"""Tests for Phase 1/2: normalization/dedup, source adapters, discovery pipeline."""

from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401 -- register all tables
from app.database import Base
from app.models.job import (
    DailyReport,
    DiscoveryRun,
    Job,
    JobEligibility,
    JobMatch,
    JobSourceRun,
    Notification,
    UserJobPreference,
)
from app.models.resume import Resume
from app.models.user import User
from app.services import job_sources
from app.services.discovery import (
    NoParsedResumeError,
    make_run_key,
    run_discovery_for_all_users,
    run_discovery_for_user,
)
from app.services.job_sources import JobSourceAdapter, fetch_source_jobs
from app.services.job_store import upsert_job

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
        }
    ],
    "education": [{"degree": "B.Tech", "field": "Computer Science", "year": "2026"}],
}


@pytest.fixture
async def Session(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    yield maker
    await engine.dispose()


async def _seed_user(Session, uid="user-a", parsed=PARSED, enabled_sources=None, **prefs):
    async with Session() as s:
        s.add(User(id=uid, email=f"{uid}@t.t", hashed_password="x"))
        if parsed is not None:
            s.add(Resume(
                id=f"resume-{uid}",
                user_id=uid,
                parsed_json=parsed,
                ats_score=70,
                target_role="AI Engineer",
            ))
        if enabled_sources is not None or prefs:
            data = {
                "enabled_sources": enabled_sources or ["remotive", "arbeitnow"],
                **prefs,
            }
            s.add(UserJobPreference(user_id=uid, **data))
        await s.commit()


# ---------------------------------------------------------------- normalization

def _raw(**overrides):
    base = {
        "source": "remotive",
        "external_id": "r-1",
        "title": "AI Engineer",
        "company": "Acme Inc.",
        "location": "Remote",
        "description": "We need Python and Docker skills to build machine learning services.",
        "url": "https://example.test/jobs/ai-engineer?utm_source=test",
    }
    base.update(overrides)
    return base


async def test_upsert_inserts_updates_and_preserves_details(Session):
    async with Session() as s:
        r1 = await upsert_job(s, _raw())
        assert r1["status"] == "inserted"
        job = r1["job"]
        assert job.canonical_url == "https://example.test/jobs/ai-engineer"
        assert job.work_mode == "remote"
        assert job.listing_status == "active"
        assert job.dedup_hash

        # Same source + external id updates in place and does not wipe details
        # when the re-send carries only minimal fields.
        r2 = await upsert_job(s, {
            "source": "remotive",
            "external_id": "r-1",
            "title": "AI Engineer",
        })
        assert r2["status"] == "updated"
        assert r2["job"].id == job.id
        assert r2["job"].raw_description and "Python" in r2["job"].raw_description
        assert r2["job"].company == "Acme Inc."
        await s.commit()
        jobs = (await s.execute(select(Job))).scalars().all()
        assert len(jobs) == 1


async def test_upsert_dedup_canonical_url_and_similar_listing(Session):
    async with Session() as s:
        first = await upsert_job(s, _raw())
        # Different source, same canonical URL (tracking params stripped).
        dup_url = await upsert_job(s, _raw(
            source="arbeitnow",
            external_id="a-1",
            url="https://example.test/jobs/ai-engineer?ref=newsletter",
        ))
        assert dup_url["status"] == "duplicate"
        assert dup_url["dedup_reason"] == "canonical_url"
        assert dup_url["job"].id == first["job"].id
        seen = dup_url["job"].structured_requirements.get("seen_sources") or []
        assert any(x["source"] == "arbeitnow" for x in seen)

        # Different source, different URL, same company/title/location + very
        # similar description -> similar_listing duplicate.
        dup_sim = await upsert_job(s, _raw(
            source="remoteok",
            external_id="ro-1",
            url="https://remoteok.test/l-1",
            company="Acme, Inc",
            description="We need Python and Docker skills to build machine learning services!",
        ))
        assert dup_sim["status"] == "duplicate"
        assert dup_sim["dedup_reason"] == "similar_listing"
        assert dup_sim["job"].id == first["job"].id
        await s.commit()


async def test_upsert_never_merges_without_description_and_respects_location(Session):
    async with Session() as s:
        base = _raw(source="manual", external_id="m-1", description=None)
        r1 = await upsert_job(s, base)
        assert r1["status"] == "inserted"

        # Same company/title but missing descriptions: separate vacancies.
        r2 = await upsert_job(s, _raw(
            source="email", external_id="e-1", description=None,
            url=None,
        ))
        assert r2["status"] == "inserted"
        assert r2["job"].id != r1["job"].id

        # Different city: separate vacancy even with similar descriptions.
        r3 = await upsert_job(s, _raw(
            source="remotive",
            external_id="r-2",
            company="Globex",
            title="Data Engineer",
            location="Pune, India",
            url="https://example.test/jobs/de-pune",
            description="Python SQL and Airflow pipelines for analytics teams.",
        ))
        r4 = await upsert_job(s, _raw(
            source="arbeitnow",
            external_id="a-2",
            company="Globex",
            title="Data Engineer",
            location="Berlin, Germany",
            url="https://example.test/jobs/de-berlin",
            description="Python SQL and Airflow pipelines for analytics teams.",
        ))
        assert r3["status"] == "inserted" and r4["status"] == "inserted"
        assert r3["job"].id != r4["job"].id
        await s.commit()


async def test_upsert_marks_expired_listing(Session):
    async with Session() as s:
        past = datetime.now(timezone.utc) - timedelta(days=2)
        r = await upsert_job(s, _raw(expires_at=past.isoformat()))
        assert r["job"].listing_status == "expired"
        await s.commit()


# ------------------------------------------------------------------- adapters

class _FakeAdapter(JobSourceAdapter):
    name = "fake"
    label = "Fake"
    supports_auto_fetch = True

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    async def fetch_jobs(self, preferences=None, *, limit=None):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


async def test_fetch_source_jobs_handles_unknown_import_and_unconfigured(monkeypatch):
    r = await fetch_source_jobs("nope")
    assert r["jobs"] == [] and "Unknown" in r["error"] and r["attempts"] == 0

    r = await fetch_source_jobs("manual")
    assert r["jobs"] == [] and "import channel" in r["error"]

    monkeypatch.setattr(job_sources, "adzuna_configured", lambda: False)
    r = await fetch_source_jobs("adzuna")
    assert r["jobs"] == [] and "not configured" in r["error"] and r["attempts"] == 0


async def test_fetch_source_jobs_retries_transient_then_succeeds(monkeypatch):
    valid = {
        "external_id": "f-1",
        "title": "Backend Engineer",
        "company": "Acme",
        "description": "Python and Docker",
        "url": "https://example.test/f-1",
    }
    adapter = _FakeAdapter([
        RuntimeError("503 Service Unavailable"),
        httpx.ConnectError("connection reset"),
        [valid, {"title": ""}],  # one malformed record rejected
    ])
    monkeypatch.setitem(job_sources.ADAPTERS, "fake", adapter)
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    r = await fetch_source_jobs(
        "fake", {"keywords": "backend"}, retries=2, backoff_seconds=0.5, sleep=fake_sleep
    )
    assert r["error"] is None
    assert r["attempts"] == 3
    assert len(r["jobs"]) == 1 and r["jobs"][0]["source"] == "fake"
    assert r["rejected"] == 1
    assert r["rate_limited"] is False
    assert delays == [0.5, 1.0]


async def test_fetch_source_jobs_rate_limit_and_non_retryable(monkeypatch):
    adapter = _FakeAdapter([
        RuntimeError("429 Too Many Requests"),
        RuntimeError("429 Too Many Requests"),
    ])
    monkeypatch.setitem(job_sources.ADAPTERS, "fake", adapter)
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    r = await fetch_source_jobs(
        "fake", {"keywords": "x"}, retries=1, backoff_seconds=0.5, sleep=fake_sleep
    )
    assert r["rate_limited"] is True
    assert r["attempts"] == 2
    assert r["error"] and "429" in r["error"]
    assert len(delays) == 1 and delays[0] >= 1.0

    adapter2 = _FakeAdapter([RuntimeError("400 Bad Request")])
    monkeypatch.setitem(job_sources.ADAPTERS, "fake", adapter2)
    r2 = await fetch_source_jobs("fake", {}, retries=2, backoff_seconds=0.5, sleep=fake_sleep)
    assert r2["attempts"] == 1 and r2["rate_limited"] is False
    assert "400" in r2["error"]


# ----------------------------------------------------------- discovery service

async def test_discovery_pipeline_filters_failures_and_is_idempotent(Session):
    await _seed_user(Session, enabled_sources=["remotive", "arbeitnow"])
    now = datetime(2026, 12, 30, 2, 30, tzinfo=timezone.utc)
    calls = []

    async def fetch_fn(source, prefs, limit):
        calls.append(source)
        if source == "arbeitnow":
            raise RuntimeError("provider down")
        return {
            "source": source,
            "jobs": [
                {
                    "source": "remotive",
                    "external_id": "r-1",
                    "title": "AI Engineer",
                    "company": "GoodCo",
                    "location": "Remote",
                    "description": "Python and Docker",
                    "url": "https://example.test/ai",
                },
                {
                    "source": "remotive",
                    "external_id": "r-2",
                    "title": "AI Engineer",
                    "company": "BadCo",
                    "location": "Remote",
                    "description": "Python and Docker",
                    "url": "https://example.test/bad",
                },
            ],
            "error": None,
            "rejected": 0,
            "rate_limited": False,
            "attempts": 1,
        }

    async with Session() as s:
        # Exclude BadCo through preferences.
        pref = (await s.execute(
            select(UserJobPreference).where(UserJobPreference.user_id == "user-a")
        )).scalar_one()
        pref.excluded_companies = ["BadCo"]
        await s.commit()

        res = await run_discovery_for_user(
            s, user_id="user-a", trigger="scheduled", run_date=date(2026, 12, 30),
            now=now, fetch_fn=fetch_fn,
        )
        await s.commit()

        assert res["status"] == "success"
        assert res["skipped"] is False
        assert res["stats"]["jobs_inserted"] == 2
        assert res["stats"]["sources_succeeded"] == 1
        assert res["stats"]["sources_failed"] == 1
        assert res["stats"]["jobs_rejected_preferences"] == 1
        assert res["stats"]["matches_evaluated"] == 1
        assert "daily_report_id" in res["stats"]
        assert sorted(calls) == ["arbeitnow", "remotive"]
        assert {x["source"]: x["status"] for x in res["sources"]} == {
            "remotive": "success",
            "arbeitnow": "failed",
        }

        jobs = (await s.execute(select(Job))).scalars().all()
        assert len(jobs) == 2
        good = next(j for j in jobs if j.company == "GoodCo")
        matches = (await s.execute(
            select(JobMatch).where(JobMatch.user_id == "user-a")
        )).scalars().all()
        assert len(matches) == 1
        assert matches[0].job_id == good.id
        assert matches[0].match_score == pytest.approx(100.0)
        assert matches[0].suitability_score is not None
        assert matches[0].classification in (
            "Excellent Match", "Strong Match", "Moderate Match", "Low Match", "Needs Review"
        )
        assert matches[0].eligibility_status is not None
        assert matches[0].score_breakdown["skill_gap"]["missing"] == []
        assert "skill_gap" in matches[0].score_breakdown

        elig = (await s.execute(select(JobEligibility))).scalars().all()
        assert len(elig) == 1 and elig[0].job_id == good.id

        notifs = (await s.execute(
            select(Notification).where(Notification.user_id == "user-a")
        )).scalars().all()
        assert any(n.kind == "source_failure" for n in notifs)

        reports = (await s.execute(
            select(DailyReport).where(DailyReport.user_id == "user-a")
        )).scalars().all()
        assert len(reports) == 1 and reports[0].report_date == date(2026, 12, 30)

        source_runs = (await s.execute(select(JobSourceRun))).scalars().all()
        assert len(source_runs) == 2
        failed_sr = next(x for x in source_runs if x.source == "arbeitnow")
        assert failed_sr.status == "failed" and "provider down" in failed_sr.error_message

        # Second scheduled run for the same day is a skip and does no fetching.
        calls.clear()
        res2 = await run_discovery_for_user(
            s, user_id="user-a", trigger="scheduled", run_date=date(2026, 12, 30),
            now=now + timedelta(minutes=5), fetch_fn=fetch_fn,
        )
        await s.commit()
        assert res2["status"] == "skipped"
        assert res2["skipped"] is True
        assert res2["reason"] == "already_completed"
        assert res2["run_id"] == res["run_id"]
        assert calls == []
        assert len((await s.execute(select(DiscoveryRun))).scalars().all()) == 1


async def test_discovery_retries_failed_and_stale_running_runs(Session):
    await _seed_user(Session, enabled_sources=["remotive"])
    now = datetime(2026, 12, 30, 2, 30, tzinfo=timezone.utc)

    async def fetch_fn(source, prefs, limit):
        return {
            "source": source, "jobs": [], "error": None, "rejected": 0,
            "rate_limited": False, "attempts": 1,
        }

    async with Session() as s:
        failed = DiscoveryRun(
            user_id="user-a",
            run_key=make_run_key("scheduled", date(2026, 12, 30), "user-a"),
            run_date=date(2026, 12, 30),
            trigger="scheduled",
            status="failed",
            started_at=now - timedelta(hours=2),
            error="boom",
        )
        s.add(failed)
        await s.commit()
        failed_id = failed.id

        res = await run_discovery_for_user(
            s, user_id="user-a", trigger="scheduled", run_date=date(2026, 12, 30),
            now=now, fetch_fn=fetch_fn, create_report=False,
        )
        await s.commit()
        assert res["status"] == "success"
        assert res["run_id"] == failed_id
        runs = (await s.execute(select(DiscoveryRun))).scalars().all()
        assert len(runs) == 1 and runs[0].status == "success"

        # Fresh running row is skipped.
        s.add(User(id="user-b", email="b@t.t", hashed_password="x"))
        s.add(Resume(id="resume-b", user_id="user-b", parsed_json=PARSED))
        s.add(DiscoveryRun(
            user_id="user-b",
            run_key=make_run_key("scheduled", date(2026, 12, 30), "user-b"),
            run_date=date(2026, 12, 30),
            trigger="scheduled",
            status="running",
            started_at=now - timedelta(minutes=5),
        ))
        await s.commit()
        res_b = await run_discovery_for_user(
            s, user_id="user-b", trigger="scheduled", run_date=date(2026, 12, 30),
            now=now, fetch_fn=fetch_fn, create_report=False,
        )
        assert res_b["status"] == "skipped" and res_b["reason"] == "already_running"

        # Stale running row (>60 min) is recovered in place.
        stale = (await s.execute(
            select(DiscoveryRun).where(DiscoveryRun.user_id == "user-b")
        )).scalar_one()
        stale.started_at = now - timedelta(minutes=90)
        await s.commit()
        res_b2 = await run_discovery_for_user(
            s, user_id="user-b", trigger="scheduled", run_date=date(2026, 12, 30),
            now=now, fetch_fn=fetch_fn, create_report=False,
        )
        await s.commit()
        assert res_b2["status"] == "success"
        assert res_b2["run_id"] == str(stale.id)


async def test_discovery_requires_parsed_resume_and_fans_out_active_users(Session):
    await _seed_user(Session, uid="user-a", enabled_sources=["remotive"])
    await _seed_user(Session, uid="user-b", parsed=None)
    await _seed_user(Session, uid="user-c", enabled_sources=["remotive"])

    async def fetch_fn(source, prefs, limit):
        return {
            "source": source, "jobs": [], "error": None, "rejected": 0,
            "rate_limited": False, "attempts": 1,
        }

    async with Session() as s:
        with pytest.raises(NoParsedResumeError):
            await run_discovery_for_user(s, user_id="user-b")

        summary = await run_discovery_for_all_users(
            s, trigger="scheduled", run_date=date(2026, 12, 30),
            now=datetime(2026, 12, 30, 2, 30, tzinfo=timezone.utc),
            fetch_fn=fetch_fn, commit=True,
        )
        assert summary["user_count"] == 2
        assert summary["succeeded"] == 2
        assert summary["failed"] == 0
        assert set(x["user_id"] for x in summary["results"]) == {"user-a", "user-c"}

        runs = (await s.execute(select(DiscoveryRun))).scalars().all()
        assert len(runs) == 2
