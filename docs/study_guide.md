# Skillgraph — Study Guide

Everything you need to remember about the project, organized by topic. Use this for viva prep, interviews, or revising before a demo.

---

## 1. One-Liner Description

> Skillgraph is an AI-powered career assistant that parses resumes with an LLM, computes skill gaps against a 63-skill taxonomy, sources live jobs from free APIs, scores matches, and drafts application packages — all behind JWT auth with per-user data isolation.

---

## 2. Tech Stack (memorize this table)

| Layer | Technology | Why |
|-------|-----------|-----|
| Frontend | Next.js 15, React 19, Tailwind CSS v4 | Server components, fast builds |
| Backend | FastAPI, SQLAlchemy 2.0 (async), Pydantic | Async-first, auto OpenAPI docs |
| Database | SQLite (dev) → PostgreSQL (prod) | Zero-setup dev, production-ready via Docker |
| Auth | JWT (python-jose) + bcrypt | Stateless tokens, secure hashing |
| LLM | Ollama — llama3.2 (parsing), nomic-embed-text (embeddings) | Local, free, no API keys |
| Vector Store | ChromaDB (persistent) | RAG with per-user namespacing |
| Orchestration | LangGraph | Stateful graph with retry + quality gate |
| Task Queue | Celery + Redis | Async processing + beat scheduler |
| Job Sources | Remotive, Arbeitnow, RemoteOK | Free, no API keys |
| Rate Limiting | slowapi + limits | Auth: 10/min, default: 60/min |
| CI | GitHub Actions | Tests + build on push/PR |
| Migrations | Alembic | Version-controlled schema |
| Testing | pytest + pytest-asyncio | 66 tests, all passing |

---

## 3. Architecture (the big picture)

```
User → Next.js (port 3000)
         │
         ▼
       FastAPI (port 8000/8001)
         │
    ┌────┼────────────┬──────────────┐
    ▼    ▼            ▼              ▼
  SQLite  ChromaDB   Ollama       Redis
  (data)  (vectors)  (LLM+embed)  (Celery broker)
                              │
                              ▼
                        Celery Worker
                        + Beat (Mondays 8am UTC)
```

**Key principle:** Every layer degrades gracefully — if Redis dies, tasks run inline; if Ollama dies, templates/grounded fallbacks kick in; if ChromaDB dies, static recommendations are served.

---

## 4. Database Schema (9 tables)

```
users ──────┬── resumes ──────┬── skill_gap_results
            │                 │
            ├── user_skills ──┘ (links to skills)
            │
            ├── job_matches ──── jobs
            │
            ├── applications
            │
            └── progress_reports
```

| Table | Key Columns | Notes |
|-------|------------|-------|
| `users` | id, email, hashed_password, is_active | bcrypt hashed |
| `resumes` | id, user_id, parsed_json, ats_score, target_role | JSON stores skills/experience/education |
| `skills` | id, name, category, aliases | 63 seeded; aliases like "tf" → "TensorFlow" |
| `user_skills` | user_id, skill_id, source | Extracted from resumes |
| `skill_gap_results` | user_id, target_role, have[], missing[], recommendations | Computed gap |
| `jobs` | id, title, company, required_skills, source, external_id | Global catalog |
| `job_matches` | user_id, resume_id, job_id, match_score | Per-user scores |
| `applications` | user_id, job_id, status, draft_cover_letter, draft_resume_json | Lifecycle: drafted → approved → applied → withdrawn |
| `progress_reports` | user_id, week_start, metrics_json, markdown | Unique per (user, week) |

**Critical:** Every table has `user_id` and every query filters by it.

---

## 5. All 29 API Endpoints

### Auth (2)
```
POST /api/v1/auth/signup     → {access_token, token_type}
POST /api/v1/auth/login      → {access_token, token_type}
```
Rate limited: 10/minute each.

### Resumes (4)
```
POST   /api/v1/resumes              → upload PDF/DOCX, parse, index to ChromaDB
GET    /api/v1/resumes              → list user's resumes
GET    /api/v1/resumes/{id}         → single resume with parsed_json
PATCH  /api/v1/resumes/{id}         → update target_role
```

### Skill Gap (2)
```
POST /api/v1/skill-gap              → run analysis (LangGraph), returns gap + recommendations
GET  /api/v1/skill-gap              → list past analyses
```

### Jobs (5)
```
POST /api/v1/jobs                   → ingest job manually (dedup → 409)
GET  /api/v1/jobs                   → list catalog
GET  /api/v1/jobs/{id}              → single job
POST /api/v1/jobs/external/search   → live search (Remotive/Arbeitnow/RemoteOK)
POST /api/v1/jobs/external/import   → import one result into catalog
```

### Matches (2)
```
POST /api/v1/matches/run            → score all jobs against resume
GET  /api/v1/matches                → list past matches
```

