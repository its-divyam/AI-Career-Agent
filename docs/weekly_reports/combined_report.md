# Skillgraph — Comprehensive Project Report

**Project:** Skillgraph — An AI-Powered Career Assistant  
**Date Range:** 01 September 2026 – 19 October 2026  
**Author:** Divyam Garg and Khilika Garg  
**Institution:** JIMS Greater Noida  
**Status:** Phase 3 Complete — 66/66 tests, 29 endpoints, 12 pages, CI green

---

## 1. Executive Summary

Skillgraph is an AI-powered career assistant that ingests a user's resume, parses it with an LLM, computes skill-gap analyses against a canonical taxonomy, sources live job postings, ranks matches, and drafts application packages — all under JWT authentication with complete per-user data isolation.

The project progressed through three phases over three weeks:

- **Phase 1 (Week 1, 01–07 Sep):** Foundation — JWT auth, user-isolated database, resume parsing, skill-gap analysis, and a responsive frontend.
- **Phase 2 (Week 2, 08–14 Sep):** Agentic system — LangGraph orchestration, ChromaDB RAG, Celery background tasks with broker-down fallback, jobs pipeline, applications lifecycle, and Skillgraph branding.
- **Phase 3 (Week 3, 13–19 Oct):** Production hardening — live external job sourcing, LLM application drafting with human approval gate, weekly progress reports via Celery Beat, GitHub Actions CI, and rate limiting with component health monitoring.

By the end of Phase 3, Skillgraph exposes **29 API endpoints**, passes **66 tests**, renders **12 frontend pages**, runs **4 Celery tasks** (2 worker + beat-scheduled), and is ready for deployment via a 6-service Docker Compose stack.

---

## 2. Project Timeline

| Week | Dates | Phase | Key Deliverables |
|------|-------|-------|-----------------|
| 1 | 01–07 Sep 2026 | Phase 1 — Foundation | JWT auth, user isolation, resume parsing, skill-gap analysis, frontend, 9 tests |
| 2 | 08–14 Sep 2026 | Phase 2 — Agentic System | LangGraph, ChromaDB RAG, Celery, jobs pipeline, applications, branding, 40 tests |
| 3 | 13–19 Oct 2026 | Phase 3 — Production Hardening | External jobs, drafting agent, weekly reports, CI, rate limiting, 66 tests |

---

## 3. Phase 1 — Foundation (Week 1)

### 3.1 Objectives

| # | Objective | Status |
|---|-----------|--------|
| 1 | JWT-based authentication (signup, login) | ✅ |
| 2 | `user_id` foreign key on all database tables | ✅ |
| 3 | `get_current_user` dependency for request context | ✅ |
| 4 | Resume upload with LLM-powered parsing (PDF/DOCX) | ✅ |
| 5 | Skill-gap analysis against 63+ skill taxonomy | ✅ |
| 6 | Responsive frontend (upload, dashboard, skill-gap, auth) | ✅ |
| 7 | Passing test suite | ✅ |

### 3.2 Technical Implementation

**Backend:** FastAPI + SQLAlchemy 2.0 (async) + SQLite (`aiosqlite`) with `asyncpg` included for PostgreSQL readiness.

**Authentication:** JWT (python-jose) with bcrypt password hashing. The `get_current_user` dependency validates the `Authorization: Bearer` header on every protected endpoint, extracting `user_id` from the JWT payload.

**Database:** 8 tables, all enforcing `user_id` as a foreign key — complete data isolation.

| Table | Purpose |
|-------|---------|
| `users` | Auth credentials |
| `resumes` | Parsed resume JSON + ATS scores |
| `skills` | Canonical taxonomy (63 seeded) |
| `user_skills` | Skills extracted per user |
| `skill_gap_results` | Computed gap analyses |
| `jobs` | Job catalog |
| `job_matches` | Match scores per user |
| `applications` | Application drafts |

**Resume Parsing:** pdfplumber / python-docx for text extraction, then LLM-powered structured extraction via Ollama (llama3.2). Produces skills, experience, projects, education, and an ATS compatibility score.

**Skill Gap Analysis:** Canonical taxonomy with alias resolution ("tf" → "TensorFlow"). Set-difference between user's extracted skills and target-role requirements. Generates project ideas and learning resources grounded in specific gaps.

