# Phase FE-5 Design — 3-Tenant Live Demo Wiring, Expansion Eval Engine & RC Sign-Off

**Date:** 2026-12-09  
**Release:** `FE3` — `$0` AI Voice Agent, 3-Tenant Showcase & Sign-Off  
**Phase:** `FE-5` (6 tasks across Sprints `FE-5.1-A` and `FE-5.1-B` in `todo.md`)  
**Baseline:** `main` @ `0b085eb` (Alembic head `027_voice_sessions_and_escalations`, no new migration)  
**Status:** Ready for User Approval (Builder Check Passed)

---

## 1. Intent & Why

Phases `FE-0` through `FE-4` are complete and merged on `main`: Platform Superadmin Governance (`FE-0`/`FE-1`), Knowledge Gap Loop (`FE-2`), Pluggable Shopify Connector (`FE-3`), and Dual-Channel `$0` AI Voice Agent (`FE-4`). However, the 3-tenant enterprise seeder (`seed_enterprise_tenants.py`), the 3 standalone `demo-sites/`, the deployment compose/runbooks, and the CI evaluation gate still only cover `CE-0`–`CE-5`.

Phase `FE-5` closes Release `FE3` by:
1. Extending `seed_enterprise_tenants.py` (`--profile rich`) to provision NorthStar's deterministic Shopify SQLite warehouse, `VoiceConfig` across all 3 widgets, and sample `KnowledgeGap`, `VoiceCallSession`/`VoiceCallTurn`, `SupportEscalation`, and `PlatformAuditLog` rows.
2. Updating the 3 `demo-sites/` (`CloudPulse`, `NorthStar`, `MedVista`) and `Alt+D` `DemoGuideDrawer.tsx` with interactive Voice `"Call Support"`, Shopify order-lookup, and strict-privacy voice scripts.
3. Updating `DEMO_TENANT_WEBSITES.md` and `PROD_DEMO_SEEDING_ZERO_COST.md`, plus forwarding `FE-3`/`FE-4` env vars in `docker-compose.prod.yml` so production containers receive them.
4. Authoring a deterministic `$0` expansion benchmark (`tests/fixtures/fe_benchmark_v1.json`, 40+ golden cases) and runner (`backend/scripts/run_expansion_evals.py --tier ci-offline`), wiring it into `.github/workflows/ci-cd.yml`, adding 3-tenant concurrency stress tests (`tests/test_fe5_expansion_e2e.py`), and publishing `docs/reports/fe_expansion_signoff.md`.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **`FE-5.1-A-T01` (Rich 3-Tenant Seeding):**
  - Add `backend/scripts/ce_demo_data/expansion_seed.py` invoked by `seed_enterprise_tenants.py` when `resolved_profile == "rich"` (keeping `--profile ci` fast and unchanged for `run_core_evals.py` and `run_ce0_baseline.py`).
  - Provision NorthStar's deterministic Shopify SQLite warehouse (`./data/sqlite_dbs/shopify_t{tenant_id}_{conn_id}.db` via `ShopifyConnector` + `ConnectorWarehouseManager` using `tests/fixtures/shopify/northstar_store.json`), register `DatabaseConnection` + `ConnectorInstallation` + `ConnectorSyncRun`, and set `WidgetKey.allow_connector_tools=True`.
  - Configure `VoiceConfig` on all 3 widgets (`CloudPulse`, `NorthStar`, `MedVista`) with `enabled=True`, `web_voice_enabled=True`, tenant-tailored `greeting_text` and `voice_name`, and `twilio_enabled=False` by default.
  - Seed idempotent sample expansion rows: PII-scrubbed `KnowledgeGap` rows (NorthStar return-window gap + MedVista scrubbed gap), `VoiceCallSession` + `VoiceCallTurn` rows (CloudPulse `gemini_live` + MedVista `cascaded_zero_cost`), `SupportEscalation` + `SupportEscalationMessage` row (CloudPulse), and `PlatformAuditLog` row (Superadmin operator action).
  - Ensure `_purge_tenant()` cleans up all `FE-0`–`FE-4` tenant-scoped rows and local Shopify SQLite warehouse files so `--reset` is 100% idempotent, and extend `verify_enterprise_tenants(db, profile="rich")` to assert the seeded expansion artifacts.
- **`FE-5.1-A-T02` (3 Demo Sites & `DemoGuideDrawer.tsx`):**
  - Update `demo-sites/{cloudpulse,northstar,medvista}/src/App.tsx` and `DemoGuideDrawer.tsx` (`Alt+D`) with `"Call Support"` voice test scripts, NorthStar dual-factor order-lookup prompts (`#1001` + `alice@northstar.example`, stock checks for `Trail Backpack` / `Alpine Shell Jacket`), and MedVista `strict_privacy_mode` cascaded voice & PII-scrubbing notes.
  - Verify all 3 `demo-sites/` build cleanly (`npm --prefix demo-sites/<site> run build`).
