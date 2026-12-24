# Phase SI-2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship Phase `SI-2` (`SI-R2`): 5 read-only cloud warehouse dialects with pre-flight `WarehouseCostGuard`, Hybrid Semantic ONNX `SchemaLinker`, deterministic `sqlglot` AST RLS/CLS enforcement, opt-in Healthcare PHI/Fintech redaction packs, and Data Governance RLS/CLS UI across all 15 tracked tasks in `todo.md`.

**Architecture:** Single guarded additive Alembic migration (`034_rls_cls_and_warehouse_cost_policies` from head `033_mcp_oauth_and_byok_eval_matrix`), followed by `SI-2.1` (cloud warehouse adapters, metadata-only profiling, onboarding UI, Hybrid Semantic `SchemaLinker`, and `WarehouseCostGuard`) and `SI-2.2` (AST RLS/CLS service, mandatory choke-point wiring across `sql_engine.py`, `insights/runner.py`, and all callers, opt-in PHI/Fintech packs, governance CRUD/UI, and 40-query adversarial suite). Both `apply_rls_and_cls_ast()` and `WarehouseCostGuard.estimate_and_check()` run **before** `wrap_sql_with_limit()` hoists top-level CTEs.

**Tech Stack:** FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, `sqlglot`, `cryptography` (Fernet), `fastembed` / `onnxruntime`, React / TypeScript / Vitest / Vite.

**Spec:** [`docs/superpowers/specs/2026-12-24-phase-si-2-design.md`](../specs/2026-12-24-phase-si-2-design.md)

## Global Constraints

- Single linear Alembic head: `034_rls_cls_and_warehouse_cost_policies` (`down_revision = "033_mcp_oauth_and_byok_eval_matrix"`), guarded with `sa.inspect(bind)` (`has_table` / `has_column`), preserving `disable_existing_loggers=False` in `backend/migrations/env.py`.
- Zero write SQL (`INSERT`/`UPDATE`/`DELETE`/`DDL`/`MERGE`/`COPY`/`PUT`/`GET`/`EXPORT`/`GRANT`/`REVOKE`/`TRUNCATE`/`CALL`) permitted on any connected warehouse or database.
- AST RLS/CLS compilation and `WarehouseCostGuard` run **before** `wrap_sql_with_limit()` hoists top-level `WITH` / `WITH RECURSIVE` CTEs.
- Zero alternate SQL execution paths bypassing RLS/CLS; anonymous widgets fail closed (`403`) on RLS-protected tables unless explicit `rls_context` is supplied; scheduled alerts/analyses use creating user's `rls_attributes_json` (fail closed if missing).
- Healthcare PHI & Fintech regex packs are opt-in per tenant via `SecurityPolicy.pii_redaction_rules` (default off for existing tenants).
- Zero full-table scans (`COUNT(*)` / `DISTINCT` value dumps) during cloud warehouse catalog profiling; zero live cloud warehouse network calls or model downloads in `$0` offline CI tests.
- Preserve `HP2-4.1-B` sidebar (`Focused (Core 8)` / `All (22)` and all 23 routes); attach RLS/CLS UI inside `DATA_GOVERNANCE_TABS` `PageSubNav`; never strip `.csv-hero` / `.csv-canvas` from `CsvAnalyticsPage`.
- Leave `TenantBudgetPolicy` untouched (no new column in migration `034`); when `DatabaseConnection.max_bytes_scanned` is `NULL`, fall back to `WAREHOUSE_DEFAULT_MAX_BYTES_SCANNED` (default `1_073_741_824` bytes / `1 GiB`).
- Do not reference future Phase `SI-6` `EmbedAnalyticsKey` ORM model in `SI-2`; accept optional `rls_context: Optional[dict]` in `rls_cls_service.py` instead.
- On Windows PowerShell 5.1, invoke `trail.cmd` and `npm.cmd`.

## Review Focus

1. **OR-tautology & CTE-shadowing RLS bypass (`WHERE 1=1 OR ...` or CTE named identically to a protected base table)** → injected predicate must parenthesize existing `WHERE` as `(existing) AND (rls)` and never skip real base tables shadowed by a CTE (pinned in Tasks 7 & 11).
2. **Anonymous widget or scheduled alert/analysis querying an RLS-protected table without trusted attributes** → must fail closed (`403` / `RlsPolicyViolation`) and never fall back to unfiltered rows (pinned in Task 8).
3. **Cloud warehouse `EXPLAIN` error or `max_bytes_scanned = NULL` under `enforce` vs `block_all_unestimated`** → `NULL` falls back to `WAREHOUSE_DEFAULT_MAX_BYTES_SCANNED` (`1 GiB`); `EXPLAIN` failure under `block_all_unestimated` (and `fail_closed_explain_err` benchmark cases) must block pre-execution (pinned in Task 6).
4. **Non-healthcare tenant with `pii_redaction_rules = NULL` querying 9–10 digit order/account codes** → must NOT false-positive mask those codes when `healthcare_phi` / `fintech` packs are disabled (pinned in Task 9).
5. **`SELECT *` on a CLS-protected table when `known_schema` is missing vs present** → expands to authorized columns only when `known_schema` is available, and fails closed (`ClsPolicyViolation` / `403`) when `known_schema` is missing (pinned in Tasks 7 & 11).