**Frontend:** Next.js 15 + React 19 + Tailwind CSS v4. Server-component architecture with selective client-side interactivity. Shared `Nav.tsx` with `next/link` routing.

### 3.3 Verification (Week 1)

| Metric | Value |
|--------|-------|
| Tests passing | 9 / 9 |
| API endpoints | 9 |
| Database tables | 8 |
| Frontend pages | 6 |

---

## 4. Phase 2 — Agentic System (Week 2)

### 4.1 Objectives

| # | Objective | Status |
|---|-----------|--------|
| 1 | Alembic migrations + PostgreSQL readiness | ✅ |
| 2 | RAG pipeline with ChromaDB, per-user isolation | ✅ |
| 3 | LangGraph orchestration for analysis | ✅ |
| 4 | Jobs pipeline with deterministic matching | ✅ |
| 5 | Celery background tasks with sync fallback | ✅ |
| 6 | Frontend: jobs pages, applications tracker, Skillgraph branding | ✅ |
| 7 | Docker Compose multi-service deployment | ✅ |

### 4.2 Technical Implementation

**Alembic Migrations:** Baseline revision `a4f4540d1f2e` covering all 8 tables. Async `env.py` with SQLite batch mode and `compare_type=True`. Verified: fresh `upgrade head` reproduces the exact schema.

**RAG with ChromaDB:** OllamaEmbeddingFunction (nomic-embed-text) with async wrapper. Chunking: 800 chars / 150 overlap. Persistent Chroma client. Every index and query namespaced by `user_id` + `resume_id`. Top-4 chunks injected as context into the recommendation engine. Graceful fallback when LLM is unavailable.

**LangGraph Orchestration:** Three-stage graph — retrieve → ATS scoring → gap analysis. Quality gate routes degenerate/low-confidence parses to review fallback. 2-attempt retry on failure. Zero-overlap guard prevents redundant reporting. Parity tests proved graph output is identical to direct function calls.

**Jobs Pipeline:** Deterministic skill extraction with word-boundary guards. Overlap scoring with configurable weights. 6 demo jobs seeded. Applications lifecycle: `drafted → approved → applied → withdrawn`.

**Celery Background Tasks:** Redis broker/backend. Critical design: **broker-down fallback** — TCP pre-flight check (`_broker_reachable()`, 2s timeout) determines execution path:
- Broker up → enqueue → 202 + task ID → client polls
- Broker down → run synchronously inline → 202 with result

Task registration fix: explicit import of `analysis_tasks` in `__init__.py` ensures worker discovers all tasks. Solo pool for Windows compatibility.

**Frontend Redesign:** Renamed to **Skillgraph** with new logo and color scheme (dark navy, orange, teal). New pages: `/jobs` (catalog + matching + apply), `/jobs/[id]` (detail + match score), `/applications` (tracker with lifecycle). `useTask` hook for background-task polling. Skill-gap page converted to async endpoint.

**Docker Compose:** 6 services — api, worker, db (PostgreSQL), redis, ollama, web.

### 4.3 Verification (Week 2)

| Metric | Value |
|--------|-------|
| Tests passing | 40 / 40 |
| API endpoints | 14 |
| Database tables | 8 |
| Frontend pages | 11 |
| Celery tasks | 2 |

---

## 5. Phase 3 — Production Hardening (Week 3)

### 5.1 Objectives

| # | Objective | Status |
|---|-----------|--------|
| 1 | External job sources (Remotive, Arbeitnow, RemoteOK) | ✅ |
| 2 | LLM cover-letter / tailored-resume drafting with human gate | ✅ |
| 3 | Weekly progress reports (Celery Beat + on-demand) | ✅ |
| 4 | CI pipeline (GitHub Actions) | ✅ |
| 5 | Rate limiting + monitoring (slowapi, health components) | ✅ |
| 6 | Test suite expansion (40 → 66) | ✅ |
| 7 | Documentation refresh | ✅ |

### 5.2 Technical Implementation

#### 5.2.1 External Job Sources

**Decision:** Adzuna requires app ID/key; JSearch (RapidAPI) is paid. Remotive, Arbeitnow, and RemoteOK expose free JSON APIs with no credentials — chosen for a college project and live demos.

**Architecture:** `app/services/job_sources.py` with one adapter per source. All adapters normalize into `{source, external_id, title, company, location, description, url, posted_at}`. HTML stripped from descriptions. `external_id` is stable per source for dedup.

