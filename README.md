# Skillgraph

An AI-powered career assistant that parses resumes, identifies skill gaps against target roles, and provides personalized project/resource recommendations — all with a human-in-the-loop approach.

## Multi-Platform Job Aggregation Engine

A centralized job & internship discovery system built on top of the automation platform:

- **Connector framework** — every source declares an explicit capability matrix (`fetch_jobs`, `search_jobs`, `authenticate`, `refresh_connection`, `disconnect`, ...). Nothing pretends to do more than its provider permits.
- **Operational sources (no credentials needed):** Remotive, Arbeitnow, RemoteOK (public APIs with attribution) plus **Greenhouse, Lever, Ashby, SmartRecruiters** company job boards — official public ATS posting APIs. Configure which company boards to follow with `GREENHOUSE_BOARDS`, `LEVER_COMPANIES`, `ASHBY_ORGS`, `SMARTRECRUITERS_COMPANIES` (comma-separated tokens). Unconfigured connectors report themselves unconfigured and are skipped — never faked.
- **Connected portals (OAuth 2.0):** LinkedIn connects through its official authorization flow (identity scopes only). Connection status is always honest: LinkedIn shows **“Connected — identity only”** because member OAuth does not grant job-search data. Naukri and Indeed adapters exist as `pending_authorization` — they will activate only when a partner program is available. Portal passwords are never requested or stored; tokens are encrypted at rest (`OAUTH_ENCRYPTION_KEY`), state is HMAC-signed with TTL (CSRF), and revocation clears tokens locally and at the provider.
- **Ingestion pipeline:** connector → normalization → validation → dedup → persistence → expiry → AI matching. Per-source retry/backoff, rate-limit handling and failure isolation (one dead source never sinks a sync run).
- **Cross-source dedup:** deterministic matching (external IDs, canonical URLs, company/title/location, description similarity) with duplicate **confidence** scores; ambiguous merges (confidence < 0.75) are flagged for manual review. Every source observation is preserved in `job_source_listings` with attribution to the canonical job.
- **Sync schedule (Celery beat):** new-job discovery every `SYNC_NEW_JOBS_EVERY_HOURS` (default 6h, idempotent time-bucketed run keys), listing verification every 24h, expiry/staleness sweep daily.
- **Personalized recommendations:** a separate `recommendation-1` engine (distinct from the legacy match score and from ATS compatibility) combining job-specific ATS compatibility, required-skill coverage, experience eligibility, location/work-mode/employment-type fit, freshness and internship alignment — persisted per user/job with reasons, matched/missing skills and warnings. High-compatibility internships raise deduplicated alerts.
- **Frontend:** the Connected Portals page (`/portals`) shows connection status, authorized capabilities, sync state and errors; job details expose the recommendation and ATS breakdown via `GET /jobs/{id}/analysis`.

### Aggregation environment variables

| Variable | Default | Purpose |
|---|---|---|
| `GREENHOUSE_BOARDS` | empty | Comma-separated Greenhouse board tokens to follow |
| `LEVER_COMPANIES` | empty | Comma-separated Lever company handles |
| `ASHBY_ORGS` | empty | Comma-separated Ashby organization handles |
| `SMARTRECRUITERS_COMPANIES` | empty | Comma-separated SmartRecruiters company ids |
| `SYNC_NEW_JOBS_ENABLED` / `SYNC_NEW_JOBS_EVERY_HOURS` | `true` / `6` | Incremental discovery cadence |
| `SYNC_VERIFY_ENABLED` / `SYNC_VERIFY_EVERY_HOURS` | `true` / `24` | Listing verification cadence |
| `SYNC_EXPIRE_DAILY` | `true` | Daily expiry/staleness sweep |
| `SYNC_PER_SOURCE_LIMIT` | `25` | Per-source fetch cap for scheduled syncs |
| `OAUTH_ENCRYPTION_KEY` | derived | Key for encrypting OAuth tokens (required outside development) |
| `LINKEDIN_CLIENT_ID` / `LINKEDIN_CLIENT_SECRET` / `LINKEDIN_REDIRECT_URI` | empty | LinkedIn OAuth app credentials |

