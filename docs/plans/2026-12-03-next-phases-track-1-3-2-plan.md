# DataSpeakAI — Next Phases Execution Plan (Track 1 → Track 3 → Track 2)

**Document date:** 2026-12-03  
**Baseline revision:** `bec891a` (PR #34 merged on `main`; Alembic head `022_structured_conversation_context`)  
**Parent roadmap:** [Next Release Implementation Pathway](../next_release_implementation_pathway.md)  
**Execution order:** **Track 1 → Track 3 → Track 2**  
**Target:** Harden active development & QA first, polish product depth & docs second, then ship $0-ready containers, durable S3/R2 storage, and production cutover when ready to host.

---

## 1. Where We Stand (PRs #21–#34 Scorecard)

All product capabilities across **NR1**, **NR2 (NR-4)**, and **NR3 (NR-5)** have been merged. What remains open in [next_release_implementation_pathway.md](../next_release_implementation_pathway.md) is the operational/release-readiness layer (`NR-3.2-A`, `NR-3.2-B`, `NR-3.1-A`, and `QA-NR2-20261019-EVIDENCE`), plus Insights Planner V2 default cutover and live QA on the newest PRs (#31 and #34).

| Release / Phase | Status | Shipped in Recent PRs | Remaining Gap |
|---|---|---|---|
| **NR-0** — Foundation & Migrations | **Done** | Linear Alembic chain `001`–`022`, isolated test fixtures | — |
| **NR-1** — Security & Query Safety | **Done** | Platform/tenant RBAC, private chats, widget isolation, SSRF factory, `execute_safe_sql` | — |
| **NR-2** — Trustworthy Results | **Local Done / Prod Gate Open** | Metrics, leakage-free AutoML, grounding, generation manager, single-pass SSE | `QA-NR2-20261019-EVIDENCE` (requires `NR-3.1-A` shared storage + Celery) |
| **NR-3** — Operable Release | **1 of 4 Sprints Done** | **PR #29**: `NR-3.1-B` (atomic quota reservations, Redis stream leases, reconciled usage ledger) | **`NR-3.2-A`** (Track 1), **`NR-3.2-B`** (Track 3 & Track 2), **`NR-3.1-A`** (Track 2) |
| **NR-4** (NR2) — Analyst Experience | **5 / 5 Done** | `NR-4.1-A` Glossary, **PR #22** `NR-4.1-B` Evidence, **PR #23** `NR-4.2-A` Saved Analyses, **PR #24** `NR-4.2-B` Feedback/Evals, **PR #34** `NR-4.1-C` Structured Follow-ups | Live manual QA pass on PR #34 (Track 1) |
| **NR-5** (NR3) — Automation & Enterprise | **5 / 5 Done** | **PR #25** `NR-5.1-A` Alerts, **PR #26/#28** `NR-5.1-B` Governed Joins, **PR #27** `NR-5.1-C` Drift Monitoring, **PR #29** `NR-5.2-A` OIDC/SCIM/Audit, **PR #31** `NR-5.2-B` Stripe Billing & Budgets, **PR #32/#33** QA fixes | Live manual QA pass on PR #31 (Track 1) |

---

## 2. Execution Flow

```mermaid
flowchart LR
    T1["Track 1: Dev Hardening, CI Gate & PR #31/#34 QA (NR-3.2-A)"] --> T3["Track 3: Product Polish, Insights V2 & Docs Sync (NR-3.2-B)"]
    T3 --> T2["Track 2: $0 Containers, S3/R2 Storage & Prod Cutover (NR-3.1-A + QA-NR2)"]
    T2 --> RC["Release Candidate Sign-off (NR1 + NR2 + NR3)"]
```

**Why this order:**
- **Track 1 first** closes a critical blind spot: `.github/workflows/ci-cd.yml` currently runs `pytest tests` inside `./backend`, executing only 8 smoke tests and skipping all 77 regression/feature suites in root `tests/`. Turning the full safety net on before further feature polish prevents silent regressions.
- **Track 3 second** finishes high-leverage product & documentation work (Insights Planner V2 cutover, live-wiring audit of any mocked/partial UI surfaces, and `AGENTS.md`/`todo.md` reconciliation) while staying fast in local dev.
- **Track 2 third** introduces Docker/Compose, durable S3/R2 object storage, multi-worker Celery verification, and the $0 cloud hosting stack when ready to deploy publicly.

---

## 3. Track 1 — Dev Hardening, CI Gate & PR #31/#34 QA

**Pathway Mapping:** [`NR-3.2-A`](../next_release_implementation_pathway.md#nr-32-a) (CI, type checks, and frontend delivery) + Post-PR #31/#34 QA  
**Goal:** Make CI enforce the real test suite, type safety, dependency reproducibility, and bundle discipline, and close live QA coverage on PR #31 (Billing) and PR #34 (Structured Follow-ups).

| Task ID | Scope & Action | Target Files | Acceptance Criteria |
|---|---|---|---|
| **T1-01** | Fix CI `backend-ci` job to run the full root `tests/` suite (~77 files) alongside `backend/tests/` and add an `alembic heads` single-head assertion. | `.github/workflows/ci-cd.yml`, `backend/pytest.ini` | CI runs and passes both `backend/tests` and root `tests/`; `alembic heads` reports exactly 1 head. |
| **T1-02** | Re-enable frontend TypeScript checking (`tsc --noEmit`) in CI and fix any type errors; tighten backend `ruff` checks beyond syntax-only rules. | `.github/workflows/ci-cd.yml`, `package.json`, `tsconfig.json` (or `pyrightconfig.json`) | `tsc --noEmit` and `ruff check` run in CI and exit `0`. |
| **T1-03** | Pin/lock direct and transitive Python dependencies for Python 3.11 reproducibility (`NR-3.2-A-T03`). | `backend/requirements.txt`, `backend/requirements.lock` (optional lockfile) | Clean `pip install -r` produces deterministic versions on Python 3.11. |
| **T1-04** | Fail-close `SECRET_KEY` in `backend/main.py` when `ENVIRONMENT=production` (matching `WIDGET_HMAC_SECRET` enforcement). | `backend/main.py`, `tests/` | Starting app in `ENVIRONMENT=production` without `SECRET_KEY` raises `RuntimeError`. |
| **T1-05** | Lazy-load the remaining 16 eagerly imported pages in `src/app/routes.ts` and measure main JS bundle reduction against the 1.66 MB audit baseline (`NR-3.2-A-T06`). | `src/app/routes.ts` | Feature routes load on demand; `npm run build` chunk sizes recorded in changelog/session log. |
| **T1-06** | Add disposable PostgreSQL, MySQL/MariaDB, and Redis service containers in CI for opt-in/integration tests (`NR-3.2-A-T04`). | `.github/workflows/ci-cd.yml` | Integration tests (`RUN_LIVE_DATABASE_TESTS=1`) run against real services in CI. |
| **T1-07** | Extend `docs/testing/2026-12-02-recent-features-manual-test-plan.md` to cover PR #31 (Billing & Budgets) and PR #34 (Structured Conversational Follow-ups), execute live browser/API QA, and fix any UI/API contract gaps (mirroring PR #33). | `docs/testing/2026-12-02-recent-features-manual-test-plan.md`, affected UI/API files | All new PR #31 and PR #34 test cases pass with live backend + frontend. |

**Verification Commands (Track 1):**
```powershell
cmd.exe /c "npm test"
cmd.exe /c "npx tsc --noEmit"
cmd.exe /c "npm run build"
cmd.exe /c "npm run build:widget"
python -m pytest tests -q
python -m pytest backend/tests -q
```

---

## 4. Track 3 — Product Polish, Insights V2 Cutover & Documentation Reconciliation

**Pathway Mapping:** [`NR-3.2-B`](../next_release_implementation_pathway.md#nr-32-b) (Documentation & evidence reconciliation) + Product Depth (`NR-3.2-A-T07`, Insights V2 F8)  
**Goal:** Promote Insights Planner V2 to default, eliminate remaining mock/partial dashboard surfaces, and align all engineering documentation with the actual codebase.

| Task ID | Scope & Action | Target Files | Acceptance Criteria |
|---|---|---|---|
| **T3-01** | Complete Phase F8 10-family parity review (`docs/insights/PLANNER_V2.md`, `docs/insights/KNOWN_ISSUES.md`) and promote `INSIGHTS_PLANNER` default from `legacy` to `v2` (retaining `legacy` as an explicit rollback flag). | `backend/services/insights/`, `backend/services/db_pipeline_service.py`, `docs/insights/PLANNER_V2.md`, `docs/insights/KNOWN_ISSUES.md` | Parity suite passes across all 10 families; default `INSIGHTS_PLANNER=v2` passes regression suites. |
| **T3-02** | Audit `DashboardOverview.tsx`, `LogsPage.tsx`, `SettingsPage.tsx`, `AdminPanel.tsx`, and `AIInsightsPage.tsx` for any remaining mocked/static data; wire to live endpoints and standardize Sonner/loading/error UX (`NR-3.2-A-T07`). | `src/app/pages/dashboard/*.tsx`, `src/app/pages/admin/AdminPanel.tsx`, corresponding routers | No undocumented mock data on live dashboard/admin surfaces; consistent loading/error states. |
| **T3-03** | Reconcile documentation drift in `AGENTS.md`, `todo.md`, `README.md`, and `docs/database/Database_ERD.md` with actual code truth (full ORM model list, 22 Alembic migrations, current routes, live vs deprecated pages) (`NR-3.2-B-T01`, `NR-3.2-B-T02`). | `AGENTS.md`, `todo.md`, `README.md`, `docs/database/Database_ERD.md` | Docs accurately reflect `022` head, current routers, and frontend pages without stale counts. |
| **T3-04** | Compile the `I-01`–`I-18` acceptance evidence matrix linking every issue ID in [next_release_implementation_pathway.md](../next_release_implementation_pathway.md#issues) to passing automated tests (`NR-3.2-B-T04`). | `docs/reports/` (release evidence report) | Every `I-01`–`I-18` item links to reproducible test commands and passing output. |
| **T3-05** | Publish upgrade order, required environment variables/secrets, breaking changes, and rollback rules (`NR-3.2-B-T03`). | `docs/setup/`, `CHANGELOG.md`, `.env.example` | Clean upgrade guide covers `alembic upgrade`, required prod secrets, and feature flags. |

**Verification Commands (Track 3):**
```powershell
python -m pytest tests/test_insights_planner_v2.py tests/test_insights_generic_fixtures.py -q
cmd.exe /c "npm test"
cmd.exe /c "npm run build"
trail.cmd build --check
trail.cmd check
```

---

## 5. Track 2 — $0-Ready Containers, Durable S3/R2 Storage & Production Cutover

**Pathway Mapping:** [`NR-3.1-A`](../next_release_implementation_pathway.md#nr-31-a) (Deployment, durable storage, recovery) + `QA-NR2-20261019-EVIDENCE` + [`NR-3.2-B`](../next_release_implementation_pathway.md#nr-32-b) RC Sign-off  
**Goal:** Eliminate ephemeral disk and single-process constraints, close `QA-NR2-20261019-EVIDENCE`, and provide a $0-cost production-ready deployment topology.

### $0 Production Topology Rationale
`render.yaml` currently targets Render's free web tier (512 MB RAM, ephemeral disk). Loading PyTorch + `sentence-transformers` (`all-MiniLM-L6-v2`) + `faiss-cpu` + `pandas`/`scikit-learn`/`xgboost` exceeds 512 MB and causes OOM crashes, while ephemeral disks lose uploaded documents and local FAISS indexes on restart.

**Recommended $0 Stack:**
- **Frontend:** Vercel (free static/SPA hosting via `vercel.json`)
- **Application DB:** Neon PostgreSQL (free tier)
- **Broker / Rate-limit State:** Upstash Redis (free tier)
- **Durable Object Storage:** Cloudflare R2 (10 GB free S3-compatible storage, $0 egress); **MinIO** for identical local S3 testing
- **Backend + Worker Compute:** Hugging Face Docker Spaces (16 GB RAM, 2 vCPU for $0) — or optional Gemini embedding API offload if targeting 512 MB hosts

| Task ID | Scope & Action | Target Files | Acceptance Criteria |
|---|---|---|---|
| **T2-01** | Add `StorageAdapter` protocol and `S3StorageAdapter` alongside `LocalStorageAdapter` (`STORAGE_BACKEND=local\|s3`, supporting MinIO locally and Cloudflare R2 / AWS S3 in cloud) for uploaded originals and immutable FAISS/BM25 index generations (`NR-3.1-A-T03`). | `backend/services/storage.py`, `backend/search/generation_manager.py`, `backend/routers/documents.py` | Uploads, reindexing, and retrieval work identically across `local` and `s3` (MinIO) backends. |
| **T2-02** | Add `Dockerfile` and `docker-compose.yml` running stateless FastAPI API, PostgreSQL, Redis, Celery worker, and MinIO (`NR-3.1-A-T01`, `NR-3.1-A-T02`). | `Dockerfile`, `docker-compose.yml`, `.dockerignore` | `docker compose up` starts the full stack cleanly from a fresh checkout. |
| **T2-03** | Add `/health/live` and `/health/ready` endpoints checking DB connectivity, Alembic head (`LAYOUT_CURRENT`), Redis, and storage readiness while respecting the ~10s `SentenceTransformer` warm-up window (`NR-3.1-A-T05`). | `backend/main.py`, `tests/` | `/health/live` responds immediately; `/health/ready` returns `503` until dependencies + embeddings are ready, then `200`. |
| **T2-04** | Exercise multi-worker Celery ingestion, worker restart/replacement, and index rebuild/recovery against shared MinIO + Postgres + Redis to close `QA-NR2-20261019-EVIDENCE` (`NR-3.1-A-T04`, `NR-3.1-A-T06`). | `backend/celery_app.py`, `backend/ingestion/`, `tests/` | Replacing a worker mid-queue or restarting the API preserves all documents and searchable indexes. |
| **T2-05** | Add $0 cloud deployment manifests/configs and operator `.env.example` updates (`NR-3.1-A-T08`). | `.env.example`, `render.yaml` (updated or superseded), `docs/setup/` | Deployment docs match the verified container + R2 + Neon + Upstash topology. |
| **T2-06** | Rehearse backup, restore, Alembic upgrade, and rollback on the containerized stack and publish the operator runbook (`NR-3.1-A-T07`, `NR-3.2-B-T05`). | `docs/setup/` or `docs/reports/` | Verified backup/restore timings and rollback procedure documented. |
| **T2-07** | Record final Release Candidate sign-off closing NR1, NR2, and NR3 release gates (`NR-3.2-B-T06`). | `todo.md`, `CHANGELOG.md`, `docs/reports/` | All release gates (`NR1`, `NR2`, `NR3`) have linked passing evidence. |

**Verification Commands (Track 2):**
```powershell
docker compose up -d --build
python backend/scripts/schema_preflight.py
python -m pytest tests/test_nr2_2_b_ingestion_lifecycle.py tests/test_usage_ledger_quotas.py -q
trail.cmd check
```

---

## 6. Pathway Crosswalk

| Plan Task | Pathway Section | Issue / Gate |
|---|---|---|
| `T1-01` – `T1-06` | [NR-3.2-A](../next_release_implementation_pathway.md#nr-32-a) | `I-18` (CI, types, pinned deps, lazy routes, live DB CI) |
| `T1-07` | [Verification & QA](../next_release_implementation_pathway.md#verification) | PR #31 (`NR-5.2-B`) & PR #34 (`NR-4.1-C`) live QA parity |
| `T3-01` – `T3-02` | [NR-3.2-A-T07](../next_release_implementation_pathway.md#nr-32-a) & [NR-2.1](../next_release_implementation_pathway.md#nr-21-a) | Insights V2 cutover & live UI completeness |
| `T3-03` – `T3-05` | [NR-3.2-B](../next_release_implementation_pathway.md#nr-32-b) | `I-18` documentation drift & upgrade guide |
| `T2-01` – `T2-06` | [NR-3.1-A](../next_release_implementation_pathway.md#nr-31-a) & [NR-2 Gate](../next_release_implementation_pathway.md#phase-nr2) | `I-17` durability, $0 S3/R2 + containers, `QA-NR2-20261019-EVIDENCE` |
| `T2-07` | [NR-3.2-B-T06](../next_release_implementation_pathway.md#nr-32-b) | Final Release Candidate sign-off (`NR1`/`NR2`/`NR3`) |

---

## 7. Agent Handoff Protocol

1. **Before starting any task:** Run `trail ask "<topic>" --source` to check relevant code spans and `.trail/learnings/`.
2. **While executing:** Claim the active task (`T1-*`, `T3-*`, or `T2-*`) in `todo.md`, keep edits scoped to owned files, and run the track's verification commands.
3. **Before committing or opening a PR:** Run `trail check`, update `todo.md` (archive completed tasks) and `CHANGELOG.md` (`[Unreleased]`), and record any non-obvious findings with `trail note`.
