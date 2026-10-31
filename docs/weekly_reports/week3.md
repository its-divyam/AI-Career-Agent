# Weekly Report — Week 3

**Project:** Skillgraph — An AI-Powered Career Assistant  
**Date Range:** 13 October 2026 – 19 October 2026  
**Author:** Divyam Garg and Khilika Garg  
**Institution:** JIMS Greater Noida  

---

## 1. Executive Summary

During Week 3, Skillgraph completed **Phase 3 — Production Hardening**. All five roadmap items were designed, implemented, tested, and documented: live external job sourcing (Remotive / Arbeitnow / RemoteOK), an LLM application-drafting agent with a mandatory human approval gate, weekly progress reports scheduled via Celery Beat, a GitHub Actions CI pipeline, and rate limiting with component health monitoring.

By the end of Week 3, the system had grown from 14 to **~29 API endpoints**, from **40 to 66 passing tests**, and from 11 to **12 frontend pages** (new `/reports` page). A dedicated change-audit document (`docs/CHANGELOG.md`) was introduced so every subsequent modification can be reviewed.

---

## 2. Objectives for Week 3

| # | Objective | Status |
|---|-----------|--------|
| 1 | Integrate free external job sources (no API keys) with search + import | ✅ Complete |
| 2 | Build LLM cover-letter / tailored-resume drafting with human approval gate | ✅ Complete |
| 3 | Implement weekly progress reports (Celery Beat + on-demand endpoint) | ✅ Complete |
| 4 | Add CI pipeline (GitHub Actions: backend tests + frontend build) | ✅ Complete |
| 5 | Add rate limiting (slowapi) and monitoring (health components, access logs) | ✅ Complete |
| 6 | Expand test suite (40 → 66) and keep frontend build clean | ✅ Complete |
| 7 | Refresh documentation (research paper, README, API spec, weekly reports) | ✅ Complete |

---

## 3. Technical Implementation

### 3.1 External Job Sources (Remotive / Arbeitnow / RemoteOK)

**Why these sources:** Adzuna requires a free app ID/key and JSearch (RapidAPI) is paid. Remotive, Arbeitnow, and RemoteOK expose free JSON APIs with no credentials — ideal for a college project and live demos.

#### Architecture

- New service `backend/app/services/job_sources.py` with one adapter per source.
- All adapters normalize into a common shape: `{source, external_id, title, company, location, description, url, posted_at}`.
- HTML is stripped from descriptions; `external_id` is stable per source for dedup.
- **Partial-failure tolerant fan-out:** if one source times out, its error is returned in an `errors` dict while other sources still return results.
- **Remotive** supports server-side search (`?search=`); **Arbeitnow** and **RemoteOK** are filtered client-side (keyword match on title/description/tags; remote flag handling for location).

#### API

| Endpoint | Behavior |
|----------|----------|
| `POST /api/v1/jobs/external/search` | Live search; does **not** persist |
| `POST /api/v1/jobs/external/import` | Persists one result into the catalog (skill extraction + `(source, external_id)` dedup → 409) |

#### Frontend

The Jobs page gained a **"Find jobs online"** card: keywords, location, source selector, results list with **Import** buttons. After import, the local catalog refreshes and the job is matchable/applyable like any seeded job.

### 3.2 Application Drafting Agent (Human-in-the-Loop)

The Application Agent (previously only a design concept) is now implemented end-to-end.

#### Generation

- `backend/app/agents/application_agent.py` produces:
  - **Cover letter** — LLM via Ollama when available; deterministic template fallback otherwise.
  - **Tailored resume** — a copy of the original with **skills reordered by job relevance** and a short summary of matched skills. Experience, education, and projects are **never modified** (anti-fabrication guard).
- Prompt rules forbid inventing employers, dates, or degrees; the template path is equally conservative.

#### Persistence and approval gate

- `POST /api/v1/applications/{id}/draft` follows the same 202 + poll contract as skill-gap (with broker-down sync fallback). Broker pre-flight logic was extracted to `backend/app/utils/broker.py` for reuse.
- Generation is only allowed while `status == "drafted"`. The status stays `drafted` after generation — the human must **PATCH → approved** before "Mark Applied" is available. No code path can reach `applied` without `approved`.

#### Frontend

The Applications page gained **Generate / Regenerate draft**, an expandable draft view (cover letter + tailored skills chips), and retained the Approve / Mark Applied / Withdraw controls.

### 3.3 Weekly Progress Reports (Celery Beat)

- New table `progress_reports` (unique per user + week) with Alembic revision `c8d1e5f7a2b3`.
- `backend/app/services/reports.py` computes metrics (resumes, skill-gap analyses, matches + average score, applications by status, catalog size) and renders a markdown summary.
- **Beat schedule:** Mondays 08:00 UTC → `career.weekly_reports` generates/refreshes the current week's report for every user (per-user commit so one failure doesn't block others). Docker worker runs with `-B` (embedded beat).
- **On-demand:** `POST /api/v1/reports/weekly/generate` (no Redis required); list/latest/detail endpoints are ownership-checked.
- New `/reports` page with metric cards and rendered markdown.

