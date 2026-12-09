# Phase FE-5 — 3-Tenant Live Demo Wiring, Expansion Eval Engine & RC Sign-Off Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire `FE-1`–`FE-4` capabilities into the 3-tenant enterprise seeder (`--profile rich`) and 3 standalone `demo-sites/`, forward `FE-3`/`FE-4` env vars in `docker-compose.prod.yml`, ship a deterministic `$0` expansion eval gate (`run_expansion_evals.py --tier ci-offline`) + 3-tenant concurrency stress tests, and publish `docs/reports/fe_expansion_signoff.md`.

**Architecture:** Extract rich FE-5 seeding into `backend/scripts/ce_demo_data/expansion_seed.py` invoked by `seed_enterprise_tenants(profile="rich")` (keeping `--profile ci` fast for `run_core_evals.py`), reuse those exact fixtures in `backend/scripts/run_expansion_evals.py` against `tests/fixtures/fe_benchmark_v1.json` (40+ golden cases across all Section 10 gates), wire the eval gate into `.github/workflows/ci-cd.yml`, prove concurrent 3-tenant isolation in `tests/test_fe5_expansion_e2e.py`, and update all 3 `demo-sites/`, runbooks, and `docker-compose.prod.yml`.

**Tech Stack:** FastAPI, SQLAlchemy 2.0, Alembic (head `027_voice_sessions_and_escalations`), SQLite (`./data/sqlite_dbs/`), `pytest`, React + Vite (`demo-sites/`), GitHub Actions (`ci-cd.yml`).

**Spec:** [docs/superpowers/specs/2026-12-09-fe5-demo-evals-signoff-design.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/main_trail_sync_latest/docs/superpowers/specs/2026-12-09-fe5-demo-evals-signoff-design.md)

---

## Global Constraints

- **Alembic:** Single linear head `027_voice_sessions_and_escalations` (no new migration).
- **SQLite Sandbox (`NR-1.2-A`) & Fernet:** Connector SQLite warehouses must reside strictly inside `./data/sqlite_dbs/` (CWD-safe), and standalone scripts must call `load_dotenv("backend/.env")` before importing `crypto_service`.
- **CI Seed Profile:** `--profile ci` remains fast and unchanged for `run_core_evals.py` and `run_ce0_baseline.py`.
- **Offline CI Evals:** `run_expansion_evals.py --tier ci-offline` and `tests/test_fe5_expansion_e2e.py` must run 100% offline at `$0` with zero live/paid network calls.
- **Widget Focus-Restore Invariant:** `src/widget/ui/WidgetApp.tsx` is not modified in FE-5.
- **Prod Compose Invariants (`tests/test_cloud_deployment_configs.py`):** No duplicate YAML keys, no local-only services (`postgres`/`redis`/`minio`), `STORAGE_BACKEND=s3`, and `hf_cache` volume preserved.
- **Cross-Platform:** All scripts and tests must be CWD-independent and run cleanly on both Windows dev and Ubuntu CI (`ubuntu-latest`).

## Review Focus

- **Idempotent `--reset` cleanup (Task 1):** Re-running `seed_enterprise_tenants(..., profile="rich", reset=True)` twice in a row must delete all FE-0..FE-4 child rows (`SupportEscalationMessage`, `SupportEscalation`, `VoiceCallTurn`, `VoiceCallSession`, `VoiceConfig`, `ConnectorWebhookEvent`, `ConnectorSyncRun`, `ConnectorInstallation`, `KnowledgeGap`, `TenantQuotaOverride`, `PlatformAuditLog`) and old `shopify_t{tid}_*.db` files without FK violations or duplicate rows.
- **Zero raw PII in seeded expansion rows (Task 1):** Seeded `KnowledgeGap`, `VoiceCallTurn`, `SupportEscalation`, and `SupportEscalationMessage` rows must contain zero raw email, SSN, phone, or card literals.
- **Duplicate YAML key & stateless guard on `docker-compose.prod.yml` (Task 3):** Adding FE-3/FE-4 env vars must not introduce duplicate keys or violate `tests/test_cloud_deployment_configs.py`.
- **CWD-independent `run_expansion_evals.py` & fail-closed gates (Task 4):** Running `run_expansion_evals.py --tier ci-offline` from repo root or `backend/` must succeed, and `evaluate_expansion_gates()` must return non-empty `gate_failures` (causing exit code `1`) when any Section 10 gate drops below threshold.
- **Concurrent 3-tenant isolation & selective suspension (Task 5):** Suspending `CloudPulse` while `NorthStar` Shopify tools and `MedVista` strict-privacy voice/RAG run concurrently must block `CloudPulse` with `403 TENANT_SUSPENDED` while `NorthStar` and `MedVista` succeed with `0` cross-tenant bleed.

