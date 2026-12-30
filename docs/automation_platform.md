# Automated Job-Hunting Platform

This document describes the Phase 1–6 extension that turns Skillgraph into an
automated job discovery, matching, application-preparation and tracking
platform while preserving every legacy API, database field, environment
variable and frontend route.

## 1. Architecture overview

```
Celery beat (UTC)
  ├── daily-job-discovery  → discovery.run_discovery_for_user()
  │     ├── job_sources adapters (Remotive / Arbeitnow / RemoteOK / Adzuna)
  │     ├── normalization + upsert_job() deduplication
  │     ├── eligibility.evaluate_and_score() (profile + preferences)
  │     └── notifications + daily report upsert
  ├── daily-job-reports    → daily_reports.generate_daily_report()
  └── weekly-progress-reports → reports.generate_weekly_report()

FastAPI (/api/v1)
  ├── discovery / preferences / profile / sources / notifications
  ├── jobs catalog, recommended, saved, excluded, state, analysis, imports
  ├── matches (legacy + suitability/priority/classification fields)
  ├── applications review/prepare/answers/variants/documents/events/tracking
  ├── dashboard overview
  └── reports daily/weekly/analytics

Next.js frontend
  ├── /dashboard, /jobs, /jobs/recommended, /jobs/saved
  ├── /applications (review package, tracking, documents)
  ├── /resume-studio, /preferences, /reports, /settings
  └── legacy /upload, /skill-gap, /jobs/[id], /login, /register
```

Deterministic logic is the source of truth. Every AI step (resume parsing,
skill-gap analysis, drafting, optional re-ranking/explanation) has a
deterministic fallback, so discovery, matching, reports and document generation
work without an LLM or Redis.

## 2. Phase status

| Phase | Scope | Status |
|-------|-------|--------|
| 1 | Daily discovery, preferences, source adapters, scheduler | Fully implemented |
| 2 | Legitimate import channels, dedup, source health | Fully implemented |
| 3 | Candidate profile, eligibility, advanced matching, explanations | Fully implemented |
| 4 | Tailored resume, cover letter, answers, verification, PDF/DOCX | Fully implemented |
| 5 | Dashboard, human approval, lifecycle, tracking, notifications | Fully implemented |
| 6 | Daily/weekly reports, analytics, resilience, docs | Fully implemented |

### Needs configuration

- **Adzuna** requires `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`; it is skipped when
  unset and never blocks free sources.
- **LLM features** use `LLM_BASE_URL`/`LLM_MODEL` (Ollama by default). Without a
  reachable model, deterministic fallbacks run.
- **Celery scheduling** needs Redis and a worker with `-B` (or a separate beat).
  Without Redis, request-scoped tasks run inline via the existing sync fallback.

### Blocked externally (documented, not faked)

LinkedIn, Naukri, Indeed, Foundit, Wellfound and Cutshort do not offer free
public job-search APIs for this use case and prohibit scraping/anti-bot bypass.
No connector is implemented for them. Users import via manual URL/description,
CSV, or job-alert email text/file.

## 3. Data model and migration

Migration: `backend/migrations/versions/c3d4e5f6a7b8_add_automation_platform_tables.py`
(additive; upgrade/downgrade verified on SQLite). Legacy columns and
`JobMatch.match_score` semantics are unchanged.

### New tables

- `user_job_preferences` — per-user titles, domains, skills, locations, work
  modes, employment types, experience levels, salary range, exclusions, enabled
  sources, freshness window, notification switches, personal facts
  (`candidate_location`, `work_authorization`, `requires_sponsorship`,
  `willing_to_relocate`, `availability`, `salary_expectation`).
- `discovery_runs` — per-user run ledger with unique `run_key` (for example
  `scheduled:{run_date}:{user_id}`), status, trigger, timestamps, stats JSON,
  error.
- `job_source_runs` — per-source telemetry linked to a discovery run: fetched,
  normalized, inserted, updated, duplicate, rejected counts, rate limit flag,
  duration, error.
- `job_eligibilities` — per-user/job eligibility status
  (`eligible`/`needs_review`/`ineligible`/`unknown`), confidence, criteria JSON,
  explanation, evaluated_at.
