# Track 1 — PR 2: Live CI Service Containers, Quarantined Test Remediation & PR #31/#34 QA Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add blocking PostgreSQL, MySQL, and Redis service containers to CI (`T1-06`), remediate all 40 failures across the 11 quarantined test files so CI has zero `continue-on-error` test exclusions, and extend + execute live QA for PR #31 (Billing & Budgets) and PR #34 (Structured Conversational Follow-ups) (`T1-07`).

**Architecture:** Env-parameterize existing `RUN_LIVE_DATABASE_TESTS=1` database tests and add a live Redis integration test backed by GitHub Actions `services:` (`postgres:16`, `mysql:8.0`, `redis:7`) with `ALLOW_PRIVATE_DB_HOSTS=true`. Fix real regressions in migrations (`014_saved_analyses`), resilience/streaming suites, and `JoinGovernanceError` expectations; re-target `phase1_5*` 404 tests to live service/router entrypoints without reviving retired production routes; and run live local QA (with signed-webhook simulation for Stripe) updating `docs/testing/2026-12-02-recent-features-manual-test-plan.md` and fixing any contract gaps.

**Tech Stack:** GitHub Actions (`services:`), PostgreSQL 16, MySQL 8.0, Redis 7, Python 3.11, Pytest, Alembic, FastAPI, React 18, Vite 6, Vitest, TypeScript.

**Spec:** [docs/superpowers/specs/2026-12-03-track1-pr2-containers-qa-quarantine-design.md](../specs/2026-12-03-track1-pr2-containers-qa-quarantine-design.md)

## Global Constraints

- Never re-mount retired `phase1_5*` HTTP route aliases in `backend/main.py` just to satisfy stale test URLs.
- Never delete failing tests blindly or weaken security/isolation assertions to clear the quarantine.
- Never rely on external internet databases in CI PR gates (`TEST_PG_*` / `TEST_MYSQL_*` must target CI service containers when set, while preserving defaults for manual runs).
- Never make the `RUN_LIVE_DATABASE_TESTS=1` CI job/step advisory (`continue-on-error: true`).
- Use `backend`-relative imports inside `backend/` files and preserve `tests/conftest.py` isolation for non-live unit/regression suites.

## Review Focus

1. **Idempotent CI DB table seeding:** When `TEST_PG_HOST` / `TEST_MYSQL_HOST` points to a fresh CI container, `test_databases_connection_and_preview.py` queries `"rna"` and `"analysis"` — tests must create/seed and clean up those tables cleanly when running against local/CI containers rather than assuming pre-populated EBI/Ensembl schemas — pinned in Task 1.
2. **SSRF block on `localhost` service containers:** `DatabaseConnectionFactory` blocks loopback/private IPs unless `ALLOW_PRIVATE_DB_HOSTS=true`; CI `integration-ci` must set `ALLOW_PRIVATE_DB_HOSTS=true` and `test_databases_api_e2e.py` must pass `TEST_PG_*` / `TEST_MYSQL_*` — pinned in Task 1 & Task 2.
3. **Alembic `014_saved_analyses` SQLite table-already-exists:** `001_initial_baseline` already creates `saved_analyses`, causing `014_saved_analyses` to fail on empty-DB `alembic upgrade head`; both `upgrade()` and `downgrade()` must remain safe on fresh and existing DBs without breaking `alembic heads` (single head `022_structured_conversation_context`) — pinned in Task 3.
4. **No silent test deletion in `phase1_5*`:** Every `phase1_5*` test covering a capability that still exists (tenant isolation, `MetricExecutor`, `run_agent_pipeline_sync`) must be re-targeted to the live entrypoint rather than dropped — pinned in Task 5.
5. **PR #31 Stripe unconfigured vs signed-webhook simulation:** Live QA must verify both graceful error handling when `STRIPE_SECRET_KEY` is unset and real state transitions (`checkout.session.completed`, `invoice.paid`, budget cap) via local signed-webhook simulation — pinned in Task 6.

---

### Task 1: Parameterize Live DB Tests & Add Live Redis Integration Test (`T1-06` Tests)

**Files:**
- Modify: `tests/test_databases_api_e2e.py:55-89`
- Modify: `tests/test_databases_connection_and_preview.py:19-82`
- Create: `tests/test_redis_live_integration.py`

**Interfaces:**
- Consumes: `DatabaseConnectionFactory.test_connection`, `execute_safe_sql`, `backend/services/widget_rate_limiter.py`
- Produces: Env-configurable `TEST_PG_*` / `TEST_MYSQL_*` live DB tests and `tests/test_redis_live_integration.py` gated by `RUN_LIVE_DATABASE_TESTS=1`.