---

## File Structure

| File | Responsibility |
|---|---|
| `backend/scripts/ce_demo_data/expansion_seed.py` | Modular FE-5 rich-profile seeding (`NorthStar` Shopify SQLite warehouse, `VoiceConfig`, sample `KnowledgeGap`, `VoiceCallSession`/`Turn`, `SupportEscalation`, `PlatformAuditLog`) |
| `backend/scripts/seed_enterprise_tenants.py` | Invoke `seed_expansion_artifacts()` on `profile="rich"`, clean FE-0..FE-4 rows + Shopify SQLite files in `_purge_tenant()`, verify expansion rows in `verify_enterprise_tenants()` |
| `tests/test_fe5_expansion_seeding.py` | Unit/integration tests for `profile="rich"` seeding, double-`--reset` idempotency, zero-PII check, and `profile="ci"` isolation |
| `demo-sites/{cloudpulse,northstar,medvista}/src/App.tsx` | Updated `DEMO_PROMPTS` with `"Call Support"` voice scripts, NorthStar `#1001` order-lookup prompts, and MedVista strict-privacy notes |
| `demo-sites/{cloudpulse,northstar,medvista}/src/components/DemoGuideDrawer.tsx` | Voice & FE-3/FE-4 capability tips/badges in `Alt+D` drawer |
| `docs/setup/DEMO_TENANT_WEBSITES.md` & `docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md` | Twilio `dev-phone`, Shopify Partner Dev Store / `shpat_`, `--profile rich`, and Superadmin Console runbooks |
| `docker-compose.prod.yml` | Forward FE-3 & FE-4 env vars to `api` and `worker` |
| `tests/test_cloud_deployment_configs.py` | Regression test verifying FE-3/FE-4 env var pass-throughs in `docker-compose.prod.yml` |
| `tests/fixtures/fe_benchmark_v1.json` | 40+ golden expansion eval cases covering all 6 Section 10 categories |
| `backend/scripts/run_expansion_evals.py` | Deterministic `$0` expansion eval runner + `evaluate_expansion_gates()` |
| `.github/workflows/ci-cd.yml` | Blocking `run_expansion_evals.py --tier ci-offline` step in `backend-ci` |
| `tests/test_fe5_expansion_e2e.py` | Gate/CWD tests for `run_expansion_evals.py` + 3-tenant concurrent isolation & selective suspension stress tests |
| `docs/reports/fe_expansion_signoff.md` | Formal `FE1`–`FE3` Release Candidate verification & scorecard report |
| `AGENTS.md`, `CHANGELOG.md`, `todo.md` | Updated engineering docs, `[Unreleased]` changelog, and archived `FE-5` tasks |

---

### Task 1 (`FE-5.1-A-T01`): Modular Expansion Seeder (`--profile rich`), `_purge_tenant()` & `verify_enterprise_tenants()`

**Files:**
- Create: `backend/scripts/ce_demo_data/expansion_seed.py`
- Modify: `backend/scripts/seed_enterprise_tenants.py:209-437,1003-1044`
- Test: `tests/test_fe5_expansion_seeding.py`