Provider approval requirements are documented in-app on `/portals`; no scraping, CAPTCHA/anti-bot bypass, or credential-based login exists anywhere in the codebase.

## Resume Intelligence & ATS Engine (2026 upgrade)

The resume pipeline was rebuilt into an explainable, evidence-based intelligence platform while preserving every existing feature and API contract:

- **Advanced extraction** (`app/services/extraction.py`) — PyMuPDF-first PDF extraction with column-aware reading order (two-column resumes), pdfplumber fallback, python-docx tables, TXT support, and a quality-gated Tesseract OCR fallback for scanned PDFs. Every run records method, page stats, warnings and a 0–1 quality score.
- **Hybrid parsing** (`app/services/resume_parser.py`) — deterministic section splitting + regex contact/date extraction + taxonomy skill scanning, optionally refined by the configured Ollama LLM. Anti-hallucination merge: every LLM value must be traceable to the source text or it is dropped and logged as an issue. Dates are normalized and ambiguous ranges are flagged, never invented.
- **Canonical schema** (`app/schemas/resume_canonical.py`) — every important field carries evidence (source section, source quote, confidence, verified flag). Legacy `parsed_json` keys are preserved for all existing consumers.
- **Skill taxonomy** (`app/data/skill_taxonomy.py`) — 199 canonical skills across 13 categories with 398 aliases; ambiguous abbreviations (`cv`, `gc`, `go`, `r`) require context; one shared normalizer for parsing, ATS, matching, gaps and tailoring.
- **Resume Quality Score** (`app/services/quality_engine.py`) — deterministic, job-independent, weighted (contact 5 / structure 15 / skills 15 / experience 20 / projects 15 / education 10 / impact 10 / formatting 10) with experience-aware redistribution for fresh graduates.
- **Job-specific ATS engine** (`app/services/ats_engine.py`) — parses job descriptions into mandatory vs preferred requirements (`app/services/jd_parser.py`), matches each requirement to resume evidence with statuses (`exact / strong contextual / partial / missing / insufficient evidence`) via the shared matcher (`app/services/requirement_matcher.py`), and scores through the centralized weighted scoring service (`app/services/scoring.py`). Fully deterministic — the same resume + JD always yields the same score.
- **Evidence & recommendations** — every matched requirement returns the supporting resume quote and section; recommendations are prioritized (critical → low), cite evidence, and never suggest claiming a skill the candidate doesn't have.
- **User corrections** — `PATCH /resumes/{id}/extraction` applies audited field corrections (revision history in `resume_revisions`); corrected fields become verified ground truth.
- **Optional third-party parsers** (`app/services/parser_providers.py`) — Affinda / RChilli behind one interface, strictly config-driven, gated behind `RESUME_PARSER_ALLOW_EXTERNAL`; local-only processing remains the default and third-party output passes through the same validation pipeline.
- **New API surface** — `POST /resumes/{id}/reparse`, `GET|PATCH /resumes/{id}/extraction`, `GET|POST /resumes/{id}/quality`, `POST /resumes/{id}/ats/analyze`, `GET /resumes/{id}/ats/{analysis_id}`, `GET /resumes/{id}/ats/history`, `GET /resumes/{id}/recommendations`, `POST /jobs/{id}/requirements/analyze`. Heavy work runs through Celery (`career.reparse_resume`, `career.ats_analyze`, `career.quality_analyze`) with the same inline-fallback contract as existing tasks.
- **New tables** — `resume_extractions`, `resume_quality_analyses`, `ats_analyses`, `resume_recommendations`, `resume_revisions` (additive Alembic migration `a1b2c3d4e5f7`; no existing table altered).
- **Resume Studio** — scores overview (quality vs job ATS, clearly separated), quality breakdown with strengths/weaknesses, ATS dashboard with per-requirement evidence quotes, prioritized recommendations, extraction viewer, and an extracted-field editor with low-confidence highlighting.