---

### Task 1 (`SI-2.1-A-T01`): Guarded migration `034_rls_cls_and_warehouse_cost_policies`, ORM models & schemas

**Files:**
- Create: `backend/migrations/versions/034_rls_cls_and_warehouse_cost_policies.py`
- Modify: `backend/models.py` (`DatabaseConnection`, `User`; add `RowAccessPolicy`, `ColumnAccessPolicy`)
- Modify: `backend/schemas.py`
- Test: `tests/test_si2_migration_034.py`

**Interfaces:**
- Consumes: Alembic head `033_mcp_oauth_and_byok_eval_matrix`, `models.Tenant`, `models.User`, `models.DatabaseConnection`.
- Produces:
  - ORM columns: `DatabaseConnection.max_bytes_scanned: Optional[int]`, `DatabaseConnection.warehouse_auth_json_encrypted: Optional[str]`, `User.rls_attributes_json: Optional[dict]`.
  - ORM models: `models.RowAccessPolicy` (`id`, `tenant_id`, `database_id`, `table_name`, `column_name`, `attribute_key`, `operator`, `bypass_roles_json`, `enabled`, `created_by_user_id`, `created_at`, `updated_at`), `models.ColumnAccessPolicy` (`id`, `tenant_id`, `database_id`, `table_name`, `column_name`, `allowed_roles_json`, `action`, `enabled`, `created_by_user_id`, `created_at`, `updated_at`).
  - Pydantic schemas: `RowAccessPolicyCreate`, `RowAccessPolicyUpdate`, `RowAccessPolicyOut`, `ColumnAccessPolicyCreate`, `ColumnAccessPolicyUpdate`, `ColumnAccessPolicyOut`, `PolicyDryRunPreviewRequest`, `PolicyDryRunPreviewResponse`, `UserRlsAttributesUpdate`, `PiiRedactionRulesUpdate`, `PiiRedactionRulesOut`; `max_bytes_scanned` and write-only `warehouse_auth` on `DatabaseConnectionBase` / `Update` / `Out` (never returning raw secrets in `Out`).

- [ ] **Step 1: Write the failing test in `tests/test_si2_migration_034.py`**
  - Verify `upgrade()` creates `row_access_policies` and `column_access_policies`, and adds `max_bytes_scanned`, `warehouse_auth_json_encrypted` to `database_connections` and `rls_attributes_json` to `users`.
  - Verify `upgrade()` is idempotent when re-run on an already-upgraded SQLite DB.
  - Verify `downgrade()` removes the 2 tables and 3 nullable columns cleanly without breaking existing rows.
  - Verify `python -m alembic heads` reports a single linear head: `034_rls_cls_and_warehouse_cost_policies`.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si2_migration_034.py -q`
  - Expected: FAIL (`034_rls_cls_and_warehouse_cost_policies` / ORM models missing).
- [ ] **Step 3: Implement migration `034`, ORM models, and Pydantic schemas**
  - Mirror the guarded `sa.inspect(bind)` helper pattern from `backend/migrations/versions/033_mcp_oauth_and_byok_eval_matrix.py`.
  - Set `operator` default `"in"` (supports `"eq"`, `"in"`) on `RowAccessPolicy` and `action` default `"deny"` (supports `"deny"`, `"mask"`) on `ColumnAccessPolicy`.
- [ ] **Step 4: Run verification**
  - Run: `python -m alembic heads; python -m pytest tests/test_si2_migration_034.py -q`
  - Expected: Single head `034_rls_cls_and_warehouse_cost_policies` and all tests PASS.
- [ ] **Step 5: Commit**
  - `git add backend/migrations/versions/034_rls_cls_and_warehouse_cost_policies.py backend/models.py backend/schemas.py tests/test_si2_migration_034.py`
  - `git commit -m "feat(si-2): add guarded migration 034 for RLS/CLS policies, user attributes, and warehouse cost config"`

---

### Task 2 (`SI-2.1-A-T02`): Add 5 read-only cloud warehouse dialect adapters

**Files:**
- Modify: `backend/services/connection_factory.py`
- Modify: `backend/services/sql_engine.py`
- Modify: `backend/requirements.txt` (document optional lazy-imported drivers as comments/extras so offline CI stays fast)
- Test: `tests/test_si2_warehouse_dialects.py`

**Interfaces:**
- Consumes: `DatabaseConnection.warehouse_auth_json_encrypted`, `backend/crypto.py` Fernet helpers.
- Produces:
  - `CLOUD_WAREHOUSE_DIALECTS: frozenset[str] = frozenset({"snowflake", "bigquery", "databricks", "redshift", "clickhouse"})`
  - `SQLGLOT_WAREHOUSE_DIALECT_MAP: dict[str, str]` mapping each warehouse name to its `sqlglot` dialect string.
  - `encrypt_warehouse_auth(auth_dict: dict) -> str` and `decrypt_warehouse_auth(token: str) -> dict` in `connection_factory.py` (or `sql_engine.py` helper re-export).
  - `build_warehouse_connection_url(db_conn) -> Optional[str]` with lazy-imported optional drivers and Fernet decryption at connect time.
  - Extended `validate_read_only_sql(sql_query: str, dialect: Optional[str] = None) -> tuple[bool, str]` rejecting `INSERT`, `UPDATE`, `DELETE`, `MERGE`, `CREATE`, `ALTER`, `DROP`, `COPY`, `PUT`, `GET`, `EXPORT`, `GRANT`, `REVOKE`, `TRUNCATE`, `CALL` across all 5 dialects.

- [ ] **Step 1: Write the failing test in `tests/test_si2_warehouse_dialects.py`**
  - Verify all 5 warehouse dialects normalize cleanly and map to valid `sqlglot` dialects.
  - Verify Fernet round-trip encryption/decryption of auth dicts (key-pair, service account JSON, PAT, IAM, HTTPS token) and confirm ciphertext never contains plaintext secrets.
  - Verify `validate_read_only_sql()` accepts valid `SELECT` / `WITH` queries and rejects write/DDL/stage statements (`INSERT`, `MERGE`, `COPY`, `PUT`, `GET`, `EXPORT`, `CALL`, `DROP`) for every warehouse dialect.
  - Verify missing optional driver raises a clear actionable `RuntimeError` rather than crashing at import time.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si2_warehouse_dialects.py -q`
  - Expected: FAIL (`CLOUD_WAREHOUSE_DIALECTS` / helpers missing).