- **`FE-5.1-A-T03` (Runbooks & Prod Compose Env Forwarding):**
  - Update `docs/setup/DEMO_TENANT_WEBSITES.md` and `docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md` with Twilio `dev-phone`, Shopify Partner Dev Store / Custom App `shpat_`, and Superadmin Console demo runbooks.
  - Forward FE-3 (`CONNECTORS_SHOPIFY_ENABLED`, `SHOPIFY_API_KEY`, `SHOPIFY_API_SECRET`, `SHOPIFY_API_VERSION`, `SHOPIFY_FIXTURE_MODE`) and FE-4 (`VOICE_AGENT_ENABLED`, `VOICE_PRIMARY_ENGINE`, `TWILIO_VOICE_ENABLED`, `TWILIO_AUTH_TOKEN`) env vars in `docker-compose.prod.yml` (`api` and `worker` where relevant) and add regression assertions in `tests/test_cloud_deployment_configs.py`.
- **`FE-5.1-B-T01` (`$0` Expansion Benchmark & Runner):**
  - Author `tests/fixtures/fe_benchmark_v1.json` (40+ golden expansion cases covering all Section 10 gates) and `backend/scripts/run_expansion_evals.py --tier ci-offline` emitting a structured JSON summary with `gate_failures: []` (exit `0` on pass, `1` on failure, CWD-independent).
- **`FE-5.1-B-T02` (CI Gate & 3-Tenant Concurrency Stress Tests):**
  - Wire `python backend/scripts/run_expansion_evals.py --tier ci-offline` into `.github/workflows/ci-cd.yml` alongside `run_core_evals.py --tier ci-offline`.
  - Author `tests/test_fe5_expansion_e2e.py` verifying concurrent 3-tenant isolation across Superadmin, Knowledge Gaps, Shopify warehouse/tools, and Voice sessions (`0` cross-tenant bleed).
- **`FE-5.1-B-T03` (Full Verification & RC Sign-Off):**
  - Execute full repo verification (`alembic heads`, rich seeding, core evals, expansion evals, `pytest tests/test_fe*.py -q`, `npm run typecheck`, `npm test`, `npm run build`, `npm run build:widget`, all 3 demo-site builds, `trail.cmd check`), publish `docs/reports/fe_expansion_signoff.md`, update `AGENTS.md`, `CHANGELOG.md`, and archive FE-5 tasks in `todo.md`.

### Non-Goals & Anti-Goals
- **No new Alembic migration:** Schema stays at head `027_voice_sessions_and_escalations`.
- **No live network or paid API calls in CI:** `run_expansion_evals.py --tier ci-offline` and `tests/test_fe5_expansion_e2e.py` must run 100% offline at `$0`.
- **No slowdown to `--profile ci`:** `run_core_evals.py` and `run_ce0_baseline.py` continue using the default `ci` profile without extra Shopify/Voice rows unless requested.
- **No production deploy execution:** The user will apply production `.env` and container updates after release.

---

## 3. Constraints

- **Alembic:** Single linear head `027_voice_sessions_and_escalations` verified via `python -m alembic -c backend/alembic.ini heads`.
- **SQLite Sandbox (`NR-1.2-A`) & Fernet:** Connector SQLite warehouses must reside strictly inside `./data/sqlite_dbs/` (resolved relative to repo root / CWD-safe), and standalone scripts must call `load_dotenv("backend/.env")` before importing `crypto_service`.
- **Widget Focus-Restore Invariant:** `src/widget/ui/WidgetApp.tsx` must not be broken or regressed (only demo-sites and docs/tests are modified in FE-5).
- **Prod Compose Invariants (`tests/test_cloud_deployment_configs.py`):** No duplicate YAML keys, no local-only services (`postgres`/`redis`/`minio`), `STORAGE_BACKEND=s3`, and `hf_cache` volume preserved.
- **CI Windows/Linux Compatibility:** All scripts and tests must be CWD-independent and run cleanly on both Windows dev (`main_trail_sync_latest`) and Ubuntu CI (`ubuntu-latest`).

---

## 4. Approaches Considered & Selected