### Applications (5)
```
POST   /api/v1/applications         → create draft (status: "drafted")
GET    /api/v1/applications         → list user's applications
GET    /api/v1/applications/{id}    → single application
PATCH  /api/v1/applications/{id}    → change status (drafted→approved→applied→withdrawn)
POST   /api/v1/applications/{id}/draft  → AI draft cover letter + tailored resume (202 + poll)
```

### Background Tasks (3)
```
POST /api/v1/tasks/skill-gap        → 202 {task_id, status} or sync fallback
POST /api/v1/tasks/matches          → 202 {task_id, status} or sync fallback
GET  /api/v1/tasks/{id}             → task status + result (ownership-checked)
```

### Reports (4)
```
POST /api/v1/reports/weekly/generate  → on-demand report for current user
GET  /api/v1/reports/weekly/latest    → most recent report
GET  /api/v1/reports/weekly           → list all reports
GET  /api/v1/reports/weekly/{id}      → single report
```

### Health (1) + Docs (1)
```
GET /health                        → {status: ok|degraded, components: {db, redis, ollama}}
GET /docs/openapi.json             → dynamic OpenAPI schema
```

---

## 6. Key Design Decisions (likely viva questions)

### Q: Why broker-down fallback?
**A:** If Redis is unavailable, task endpoints would return 500. Instead, a TCP pre-flight check (`broker_reachable()`, 2s timeout) detects this and runs the same work synchronously, returning `202 {status: "SUCCESS", result}`. The frontend can't tell the difference.

### Q: Why deterministic matching instead of embedding similarity?
**A:** Embedding similarity requires an LLM call per job (slow, expensive). Deterministic keyword extraction with word-boundary guards is fast, explainable, and testable. LLM re-ranking is planned for Phase 4.

### Q: Why Remotive/Arbeitnow/RemoteOK instead of Adzuna/JSearch?
**A:** Adzuna requires a free app ID/key; JSearch (RapidAPI) is paid. These three are free with no credentials — ideal for a college project.

### Q: How does the human approval gate work?
**A:** Application status starts as `drafted`. AI can only generate drafts while status is `drafted`. After generation, status stays `drafted`. A human must PATCH to `approved` before "Mark Applied" is available. No code path reaches `applied` without `approved`.

### Q: Why LangGraph instead of plain function calls?
**A:** LangGraph provides state management, retry logic, and a quality gate (routes degenerate parses to review). Parity tests proved graph output is identical to direct calls — it's pure orchestration.

### Q: How is per-user isolation enforced?
**A:** `get_current_user` dependency extracts `user_id` from JWT. Every query filters by `user_id`. ChromaDB queries use `where={"user_id": ..., "resume_id": ...}` filters. Task status endpoints check ownership.

### Q: Why Alembic instead of `create_all`?
**A:** `create_all` doesn't handle migrations — you can't add columns or change types. Alembic provides version-controlled, reversible schema changes. Baseline revision `a4f4540d1f2e` + `c8d1e5f7a2b3` (progress_reports).

### Q: What happens when the LLM is unavailable?
**A:** Multiple fallbacks: resume parsing uses a regex-based fallback extractor; skill-gap recommendations use static taxonomy-based suggestions; cover letters use a deterministic template; tailored resumes use a copy of the original with skills reordered.

---

## 7. LangGraph Analysis Graph

```
CareerState (user_id, resume_id, ...)
    │
    ▼
retrieve_node ──▶ fetch skills + ChromaDB chunks (top-4)
    │
    ▼
ats_node ──▶ compute ATS score
    │
    ▼
gap_node ──▶ compute skill gap (2 retries on failure)
    │
    ├─▶ quality gate: if overlap == 0 → review_node (fallback)
    │
    ▼
Final state: {have[], missing[], recommendations[], ats_score}
```

**Quality gate:** If the graph produces zero skill overlap (degenerate parse), it routes to a review fallback instead of returning empty results.

---

## 8. Celery Task System

### 4 Registered Tasks
| Task | Purpose |
|------|---------|
| `career.analyze_resume` | Skill-gap analysis (LangGraph) |
| `career.match_jobs` | Job matching (overlap scoring) |
| `career.draft_application` | Cover letter + tailored resume |
| `career.weekly_reports` | Generate reports for all users |

### Beat Schedule
```python
"weekly-progress-reports": {
    "task": "career.weekly_reports",
    "schedule": crontab(day_of_week="monday", hour=8, minute=0),  # Mondays 08:00 UTC
}
```

### Task Flow (the fallback pattern)
```python
def run_task(...):
    if broker_reachable():          # TCP check, 2s timeout
        task = my_task.delay(...)   # enqueue
        return 202 {task_id: task.id, status: "PENDING"}
    else:
        result = my_task.apply(...) # run inline (brokerless)
        return 202 {status: "SUCCESS", result: result}
```