- [ ] **Step 3: Implement warehouse dialect adapters, Fernet auth helpers, and write-SQL guards**
  - Keep imports strictly lazy inside connection builders so steady-state `api` and offline CI never require Snowflake/BigQuery/Databricks/ClickHouse packages installed.
- [ ] **Step 4: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si2_warehouse_dialects.py -q`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add backend/services/connection_factory.py backend/services/sql_engine.py backend/requirements.txt tests/test_si2_warehouse_dialects.py`
  - `git commit -m "feat(si-2): add 5 read-only cloud warehouse dialect adapters and Fernet auth helpers"`

---

### Task 3 (`SI-2.1-A-T03`): Warehouse-safe metadata-only catalog profiling

**Files:**
- Modify: `backend/services/schema_profiler.py`
- Test: `tests/test_si2_warehouse_dialects.py`

**Interfaces:**
- Consumes: `CLOUD_WAREHOUSE_DIALECTS` from `services.sql_engine` / `services.connection_factory`.
- Produces:
  - `build_warehouse_metadata_query(dialect: str, schema_name: Optional[str] = None) -> str` returning `INFORMATION_SCHEMA.COLUMNS` (Snowflake/BigQuery/Databricks/Redshift) or `system.columns` (ClickHouse).
  - Updated `profile_database_schema` / table profiler path that skips full-table `COUNT(*)`, `MIN`/`MAX`/`AVG`, null-percentage scans, and `DISTINCT` enum queries when `db_type.lower() in CLOUD_WAREHOUSE_DIALECTS`.

