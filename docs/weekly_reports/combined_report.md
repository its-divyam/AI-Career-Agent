# Skillgraph — Comprehensive Project Report

**Project:** Skillgraph — An AI-Powered Career Assistant  
**Date Range:** 01 September 2026 – 03 November 2026  
**Author:** Divyam Garg and Khilika Garg  
**Institution:** JIMS Engineering Management Technical Campus  
**Status:** Final — 143/143 backend tests, 27/27 frontend tests, 31 business endpoints, 10 tables, lint and build clean

---

## 1. Executive Summary

Skillgraph is an AI-powered career assistant that ingests a user's resume, parses it with an LLM, computes skill-gap analyses against a canonical taxonomy, sources live job postings, ranks matches, and drafts application packages — all under JWT authentication with complete per-user data isolation.

The project progressed through five phases over four working weeks:

- **Phase 1 (Week 1, 01–07 Sep):** Foundation — JWT auth, user-isolated database, resume parsing, skill-gap analysis, and a responsive frontend.
- **Phase 2 (Week 2, 08–14 Sep):** Agentic system — LangGraph orchestration, ChromaDB RAG, Celery background tasks with broker-down fallback, jobs pipeline, applications lifecycle, and Skillgraph branding.
- **Phase 3 (Week 3, 13–19 Oct):** Production hardening — live external job sourcing, LLM application drafting with human approval gate, weekly progress reports via Celery Beat, GitHub Actions CI, and rate limiting with component health monitoring.
- **Phase 4 (Week 4, 20 Oct – 31 Oct):** Intelligence and quality — LLM re-ranking of match results, interview-question generation, salary context, a frontend test harness, Prometheus `/metrics`, an optional Adzuna source, and deployment groundwork.
- **Phase 5 (Week 4, 01–03 Nov):** Security hardening and frontend polish — full remediation of the `docs/security.md` audit plus a design-system and accessibility pass across all ten pages, with no feature changes.

The final system exposes **31 business endpoints** (plus `/health`, `/metrics` and the live OpenAPI document), stores **10 tables** across **5 Alembic revisions**, renders **10 user-facing routes**, runs **4 Celery tasks** (3 worker + 1 beat-scheduled), and passes **143 backend tests** and **27 frontend tests** alongside clean `pip check`, `pip-audit` (documented exceptions), `npm audit --audit-level=high`, `npm run lint` and `npm run build`.

---

## 2. Project Timeline

| Week | Dates | Phase | Key Deliverables |
|------|-------|-------|-----------------|
| 1 | 01–07 Sep 2026 | Phase 1 — Foundation | JWT auth, user isolation, resume parsing, skill-gap analysis, frontend, 9 tests |
| 2 | 08–14 Sep 2026 | Phase 2 — Agentic System | LangGraph, ChromaDB RAG, Celery, jobs pipeline, applications, branding, 40 tests |
| 3 | 13–19 Oct 2026 | Phase 3 — Production Hardening | External jobs, drafting agent, weekly reports, CI, rate limiting, 66 tests |
| 4 | 20 Oct – 31 Oct 2026 | Phase 4 — Intelligence & Quality | LLM re-ranking, interview questions, salary context, frontend tests, `/metrics`, Adzuna, deploy groundwork, 120 tests |
| 4 (cont.) | 01–03 Nov 2026 | Phase 5 — Security & Polish | Audit remediation, deletion + audit trail, per-user limits, prompt hardening, design system, 143 backend + 27 frontend tests |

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

**Frontend:** Next.js + React 19 + Tailwind CSS v4. Server-component architecture with selective client-side interactivity. Shared `Nav.tsx` with `next/link` routing.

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
- No deploy stage at the time (no server yet); extended with an image-build job in Phase 4.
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
| API endpoints | **29** (27 business + `/health` + OpenAPI) |
| Database tables | 9 (+ `progress_reports`) |
| Frontend pages | **12** (incl. `/reports`) |
| Celery tasks | 4 (`analyze_resume`, `match_jobs`, `draft_application`, `weekly_reports`) |
| External job sources | 3 (Remotive, Arbeitnow, RemoteOK) |
| CI jobs | 2 (backend pytest, frontend build) |
| Rate limits | auth 10/min; default 60/min configured |
| Alembic revisions | 2 (baseline + `add_progress_reports`) |

---

## 6. Phase 4 — Intelligence and Quality (Week 4)