### Worker Command
```bash
# Docker (Linux, prefork + embedded beat):
celery -A app.tasks.celery_app worker --loglevel=info --concurrency=2 -B

# Windows local dev (no prefork):
celery -A app.tasks.celery_app worker --pool=solo --loglevel=info
```

---

## 9. RAG Pipeline (ChromaDB)

```
Resume uploaded
    │
    ▼
chunk_text(text, size=800, overlap=150)
    │
    ▼
index_resume(resume_id, user_id, chunks)
    │  (ChromaDB collection, namespaced by user_id + resume_id)
    │
    ▼
Skill-gap analysis
    │
    ▼
query_resume_chunks(resume_id, user_id, query, top_k=4)
    │  (filtered by where={"user_id": ..., "resume_id": ...})
    │
    ▼
Top-4 chunks → injected as context into recommendation prompt
```

**Embedding:** Ollama `nomic-embed-text` via `OllamaEmbeddingFunction` + async `ollama_embed` wrapper.

---

## 10. Application Drafting Agent

### What it does
1. **Cover letter** — LLM generates from job description + resume context; template fallback if LLM down
2. **Tailored resume** — deep copy of original, skills reordered by job relevance, summary added

### Anti-fabrication guarantee
- Prompt rules forbid inventing employers/dates/degrees
- Tailored resume: only `skills` order and `summary` touched
- Experience/education/projects bytes are **identical** to original (asserted in tests)

### Approval gate flow
```
drafted ──AI generates──▶ drafted (with drafts)
    │
    human PATCH
    ▼
approved ──"Mark Applied"──▶ applied
    │
    human PATCH
    ▼
withdrawn
```

---

## 11. Frontend Pages (12)

| Page | Route | What it does |
|------|-------|-------------|
| Landing | `/` | Logo, features, 4-step walkthrough |
| Login | `/login` | JWT auth form |
| Register | `/register` | Signup form |
| Dashboard | `/dashboard` | Resume status, skill gaps, job matching CTA |
| Upload | `/upload` | PDF/DOCX upload, parsing progress, ATS score |
| Skill Gap | `/skill-gap` | Target role selection, gap analysis, recommendations |
| Jobs | `/jobs` | Catalog, external search, matching, apply |
| Job Detail | `/jobs/[id]` | Required skills, match score, apply |
| Applications | `/applications` | Tracker with lifecycle, AI draft generation |
| Reports | `/reports` | Weekly metrics, markdown report, generate button |
| 404 | `/_not-found` | Default |

### Key frontend patterns
- **`useTask` hook** — polls `GET /tasks/{id}` every 2s until SUCCESS/FAILURE
- **Server components** — Nav, landing page are server-rendered
- **Client components** — forms, dashboards use `"use client"` for interactivity
- **All links** — use `next/link` for client-side routing

---

## 12. Testing (66 tests across 12 files)

| File | Tests | What it covers |
|------|-------|---------------|
| `test_resume_agent.py` | 3 | ATS scoring, text extraction fallback |
| `test_skill_agent.py` | 6 | Skill normalization, gap computation, role requirements |
| `test_rag.py` | 6 | Chunking, indexing/query, per-user isolation |
| `test_graph.py` | 7 | Parity, retry, quality gate, review fallback |
| `test_job_agent.py` | 7 | Keyword extraction, match scoring |
| `test_jobs_api.py` | 5 | CRUD, external search/import, dedup |
| `test_tasks.py` | 7 | Celery tasks, sync fallback, ownership |
| `test_application_agent.py` | 4 | Template, tailoring, no-fabrication, LLM path |
| `test_drafting_api.py` | 4 | Sync fallback, status guards, ownership |
| `test_reports.py` | 6 | Week math, markdown, metrics, upsert, beat task |
| `test_monitoring.py` | 5 | Health components, openapi, timing header, 429 |
| `conftest.py` | — | Disables rate limiting for tests |

### Testing philosophy
- **Hermetic:** Tests don't require Redis, Ollama, or ChromaDB to be running
- **Eager mode:** Celery tasks run synchronously (`.apply()` not `.delay()`)
- **Monkeypatched IO:** Network calls are mocked; only math/logic is tested
- **Rate limit off:** `RATE_LIMIT_ENABLED=false` in `conftest.py`

---

## 13. Docker Compose (6 services)

```yaml
db:      postgres:16-alpine, port 5432, healthcheck
redis:   redis:7-alpine, port 6379, healthcheck
ollama:  ollama/ollama:latest, port 11434
api:     builds ./backend, port 8000, depends on db+redis+ollama
worker:  builds ./backend, celery worker + -B (embedded beat)
web:     builds ./frontend, port 3000, depends on api
```

**Startup order:** db → redis → ollama → api → worker → web (healthcheck-gated).