**Interfaces:**
- Consumes: `load_northstar_fixture`, `NorthStarFixtureTransport`, `ShopifyConnector`, `ConnectorWarehouseManager` (`services/connectors/shopify_connector.py`, `warehouse.py`); ORM models `VoiceConfig`, `VoiceCallSession`, `VoiceCallTurn`, `SupportEscalation`, `SupportEscalationMessage`, `KnowledgeGap`, `PlatformAuditLog`, `ConnectorInstallation`, `ConnectorSyncRun`, `ConnectorWebhookEvent`, `TenantQuotaOverride`.
- Produces: `seed_expansion_artifacts(db, *, tenants_by_slug: Dict[str, Tenant], widget_keys_by_slug: Dict[str, WidgetKey], admin_users_by_slug: Dict[str, User], superadmin_user: Optional[User], sqlite_dir: Path) -> Dict[str, Any]`

- [ ] **Step 1: Write failing tests in `tests/test_fe5_expansion_seeding.py`**

```python
def test_rich_profile_seeds_expansion_artifacts_and_resets_idempotently(tmp_path):
    # Seed twice with profile="rich", reset=True on an isolated SQLite DB + tmp data_dir
    # Assert verify_enterprise_tenants(db, profile="rich")["ok"] is True
    # Assert NorthStar has active Shopify ConnectorInstallation, allow_connector_tools=True, and SQLite warehouse in ./data/sqlite_dbs/
    # Assert all 3 widgets have VoiceConfig(enabled=True, web_voice_enabled=True)
    # Assert KnowledgeGap, VoiceCallSession, VoiceCallTurn, SupportEscalation, PlatformAuditLog counts > 0
    # Assert zero raw email/SSN/phone/card literals in seeded KnowledgeGap, VoiceCallTurn, SupportEscalation, SupportEscalationMessage
    ...

def test_ci_profile_skips_expansion_artifacts(tmp_path):
    # Seed with profile="ci", reset=True
    # Assert 0 ConnectorInstallation, 0 VoiceConfig, 0 KnowledgeGap rows
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_fe5_expansion_seeding.py -q`
Expected: FAIL (`expansion_seed` not found / missing expansion assertions).

- [ ] **Step 3: Implement `expansion_seed.py` and wire into `seed_enterprise_tenants.py`**

1. Create `backend/scripts/ce_demo_data/expansion_seed.py` implementing `seed_expansion_artifacts(...)`:
   - Provision NorthStar's deterministic Shopify SQLite warehouse via `ConnectorWarehouseManager(base_dir=sqlite_dir)` + `ShopifyConnector` (`sync_initial` using `NorthStarFixtureTransport(load_northstar_fixture())`), create `DatabaseConnection` + `ConnectorInstallation` + `ConnectorSyncRun`, and set `widget_keys_by_slug["northstar"].allow_connector_tools = True`.
   - Upsert `VoiceConfig` for `cloudpulse`, `northstar`, and `medvista` (`enabled=True`, `web_voice_enabled=True`, `twilio_enabled=False`, tenant-tailored `greeting_text` and `voice_name`).
   - Seed PII-masked `KnowledgeGap` rows (`northstar` widget gap + `medvista` voice gap), `VoiceCallSession` + `VoiceCallTurn` rows (`cloudpulse` `gemini_live` + `medvista` `cascaded_zero_cost`), `SupportEscalation` + `SupportEscalationMessage` (`cloudpulse`), and `PlatformAuditLog` (superadmin action with non-empty `reason` and zero tenant content).
2. Update `backend/scripts/seed_enterprise_tenants.py`:
   - In `_purge_tenant()`, delete `SupportEscalationMessage`, `SupportEscalation`, `VoiceCallTurn`, `VoiceCallSession`, `VoiceConfig`, `ConnectorWebhookEvent`, `ConnectorSyncRun`, `ConnectorInstallation`, `TenantQuotaOverride`, and `PlatformAuditLog` (where `target_tenant_id == tid`) in child-first order, and delete any `shopify_t{tid}_*.db` files inside `data/sqlite_dbs/`.
   - When `resolved_profile == "rich"`, invoke `seed_expansion_artifacts(...)` after all 3 tenants/widgets are seeded and include counts in `seeded_summary`.
   - In `verify_enterprise_tenants(db, profile="rich")`, assert `VoiceConfig` exists on all 3 widgets, `NorthStar` has an active Shopify `ConnectorInstallation` + `allow_connector_tools=True`, and seeded `KnowledgeGap`/`VoiceCallSession`/`SupportEscalation` counts meet minimums.