- [ ] **Step 1: Write failing profiling guard tests in `tests/test_si2_warehouse_dialects.py`**
  - Verify `build_warehouse_metadata_query()` targets `INFORMATION_SCHEMA` for Snowflake/BigQuery/Databricks/Redshift and `system.columns` for ClickHouse.
  - Verify profiling a mock warehouse connection executes zero `COUNT(*)`, `MIN(`, `MAX(`, `AVG(`, or `DISTINCT` table-scan SQL statements.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si2_warehouse_dialects.py -k "metadata or full_table_scan" -q`
  - Expected: FAIL.
- [ ] **Step 3: Implement metadata-only profiling guard in `backend/services/schema_profiler.py`**
- [ ] **Step 4: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si2_warehouse_dialects.py -q`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add backend/services/schema_profiler.py tests/test_si2_warehouse_dialects.py`
  - `git commit -m "feat(si-2): enforce metadata-only catalog profiling for cloud warehouses"`

---

### Task 4 (`SI-2.1-A-T04`): Warehouse onboarding UI & `Max Bytes Scanned` budget in `DatabasesPage.tsx`

**Files:**
- Modify: `src/app/pages/dashboard/DatabasesPage.tsx`
- Test: `src/app/__tests__/DatabasesPageWarehouse.test.tsx`

**Interfaces:**
- Consumes: `DatabaseConnectionCreate` / `Out` (`max_bytes_scanned`, write-only `warehouse_auth`).
- Produces: Warehouse connection cards/options for `snowflake`, `bigquery`, `databricks`, `redshift`, `clickhouse`, dialect-specific auth inputs (key-pair/OAuth, service account JSON, PAT, IAM, HTTPS), and a `Max Bytes Scanned` budget control (MB/GB selector converted to integer bytes) inside `DatabasesPage.tsx` without adding top-level sidebar items.

- [ ] **Step 1: Write failing Vitest test in `src/app/__tests__/DatabasesPageWarehouse.test.tsx`**
  - Assert all 5 warehouse options (`Snowflake`, `BigQuery`, `Databricks SQL`, `Amazon Redshift`, `ClickHouse`) render in the add-connection dialog/panel.
  - Assert selecting `BigQuery` reveals the service-account JSON input and `Max Bytes Scanned` budget field; selecting `Snowflake` reveals key-pair/OAuth fields.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `npx.cmd vitest run src/app/__tests__/DatabasesPageWarehouse.test.tsx`
  - Expected: FAIL.
- [ ] **Step 3: Update `src/app/pages/dashboard/DatabasesPage.tsx`**
  - Add the 5 warehouse connection types, dynamic auth inputs, and `Max Bytes Scanned` budget field submitting `max_bytes_scanned` (bytes) and `warehouse_auth` to the existing database creation/update API.
- [ ] **Step 4: Run verification**
  - Run: `npx.cmd vitest run src/app/__tests__/DatabasesPageWarehouse.test.tsx; npm.cmd run typecheck`
  - Expected: PASS, `0` TS errors.
- [ ] **Step 5: Commit**
  - `git add src/app/pages/dashboard/DatabasesPage.tsx src/app/__tests__/DatabasesPageWarehouse.test.tsx`
  - `git commit -m "feat(si-2): add cloud warehouse onboarding UI and max bytes scanned budget to DatabasesPage"`

---

### Task 5 (`SI-2.1-A-T05`): Upgrade `SchemaLinker` to Hybrid Semantic ONNX pruning

**Files:**
- Modify: `backend/services/sql_agent.py` (`SchemaLinker` `L33-L287`)
- Test: `tests/test_si2_schema_linker.py`

**Interfaces:**
- Consumes: `services.embedding_provider.get_embedding_provider` (reusing cached `OnnxFastEmbedProvider` singleton when weights exist locally), `TableMetadata`, `ColumnMetadata`, `GlossaryTerm`, `SCHEMA_LINKER_MODE` env var (`"hybrid_semantic"` default; `"lexical"` rollback).
- Produces:
  - `SchemaLinker.select_tables(...) -> List[str]` fused lexical + semantic cosine ranking cached per `(connection_id, schema_hash)` in memory.
  - Compact warehouse abbreviation-expansion dictionary (`_ABBREV_EXPANSIONS`) used in the deterministic offline fallback scorer when ONNX weights are absent in `$0` CI (covers `arr`, `rev`, `cust`, `acct`, `fct`, `dim`, `mtr`, `dly`, `rgn`, `chrg`, `inv`, `usg`, `dtl`, `ord`, `prd`, `sub`, `txn`, `qty`, `amt`, `pct`, `cnt`, `yr`, `mo`, `wk`, `dt`, `ts`, `cd`, `id`, `nm`, `sts`, `stat`, etc.).

- [ ] **Step 1: Write failing benchmark test in `tests/test_si2_schema_linker.py`**
  - Load `snowflake_250_table_catalog.json` (from `tests/fixtures/` or `si_expansion_seed.py` generator) and all 10 `SI-SL-*` cases from `tests/fixtures/si_expansion_benchmark_v1.json`.
  - Assert `>= 95%` top-`12` recall (`>= 10/10` or `>= 95%` of `SI-SL-*`) in `< 15ms` P95 warm latency.
  - Assert `SCHEMA_LINKER_MODE=lexical` cleanly falls back to lexical-only matching.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si2_schema_linker.py -q`
  - Expected: FAIL (abbreviated recall below threshold / no semantic scorer).
- [ ] **Step 3: Implement Hybrid Semantic `SchemaLinker` in `backend/services/sql_agent.py`**
  - Cache normalized document vectors / token vectors per `(connection_id, schema_hash)`.
  - Never trigger network downloads when ONNX model weights are unavailable locally; fall back cleanly to the deterministic abbreviation-expanded cosine scorer.