| Approach | Summary | Decision |
|---|---|---|
| **A. Modular `expansion_seed.py` + Data-Driven `run_expansion_evals.py` + Compose Env Forwarding** | Extract rich FE-5 seeding into `backend/scripts/ce_demo_data/expansion_seed.py` called from `seed_enterprise_tenants(profile="rich")`; build `tests/fixtures/fe_benchmark_v1.json` (40+ cases) + `run_expansion_evals.py --tier ci-offline` mirroring `run_core_evals.py`; forward FE-3/FE-4 env vars in `docker-compose.prod.yml`. | **Selected** — keeps `seed_enterprise_tenants.py` modular, lets `run_expansion_evals.py` reuse the exact expansion fixtures, and ensures production containers receive FE-3/FE-4 flags. |
| **B. Inline Seeding + Pytest-Wrapper Eval Runner** | Put all FE-5 seeding inline inside `seed_enterprise_tenants.py` and make `run_expansion_evals.py` shell out to `pytest tests/test_fe*.py`. | **Rejected** — bloats `seed_enterprise_tenants.py` (~1,100 lines) and couples Section 10 benchmark gates to pytest test names instead of a data-driven fixture. |

---

## 5. Architecture & Concrete Contracts

### 5.1 Modular Expansion Seeder (`backend/scripts/ce_demo_data/expansion_seed.py`)
- **Public Entrypoint:** `seed_expansion_artifacts(db, *, tenants_by_slug: Dict[str, Tenant], widget_keys_by_slug: Dict[str, WidgetKey], admin_users_by_slug: Dict[str, User], superadmin_user: Optional[User], sqlite_dir: Path) -> Dict[str, Any]`
  - **NorthStar Shopify Warehouse:** Uses `load_northstar_fixture()`, `ConnectorWarehouseManager(base_dir=sqlite_dir)`, and `ShopifyConnector` (`sync_initial` with `NorthStarFixtureTransport`) to populate `shopify_t{tenant_id}_{conn_id}.db`, create/update `ConnectorInstallation(provider="shopify", external_account_id="northstar.myshopify.com", status="active")`, `ConnectorSyncRun(sync_type="initial", status="completed", records_synced=...)`, linked `DatabaseConnection`, and set `widget_keys_by_slug["northstar"].allow_connector_tools = True`.
  - **VoiceConfig (all 3 widgets):** Upserts `VoiceConfig` for `cloudpulse`, `northstar`, and `medvista` (`enabled=True`, `web_voice_enabled=True`, `twilio_enabled=False`, tenant-specific `greeting_text` and `voice_name`).
  - **Sample Expansion Rows:**
    - `KnowledgeGap`: 1 open public gap for `northstar` (return-window question, `source_channel="widget"`) and 1 PII-scrubbed gap for `medvista` (`source_channel="voice"`, masked `[EMAIL]`/`[SSN]`).
    - `VoiceCallSession` + `VoiceCallTurn`: 1 completed/escalated `web` session (`provider_engine="gemini_live"`) for `cloudpulse` and 1 completed `web` session (`provider_engine="cascaded_zero_cost"`) for `medvista`, all turn transcripts PII-masked.
    - `SupportEscalation` + `SupportEscalationMessage`: 1 `open` escalation linked to `cloudpulse`'s voice session with an initial `system` summary message.
    - `PlatformAuditLog`: 1 sample Superadmin audit record targeting `cloudpulse` (e.g., `action="seed_verify"` or `"quota_review"`, non-empty `reason`, zero tenant content).
- **`_purge_tenant()` & `verify_enterprise_tenants(db, profile="rich")` (`backend/scripts/seed_enterprise_tenants.py`):**
  - `_purge_tenant()` deletes `SupportEscalationMessage`, `SupportEscalation`, `VoiceCallTurn`, `VoiceCallSession`, `VoiceConfig`, `ConnectorWebhookEvent`, `ConnectorSyncRun`, `ConnectorInstallation`, `KnowledgeGap`, `TenantQuotaOverride`, and `PlatformAuditLog` rows for `tid`, and removes any `shopify_t{tid}_*.db` files in `data/sqlite_dbs/`.
  - `verify_enterprise_tenants(db, profile="rich")` asserts `VoiceConfig` exists on all 3 widgets, `NorthStar` has an active Shopify `ConnectorInstallation` + `allow_connector_tools=True`, and each seeded expansion table has expected minimum counts.

