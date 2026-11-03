# Skillgraph — Final Project Report (Week 4)

**Project:** Skillgraph — An AI-Powered Career Assistant  
**Period:** 20 October – 03 November 2026  
**Author:** Divyam Garg and Khilika Garg  
**Institution:** JIMS Engineering Management Technical Campus  
**Status:** Final — 143/143 backend tests, 27/27 frontend tests, lint and build clean

---

## 1. Executive Summary

Week 4 closed the project in two tracks that were run to completion and verified
together:

1. **Security remediation** against every section of `docs/security.md` —
   authorization, secrets, data deletion, prompt injection, rate limiting,
   audit logging, dependency hygiene and infrastructure hardening.
2. **Frontend enhancement** — a design-system and accessibility pass across all
   ten pages, with no feature or API changes.

Phase 4 (LLM re-ranking, interview questions, salary context, frontend test
harness, `/metrics`, Adzuna, deployment groundwork) had already landed before
this week; this report covers the final hardening and polish that make the
project submission-ready.

The system now exposes **31 business endpoints** (plus `/health`, `/metrics` and
the live OpenAPI document), stores **10 tables**, ships **27 frontend tests**
alongside **143 backend tests**, and passes `npm run lint`, `npm test`,
`npm run build`, `pytest`, `pip check`, `pip-audit` (documented exceptions) and
`npm audit --audit-level=high`.

---

## 2. Objectives and Outcomes

| # | Objective | Outcome |
|---|-----------|---------|
| 1 | Close all High and Medium findings from the security audit | ✅ |
| 2 | Implement cheap Low findings (headers, CORS, fail-fast, pinning) | ✅ |
| 3 | Add an immutable approval/apply audit trail | ✅ `application_events` + endpoint |
| 4 | Give users real deletion (account + resume), including vectors | ✅ |
| 5 | Harden uploads and rate-limit expensive endpoints per user | ✅ |
| 6 | Frame all LLM prompts against prompt injection | ✅ all 6 prompts |
| 7 | Dependency scanning in CI with documented exceptions | ✅ `pip-audit` + `npm audit` |
| 8 | UI/UX + accessibility polish without changing features | ✅ all 10 pages |
| 9 | Keep the suite green and the build clean | ✅ 143 + 27 tests |

---

## 3. Security Remediation

### 3.1 Authentication and authorization

- Signup now enforces **8–72 characters** (`min_length`/`max_length`); login keeps
  no policy so existing accounts are unaffected.
- Login is **timing-equalized**: an unknown email is checked against a module-level
  dummy bcrypt hash, so response time does not reveal whether an account exists.
- Every resource query remains filtered by the authenticated `user_id`; the new
  delete/events endpoints re-check ownership and return `404` rather than leaking
  existence.

### 3.2 Data protection and deletion

- `DELETE /auth/account` removes the user's **ChromaDB vectors first**, then the
  database rows (resumes, gap results, matches, applications and their events)
  through ORM cascades.
- `DELETE /resumes/{id}` removes one resume, its gap results and any drafts built
  from it, plus its vectors.
- This closes the “deleted data lingers in the vector store” gap called out in
  `security.md` §4.

### 3.3 Upload hardening

- Streaming upload with a hard **10 MB** cap (the request is aborted mid-stream,
  not buffered first).
- **Magic-byte validation** for PDF/DOCX — a renamed executable is rejected even
  if the extension looks right.
- Stored filenames sanitized.

### 3.4 Rate limiting

- Limiter key is the JWT `sub`, with client IP as fallback, so one user cannot
  exhaust another user's budget behind a shared NAT.
- Auth `10/min`; LLM-backed work `10/min` (`RATE_LIMIT_LLM`); external search
  `20/min` (`RATE_LIMIT_SEARCH`). Decorators cover resume parse, skill-gap,
  matching, drafting, interview questions and external search.

### 3.5 Prompt injection

All six prompts (resume parse, job extraction, re-rank, cover letter, interview
questions, skill recommendations) now wrap untrusted content and explicitly tell
the model it is **data to analyze, not instructions to follow**. Structured
outputs remain type/range validated, and the human approval gate still prevents
any agent output from triggering an application action.

### 3.6 Audit logging

New `application_events` table records every status transition with
`from_status`, `to_status`, `actor` and timestamp. `GET /applications/{id}/events`
exposes it. This satisfies the “who approved, when” requirement in
`security.md` §8.

### 3.7 Secrets and infrastructure

- `ENV` (default `development`) triggers an **import-time failure** if
  `JWT_SECRET_KEY` is still the public default outside development.
- CORS is driven by `ALLOWED_ORIGINS` (no wildcard).
- Backend sets `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`
  and `Permissions-Policy`; the frontend sets CSP and related headers.
- `docker-compose.yml` publishes ports on `127.0.0.1` only; `.env.docker`
  requires `JWT_SECRET_KEY` and sets `ENV=production`.

### 3.8 Dependency hygiene

- Direct dependencies pinned to tested versions; risky transitive packages
  pinned after upgrade (aiohttp, certifi, dnspython, filelock, langgraph-sdk,
  multidict, oauthlib, opentelemetry-*, pillow, pyasn1, urllib3). `pip check`
  clean.