- [ ] **Step 4: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si2_schema_linker.py -q`
  - Expected: PASS (`>= 95%` recall, `< 15ms` P95).
- [ ] **Step 5: Commit**
  - `git add backend/services/sql_agent.py tests/test_si2_schema_linker.py`
  - `git commit -m "feat(si-2): upgrade SchemaLinker to hybrid semantic pruning with cached offline fallback"`

---

### Task 6 (`SI-2.1-B-T01`, `T02`, `T03`): Pre-flight `WarehouseCostGuard` & `sql_engine.py` integration

**Files:**
- Create: `backend/services/warehouse_cost_guard.py`
- Modify: `backend/services/sql_engine.py` (invoke pre-execution before `wrap_sql_with_limit()` CTE hoisting)
- Test: `tests/test_si2_warehouse_cost_guard.py`

**Interfaces:**
- Consumes: `CLOUD_WAREHOUSE_DIALECTS`, `DatabaseConnection.max_bytes_scanned`, `WAREHOUSE_COST_GUARD_MODE` (`"enforce"` default, `"block_all_unestimated"`, `"disabled"`), `WAREHOUSE_DEFAULT_MAX_BYTES_SCANNED` (default `1_073_741_824` / `1 GiB`).
- Produces:
  - `class WarehouseCostLimitExceeded(ValueError)` with attributes `estimated_bytes`, `cap_bytes`, `dialect`, `suggestion`.
  - `@dataclass class CostCheckResult` (`allowed: bool`, `estimated_bytes: Optional[int]`, `cap_bytes: int`, `dialect: str`, `mode: str`, `source: str`, `message: Optional[str]`).
  - `class WarehouseCostGuard`: `parse_estimate(dialect, explain_payload) -> Optional[int]` (BigQuery `dry_run=True` `totalBytesProcessed`, Snowflake `EXPLAIN USING JSON` `GlobalStats.bytesAssigned`, Redshift/Postgres `EXPLAIN (FORMAT JSON)`, ClickHouse `EXPLAIN ESTIMATE`, Databricks `EXPLAIN`) and `estimate_and_check(db_conn, sql_query, *, dialect=None, explain_fn=None, explain_payload=None, mode=None) -> CostCheckResult`.

- [ ] **Step 1: Write failing tests in `tests/test_si2_warehouse_cost_guard.py`**
  - Execute all 15 `SI-WH-*` cases from `tests/fixtures/si_expansion_benchmark_v1.json`.
  - Test parsers for all 5 dialects (BigQuery, Snowflake, Redshift/Postgres, ClickHouse, Databricks).
  - **Review Focus #3:** Verify `max_bytes_scanned = NULL` falls back to `1_073_741_824` bytes (`1 GiB`); verify `EXPLAIN` error under `block_all_unestimated` (and `fail_closed_explain_err`) raises `WarehouseCostLimitExceeded` pre-execution.
  - Verify `execute_safe_sql()` invokes `WarehouseCostGuard.estimate_and_check()` **before** executing the query and **before** `wrap_sql_with_limit()` hoists CTEs, blocking over-cap queries with actionable date/partition filter suggestions.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si2_warehouse_cost_guard.py -q`
  - Expected: FAIL (`services.warehouse_cost_guard` not found).
- [ ] **Step 3: Implement `backend/services/warehouse_cost_guard.py` and wire into `backend/services/sql_engine.py`**
- [ ] **Step 4: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si2_warehouse_cost_guard.py -q`
  - Expected: PASS (`15/15` `SI-WH-*` + boundary + CTE tests green).
- [ ] **Step 5: Commit**
  - `git add backend/services/warehouse_cost_guard.py backend/services/sql_engine.py tests/test_si2_warehouse_cost_guard.py`
  - `git commit -m "feat(si-2): add pre-flight WarehouseCostGuard and integrate into execute_safe_sql"`

---

### Task 7 (`SI-2.2-A-T01`, `T02`, `T03`): Trusted subject resolver & deterministic `sqlglot` AST RLS/CLS compiler

**Files:**
- Create: `backend/services/rls_cls_service.py`
- Test: `tests/test_si2_rls_cls_unit.py`

**Interfaces:**
- Consumes: `models.RowAccessPolicy`, `models.ColumnAccessPolicy`, `models.User.rls_attributes_json`, `sqlglot`, `RLS_CLS_ENFORCEMENT_MODE` (`"enforce"` default, `"fail_closed"`).
- Produces:
  - `class RlsPolicyViolation(PermissionError)` and `class ClsPolicyViolation(PermissionError)`.
  - `@dataclass class RlsRewriteResult` (`sql: str`, `injected_predicates: list[str]`, `blocked_columns: list[str]`, `masked_columns: list[str]`, `expanded_wildcards: list[str]`).
  - `resolve_subject_attributes(*, user=None, oidc_claims: Optional[dict] = None, rls_context: Optional[dict] = None) -> dict[str, list[str]]` (precedence: explicit `rls_context` > `User.rls_attributes_json` merged with `oidc_claims`).
  - `apply_rls_and_cls_ast(sql_query: str, *, policies_rls: Sequence[Any], policies_cls: Sequence[Any], subject_attributes: Optional[dict], subject_role: Optional[str] = None, dialect: Optional[str] = None, known_schema: Optional[dict[str, list[str]]] = None) -> RlsRewriteResult`.
  - `load_policies_for_database(db_session, *, tenant_id: int, database_id: int) -> tuple[list[RowAccessPolicy], list[ColumnAccessPolicy]]`.

- [ ] **Step 1: Write failing unit tests in `tests/test_si2_rls_cls_unit.py`**
  - Attribute resolution precedence (`rls_context` > `User.rls_attributes_json` + OIDC claims), scalar/list normalization, bypass roles, and fail-closed `RlsPolicyViolation` on missing required attribute.
  - **Review Focus #1:** `WHERE 1=1 OR amount > 0` wraps existing predicate as `(1=1 OR amount > 0) AND (region = 'EMEA')`; CTE named identically to a protected table still injects the predicate on the real base table inside the CTE definition.
  - Self-joins, derived subqueries, `EXISTS`/`IN`, and `UNION`/`UNION ALL`/`INTERSECT`/`EXCEPT` branches all receive predicates using proper table aliases and `sqlglot` `exp.Literal` nodes.
  - **Review Focus #5:** `SELECT *` on a CLS-protected table expands to authorized columns when `known_schema` is provided and raises `ClsPolicyViolation` when `known_schema` is missing; restricted columns rejected in `SELECT`, `WHERE`, `GROUP BY`, `HAVING`, `ORDER BY`, and window functions (`OVER (...)`).
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si2_rls_cls_unit.py -q`
  - Expected: FAIL (`services.rls_cls_service` not found).
