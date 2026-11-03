# Skillgraph

An AI-powered career assistant that parses resumes, identifies skill gaps against target roles, and provides personalized project/resource recommendations — all with a human-in-the-loop approach.

## Features

- **Resume Upload & Parsing** — PDF/DOCX upload with LLM-powered structured extraction (skills, experience, projects, education) and ATS compatibility scoring
- **Skill Gap Analysis** — Compares your resume against a target role's requirements using a canonical skills taxonomy (63+ skills, 7 role presets)
- **Personalized Recommendations** — Project ideas and learning resources grounded in your specific skill gaps
- **Job Matching** — Deterministic skill-overlap scoring against an ingested job catalog, persisted per user
- **Applications** — Draft → approve → apply → withdraw lifecycle with timestamps
- **Background Tasks** — Celery-powered async analysis/matching/drafting with 202 + poll contract and automatic sync fallback when Redis is down
- **External Job Search** — Live search across Remotive, Arbeitnow, and RemoteOK (free, no API keys) with one-click import
- **AI Application Drafts** — Cover letter + tailored skills order generated per job; human must approve before apply
- **Weekly Reports** — Celery beat generates a progress report every Monday (or on demand)
- **JWT Authentication** — Secure signup/login with bcrypt password hashing, timing-equalized login, and a signup password policy
- **Security & Privacy** — Per-user rate limits, hardened uploads, account/resume deletion (including vector embeddings), audit trail for every application status change, prompt-injection-resistant LLM framing, security headers, and CI dependency scanning
- **Accessible UI** — Design system with skeletons, empty states, toasts, keyboard focus rings, reduced-motion support, and responsive mobile/desktop layouts

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | FastAPI, SQLAlchemy (async), Pydantic |
| Database | SQLite (local dev) / PostgreSQL (production) |
| Frontend | Next.js 16, React 19, Tailwind CSS |
| Auth | JWT (python-jose), bcrypt |
| Resume Parsing | pdfplumber, python-docx, Ollama (LLM) |
| Agents | LangGraph (analysis + matching graphs), ChromaDB RAG |
| Background Jobs | Celery + Redis (with sync fallback) + beat scheduler |
| External Jobs | Remotive, Arbeitnow, RemoteOK (httpx) |
| Migrations | Alembic |
| Testing | pytest, pytest-asyncio, Vitest, React Testing Library |
| Rate Limiting | slowapi (per-user keys) |
| CI | GitHub Actions (tests + `pip-audit` + `npm audit`) |

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+
- [Ollama](https://ollama.ai) (optional, for LLM-powered resume parsing)

### 1. Backend Setup

```bash
cd backend

# Create virtual environment (if not already created)
python -m venv ../venv
../venv/Scripts/activate        # Windows
# source ../venv/bin/activate   # macOS/Linux

# Install dependencies
pip install -r requirements.txt

# Initialize database and seed skills
python init_db.py
python seed_skills.py

# Start the API server (port 8001)
.\start.ps1                    # Windows (auto-kills port conflicts)
# uvicorn app.main:app --reload --port 8001   # manual start
```

### 2. Frontend Setup

```bash
cd frontend

# Install dependencies
npm install

# Start dev server
npm run dev
```

### 3. Open

- **Frontend:** http://localhost:3000
- **Backend API:** http://localhost:8001
- **API Docs:** http://localhost:8001/docs

## API Endpoints

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `POST` | `/api/v1/auth/signup` | No | Create account (password 8–72 chars) |
| `POST` | `/api/v1/auth/login` | No | Login, get JWT token |
| `DELETE` | `/api/v1/auth/account` | Yes | Delete account + all owned data (incl. vectors) |
| `POST` | `/api/v1/resumes` | Yes | Upload resume (PDF/DOCX, ≤10 MB, magic-byte checked) |
| `GET` | `/api/v1/resumes` | Yes | List your resumes |
| `GET` | `/api/v1/resumes/{id}` | Yes | Get parsed resume |
| `PATCH` | `/api/v1/resumes/{id}` | Yes | Update resume fields |
| `DELETE` | `/api/v1/resumes/{id}` | Yes | Delete a resume, its gaps/drafts and vectors |
| `POST` | `/api/v1/skill-gap` | Yes | Compute skill gap for target role (LangGraph) |
| `GET` | `/api/v1/skill-gap` | Yes | List past gap analyses |
| `POST` | `/api/v1/skill-gap/{id}/interview-questions` | Yes | Interview prep from a gap result (LLM + template) |
| `POST` | `/api/v1/jobs/ingest` | Yes | Ingest a job posting |
| `POST` | `/api/v1/jobs/external/search` | Yes | Live search Remotive/Arbeitnow/RemoteOK |
| `POST` | `/api/v1/jobs/external/import` | Yes | Import an external job into the catalog |
| `GET` | `/api/v1/jobs` | Yes | List jobs |
| `GET` | `/api/v1/jobs/{id}` | Yes | Job detail + requirements |
| `POST` | `/api/v1/matches/run` | Yes | Score jobs against a resume |
| `GET` | `/api/v1/matches` | Yes | List your matches (score-ordered) |
| `POST` | `/api/v1/applications` | Yes | Create application draft |
| `GET` | `/api/v1/applications` | Yes | List your applications |
| `GET` | `/api/v1/applications/{id}` | Yes | Application detail |
| `PATCH` | `/api/v1/applications/{id}` | Yes | Update drafts / lifecycle status |
| `GET` | `/api/v1/applications/{id}/events` | Yes | Immutable status-transition audit trail |
| `POST` | `/api/v1/applications/{id}/draft` | Yes | AI-draft cover letter + tailored resume (202 + poll) |
| `POST` | `/api/v1/reports/weekly/generate` | Yes | Generate this week's progress report now |
| `GET` | `/api/v1/reports/weekly/latest` | Yes | Latest weekly report |
| `GET` | `/api/v1/reports/weekly` | Yes | List weekly reports |
| `GET` | `/api/v1/reports/weekly/{id}` | Yes | Report detail |
| `POST` | `/api/v1/tasks/skill-gap` | Yes | Async gap analysis (202 + poll) |
| `POST` | `/api/v1/tasks/matches` | Yes | Async matching (202 + poll) |
| `GET` | `/api/v1/tasks/{id}` | Yes | Task status (ownership-checked) |
| `GET` | `/health` | No | Health check (DB/Redis/Ollama components) |
| `GET` | `/metrics` | No | Prometheus metrics (request counts + latency histogram) |

## Pages

| Route | Description |
|-------|-------------|
| `/` | Landing page with feature overview |
| `/register` | Create account |
| `/login` | Login |
| `/upload` | Drag-and-drop resume upload with ATS scoring |
| `/skill-gap` | Side-by-side have/missing skills with recommendations + interview prep (background task + polling) |
| `/dashboard` | Overview with stats and resume table |
| `/jobs` | Job catalog + resume matching + external job search |
| `/jobs/[id]` | Job detail, match check, apply |
| `/applications` | Application tracker with AI drafts + lifecycle actions |
| `/reports` | Weekly progress report (on-demand + Celery beat) |

## Project Structure

```
├── backend/
│   ├── app/
│   │   ├── api/              # FastAPI route handlers
│   │   │   ├── auth.py       # Signup/login
│   │   │   ├── resume.py     # Resume upload/parse (+ RAG indexing)
│   │   │   ├── skill_gap.py  # Skill gap via LangGraph
│   │   │   ├── jobs.py       # Ingest, list, match runs
│   │   │   ├── applications.py # Application lifecycle
│   │   │   ├── task_routes.py  # Async 202 + poll surface
│   │   │   └── health.py     # Health check
│   │   ├── agents/           # Core AI logic
│   │   │   ├── resume_agent.py   # PDF/DOCX parsing + LLM structuring
│   │   │   ├── skill_agent.py    # Skill normalization + gap analysis
│   │   │   └── job_agent.py      # Job skill extraction + match scoring
│   │   ├── graph/            # LangGraph pipelines
│   │   │   ├── runner.py     # Analysis graph (retrieve → ATS → gap)
│   │   │   ├── match_runner.py # Matching graph (score → rank)
│   │   │   └── nodes.py      # Retry + quality-gate routing
│   │   ├── rag/              # ChromaDB retrieval (per-user isolated)
│   │   ├── services/         # Shared by sync routes + Celery tasks
│   │   ├── tasks/            # Celery app + background tasks
│   │   ├── models/           # SQLAlchemy models
│   │   │   ├── user.py
│   │   │   ├── resume.py
│   │   │   ├── skill.py      # Skills, UserSkill, SkillGapResult
│   │   │   ├── job.py        # Job, JobMatch
│   │   │   ├── application.py # Application + ApplicationEvent audit trail
│   │   │   └── report.py     # Weekly progress reports
│   │   ├── schemas/          # Pydantic request/response schemas
│   │   └── utils/
│   │       ├── auth.py       # JWT + bcrypt
│   │       ├── limits.py     # Per-user slowapi limiter
│   │       └── dependencies.py   # Auth dependency
│   ├── tests/                # 143 passing tests (incl. test_security.py)
│   ├── migrations/           # Alembic (baseline + 4 feature/security revisions)
│   ├── init_db.py            # Create all tables (dev convenience)
│   ├── seed_skills.py        # Seed 63 canonical skills
│   ├── seed_jobs.py          # Seed 6 demo jobs
│   ├── start.ps1             # Start script (auto-frees port)
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── app/              # Next.js App Router pages
│       │   ├── page.tsx          # Landing
│       │   ├── layout.tsx        # Root layout + nav
│       │   ├── upload/page.tsx   # Resume upload
│       │   ├── skill-gap/page.tsx # Gap analysis
│       │   ├── dashboard/page.tsx # Dashboard
│       │   ├── jobs/page.tsx     # Job catalog + matching
│       │   ├── jobs/[id]/page.tsx # Job detail + apply
│       │   ├── applications/page.tsx # Application tracker
│       │   ├── reports/page.tsx    # Weekly reports
│       │   ├── login/page.tsx      # Login
│       │   └── register/page.tsx   # Register
│       ├── components/
│       │   ├── Nav.tsx        # Sticky nav + mobile menu
│       │   └── ui/            # Button, Card, Badge, EmptyState, Skeleton, Toast, Field
│       └── lib/
│           ├── api.ts        # API client (all endpoints)
│           ├── auth.ts       # Token management + auth external store
│           └── useTask.ts    # Background-task polling hook
├── docs/                     # Project documentation
│   ├── project.md            # Problem statement & vision
│   ├── architecture.md       # System design
│   ├── apispecification.md   # API contract
│   ├── databasedesign.md     # Schema design
│   ├── security.md           # Security design
│   ├── testing.md            # Testing strategy
│   ├── deployment.md         # Deployment plan
│   └── webui.md              # UI/UX design
├── docker-compose.yml        # Full stack (Postgres, Redis, Ollama, API, Web)
└── README.md
```

## Testing

```bash
cd backend

# Run all backend tests
python -m pytest tests/ -v

# Run frontend tests (Vitest + React Testing Library)
cd ../frontend
npm test

# Backend tests cover:
# - ATS score computation (full vs minimal resume)
# - Resume text extraction fallback
# - Skill normalization (aliases like "tf" → "TensorFlow")
# - Skill gap computation (partial and full skill sets)
# - Role-based skill requirements
# - RAG chunking, indexing/query roundtrip, per-user isolation
# - LangGraph parity with direct calls, retry, review fallback, quality gate
# - Job skill extraction + match scoring math
# - Jobs/matches/applications endpoints + per-user isolation
# - External job adapters + search/import endpoints
# - Application drafting agent (template fallback, no fabrication) + draft API
# - Weekly report metrics/markdown/upsert + endpoints
# - Celery tasks, broker-down sync fallback, task ownership
# - Health components, access-log timing header, rate limiter (429)
# - LLM re-ranking (permutation validation, graph fallback) 
# - Interview questions (agent + endpoint + persistence + ownership)
# - Salary context (adapter extraction + persistence round-trip)
# - Metrics registry + /metrics exposition + X-Request-Id
# - Adzuna adapter (env gate, parsing, partial-failure isolation)
# - Security: password policy, timing-equalized login, upload hardening,
#   per-user rate limits (429), resume/account deletion + vector cleanup,
#   application audit events, security headers/CORS, production JWT fail-fast

# Frontend tests cover (27 total):
# - useTaskPoll state machine (PENDING→SUCCESS, FAILURE, timeout, sync fallback)
# - API client error mapping + auth/Content-Type headers
# - Applications status badges + approve flow
# - UI primitives (Button loading/type, Badge tone, EmptyState, Field a11y, Toast)
# - Nav (logged-out links, active route, logout, mobile menu)
```

## Database

Uses SQLite for local development (zero setup). Schema changes go through
Alembic — never delete the `.db` file:

```bash
cd backend
python -m alembic revision --autogenerate -m "describe change"
python -m alembic upgrade head
```

Switch to PostgreSQL by updating `DATABASE_URL` in `backend/.env`:

```
DATABASE_URL=sqlite+aiosqlite:///./career_agent.db          # default (local)
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/db  # production
```

### Tables

| Table | Purpose |
|-------|---------|
| `users` | Auth credentials |
| `resumes` | Uploaded resumes with parsed JSON + ATS scores |
| `skills` | Canonical skills taxonomy (63 seeded) |
| `user_skills` | Skills extracted from user resumes |
| `skill_gap_results` | Computed gap analyses |
| `jobs` | Job postings catalog |
| `job_matches` | Match scores per user per job |
| `applications` | Application drafts with lifecycle status |
| `application_events` | Immutable status-transition audit trail (from/to, actor, timestamp) |
| `progress_reports` | Weekly progress reports (unique per user + week) |

## Configuration

Environment variables in `backend/.env`:

```env
ENV=development               # anything else makes a default JWT secret fail fast
DATABASE_URL=sqlite+aiosqlite:///./career_agent.db
JWT_SECRET_KEY=change-me-in-production
ALLOWED_ORIGINS=http://localhost:3000  # comma-separated CORS allow-list
LLM_PROVIDER=ollama           # ollama or hosted
LLM_MODEL=llama3.2            # model name
LLM_BASE_URL=http://localhost:11434
EMBED_MODEL=nomic-embed-text  # Ollama embedding model for RAG
RAG_TOP_K=4                   # retrieved chunks per query
REDIS_URL=redis://localhost:6379/0   # Celery broker/backend
CHROMA_PERSIST_DIR=./data/chroma
RATE_LIMIT_ENABLED=true              # slowapi enforcement
RATE_LIMIT_DEFAULT=60/minute         # global default (decorate routes to apply)
RATE_LIMIT_AUTH=10/minute            # signup/login (per IP)
RATE_LIMIT_LLM=10/minute             # resume/gap/match/draft/interview (per user)
RATE_LIMIT_SEARCH=20/minute          # external job search (per user)
LLM_RERANK_ENABLED=true              # LLM re-ranking of top match results
LLM_RERANK_TOP_N=10                  # only the top N candidates are re-ranked
ADZUNA_APP_ID=                       # optional premium job source (skipped if unset)
ADZUNA_APP_KEY=                      # optional premium job source (skipped if unset)
ADZUNA_COUNTRY=in                    # ISO country code for the Adzuna API path
```

### Background worker (production / docker compose)

```bash
docker compose up -d redis db ollama
celery -A app.tasks.celery_app worker --loglevel=info --concurrency=2 -B   # -B = embedded beat (weekly reports)
# Windows local dev (no prefork support):
celery -A app.tasks.celery_app worker --pool=solo --loglevel=info -B
```

Without Redis, task routes automatically run the same work synchronously.

### Deployment

CI builds both Docker images on every push to `main` (`.github/workflows/ci.yml`
`deploy` job) but does not publish them — enable the commented push steps once
a registry exists. Production checklist:

- Set `ENV=production` and a real `JWT_SECRET_KEY`; the app refuses to start if
  the secret is still the public default outside development.
- Set `ALLOWED_ORIGINS` to the deployed frontend origin(s) (no wildcard).
- Point `DATABASE_URL` at PostgreSQL (`postgresql+asyncpg://...`) and run
  `alembic upgrade head`.
- Set `LLM_BASE_URL` to your Ollama instance; LLM features degrade to
  deterministic fallbacks when it is unreachable.
- Set `RATE_LIMIT_ENABLED=true` and tune `RATE_LIMIT_AUTH`, `RATE_LIMIT_LLM`
  and `RATE_LIMIT_SEARCH`; add gateway-level throttling as well.
- Extend the frontend CSP `connect-src` in `next.config.js` with the API origin.
- Optionally set `ADZUNA_APP_ID`/`ADZUNA_APP_KEY` for the premium job source.
- Run the worker with `-B` (embedded beat) or a separate beat process.
- Scrape `GET /metrics` (Prometheus text format) and watch `GET /health`.
- Keep `pip-audit` / `npm audit` green in CI; remove documented ignores when
  upstream fixes ship.

## Roadmap

### Phase 1 (Done) — MVP Linear Pipeline
- [x] Resume upload + parsing
- [x] Skill normalization + gap analysis
- [x] JWT authentication + per-user isolation
- [x] Full frontend (upload, gap analysis, dashboard, auth)

### Phase 2 (Done) — Agentic System
- [x] Alembic migrations (baseline) + Postgres readiness (asyncpg, env-driven URL)
- [x] ChromaDB RAG with per-user isolation + grounded recommendations (fallback-safe)
- [x] LangGraph analysis graph (retrieve → ATS → gap, retry + quality gate) with parity tests
- [x] Jobs pipeline: ingest, deterministic matching engine, match graph, applications lifecycle
- [x] Celery background tasks (202 + poll, broker-down sync fallback, ownership-checked status)
- [x] Frontend: jobs catalog/detail, applications tracker, background-task polling on skill-gap

### Phase 3 (Done) — Production hardening
- [x] External job source integration (Remotive / Arbeitnow / RemoteOK — free, no API keys)
- [x] LLM-tailored resume + cover letter drafting with human approval gate
- [x] Weekly progress reports (Celery beat, Mondays 08:00 UTC + on-demand endpoint)
- [x] CI pipeline (GitHub Actions: backend pytest + frontend build)
- [x] Rate limiting (slowapi) + monitoring (component health, access logs, timing header)

### Phase 4 (Done) — Intelligence & quality
- [x] LLM re-ranking of top match results (validated permutation, deterministic fallback)
- [x] Interview questions generated from skill gaps (LLM + template, persisted)
- [x] Salary context from external sources (Remotive/RemoteOK/Adzuna fields on job detail)
- [x] Frontend test harness (Vitest + React Testing Library, now 27 tests, wired into CI)
- [x] Prometheus `/metrics` endpoint (request counts + latency histogram) + `X-Request-Id`
- [x] Optional Adzuna job source (env-gated, skipped when keys unset)
- [x] Deployment groundwork (CI image-build job on main + production env checklist)

### Phase 5 (Done) — Security hardening & frontend polish
- [x] Security audit remediation across `docs/security.md` (auth, secrets, deletion, injection, rate limits, audit, dependencies)
- [x] Account/resume deletion with vector cleanup + `application_events` audit trail
- [x] Per-user rate limits, upload hardening, security headers, CORS allow-list, production JWT fail-fast
- [x] Design system, accessible nav/layout, and all 10 pages polished without feature changes
- [x] 143 backend tests (incl. 23 security) + 27 frontend tests; lint and build clean

## Project Report & Research Paper

### Abstract

Skillgraph is an AI-powered career assistant that integrates resume parsing,
skill-gap analysis, live external job sourcing, job matching, and application
lifecycle management into one transparent, human-controlled pipeline. A
multi-agent architecture orchestrated with LangGraph coordinates four
specialized agents (Resume, Skill, Job, Application), while a ChromaDB
retrieval-augmented generation layer grounds recommendations and drafts in the
user's real experience. A mandatory human-in-the-loop gate ensures no
application is submitted without explicit approval. Production hardening adds
free external job boards (Remotive, Arbeitnow, RemoteOK), Celery Beat weekly
reports, GitHub Actions CI, per-user rate limiting, security headers,
account/resume deletion with vector cleanup, an immutable application audit
trail, and prompt-injection-resistant LLM framing. The system is built on
FastAPI, Next.js 16, SQLAlchemy async, Celery, and Ollama for local inference,
with deterministic fallbacks for every AI component and complete per-user data
isolation.

**Keywords:** Multi-Agent Systems, Career Assistance, Retrieval-Augmented
Generation, LangGraph, Skill Gap Analysis, Human-in-the-Loop AI, FastAPI,
Next.js, LLM Orchestration, Rate Limiting, Celery Beat, Security Hardening.

### Final results

| Metric | Value |
|--------|-------|
| Backend tests | **143 / 143** (23 security tests) |
| Frontend tests | **27 / 27** |
| Business API endpoints | **31** (+ `/health`, `/metrics`, OpenAPI) |
| Database tables | **10** |
| Frontend routes | 10 user-facing |
| LLM prompts injection-hardened | 6 / 6 |
| `npm run lint` / `npm run build` | clean |
| `pip check` | clean |
| Dependency audit | 0 critical/high frontend; 6 documented unfixable backend advisories |

### Security posture (implemented)

- **AuthZ:** every resource query filtered by `user_id`; delete/events endpoints
  return `404` rather than leaking existence.
- **Secrets:** `ENV != development` fails fast on the public default JWT secret;
  `ALLOWED_ORIGINS` drives CORS; `.env.docker` requires `JWT_SECRET_KEY`.
- **Data protection:** account and resume deletion remove ChromaDB vectors
  before DB rows; ORM cascades clean up gaps, matches and drafts.
- **Prompt injection:** untrusted job/resume text is framed as data, never
  instructions; structured outputs validated; human approval gate unchanged.
- **Rate limits:** per-user (`sub`, IP fallback) on auth, parsing, gap analysis,
  matching, drafting, interview questions and external search.
- **Audit:** `application_events` records every status transition with actor.
- **Dependencies:** direct + risky transitive versions pinned; CI runs
  `pip-audit` (documented ignores) and `npm audit --audit-level=high`.

### Full documents

- Final report: [`docs/weekly_reports/week4.md`](docs/weekly_reports/week4.md)
- Combined multi-phase report: [`docs/weekly_reports/combined_report.md`](docs/weekly_reports/combined_report.md)
- Research paper: [`docs/research_paper.md`](docs/research_paper.md)
- Security design + implementation status: [`docs/security.md`](docs/security.md)
- Change audit trail: [`docs/CHANGELOG.md`](docs/CHANGELOG.md)

## License

MIT