**Partial-failure tolerant fan-out:** if one source times out, its error is returned in an `errors` dict while other sources still return results.

| Endpoint | Behavior |
|----------|----------|
| `POST /api/v1/jobs/external/search` | Live search; does not persist |
| `POST /api/v1/jobs/external/import` | Persists one result (skill extraction + `(source, external_id)` dedup → 409) |

**Frontend:** Jobs page gained a "Find jobs online" card — keywords, location, source selector, results list with Import buttons.

#### 5.2.2 Application Drafting Agent (Human-in-the-Loop)

**Generation:** `app/agents/application_agent.py` produces:
- **Cover letter** — LLM via Ollama when available; deterministic template fallback otherwise.
- **Tailored resume** — deep copy of original with skills reordered by job relevance and a summary of matched skills. Experience, education, and projects are **never modified** (anti-fabrication guard).

**Approval gate:** `POST /api/v1/applications/{id}/draft` follows the 202 + poll contract (with broker-down sync fallback). Broker logic extracted to `app/utils/broker.py` for reuse. Generation only allowed while `status == "drafted"`. Status stays `drafted` after generation — human must PATCH to `approved` before "Mark Applied". No code path reaches `applied` without `approved`.

**Frontend:** Applications page gained Generate / Regenerate draft button, expandable draft view (cover letter + tailored skills chips), retained Approve / Mark Applied / Withdraw controls.

#### 5.2.3 Weekly Progress Reports (Celery Beat)

- New table `progress_reports` (unique per user + week), Alembic revision `c8d1e5f7a2b3`.
- `app/services/reports.py` computes metrics (resumes, analyses, matches + avg score, applications by status, catalog size) and renders markdown.
- **Beat schedule:** Mondays 08:00 UTC → `career.weekly_reports` generates/refreshes current week's report for every user (per-user commit — one failure doesn't block others). Docker worker runs with `-B` (embedded beat).
- **On-demand:** `POST /api/v1/reports/weekly/generate` (no Redis required). List/latest/detail endpoints ownership-checked.
- New `/reports` page with metric cards and rendered markdown.

#### 5.2.4 CI Pipeline (GitHub Actions)

`.github/workflows/ci.yml` runs on push/PR to `main`:
- **Backend:** Python 3.12, pip cache, full pytest with `RATE_LIMIT_ENABLED=false`
- **Frontend:** Node 20, `npm ci`, `npm run build`
- No deploy stage (no server yet); ready to extend with a CD job later.
- `tests/conftest.py` disables rate limiting before app import so CI never trips the limiter.

#### 5.2.5 Rate Limiting and Monitoring

- **slowapi** + **limits** added. Shared limiter in `app/utils/limits.py`. Auth routes decorated with `10/minute`. Default `60/minute` configured for future decoration.
- **Health** upgraded from `{"status":"ok"}` to component checks: database (`SELECT 1`), Redis (TCP), Ollama (`/api/tags`) with short timeouts → `ok` or `degraded`, never 500s.
- **Access logging middleware:** method, path, status, duration; every response carries `X-Process-Time-Ms`.
- Fixed dead `/docs/openapi.json` route and frontend `health.check` client (was calling wrong `/api/v1` prefix).

#### 5.2.6 Test Suite Expansion

| Area | New tests |
|------|-----------|
| External job adapters (fixtures, HTML strip, partial failure, limit) | 6 |
| External search/import endpoints | 1 |
| Application agent (tailoring, no-fabrication, LLM/template paths) | 4 |
| Drafting API (sync fallback, status guards, ownership) | 4 |
| Weekly reports (week start, markdown, metrics, upsert, endpoints, beat task) | 6 |
| Monitoring (health components, openapi route, timing header, 429) | 5 |
| **Total** | **26 new → 66 passing** |

### 5.3 Verification (Week 3)

| Metric | Value |
|--------|-------|
| Tests passing | **66 / 66** |
| API endpoints | **~29** |
| Database tables | 9 (+ `progress_reports`) |
| Frontend pages | **12** (incl. `/reports`) |
| Celery tasks | 4 (`analyze_resume`, `match_jobs`, `draft_application`, `weekly_reports`) |
| External job sources | 3 (Remotive, Arbeitnow, RemoteOK) |
| CI jobs | 2 (backend pytest, frontend build) |
| Rate limits | auth 10/min; default 60/min configured |
| Alembic revisions | 2 (baseline + `add_progress_reports`) |