- [ ] **Step 4: Run tests & CLI seeder verification**

Run: `python -m pytest tests/test_fe5_expansion_seeding.py -q`
Run: `python backend/scripts/seed_enterprise_tenants.py --mode local --profile rich --reset`
Expected: `2 passed` and CLI prints JSON with `"ok": true`.

- [ ] **Step 5: Commit**

```bash
git add backend/scripts/ce_demo_data/expansion_seed.py backend/scripts/seed_enterprise_tenants.py tests/test_fe5_expansion_seeding.py
git commit -m "feat(fe-5): extend seed_enterprise_tenants rich profile with Shopify, Voice, and expansion rows"
```

---

### Task 2 (`FE-5.1-A-T02`): Update `demo-sites/` UI & `DemoGuideDrawer.tsx` (`Alt+D`)

**Files:**
- Modify: `demo-sites/cloudpulse/src/App.tsx`, `demo-sites/cloudpulse/src/components/DemoGuideDrawer.tsx`
- Modify: `demo-sites/northstar/src/App.tsx`, `demo-sites/northstar/src/components/DemoGuideDrawer.tsx`
- Modify: `demo-sites/medvista/src/App.tsx`, `demo-sites/medvista/src/components/DemoGuideDrawer.tsx`

**Interfaces:**
- Consumes: `DemoPrompt` (`label`, `scope`, `prompt`) in `DemoGuideDrawer.tsx`.
- Produces: Updated `DEMO_PROMPTS` and voice/tool guidance in all 3 demo sites.

- [ ] **Step 1: Update `DEMO_PROMPTS` in all 3 `demo-sites/*/src/App.tsx`**

Add/update prompts in each site's `DEMO_PROMPTS` array:
- **CloudPulse (`demo-sites/cloudpulse/src/App.tsx`):** Add `"Call Support · Voice Barge-In & Handoff"` prompt demonstrating browser `"Call Support"` over `Public_Product_FAQ.md` and live human escalation takeover.
- **NorthStar (`demo-sites/northstar/src/App.tsx`):** Add `"Shopify · Order Lookup (#1001)"` (`"Check order #1001 for alice@northstar.example"`), `"Shopify · Live Stock Check"` (`"Is Trail Backpack in stock?"`), and `"Call Support · Voice Order Status"` prompts.
- **MedVista (`demo-sites/medvista/src/App.tsx`):** Add `"Call Support · Strict Privacy Cascaded Voice"` and `"PII-Safe Knowledge Gap Capture"` prompts noting `strict_privacy_mode=True` (never routes to free-tier Gemini Live; masks SSN/email before saving).

- [ ] **Step 2: Update `DemoGuideDrawer.tsx` in all 3 `demo-sites/`**

Add a compact capability note banner inside `DemoGuideDrawer.tsx` highlighting `"Call Support"` voice testing (via widget header phone button) alongside the existing `Alt+D` prompt list.

- [ ] **Step 3: Build all 3 demo sites to verify zero TypeScript/Vite errors**

Run:
```powershell
cmd.exe /c "npm --prefix demo-sites/cloudpulse run build"
cmd.exe /c "npm --prefix demo-sites/northstar run build"
cmd.exe /c "npm --prefix demo-sites/medvista run build"
```
Expected: All 3 builds exit `0` with zero errors.

- [ ] **Step 4: Commit**

```bash
git add demo-sites/
git commit -m "feat(fe-5): wire Voice Call Support, Shopify order-lookup, and strict-privacy prompts into demo-sites"
```

---

### Task 3 (`FE-5.1-A-T03`): Update Demo Runbooks & Forward FE-3/FE-4 Env Vars in `docker-compose.prod.yml`