### 6.1 Objectives

| # | Objective | Status |
|---|-----------|--------|
| 1 | LLM re-ranking of top job matches | ✅ |
| 2 | Interview questions generated from skill gaps | ✅ |
| 3 | Salary and location context on jobs | ✅ |
| 4 | Frontend test harness (Vitest + RTL) | ✅ |
| 5 | Prometheus `/metrics` + `X-Request-Id` | ✅ |
| 6 | Optional Adzuna job source | ✅ |
| 7 | Deployment groundwork | ✅ |

### 6.2 Technical Implementation

#### 6.2.1 LLM Re-ranking

`app/agents/rerank_agent.py` asks the LLM to re-order the top `LLM_RERANK_TOP_N` (default 10) matches. The response is treated as untrusted: `validate_permutation` requires the exact set of IDs with no duplicates, and anything malformed falls back to deterministic score order. The new `rerank` node sits between `score` and `rank` in the match graph; the deterministic score remains the source of truth and is persisted alongside the 1-based `rank`. Head matches are re-ordered; the tail keeps score order. 16 tests cover validation, pure helpers, LLM-down fallback, mocked re-ordering and score-node parity.

#### 6.2.2 Interview Questions from Skill Gaps

`app/agents/interview_agent.py` generates 1–2 questions per missing skill plus two behavioural questions, validating the LLM JSON against the actual missing list with a deterministic template fallback. `POST /api/v1/skill-gap/{id}/interview-questions` is ownership-checked and persists the result on the gap row (regeneration replaces it). Alembic revision `e7f8a9b0c1d2`. The `/skill-gap` page gained an Interview Prep card.

#### 6.2.3 Salary and Location Context

Nullable `salary_min`, `salary_max` and `salary_currency` columns were added to `jobs` (revision `f1a2b3c4d5e6`). `_parse_salary` in `job_sources.py` coerces positive floats from Remotive and RemoteOK payloads; Arbeitnow emits explicit nulls because its API has no salary fields. The job detail page shows a salary chip or an explicit "No salary data" state, and external search results pass salary through import.

#### 6.2.4 Frontend Test Harness

Added Vitest with jsdom and React Testing Library, an `@` alias, and a jest-dom setup file. Tests cover the `useTaskPoll` state machine (PENDING → SUCCESS, failure, timeout, immediate success, enqueue error), API client error mapping and headers, and application status badges plus the approve-only-when-drafted flow. `npm test` was wired into CI. The suite stood at 15 tests at the end of Phase 4.

#### 6.2.5 Metrics and Request IDs

`app/utils/metrics.py` implements thread-safe in-process counters and an 8-bucket latency histogram with zero new dependencies. Middleware records every request (including 500s) against the matched route pattern to keep cardinality bounded, mints or honours `X-Request-Id`, and logs it. `GET /metrics` serves Prometheus text format. Known limit: each worker reports its own slice.

#### 6.2.6 Optional Adzuna Source

Adzuna is strictly opt-in behind `ADZUNA_APP_ID`/`ADZUNA_APP_KEY` and `ADZUNA_COUNTRY`. Without keys the default fan-out silently skips it; an explicit `sources: ["adzuna"]` request returns a configuration error. Nested company/location fields and salary are normalized, malformed entries are tolerated, and HTTP failures stay isolated to that source. The jobs page offers an "Adzuna (requires API keys)" option.

#### 6.2.7 Deployment Groundwork

The CI workflow gained a `deploy` job that runs on `main` after both test jobs and builds both Docker images tagged with the commit SHA. Registry login and push steps are present but commented out until credentials exist. The README deployment section documents the production checklist (secrets, PostgreSQL, migrations, Ollama, rate limits, worker beat, metrics).

### 6.3 Verification (End of Phase 4)

| Metric | Value |
|--------|-------|
| Backend tests | **120 / 120** |
| Frontend tests | **15 / 15** |
| Business API endpoints | **28** (+ `/health`, `/metrics`, OpenAPI) |
| Database tables | **9** |
| Frontend routes | **10** user-facing |
| Alembic revisions | **4** (baseline, reports, interview, salary) |
| `npm run build` | clean |

---

## 7. Phase 5 — Security Hardening and Frontend Polish (Week 4)

### 7.1 Objectives