- [ ] **Step 1: Add env-var helpers and self-seeding fixture support in `tests/test_databases_connection_and_preview.py` and `tests/test_databases_api_e2e.py`**

Read `TEST_PG_HOST`, `TEST_PG_PORT`, `TEST_PG_DB`, `TEST_PG_USER`, `TEST_PG_PASSWORD` (defaulting to `hh-pgsql-public.ebi.ac.uk` / `5432` / `pfmegrnargs` / `reader` / `NWDMCE5xdipIjRrp`) and `TEST_MYSQL_HOST`, `TEST_MYSQL_PORT`, `TEST_MYSQL_DB`, `TEST_MYSQL_USER`, `TEST_MYSQL_PASSWORD` (defaulting to `ensembldb.ensembl.org` / `3306` / `homo_sapiens_core_110_38` / `anonymous` / `""`). When `TEST_PG_HOST` or `TEST_MYSQL_HOST` is explicitly set, ensure the test table (`"rna"` with column `upi`, `"analysis"` with column `analysis_id`) is created if missing before `execute_safe_sql` runs.

- [ ] **Step 2: Create `tests/test_redis_live_integration.py` gated by `RUN_LIVE_DATABASE_TESTS=1`**

```python
@pytest.mark.skipif(os.getenv("RUN_LIVE_DATABASE_TESTS") != "1", reason="Live Redis integration: set RUN_LIVE_DATABASE_TESTS=1")
def test_redis_live_connectivity_and_rate_limiter():
    # Connect to REDIS_URL (default redis://localhost:6379/0), assert PING == True,
    # and exercise widget_rate_limiter / key increment + TTL behavior against real Redis.
```

- [ ] **Step 3: Run non-live suite to verify skip behavior when `RUN_LIVE_DATABASE_TESTS` is unset**

Run: `python -m pytest tests/test_databases_api_e2e.py tests/test_databases_connection_and_preview.py tests/test_redis_live_integration.py -q`  
Expected: Non-live tests PASS, live integration tests SKIP cleanly.

- [ ] **Step 4: Commit**

```bash
git add tests/test_databases_api_e2e.py tests/test_databases_connection_and_preview.py tests/test_redis_live_integration.py
git commit -m "test(ci): parameterize live DB tests and add live Redis integration test (T1-06)"
```

---

### Task 2: Add Disposable PostgreSQL, MySQL & Redis Service Containers to CI (`T1-06` Workflow)

**Files:**
- Modify: `.github/workflows/ci-cd.yml`

**Interfaces:**
- Consumes: Task 1 env-parameterized live DB & Redis tests.
- Produces: Blocking `integration-ci` job in `.github/workflows/ci-cd.yml`.

- [ ] **Step 1: Add `integration-ci` job to `.github/workflows/ci-cd.yml`**

Configure `services:` with:
- `postgres:16` (`POSTGRES_USER=postgres`, `POSTGRES_PASSWORD=postgres`, `POSTGRES_DB=dataspeak_test`, port `5432:5432`, `pg_isready` healthcheck)
- `mysql:8.0` (`MYSQL_ROOT_PASSWORD=mysql`, `MYSQL_DATABASE=dataspeak_test`, port `3306:3306`, `mysqladmin ping` healthcheck)
- `redis:7` (port `6379:6379`, `redis-cli ping` healthcheck)

Set job `env:` with `RUN_LIVE_DATABASE_TESTS: "1"`, `ALLOW_PRIVATE_DB_HOSTS: "true"`, `REDIS_URL: "redis://localhost:6379/0"`, `TEST_PG_HOST: "127.0.0.1"`, `TEST_PG_PORT: "5432"`, `TEST_PG_DB: "dataspeak_test"`, `TEST_PG_USER: "postgres"`, `TEST_PG_PASSWORD: "postgres"`, `TEST_MYSQL_HOST: "127.0.0.1"`, `TEST_MYSQL_PORT: "3306"`, `TEST_MYSQL_DB: "dataspeak_test"`, `TEST_MYSQL_USER: "root"`, `TEST_MYSQL_PASSWORD: "mysql"`.

Run:
```bash
python -m pytest tests/test_databases_api_e2e.py tests/test_databases_connection_and_preview.py tests/test_redis_live_integration.py -v
```
And ensure `deploy-backend` `needs:` includes `integration-ci` alongside `backend-ci` and `frontend-ci`.

- [ ] **Step 2: Validate YAML syntax locally**

Run: `python -c "import yaml; yaml.safe_load(open('.github/workflows/ci-cd.yml'))"`  
Expected: Exit code 0.

- [ ] **Step 3: Commit**