### New environment variables

| Variable | Default | Purpose |
|---|---|---|
| `RESUME_OCR_ENABLED` | `true` | Allow the OCR fallback (only fires when the quality gate fails) |
| `RESUME_OCR_MAX_PAGES` | `5` | Resource limit for OCR runs |
| `RESUME_OCR_DPI` | `150` | Rasterization DPI for OCR |
| `RESUME_MIN_CHARS_PER_PAGE` | `120` | Text-density threshold that triggers fallbacks |
| `RESUME_PARSER_PROVIDER` | `local` | `local` \| `affinda` \| `rchilli` |
| `RESUME_PARSER_ALLOW_EXTERNAL` | `false` | Explicit consent gate for third-party parsing |
| `AFFINDA_API_KEY` / `AFFINDA_BASE_URL` | — | Optional Affinda integration |
| `RCHILLI_API_KEY` / `RCHILLI_ACCOUNT_KEY` / `RCHILLI_BASE_URL` | — | Optional RChilli integration |
| `PARSER_TIMEOUT_SECONDS` / `PARSER_MAX_RETRIES` | `45` / `2` | Provider request limits |
| `QUALITY_WEIGHTS_JSON` / `ATS_WEIGHTS_JSON` | built-in | Optional weight overrides (validated; must sum to 100) |
| `UPLOADS_DIR` | `./data/uploads` | Local storage of original uploads (enables reparse) |

### Benchmark

`python scripts/benchmark_parsing.py --n 60` evaluates the deterministic pipeline (LLM off) over a synthetic dataset (PDF single/two-column, DOCX, TXT, fresh graduates, experienced candidates). Latest run: contact/experience/education/date fields F1 = 1.0, skills F1 = 0.92 (contextual evidence included), projects F1 = 0.97, ATS determinism 60/60 identical repeat runs. Details in `backend/benchmark_report.json`.

## Features

- **Resume Upload & Parsing** — PDF/DOCX upload with LLM-powered structured extraction (skills, experience, projects, education) and ATS compatibility scoring
- **Skill Gap Analysis** — Compares your resume against a target role's requirements using a canonical skills taxonomy (63+ skills, 7 role presets)
- **Personalized Recommendations** — Project ideas and learning resources grounded in your specific skill gaps
- **Job Matching** — Deterministic skill-overlap scoring against an ingested job catalog, persisted per user
- **Applications** — Draft → approve → apply → withdraw lifecycle with timestamps
- **Background Tasks** — Celery-powered async analysis/matching/drafting with 202 + poll contract and automatic sync fallback when Redis is down
- **External Job Search** — Live search across Remotive, Arbeitnow, and RemoteOK (free, no API keys) with one-click import
- **Automated Daily Discovery** — Celery beat discovers jobs daily (default 07:00 Asia/Kolkata), normalizes and deduplicates them, evaluates eligibility and ranks matches per user; configurable sources, limits, retries and timezone
- **Job Preferences & Candidate Profile** — Editable preferences (titles, domains, skills, locations, work modes, employment types, experience, salary, exclusions, sources, personal facts) plus deterministic profile extraction from the parsed resume
- **Eligibility & Advanced Matching** — Criteria-based eligibility (`meets` / `does_not_meet` / `unknown` → eligible / needs review / ineligible), weighted suitability score, priority score, classification and explanations; legacy skill-overlap score preserved
- **Legitimate Imports** — Manual paste, bulk JSON, CSV upload and job-alert email text/file imports for platforms without free public APIs (LinkedIn, Naukri, Indeed, Foundit, Wellfound, Cutshort are documented as unsupported; no scraping or anti-bot bypass)
- **Tailored Application Packages** — Tailored resume, cover letter, common application answers with verification, PDF (fpdf2) + DOCX (python-docx) downloads, resume variants with approval status; unknown facts are flagged rather than fabricated
- **Human-Controlled Tracking** — Extended lifecycle (discovered → shortlisted → drafted → needs_review → approved → applied → interview/assessment/offer/rejected/withdrawn/archived), `applied` only from `approved`, tracking fields (recruiter, notes, interview, follow-up, rejection reason), immutable event audit trail
- **Dashboard, Notifications & Reports** — Overview dashboard with top opportunities, pending reviews, deadlines/interviews/follow-ups, daily discovery summary and source issues; in-app notifications; daily and weekly reports plus analytics with Recharts charts and sample-size-aware conversion ratios
- **JWT Authentication** — Secure signup/login with bcrypt password hashing, timing-equalized login, and a signup password policy
- **Security & Privacy** — Per-user rate limits, hardened uploads, safe document paths, account/resume deletion (including vector embeddings), audit trail for every application status change, prompt-injection-resistant LLM framing, security headers, and CI dependency scanning
- **Accessible UI** — Design system with skeletons, empty states, toasts, keyboard focus rings, reduced-motion support, and responsive mobile/desktop layouts