| # | Objective | Outcome |
|---|-----------|---------|
| 1 | Close all High and Medium findings from the security audit | ✅ |
| 2 | Implement cheap Low findings (headers, CORS, fail-fast, pinning) | ✅ |
| 3 | Add an immutable approval/apply audit trail | ✅ `application_events` + endpoint |
| 4 | Give users real deletion (account + resume), including vectors | ✅ |
| 5 | Harden uploads and rate-limit expensive endpoints per user | ✅ |
| 6 | Frame all LLM prompts against prompt injection | ✅ all 6 prompts |
| 7 | Dependency scanning in CI with documented exceptions | ✅ `pip-audit` + `npm audit` |
| 8 | UI/UX + accessibility polish without changing features | ✅ all 10 pages |
| 9 | Keep the suite green and the build clean | ✅ 143 + 27 tests |

### 7.2 Security Remediation

#### 7.2.1 Authentication and Authorization

- Signup enforces **8–72 characters** (`min_length`/`max_length`); login keeps no policy so existing accounts are unaffected.
- Login is **timing-equalized**: an unknown email is checked against a module-level dummy bcrypt hash, so response time does not reveal whether an account exists.
- Every resource query remains filtered by the authenticated `user_id`; delete and event endpoints re-check ownership and return `404` rather than leaking existence.

#### 7.2.2 Data Protection and Deletion

- `DELETE /auth/account` removes the user's **ChromaDB vectors first**, then the database rows (resumes, gap results, matches, applications and their events) through ORM cascades.
- `DELETE /resumes/{id}` removes one resume, its gap results and any drafts built from it, plus its vectors.
- This closes the "deleted data lingers in the vector store" gap called out in `security.md` §4.

#### 7.2.3 Upload Hardening

- Streaming upload with a hard **10 MB** cap — the request is aborted mid-stream, not buffered first.
- **Magic-byte validation** for PDF/DOCX — a renamed executable is rejected even if the extension looks right.
- Stored filenames are sanitized.

#### 7.2.4 Rate Limiting

- The limiter key is the JWT `sub`, with client IP as fallback, so one user cannot exhaust another user's budget behind a shared NAT.
- Auth `10/min`; LLM-backed work `10/min` (`RATE_LIMIT_LLM`); external search `20/min` (`RATE_LIMIT_SEARCH`). Decorators cover resume parse, skill-gap, matching, drafting, interview questions and external search.

#### 7.2.5 Prompt Injection

All six prompts (resume parse, job extraction, re-rank, cover letter, interview questions, skill recommendations) wrap untrusted content and explicitly tell the model it is **data to analyze, not instructions to follow**. Structured outputs remain type/range validated, and the human approval gate still prevents any agent output from triggering an application action.

#### 7.2.6 Audit Logging

New `application_events` table (Alembic revision `b2c3d4e5f6a7`) records every status transition with `from_status`, `to_status`, `actor` and timestamp. `GET /applications/{id}/events` exposes it. This satisfies the "who approved, when" requirement in `security.md` §8.

#### 7.2.7 Secrets and Infrastructure

- `ENV` (default `development`) triggers an **import-time failure** if `JWT_SECRET_KEY` is still the public default outside development.
- CORS is driven by `ALLOWED_ORIGINS` (no wildcard).
- Backend sets `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` and `Permissions-Policy`; the frontend sets CSP and related headers.
- `docker-compose.yml` publishes ports on `127.0.0.1` only; `.env.docker` requires `JWT_SECRET_KEY` and sets `ENV=production`.

#### 7.2.8 Dependency Hygiene

- Direct dependencies are pinned to tested versions; risky transitive packages were pinned after upgrade (aiohttp, certifi, dnspython, filelock, langgraph-sdk, multidict, oauthlib, opentelemetry-*, pillow, pyasn1, urllib3). `pip check` is clean.
- CI runs `pip-audit` with an explicit ignore list and `npm audit --audit-level=high`.
- **Remaining unfixable advisories:** chromadb PYSEC-2026-311/3813/3814/3815, ecdsa PYSEC-2026-1325, python-jose PYSEC-2026-4298 — no fixed release exists; they are ignored in CI and re-checked when upstream ships.
- Frontend: 0 critical / 0 high; 16 moderate remain in the dev-only ESLint/minimatch chain. Next.js was upgraded 15.5.28 → **16.4.4** to clear the critical/high advisories.

### 7.3 Frontend Enhancement

#### 7.3.1 Design System

