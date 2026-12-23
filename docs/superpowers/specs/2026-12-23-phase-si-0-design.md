# Phase SI-0 Design — Post-`v1.10.3` Baseline Probes, `BaseConnector` v2 Contract & 3-Vertical Fixtures

**Date:** 2026-12-23  
**Release / Phase:** `SI-R1` / Phase `SI-0` (`SI-0.1-A`, `SI-0.1-B`)  
**Pathway reference:** [`docs/strategic_integrations_expansion_pathway.md`](../../strategic_integrations_expansion_pathway.md#phase-si-0)  
**Baseline:** `61b4f87` (`origin/main`, Alembic head `032_billing_sandbox_and_walkthrough`, zero DB migrations)  
**Status:** Approved

---

## Intent & Why

Phase `SI-0` establishes the backward-compatible contract layer, reproducible offline gap probes, 3-vertical testbed fixtures, and versioned 110-case golden benchmark required before implementing `SI-1`–`SI-6` (OAuth MCP, BYOK regression matrix, ONNX INT8 retrieval runtime, cloud warehouses, RLS/CLS, governed actions, messaging channels, live ACL knowledge sync, and embeddable BI SDK).

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Add runtime-checkable `Protocol` mixins and typed dataclasses to `backend/services/connectors/base.py` without modifying `BaseConnector`, `SyncResult`, `ToolResult`, or `ShopifyConnector`.
  - Provide deterministic `< 5s` offline probes documenting `SI-I01`–`SI-I19` baseline gaps (`tests/test_si0_baseline_probes.py`).
  - Verify legacy v1 + v2 mixin registration and capability detection in `tests/test_si0_connector_v2_contract.py`.
  - Extend `backend/scripts/seed_enterprise_tenants.py` with `--profile si-expansion` built on the fast `ci` base plus deterministic sidecar JSON fixtures under `<data_dir>/si_expansion/`.
  - Author the 110-case versioned benchmark `tests/fixtures/si_expansion_benchmark_v1.json` and validate idempotency, tenant isolation, and schema integrity in `tests/test_si0_seed_profile.py`.
- **Non-Goals:**
  - Implementing any `SI-1`–`SI-6` runtime feature (MCP routes, warehouse drivers, RLS AST compiler, action engine, channel webhooks, ONNX model swap, or `bm25s`).
  - Adding database migrations (stays strictly on Alembic head `032_billing_sandbox_and_walkthrough`).
- **Anti-Goals:**
  - Breaking `FE-3` `ShopifyConnector` or `ConnectorRegistry` contracts.
  - Coupling `--profile si-expansion` to the heavy `--profile rich` showcase builder (which would threaten the `< 15s` local seed target).
  - Introducing network or live-LLM dependencies into `SI-0` tests.

## Approaches Considered

1. **Chosen — Optional `@runtime_checkable` `Protocol` mixins + `ci`-based sidecar JSON fixtures:** Leaves `BaseConnector`'s 6 abstract methods untouched so `ShopifyConnector` stays green unchanged, and layers lightweight JSON fixtures onto the fast `ci` seed profile with zero DB migrations.
2. **Rejected — Adding new `@abstractmethod`s directly to `BaseConnector`:** Breaks `ShopifyConnector` and every existing v1 connector subclass.
3. **Rejected — Layering `si-expansion` on top of `--profile rich`:** Couples `SI-0` to heavy showcase modules and risks exceeding the `< 15s` local seed budget.

## Design Decisions

### 1. `BaseConnector` v2 Contract (`backend/services/connectors/base.py`)
- Preserves `SyncResult`, `ToolResult`, and `BaseConnector` unchanged.
- Adds dataclasses: `ActionSpec`, `ActionExecutionOutcome`, `KnowledgeDeltaResult`, `CostEstimateResult`.
- Adds `@runtime_checkable` `Protocol` mixins:
  - `ActionCapableConnector` (`list_action_specs`, `execute_action`)
  - `KnowledgeSyncCapableConnector` (`sync_knowledge_delta`, `list_acl_principals`)
  - `WarehouseCostEstimator` (`estimate_query_cost`)

### 2. Offline Baseline Gap Probes (`tests/test_si0_baseline_probes.py`)
- Lightweight module/model/source inspections and deterministic in-memory simulations (no heavy `TestClient` boot), keeping total runtime `< 5s`.
- Covers `SI-I01` (no RLS AST injection), `SI-I02` (no warehouse cost guard hook), `SI-I03` (no action idempotency ledger), `SI-I04` (no chunk `acl_principals_json`), `SI-I05` (no `/api/mcp` routes), `SI-I15` (`bm25.pkl` pickle serialization), `SI-I16` (`all-MiniLM-L6-v2` 256-token boundary / `text-embedding-004` default), and `SI-I18` (`2%`-selectivity ACL post-filter starvation).

### 3. `--profile si-expansion` Fixtures (`backend/scripts/ce_demo_data/si_expansion_seed.py`)
Writes 6 deterministic JSON files under `<data_dir>/si_expansion/`:
1. `rls_subject_attributes.json` (`cloudpulse` `region`, `medvista` `clinic_id` + CLS columns `compensation`, `ssn`)
2. `warehouse_explain_plans.json` (Snowflake, BigQuery, ClickHouse safe vs. over-cap cost plans)
3. `snowflake_250_table_catalog.json` (250 unique abbreviated tables for Track A `CloudPulse`)
4. `crm_ticketing_mock_stores.json` (`northstar` Zendesk, Jira, HubSpot mock records)
5. `knowledge_acl_fixtures.json` (500 synthetic chunks; 10 / `2.0%` `group:executive` + 490 `group:engineering`/`group:sales`, plus `medvista` HIPAA ACL entries)
6. `embed_analytics_keys.json` (non-secret `cloudpulse` `ek_live_cloudpulse_acme_demo` sample metadata)

### 4. 110-Case Expansion Benchmark (`tests/fixtures/si_expansion_benchmark_v1.json`)
| Category | Prefix | Count |
|---|---|---:|
| `mcp_oauth_rbac` | `SI-MCP` | 15 |
| `warehouse_cost_guard` | `SI-WH` | 15 |
| `rls_cls_ast_bypass` | `SI-RLS` | 20 |
| `governed_action_hitl` | `SI-ACT` | 15 |
| `channel_hmac_replay` | `SI-CH` | 10 |
| `source_acl_rag` | `SI-ACL` | 15 |
| `long_table_parent_child_rag` | `SI-RAG` | 10 |
| `abbreviated_warehouse_schema_linker` | `SI-SL` | 10 |
| **Total** | | **110** |

## Verification Gates
- `python -m pytest tests/test_si0_baseline_probes.py -q` (`< 5s`)
- `python -m pytest tests/test_si0_connector_v2_contract.py tests/test_si0_seed_profile.py -q`
- `python -m pytest tests/test_fe3_shopify_connector.py -q`
- `python -m pytest tests/test_ce0_enterprise_seed.py -q`
- Benchmark JSON count assertion (`assert len(d['cases']) == 110`)
- `python backend/scripts/seed_enterprise_tenants.py --mode local --profile si-expansion --reset --skip-embeddings` (`ok: true`, `< 15s`)
- `trail.cmd check --base origin/main`
