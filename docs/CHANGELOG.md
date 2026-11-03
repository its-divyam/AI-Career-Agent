# Changelog & Open Items

Living document. **Every code change made from 2026-10-19 onward is logged here** so the project owner can audit each change and spot unnecessary ones.

Format per entry: date · feature · files touched · what changed · why · verification.

---

## Current focus

**Security remediation + frontend polish complete** (2026-11-03). All High/Medium and cheap Low items from the `docs/security.md` audit are implemented, and the frontend received a full design-system + accessibility pass without feature changes. Verified: backend **143/143** tests, frontend **27/27** tests, `npm run lint` clean, `npm run build` clean, `pip check` clean. Work remains uncommitted on top of `690053d phase 3`.

Possible follow-ups: commit this work, build the `agent_runs` audit table (security.md §8), revisit the unfixable dependency advisories when upstream fixes ship, and deploy when a server/registry exists.

## Open items / known gaps

| Item | Notes | Status |
|------|-------|--------|
| Phase 3.1 external job sources | Remotive/Arbeitnow/RemoteOK | done |
| Phase 3.2 application drafting agent | LLM + template, human approval gate | done |
| Phase 3.3 weekly reports | Celery beat Mondays 08:00 UTC + on-demand | done |
| Phase 3.4 CI workflow | backend pytest + frontend build on push/PR | done |
| Phase 3.5 rate limiting + monitoring | slowapi + health components + access logs | done |
| Phase 4.1 LLM re-ranking | validated permutation, fallback, `rank` persisted | done |
| Phase 4.2 interview questions | agent + endpoint + migration + UI | done |
| Phase 4.3 salary context | adapter extraction + persistence + UI chips | done |
| Phase 4.4 frontend tests | Vitest + RTL, 15 tests, CI step | done |
| Phase 4.5 /metrics + X-Request-Id | Prometheus text, in-process per worker | done |
| Phase 4.6 Adzuna adapter | env-gated, silent skip, explicit-request error | done |
| Phase 4.7 deploy groundwork | CI image-build on main; push steps commented | done |
| Commit Phase 4 | Working tree has all Phase 4 changes uncommitted | open |
| Security remediation | All High/Medium + cheap Low items from `security.md` implemented; `test_security.py` (23 tests) | done |
| Frontend polish pass | Design system, nav, all pages, a11y, component tests (27 total) | done |
| `agent_runs` audit table | Proposed in `security.md` §8; agent failures are log-only summaries today | open (deferred) |
| Unfixable dependency advisories | chromadb PYSEC-2026-311/3813/3814/3815, ecdsa PYSEC-2026-1325, python-jose PYSEC-2026-4298 — no fixed release; ignored in CI until upstream ships | noted |
| Frontend dev-only advisories | 16 moderate in ESLint/minimatch chain; no non-breaking fix; `npm audit --audit-level=high` gates CI | noted |
| CSP API origin | `next.config.js` CSP must be extended with the deployed API origin at deploy time | noted |
| Gateway throttling | App-level per-user limits exist; reverse-proxy rate limiting still recommended | noted |
| Global rate-limit middleware defaults | slowapi middleware only enforces decorated routes; add `@limiter.limit` to more routes if needed | noted (deferred, phase4_plan §4.8) |
| Metrics multi-worker aggregation | Each worker reports its own slice; needs shared backend (Redis/StatsD) to aggregate | noted |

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

### 2026-10-31 · Phase 4 — Intelligence & quality (all 7 items)

All items from `docs/phase4_plan.md`, implemented in order. Verified: backend `pytest tests/ -q` → **120/120** (was 66), frontend `npm test` → **15/15**, `npm run build` clean, `alembic upgrade head` applied to dev DB.