---

## 14. Environment Variables

```env
DATABASE_URL=sqlite+aiosqlite:///./career_agent.db
JWT_SECRET_KEY=change-me-in-production
LLM_PROVIDER=ollama
LLM_MODEL=llama3.2
LLM_BASE_URL=http://localhost:11434
EMBED_MODEL=nomic-embed-text
RAG_TOP_K=4
REDIS_URL=redis://localhost:6379/0
CHROMA_PERSIST_DIR=./data/chroma
RATE_LIMIT_ENABLED=true
RATE_LIMIT_DEFAULT=60/minute
RATE_LIMIT_AUTH=10/minute
MAX_UPLOAD_SIZE_MB=10
```

---

## 15. Common Viva Questions (rapid-fire)

**Q: What's the auth mechanism?**
JWT with bcrypt. `get_current_user` dependency on every protected endpoint.

**Q: How many tables?** 9.

**Q: How many endpoints?** 29.

**Q: How many tests?** 66.

**Q: What LLM and why?** Ollama llama3.2 — local, free, no API keys.

**Q: What embedding model?** nomic-embed-text via Ollama.

**Q: Why LangGraph?** Stateful orchestration with retry and quality gate.

**Q: What's the vector store?** ChromaDB, persistent, per-user namespaced.

**Q: How does background processing work?** Celery + Redis, with TCP pre-flight fallback to sync execution.

**Q: What's the human approval gate?** Applications stay `drafted` after AI generation; human must PATCH to `approved` before applying.

**Q: What CI runs?** GitHub Actions: pytest (backend) + next build (frontend) on push/PR to main.

**Q: What rate limits?** Auth: 10/min. Default: 60/min (configured, not enforced globally yet).

**Q: How many Alembic revisions?** 2 — baseline `a4f4540d1f2e` + `c8d1e5f7a2b3` (progress_reports).

**Q: What happens if Redis dies?** Tasks run inline; API returns 202 with result instead of 500.

**Q: What happens if Ollama dies?** Parsing uses regex fallback; recommendations use static taxonomy; cover letters use template.

**Q: Why free job sources?** Adzuna needs API key; JSearch is paid. Remotive/Arbeitnow/RemoteOK are free.

**Q: What's the anti-fabrication guarantee?** Tailored resume only reorders skills; experience/education bytes are identical (asserted in tests).

**Q: How is per-user isolation tested?** Tests create two users and verify cross-user access returns 404/403.

---

## 16. Key Files to Remember

| File | What it does |
|------|-------------|
| `app/main.py` | FastAPI app, CORS, limiter, access log, router registration |
| `app/config.py` | All settings (env-driven) |
| `app/utils/dependencies.py` | `get_current_user` JWT dependency |
| `app/utils/broker.py` | `broker_reachable()` TCP pre-flight |
| `app/utils/limits.py` | Shared slowapi `Limiter` |
| `app/graph/runner.py` | `build_graph()` + `run_analysis()` |
| `app/graph/nodes.py` | retrieve → ATS → gap (with retry + quality gate) |
| `app/rag/store.py` | ChromaDB client, chunking, index, query |
| `app/rag/embeddings.py` | Ollama embedding function |
| `app/services/job_sources.py` | Remotive/Arbeitnow/RemoteOK adapters |
| `app/services/drafting.py` | `run_and_persist_draft()` shared by route + task |
| `app/services/reports.py` | Metrics computation + markdown rendering |
| `app/agents/application_agent.py` | Cover letter + tailored resume generation |
| `app/tasks/celery_app.py` | Celery config + beat schedule |
| `app/tasks/analysis_tasks.py` | 4 task functions |
| `frontend/src/lib/api.ts` | All API client methods |
| `frontend/src/lib/useTask.ts` | Background task polling hook |
| `backend/tests/conftest.py` | Disables rate limiting for tests |
| `.github/workflows/ci.yml` | CI: pytest + next build |

---

## 17. Gotchas / Trivia

- **Windows Celery:** Must use `--pool=solo` (no prefork support)
- **Two dev servers:** Never run `next dev` on both 3000 and 3001 simultaneously — corrupts `.next` cache
- **slowapi:** Default limits only enforce on decorated routes, not globally
- **Task registration:** Tasks must be imported in `app/tasks/__init__.py` or worker won't discover them
- **ChromaDB queries:** Always filter with `where={"user_id": ..., "resume_id": ...}` or you leak data across users
- **Alembic on SQLite:** Needs `batch_alter_table()` for ALTER operations
- **LLM JSON:** Always parse with fallback — llama3.2 sometimes returns malformed JSON
- **JWT expiry:** 24 hours (`JWT_ACCESS_TOKEN_EXPIRE_MINUTES=1440`)

---

*Last updated: October 2026. Keep this updated as the project evolves.*