- `user_job_states` — per-user/job saved/excluded flags and exclusion reason.
- `daily_reports` — unique `(user_id, report_date)` with metrics JSON and
  markdown.
- `notifications` — in-app notifications (kind, title, body, link, severity,
  read flag).
- `resume_variants` — tailored resume variant per application (tailored data,
  decisions, verification, generation method, approval status, stored PDF/DOCX
  paths).
- `application_answers` — deterministic application answers per question key
  with generated/edited values, user-edit flag, verification status/notes.

### Extended existing tables (additive columns)

- `jobs` — `url`, `posted_at`, `expires_at`, `work_mode`, `employment_type`,
  `domain`, `experience_level`, `listing_status`, `last_checked_at`,
  `normalized_company`, `normalized_title`, `canonical_url`,
  `description_hash`.
- `job_matches` — `suitability_score`, `priority_score`, `classification`,
  `eligibility_status`, `score_breakdown`, `evaluated_at`.
- `applications` — `job_url`, `notes`, `recruiter_name`, `recruiter_email`,
  `recruiter_phone`, `interview_at`, `follow_up_at`, `rejection_reason`,
  `approved_at`, `applied_at`, `updated_at`.
- `resumes` — `version` (already present) used to snapshot the original resume
  version on applications and variants.

## 4. API endpoints

All endpoints are under `/api/v1` and require JWT auth unless noted. Existing
endpoints remain backward compatible; new response fields are additive.

### Discovery, preferences, profile, sources

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/discovery/run` | Run discovery for the current user now |
| GET | `/discovery/runs?limit=` | Discovery run history |
| GET | `/discovery/latest` | Latest discovery run |
| GET | `/discovery/runs/{run_id}` | Run detail with per-source runs |
| GET/PUT/PATCH | `/preferences` | Read / replace / patch preferences |
| POST | `/preferences/reset` | Reset preferences to defaults |
| GET | `/profile` | Extracted candidate profile + missing fields + edit hint |
| GET | `/sources` | Source catalog, enabled list, unsupported platforms, health |
| PATCH | `/sources/{source}` | Enable/disable a fetchable source |
| GET | `/sources/{source}/health` | Source metadata, adapter health, run history |

### Jobs, imports and matching

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/jobs/ingest` | Legacy ingest (unchanged contract) |
| POST | `/jobs/external/search` | Legacy live search (unchanged) |
| POST | `/jobs/external/import` | Legacy import (unchanged; dedup 409) |
| GET | `/jobs` | Legacy catalog list |
| GET | `/jobs/{job_id}` | Job detail (+ normalized metadata) |
| POST | `/jobs/import` | Manual/import-channel single job |
| POST | `/jobs/import/bulk` | Bulk import (up to 500 jobs) |
| POST | `/jobs/import/csv` | CSV upload import (≤5 MB) |
| POST | `/jobs/import/email` | Parse and import pasted email text |
| POST | `/jobs/import/email/file` | Parse and import exported email file |
| GET | `/jobs/recommended` | Ranked/filterable/sortable recommendations |
| GET | `/jobs/saved` | Saved jobs |
| GET | `/jobs/excluded` | Excluded jobs |
| PATCH | `/jobs/{job_id}/state` | Save/exclude/restore a job |
| GET | `/jobs/{job_id}/analysis` | Match, eligibility, skill-gap, state, application preview |
| POST | `/matches/run` | Legacy run + suitability/priority/classification + `count` |
| GET | `/matches` | Legacy list + additive Phase 3 fields |

`/jobs/recommended` query filters: `min_score`, `max_score`, `eligibility`,
`classification` (aliases accepted), `domain`, `location`, `work_mode`,
`experience_level`, `employment_type`, `source`, `application_status`,
`min_salary`, `posted_within_days`, `saved`, `include_excluded`, `sort`
(`match`, `priority`, `newest`, `deadline`, `company`, `title`), `limit`,
`offset`. Response: `{ "jobs": [...], "total": n }`.