---

## 6. Architecture Overview

### 6.1 System Diagram

```
┌─────────────┐     ┌──────────────┐     ┌─────────────────┐
│  Next.js 15 │────▶│  FastAPI     │────▶│  SQLite/Postgres│
│  Frontend   │◀────│  Backend     │◀────│  9 tables       │
└─────────────┘     └──────┬───────┘     └─────────────────┘
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
        ┌──────────┐ ┌──────────┐ ┌──────────┐
        │ Ollama   │ │ ChromaDB │ │  Redis   │
        │ llama3.2 │ │ vectors  │ │ Celery   │
        │ nomic-   │ │          │ │ broker   │
        │ embed    │ │          │ │          │
        └──────────┘ └──────────┘ └──────────┘
                           │
                    ┌──────┴───────┐
                    │  Celery      │
                    │  Worker      │
                    │  + Beat      │
                    └──────────────┘
```

### 6.2 Agent Graph

```
POST /skill-gap
      │
      ▼
  LangGraph ──▶ retrieve ──▶ ATS ──▶ gap (2 retries) ──▶ review (if quality gate fails)
                   │
                   ▼
              ChromaDB RAG (top-4 chunks)
                   │
                   ▼
              Recommendations
```

### 6.3 Background Task Flow

```
POST /tasks/skill-gap
      │
      ▼
  broker_reachable()? ──yes──▶ enqueue → 202 + task_id → GET /tasks/{id} (poll)
      │
      no
      │
      ▼
  run inline → 202 + status:SUCCESS + result
```

### 6.4 Application Drafting Flow

```
POST /applications/{id}/draft
      │
      ▼
  status == "drafted"? ──no──▶ 409
      │
      yes
      │
      ▼
  broker_reachable()? ──yes──▶ Celery task → cover letter + tailored resume
      │                              │
      no                             ▼
      │                        persist draft_cover_letter + draft_resume_json
      ▼                              │
  run inline (sync)                  ▼
      │                        status stays "drafted"
      ▼                              │
  same result                        ▼
                              Human PATCH → approved → Mark Applied
```

---

## 7. Cross-Phase Challenges and Solutions

### Challenge 1: User Data Isolation (Phase 1)
**Problem:** Ensuring every query filters by `user_id`.  
**Solution:** `get_current_user` dependency injects `user_id`; consistent filtering pattern verified by cross-user access tests.

### Challenge 2: Broker-Down Fallback (Phase 2)
**Problem:** Without fallback, a down Redis returns 500 on all task endpoints.  
**Solution:** TCP pre-flight check with 2s timeout; falls back to synchronous execution. Fail-fast measured: 12.8s (vs. 109s default).

### Challenge 3: Celery Task Registration (Phase 2)
**Problem:** Worker failed with `KeyError: 'career.match_jobs'` — tasks defined but not imported.  
**Solution:** Explicit `from app.tasks import analysis_tasks` in `__init__.py`.

### Challenge 4: Circular Import with Rate Limiter (Phase 3)
**Problem:** `auth.py` needed the shared `Limiter`, but importing from `main.py` created a cycle.  
**Solution:** Moved limiter to `app/utils/limits.py`; both import from there.

### Challenge 5: Fabrication Risk in LLM Cover Letters (Phase 3)
**Problem:** LLMs invent employers/dates when drafting from job descriptions.  
**Solution:** Prompt hard-rules plus structural guarantee: tailored resume is a deep copy with only `skills` order and `summary` touched — experience/education bytes asserted identical in tests.

### Challenge 6: Stale Next.js Build Cache (Phase 3)
**Problem:** Dev server crashed with `ENOENT` due to corrupted `.next` from concurrent instances.  
**Solution:** Deleted `.next`, killed orphaned processes, restarted single instance.

---

## 8. Final Verification Metrics

| Metric | Value |
|--------|-------|
| Backend tests passing | **66 / 66** |
| API endpoints exposed | **29** |
| Database tables | **9** |
| Frontend pages | **12** |
| Celery tasks registered | **4** |
| External job sources | **3** |
| Docker services | **6** (api, worker, db, redis, ollama, web) |
| CI jobs | **2** (backend pytest, frontend build) |
| Alembic revisions | **2** |
| Rate limits | auth 10/min; default 60/min |
| Build status | ✅ Clean (`next build` — 12 routes) |
| Auth method | JWT + bcrypt |
| LLM models | llama3.2 + nomic-embed-text (Ollama) |
| Vector store | ChromaDB (persistent) |
| Migration tool | Alembic |
| Task fallback | Broker-down sync execution |

