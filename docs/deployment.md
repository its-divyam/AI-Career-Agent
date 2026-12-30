# Deployment Strategy

## 1. Environments

- **Local dev:** Docker Compose running FastAPI, Next.js, Postgres, Redis, Chroma, and Ollama — fully self-contained, no external API costs while iterating.
- **Staging:** Same containers deployed to a low-cost cloud environment (e.g. a single VPS or a free-tier platform) with hosted Postgres and a hosted LLM API swapped in for realistic quality testing.
- **Production:** Scaled version of staging with managed services where it matters (managed Postgres, managed Redis) and monitoring in place.

## 2. Containerization

- Separate Dockerfiles for the FastAPI backend, the Next.js frontend, and Celery workers.
- `docker-compose.yml` for local dev wiring together: `api`, `web`, `worker`, `redis`, `postgres`, `chroma`, `ollama`.
- Keep the LLM provider swappable via environment variable (`LLM_PROVIDER=ollama|hosted`) so the same codebase runs cheaply in dev and at higher quality in production without code changes.

## 3. CI/CD

- GitHub Actions pipeline (`.github/workflows/ci.yml`):
  1. Backend: install pinned `requirements.txt`, run `pytest tests/ -v`, then
     `pip-audit` (documented ignores only for advisories with no fixed release).
  2. Frontend: `npm ci`, `npm audit --audit-level=high`, `npm test`, `npm run build`.
  3. On push to `main` after both jobs: build the API and web Docker images,
     tagged with the commit SHA (registry push steps are present but commented
     out until a registry exists).
- Lint/type-check runs inside `next build` (TypeScript) and `npm run lint`
  (ESLint flat config). Add backend `ruff`/`mypy` as a future gate.
- Run the golden-set LLM evaluation as a separate, less frequent workflow (nightly or on prompt/model changes) since it costs real API calls and takes longer.

## 4. Infrastructure options (pick based on budget/scale)

| Component | Low-cost option | Scaled option |
|---|---|---|
| API hosting | Single VPS (Railway, Render, Fly.io) | Container orchestration (ECS/Kubernetes) |
| Postgres | Managed free/low tier (Supabase, Neon) | Managed Postgres with read replicas |
| Redis | Managed free tier (Upstash) | Managed Redis cluster |
| Vector store | Self-hosted Chroma on the same VPS | Managed Qdrant Cloud |
| LLM | Ollama on a GPU-enabled instance, or hosted API pay-per-use | Hosted API with provisioned throughput |
| Background jobs | Celery worker container alongside API | Autoscaled worker pool |

Start in the left column — this project doesn't need Kubernetes on day one, and over-engineering infra early slows down actually shipping the product.

## 5. Scheduled jobs

- Celery Beat schedules the weekly progress-report generation and periodic job-source polling/caching.
- Keep scheduled job failures alerting (even just a log-based alert in early stages) since a silently-failing weekly report defeats its purpose.

## 6. Monitoring & observability

- Application logs: structured JSON logs from FastAPI and Celery, shipped to a log aggregator (even a simple hosted option like Better Stack/Papertrail is enough at this scale).
- Track LLM call latency and cost per endpoint — this is your main operating cost and the thing most likely to surprise you as usage grows.
- Basic uptime monitoring on the API and frontend.
- Track the golden-set evaluation pass rate over time (see `testing.md`) as a quality-regression signal in production, not just in CI.

## 7. Rollout approach

- Ship Phase 1 (linear pipeline) to a small set of real users first — friends, classmates — before building the full agentic version. Real usage will surface resume-parsing edge cases and prompt issues faster than synthetic testing will.
- Feature-flag the agentic upgrade (Phase 2) so you can roll it out gradually and fall back to the simpler pipeline if something breaks.

## 8. Cost management

- Set hard per-user rate limits (see `security.md`) before any public rollout — an uncapped LLM-calling endpoint is the single most common way a side project generates an unexpectedly large bill.
- Default to the local/Ollama path for development and low-stakes extraction tasks; reserve hosted-API calls for generation-quality-sensitive steps (cover letters, final ranking).