### Applications, review, documents and tracking

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST/GET | `/applications` | Legacy create/list (list adds tracking fields) |
| GET/PATCH | `/applications/{id}` | Detail / edits, tracking fields, status transitions |
| GET | `/applications/{id}/events` | Immutable status audit trail |
| POST | `/applications/{id}/draft` | Legacy drafting task (status stays `drafted`) |
| POST | `/applications/{id}/prepare` | Full package: draft, answers, verification, PDF/DOCX |
| GET | `/applications/{id}/review` | Complete human-review package |
| GET | `/applications/{id}/answers` | Application answers |
| PATCH | `/applications/{id}/answers/{question_key}` | Save/clear edited answer |
| GET | `/applications/{id}/variants` | Resume variants for the application |
| GET/PATCH | `/applications/{id}/variants/{variant_id}` | Variant detail / approval status |
| GET | `/applications/{id}/variants/{variant_id}/download?format=pdf|docx` | Download variant file |
| POST | `/applications/{id}/regenerate-documents` | Regenerate stored resume documents |
| GET | `/applications/{id}/documents/{resume|cover_letter|answers}?format=pdf|docx` | Download generated documents |

Lifecycle statuses: `discovered`, `shortlisted`, `drafted`, `needs_review`,
`approved`, `applied`, `interview`, `assessment`, `offer`, `rejected`,
`withdrawn`, `archived`. Transitions are validated in
`services/application_status.py`; `applied` is only allowed from `approved`.
Same-state PATCH is a 200 no-op without a new event. Creation records
`None → drafted`. PATCH uses `model_fields_set`, so tracking fields can be
cleared explicitly with `null`.

