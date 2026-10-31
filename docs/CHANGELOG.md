# Changelog & Open Items

Living document. **Every code change made from 2026-10-19 onward is logged here** so the project owner can audit each change and spot unnecessary ones.

Format per entry: date · feature · files touched · what changed · why · verification.

---

## Current focus

**Phase 3 complete + docs pass complete** (2026-10-19). All 5 README roadmap items implemented and verified (66/66 backend tests, clean `next build`); week3 report, research paper, API spec, and Phase 4 plan written.

Remaining open: commit Phase 3, frontend tests (Phase 4.4).

## Open items / known gaps

| Item | Notes | Status |
|------|-------|--------|
| Phase 3.1 external job sources | Remotive/Arbeitnow/RemoteOK | done |
| Phase 3.2 application drafting agent | LLM + template, human approval gate | done |
| Phase 3.3 weekly reports | Celery beat Mondays 08:00 UTC + on-demand | done |
| Phase 3.4 CI workflow | backend pytest + frontend build on push/PR | done |
| Phase 3.5 rate limiting + monitoring | slowapi + health components + access logs | done |
| Commit Phase 3 | Working tree has all Phase 3 changes uncommitted | open |
| Frontend tests | No test framework in `frontend/` | planned in `docs/phase4_plan.md` §4.4 |
| Phase 4 plan | Written at `docs/phase4_plan.md`; not started | open |
| Global rate-limit middleware defaults | slowapi middleware only enforces decorated routes; add `@limiter.limit` to more routes if needed | noted (deferred, phase4_plan §4.8) |

---

## Change log

### 2026-10-19 · Phase 3 documentation baseline

- **Added** `docs/CHANGELOG.md` (this file) — change-audit trail + open-items list.
- **Added** `docs/phase3_plan.md` — implementation plan for all 5 Phase 3 features.
- **Why**: owner requested a per-change tracking document before Phase 3 work starts.
- **Files**: `docs/CHANGELOG.md`, `docs/phase3_plan.md` (new only; no code touched).

### 2026-10-19 · Phase 3.1 — External job sources (Remotive / Arbeitnow / RemoteOK)

- **Added** `backend/app/services/job_sources.py` — three no-key adapters + HTML strip + partial-failure-tolerant fan-out (`search_external`).
- **Extended** `backend/app/schemas/job.py` — `ExternalJobSearchRequest/Item/SearchResponse/ImportRequest`.
- **Extended** `backend/app/api/jobs.py` — shared `_ingest_job_record` helper (manual ingest + external import reuse it); new `POST /jobs/external/search` (live, no persist) and `POST /jobs/external/import` (persist + skill extraction + `(source, external_id)` dedup → 409).
- **Added** `backend/tests/test_job_sources.py` (6 tests) + extended `backend/tests/test_jobs_api.py` (`test_external_search_and_import`).
- **Extended** `frontend/src/lib/api.ts` — `jobs.searchExternal`, `jobs.importExternal`.
- **Extended** `frontend/src/app/jobs/page.tsx` — "Find jobs online" card (keywords/location/source → results with Import buttons → catalog refresh); partial source errors surfaced.
- **Why**: README Phase 3 item 1; free sources chosen per user decision (no API keys).
- **Verification**: `pytest tests/test_job_sources.py tests/test_jobs_api.py` → 11/11 passed.

### 2026-10-19 · Phase 3.2 — Application drafting agent (LLM + template fallback)

- **Added** `backend/app/utils/broker.py` — `_broker_reachable` moved here from `task_routes.py` (shared by tasks + applications routers; old name kept as alias in task_routes).
- **Added** `backend/app/agents/application_agent.py` — `generate_application_draft` (LLM cover letter via Ollama with deterministic template fallback); `tailor_resume` reorders skills by job relevance and never touches experience/education (anti-fabrication).
- **Added** `backend/app/services/drafting.py` — `run_and_persist_draft` shared by route + Celery task; ownership + parsed-resume + status=`drafted` guards.
- **Extended** `backend/app/tasks/analysis_tasks.py` — `career.draft_application` task.
- **Extended** `backend/app/api/applications.py` — `POST /applications/{id}/draft` (202 + poll / inline sync fallback); human approval gate unchanged (status stays `drafted`).
- **Added** `backend/tests/test_application_agent.py` (4) + `backend/tests/test_drafting_api.py` (4).
- **Extended** `frontend/src/lib/api.ts` — `applications.draft`.
- **Rewritten** `frontend/src/app/applications/page.tsx` — Generate/Regenerate draft button (useTaskPoll), expandable cover-letter + tailored-skills view, Approve/Withdraw unchanged.
- **Why**: README Phase 3 item 2 — LLM tailoring with mandatory human approval.
- **Verification**: `pytest tests/test_application_agent.py tests/test_drafting_api.py tests/test_jobs_api.py tests/test_tasks.py` → 20/20 passed.

### 2026-10-19 · Phase 3.3 — Weekly progress reports (Celery beat)