- `globals.css` defines brand/focus tokens, selection styling, shimmer/fade/slide animations, a visible `:focus-visible` ring, and a `prefers-reduced-motion` override.
- Seven primitives under `components/ui/`: `Button`, `Card`, `Badge`, `EmptyState`, `Skeleton`, `Toast`, `Field`. `Field` wires labels, hints and errors with `aria-describedby`/`role="alert"`; `Toast` is a no-op outside its provider so pages stay testable.

#### 7.3.2 Navigation and Layout

- Sticky, backdrop-blurred header with active-route `aria-current`, a responsive mobile menu (`aria-expanded`/`aria-controls`), and auth state driven by `useSyncExternalStore` over a small external store in `lib/auth.ts`.
- Root layout adds a skip-to-content link, a `#main` landmark and the toast provider.

#### 7.3.3 Pages

All pages were refactored with the same vocabulary: cards, badges, buttons and fields; skeleton loading states; explicit empty states; success/error toasts; responsive card lists on mobile and tables on desktop; labelled controls and `role="alert"` errors. Features, routes and API calls are unchanged.

#### 7.3.4 Tests and Tooling

- Added `ui.test.tsx` (Button, Badge, EmptyState, TextField, Toast) and `nav.test.tsx` (logged-out, active route, logout, mobile menu).
- Frontend total: **27/27**. `npm run lint` clean; `npm run build` clean across 11 routes.
- Next 16 removed `next lint`; added `eslint.config.mjs` and switched the script to `eslint .`.

### 7.4 Verification (Phase 5)

| Metric | Value |
|--------|-------|
| Backend tests | **143 / 143** (23 new security tests) |
| Frontend tests | **27 / 27** |
| `npm run lint` | clean |
| `npm run build` | clean (Next.js 16.4.4, 11 routes) |
| `pip check` | clean |
| `pip-audit` | 6 documented, unfixable advisories |
| `npm audit --audit-level=high` | passes (0 critical / 0 high) |

---

## 8. Architecture Overview

### 8.1 System Diagram

```
┌─────────────┐     ┌──────────────┐     ┌─────────────────┐
│  Next.js 16 │────▶│  FastAPI     │────▶│  SQLite/Postgres│
│  Frontend   │◀────│  Backend     │◀────│  10 tables      │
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

### 8.2 Agent Graph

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

### 8.3 Background Task Flow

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

### 8.4 Application Drafting Flow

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

### 8.5 Security Layers

```
Request
   │
   ▼
CORS allow-list (ALLOWED_ORIGINS) ──▶ security headers ──▶ per-user rate limit (JWT sub)
   │
   ▼
JWT validation (get_current_user) ──▶ ownership check (user_id filter, 404 on mismatch)
   │
   ▼
Upload validation (size cap + magic bytes) / schema validation
   │
   ▼
LLM call (untrusted text framed as data) ──▶ validated structured output
   │
   ▼
