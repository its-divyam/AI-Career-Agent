# API Specification

Base URL: `/api/v1` (except `/health` and `/docs/openapi.json`, which are at the app root).  
Framework: FastAPI. Authenticated endpoints require `Authorization: Bearer <JWT>`.  
Rate limits: signup/login **10/min per IP** (slowapi); default 60/min configured for future decoration.

This document reflects the **implemented** API (Phase 3). Design-stage endpoints that were never built (`/jobs/search`, `/agent-runs`, `/reports` email delivery, etc.) are intentionally omitted.

## 1. Auth

### POST /auth/signup
Body: `{ "email": string, "password": string }`  
Response: `201 { "user_id", "email", "access_token", "token_type": "bearer" }`  
Errors: `400` email already registered · `422` validation · `429` rate limited

### POST /auth/login
Body: `{ "email": string, "password": string }`  
Response: `200 { "user_id", "email", "access_token", "token_type": "bearer" }`  
Errors: `401` invalid credentials · `429` rate limited

## 2. Resumes

### POST /resumes
Multipart: `file` (PDF/DOCX), `target_role: string`  
Response: `{ "resume_id", "parsed", "ats_score", "ats_flags" }`

### GET /resumes
List: `[{ "resume_id", "target_role", "ats_score", "version", "created_at" }]`

### GET /resumes/{resume_id}
Full parsed resume + ATS score + target role.

### PATCH /resumes/{resume_id}
Body: corrected fields from the user.

## 3. Skill gap

### POST /skill-gap
Body: `{ "resume_id", "target_role" }`  
Response: `{ "have": [...], "missing": [...], "recommendations": [{ "skill", "project_idea", "resource" }] }`

### GET /skill-gap
List past analyses for the current user.

## 4. Jobs

### POST /jobs/ingest
Body: `{ "source"?, "external_id"?, "title", "company"?, "location"?, "raw_description"? }`  
Response: job detail with `structured_requirements.skills` (LLM extraction + keyword fallback).  
Errors: `409` already ingested (`source` + `external_id`).

### POST /jobs/external/search
Body: `{ "keywords"?, "location"?, "sources"? ["remotive"|"arbeitnow"|"remoteok"], "limit"? ≤25 }`  
Response: `{ "results": [{ "source", "external_id", "title", "company", "location", "description", "url", "posted_at" }], "errors": { source: message } }`  
Does **not** persist. Partial source failures return results + errors (HTTP 200).

### POST /jobs/external/import
Body: `{ "source", "external_id", "title", "company"?, "location"?, "description"? }`  
Response: persisted job detail (skills extracted). Errors: `409` duplicate.

### GET /jobs
List catalog: `[{ "job_id", "source", "title", "company", "location" }]`

### GET /jobs/{job_id}
Full job detail + structured requirements.

## 5. Matches

### POST /matches/run
Body: `{ "resume_id", "job_id"? , "top_n"? }`  
Response: `{ "status": "ok", "matches": [{ "job_id", "title", "company", "match_score", "match_reasons", "skill_gap" }] }`  
Re-running upserts matches (no duplicates).

### GET /matches
List the current user's matches, score-ordered.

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
Status transitions validated (`400` on unknown statuses).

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

### GET /docs/openapi.json
Live OpenAPI document served from the running app.