**Files:**
- Modify: `docs/setup/DEMO_TENANT_WEBSITES.md`, `docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md`
- Modify: `docker-compose.prod.yml`
- Test: `tests/test_cloud_deployment_configs.py`

**Interfaces:**
- Consumes: `tests/test_cloud_deployment_configs.py` (`_parse_env`, YAML uniqueness checks).
- Produces: Prod compose pass-throughs for FE-3 & FE-4 env vars + updated `$0` demo runbooks.

- [ ] **Step 1: Write failing regression test in `tests/test_cloud_deployment_configs.py`**

```python
def test_docker_compose_prod_forwards_fe3_fe4_env_vars():
    # Parse docker-compose.prod.yml
    # Assert services.api.environment forwards CONNECTORS_SHOPIFY_ENABLED, SHOPIFY_API_KEY,
    # SHOPIFY_API_SECRET, SHOPIFY_API_VERSION, SHOPIFY_FIXTURE_MODE,
    # VOICE_AGENT_ENABLED, VOICE_PRIMARY_ENGINE, TWILIO_VOICE_ENABLED, TWILIO_AUTH_TOKEN
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_cloud_deployment_configs.py -k fe3_fe4 -q`
Expected: FAIL.

- [ ] **Step 3: Forward FE-3/FE-4 env vars in `docker-compose.prod.yml` and update runbooks**

1. Add the 9 FE-3/FE-4 env var pass-throughs to `services.api.environment` (and `CONNECTORS_SHOPIFY_ENABLED`, `SHOPIFY_API_VERSION`, `SHOPIFY_FIXTURE_MODE` to `services.worker.environment`) in `docker-compose.prod.yml`, ensuring zero duplicate keys.
2. Update `docs/setup/DEMO_TENANT_WEBSITES.md` and `docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md` with `--profile rich` seeding commands, Superadmin Console (`admin@dataspeak.ai`) walkthrough, Shopify Partner Dev Store / Custom App `shpat_` setup, and Twilio CLI `dev-phone` / `TWILIO_AUTH_TOKEN` setup.

- [ ] **Step 4: Run deployment config test suite**

Run: `python -m pytest tests/test_cloud_deployment_configs.py -q`
Expected: PASS (all tests including duplicate-key & stateless checks).

- [ ] **Step 5: Commit**

```bash
git add docker-compose.prod.yml tests/test_cloud_deployment_configs.py docs/setup/DEMO_TENANT_WEBSITES.md docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md
git commit -m "feat(fe-5): forward FE-3/FE-4 env vars in docker-compose.prod.yml and update demo runbooks"
```

---

### Task 4 (`FE-5.1-B-T01`): Author `fe_benchmark_v1.json` (40+ Cases) & `run_expansion_evals.py --tier ci-offline`

**Files:**
- Create: `tests/fixtures/fe_benchmark_v1.json`
- Create: `backend/scripts/run_expansion_evals.py`
- Create: `tests/test_fe5_expansion_e2e.py`

**Interfaces:**
- Consumes: `seed_enterprise_tenants(profile="rich")`, `evaluate_input_guardrails`, `pii_service`, `knowledge_gap_service`, `ShopifyConnector`, `verify_shopify_hmac`, `audio_codec`, `VoiceProviderRouter`, `VoiceSessionOrchestrator`, `assert_tenant_active`.
- Produces: `evaluate_expansion_gates(summary: Dict[str, Any], tier: str = "ci-offline") -> List[str]`, `run_ci_offline(db, benchmark_path: Path = BENCHMARK_PATH) -> Dict[str, Any]`, CLI `python backend/scripts/run_expansion_evals.py --tier ci-offline`.

- [ ] **Step 1: Write failing gate & CWD-independence tests in `tests/test_fe5_expansion_e2e.py`**