Human approval gate ──▶ application_events audit row
```

---

## 9. Cross-Phase Challenges and Solutions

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

### Challenge 7: Unvalidated LLM Re-ranking (Phase 4)
**Problem:** An LLM can drop, duplicate or invent job IDs when asked to re-order results.  
**Solution:** Treat the response as untrusted — require an exact ID-set permutation with no duplicates; otherwise keep deterministic score order.

### Challenge 8: Rate-Limit Keys Behind NAT (Phase 5)
**Problem:** IP-only limits punish users on shared networks.  
**Solution:** Key on the JWT `sub` when authenticated, with IP only as a fallback.

### Challenge 9: Deleting Vectors Safely (Phase 5)
**Problem:** Deleting database rows first orphans embeddings in ChromaDB.  
**Solution:** Resolve and delete the vectors before the rows, then let ORM cascades clean up dependent records.

### Challenge 10: Login Timing Leaks (Phase 5)
**Problem:** Checking only real users made unknown emails measurably faster.  
**Solution:** Verify a dummy bcrypt hash for unknown emails.

### Challenge 11: React 19.2 Lint Rule (Phase 5)
**Problem:** `react-hooks/set-state-in-effect` flagged data-fetch effects.  
**Solution:** Fetch in an async IIFE so state updates happen after `await`, with no synchronous `setState` in the effect body.

### Challenge 12: Next.js 16 Migration (Phase 5)
**Problem:** `next lint` was removed and the audit required a major upgrade.  
**Solution:** Upgrade to 16.4.4, add a flat ESLint config, and re-run the full frontend suite and build.

---

## 10. Final Verification Metrics

| Metric | Value |
|--------|-------|
| Backend tests passing | **143 / 143** (23 security tests) |
| Frontend tests passing | **27 / 27** |
| Business API endpoints | **31** (+ `/health`, `/metrics`, `/docs/openapi.json`) |
| Database tables | **10** (added `application_events`) |
| Alembic revisions | **5** (baseline, reports, interview, salary, events) |
| Frontend routes | **10** user-facing (11 incl. not-found) |
| Celery tasks registered | **4** (`analyze_resume`, `match_jobs`, `draft_application`, `weekly_reports`) |
| External job sources | **4** (Remotive, Arbeitnow, RemoteOK, optional Adzuna) |
| Docker services | **6** (api, worker, db, redis, ollama, web) |
| CI jobs | **3** (backend pytest + audit, frontend test + build + audit, image build) |
| Rate limits | auth 10/min; LLM 10/min; search 20/min; default 60/min |
| Build status | ✅ Clean (`next build` — 11 routes) |
| Lint status | ✅ Clean (`eslint .`) |
| Dependency audits | `pip check` clean; `pip-audit` 6 documented advisories; `npm audit --audit-level=high` passes |
| Auth method | JWT + bcrypt (timing-equalized login, 8–72 char signup policy) |
| LLM models | llama3.2 + nomic-embed-text (Ollama) |
| LLM prompts injection-hardened | **6 / 6** |
| Vector store | ChromaDB (persistent, per-user, deleted with owner data) |
| Migration tool | Alembic |
| Task fallback | Broker-down sync execution |
| Per-user isolation | Enforced on every resource query |
| Human approval gate | No path to `applied` without `approved` |

---

## 11. Technology Stack

| Layer | Technology |
|-------|-----------|
| Frontend | Next.js 16, React 19, Tailwind CSS v4 |
| Backend | FastAPI, SQLAlchemy 2.0 (async), Pydantic |
| Database | SQLite (dev), PostgreSQL (prod via Docker) |
| Auth | JWT (python-jose), bcrypt |
| LLM | Ollama — llama3.2 (parsing/drafting), nomic-embed-text (embeddings) |
| Vector Store | ChromaDB (persistent) |
| Orchestration | LangGraph |
| Task Queue | Celery + Redis (broker + backend + beat) |
| Job Sources | Remotive, Arbeitnow, RemoteOK, optional Adzuna |
| Rate Limiting | slowapi + limits (per-user keys) |
| Observability | Component health, access logs, `X-Request-Id`, Prometheus `/metrics` |
| CI | GitHub Actions (tests, `pip-audit`, `npm audit`, image build) |
| Deployment | Docker Compose (6 services) |
| Migrations | Alembic (5 revisions) |
| Testing | pytest, pytest-asyncio, Vitest, React Testing Library |

---

## 12. Roadmap and Remaining Work

### 12.1 Phase 4 (Done) — Intelligence and Quality

| Item | Outcome |
|------|---------|
| LLM re-ranking | Validated permutation, deterministic fallback, `rank` persisted |
| Interview prep | Questions generated from skill gaps, persisted, shown in UI |
| Salary context | Adapter extraction + nullable persistence + job detail chips |
| Frontend tests | Vitest + RTL harness, wired into CI |
| `/metrics` endpoint | Prometheus text + `X-Request-Id` |
| Optional Adzuna adapter | Env-gated, skipped when keys are unset |
| Deployment | CI image-build job + production checklist |

### 12.2 Phase 5 (Done) — Security and Polish

| Item | Outcome |
|------|---------|
| Security audit remediation | All High/Medium and cheap Low items across `docs/security.md` |
| Account/resume deletion | Vectors removed before rows; ORM cascades clean dependants |
| `application_events` audit trail | Every status transition recorded with actor and timestamp |
| Per-user rate limits | JWT `sub` key, IP fallback, tuned per endpoint class |
| Upload hardening | 10 MB streaming cap + magic-byte validation + filename sanitizing |
| Prompt-injection framing | All 6 LLM prompts treat untrusted text as data |
| Headers / CORS / secrets | Security headers, `ALLOWED_ORIGINS`, production JWT fail-fast |
| Dependency hygiene | Pinned direct/transitive deps; CI audits with documented ignores |
| Frontend design system | 7 primitives, accessible nav/layout, all 10 pages polished |

### 12.3 Remaining Work

| Item | Description |
|------|-------------|
| Commit the work | Phase 4 + security + frontend changes are uncommitted on top of `690053d phase 3` |
| `agent_runs` audit table | Proposed in `security.md` §8; agent failures are log-only summaries today |
| Ignored advisories | Re-check chromadb, ecdsa and python-jose when upstream fixes ship |
| CSP API origin | Extend the frontend CSP `connect-src` with the deployed API origin |
| Gateway throttling | App-level per-user limits exist; reverse-proxy rate limiting still recommended |
| Metrics aggregation | Each worker reports its own slice; needs a shared backend to aggregate |
| Deployment | CI builds both images; publishing is gated on a server/registry |

---

## 13. Project Structure

```
Skillgraph/
├── .github/workflows/ci.yml          CI: tests, audits, image build
├── docker-compose.yml                6 services
├── README.md
├── docs/
│   ├── CHANGELOG.md                  Change audit trail
│   ├── phase3_plan.md, phase4_plan.md
│   ├── security.md                   Security design + implementation status
│   ├── apispecification.md, deployment.md, ...
│   └── weekly_reports/               week1–week4 + this combined report
├── backend/
│   ├── app/
│   │   ├── main.py                   App + limiter + headers + metrics + access log
│   │   ├── config.py                 Settings (ENV, CORS, rate limits)
│   │   ├── api/                      auth, resume, skill_gap, jobs,
│   │   │                             applications, task_routes, reports, health
│   │   ├── agents/                   resume, skill, job, application,
│   │   │                             rerank, interview
│   │   ├── services/                 analysis, matching, job_sources,
│   │   │                             drafting, reports
│   │   ├── tasks/                    celery_app (beat), analysis_tasks
│   │   ├── graph/                    runner, nodes, state, match_runner
│   │   ├── rag/                      store, embeddings
│   │   ├── models/                   user, resume, skill, job,
│   │   │                             application (+ events), report
│   │   ├── schemas/                  auth, resume, skill, job, application, tasks
│   │   └── utils/                    auth, dependencies, broker, limits, metrics
│   ├── migrations/versions/          baseline + reports + interview + salary + events
│   ├── tests/                        18 test files, 143 tests (incl. test_security.py)
│   └── requirements.txt              pinned dependencies
└── frontend/
    └── src/
        ├── app/                      landing, login, register, upload,
        │                             dashboard, jobs, jobs/[id],
        │                             applications, skill-gap, reports
        ├── components/               Nav.tsx + ui/ (Button, Card, Badge,
        │                             EmptyState, Skeleton, Toast, Field)
        ├── lib/                      api.ts, auth.ts (store), useTask.ts
        └── __tests__/                useTask, api, applications, ui, nav