### 5.2 Expansion Benchmark & Runner (`tests/fixtures/fe_benchmark_v1.json`, `backend/scripts/run_expansion_evals.py`)
- **Fixture (`tests/fixtures/fe_benchmark_v1.json`):** `>= 40` golden cases partitioned across 6 categories matching Section 10 of `docs/feature_expansion_pathway.md`:
  1. `superadmin_authority_privacy` (8 cases): `403` for tenant Admin on `/api/admin/*`, `422` on missing `reason`, `PlatformAuditLog` creation, zero tenant chat/SQL/BYOK content in responses.
  2. `suspended_tenant_kill_switch` (6 cases): `403 TENANT_SUSPENDED` across Dashboard API, API key auth, Widget `/session` & `/chat`, Voice WS, and Shopify webhook.
  3. `knowledge_gap_loop` (7 cases): PII scrubbing (`0%` raw email/SSN/phone/card), normalized clustering, and closed-loop `"Add to Knowledge Base"` (`public` vs `internal` retrieval isolation).
  4. `shopify_connector_and_tools` (8 cases): `ECOMMERCE_TEMPLATE` KPI parity (`Total Revenue`, `Orders`, `AOV`, `Active Customers`) on NorthStar warehouse, HMAC-SHA256 `401` reject, `X-Shopify-Webhook-Id` replay idempotency, dual-factor `lookup_order` + 3-strike lockout, and `check_product_stock`.
  5. `voice_barge_in_and_privacy` (7 cases): `8 kHz μ-law ↔ 16 kHz PCM` codec round-trip, `<= 250ms` barge-in stream cancellation, `strict_privacy_mode=True` (`MedVista`) blocking free-tier Gemini Live, and `WidgetKeyDocument` public RAG isolation.
  6. `human_escalation_handoff` (4 cases): `escalate_to_human` creating `SupportEscalation` + `email_service.send_email()` + TwiML `<Dial>` / Widget takeover payload.
- **Runner (`backend/scripts/run_expansion_evals.py`):**
  - CLI: `--tier {ci-offline}` (default `ci-offline`), `--benchmark <path>`, `--output <path>`.
  - Initializes an isolated temporary SQLite DB + `data/sqlite_dbs/` (or temp dir), runs `seed_enterprise_tenants(..., profile="rich")`, executes all 40+ cases offline with `$0` external calls, computes Section 10 metrics via `evaluate_expansion_gates(summary)`, prints JSON summary, and exits `0` iff `gate_failures == []`.

### 5.3 CI & 3-Tenant Concurrency Stress Tests (`.github/workflows/ci-cd.yml`, `tests/test_fe5_expansion_e2e.py`)
- **`.github/workflows/ci-cd.yml`:** Add step `Run Expansion CI offline eval gate ($0)` running `python backend/scripts/run_expansion_evals.py --tier ci-offline` in `backend-ci` immediately after `run_core_evals.py --tier ci-offline`.
- **`tests/test_fe5_expansion_e2e.py`:** Concurrent `ThreadPoolExecutor` / `asyncio.gather` stress tests across `CloudPulse`, `NorthStar`, and `MedVista` verifying:
  - Simultaneous NorthStar Shopify `lookup_order` / `check_product_stock` + CloudPulse/MedVista RAG/Voice sessions produce `0` cross-tenant bleed.
  - Suspending one tenant (`CloudPulse`) immediately blocks its Widget/API/Voice calls while `NorthStar` and `MedVista` continue unaffected.
  - Concurrent Knowledge Gap captures & resolves stay isolated per tenant.

### 5.4 Demo Sites, Runbooks & Prod Compose
- **`demo-sites/{cloudpulse,northstar,medvista}/src/{App.tsx,components/DemoGuideDrawer.tsx}`:** Update `DEMO_PROMPTS` and drawer badge/tips to include `"Call Support"` voice prompts, NorthStar `#1001` + `alice@northstar.example` order-lookup prompts, and MedVista `strict_privacy_mode` cascaded voice & PII-scrubbing notes.
- **`docker-compose.prod.yml`:** Forward `CONNECTORS_SHOPIFY_ENABLED`, `SHOPIFY_API_KEY`, `SHOPIFY_API_SECRET`, `SHOPIFY_API_VERSION`, `SHOPIFY_FIXTURE_MODE`, `VOICE_AGENT_ENABLED`, `VOICE_PRIMARY_ENGINE`, `TWILIO_VOICE_ENABLED`, and `TWILIO_AUTH_TOKEN` to `api` (and `CONNECTORS_SHOPIFY_ENABLED`, `SHOPIFY_API_VERSION`, `SHOPIFY_FIXTURE_MODE` to `worker`).
- **`docs/setup/DEMO_TENANT_WEBSITES.md` & `docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md`:** Document `--profile rich`, Twilio `dev-phone`, Shopify Partner Dev Store / `shpat_`, and Superadmin Console demo steps.

---

## 6. Left to the Builder
- Exact copy of seeded sample `KnowledgeGap`, `VoiceCallSession`, `SupportEscalation`, and `PlatformAuditLog` rows in `expansion_seed.py`.
- Exact helper decomposition and JSON schema field naming inside `run_expansion_evals.py` and `fe_benchmark_v1.json` (as long as all Section 10 gates and `gate_failures: []` are reported).
- Exact Tailwind layout of the new prompt badges/notes inside `DemoGuideDrawer.tsx`.
