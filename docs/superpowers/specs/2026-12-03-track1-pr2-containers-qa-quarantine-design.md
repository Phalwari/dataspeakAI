# Track 1 — PR 2 Design Specification: Live CI Service Containers, Quarantined Test Remediation & PR #31/#34 QA

**Date:** 2026-12-03  
**Baseline revision:** `5001383` (PR #35 / Track 1 PR 1 merged on `main`; Alembic head `022_structured_conversation_context`)  
**Parent plan:** [Next Phases Execution Plan (Track 1 → Track 3 → Track 2)](../../plans/2026-12-03-next-phases-track-1-3-2-plan.md)  
**Pathway reference:** [Next Release Implementation Pathway — Sprint NR-3.2-A](../../next_release_implementation_pathway.md#nr-32-a)  
**Scope:** Tasks `T1-06`, `T1-07`, and remediation of the 11 quarantined test files (40 failures) from PR 1.

---

## 1. Intent & Why

Track 1 PR 1 (`5001383`) turned on the root `tests/` suite in CI, added `tsc --noEmit`, pinned Python dependencies, fail-closed `SECRET_KEY` in production, and lazy-loaded dashboard/admin routes. However, three gaps remain before Track 1 is complete:

1. **No live service containers in CI (`T1-06`):** `RUN_LIVE_DATABASE_TESTS=1` is never exercised in CI, and existing live DB tests hardcode external public hosts (`hh-pgsql-public.ebi.ac.uk`, `ensembldb.ensembl.org`), which are flaky and inappropriate for PR gates. Redis-backed features (rate limiter, leases) also lack a live Redis CI check.
2. **Quarantined test debt (PR 1 carry-over):** 11 pre-existing failing test files (40 failures) still run in an advisory `continue-on-error: true` step in `.github/workflows/ci-cd.yml`, masking real regressions (e.g., `014_saved_analyses` migration failure, logging/resilience drift) alongside stale tests pointing at retired `phase1_5*` endpoints.
3. **Unverified PR #31 & PR #34 live QA (`T1-07`):** [2026-12-02-recent-features-manual-test-plan.md](../../testing/2026-12-02-recent-features-manual-test-plan.md) stops at PR #30 and explicitly marks PR #31 (Stripe Billing & Budgets) out of scope, and predates PR #34 (Structured Conversational Follow-ups).

Closing all three in **Track 1 — PR 2** gives the repository a 100% blocking, deterministic CI gate (unit, regression, migration, and live PostgreSQL/MySQL/Redis integration) and verified end-to-end parity on the newest user-facing features before Track 3 begins.

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
- Add disposable `postgres:16`, `mysql:8.0`, and `redis:7` service containers in `.github/workflows/ci-cd.yml` with healthchecks, `ALLOW_PRIVATE_DB_HOSTS=true`, and `RUN_LIVE_DATABASE_TESTS=1` (`T1-06`).
- Parameterize `tests/test_databases_api_e2e.py` and `tests/test_databases_connection_and_preview.py` via environment variables (`TEST_PG_*`, `TEST_MYSQL_*`) so CI tests local containers deterministically while preserving defaults for manual runs (`T1-06`).
- Add a live Redis integration test gated by `RUN_LIVE_DATABASE_TESTS=1` exercising `widget_rate_limiter` / Redis connectivity (`T1-06`).
- Remediate all 40 failures across the 11 quarantined test files and remove the `continue-on-error: true` advisory step from `.github/workflows/ci-cd.yml`.
- Extend [2026-12-02-recent-features-manual-test-plan.md](../../testing/2026-12-02-recent-features-manual-test-plan.md) with PR #31 (Billing & Budgets) and PR #34 (Structured Follow-ups) test cases, execute live API + browser QA, and fix any discovered UI/API contract gaps (`T1-07`).

### Non-Goals
- Re-mounting retired `phase1_5*` HTTP route aliases in `backend/main.py` just to satisfy stale test URLs.
- Dockerizing the app itself or adding S3/R2 storage (`Track 2`).
- Insights Planner V2 default cutover or `AGENTS.md`/`todo.md` full reconciliation (`Track 3`).

### Anti-Goals
- Deleting failing tests blindly or weakening assertions (e.g., stripping security/isolation checks) to clear the quarantine.
- Relying on external internet databases in CI PR gates.
- Making the `RUN_LIVE_DATABASE_TESTS=1` job advisory (`continue-on-error: true`).

---

## 3. Approaches Considered & Selected

| Approach | Summary | Decision |
|---|---|---|
| **Approach 1: Clean-Break Remediation + Blocking CI Containers (Selected)** | Add Postgres/MySQL/Redis service containers as a blocking CI job/step with env-parameterized live DB & Redis tests; fix real regressions in quarantined tests (`014` migration, resilience, streaming, `JoinGovernanceError`), re-target `phase1_5*` tests to current live endpoints/services (or retire tests for genuinely removed routes), and remove the quarantine step; extend and run live QA for PR #31 & PR #34. | **Selected** — delivers a single blocking CI safety net without reviving retired production routes. |
| **Approach 2: Compatibility Shims + On-Demand Integration CI** | Re-mount deprecated route aliases in `backend/main.py` for `phase1_5*` tests and put service containers in a `workflow_dispatch`/nightly workflow. | **Rejected** — re-exposes retired endpoints in production and skips live DB/Redis verification on PRs. |

---

## 4. Component Design

### 4.1 `T1-06` — CI Service Containers & Live Integration Tests
- **Files:** `.github/workflows/ci-cd.yml`, `tests/test_databases_api_e2e.py`, `tests/test_databases_connection_and_preview.py`, plus a new or extended Redis integration test in `tests/`.
- **CI Workflow (`.github/workflows/ci-cd.yml`):**
  - Add a blocking `integration-ci` job (or dedicated steps in `backend-ci` with `services:`) running `postgres:16`, `mysql:8.0`, and `redis:7` with Docker healthchecks (`pg_isready`, `mysqladmin ping`, `redis-cli ping`).
  - Pass `RUN_LIVE_DATABASE_TESTS=1`, `ALLOW_PRIVATE_DB_HOSTS=true`, `REDIS_URL=redis://localhost:6379/0`, and `TEST_PG_*` / `TEST_MYSQL_*` environment variables.
  - Seed a small fixture table in Postgres (`rna` or equivalent) and MySQL (`analysis` or equivalent) before running pytest, OR have the tests create/clean up their own test table when `TEST_PG_HOST` / `TEST_MYSQL_HOST` points to a writable local container. *(Builder choice: self-contained fixture creation/cleanup inside a dedicated CI-safe helper or SQL init step is preferred so tests are idempotent).*
- **Test Parameterization:**
  - In `tests/test_databases_api_e2e.py` and `tests/test_databases_connection_and_preview.py`, read `TEST_PG_HOST`, `TEST_PG_PORT`, `TEST_PG_DB`, `TEST_PG_USER`, `TEST_PG_PASSWORD` (and `TEST_MYSQL_*` equivalents), defaulting to the existing public hosts only when env vars are unset.
  - Add a live Redis integration test (gated by `RUN_LIVE_DATABASE_TESTS=1`) verifying `REDIS_URL` connectivity and rate-limiter / lease behavior against the real `redis:7` container.

### 4.2 Quarantine Remediation (11 Files, 40 Failures)
Remove the `continue-on-error: true` quarantine block in `.github/workflows/ci-cd.yml` after resolving all 40 failures across the 11 files:
1. **`tests/test_nr0_migrations.py` (4 failures):**
   - Investigate and fix the SQLite `alembic upgrade` / `downgrade` failure on `014_saved_analyses` (and any subsequent migration compatibility issues in `test_nr0_migrations.py`).
2. **`tests/test_phase1_5b_metric_engine.py` (1 failure):**
   - Update `test_reject_cross_table_metrics_without_relationship_path` to match the current `JoinGovernanceError` message (`"No approved join path found between 'orders' and 'customers'."`) introduced by NR-5.1-B.
3. **Logging, Resilience & Streaming Suites (6 failures):**
   - `tests/test_insights_llm_resilience.py` (1 failure: `test_T5_logs_exclude_prompt_response_and_raw_error`)
   - `tests/test_insights_mysql_resilience.py` (2 failures: `test_schema_discovery_skips_only_inaccessible_catalog_entries`, `test_mysql_timeout_capability_is_logged_once_per_pooled_connection`)
   - `tests/test_nr2_workflow_evidence.py` (1 failure: `test_fifty_real_workflows`)
   - `tests/test_phase7_1_2_streaming_backend.py` (1 failure: `test_failover_before_first_token`)
   - `tests/test_stage_c2_verification.py` (1 failure: `test_mid_stream_failover_simulated`)
   - Diagnose each root cause (e.g., `caplog` propagation/handler configuration, mocked gateway/failover signature drift, or real code bug) and fix the underlying bug or stale mock/assertion without weakening the security/resilience invariant.
4. **Retired-Endpoint Suites (29 `404` failures across 4 files):**
   - `tests/test_phase1_5a_security_and_integrity.py` (5 failures)
   - `tests/test_phase1_5c1_correctness_hardening.py` (10 failures)
   - `tests/test_phase1_5c_dashboard_executor_integration.py` (9 failures)
   - `tests/test_phase1_5d_readiness_gate.py` (5 failures)
   - For each failing test, determine whether the underlying capability moved to a live router/service (e.g., `/api/analytics/...`, `/api/insights/...`, `MetricExecutor`, `run_agent_pipeline_sync`) or was genuinely retired. Re-target tests to the live endpoints/services where the capability exists, and remove/consolidate only tests for genuinely retired endpoints.
5. **CI Cleanup:**
   - Remove all `--ignore=tests/...` exclusions (except `--ignore=tests/manual`) and delete the advisory `Run quarantined pre-existing failing suites` step from `.github/workflows/ci-cd.yml`.

### 4.3 `T1-07` — PR #31 & PR #34 Manual Test Plan & Live QA
- **Files:** `docs/testing/2026-12-02-recent-features-manual-test-plan.md`, plus any UI/API files where live QA uncovers contract gaps.
- **Test Plan Extension:**
  - Update the header/scope in `docs/testing/2026-12-02-recent-features-manual-test-plan.md` to reflect Alembic head `022_structured_conversation_context` and include PR #31 (`NR-5.2-B` Stripe Billing, Plan Catalog, Budgets & Alerts) and PR #34 (`NR-4.1-C` Structured Conversational Follow-ups & Context).
  - Add step-by-step UI + 🛠 helper test cases for:
    - **PR #31:** Viewing current plan/subscription on `/dashboard/billing`, unconfigured Stripe checkout/portal error handling, configuring monthly budget & alert thresholds, budget warning/hard-cap enforcement, and verifying Stripe checkout/subscription/invoice state transitions via **local signed-webhook API simulation** (live Stripe hosted Checkout/Portal remains manual-only when sandbox keys are not configured).
    - **PR #34:** Multi-turn structured follow-ups in `/dashboard/chat` (e.g., "filter by X", "break down by Y", "compare to last month"), context chip/state persistence across reloads, and reset/new-topic behavior.
- **Live Execution & Fixes:**
  - Start local backend (`uvicorn main:app --port 8000`) and frontend (`npm run dev`), execute the new PR #31 and PR #34 test cases against the live app (API + browser), record results, and fix any discovered UI/API contract gaps (mirroring PR #33).

---

## 5. What's Left to the Builder & Verification

1. **Implementation Plan:** Use `superpowers:writing-plans` after design approval to break `T1-06`, the 11 quarantined suites, and `T1-07` into ordered tasks.
2. **Verification Commands:**
   ```powershell
   cmd.exe /c "npm run typecheck"
   cmd.exe /c "npm test"
   cmd.exe /c "npm run build"
   cmd.exe /c "npm run build:widget"
   python -m pytest backend/tests -q
   python -m pytest tests -q --ignore=tests/manual
   ```
   Plus:
   - `alembic heads` reports exactly 1 head (`022_structured_conversation_context`).
   - Live integration tests (`RUN_LIVE_DATABASE_TESTS=1`) pass against local/CI Postgres, MySQL, and Redis containers.
   - `trail.cmd check` passes with no unresolved learning conflicts, and `todo.md` / `CHANGELOG.md` are updated.
