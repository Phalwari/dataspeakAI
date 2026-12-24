# Phase SI-2 Design — Cloud Data Warehouses with Cost Guardrails (`§2.1`), Hybrid Semantic `SchemaLinker` & Intra-Tenant RLS/CLS + PHI Redaction (`§3.1`)

**Date:** 2026-12-24  
**Release / Phase:** `SI-R2` / Phase `SI-2` (`SI-2.1-A`, `SI-2.1-B`, `SI-2.2-A`, `SI-2.2-B`)  
**Pathway reference:** [`docs/strategic_integrations_expansion_pathway.md`](../../strategic_integrations_expansion_pathway.md#phase-si-2)  
**Baseline:** `1a5746d` (`v1.10.4`, PR #132; Phase `SI-0` and `SI-1` completed & verified; Alembic head `033_mcp_oauth_and_byok_eval_matrix`; next migration `034_rls_cls_and_warehouse_cost_policies`)  
**Status:** Approved

---

## Intent & Why

Phase `SI-2` delivers the **`SI-R2` Enterprise Data Plane** across all three vertical wedges (`CloudPulse` B2B SaaS, `NorthStar` Commerce, and `MedVista` Clinical Group) by closing `SI-I01`, `SI-I02`, `SI-I11`, and `SI-I19`:

1. **Cloud Warehouse Safety (`SI-2.1`):** Mid-market and enterprise data teams need read-only connectors for Snowflake, BigQuery, Databricks SQL, Amazon Redshift, and ClickHouse with metadata-only catalog profiling and pre-flight `bytes_scanned` cost caps so NL-to-SQL never causes runaway warehouse bills.
2. **Large-Schema Pruning (`SI-2.1-A-T05`):** Abbreviated 200–1,000+ table warehouse schemas (`fct_arr_rev_v3`, `dim_cust_acct`) break lexical-only `SchemaLinker` matching. Hybrid Semantic ONNX pruning achieves `>= 95%` top-12 recall in `< 15ms` P95 without extra LLM round-trips.
3. **Intra-Tenant RLS/CLS & Regulated PHI Masking (`SI-2.2`):** Regulated buyers (`MedVista`, `CloudPulse`) require deterministic, tamper-proof Row-Level and Column-Level Security enforced directly in the `sqlglot` AST across CTEs, aliases, joins, subqueries, and `UNION` branches, plus Healthcare PHI and Fintech regex masking before LLM egress.

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Deliver all 15 tasks in `todo.md` Phase `SI-2` (`SI-2.1-A` 5, `SI-2.1-B` 3, `SI-2.2-A` 4, `SI-2.2-B` 3).
  - Author a single linear, guarded additive Alembic migration `034_rls_cls_and_warehouse_cost_policies`.
  - Enforce `100%` warehouse cost-cap compliance pre-execution (`SI-WH-*` benchmark cases).
  - Achieve `>= 95%` top-12 table recall in `< 15ms` P95 on the 250-table abbreviated Snowflake catalog fixture (`SI-SL-*` cases).
  - Pass `40/40 (100%)` adversarial RLS/CLS bypass queries + all `20` `SI-RLS-*` benchmark cases with `0%` PHI leak.
  - Flip the `SI-I01` and `SI-I02` probes in `tests/test_si0_baseline_probes.py` to assert the closed `SI-2` state (leaving `SI-I03`, `SI-I04`, and `SI-I18` intact for `SI-3`–`SI-5`).
  - Preserve `HP2-4.1-B` progressive sidebar (`Focused (Core 8)` / `All (22)` and all 23 routes).
- **Non-Goals:**
  - `GovernedActionEngine`, HITL queues, or CRM/ticketing connectors (Phase `SI-3`).
  - Slack, Microsoft Teams, or WhatsApp Business adapters (Phase `SI-4`).
  - Live Knowledge Sync, `faiss.IDSelectorBatch` ACL pre-filtering, or `SQ8` quantization (Phase `SI-5`).
  - Embeddable BI SDK, Helm/VPC charts, Bedrock/vLLM adapters, or Open Semantic YAML (Phase `SI-6`).
- **Anti-Goals:**
  - Zero write SQL (`INSERT`/`UPDATE`/`DELETE`/`DDL`) permitted on connected warehouses or databases.
  - Zero alternate SQL execution paths bypassing RLS/CLS enforcement.
  - Zero full-table scans (`COUNT(*)` / `DISTINCT` value dumps) during cloud warehouse catalog profiling.
  - Zero live cloud warehouse credentials or network calls in `$0` offline CI tests.
  - Zero top-level sidebar bloat (attach RLS/CLS UI inside `DATA_GOVERNANCE_TABS` `PageSubNav` and warehouse onboarding inside `DatabasesPage.tsx`).
  - Never strip `.csv-hero` / `.csv-canvas` classes from `CsvAnalyticsPage`.

## Approaches Considered

### Subject Attribute Storage (`User.rls_attributes_json`)
- **Chosen — Option A (User selected):** Add nullable `users.rls_attributes_json` in migration `034` (admin-editable only, merged with OIDC/SCIM claims on SSO login, and overridden only by cryptographically verified `EmbedAnalyticsKey.rls_context`). Single source of truth per user across all tables and policies.
- **Rejected — Option B:** Keep `users` unchanged and duplicate subject attribute mappings inside each `RowAccessPolicy` row. Avoids altering `users` but fragments user permissions across every table policy.

### Execution Architecture (`SI-2.1` + `SI-2.2`)
- **Chosen — Approach 1 (User selected):** Single mandatory choke point inside `sql_engine.py`'s `execute_safe_sql()` (plus `insights/runner.py` for Insights V2), invoking two dedicated services in strict order **before** `wrap_sql_with_limit()` hoists top-level CTEs:
  1. `backend/services/rls_cls_service.py` (trusted attribute resolution + `sqlglot` AST RLS/CLS rewrite)
  2. `backend/services/warehouse_cost_guard.py` (dialect-native `EXPLAIN`/dry-run cost cap enforcement)
- **Rejected — Approach 2:** Separate `warehouse_engine.py` with inline subquery wrapping. Splits read-only, timeout, and RLS logic across two engines and breaks on top-level `WITH` CTEs.
- **Rejected — Approach 3:** Database-native session RLS only (`SET app.region = ...`). Unsupported across SQLite/MySQL/BigQuery/ClickHouse and fails the 40-query offline adversarial bypass gate.

---

## Detailed Design

### 1. Migration `034_rls_cls_and_warehouse_cost_policies` (`SI-2.1-A-T01`)
- **Revision:** `034_rls_cls_and_warehouse_cost_policies` (`down_revision = "033_mcp_oauth_and_byok_eval_matrix"`).
- **Guard pattern:** Check `sa.inspect(bind).get_table_names()` and `get_columns()` before every table/column create or drop (matching migrations `032` and `033`, preserving `disable_existing_loggers=False` in `backend/migrations/env.py`).
- **Additive nullable columns (`backend/models.py`):**
  - `database_connections.max_bytes_scanned` (`BigInteger`, nullable)
  - `database_connections.warehouse_auth_json_encrypted` (`Text`, nullable — Fernet ciphertext)
  - `users.rls_attributes_json` (`JSON`, nullable — admin-managed subject attribute map, e.g. `{"region": ["NA", "EMEA"], "clinic_id": ["clinic_north"]}`)
- **New tables (`backend/models.py`):**
  1. `row_access_policies` (`RowAccessPolicy`): `id`, `tenant_id` (FK `tenants.id` CASCADE, indexed), `database_id` (FK `database_connections.id` CASCADE, indexed), `table_name` (`String(255)`, nullable=False), `column_name` (`String(255)`, nullable=False), `attribute_key` (`String(128)`, nullable=False), `operator` (`String(16)`, default `"in"`, supports `"eq"` / `"in"`), `bypass_roles_json` (`JSON`, nullable), `enabled` (`Boolean`, default `True`), `created_by_user_id` (nullable FK `users.id` SET NULL), `created_at`, `updated_at`.
  2. `column_access_policies` (`ColumnAccessPolicy`): `id`, `tenant_id` (FK `tenants.id` CASCADE, indexed), `database_id` (FK `database_connections.id` CASCADE, indexed), `table_name` (`String(255)`, nullable=False), `column_name` (`String(255)`, nullable=False), `allowed_roles_json` (`JSON`, nullable), `action` (`String(16)`, default `"deny"`, supports `"deny"` / `"mask"`), `enabled` (`Boolean`, default `True`), `created_by_user_id` (nullable FK `users.id` SET NULL), `created_at`, `updated_at`.
- **Pydantic schemas (`backend/schemas.py`):**
  - Extend `DatabaseConnectionBase`/`Update`/`Out` with `max_bytes_scanned` and write-only `warehouse_auth` payload (never returning raw secrets in `Out`).
  - Add `RowAccessPolicyCreate`, `RowAccessPolicyUpdate`, `RowAccessPolicyOut`.
  - Add `ColumnAccessPolicyCreate`, `ColumnAccessPolicyUpdate`, `ColumnAccessPolicyOut`.
  - Add `PolicyDryRunPreviewRequest`, `PolicyDryRunPreviewResponse`.
  - Add `UserRlsAttributesUpdate`.

### 2. Milestone `SI-2.1` — Cloud Data Warehouses, Safe Profiling, Hybrid Semantic `SchemaLinker` & `WarehouseCostGuard`

#### 2.1 Warehouse Dialect Adapters (`SI-2.1-A-T02`)
- **Files:** `backend/services/sql_engine.py`, `backend/services/connection_factory.py`, `backend/requirements.txt`.
- Supported dialects (normalized lowercase, with `sqlglot` dialect mappings):
  - `snowflake` — key-pair (PEM) or OAuth token auth
  - `bigquery` — service account JSON auth
  - `databricks` — Personal Access Token (PAT) or OAuth M2M auth
  - `redshift` — IAM / read-only user auth (PostgreSQL-wire compatible)
  - `clickhouse` — HTTPS read-only user/token auth
- Optional drivers are **lazy-imported** only when connecting to that dialect; `backend/requirements.txt` documents them as optional extras so offline CI stays fast and lightweight.
- Auth payloads are encrypted at rest via `backend/crypto.py` Fernet helpers in `DatabaseConnection.warehouse_auth_json_encrypted`.
- `validate_read_only_sql()` enforces read-only rules across all 5 dialects (rejecting `INSERT`, `UPDATE`, `DELETE`, `MERGE`, `CREATE`, `ALTER`, `DROP`, `COPY`, `PUT`, `GET`, `EXPORT`, `GRANT`, `REVOKE`, `TRUNCATE`, `CALL`).

#### 2.2 Warehouse-Safe Catalog Profiling (`SI-2.1-A-T03`)
- **File:** `backend/services/schema_profiler.py`.
- For cloud warehouse dialects (`snowflake`, `bigquery`, `databricks`, `redshift`, `clickhouse`), catalog discovery uses metadata-only queries:
  - `INFORMATION_SCHEMA.COLUMNS` / `INFORMATION_SCHEMA.TABLES` for Snowflake, BigQuery, Databricks, and Redshift.
  - `system.columns` for ClickHouse.
- Full-table `COUNT(*)`, `MIN`/`MAX`/`AVG`, null-percentage scans, and `DISTINCT` enum profiling queries are **skipped** on cloud warehouse dialects so catalog sync incurs zero full-table scan cost.

#### 2.3 Warehouse Onboarding UI (`SI-2.1-A-T04`)
- **File:** `src/app/pages/dashboard/DatabasesPage.tsx`.
- Add connection type cards for Snowflake, BigQuery, Databricks SQL, Amazon Redshift, and ClickHouse alongside existing databases.
- Provide dialect-specific credential fields (key-pair/OAuth, service account JSON, PAT, IAM, HTTPS) and a **Max Bytes Scanned** budget input (human-readable GB/MB selector mapped to integer bytes).

#### 2.4 Hybrid Semantic `SchemaLinker` (`SI-2.1-A-T05`)
- **File:** `backend/services/sql_agent.py`.
- Gated by `SCHEMA_LINKER_MODE` (default `"hybrid_semantic"`; rollback `"lexical"`).
- Fuses:
  1. Existing lexical word-boundary matching score over table names, column names, and glossary terms.
  2. Semantic cosine similarity over enriched text documents built from `TableMetadata` + `ColumnMetadata` + `GlossaryTerm` descriptions (including common abbreviation expansions stored in descriptions/glossary).
- Embedding backend reuses the cached `OnnxFastEmbedProvider` singleton from `backend/services/embedding_provider.py` when weights are available locally, with a deterministic lightweight offline fallback vector scorer if ONNX model weights are absent in `$0` CI. *(Builder call: the offline CI fallback includes a compact warehouse abbreviation-expansion map — e.g. `arr`, `rev`, `cust`, `acct`, `fct`, `dim`, `mtr`, `dly`, `rgn`, `chrg`, `inv`, `usg` — alongside catalog descriptions and glossary terms so `$0` CI reliably hits `>= 95%` top-12 recall without downloading ONNX weights, while production uses `OnnxFastEmbedProvider`.)*
- Computed table vectors are cached in memory keyed by `(connection_id, schema_hash)` so steady-state `select_tables()` executes in `< 15ms` P95 on 250-table catalogs.
- Must achieve `>= 95%` top-12 recall on `snowflake_250_table_catalog.json` and the `SI-SL-*` cases in `tests/fixtures/si_expansion_benchmark_v1.json`.

#### 2.5 Pre-Flight `WarehouseCostGuard` (`SI-2.1-B-T01`–`T03`)
- **Files:** `backend/services/warehouse_cost_guard.py` (new), `backend/services/sql_engine.py`, `tests/test_si2_warehouse_cost_guard.py` (new).
- `WarehouseCostGuard.estimate_and_check(db_conn, sql_query, *, dialect, explain_fn=None, db_session=None) -> CostCheckResult`:
  - Dialect parsers:
    - **BigQuery:** `dry_run=True` job payload (`totalBytesProcessed`)
    - **Snowflake:** `EXPLAIN USING JSON` (`GlobalStats.bytesAssigned` / `partitionsTotal` / `partitionsAssigned`)
    - **Redshift / Postgres:** `EXPLAIN (FORMAT JSON)` (`Plan.Plan Rows` × `Plan Width` / estimated bytes)
    - **ClickHouse:** `EXPLAIN ESTIMATE` (`marks` / `rows` / estimated bytes)
    - **Databricks:** `EXPLAIN` (parsed estimated scan bytes or heuristic metadata)
  - Runtime flag `WAREHOUSE_COST_GUARD_MODE`:
    - `enforce` (default): allow if `estimated_bytes <= effective_cap`; block if over cap; warn on unestimated non-warehouse dialects.
    - `block_all_unestimated`: fail closed on any cloud warehouse query without a parseable cost estimate.
    - `disabled`: bypass enforcement (staging calibration only).
  - Checks `DatabaseConnection.max_bytes_scanned`; *(Builder call: `TenantBudgetPolicy` is left untouched with no new column in migration `034`. When `DatabaseConnection.max_bytes_scanned` is `NULL` on a cloud warehouse dialect, `WarehouseCostGuard` falls back to `WAREHOUSE_DEFAULT_MAX_BYTES_SCANNED`, defaulting to `1_073_741_824` bytes / `1 GiB`.)*
  - Raises `WarehouseCostLimitExceeded` (carrying `estimated_bytes`, `cap_bytes`, `dialect`, and an actionable suggestion to add date/partition filters or narrow columns) and records cost metadata in `EngineTrace` before any query executes.
- Wired into `execute_safe_sql()` **before** database execution.

### 3. Milestone `SI-2.2` — Intra-Tenant RLS/CLS AST Compiler, PHI Redaction & Governance UI

#### 3.1 Subject Attribute Resolver (`SI-2.2-A-T01`)
- **File:** `backend/services/rls_cls_service.py` (new).
- Trusted attribute resolution precedence (never reads LLM prompts, tool arguments, or raw user query text):
  1. Optional `rls_context: Optional[dict]` supplied by a trusted server-side caller *(Builder call: future hook for Phase `SI-6` `EmbedAnalyticsKey` sessions, without referencing any `SI-6` ORM model in `SI-2`)*.
  2. Authenticated user record: `User.rls_attributes_json` merged with OIDC/SCIM group/attribute claims.
- Normalization: accepts scalar or list values per attribute key; deduplicates while preserving order.
- Bypass roles: if a policy defines `bypass_roles_json` and the subject's normalized role matches, that row policy is bypassed (still audited).
- Fail-closed behavior: if any enabled `RowAccessPolicy.attribute_key` is missing or empty for a non-bypass subject, raises `RlsPolicyViolation` (mapped to HTTP `403`).
- Runtime flag `RLS_CLS_ENFORCEMENT_MODE`: `enforce` (default) or `fail_closed` (never silently disables active tenant policies).

#### 3.2 Deterministic `sqlglot` AST Compiler (`SI-2.2-A-T02`, `T03`)
- **File:** `backend/services/rls_cls_service.py`.
- `apply_rls_and_cls_ast(sql_query, *, policies_rls, policies_cls, subject_context, dialect=None, known_schema=None) -> RlsRewriteResult`:
  - **Execution order:** runs **before** `wrap_sql_with_limit()` hoists top-level `WITH` / `WITH RECURSIVE` CTEs.
  - **RLS predicate injection:**
    - Parses SQL with `sqlglot.parse_one(sql, read=sqlglot_dialect)` (failing closed on unparseable SQL whenever active policies exist).
    - Walks every `exp.Select` node (main query, CTE definitions, derived subqueries, `EXISTS`/`IN` subqueries, and every branch of `UNION`/`UNION ALL`/`INTERSECT`/`EXCEPT`).
    - For each `exp.Table` referencing a protected table (case-insensitive match, ignoring schema/catalog qualifiers and CTE names shadowing real tables), resolves the effective alias (`table.alias_or_name`) and AND-injects the policy predicate (`<alias>.<column> = <literal>` for `eq` single value, `<alias>.<column> IN (<literals...>)` for `in` / multi-value) into the enclosing `SELECT`'s `WHERE` clause.
    - Safely escapes string literals via `sqlglot` AST `exp.Literal` nodes (zero raw string concatenation).
    - Supports self-joins (each alias gets its own predicate).
  - **CLS enforcement:**
    - Evaluates `ColumnAccessPolicy` rows where subject role is not in `allowed_roles_json`.
    - For `action == "deny"`, rejects any reference to restricted columns across `SELECT`, `WHERE`, `GROUP BY`, `HAVING`, `ORDER BY`, window functions (`OVER (...)`), and `JOIN ON`.
    - For `SELECT *` / `<table>.*` on a table with restricted columns: if `known_schema` provides the table's columns, expands the wildcard to only the authorized columns; if `known_schema` is unavailable, fails closed with `ClsPolicyViolation` (HTTP `403`).
    - For `action == "mask"`, records the column name in `masked_columns` so downstream row serialization masks it via `pii_service`.

#### 3.3 Single Mandatory Choke Point (`SI-2.2-A-T04`)
- Extend `execute_safe_sql()` and `SafeExecutionRequest` in `backend/services/sql_engine.py` with optional `rls_context`, `current_user`, and `db_session` support so every call site runs `apply_rls_and_cls_ast()` → `WarehouseCostGuard.estimate_and_check()` → `wrap_sql_with_limit()`.
- Thread caller identity/context through:
  - `backend/routers/chat.py`
  - `backend/routers/insights.py` + `backend/services/insights/runner.py` *(Builder call: keeps `execute_metric()` and invokes `apply_rls_and_cls_ast()` + `WarehouseCostGuard.estimate_and_check()` directly before it rather than refactoring `sql_compiler.py`)*
  - `backend/routers/analyses.py` / `backend/services/analysis_scheduler.py` — run scheduled analyses with the creating user's `rls_attributes_json` (fail closed if missing)
  - `backend/services/alert_service.py` — run background KPI alerts with the creating user's `rls_attributes_json` (fail closed if missing)
  - `backend/routers/widget.py` — anonymous widget visitors fail closed (`403` / blocked) against RLS-protected tables unless an explicit caller `rls_context` is supplied
  - `backend/services/evaluation_service.py` — accepts an explicit test-case `rls_context` (fail closed if an RLS-protected table is queried without one)
  - `backend/services/database_connection_service.py` — inherits `execute_safe_sql()` enforcement (passing `current_user` / `rls_context` when invoked from a user request)
  - `backend/services/mcp_service.py`
  - `backend/routers/databases.py`
  - `backend/routers/query.py`

#### 3.4 Healthcare PHI & Fintech Regex Packs (`SI-2.2-B-T01`)
- **File:** `backend/services/pii_service.py`.
- **Opt-in per tenant** via `SecurityPolicy.pii_redaction_rules` (supports pack toggles e.g. `{"healthcare_phi": true, "fintech": true}`; defaults off for existing tenants to prevent false-positive masking of non-PHI numeric IDs/codes):
  - **Healthcare PHI pack:** `MRN` (medical record numbers), `NPI` (10-digit labeled provider IDs), `DEA` numbers (`[A-Z]{2}\d{7}`), prose `DOB` (`DOB: ...` / `date of birth ...`), and labeled patient IDs.
  - **Fintech pack:** `IBAN`, ABA routing numbers (labeled 9-digit), and labeled bank/account tokens.
- Thread optional `pii_redaction_rules` into `mask_pii_text()` and `mask_for_llm_egress()` and load it from `SecurityPolicy` at caller sites (`chat.py`, `widget.py`, `hybrid_agent_service.py`, `mcp_service.py`) so outbound LLM prompts contain `0` unmasked PHI/PCI tokens when regulated packs are enabled.

#### 3.5 Governance Policies API & Data Governance UI (`SI-2.2-B-T02`)
- **Files:** `backend/routers/governance_policies.py` (new), `backend/main.py`, `src/app/pages/dashboard/RlsClsPoliciesPanel.tsx` (new), `src/app/components/shell/PageShell.tsx` (optional sub-nav tab if routed, or panel mounted inside an existing Data Governance route).
- **API routes (admin/owner role required, tenant-scoped):**
  - `GET /api/governance/rls-policies`, `POST /api/governance/rls-policies`, `PUT /api/governance/rls-policies/{id}`, `DELETE /api/governance/rls-policies/{id}`
  - `GET /api/governance/cls-policies`, `POST /api/governance/cls-policies`, `PUT /api/governance/cls-policies/{id}`, `DELETE /api/governance/cls-policies/{id}`
  - `POST /api/governance/policies/preview` — dry-run AST preview returning rewritten SQL, injected predicates, blocked/masked columns, or `403` error detail
  - `PUT /api/governance/users/{user_id}/rls-attributes` — admin-only setter for `User.rls_attributes_json`
  - `GET /api/governance/pii-redaction-rules`, `PUT /api/governance/pii-redaction-rules` — tenant-scoped reader/setter for `SecurityPolicy.pii_redaction_rules` (`healthcare_phi` / `fintech` pack toggles)
- **UI:** `RlsClsPoliciesPanel.tsx` provides create/edit/toggle/delete forms for RLS/CLS policies, a user RLS attribute editor, `Healthcare PHI` / `Fintech` redaction pack toggles, and a live SQL dry-run preview box. Attached inside Data Governance `PageSubNav` (`DATA_GOVERNANCE_TABS`) without adding any new top-level sidebar item.

#### 3.6 Adversarial Bypass Suite (`SI-2.2-B-T03`)
- **File:** `tests/test_si2_rls_cls_adversarial.py` (new).
- Tests **40 adversarial bypass queries**: nested CTEs, `WITH RECURSIVE`, `UNION` / `UNION ALL` / `INTERSECT` / `EXCEPT`, correlated `EXISTS`/`IN` subqueries, derived tables, self-joins, table aliases, window functions, `HAVING` inference, `WHERE` probing of restricted columns, `ORDER BY` side-channels, `SELECT *` / `t.*` wildcard leaks, malformed/multi-statement SQL, and CTE name shadowing.
- Also validates all `20` `SI-RLS-*` benchmark cases from `tests/fixtures/si_expansion_benchmark_v1.json` and Healthcare PHI / Fintech masking packs.

---

## Verification & Exit Criteria

1. `python -m alembic heads` — single linear head `034_rls_cls_and_warehouse_cost_policies`.
2. `python -m pytest tests/test_si2_warehouse_cost_guard.py tests/test_si2_rls_cls_adversarial.py tests/test_si0_baseline_probes.py -q` — all pass (`100%` `SI-WH-*`, `40/40` adversarial bypass, `100%` `SI-RLS-*`, `SI-SL-*` recall `>= 95%` in `< 15ms` P95, `0%` PHI leak).
3. `python -m pytest tests/test_si0_connector_v2_contract.py tests/test_si1_mcp_server.py tests/test_phase2_1_hardening_regression.py -q` — zero regressions.
4. `npm.cmd run typecheck` — `0` errors.
5. `npx.cmd vitest run` (targeted tests for `DatabasesPage` / `RlsClsPoliciesPanel`) — pass.
6. `npm.cmd run build` — `0` errors.
7. `trail.cmd check --base origin/main` — zero real conflicts.