> Full automation-platform architecture, API, schema, source-status and limitation details: [`docs/automation_platform.md`](docs/automation_platform.md).

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | FastAPI, SQLAlchemy (async), Pydantic |
| Database | SQLite (local dev) / PostgreSQL (production) |
| Frontend | Next.js 16, React 19, Tailwind CSS |
| Auth | JWT (python-jose), bcrypt |
| Resume Parsing | PyMuPDF + pdfplumber (PDF), python-docx (DOCX), Tesseract OCR fallback, Ollama (LLM) |
| Agents | LangGraph (analysis + matching graphs), ChromaDB RAG |
| Background Jobs | Celery + Redis (with sync fallback) + beat scheduler |
| External Jobs | Remotive, Arbeitnow, RemoteOK, optional Adzuna (httpx) |
| Documents | fpdf2 (PDF), python-docx (DOCX) |
| Analytics UI | Recharts |
| Scheduling | Celery beat (UTC) + tzdata |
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
| `POST` | `/api/v1/discovery/run` | Yes | Run job discovery now |
| `GET` | `/api/v1/discovery/runs` / `latest` / `runs/{id}` | Yes | Discovery history and per-source runs |
| `GET`/`PUT`/`PATCH` | `/api/v1/preferences` | Yes | Read/replace/patch job preferences |
| `POST` | `/api/v1/preferences/reset` | Yes | Reset preferences to defaults |
| `GET` | `/api/v1/profile` | Yes | Extracted candidate profile |
| `GET` | `/api/v1/sources` | Yes | Source catalog, health, unsupported platforms |
| `PATCH` | `/api/v1/sources/{source}` | Yes | Enable/disable fetchable source |
| `GET` | `/api/v1/sources/{source}/health` | Yes | Source health detail |
| `POST` | `/api/v1/jobs/import` / `import/bulk` / `import/csv` / `import/email` / `import/email/file` | Yes | Legitimate import channels |
| `GET` | `/api/v1/jobs/recommended` / `saved` / `excluded` | Yes | Ranked, saved and excluded jobs |
| `PATCH` | `/api/v1/jobs/{id}/state` | Yes | Save/exclude/restore job |
| `GET` | `/api/v1/jobs/{id}/analysis` | Yes | Match/eligibility/skill-gap/application analysis |
| `POST` | `/api/v1/applications/{id}/prepare` | Yes | Full package: draft, answers, verification, documents |
| `GET` | `/api/v1/applications/{id}/review` | Yes | Human review package |
| `GET`/`PATCH` | `/api/v1/applications/{id}/answers` / `answers/{key}` | Yes | Application answers |
| `GET`/`PATCH` | `/api/v1/applications/{id}/variants` / `variants/{variant_id}` | Yes | Resume variants and approval |
| `GET` | `/api/v1/applications/{id}/documents/{resume|cover_letter|answers}?format=pdf|docx` | Yes | Download generated documents |
| `GET` | `/api/v1/applications/{id}/variants/{variant_id}/download` | Yes | Download variant file |
| `POST` | `/api/v1/applications/{id}/regenerate-documents` | Yes | Regenerate resume PDF/DOCX |
| `GET` | `/api/v1/dashboard/overview` | Yes | Dashboard aggregation |
| `GET`/`PATCH`/`POST` | `/api/v1/notifications` (+ `/unread-count`, `/{id}/read`, `/read-all`) | Yes | In-app notifications |
| `GET`/`POST` | `/api/v1/reports/daily` / `daily/latest` / `daily/generate` / `daily/{ref}` | Yes | Daily reports |
| `GET` | `/api/v1/reports/analytics?days=30` | Yes | Analytics data |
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
| `/dashboard` | Overview: new jobs, excellent/strong matches, pending reviews, deadlines, top opportunities, discovery summary, notifications, source issues + legacy resume/skill-gap stats |
| `/jobs` | Job catalog + matching + external search + discovery run + manual/CSV/email import |
| `/jobs/recommended` | Ranked recommendations with filters, sorting, save/exclude, apply |
| `/jobs/saved` | Saved and excluded jobs |
| `/jobs/[id]` | Job detail, match check, apply |
| `/applications` | Application tracker with lifecycle actions, review package, answers, documents, tracking details and status history |
| `/resume-studio` | Candidate profile, parsed resume preview, tailored packages, variant approval and PDF/DOCX downloads |
| `/preferences` | Job preferences, personal facts, sources and notification switches |
| `/reports` | Weekly reports, daily reports and analytics charts/tables |
| `/settings` | Job sources/health/unsupported platforms, notifications, account deletion |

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
│   ├── tests/                # 188 passing tests (legacy + automation platform)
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