### 3.4 CI Pipeline (GitHub Actions)

- `.github/workflows/ci.yml` runs on push/PR to `main`:
  - **backend:** Python 3.12, pip cache, full pytest with `RATE_LIMIT_ENABLED=false`
  - **frontend:** Node 20, `npm ci`, `npm run build`
- No deploy stage (no server yet); the workflow is ready to extend with a CD job later.
- `backend/tests/conftest.py` disables rate limiting before app import so CI never trips the limiter.

### 3.5 Rate Limiting and Monitoring

- **slowapi** + **limits** added. Shared limiter in `backend/app/utils/limits.py`; auth routes decorated with `10/minute`; default `60/minute` configured for future decoration of other routes.
- **Health** upgraded from `{"status":"ok"}` to component checks: database (`SELECT 1`), Redis (TCP pre-flight), Ollama (`/api/tags`) with short timeouts — returns `ok` or `degraded`, never 500s.
- **Access logging middleware:** method, path, status, duration; every response carries `X-Process-Time-Ms`.
- Fixed the dead `/docs/openapi.json` route (now serves `request.app.openapi()` dynamically) and the frontend `health.check` client (was calling the wrong `/api/v1` prefix).

### 3.6 Documentation and Change Auditing

- **`docs/CHANGELOG.md`** — living audit trail: open-items table + per-change log (files, rationale, verification). Every future edit is logged here so unnecessary changes are easy to spot.
- **`docs/phase3_plan.md`** — the executed design plan for Phase 3.
- Research paper, README (endpoints/pages/roadmap), and this weekly report updated to match the implemented system.

### 3.7 Test Suite Expansion

| Area | New tests |
|------|-----------|
| External job adapters (fixtures, HTML strip, partial failure, limit) | 6 |
| External search/import endpoints | 1 |
| Application agent (tailoring, no-fabrication, LLM/template paths) | 4 |
| Drafting API (sync fallback, status guards, ownership) | 4 |
| Weekly reports (week start, markdown, metrics, upsert, endpoints, beat task) | 6 |
| Monitoring (health components, openapi route, timing header, 429) | 5 |
| **Total** | **26 new → 66 passing** |

---

## 4. Challenges and Solutions

### Challenge 1: Circular import with the rate limiter
**Problem:** `auth.py` needed the shared `Limiter`, but importing it from `main.py` created a cycle (`main` imports `auth` at module load).  
**Solution:** Moved the limiter to `backend/app/utils/limits.py`; both `main.py` and `auth.py` import from there.

### Challenge 2: slowapi middleware vs decorator limits
**Problem:** Default limits configured on the middleware did not attach to undecorated routes in the installed slowapi version, so a 429 test against `/health` never fired.  
**Solution:** Strict limits are decorator-based on auth routes (verified with a 429 test against login); the default limit remains configured for future route decoration. Documented as known behavior.

### Challenge 3: Rate-limit test crawling on `/health`
**Problem:** The 429 test originally hammered `/health`, which performs real Redis/Ollama probes (~3s each) — the suite appeared to hang.  
**Solution:** Retargeted the test to the login route (cheap + actually decorated) and set `RATE_LIMIT_ENABLED=false` globally in `conftest.py`.

### Challenge 4: Fabrication risk in LLM cover letters
**Problem:** LLMs invent employers/dates when drafting from job descriptions.  
**Solution:** Prompt hard-rules plus a structural guarantee: the tailored resume is a deep copy of the original with only `skills` order and `summary` touched — experience/education bytes are asserted identical in tests.

---

## 5. Verification Metrics

| Metric | Value |
|--------|-------|
| Backend tests passing | **66 / 66** |
| API endpoints exposed | **~29** |
| Database tables | 9 (+ `progress_reports`) |
| Frontend pages | **12** (incl. `/reports`) |
| Celery tasks registered | 4 (`analyze_resume`, `match_jobs`, `draft_application`, `weekly_reports`) |
| External job sources | 3 (Remotive, Arbeitnow, RemoteOK) |
| CI jobs | 2 (backend pytest, frontend build) |
| Rate limits | auth 10/min; default 60/min configured |
| Build status | ✅ Clean (`next build` — 12 routes) |
| Alembic revisions | 2 (baseline + `add_progress_reports`) |

---

## 6. Summary and Look Ahead

Week 3 finished Phase 3: Skillgraph now sources live jobs, drafts applications under a strict human gate, reports progress weekly, runs CI on every push, and hardens the API with rate limits and observable health. The change-audit discipline (`CHANGELOG.md`) was established for the remainder of the project.

**Phase 4 (planned):** LLM re-ranking of job matches, interview-preparation questions generated from skill gaps, salary/location context on jobs, frontend test harness, richer monitoring (Prometheus-style metrics), optional Adzuna adapter behind env credentials, and deployment groundwork. Full plan: `docs/phase4_plan.md`.

---

*Report generated for academic review.*