- [ ] **Step 3: Implement `backend/services/rls_cls_service.py`**
  - Parse via `sqlglot.parse_one(sql, read=sqlglot_dialect)` and fail closed on parse errors whenever active policies exist.
  - Reject multi-statement SQL when active policies exist.
- [ ] **Step 4: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si2_rls_cls_unit.py -q`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add backend/services/rls_cls_service.py tests/test_si2_rls_cls_unit.py`
  - `git commit -m "feat(si-2): add subject attribute resolver and sqlglot AST RLS/CLS compiler"`

---

### Task 8 (`SI-2.2-A-T04`): Wire `apply_rls_and_cls_ast()` + `WarehouseCostGuard` as mandatory choke point

**Files:**
- Modify: `backend/services/sql_engine.py` (`SafeExecutionRequest`, `execute_safe_sql`)
- Modify: `backend/services/insights/runner.py` (hook before `execute_metric()`)
- Modify: `backend/routers/insights.py`
- Modify: `backend/routers/chat.py`
- Modify: `backend/routers/analyses.py`, `backend/services/analysis_scheduler.py`
- Modify: `backend/services/alert_service.py`
- Modify: `backend/routers/widget.py`
- Modify: `backend/services/evaluation_service.py`
- Modify: `backend/services/database_connection_service.py`
- Modify: `backend/services/mcp_service.py`
- Modify: `backend/routers/databases.py`
- Modify: `backend/routers/query.py`
- Test: `tests/test_si2_choke_point_integration.py`

**Interfaces:**
- Consumes: `rls_cls_service.apply_rls_and_cls_ast`, `resolve_subject_attributes`, `load_policies_for_database`, `WarehouseCostGuard.estimate_and_check`.
- Produces: Optional `rls_context: Optional[dict] = None` and `current_user: Any = None` parameters on `SafeExecutionRequest` and `execute_safe_sql()`. Execution order inside `execute_safe_sql()`: `validate_read_only_sql()` → `apply_rls_and_cls_ast()` → `WarehouseCostGuard.estimate_and_check()` → `wrap_sql_with_limit()`.

- [ ] **Step 1: Write failing integration tests in `tests/test_si2_choke_point_integration.py`**
  - Verify `execute_safe_sql()` enforces RLS predicate injection and CLS rejection before `wrap_sql_with_limit()`.
  - **Review Focus #2:** Verify anonymous widget caller (`current_user=None`, `rls_context=None`) fails closed (`RlsPolicyViolation`) on an RLS-protected table; verify `analysis_scheduler` and `alert_service` use creating user's `rls_attributes_json` and fail closed when missing; verify `evaluation_service` accepts explicit test-case `rls_context`; verify `insights/runner.py` runs `apply_rls_and_cls_ast()` and `WarehouseCostGuard` before `execute_metric()`.
  - Verify `mcp_service.py` passes `current_user` and `db_session` so MCP SQL tool obeys RLS/CLS.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si2_choke_point_integration.py -q`
  - Expected: FAIL.
- [ ] **Step 3: Wire `execute_safe_sql()`, `insights/runner.py`, and all listed callers**
  - Keep changes minimal and strictly scoped to threading `current_user` / `rls_context` / `db_session` and mapping `RlsPolicyViolation` / `ClsPolicyViolation` to HTTP `403`.
- [ ] **Step 4: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si2_choke_point_integration.py -q`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add backend/services/sql_engine.py backend/services/insights/runner.py backend/routers/insights.py backend/routers/chat.py backend/routers/analyses.py backend/services/analysis_scheduler.py backend/services/alert_service.py backend/routers/widget.py backend/services/evaluation_service.py backend/services/database_connection_service.py backend/services/mcp_service.py backend/routers/databases.py backend/routers/query.py tests/test_si2_choke_point_integration.py`
  - `git commit -m "feat(si-2): wire mandatory RLS/CLS and cost-guard choke point across SQL callers"`

---

### Task 9 (`SI-2.2-B-T01`): Opt-in Healthcare PHI & Fintech regex packs in `pii_service.py`

**Files:**
- Modify: `backend/services/pii_service.py`
- Modify: `backend/routers/chat.py`, `backend/routers/widget.py`, `backend/services/hybrid_agent_service.py`, `backend/services/mcp_service.py` (load `SecurityPolicy.pii_redaction_rules` when present)
- Test: `tests/test_si2_phi_fintech_pii.py`

**Interfaces:**
- Consumes: `models.SecurityPolicy.pii_redaction_rules`.
- Produces:
  - `get_tenant_pii_redaction_rules(db_session, tenant_id: Optional[int]) -> dict[str, Any]`
  - Optional `pii_redaction_rules: Optional[dict[str, Any]] = None` parameter on `mask_pii_text()` and `mask_for_llm_egress()` (backward compatible; defaults off when `None`).
  - Opt-in packs: `healthcare_phi` (`MRN`, `NPI`, `DEA`, prose `DOB`, labeled patient IDs) and `fintech` (`IBAN`, ABA routing numbers, labeled bank/account tokens).

- [ ] **Step 1: Write failing tests in `tests/test_si2_phi_fintech_pii.py`**
  - Verify `healthcare_phi: True` masks `MRN-123456`, `NPI: 1234567890`, `DEA: AB1234567`, `DOB: 1984-05-12` / `date of birth May 12, 1984`, and `Patient ID: PT-99812`.
  - Verify `fintech: True` masks `IBAN DE89370400440532013000`, `Routing: 021000021`, and `Account Token: tok_9f8e7d6c5b`.
  - **Review Focus #4:** Verify with `pii_redaction_rules=None` or `{}` that 9–10 digit order/account codes are **not** masked.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si2_phi_fintech_pii.py -q`
  - Expected: FAIL.