# Automation platform tests (45 new backend tests) cover:
# - Discovery pipeline, idempotency, source adapters/retries/rate limits, preferences
# - Legitimate imports (manual/bulk/CSV/email), dedup, source health/API
# - Eligibility criteria, scoring weights/thresholds, skill gaps, matching API
# - Tailored packages, answers, verification, PDF/DOCX rendering, path safety
# - Lifecycle state machine, approval gate, tracking, events, ownership
# - Dashboard overview, notifications, daily/weekly reports, analytics, scheduler/tasks

# Frontend tests cover (67 total):
# - useTaskPoll state machine (PENDING→SUCCESS, FAILURE, timeout, sync fallback)
# - API client error mapping + auth/Content-Type headers + new endpoint contracts
# - Applications status badges + approve flow (legacy contract preserved)
# - UI primitives (Button loading/type, Badge tone, EmptyState, Field a11y, Toast)
# - Nav (logged-out links, active route, logout, mobile menu) + responsive behavior
# - Dashboard overview, recommended jobs filters/sorting/save/exclude, job discovery/imports
# - Preferences editing/errors/reset, application review/tracking/downloads, resume studio
# - Reports daily/weekly/analytics, settings sources/notifications, error states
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
| `user_job_preferences` | Per-user discovery preferences and personal facts |
| `discovery_runs` | Per-user discovery run ledger (idempotent `run_key`) |
| `job_source_runs` | Per-source fetch telemetry and health |
| `job_eligibilities` | Per-user/job eligibility criteria results |
| `user_job_states` | Per-user saved/excluded job flags |
| `daily_reports` | Per-user daily reports (unique user + date) |
| `notifications` | In-app notifications |
| `resume_variants` | Tailored resume variants with approval status and document paths |
| `application_answers` | Generated/edited application answers and verification |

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
GENERATED_DOCS_DIR=./data/generated  # per-user generated PDF/DOCX root
DAILY_DISCOVERY_ENABLED=true         # daily job discovery beat task
DAILY_DISCOVERY_HOUR=7               # local discovery time (default 07:00 Asia/Kolkata)
DAILY_DISCOVERY_MINUTE=0
DAILY_DISCOVERY_TIMEZONE=Asia/Kolkata
DAILY_DISCOVERY_LIMIT_PER_SOURCE=25
DAILY_REPORT_ENABLED=true            # daily report refresh beat task
DAILY_REPORT_HOUR=21                 # local daily report time
DAILY_REPORT_MINUTE=0
JOB_STALE_AFTER_DAYS=60
SOURCE_MAX_RETRIES=2
SOURCE_RETRY_BACKOFF_SECONDS=0.5
SOURCE_RATE_LIMIT_DELAY_SECONDS=1.0
DISCOVERY_LLM_RERANK=false           # optional LLM explanation during discovery
MATCH_WEIGHT_SKILL=0.30              # suitability weights (normalised if needed)
MATCH_WEIGHT_ROLE=0.20
MATCH_WEIGHT_EXPERIENCE=0.15
MATCH_WEIGHT_EDUCATION=0.10
MATCH_WEIGHT_LOCATION=0.10
MATCH_WEIGHT_EMPLOYMENT=0.10
MATCH_WEIGHT_FRESHNESS=0.05
MATCH_THRESHOLD_EXCELLENT=80
MATCH_THRESHOLD_STRONG=65
MATCH_THRESHOLD_MODERATE=45
MATCH_INELIGIBLE_CAP=20
```

The complete annotated list is in [`backend/.env.example`](backend/.env.example);
never commit a real `.env`.

### Background worker (production / docker compose)

```bash
docker compose up -d redis db ollama
celery -A app.tasks.celery_app worker --loglevel=info --concurrency=2 -B   # -B = embedded beat (daily discovery, daily reports, weekly reports)
# Windows local dev (no prefork support):
celery -A app.tasks.celery_app worker --pool=solo --loglevel=info -B
```

Beat runs in UTC and converts local discovery/report settings to UTC at
startup. Without Redis, request-scoped tasks run synchronously and discovery can
still be triggered from the Jobs page/API.

```bash
# Apply additive automation-platform migration before starting
cd backend && python -m alembic upgrade head
```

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
- Configure `GENERATED_DOCS_DIR` on a persistent volume (per-user generated PDF/DOCX); it is not committed.
- Configure `DAILY_DISCOVERY_*` / `DAILY_REPORT_*` timezone and times as needed; beat uses fixed UTC offsets computed at startup.
- Run the worker with `-B` (embedded beat) or a separate beat process.
- Scrape `GET /metrics` (Prometheus text format) and watch `GET /health`.
- See [`docs/automation_platform.md`](docs/automation_platform.md) for source limitations, matching formulas, document generation and security details.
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

### Phase 6 (Done) — Automated Job-Hunting Platform
- [x] Daily discovery scheduler, source adapters/retries/health, preferences, candidate profile
- [x] Legitimate manual/CSV/email imports and explicit unsupported-platform documentation
- [x] Eligibility evaluation, weighted suitability/priority scoring, classifications and explanations
- [x] Tailored resume/cover-letter/answers generation with verification and PDF/DOCX downloads
- [x] Human approval lifecycle, extended tracking, dashboard overview, notifications, daily reports and analytics
- [x] Frontend sections for Overview, Recommended/Saved Jobs, Resume Studio, Preferences, Reports & Analytics, Settings
- [x] 188 backend tests + 67 frontend tests; lint, type-check and production build clean
- [x] Full platform documentation: [`docs/automation_platform.md`](docs/automation_platform.md)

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
| Backend tests | **188 / 188** (143 legacy incl. 23 security + 45 automation) |
| Frontend tests | **67 / 67** |
| Business API endpoints | **31 legacy + automation endpoints** (+ `/health`, `/metrics`, OpenAPI) |
| Database tables | **19** (10 legacy + 9 automation tables) |
| Frontend routes | 15 user-facing |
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