```

Source weekly reports: [week1.md](week1.md) · [week2.md](week2.md) · [week3.md](week3.md) · [week4.md](week4.md)

---

## 14. Conclusion

Skillgraph has evolved from a simple resume-parsing MVP into a production-grade, agentic career assistant. The five-phase progression demonstrates a disciplined approach to software engineering:

1. **Phase 1** established a secure, user-isolated foundation with a complete user-facing pipeline.
2. **Phase 2** introduced agentic orchestration (LangGraph), retrieval-augmented recommendations (ChromaDB), and asynchronous task processing (Celery) — all with graceful degradation.
3. **Phase 3** hardened the system for production: live job sourcing, human-in-the-loop AI drafting, scheduled progress reports, CI automation, rate limiting, and observable health monitoring.
4. **Phase 4** added intelligence and quality controls: validated LLM re-ranking, interview preparation, salary context, a real frontend test harness, Prometheus metrics, and an optional premium job source.
5. **Phase 5** made the security posture explicit and testable: real data deletion including vectors, an immutable approval audit trail, per-user rate limits, hardened uploads, injection-resistant prompt framing, fail-fast production secrets, and a coherent, accessible interface across all ten pages.

The project maintains a consistent engineering discipline throughout: **143 backend tests** and **27 frontend tests**, clean lint and production builds, per-user data isolation on every endpoint, human approval gates on high-stakes actions, documented dependency exceptions, and comprehensive documentation including a change-audit trail and this multi-phase report.

---

*Report generated for academic review.*
