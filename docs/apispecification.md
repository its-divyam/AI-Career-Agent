# API Specification

Base URL: `/api/v1` (except `/health` and `/docs/openapi.json`, which are at the app root).  
Framework: FastAPI. Authenticated endpoints require `Authorization: Bearer <JWT>`.  
Rate limits are keyed **per authenticated user** (JWT `sub`) with an IP fallback:
auth **10/min**, LLM-backed work (resume parse, skill-gap, matching, drafting,
interview questions) **10/min** (`RATE_LIMIT_LLM`), external job search **20/min**
(`RATE_LIMIT_SEARCH`). Exceeding a limit returns `429`.

This document reflects the **implemented** API (Phase 4 + security hardening). Design-stage endpoints that were never built (`/jobs/search`, `/agent-runs`, `/reports` email delivery, etc.) are intentionally omitted.

Every response carries `X-Request-Id` (inbound value honored, else minted) and `X-Process-Time-Ms`, plus the standard security headers set by the API.

## 1. Auth

### POST /auth/signup
Body: `{ "email": string, "password": string }` — password must be 8–72 characters.  
Response: `201 { "user_id", "email", "access_token", "token_type": "bearer" }`  
Errors: `400` email already registered · `422` validation (incl. password policy) · `429` rate limited

### POST /auth/login
Body: `{ "email": string, "password": string }`  
Response: `200 { "user_id", "email", "access_token", "token_type": "bearer" }`  
Errors: `401` invalid credentials (constant-time response, unknown email and wrong password are indistinguishable) · `429` rate limited

### DELETE /auth/account
Deletes the authenticated account and all owned data: resumes, skill-gap results,
job matches, applications and their audit events, plus the user's vector
embeddings (removed from ChromaDB before the rows).  
Response: `204 No Content`  
Errors: `401` not authenticated.

## 2. Resumes

### POST /resumes
Multipart: `file` (PDF/DOCX), `target_role: string`  
Response: `{ "resume_id", "parsed", "ats_score", "ats_flags" }`  
Hardening: max 10 MB (streamed, aborted mid-upload when exceeded), content
sniffed by magic bytes (PDF/DOCX only, extension alone is not trusted),
stored filename sanitized. Errors: `400` unsupported/oversized file · `429` rate limited.

### GET /resumes
List: `[{ "resume_id", "target_role", "ats_score", "version", "created_at" }]`

### GET /resumes/{resume_id}
Full parsed resume + ATS score + target role.

### PATCH /resumes/{resume_id}
Body: corrected fields from the user.

### DELETE /resumes/{resume_id}
Deletes one resume, its skill-gap results and any application drafts built from
it, and removes its vector embeddings from ChromaDB.  
Response: `204 No Content` · `404` not found or not yours.

## 3. Skill gap

### POST /skill-gap
Body: `{ "resume_id", "target_role" }`  
Response: `{ "have": [...], "missing": [...], "recommendations": [{ "skill", "project_idea", "resource" }] }`

### GET /skill-gap
List past analyses for the current user (includes `interview_questions` once generated).

### POST /skill-gap/{gap_id}/interview-questions
Generates interview prep from a persisted gap result: 1–2 questions per missing
skill + 2 behavioral. LLM via Ollama, deterministic template fallback.  
Response: `{ "skill_gap_id", "target_role", "questions": [{ "skill" | null, "question" }], "method": "llm" | "template" }`  
Persisted on the result row (`interview_questions`); regenerating replaces it.  
Errors: `404` not found or not yours.

## 4. Jobs

### POST /jobs/ingest
Body: `{ "source"?, "external_id"?, "title", "company"?, "location"?, "raw_description"? }`  
Response: job detail with `structured_requirements.skills` (LLM extraction + keyword fallback).  
Errors: `409` already ingested (`source` + `external_id`).

### POST /jobs/external/search
Body: `{ "keywords"?, "location"?, "sources"? ["remotive"|"arbeitnow"|"remoteok"|"adzuna"], "limit"? ≤25 }`  
Response: `{ "results": [{ "source", "external_id", "title", "company", "location", "description", "url", "posted_at", "salary_min"?, "salary_max"?, "salary_currency"? }], "errors": { source: message } }`  
Does **not** persist. Partial source failures return results + errors (HTTP 200).  
Adzuna is skipped silently in the default fan-out when `ADZUNA_APP_ID`/`ADZUNA_APP_KEY` are unset; explicitly requesting it then returns `errors.adzuna = "not configured (...)"`.

### POST /jobs/external/import
Body: `{ "source", "external_id", "title", "company"?, "location"?, "description"?, "salary_min"?, "salary_max"?, "salary_currency"? }`  
Response: persisted job detail (skills extracted). Errors: `409` duplicate.

### GET /jobs
List catalog: `[{ "job_id", "source", "title", "company", "location", "salary_min", "salary_max", "salary_currency" }]`

