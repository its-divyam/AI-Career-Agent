# Phase 4 Plan

**Date:** 2026-10-19 · **Status:** complete (2026-10-31 — all items implemented; see `docs/CHANGELOG.md` Phase 4 entry)  
**Predecessor:** `docs/phase3_plan.md` (complete)

Phase 4 hardens quality and expands intelligence on top of the completed Phase 3 foundation. Items are ordered by value-to-effort; each is small enough to land independently with tests.

---

## 4.1 LLM re-ranking for job matching

**Goal:** Move beyond deterministic skill-overlap scoring with a nuanced re-rank stage.

- `backend/app/services/matches.py`: after computing overlap scores, ask the LLM to re-order the top-N results considering seniority fit, domain proximity, and recency — output must be a permutation of the input job IDs (validated; fallback to deterministic order on any anomaly).
- Keep deterministic score as the source of truth for `match_score`; store re-rank position as `rank` alongside `match_reasons`.
- Env-gated (`LLM_RERANK_ENABLED`, default on when Ollama reachable).
- **Tests:** permutation validation, fallback path, deterministic order when LLM off.

## 4.2 Interview questions from skill gaps

**Goal:** Turn each skill-gap analysis into concrete interview prep.

- `backend/app/agents/skill_agent.py`: `generate_interview_questions(gap_result, role)` — 3–5 questions per missing skill + 2 behavioral, LLM with template fallback (static question per canonical skill).
- New endpoint: `POST /skill-gap/{id}/interview-questions` → persisted on `skill_gap_results.interview_questions_json` (small migration).
- Frontend: question list on the skill-gap detail view (expandable).
- **Tests:** endpoint, ownership, fallback content, persistence round-trip.

## 4.3 Salary & location context on job detail

**Goal:** Richer job views without paid APIs.

- External adapters: extract salary/location hints when present (Remotive `salary_currency`/`salary_min`/`salary_max`, RemoteOK `salary_min`/`salary_max`, Arbeitnow `salary`); store raw fields on `jobs` via new nullable columns.
- Job detail page: salary range + location chips; "no salary data" state for manual ingest.
- **Tests:** adapter parsing fixtures, persistence, API shape.

## 4.4 Frontend test harness

**Goal:** Guard critical flows as `frontend/` keeps growing.

- Add Vitest + React Testing Library (jsdom) with `npm test` script and CI job step.
- First coverage: `useTask` polling states, api client error mapping, applications status-badge rendering.
- Playwright smoke (signup → resume upload → skill-gap) deferred to 4.5 if time allows.
- **Verification:** `npm test` green locally and in CI.

## 4.5 Richer monitoring

**Goal:** Metrics beyond access logs.

- `backend/app/utils/metrics.py`: in-process counters/histograms (requests by route/status, latency buckets) exposed at `GET /metrics` (Prometheus text format, no extra dependency).
- Optional: request ID header (`X-Request-Id`) threaded through access logs.
- **Tests:** counter increments, header presence, output format.

## 4.6 Optional premium job source (Adzuna)

**Goal:** Region-specific listings when credentials exist.

- `job_sources.py`: Adzuna adapter reading `ADZUNA_APP_ID` / `ADZUNA_APP_KEY`; skipped silently when unset.
- Search fan-out includes it only if configured; same normalization + error isolation contract.
- **Tests:** mocked HTTP fixture for parse; skip-without-credentials path.

## 4.7 Deployment groundwork

**Goal:** Ready to host once a server target is chosen.

- Add `deploy` job to `.github/workflows/ci.yml` (guarded by `if: github.ref == 'refs/heads/main'`) that builds/pushes images — placeholder registry until credentials exist.
- Document env-var production checklist (JWT secret, DSNs, OLLAMA_BASE_URL) in README "Deployment" section.
- No live server assumed; job is written but registry-scoped.

## 4.8 Out of scope (deferred)

- Mobile app (React Native)
- Email delivery of weekly reports
- Global rate-limit enforcement on all routes (noted in CHANGELOG; revisit if API is public)

---

## Suggested order & checkpoints

| # | Item | Checkpoint |
|---|------|-----------|
| 1 | 4.1 re-ranking | match tests still green + new tests |
| 2 | 4.2 interview questions | full suite + migration applies |
| 3 | 4.3 salary context | adapter fixture tests |
| 4 | 4.4 frontend tests | `npm test` in CI |
| 5 | 4.5 metrics | `/metrics` smoke test |
| 6 | 4.6 Adzuna | env-gated, suite green without keys |
| 7 | 4.7 deploy groundwork | CI passes on PR |

Every change must be logged in `docs/CHANGELOG.md` as it lands.
