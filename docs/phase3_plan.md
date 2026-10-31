# Phase 3 — Implementation Plan

Date: 2026-10-19 · Scope: all 5 roadmap items in README order · Job sources: free no-key APIs (user decision).

Every change made while executing this plan is logged in [`CHANGELOG.md`](./CHANGELOG.md).

---

## 3.1 External job source integration (Remotive, Arbeitnow, RemoteOK)

**Why these sources**: free, no API key, no paid tier — works out of the box for demos and the college project. Adzuna/JSearch deliberately excluded (key / paid).

### Design

- New service `backend/app/services/job_sources.py`:
  - `search_external(keywords, location, sources, limit)` fans out with `httpx.AsyncClient` (15s timeout), one adapter per source, partial-failure tolerant (`results` + `errors` per source).
  - Normalized shape: `{source, external_id, title, company, location, description, url, posted_at}`.
  - Adapters:
    - **Remotive** — `GET https://remotive.com/api/remote-jobs?search=&limit=` (server-side search).
    - **Arbeitnow** — `GET https://www.arbeitnow.com/api/job-board-api` (client-side keyword/location filter).
    - **RemoteOK** — `GET https://remoteok.com/api` (client-side filter; requires User-Agent header).
  - HTML stripped from descriptions; unique `external_id` per source for dedup.
- New schemas in `backend/app/schemas/job.py`: `ExternalJobSearchRequest`, `ExternalJobItem`, `ExternalJobSearchResponse`.
- New endpoints in `backend/app/api/jobs.py`:
  - `POST /api/v1/jobs/external/search` — live search, does not persist.
  - `POST /api/v1/jobs/external/import` — import one result into the catalog (reuses existing `job_requirements` skill extraction + `(source, external_id)` dedup → 409 if already ingested).
- Frontend `frontend/src/app/jobs/page.tsx`: "Find jobs online" card (keywords, location, source select) → results with **Import** buttons → refreshes catalog on success.
- `frontend/src/lib/api.ts`: `jobs.searchExternal`, `jobs.importExternal`.

### Tests

- `backend/tests/test_job_sources.py` — adapter parsing from fixture payloads (httpx mocked), HTML strip, client-side filtering.
- Extend `backend/tests/test_jobs_api.py` — search endpoint shape, import persists + dedup 409, skill extraction on import.

### Files touched

| File | Change |
|------|--------|
| `backend/app/services/job_sources.py` | new |
| `backend/app/schemas/job.py` | add external search schemas |
| `backend/app/api/jobs.py` | add 2 endpoints, share ingest helper |
| `backend/tests/test_job_sources.py` | new |
| `backend/tests/test_jobs_api.py` | extend |
| `frontend/src/lib/api.ts` | 2 client methods |
| `frontend/src/app/jobs/page.tsx` | external search UI |

---

## 3.2 LLM application drafting agent (human approval gate)

### Design

- New agent `backend/app/agents/application_agent.py`:
  - `generate_application_draft(job, parsed_resume) -> {cover_letter, tailored_resume, method}`.
  - **LLM path** (Ollama, same call pattern as `skill_agent`): cover letter grounded in job description + real resume facts; tailored resume = original with skills reordered by job relevance + summary rewritten.
  - **Safety rule**: never invent experience/education/employers — prompt forbids it; template fallback is deterministic and equally conservative.
  - **Template fallback** (LLM down): structured cover letter from job title/company + matched skills; tailored resume = relevance-skill reordering only.
- New service `backend/app/services/drafting.py`:
  - `run_and_persist_draft(session, *, user_id, application_id)` — ownership check, resume-must-be-parsed, status must be `drafted` (regenerating an already-drafted app is allowed; `approved`/`applied`/`withdrawn` are blocked), persists both draft fields, keeps status `drafted` (human still must PATCH → `approved`).
- Celery task `career.draft_application` in `analysis_tasks.py` (same session/ownership payload convention).
- New endpoint `POST /api/v1/applications/{id}/draft` — same 202 + poll contract as skill-gap (`_broker_reachable` moved to `app/utils/broker.py` so both routers share it; sync fallback returns `SUCCESS` inline).
- Frontend `frontend/src/app/applications/page.tsx`: per-row **Generate draft** (while `drafted`), expandable draft view (cover letter text + tailored skills order), existing **Approve** button remains the human gate.
- `frontend/src/lib/api.ts`: `applications.draft` + `tasks.draft` paths wired through `useTaskPoll`.

### Tests