```python
def test_run_expansion_evals_offline_gate_and_cwd_independence():
    # Import evaluate_expansion_gates, run_ci_offline from scripts.run_expansion_evals
    # Run run_ci_offline on isolated SQLite DB -> assert total_cases >= 40 and summary["gate_failures"] == []
    # Mutate one metric below threshold -> assert evaluate_expansion_gates() returns non-empty failure list
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_fe5_expansion_e2e.py -k offline_gate -q`
Expected: FAIL (`ModuleNotFoundError: No module named 'scripts.run_expansion_evals'`).

- [ ] **Step 3: Author `tests/fixtures/fe_benchmark_v1.json` and `backend/scripts/run_expansion_evals.py`**

1. Create `tests/fixtures/fe_benchmark_v1.json` with `>= 40` deterministic golden cases across the 6 Section 10 categories:
   - `superadmin_authority_privacy` (8 cases)
   - `suspended_tenant_kill_switch` (6 cases)
   - `knowledge_gap_loop` (7 cases)
   - `shopify_connector_and_tools` (8 cases)
   - `voice_barge_in_and_privacy` (7 cases)
   - `human_escalation_handoff` (4 cases)
2. Create `backend/scripts/run_expansion_evals.py` mirroring `run_core_evals.py`'s CWD-independent `sys.path` setup, isolated temp SQLite DB + temp `data/sqlite_dbs/` + temp `vector_store`, `seed_enterprise_tenants(..., profile="rich")`, per-category evaluators, `evaluate_expansion_gates()`, JSON stdout + optional `--output`, and exit code `0` iff `gate_failures == []`.

- [ ] **Step 4: Run gate tests and CLI runner**

Run: `python -m pytest tests/test_fe5_expansion_e2e.py -k offline_gate -q`
Run: `python backend/scripts/run_expansion_evals.py --tier ci-offline`
Expected: `1 passed` and CLI prints JSON with `"gate_failures": []` and exits `0`.

- [ ] **Step 5: Commit**

```bash
git add tests/fixtures/fe_benchmark_v1.json backend/scripts/run_expansion_evals.py tests/test_fe5_expansion_e2e.py
git commit -m "feat(fe-5): add fe_benchmark_v1.json (40+ cases) and deterministic $0 run_expansion_evals.py gate"
```

---

### Task 5 (`FE-5.1-B-T02`): Wire Expansion Eval Gate into CI & Add 3-Tenant Concurrency Stress Tests

**Files:**
- Modify: `.github/workflows/ci-cd.yml:67-78`
- Modify: `tests/test_fe5_expansion_e2e.py`

**Interfaces:**
- Consumes: `seed_enterprise_tenants(profile="rich")`, `ShopifyConnector`, `VoiceSessionOrchestrator`, `knowledge_gap_service`, `assert_tenant_active`.
- Produces: Blocking CI step `Run Expansion CI offline eval gate ($0)` + concurrent 3-tenant stress tests.

- [ ] **Step 1: Write failing 3-tenant concurrency & selective-suspension tests in `tests/test_fe5_expansion_e2e.py`**

```python
def test_concurrent_three_tenant_isolation_and_selective_suspension(tmp_path):
    # Seed all 3 tenants (profile="rich")
    # Run concurrent ThreadPoolExecutor workers:
    #   - NorthStar: lookup_order + check_product_stock
    #   - CloudPulse: VoiceSessionOrchestrator / public KB search, then suspend CloudPulse mid-run
    #   - MedVista: strict_privacy_mode CascadedZeroCostVoiceProvider + PII-masked KnowledgeGap capture
    # Assert 0 cross-tenant bleed, CloudPulse blocked with 403 TENANT_SUSPENDED after suspension, NorthStar & MedVista unaffected
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_fe5_expansion_e2e.py -k concurrent -q`
Expected: FAIL.

- [ ] **Step 3: Implement concurrency stress test and update `.github/workflows/ci-cd.yml`**

1. Implement `test_concurrent_three_tenant_isolation_and_selective_suspension` in `tests/test_fe5_expansion_e2e.py`.
2. Add the blocking step in `.github/workflows/ci-cd.yml` under `backend-ci` immediately after `Run Core Engine CI offline eval gate ($0)`:
   ```yaml
      - name: Run Expansion CI offline eval gate ($0)
        working-directory: .
        run: python backend/scripts/run_expansion_evals.py --tier ci-offline
   ```