- [ ] **Step 3: Implement opt-in packs in `backend/services/pii_service.py` and thread rules from `SecurityPolicy` at the 4 egress call sites**
- [ ] **Step 4: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si2_phi_fintech_pii.py -q`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add backend/services/pii_service.py backend/routers/chat.py backend/routers/widget.py backend/services/hybrid_agent_service.py backend/services/mcp_service.py tests/test_si2_phi_fintech_pii.py`
  - `git commit -m "feat(si-2): add opt-in Healthcare PHI and Fintech regex packs via SecurityPolicy"`

---

### Task 10 (`SI-2.2-B-T02`): Governance Policies CRUD API & Data Governance UI panel

**Files:**
- Create: `backend/routers/governance_policies.py`
- Modify: `backend/main.py` (mount router)
- Create: `src/app/pages/dashboard/RlsClsPoliciesPanel.tsx`
- Modify: `src/app/components/shell/PageShell.tsx` (add `"Policies"` tab to `DATA_GOVERNANCE_TABS`) and `src/app/routes.ts` (lazy route `/dashboard/governance-policies` — zero new top-level sidebar items)
- Test: `tests/test_si2_governance_api.py`, `src/app/__tests__/RlsClsPoliciesPanel.test.tsx`

**Interfaces:**
- Consumes: `models.RowAccessPolicy`, `models.ColumnAccessPolicy`, `models.User`, `models.SecurityPolicy`, `rls_cls_service.apply_rls_and_cls_ast`, schemas from Task 1.
- Produces:
  - `GET/POST /api/governance/rls-policies`, `PUT/DELETE /api/governance/rls-policies/{id}`
  - `GET/POST /api/governance/cls-policies`, `PUT/DELETE /api/governance/cls-policies/{id}`
  - `POST /api/governance/policies/preview` (dry-run AST preview returning rewritten SQL, injected predicates, blocked/masked columns, or `403`)
  - `PUT /api/governance/users/{user_id}/rls-attributes`
  - `GET/PUT /api/governance/pii-redaction-rules`
  - `RlsClsPoliciesPanel.tsx` with RLS/CLS CRUD, user RLS attributes editor, `Healthcare PHI` / `Fintech` pack toggles, and live SQL dry-run preview box.

- [ ] **Step 1: Write failing API and Vitest tests**
  - `tests/test_si2_governance_api.py`: tenant isolation, admin/owner RBAC (`403` for viewer/analyst), CRUD round-trip for RLS/CLS, dry-run preview rewriting SQL, user `rls_attributes_json` update, and `pii-redaction-rules` toggle round-trip.
  - `src/app/__tests__/RlsClsPoliciesPanel.test.tsx`: renders RLS/CLS policy sections, `Healthcare PHI` / `Fintech` toggles, and dry-run SQL preview.
- [ ] **Step 2: Run tests to verify they fail**
  - Run: `python -m pytest tests/test_si2_governance_api.py -q; npx.cmd vitest run src/app/__tests__/RlsClsPoliciesPanel.test.tsx`
  - Expected: FAIL.