### Dashboard, notifications and reports

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/dashboard/overview` | Counts, classification, top opportunities, reviews, deadlines, interviews, follow-ups, latest discovery, latest daily report, notifications, source issues |
| GET | `/notifications` | List/filter notifications with unread count |
| GET | `/notifications/unread-count` | Unread/total counts |
| PATCH | `/notifications/{id}` | Set read state |
| PATCH | `/notifications/{id}/read` | Mark one read |
| POST | `/notifications/read-all` | Mark all read |
| GET | `/reports/daily?limit=` | Daily report list |
| GET | `/reports/daily/latest` | Latest daily report |
| POST | `/reports/daily/generate?report_date=YYYY-MM-DD` | Generate/upsert daily report |
| GET | `/reports/daily/{report_id_or_date}` | Daily report detail |
| POST/GET | `/reports/weekly/*` | Legacy weekly report endpoints (metrics extended additively) |
| GET | `/reports/analytics?days=30` | Time series, distributions, source performance, domain/skill gaps, conversion, interview/offer progress |

Analytics ratios include `numerator`, `denominator`, `sample_size`, `value`,
`percent`, `reliable`; ratios are marked unreliable and hidden below
`MIN_RATIO_SAMPLE = 3`.

## 5. Source integration status and limitations

| Source | Type | Status | Notes |
|--------|------|--------|-------|
| Remotive | Public API | Supported | Free, no key; fetchable |
| Arbeitnow | Public API | Supported | Free, no key; fetchable |
| RemoteOK | Public API | Supported | Free, attribution; fetchable |
| Adzuna | Official API | Needs configuration | Skipped unless `ADZUNA_APP_ID` + `ADZUNA_APP_KEY` set |
| Manual import | Import channel | Supported | Paste URL/description; readable title derived from URL slug when omitted |
| Email import | Import channel | Supported | Parse pasted text or uploaded `.eml`/`.txt` locally; no mailbox OAuth |
| LinkedIn | Unsupported | Blocked externally | No free public API; use manual/email import |
| Naukri | Unsupported | Blocked externally | No public listing API; use manual/email import |
| Indeed | Unsupported | Blocked externally | Partner-gated APIs; use manual/email import |
| Foundit | Unsupported | Blocked externally | No public API; use manual/email import |
| Wellfound | Unsupported | Blocked externally | No public listing API; use manual/email import |
| Cutshort | Unsupported | Blocked externally | No public API; use manual/email import |

Source fetch resilience: retries with backoff for network/timeout/429/5xx
errors (`SOURCE_MAX_RETRIES`, `SOURCE_RETRY_BACKOFF_SECONDS`), explicit delay on
429 (`SOURCE_RATE_LIMIT_DELAY_SECONDS`), provider errors are isolated per
source and recorded in `job_source_runs`/source health, and discovery never
passes user location lists to source-side filters.

Deduplication order in `upsert_job`: exact `(source, external_id)` → update;
then canonical URL; then normalized company+title with location compatibility
and description similarity ≥ 0.55 (company+title alone never merges jobs
without descriptions). Manual/legacy ingest endpoints still return 409 on a
duplicate exact key.

## 6. Matching, eligibility and AI improvements

- **Profile extraction** (`services/profile.py`): deterministic skills,
  experience/internships, years of experience (handles month/year ranges),
  education/degree, projects, certifications, achievements, contact info;
  missing fields are reported, never invented. Personal facts come from
  preferences.
- **Eligibility criteria** (`services/eligibility.py`): each criterion returns
  `meets`, `does_not_meet`, or `unknown`; hard failures → `ineligible`;
  blocking unknowns → `needs_review`. Examples: experience level/years,
  education, location/remote restrictions, work authorization, sponsorship
  (including “do not offer visa sponsorship” phrasings), employment type.
- **Suitability score**: weighted components (defaults: skill 30%, role 20%,
  experience 15%, education 10%, location 10%, employment 10%, freshness 5%;
  weights normalised if they do not sum to 1). Classifications: Excellent ≥80,
  Strong ≥65, Moderate ≥45, otherwise Low; ineligible capped at 20.
- **Priority score**: approximately 55% suitability + 15% freshness + 15%
  confidence + 10% deadline urgency + 5% role.
- **Legacy compatibility**: `JobMatch.match_score` stays pure skill overlap;
  rich skill gap lives in `score_breakdown["skill_gap"]` while legacy
  `skill_gap` remains `{"missing": [...]}`.
- **AI usage**: LLM re-ranking remains optional and validated; any failure
  falls back to deterministic order. Discovery LLM re-ranking/explanation is
  off by default (`DISCOVERY_LLM_RERANK=false`) and cached per match.
- **Prompt-injection protection**: job descriptions, imported content and resume
  text are framed as untrusted data in prompts; external content never
  overrides system instructions or grants access to another user's data.
- **Determinism/free-first**: eligibility, scoring, reports, answers,
  verification and document rendering work without paid APIs or an LLM.

## 7. Application preparation and documents

`POST /applications/{id}/prepare` runs the full deterministic-first pipeline
(legacy `POST /applications/{id}/draft` remains available and only drafts while
status is `drafted`):

1. Tailored resume + cover letter (`agents/application_agent.py`) returning
   `cover_letter`, `tailored_resume`, `tailoring_decisions`, `method`.
2. Deterministic content verification (`services/content_verification.py`)
   reporting warnings/status without inventing facts.
3. Application answers for 9 common questions
   (`services/application_answers.py`). Unknown personal facts return `None`
   plus `needs_info` instead of fabricating an answer. User edits are stored in
   `edited_answer` with `is_user_edited=true` and status `user_edited`.
4. One upserted `ResumeVariant` per application; the original `Resume` row is
   never modified.
5. PDF and DOCX rendering:
   - PDF: `fpdf2` core Helvetica with latin-1 sanitizer (mapped em dash, quotes,
     bullets, ₹, ellipsis; unsupported characters become `?`).
   - DOCX: `python-docx`.
   - Files are written atomically under
     `GENERATED_DOCS_DIR/{user_id}/` with sanitized names; download paths are
     resolved and re-checked against the owning user and base directory
     (path traversal rejected). Documents can be regenerated or downloaded for
     resume, cover letter, answers and variants.

## 8. Scheduling and background tasks

`app/tasks/celery_app.py` configures Celery with `timezone="UTC"` and
`enable_utc=True`; local settings are converted to UTC at beat registration:

- `daily-job-discovery` — `DAILY_DISCOVERY_HOUR/MINUTE` in
  `DAILY_DISCOVERY_TIMEZONE` (default 07:00 Asia/Kolkata → 01:30 UTC). Can be
  disabled with `DAILY_DISCOVERY_ENABLED=false`.
- `daily-job-reports` — `DAILY_REPORT_HOUR/MINUTE` (default 21:00 local →
  15:30 UTC); `DAILY_REPORT_ENABLED=false` disables it.
- `weekly-progress-reports` — Monday 08:00 UTC (legacy schedule preserved).

Task resilience: `daily_job_discovery_task(run_date=None)` and
`daily_reports_task(report_date=None)` isolate failures per user, use
autoretry with backoff and jitter (max 3 attempts), and log structured
summaries. Scheduled discovery is idempotent via unique `run_key`; stale
running runs (>60 min) and failed scheduled runs are retried in place; already
completed scheduled runs return `status="skipped"`. Daily reports are upserted
per `(user_id, report_date)`.

Timezone caveat: beat offsets are computed as fixed UTC offsets at startup;
DST transitions in the configured timezone are not re-computed while the beat
process runs. Use UTC in `DAILY_DISCOVERY_TIMEZONE` if strict DST handling is
required.

## 9. Frontend features

Preserved routes: `/`, `/login`, `/register`, `/upload`, `/skill-gap`,
`/dashboard`, `/jobs`, `/jobs/[id]`, `/applications`, `/reports`.

Added/extended routes and features:

- **Dashboard** (`/dashboard`): new jobs today, excellent/strong matches,
  awaiting review, submitted, upcoming deadlines, top opportunities, daily
  discovery summary, pending reviews, deadlines/interviews/follow-ups, recent
  notifications, source issues — plus legacy resume/skill-gap cards.
- **Jobs** (`/jobs`): manual discovery run, latest run stats, manual/CSV/email
  import panel, legacy external search/catalog/matching.
- **Recommended Jobs** (`/jobs/recommended`): filters (classification,
  eligibility, min score, work mode, source, saved), sorting, save/exclude,
  create application.
- **Saved Jobs** (`/jobs/saved`): saved/excluded tabs, restore/remove, apply.
- **Applications** (`/applications`): legacy badges/Approve/Withdraw/draft
  contract preserved; adds lazy review package, status menu for extended
  lifecycle, editable cover letter/tailored resume, answers editing, variant
  approval, document downloads, tracking details (recruiter, notes, interview,
  follow-up, rejection reason, job URL), status history.
- **Resume Studio** (`/resume-studio`): candidate profile, parsed resume JSON
  preview, application package preview, prepare action, variant approval,
  PDF/DOCX downloads.
- **Job Preferences** (`/preferences`): full preference and personal-fact
  editing, source/work-mode/employment/experience toggles, notification and
  automation switches, reset with confirmation.
- **Reports & Analytics** (`/reports`): legacy weekly tab preserved, daily
  report tab, analytics tab with Recharts time-series/pie/bar charts, ratio
  cards with sample-size reliability, source performance table, domain and
  skill-gap summaries.
- **Settings** (`/settings`): source enable/disable, health/errors, credential
  requirements (env-only), unsupported platforms with legitimate alternatives,
  notifications read/read-all, account deletion with confirmation.
- **Navigation**: responsive desktop/mobile links for all sections.

## 10. Security changes

- Per-user ownership enforced on every query/endpoint (jobs, matches,
  applications, variants, answers, documents, discovery runs, notifications,
  reports, preferences).
- No secrets or provider credentials in API responses, logs or frontend; source
  API reports only configured/available booleans and env variable names in
  messages.
- Prompt-injection framing for untrusted job/imported/resume content.
- Safe document generation: sanitized filenames, atomic writes under a
  per-user directory, path-traversal checks on download, generated docs not
  tracked/committed.
- Input validation on imports (size/row limits, source allow-list, URL/title
  rules), preferences (enum validation, list caps, salary range check), and
  tracking/status transitions.
- Append-only application status audit events; same-state PATCH does not create
  noise; `applied` requires prior `approved`.
- Rate limits on expensive endpoints (discovery trigger, import, prepare,
  matching) via existing slowapi limiter; upload magic-byte/size checks remain.
- Account deletion cascades all new owned data.

## 11. Environment variables

See `backend/.env.example` for the complete annotated list and
`backend/.env.docker` for Compose defaults. Key additions:

| Variable | Default | Purpose |
|----------|---------|---------|
| `DAILY_DISCOVERY_ENABLED` | `true` | Enable scheduled discovery |
| `DAILY_DISCOVERY_HOUR` / `MINUTE` | `7` / `0` | Local discovery time |
| `DAILY_DISCOVERY_TIMEZONE` | `Asia/Kolkata` | Discovery timezone |
| `DAILY_DISCOVERY_LIMIT_PER_SOURCE` | `25` | Per-source fetch cap |
| `DAILY_REPORT_ENABLED` | `true` | Enable scheduled daily report refresh |
| `DAILY_REPORT_HOUR` / `MINUTE` | `21` / `0` | Local daily report time |
| `JOB_STALE_AFTER_DAYS` | `60` | Listing freshness/staleness |
| `SOURCE_MAX_RETRIES` | `2` | Source retry attempts |
| `SOURCE_RETRY_BACKOFF_SECONDS` | `0.5` | Retry backoff base |
| `SOURCE_RATE_LIMIT_DELAY_SECONDS` | `1.0` | 429 backoff base |
| `GENERATED_DOCS_DIR` | `./data/generated` | Per-user generated PDF/DOCX root |
| `MATCH_WEIGHT_*` | 0.30/0.20/0.15/0.10/0.10/0.10/0.05 | Suitability weights |
| `MATCH_THRESHOLD_EXCELLENT/STRONG/MODERATE` | `80`/`65`/`45` | Classification thresholds |
| `MATCH_INELIGIBLE_CAP` | `20` | Score cap for ineligible jobs |
| `DISCOVERY_LLM_RERANK` | `false` | Optional LLM explanation during discovery |
| `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` / `ADZUNA_COUNTRY` | empty / empty / `in` | Optional Adzuna source |

Legacy variables (`DATABASE_URL`, `JWT_SECRET_KEY`, `ALLOWED_ORIGINS`,
`LLM_*`, `REDIS_URL`, `CHROMA_PERSIST_DIR`, rate limits, `ADZUNA_*`) are
unchanged.

## 12. Setup, migration and deployment

Local:

```bash
cd backend
../venv/Scripts/python.exe -m alembic upgrade head
python init_db.py
python seed_skills.py
uvicorn app.main:app --reload --port 8001

cd ../frontend
npm install
npm run dev

# Worker + beat (requires Redis; or use inline fallback)
celery -A app.tasks.celery_app worker --loglevel=info -B
```

Tests:

```bash
cd backend
../venv/Scripts/python.exe -m pytest tests/ -q    # 188 tests

cd ../frontend
npm test                                           # 67 tests
npm run lint
npm run build
```

Docker Compose: `docker compose up -d` runs Postgres, Redis, Ollama, API,
worker with embedded beat (`-B`) and web. `backend/.env.docker` supplies
production defaults and requires `JWT_SECRET_KEY` from the environment.
`GENERATED_DOCS_DIR` and Chroma data live under the mounted `./backend` volume
in Compose; in production mount a persistent volume for both.

## 13. Known limitations

- Unsupported platforms remain manual/email imports by design (no scraping or
  anti-bot bypass).
- Adzuna requires credentials; without them discovery uses the three free
  sources.
- Email import parses pasted/uploaded text only; there is no mailbox OAuth.
- Celery beat uses fixed UTC offsets computed at startup; DST transitions in a
  non-UTC timezone require a restart or using UTC.
- LLM-based tailoring/answers are optional; deterministic templates are used
  when no LLM is reachable, and unknown personal facts are flagged `needs_info`
  rather than invented.
- Analytics conversion ratios are intentionally suppressed below 3 samples.
- Generated PDFs use core Helvetica/latin-1 text; non-Latin scripts are
  sanitized to `?` (DOCX preserves Unicode).
- The frontend remains a single Next.js app; no new services were introduced.