---

## 9. Technology Stack

| Layer | Technology |
|-------|-----------|
| Frontend | Next.js 15, React 19, Tailwind CSS v4 |
| Backend | FastAPI, SQLAlchemy 2.0 (async), Pydantic |
| Database | SQLite (dev), PostgreSQL (prod via Docker) |
| Auth | JWT (python-jose), bcrypt |
| LLM | Ollama — llama3.2 (parsing), nomic-embed-text (embeddings) |
| Vector Store | ChromaDB (persistent) |
| Orchestration | LangGraph |
| Task Queue | Celery + Redis (broker + backend + beat) |
| Job Sources | Remotive, Arbeitnow, RemoteOK (free APIs) |
| Rate Limiting | slowapi + limits |
| CI | GitHub Actions |
| Deployment | Docker Compose (6 services) |
| Migrations | Alembic |
| Testing | pytest, pytest-asyncio |

---

## 10. Roadmap — Phase 4 (Planned)

| Item | Description |
|------|-------------|
| LLM Re-ranking | Use LLM to re-rank top job matches by nuanced fit |
| Interview Prep | Generate interview questions from skill gaps |
| Frontend Tests | Vitest harness for component testing |
| `/metrics` Endpoint | Prometheus-style metrics for monitoring |
| Optional Adzuna Adapter | Behind env credentials for richer job data |
| Deployment | CD pipeline, production secrets rotation |

Full plan: `docs/phase4_plan.md`

---

## 11. Project Structure

```
Skillgraph/
├── .github/workflows/ci.yml          CI pipeline
├── docker-compose.yml                6 services
├── README.md
├── docs/
│   ├── CHANGELOG.md                  Change audit trail
│   ├── phase3_plan.md, phase4_plan.md
│   ├── weekly_reports/               week1.md, week2.md, week3.md
│   └── research_paper.md, apispecification.md, ...
├── backend/
│   ├── app/
│   │   ├── main.py                   App + limiter + access log
│   │   ├── config.py                 Settings
│   │   ├── api/                      auth, resume, skill_gap, jobs,
│   │   │                             applications, task_routes, reports, health
│   │   ├── agents/                   resume_agent, skill_agent,
│   │   │                             job_agent, application_agent
│   │   ├── services/                 analysis, matching, job_sources,
│   │   │                             drafting, reports
│   │   ├── tasks/                    celery_app (beat), analysis_tasks
│   │   ├── graph/                    runner, nodes, state, match_runner
│   │   ├── rag/                      store, embeddings
│   │   ├── models/                   user, resume, skill, job,
│   │   │                             application, report
│   │   ├── schemas/                  auth, resume, skill, job, application, tasks
│   │   └── utils/                    auth, dependencies, broker, limits
│   ├── migrations/versions/          baseline + add_progress_reports
│   ├── tests/                        12 test files, 66 tests
│   └── requirements.txt              23 dependencies
└── frontend/
    └── src/
        ├── app/                      page, login, register, upload,
        │                             dashboard, jobs, jobs/[id],
        │                             applications, skill-gap, reports
        ├── components/               Nav.tsx
        └── lib/                      api.ts, auth.ts, useTask.ts
```

---

## 12. Conclusion

Skillgraph has evolved from a simple resume-parsing MVP into a production-grade, agentic career assistant. The three-phase progression demonstrates a disciplined approach to software engineering:

1. **Phase 1** established a secure, user-isolated foundation with a complete user-facing pipeline.
2. **Phase 2** introduced agentic orchestration (LangGraph), retrieval-augmented recommendations (ChromaDB), and asynchronous task processing (Celery) — all with graceful degradation.
3. **Phase 3** hardened the system for production: live job sourcing, human-in-the-loop AI drafting, scheduled progress reports, CI automation, rate limiting, and observable health monitoring.

The project maintains a consistent engineering discipline throughout: 66 passing tests, clean builds, per-user data isolation on every endpoint, human approval gates on high-stakes actions, and comprehensive documentation including a change-audit trail.

---

*Report generated for academic review.*