#### 4.1 LLM re-ranking of top match results
- **Added** `backend/app/agents/rerank_agent.py` — `rerank_jobs` (LLM permutation request, code-fence tolerant), `validate_permutation` (exact id-set + no dupes), `apply_rerank`/`deterministic_rank` (pure, stamp 1-based `rank`).
- **Extended** `backend/app/config.py` — `LLM_RERANK_ENABLED` (default true), `LLM_RERANK_TOP_N` (10).
- **Rewritten** `backend/app/graph/match_runner.py` — new `rerank` node between `score` and `rank`; head re-ranked, tail keeps score order; `jobs_meta` (title/company/location) added to state for LLM context. `score_node` untouched (deterministic contract preserved).
- **Extended** `backend/app/services/matching.py` — passes `jobs_meta`; persists `rank` inside `match_reasons`; response includes `rank`.
- **Extended** `backend/app/api/jobs.py` (`GET /matches` includes `rank`), `backend/app/schemas/job.py` (`JobMatchItem.rank`).
- **Added** `backend/tests/test_rerank.py` (16 tests: permutation validation, pure helpers, LLM-down fallback, mocked-LLM reorder, node tail behavior, score-node parity).
- **Why**: plan 4.1 — deterministic score stays the source of truth; LLM only re-orders and must return a validated permutation.
- **Verification**: `pytest tests/test_rerank.py tests/test_jobs_api.py` → 24/24.

#### 4.2 Interview questions from skill gaps
- **Added** `backend/app/agents/interview_agent.py` — `generate_interview_questions` (1–2 questions per missing skill + 2 behavioral; LLM JSON validated against the missing list, template fallback).
- **Added** `backend/app/api/skill_gap.py` `POST /skill-gap/{gap_id}/interview-questions` — ownership-checked (404), persisted on the row, regenerating replaces.
- **Extended** `backend/app/models/skill.py` — `SkillGapResult.interview_questions` (JSON); `GET /skill-gap` returns it.
- **Added** migration `e7f8a9b0c1d2_add_interview_questions.py`.
- **Extended** `frontend/src/lib/api.ts` (`skillGap.interviewQuestions`, `skill_gap_id` in task result type), `frontend/src/app/skill-gap/page.tsx` (Interview Prep card: generate/regenerate, numbered questions with skill chips).
- **Added** `backend/tests/test_interview_questions.py` (9 tests).
- **Why**: plan 4.2 — recruiters probe exactly the candidate's gaps.
- **Verification**: `pytest tests/test_interview_questions.py` → 9/9.

#### 4.3 Salary & location context
- **Extended** `backend/app/models/job.py` — `salary_min`, `salary_max`, `salary_currency` (nullable) on `jobs`; migration `f1a2b3c4d5e6_add_job_salary.py`.
- **Extended** `backend/app/services/job_sources.py` — `_parse_salary` (positive-float coercion); Remotive `salary_min/max/currency`, RemoteOK `salary_min/max` (+ USD default), Arbeitnow emits explicit nulls (API has no salary fields).
- **Extended** `backend/app/api/jobs.py` — `_ingest_job_record` persists salary; `JobDetail`, `GET /jobs`, import endpoint expose it; `backend/app/schemas/job.py` extended (`JobDetail`, `ExternalJobItem`, `ExternalJobImportRequest`).
- **Extended** `frontend` — api types carry salary; job detail page shows a salary chip or "No salary data"; external search results show salary and pass it through import.
- **Added** `backend/tests/test_salary_context.py` (13 tests).
- **Why**: plan 4.3 — salary/location signals materially improve job browsing; all fields nullable so legacy/manual rows are unaffected.
- **Verification**: `pytest tests/test_salary_context.py` → 13/13; frontend build clean.