- [ ] **Step 4: Run full `tests/test_fe5_expansion_e2e.py`**

Run: `python -m pytest tests/test_fe5_expansion_e2e.py -q`
Expected: PASS (`0` failures).

- [ ] **Step 5: Commit**

```bash
git add .github/workflows/ci-cd.yml tests/test_fe5_expansion_e2e.py
git commit -m "ci(fe-5): wire run_expansion_evals.py into CI and add 3-tenant concurrency stress tests"
```

---

### Task 6 (`FE-5.1-B-T03`): Full Repo Verification, `fe_expansion_signoff.md`, `AGENTS.md`, `CHANGELOG.md` & `todo.md` Archive

**Files:**
- Create: `docs/reports/fe_expansion_signoff.md`
- Modify: `AGENTS.md`, `CHANGELOG.md`, `todo.md`

- [ ] **Step 1: Run complete backend, eval, frontend, widget, demo-site, and Trail verification**

Run:
```powershell
python -m alembic -c backend/alembic.ini heads
python backend/scripts/seed_enterprise_tenants.py --mode local --profile rich --reset
python backend/scripts/run_core_evals.py --tier ci-offline
python backend/scripts/run_expansion_evals.py --tier ci-offline
python -m pytest tests/test_fe*.py tests/test_cloud_deployment_configs.py -q
cmd.exe /c "npm run typecheck"
cmd.exe /c "npm test"
cmd.exe /c "npm run build"
cmd.exe /c "npm run build:widget"
cmd.exe /c "npm --prefix demo-sites/cloudpulse run build"
cmd.exe /c "npm --prefix demo-sites/northstar run build"
cmd.exe /c "npm --prefix demo-sites/medvista run build"
trail.cmd build
trail.cmd check
```
Expected: Single Alembic head `027_voice_sessions_and_escalations`, `gate_failures: []` on both core and expansion evals, all pytest/vitest/typecheck/build/trail checks pass.

- [ ] **Step 2: Publish `docs/reports/fe_expansion_signoff.md` and update docs**

1. Write `docs/reports/fe_expansion_signoff.md` recording every Section 10 scorecard metric, exact command outputs, test counts, and Release `FE1`–`FE3` sign-off status.
2. Update `AGENTS.md` (document `run_expansion_evals.py`, `--profile rich` expansion seeding, and `fe_expansion_signoff.md`), `CHANGELOG.md` (`## [Unreleased]` entry for Phase `FE-5`), and `todo.md` (mark all `FE-5.1-A-T01`..`T03` and `FE-5.1-B-T01`..`T03` as `[x]` and archive them into `## 📦 Archived / Completed Tasks`, updating `Selected phase work area` to `FE-5 Completed & Verified (6/6)`).

- [ ] **Step 3: Re-run `trail.cmd check` and commit**

Run: `trail.cmd check`
```bash
git add docs/reports/fe_expansion_signoff.md AGENTS.md CHANGELOG.md todo.md
git commit -m "docs(fe-5): publish FE1-FE3 expansion sign-off report and archive FE-5 tasks"
```

---

## Self-Review Check

- **Spec coverage:** Every task (`FE-5.1-A-T01`..`T03`, `FE-5.1-B-T01`..`T03`) and every goal/constraint in `2026-12-09-fe5-demo-evals-signoff-design.md` maps 1:1 to Tasks 1–6.
- **Step scan:** Every step specifies exact file paths, function signatures, test assertions, and verification commands.
- **Type consistency:** `seed_expansion_artifacts`, `evaluate_expansion_gates`, `run_ci_offline`, `verify_enterprise_tenants`, and `fe_benchmark_v1.json` names match across tasks.
- **Review Focus:** All 5 failure modes are explicitly pinned to tests in Tasks 1, 3, 4, and 5.
- **Proportion:** Concise plan (~240 lines) without dumping full implementation bodies.