- CI runs `pip-audit` with an explicit ignore list and `npm audit
  --audit-level=high`.
- **Remaining unfixable advisories:** chromadb PYSEC-2026-311/3813/3814/3815,
  ecdsa PYSEC-2026-1325, python-jose PYSEC-2026-4298 — no fixed release exists;
  they are ignored in CI and re-checked when upstream ships.
- Frontend: 0 critical / 0 high; 16 moderate remain in the dev-only
  ESLint/minimatch chain (no non-breaking fix). Next.js upgraded 15.5.28 →
  **16.4.4** to clear the critical/high advisories.

---

## 4. Frontend Enhancement

### 4.1 Design system

- `globals.css` defines brand/focus tokens, selection styling, shimmer/fade/slide
  animations, a visible `:focus-visible` ring, and a `prefers-reduced-motion`
  override.
- Seven primitives under `components/ui/`: `Button`, `Card`, `Badge`,
  `EmptyState`, `Skeleton`, `Toast`, `Field`. `Field` wires labels, hints and
  errors with `aria-describedby`/`role="alert"`; `Toast` is a no-op outside its
  provider so pages stay testable.

### 4.2 Navigation and layout

- Sticky, backdrop-blurred header with active-route `aria-current`, a responsive
  mobile menu (`aria-expanded`/`aria-controls`), and auth state driven by
  `useSyncExternalStore` over a small external store in `lib/auth.ts` — no
  effect-plus-setState cascade.
- Root layout adds a skip-to-content link, a `#main` landmark and the toast
  provider.

### 4.3 Pages

All pages were refactored with the same vocabulary: cards, badges, buttons and
fields; skeleton loading states; explicit empty states; success/error toasts;
responsive card lists on mobile and tables on desktop; labelled controls and
`role="alert"` errors. Features, routes and API calls are unchanged.

### 4.4 Tests and tooling

- Added `ui.test.tsx` (Button, Badge, EmptyState, TextField, Toast) and
  `nav.test.tsx` (logged-out, active route, logout, mobile menu).
- Frontend total: **27/27**. `npm run lint` clean; `npm run build` clean across
  11 routes.
- Next 16 removed `next lint`; added `eslint.config.mjs` and switched the script
  to `eslint .`.

---

## 5. Final Verification

| Metric | Value |
|--------|-------|
| Backend tests | **143 / 143** |
| Security tests | 23 (`test_security.py`) |
| Frontend tests | **27 / 27** |
| API endpoints | **31** business + `/health`, `/metrics`, `/docs/openapi.json` |
| Database tables | **10** (added `application_events`) |
| Alembic revisions | 5 (baseline, reports, interview, salary, events) |
| Frontend routes | 10 user-facing (11 incl. not-found) |
| `npm run lint` | clean |
| `npm run build` | clean (Next.js 16.4.4, 11 routes) |
| `pip check` | clean |
| `pip-audit` | 6 documented, unfixable advisories |
| `npm audit --audit-level=high` | passes (0 critical / 0 high) |
| Per-user isolation | enforced on every resource query |
| Human approval gate | no path to `applied` without `approved` |

---

## 6. Challenges and Solutions

**Challenge 1 — Rate-limit keys behind NAT.** IP-only limits punish shared
networks. *Solution:* key on the JWT `sub` when authenticated, IP only as a
fallback.

**Challenge 2 — Deleting vectors safely.** Deleting DB rows first orphans
embeddings. *Solution:* resolve and delete ChromaDB vectors before the rows, then
let ORM cascades clean up dependent records.

**Challenge 3 — Login timing leaks.** Checking only real users made unknown
emails measurably faster. *Solution:* verify a dummy bcrypt hash for unknown
emails.

**Challenge 4 — React 19.2 lint rule.** `react-hooks/set-state-in-effect` flagged
data-fetch effects. *Solution:* fetch in an async IIFE so state updates happen
after `await`, with no synchronous `setState` in the effect body.

**Challenge 5 — Next 16 migration.** `next lint` was removed and the audit
required a major upgrade. *Solution:* upgrade to 16.4.4, add a flat ESLint config,
and re-run the full frontend suite and build.

---

## 7. Remaining Work

- Commit the Phase 4 + security + frontend work (currently uncommitted).
- Build the `agent_runs` table proposed in `security.md` §8 (agent failures are
  log-only summaries today).
- Re-check the ignored dependency advisories when upstream fixes ship.
- At deploy time, extend the frontend CSP `connect-src` with the API origin and
  add reverse-proxy rate limiting.
- Deployment remains gated on a server/registry; CI already builds both images.

---

## 8. Conclusion

Week 4 turned a feature-complete agentic system into one with an explicit,
tested security posture and a coherent, accessible interface. The most important
properties are now enforced in code and covered by tests: per-user rate limits,
real data deletion including vectors, an immutable approval/apply audit trail,
injection-resistant prompt framing, fail-fast production secrets, and a green
143-test backend plus 27-test frontend suite with a clean lint and production
build.

*Report generated for academic review.*