### GET /jobs/{job_id}
Full job detail + structured requirements + salary fields (`null` when the source doesn't provide them).

## 5. Matches

### POST /matches/run
Body: `{ "resume_id", "job_id"? , "top_n"? }`  
Response: `{ "status": "ok", "matches": [{ "job_id", "title", "company", "match_score", "rank", "match_reasons", "skill_gap" }] }`  
Re-running upserts matches (no duplicates).  
`match_score` is always the deterministic skill-overlap score. The top 10
candidates are additionally re-ranked by the LLM (`LLM_RERANK_TOP_N`); the
LLM must return a validated permutation of the job ids or the deterministic
order is kept. `rank` (1-based) reflects the final ordering and is persisted
in `match_reasons`.

### GET /matches
List the current user's matches, score-ordered (includes `rank`).

## 6. Applications

Lifecycle: `drafted` → `approved` → `applied` → `withdrawn`.  
**No code path sets `applied` without `approved` first.**

### POST /applications
Body: `{ "job_id", "resume_id" }` → creates a `drafted` application.

### GET /applications
List with job title/company and drafts.

### GET /applications/{application_id}
Detail including `draft_resume`, `draft_cover_letter`.

### PATCH /applications/{application_id}
Body: `{ "status"?, "draft_cover_letter"?, "draft_resume"? }`  
Status transitions validated (`400` on unknown statuses). Every accepted
transition writes an immutable `application_events` row (from/to status, actor,
timestamp) — this is the approval/apply audit trail.

### GET /applications/{application_id}/events
Returns the audit trail, oldest first:
`[{ "event_id", "from_status", "to_status", "actor", "created_at" }]`  
Errors: `404` not found or not yours.

### POST /applications/{application_id}/draft
Generates AI cover letter + tailored skills order (LLM or template).  
Contract: `202` + `{ "task_id", "status": "PENDING" }` (broker up) or inline `SUCCESS` with result (broker down).  
Guards: `404` not owner · `400` status ≠ drafted or resume unparsed.  
Result keeps `status: "drafted"` — human must PATCH → `approved`.

## 7. Weekly reports

### POST /reports/weekly/generate
Computes/refreshes this week's report (Monday UTC) for the current user. No Redis required.  
Response: `{ "report_id", "week_start", "metrics", "markdown", "created_at" }`

### GET /reports/weekly/latest
Latest report or `404`.

### GET /reports/weekly
Summaries (no markdown), week-ordered.

### GET /reports/weekly/{report_id}
Detail (ownership-checked → `404` if not yours).

**Scheduled path:** Celery Beat runs `career.weekly_reports` Mondays 08:00 UTC for all users.

## 8. Background tasks

### POST /tasks/skill-gap
Body: `{ "resume_id", "target_role" }` → `202` task contract (same as drafting).

### POST /tasks/matches
Body: `{ "resume_id", "job_id"?, "top_n"? }`

### GET /tasks/{task_id}
`{ "task_id", "status", "result"? , "error"? }` — ownership-checked (`404` if result belongs to another user; `503` if broker down for pending lookups).

## 9. Health & meta (root, no `/api/v1` prefix)

### GET /health
```json
{
  "status": "ok | degraded",
  "components": {
    "database": "ok | error: ...",
    "redis": "ok | unreachable (sync fallback active)",
    "ollama": "ok | unreachable (LLM features will use fallbacks)"
  }
}
```

### GET /metrics
Prometheus text exposition (no auth): `skillgraph_requests_total` (method/route/status
counters) and `skillgraph_request_duration_seconds` (per-route histogram).
In-process per worker — each worker process reports its own slice.

### GET /docs/openapi.json
Live OpenAPI document served from the running app.

## 10. Automation platform endpoints (Phases 1–6)

All are under `/api/v1` and authenticated. Legacy endpoints/response shapes are preserved; new fields are additive.

- **Discovery/preferences/profile/sources:** `POST /discovery/run`, `GET /discovery/runs`, `GET /discovery/latest`, `GET /discovery/runs/{run_id}`, `GET/PUT/PATCH /preferences`, `POST /preferences/reset`, `GET /profile`, `GET /sources`, `PATCH /sources/{source}`, `GET /sources/{source}/health`.
- **Imports:** `POST /jobs/import`, `POST /jobs/import/bulk`, `POST /jobs/import/csv`, `POST /jobs/import/email`, `POST /jobs/import/email/file`.
- **Recommendations/state:** `GET /jobs/recommended` (filters/sort/paging), `GET /jobs/saved`, `GET /jobs/excluded`, `PATCH /jobs/{job_id}/state`, `GET /jobs/{job_id}/analysis`.
- **Applications:** `POST /applications/{id}/prepare`, `GET /applications/{id}/review`, `GET /applications/{id}/answers`, `PATCH /applications/{id}/answers/{question_key}`, `GET /applications/{id}/variants`, `GET/PATCH /applications/{id}/variants/{variant_id}`, `GET /applications/{id}/variants/{variant_id}/download?format=pdf|docx`, `POST /applications/{id}/regenerate-documents`, `GET /applications/{id}/documents/{resume|cover_letter|answers}?format=pdf|docx`.
- **Dashboard/notifications/reports:** `GET /dashboard/overview`; `GET /notifications`, `GET /notifications/unread-count`, `PATCH /notifications/{id}`, `PATCH /notifications/{id}/read`, `POST /notifications/read-all`; `GET /reports/daily`, `GET /reports/daily/latest`, `POST /reports/daily/generate?report_date=YYYY-MM-DD`, `GET /reports/daily/{report_ref}`, `GET /reports/analytics?days=30`.
- **Status lifecycle:** `discovered, shortlisted, drafted, needs_review, approved, applied, interview, assessment, offer, rejected, withdrawn, archived`; `applied` only from `approved`; same-state PATCH is a no-op; events are append-only.

Detailed request/response notes and examples: [`automation_platform.md`](automation_platform.md).