- `backend/tests/test_application_agent.py` — template fallback content, no-fabrication (experience untouched), skill reordering.
- Extend `backend/tests/test_jobs_api.py` or new `test_drafting_api.py` — draft endpoint 404/400/blocked-status, sync-fallback SUCCESS shape, ownership isolation.

---

## 3.3 Weekly progress reports (Celery beat)

### Design

- New model `backend/app/models/report.py` → table `progress_reports`:
  `id, user_id, week_start (date), metrics (JSON), markdown (Text), created_at`; unique `(user_id, week_start)`.
- Alembic revision `add_progress_reports` (upgrade + downgrade).
- New service `backend/app/services/reports.py`:
  - `compute_metrics(session, user_id)` — resumes count, skill-gap analyses, matches count + avg score, applications by status, external jobs in catalog.
  - `render_markdown(metrics, week_start)` — human-readable weekly summary.
  - `generate_weekly_report(session, user_id)` — upsert for Monday of current UTC week.
- Celery task `career.weekly_reports` (all users) + beat schedule in `celery_app.py`: `crontab(day_of_week=1, hour=8, minute=0)` (Mondays 08:00 UTC).
- `docker-compose.yml`: worker command gains `-B` (embedded beat) so weekly reports fire in the full stack.
- New router `backend/app/api/reports.py`:
  - `POST /api/v1/reports/weekly/generate` — on-demand for current user (no Redis needed).
  - `GET /api/v1/reports/weekly/latest`, `GET /api/v1/reports/weekly`, `GET /api/v1/reports/weekly/{id}` — ownership-checked.
- Frontend page `frontend/src/app/reports/page.tsx` + Nav link — metric cards + rendered markdown, generate button.

### Tests

- `backend/tests/test_reports.py` — metrics math, markdown render, upsert idempotency, endpoint auth/isolation, task function with test session maker.

---

## 3.4 CI/CD pipeline (GitHub Actions)

### Design

- `.github/workflows/ci.yml`, triggers on push + PR to `main`:
  - **backend** job — Python 3.12, pip cache, `pip install -r requirements.txt`, `python -m pytest tests/ -v` (tests are hermetic: sqlite + mocks, no Ollama/Redis/Postgres needed).
  - **frontend** job — Node 20, `npm ci`, `npm run build` (type-checks via Next build).
- No deploy stage (no server to deploy to); README documents how to add one later.
- New `backend/tests/conftest.py` sets `RATE_LIMIT_ENABLED=false` before app import so CI is never rate-limited.

---

## 3.5 Rate limiting + monitoring

### Design

- **Rate limiting** — `slowapi` + `limits`:
  - Default `RATE_LIMIT_DEFAULT=60/minute` per IP; auth routes stricter `10/minute` on login/signup.
  - `RATE_LIMIT_ENABLED` env flag (default true; disabled in tests via conftest).
  - 429 JSON error consistent with FastAPI style.
- **Monitoring**:
  - `GET /health` upgraded: checks DB (1 quick query), Redis (TCP, optional), Ollama (`/api/tags`, optional) → `{status: "ok"|"degraded", components: {...}}` with short timeouts; never 500s.
  - Dead route fixed: `/docs/openapi.json` now serves `request.app.openapi()` instead of a nonexistent file.
  - Request logging middleware: method, path, status, duration ms; `X-Process-Time-Ms` response header.
  - Frontend `api.health.check` fixed to call `/health` (was wrongly prefixed `/api/v1/health`).
- `backend/requirements.txt`: + `slowapi`, `limits`.
- `backend/app/config.py`: + `RATE_LIMIT_ENABLED`, `RATE_LIMIT_DEFAULT`.

### Tests

- Health endpoint shape + degraded component reporting (Redis/Ollama mocked down).
- Rate limiter disabled path doesn't 429; one test with limiter enabled + tiny limit returns 429.

---

## Execution order & verification

| Step | Gate before moving on |
|------|----------------------|
| 3.1 job sources | `pytest tests/test_job_sources.py tests/test_jobs_api.py` green |
| 3.2 drafting agent | new draft tests + existing application tests green |
| 3.3 weekly reports | `pytest tests/test_reports.py` + alembic upgrade works on a scratch DB |
| 3.4 CI | workflow file valid YAML; local pytest still green |
| 3.5 rate limit + monitoring | full `pytest tests/ -v` (40+ new tests) green; `npm run build` clean |
| Final | README roadmap checkboxes + endpoint/page tables updated; CHANGELOG complete |

## Explicit non-goals (this phase)

- Frontend unit/e2e tests, Adzuna/JSearch, deploy CD, Prometheus/Grafana, email delivery of reports.