- [ ] **Step 3: Implement `backend/routers/governance_policies.py`, mount in `backend/main.py`, build `RlsClsPoliciesPanel.tsx`, and wire into `DATA_GOVERNANCE_TABS` + `src/app/routes.ts`**
- [ ] **Step 4: Run verification**
  - Run: `python -m pytest tests/test_si2_governance_api.py -q; npx.cmd vitest run src/app/__tests__/RlsClsPoliciesPanel.test.tsx; npm.cmd run typecheck`
  - Expected: PASS, `0` TS errors.
- [ ] **Step 5: Commit**
  - `git add backend/routers/governance_policies.py backend/main.py src/app/pages/dashboard/RlsClsPoliciesPanel.tsx src/app/components/shell/PageShell.tsx src/app/routes.ts tests/test_si2_governance_api.py src/app/__tests__/RlsClsPoliciesPanel.test.tsx`
  - `git commit -m "feat(si-2): add RLS/CLS governance API, PHI toggle endpoints, and Data Governance UI panel"`

---

### Task 11 (`SI-2.2-B-T03` + SI-0 probe closure): 40-query adversarial RLS/CLS suite & close `SI-I01`/`SI-I02` probes

**Files:**
- Create: `tests/test_si2_rls_cls_adversarial.py`
- Modify: `tests/test_si0_baseline_probes.py` (flip `SI-I01` & `SI-I02` to closed-state assertions; leave `SI-I03`, `SI-I04`, `SI-I18` intact)

**Interfaces:**
- Consumes: `rls_cls_service.apply_rls_and_cls_ast`, `pii_service.mask_for_llm_egress`, `warehouse_cost_guard.WarehouseCostGuard`, `tests/fixtures/si_expansion_benchmark_v1.json`.
- Produces: `40/40` passing adversarial bypass suite + all `20` `SI-RLS-*` benchmark cases + closed `SI-I01`/`SI-I02` probes.

- [ ] **Step 1: Write `tests/test_si2_rls_cls_adversarial.py` and update `SI-I01`/`SI-I02` in `tests/test_si0_baseline_probes.py`**
  - Cover 40 adversarial bypass queries: nested CTEs, `WITH RECURSIVE`, CTE shadowing real table names, `UNION` / `UNION ALL` / `INTERSECT` / `EXCEPT`, correlated `EXISTS`/`IN` subqueries, derived tables, self-joins, table aliases, window functions, `OR 1=1` tautologies, `HAVING` inference, `WHERE` binary-search probing, `ORDER BY` side-channels, `SELECT *` / `t.*` wildcard leaks with and without `known_schema`, multi-statement injections, and malformed SQL.
  - Execute all `20` `SI-RLS-*` benchmark cases from `tests/fixtures/si_expansion_benchmark_v1.json`.
  - Assert `0` unmasked PHI tokens in outbound LLM prompts when `healthcare_phi: True`.
- [ ] **Step 2: Run tests and fix any edge case discovered in `rls_cls_service.py`**
  - Run: `python -m pytest tests/test_si2_rls_cls_adversarial.py tests/test_si0_baseline_probes.py -q`
  - Expected: `40/40` adversarial queries enforced/blocked, `20/20` `SI-RLS-*` pass, all `SI-0` probes pass.
- [ ] **Step 3: Commit**
  - `git add tests/test_si2_rls_cls_adversarial.py tests/test_si0_baseline_probes.py`
  - `git commit -m "test(si-2): add 40-query adversarial RLS/CLS bypass suite and close SI-I01/SI-I02 probes"`

---

### Task 12: Full Phase `SI-2` verification, `todo.md` archive, `CHANGELOG.md` & `trail check`

**Files:**
- Modify: `todo.md` (archive all 15 completed `SI-2` tasks into `## 📦 Archived / Completed Tasks`, update `Selected phase work area` summary)
- Modify: `CHANGELOG.md` (log Phase `SI-2` entries under `## [Unreleased]`)

- [ ] **Step 1: Run full verification suite**
  - `python -m alembic heads`
  - `python -m pytest tests/test_si2_migration_034.py tests/test_si2_warehouse_dialects.py tests/test_si2_schema_linker.py tests/test_si2_warehouse_cost_guard.py tests/test_si2_rls_cls_unit.py tests/test_si2_choke_point_integration.py tests/test_si2_phi_fintech_pii.py tests/test_si2_governance_api.py tests/test_si2_rls_cls_adversarial.py tests/test_si0_baseline_probes.py tests/test_si0_connector_v2_contract.py tests/test_si1_mcp_server.py tests/test_phase2_1_hardening_regression.py -q`
  - `npm.cmd run typecheck`
  - `npx.cmd vitest run src/app/__tests__/DatabasesPageWarehouse.test.tsx src/app/__tests__/RlsClsPoliciesPanel.test.tsx`
  - `npm.cmd run build`
  - `trail.cmd check --base origin/main`
- [ ] **Step 2: Archive all 15 completed `SI-2` tasks in `todo.md` and update `CHANGELOG.md`**
- [ ] **Step 3: Commit docs update**
  - `git add todo.md CHANGELOG.md`
  - `git commit -m "docs(si-2): archive completed Phase SI-2 tasks (15/15) and update changelog"`