```bash
git add .github/workflows/ci-cd.yml
git commit -m "ci: add blocking Postgres, MySQL, and Redis service containers (T1-06)"
```

---

### Task 3: Fix `014_saved_analyses` Migration & `test_nr0_migrations.py` (4 Failures)

**Files:**
- Inspect: `backend/migrations/versions/001_initial_baseline.py`
- Modify: `backend/migrations/versions/014_saved_analyses.py` (and any subsequent migration with duplicate table/index creation if revealed)
- Test: `tests/test_nr0_migrations.py`

**Interfaces:**
- Produces: Idempotent `upgrade()` / `downgrade()` across `001`–`022` on empty and existing SQLite DBs with single Alembic head `022_structured_conversation_context`.

- [ ] **Step 1: Verify failure on `tests/test_nr0_migrations.py`**

Run: `python -m pytest tests/test_nr0_migrations.py -q`  
Expected: 4 failures (`sqlite3.OperationalError: table saved_analyses already exists`).

- [ ] **Step 2: Guard table/index creation in `backend/migrations/versions/014_saved_analyses.py` (and any downstream duplicate DDL)**

Use `bind = op.get_bind()` and `inspector = sa.inspect(bind)` to skip `op.create_table` / `op.create_index` when the table or index already exists from `001_initial_baseline.py` (matching the pattern used in earlier baseline-reconciled migrations). Verify `downgrade()` cleanly handles missing/present tables.

- [ ] **Step 3: Run `tests/test_nr0_migrations.py` and `alembic heads`**

Run:
- `python -m pytest tests/test_nr0_migrations.py -v`
- `cd backend && alembic heads`  
Expected: All 4 tests PASS; `alembic heads` outputs exactly 1 head (`022_structured_conversation_context (head)`).

- [ ] **Step 4: Commit**

```bash
git add backend/migrations/versions/014_saved_analyses.py
git commit -m "fix(migrations): guard pre-existing saved_analyses tables in 014 migration"
```

---

### Task 4: Remediate Resilience, Streaming, Evidence & `JoinGovernanceError` Suites (7 Failures)

**Files:**
- Modify/Fix:
  - `tests/test_phase1_5b_metric_engine.py:491` (update `JoinGovernanceError` message assertion to match NR-5.1-B `"No approved join path found between 'orders' and 'customers'."`)
  - `tests/test_insights_llm_resilience.py` (`test_T5_logs_exclude_prompt_response_and_raw_error`)
  - `tests/test_insights_mysql_resilience.py` (`test_schema_discovery_skips_only_inaccessible_catalog_entries`, `test_mysql_timeout_capability_is_logged_once_per_pooled_connection`)
  - `tests/test_nr2_workflow_evidence.py` (`test_fifty_real_workflows`)
  - `tests/test_phase7_1_2_streaming_backend.py` (`test_failover_before_first_token`)
  - `tests/test_stage_c2_verification.py` (`test_mid_stream_failover_simulated`)
  - Any underlying backend service files where a real regression or logging propagation bug is identified.

- [ ] **Step 1: Update `tests/test_phase1_5b_metric_engine.py` `JoinGovernanceError` assertion**

Run: `python -m pytest tests/test_phase1_5b_metric_engine.py -q`  
Expected: All tests PASS.

- [ ] **Step 2: Diagnose and fix `test_insights_llm_resilience.py` & `test_insights_mysql_resilience.py` (3 failures)**

Inspect the exact `caplog` / logger propagation / MySQL resilience assertion failures in `backend/services/` and the test files; fix root cause without weakening log-redaction or timeout invariants.  
Run: `python -m pytest tests/test_insights_llm_resilience.py tests/test_insights_mysql_resilience.py -v`  
Expected: All tests PASS.

- [ ] **Step 3: Diagnose and fix `test_nr2_workflow_evidence.py`, `test_phase7_1_2_streaming_backend.py`, and `test_stage_c2_verification.py` (3 failures)**

Inspect exact tracebacks, fix failover/workflow-evidence drift or bug, and run:  
`python -m pytest tests/test_nr2_workflow_evidence.py tests/test_phase7_1_2_streaming_backend.py tests/test_stage_c2_verification.py -v`  
Expected: All tests PASS.

- [ ] **Step 4: Commit**

```bash
git add tests/ backend/
git commit -m "fix(tests): remediate resilience, streaming, workflow evidence, and join error suites"
```

---

### Task 5: Remediate Retired-Endpoint `phase1_5*` Suites & Remove CI Quarantine (29 Failures)

**Files:**
- Modify:
  - `tests/test_phase1_5a_security_and_integrity.py`
  - `tests/test_phase1_5c1_correctness_hardening.py`
  - `tests/test_phase1_5c_dashboard_executor_integration.py`
  - `tests/test_phase1_5d_readiness_gate.py`
  - `.github/workflows/ci-cd.yml`