- **Added** `backend/app/models/report.py` — `ProgressReport` table (unique per user+week).
- **Added** `backend/migrations/versions/c8d1e5f7a2b3_add_progress_reports.py` — Alembic revision (revises baseline).
- **Added** `backend/app/services/reports.py` — `compute_metrics`, `render_markdown`, `generate_weekly_report` (upsert, Monday UTC week start).
- **Extended** `backend/app/tasks/analysis_tasks.py` — `career.weekly_reports` task (all users, per-user commit, failure-tolerant).
- **Extended** `backend/app/tasks/celery_app.py` — beat schedule Mondays 08:00 UTC.
- **Added** `backend/app/api/reports.py` — `POST /reports/weekly/generate`, `GET /reports/weekly/latest|/weekly|/weekly/{id}` (ownership-checked).
- **Extended** `backend/app/main.py`, `backend/app/models/__init__.py`, `backend/init_db.py` — register model/router.
- **Extended** `docker-compose.yml` — worker runs with `-B` (embedded beat).
- **Added** `backend/tests/test_reports.py` (6 tests) + `frontend/src/app/reports/page.tsx` + Nav link + `api.reports.*`.
- **Why**: README Phase 3 item 3.
- **Verification**: `pytest tests/test_reports.py` → 6/6 passed.

### 2026-10-19 · Phase 3.4 — CI pipeline (GitHub Actions)

- **Added** `.github/workflows/ci.yml` — on push/PR to `main`: backend job (Python 3.12, pip cache, full pytest with `RATE_LIMIT_ENABLED=false`) + frontend job (Node 20, `npm ci`, `npm run build`).
- **Added** `backend/tests/conftest.py` — sets `RATE_LIMIT_ENABLED=false` before app import so the suite never trips the limiter.
- **Why**: README Phase 3 item 4. No deploy stage (no server); CI only.
- **Verification**: full local suite 66/66 green; `npm run build` clean.

### 2026-10-19 · Phase 3.5 — Rate limiting + monitoring

- **Added** `backend/app/utils/limits.py` — shared slowapi `Limiter` (default `60/minute`; env-gated).
- **Extended** `backend/requirements.txt` — `slowapi`, `limits`.
- **Extended** `backend/app/config.py` — `RATE_LIMIT_ENABLED`, `RATE_LIMIT_DEFAULT`, `RATE_LIMIT_AUTH`.
- **Rewritten** `backend/app/main.py` — SlowAPIMiddleware always installed (gated by `limiter.enabled`), access-log middleware (`X-Process-Time-Ms` + structured log line).
- **Rewritten** `backend/app/api/health.py` — DB/Redis/Ollama component checks with short timeouts, `ok|degraded` status, never 500s; **fixed dead** `/docs/openapi.json` to serve `request.app.openapi()` dynamically.
- **Extended** `backend/app/api/auth.py` — `@limiter.limit(10/minute)` on signup/login (+ `Request` param).
- **Fixed** `frontend/src/lib/api.ts` `health.check` — was calling `/api/v1/health` (404); now hits root `/health`.
- **Added** `backend/tests/test_monitoring.py` (5 tests).
- **Why**: README Phase 3 item 5. Note: slowapi decorator limits are enforced on auth routes; global default limits are configured for future decoration of other routes (middleware defaults don't attach to undecorated routes in this slowapi version — documented behavior).
- **Verification**: `pytest tests/` → 66/66 passed.

### 2026-10-19 · Phase 3 close-out documentation pass

- **Added** `docs/weekly_reports/week3.md` — Phase 3 report (objectives, sections 3.1–3.7 for all 5 features, challenges, metrics table, Phase 4 look-ahead), following week1/week2 format.
- **Updated** `docs/research_paper.md` — abstract + keywords (external sources, Beat reports, CI, rate limiting); objectives §1.4 item 6; contributions bullet; Application Agent anti-fabrication note; degradation table (external-search row); new §4.7–4.10 (external jobs, drafting, reports, rate limiting/observability); DB schema 8→9 tables (`progress_reports`); API category table (new endpoints); test suite description (66 tests); docker-compose worker `-B`; env vars (`RATE_LIMIT_*`); results list 6→10 items; competitive table rows; limitations rewritten (removed "not yet implemented" items, added rate-limit/deploy limits); conclusion innovations +2; §12 Future Work (items 1–3 marked done, new Phase 4 items); Appendix A endpoint table 21→29 rows.
- **Updated** `README.md` — removed dead `/api/v1/profile` endpoint rows (GET/PATCH) and "auto-creates profile" wording (endpoints never existed).
- **Rewritten** `docs/apispecification.md` — replaced stale design spec (listed `/jobs/search`, `/agent-runs`, email reports — none built) with the actual implemented API: 9 sections matching `main.py` routers, including external jobs, drafting, weekly reports, rate-limit notes, and live `/docs/openapi.json`.
- **Updated** `.gitignore` — added `backend/data/` (chroma persist dir) and `backend/fire_tasks_tmp.py`.
- **Deleted** `backend/fire_tasks_tmp.py` — scratch file with a hardcoded local path; never imported, tracked-ignored.
- **Added** `docs/phase4_plan.md` — Phase 4 plan: LLM re-ranking, interview questions from skill gaps, salary/location context, frontend test harness (Vitest+RTL), `/metrics` endpoint, optional Adzuna adapter, deployment groundwork; ordered checkpoints table.
- **Why**: owner-requested weekly report + research-paper sync with Phase 3; README/API-spec drift cleanup; Phase 4 planning.
- **Verification**: full backend suite `pytest tests/ -q` → **66/66 passed** after all changes; no frontend code touched this pass (last build clean).

<!-- New entries go above this line. Newest at the bottom of the log, like git log. -->