#### 4.4 Frontend test harness
- **Added** `frontend/vitest.config.mts` (jsdom, `@` alias, automatic JSX), `frontend/src/__tests__/setup.ts` (jest-dom).
- **Added** tests: `useTask.test.ts` (poll state machine: idle/immediate-SUCCESS/PENDING→SUCCESS/failure/timeout/enqueue-error), `api.test.ts` (error-message mapping incl. non-JSON body fallback, Authorization + Content-Type headers, FormData boundary), `applications.test.tsx` (status badges, approve-only-on-drafted, approve calls PATCH).
- **Extended** `frontend/package.json` — devDeps (vitest, jsdom, @testing-library/*), `npm test` / `npm run test:watch`.
- **Extended** `.github/workflows/ci.yml` — frontend job runs `npm test` before build.
- **Fixed** `frontend/src/lib/api.ts` — error fallback now uses `statusText` (was generic "Request failed" when the body parsed but had no message).
- **Why**: plan 4.4 — `frontend/` had zero tests; these three targets guard the most reused logic.
- **Verification**: `npm test` → 15/15; `npm run build` clean.

#### 4.5 /metrics + X-Request-Id
- **Added** `backend/app/utils/metrics.py` — thread-safe in-process counters (`skillgraph_requests_total`) + latency histograms (`skillgraph_request_duration_seconds`, 8 buckets to +Inf), Prometheus text rendering, `reset()` test helper. Zero new dependencies.
- **Extended** `backend/app/main.py` — middleware records every request (incl. 500s on exceptions) against the matched route pattern (bounded cardinality); mints/honors `X-Request-Id` and logs it.
- **Extended** `backend/app/api/health.py` — `GET /metrics` (root, plain text, v0.0.4 exposition).
- **Added** `backend/tests/test_metrics.py` (8 tests: label/sum/bucket math, reset, endpoint, request-id mint+echo).
- **Why**: plan 4.5 — observability beyond access logs without adding Prometheus client deps. Known limit: per-worker slice (noted in CHANGELOG open items + README).
- **Verification**: `pytest tests/test_metrics.py tests/test_monitoring.py` → 11/11.

#### 4.6 Optional Adzuna source (env-gated)
- **Extended** `backend/app/config.py` — `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `ADZUNA_COUNTRY` (default `in`).
- **Extended** `backend/app/services/job_sources.py` — `adzuna_configured()`; `_search_adzuna` adapter (nested company/location normalization, salary passthrough); default fan-out silently skips Adzuna without keys, explicit `sources: ["adzuna"]` without keys returns a config error; partial-failure contract preserved.
- **Extended** `frontend/src/app/jobs/page.tsx` — "Adzuna (requires API keys)" source option.
- **Added** `backend/tests/test_adzuna.py` (7 tests: config gate, skip vs explicit-request error, payload normalization, malformed-entry tolerance, HTTP-error isolation).
- **Why**: plan 4.6 — premium, region-specific listings, strictly opt-in; the three free sources never depend on it.
- **Verification**: `pytest tests/test_adzuna.py tests/test_job_sources.py` → 19/19. (Note: fixed a bad edit that had eaten `_search_remoteok`'s def line — caught by the suite.)

#### 4.7 Deployment groundwork
- **Extended** `.github/workflows/ci.yml` — `deploy` job: runs on push to main after both test jobs, builds both Docker images tagged with the SHA; registry login/push steps included but commented out until credentials exist.
- **Extended** `README.md` — "Deployment" section: production checklist (JWT secret, Postgres + `alembic upgrade head`, Ollama URL, rate limits, Adzuna keys, `-B` worker, `/metrics` + `/health`).
- **Why**: plan 4.7 — pipeline proven end-to-end while publishing stays inert (no server/registry yet).

#### Docs synced with Phase 4
- **Extended** `README.md` — endpoint table (`/skill-gap/{id}/interview-questions`, `/metrics`), pages table (interview prep), config env vars (`LLM_RERANK_*`, `ADZUNA_*`), roadmap Phase 4 section, Testing section (backend coverage list + frontend tests), Deployment section.
- **Extended** `docs/apispecification.md` — Phase 4 note + response headers, interview-questions endpoint, external search/import salary fields + Adzuna gate, matches `rank` semantics, `/metrics`.
- **Extended** `docs/CHANGELOG.md` — this entry; open-items table updated (all Phase 4 items done; new noted gaps: multi-worker metrics aggregation).
- **Why**: owner contract — every change logged; docs track the implemented API.

### 2026-11-03 · Security remediation (all High/Medium + cheap Low items)

Audit target: every section of `docs/security.md`. Full suite after all changes: **143/143** backend tests (was 120), including new `backend/tests/test_security.py` (23 tests).

#### Auth & data protection
- **Extended** `backend/app/schemas/auth.py` — signup password policy `min_length=8, max_length=72`; login schema unchanged so existing accounts can still sign in.
- **Extended** `backend/app/api/auth.py` — module-level `_DUMMY_HASH`; login verifies against it when the email is unknown so response time does not reveal account existence. New `DELETE /auth/account`: deletes owned vectors first (ChromaDB), then rows (ORM cascades).
- **Extended** `backend/app/api/resume.py` — new `DELETE /resumes/{id}`; upload now streams with a 10 MB cap (aborts mid-upload), validates magic bytes (PDF/DOCX), and sanitizes the stored filename. Rate limit decorators on parse/list/delete.
- **Extended** `backend/app/models/application.py` — new `ApplicationEvent` (from/to status, actor, timestamp) with cascade from `Application`.
- **Added** `backend/migrations/versions/b2c3d4e5f6a7_add_application_events.py` — creates `application_events`; applied to dev DB.
- **Extended** `backend/app/api/applications.py` — every accepted status transition writes an event; new `GET /applications/{id}/events` (ownership-checked).

#### Rate limiting
- **Rewritten** `backend/app/utils/limits.py` — limiter key is the authenticated JWT `sub`, falling back to client IP; `RATE_LIMIT_LLM` (`10/minute`) and `RATE_LIMIT_SEARCH` (`20/minute`) settings added in `backend/app/config.py`.
- **Extended** `backend/app/api/{resume,skill_gap,jobs,applications,task_routes}.py` — explicit `@limiter.limit` decorators on all expensive endpoints (resume parse, gap analysis, matching, drafting, interview questions, external search).

#### Prompt injection
- **Extended** all six LLM prompts — resume parse (`agents/resume_agent.py`), job extraction (`agents/job_agent.py`), re-rank (`agents/rerank_agent.py`), cover letter (`agents/application_agent.py`), interview questions (`agents/interview_agent.py`), skill recommendations (`agents/skill_agent.py`): untrusted content is wrapped and explicitly framed as data to analyze, never instructions to follow.

#### Secrets, headers, infra
- **Extended** `backend/app/config.py` — `ENV` (default `development`) and `ALLOWED_ORIGINS`; import-time fail-fast if `ENV != development` and the JWT secret is still the public default.
- **Extended** `backend/app/main.py` — CORS from `ALLOWED_ORIGINS`; security headers on every response (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`).
- **Rewritten** `backend/.env.docker` — `ENV=production`, `JWT_SECRET_KEY=${JWT_SECRET_KEY:?set JWT_SECRET_KEY...}` (compose now refuses to start without it).
- **Extended** `docker-compose.yml` — published ports bound to `127.0.0.1`.
- **Extended** `frontend/next.config.js` — CSP + security headers.

#### Dependency hygiene
- **Extended** `backend/requirements.txt` — direct deps pinned to tested versions; risky transitive deps pinned after upgrade (aiohttp, certifi, dnspython, filelock, langgraph-sdk, multidict, oauthlib, opentelemetry-*, pillow, pyasn1, urllib3). `pip check` clean. Remaining: 6 advisories with no fixed release (chromadb ×4, ecdsa, python-jose).
- **Extended** `.github/workflows/ci.yml` — `pip-audit` with documented `--ignore-vuln` IDs; `npm audit --audit-level=high`.
- **Upgraded** Next.js `15.5.28` → `16.4.4` (clears the critical/high advisories; `npm audit fix` for the rest). Frontend now 0 critical / 0 high / 16 moderate (dev-only ESLint/minimatch chain).
- **Added** `frontend/eslint.config.mjs` + changed `lint` script to `eslint .` — Next 16 removed `next lint`.

### 2026-11-03 · Frontend enhancement pass (UI only, no feature changes)

Design system + accessibility + responsive polish across every page. Features and API contracts unchanged.

- **Rewritten** `frontend/src/app/globals.css` — brand/focus tokens, selection colour, shimmer/fade/slide animations, `prefers-reduced-motion` handling, visible `:focus-visible` ring.
- **Rewritten** `frontend/src/lib/auth.ts` — adds an external auth store (`subscribeAuth`, `getAuthSnapshot`, `getServerAuthSnapshot`) so the nav reacts to login/logout without an effect + setState cascade. Existing `setToken/getToken/clearToken/isLoggedIn` preserved.
- **Added** UI primitives: `components/ui/Button.tsx`, `Card.tsx`, `Badge.tsx`, `EmptyState.tsx`, `Skeleton.tsx`, `Toast.tsx`, `Field.tsx` (accessible label/error/hint wiring; toast is a safe no-op outside its provider).
- **Rewritten** `frontend/src/components/Nav.tsx` — sticky backdrop header, active-route `aria-current`, responsive mobile menu with `aria-expanded`/`aria-controls`, auth via `useSyncExternalStore`.
- **Rewritten** `frontend/src/app/layout.tsx` — skip-to-content link, `ToastProvider`, `#main` landmark.
- **Rewritten** pages — `dashboard`, `applications`, `jobs`, `jobs/[id]`, `reports`, `skill-gap`, `upload`, `login`, `register`, landing: shared cards/badges/buttons/fields, skeleton loading states, empty states, toasts for success/failure, responsive card lists on mobile + tables on desktop, labelled form controls, `role="alert"` errors.
- **Fixed** React 19.2 lint findings — data-fetch effects now use an async IIFE (no synchronous `setState` in an effect body); all `Cannot access variable before it is declared` errors resolved; unused disable directive removed.
- **Added** tests — `src/__tests__/ui.test.tsx` (Button/Badge/EmptyState/TextField/Toast) and `src/__tests__/nav.test.tsx` (logged-out, active route, logout, mobile menu). Frontend total **27/27**.
- **Fixed** `frontend/vitest.config.mts` — `__dirname` → `import.meta.dirname` (clears the Vite native-loader warning).
- **Verification**: `npm run lint` clean, `npm test` 27/27, `npm run build` clean (11 routes).

### 2026-11-03 · Docs sync (final report, README, API, security, deployment)

- **Added** `docs/weekly_reports/week4.md` — final report (Phase 4 + security remediation + frontend pass, final metrics, challenges, open items).
- **Extended** `README.md` — final metrics, new endpoints/tables/env vars, design system, security section, and a “Project report & research paper” summary linking the full docs.
- **Extended** `docs/apispecification.md` — `DELETE /auth/account`, `DELETE /resumes/{id}`, `GET /applications/{id}/events`; per-user rate limits; upload hardening; password policy; audit trail.
- **Extended** `docs/security.md` — §10 implementation-status table mapping every section to the shipped control, plus the `agent_runs` open item and unfixable advisories.
- **Extended** `docs/deployment.md` — actual CI pipeline and a security configuration checklist (`ENV`, `ALLOWED_ORIGINS`, `RATE_LIMIT_*`, headers, dependency gates).
- **Extended** `docs/CHANGELOG.md` — this entry; open-items table updated.

### 2026-11-03 · Final combined report sync

- **Rewritten** `docs/weekly_reports/combined_report.md` — brought the multi-phase report to the final state: date range 01 Sep – 03 Nov 2026, five-phase timeline, new Phase 4 (intelligence/quality) and Phase 5 (security/polish) sections, updated architecture diagram (Next.js 16, 10 tables, security layers), 12 cross-phase challenges, final verification metrics (143 backend / 27 frontend tests, 31 business endpoints, 10 tables, 5 Alembic revisions, 10 user-facing routes), Phase 4/5 roadmap with remaining work, and refreshed project structure.
- **Fixed** `README.md` — added the missing `GET /api/v1/applications/{id}` row so the endpoint table matches the stated 31 business endpoints, and updated the Phase 4 roadmap bullet from "15 tests" to the current 27.
- **Why**: owner requested the combined report reflect the completed project; the README row was a stale omission found while cross-checking the count.
- **Verification**: docs-only change; endpoint count cross-checked against the route decorators (31 business + `/health`, `/metrics`, `/docs/openapi.json`); no code or tests touched.

<!-- New entries go above this line. Newest at the bottom of the log, like git log. -->