## 9. Security configuration checklist (implemented)

Set these before exposing the API:

| Variable | Default | What it does |
|---|---|---|
| `ENV` | `development` | Any value other than `development` makes the app **fail fast at import** if `JWT_SECRET_KEY` is still the public default. |
| `JWT_SECRET_KEY` | public default | Signing key for bearer tokens. Must be a long random value in staging/production. |
| `ALLOWED_ORIGINS` | `http://localhost:3000` | Comma-separated CORS allow-list. Add the real frontend origin(s); no wildcard with credentials. |
| `RATE_LIMIT_ENABLED` | `true` | Master switch for slowapi. Keep `true` in any shared environment. |
| `RATE_LIMIT_AUTH` | `10/minute` | Signup/login, keyed per IP. |
| `RATE_LIMIT_LLM` | `10/minute` | Resume parse, skill-gap, matching, drafting, interview questions — keyed per user (`sub`), IP fallback. |
| `RATE_LIMIT_SEARCH` | `20/minute` | External job-source fan-out — keyed per user, IP fallback. |

Additional implemented protections (see `docs/security.md` §10 for the mapping):

- Uploads: 10 MB cap enforced while streaming, magic-byte validation, filename
  sanitization.
- Account/resume deletion: vectors removed from ChromaDB before DB rows; ORM
  cascades remove gap results, matches and application drafts.
- Audit trail: `application_events` records every status transition with actor.
- Prompt injection: every LLM prompt frames untrusted content (job descriptions,
  resumes) as data, never instructions; agent output cannot trigger a system
  action without the human approval gate.
- Dependency hygiene: direct and risky transitive versions pinned; `pip-audit`
  and `npm audit --audit-level=high` in CI; remaining advisories are documented
  as unfixable upstream (chromadb ×4, ecdsa, python-jose) with an explicit
  ignore list so they are re-checked when a fix ships.
- Docker Compose binds published ports to `127.0.0.1`; `backend/.env.docker`
  requires `JWT_SECRET_KEY` via `${JWT_SECRET_KEY:?...}` and sets
  `ENV=production`.

## 10. Automation platform operations (Phases 1–6)

- **Migration:** run `alembic upgrade head` before starting the updated API
  (`c3d4e5f6a7b8_add_automation_platform_tables.py` is additive).
- **Scheduler:** Celery beat runs in UTC. `daily-job-discovery` (default 07:00
  `Asia/Kolkata` → 01:30 UTC), `daily-job-reports` (default 21:00 local →
  15:30 UTC) and legacy Monday 08:00 UTC weekly reports are registered from
  `DAILY_DISCOVERY_*` / `DAILY_REPORT_*`; disable via the `*_ENABLED` flags.
  Local times are converted to fixed UTC offsets at startup (restart after DST
  changes or use UTC).
- **Persistence:** mount `GENERATED_DOCS_DIR` (default `./data/generated`) and
  `CHROMA_PERSIST_DIR` on persistent storage; generated PDF/DOCX files are
  per-user and never committed.
- **Sources:** free sources need no keys; Adzuna is skipped unless
  `ADZUNA_APP_ID`/`ADZUNA_APP_KEY` are set. Provider credentials remain
  backend-only and are never returned to the frontend. Unsupported platforms
  (LinkedIn/Naukri/Indeed/Foundit/Wellfound/Cutshort) are imported via
  manual/CSV/email channels.
- **LLM optional:** all discovery, eligibility, scoring, reports, answers,
  verification and document generation work without an LLM; configure
  `LLM_BASE_URL`/`LLM_MODEL` for enhanced tailoring. `DISCOVERY_LLM_RERANK` is
  off by default.
- **Environment reference:** [`backend/.env.example`](../backend/.env.example)
  and [`backend/.env.docker`](../backend/.env.docker); full details in
  [`automation_platform.md`](automation_platform.md).