- [ ] **Step 1: Audit each of the 29 `404` failures across the 4 `phase1_5*` files**

Notice `backend/main.py` mounts `analytics.core_router` (prefix `/api`) and `insights.router`, while `analytics.router` (`/api/analytics/...`) was unmounted. For each failing test:
- If the test verifies active service-layer invariants (e.g., `run_agent_pipeline_sync`, `MetricExecutor`, tenant isolation on `get_owned_connection`, `ai_insights` caching), re-target the test to call the live mounted endpoint or service function directly.
- Remove only tests whose sole purpose was exercising a genuinely retired HTTP route with no live counterpart.

- [ ] **Step 2: Remove quarantine exclusions from `.github/workflows/ci-cd.yml`**

In `backend-ci`, change `Run root regression & security suites (blocking)` to:
```bash
python -m pytest tests -q --ignore=tests/manual
```
and delete the `Run quarantined pre-existing failing suites (advisory)` step completely.

- [ ] **Step 3: Run the full root `tests/` suite**

Run: `python -m pytest tests -q --ignore=tests/manual`  
Expected: Exit code 0 with zero failures.

- [ ] **Step 4: Commit**

```bash
git add tests/ .github/workflows/ci-cd.yml
git commit -m "test(ci): re-target phase1_5 suites to live entrypoints and remove CI quarantine"
```

---

### Task 6: Extend Manual Test Plan & Execute Live QA for PR #31 & PR #34 (`T1-07`)

**Files:**
- Modify: `docs/testing/2026-12-02-recent-features-manual-test-plan.md`
- Modify (if QA uncovers gaps): affected `backend/routers/billing.py`, `backend/routers/chat.py`, `src/app/pages/dashboard/BillingPage.tsx`, `src/app/pages/dashboard/ChatPage.tsx`, etc.

- [ ] **Step 1: Extend `docs/testing/2026-12-02-recent-features-manual-test-plan.md`**

Update header build/head (`022_structured_conversation_context`), remove PR #31 from "Out of scope", and add:
- **Section 11 — PR #31 (Stripe Billing, Plan Catalog & Tenant Budgets):** viewing `/dashboard/billing`, unconfigured Stripe checkout/portal error toast handling, configuring monthly budget & alert thresholds, budget warning/hard-cap enforcement, and 🛠 local signed-webhook API simulation (`checkout.session.completed`, `invoice.paid`).
- **Section 12 — PR #34 (Structured Conversational Follow-ups):** multi-turn follow-ups in `/dashboard/chat` ("filter by ...", "break down by ...", "compare to ..."), structured context state persistence across page reload, and topic reset.

- [ ] **Step 2: Execute live QA against local backend + frontend**

Start `uvicorn main:app --port 8000` (in `backend/`) and `npm run dev`, verify PR #31 and PR #34 flows via live API + browser checks, record Pass/Fail results in the test plan, and fix any UI/API contract gaps discovered.

- [ ] **Step 3: Commit**

```bash
git add docs/testing/2026-12-02-recent-features-manual-test-plan.md
git commit -m "docs(testing): add and execute live QA for PR #31 billing and PR #34 follow-ups (T1-07)"
```

---

### Task 7: Final Verification, `todo.md`, `CHANGELOG.md` & `trail check`

**Files:**
- Modify: `todo.md`
- Modify: `CHANGELOG.md`

- [ ] **Step 1: Run all Track 1 verification commands**

```powershell
cmd.exe /c "npm run typecheck"
cmd.exe /c "npm test"
cmd.exe /c "npm run build"
cmd.exe /c "npm run build:widget"
python -m pytest backend/tests -q
python -m pytest tests -q --ignore=tests/manual
```
And verify `cd backend && alembic heads` prints 1 head (`022_structured_conversation_context`).

- [ ] **Step 2: Update `todo.md` and `CHANGELOG.md`**

Mark `T1-06` and `T1-07` (and `NR-3.2-A` items covered) complete with verification evidence and move completed items to the archive section of `todo.md`; add a concise summary under `## [Unreleased]` in `CHANGELOG.md`.

- [ ] **Step 3: Run `trail.cmd check` and `trail.cmd build`**

Run: `trail.cmd check` (and record any non-obvious findings with `trail.cmd note` if applicable).  
Expected: Exit code 0 with no unresolved learning conflicts.

- [ ] **Step 4: Final commit**

```bash
git add todo.md CHANGELOG.md
git commit -m "docs: update todo and changelog for Track 1 PR 2 completion"
```
