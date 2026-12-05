# Phase CE-1 Design — Production NL-to-SQL & NL-to-MongoDB Hardening

**Date:** 2026-12-05  
**Release / Phase:** Release `CE1` / Phase `CE-1` ([Core Hybrid Engine Hardening Pathway](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/pull_latest_main_trail/docs/core_engine_hardening_pathway.md))  
**Task Tracker:** [todo.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/pull_latest_main_trail/todo.md) (`CE-1.1-A`, `CE-1.1-B`, `CE-1.2-A` — 12 tasks)  
**Baseline Revision:** `bddbd0a` (`main`, Alembic head `022_structured_conversation_context`)  
**Status:** Approved

---

## 1. Intent & Why

Phase `CE-0` established the 3-tenant enterprise testbed (`CloudPulse`, `NorthStar`, `MedVista`), `EngineTrace` telemetry, and the 120-case `ce_benchmark_v2.json` baseline. That baseline confirmed key pre-hardening gaps in the structured query path:
- `query_router.py` opens live `NullPool` / MongoDB connections on hot routing turns (`auto_select_database` and `classify_query_route`), adding latency and timeout risk (`CE-I06`).
- `sql_agent.py` dumps full schemas without table pruning or non-PII enum linking, ignores `ApprovedJoin` fan-out guards, lacks deterministic semantic SQL lints or `0`-row filter-mismatch repair, and falls back to `SELECT * FROM <table> LIMIT 10` on failure (`CE-I07`).
- `mongo_query.py` runs `discover_catalog()` twice per turn, drops `db_session` and `structured_context_text`, lacks a repair loop or `$unwind` support, and omits `"plan"` from its return dict (causing `KeyError: 'plan'` in `run_ce0_baseline.py`, `0/3` live MongoDB baseline) (`CE-I08`).

Phase `CE-1` hardens relational NL-to-SQL and NL-to-MongoDB into deterministic, production-grade engines: zero live DB reflection on the hot routing path, bounded schema prompts for 30–300+ table DBs, PII-safe coded enum resolution, governed join & `1:N` fan-out protection, deterministic semantic lints, bounded `0`-row repair, honest failure/abstention, and first-class MongoDB parity.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- Complete all 12 Phase `CE-1` tasks across `CE-1.1-A`, `CE-1.1-B`, and `CE-1.2-A`.
- Verify every invariant with `$0` offline deterministic tests (`tests/test_ce1_sql_hardening.py` and `tests/test_ce1_mongo_hardening.py`) against the 3-tenant `CE-0` testbed (`CloudPulse`, `NorthStar`, `MedVista`), with zero regressions on existing backend and frontend suites.

### Non-Goals
- **No new Alembic migration:** Reuse the existing `ColumnMetadata.sample_data` JSON column (`backend/models.py:L201`) for non-PII enum values.
- **No out-of-phase work:** Do not implement `CE-2` RAG indexing/caching, `CE-3` ReAct loop, `CE-4` PII egress/RBAC input shield, or `CE-5` live-LLM E2E eval runs (full live-LLM evaluation is deferred until `CE-1`–`CE-5` complete).
- **No write access:** Never grant `INSERT`/`UPDATE`/`DELETE`/`DDL` access to customer databases.

### Anti-Goals
- Never store `sample_data` or execute `SELECT DISTINCT` probes on `ColumnMetadata.is_pii == True` columns (or columns matching PII name patterns).
- Never execute `SELECT * FROM <table> LIMIT 10` on failed SQL generation.
- Never pass `init_command: SET SESSION MAX_EXECUTION_TIME=6000` in `pymysql` `connect_args` for MariaDB pooled engines (apply dialect timeouts post-connect inside `try/except`).
- Never expose MongoDB `PRIVATE` / PII fields in catalog cache, `$unwind` paths, or query results.

---

## 3. Approaches Considered & Selected

### Approach 1 (Selected) — Composable `sqlglot` AST Passes + `(tenant_id, connection_id, config_hash)` In-Process TTL Caches
- **Catalog, Pruning & PII-Safe Enums:** Read `TableMetadata`/`ColumnMetadata` in both `auto_select_database()` and `classify_query_route()` (lazy-syncing only on empty catalog); add `SchemaLinker` in `sql_agent.py` to prune large schemas (`> 12` tables) to top `K <= 12` tables + 1-hop `TableRelationship`/`ApprovedJoin` neighbors; profile non-PII low-cardinality (`<= 50` distinct) enums into `ColumnMetadata.sample_data`.
- **Composable `sqlglot` AST Passes & Honest Abstention:** Run deterministic pre-dry-run AST passes for (1) governed join & `1:N` fan-out validation and (2) semantic lints (`NULLIF` division guard, dialect date truncation, `GROUP BY` completeness). Add a bounded 1-attempt `0`-row equality-filter repair over non-PII columns, and replace `SELECT * LIMIT 10` with typed `status="failed"`, `sql=""` abstention.
- **Pooled Engines & MongoDB Parity:** Thread-safe short-TTL registries keyed by `(tenant_id, connection_id, config_hash)` for bounded SQLAlchemy engines and Mongo `discover_catalog()`, plus explicit eviction on connection update/delete, `db_session`/`structured_context_text` forwarding, `"plan"` + `"sql"` output parity, 2-attempt repair loop, catalog-verified `$unwind`, and multi-DB disambiguation scoring.
- **Trade-off:** ~400 lines of modular AST/cache code, in exchange for `$0` deterministic offline testability, zero new dependencies, zero Alembic migrations, and automatic cache invalidation when connection credentials/URLs (`config_hash`) change.

### Approach 2 (Rejected) — Prompt-Heavy Rules + Blind `sqlglot.transpile` + LLM Self-Critique
- Put fan-out, join, and dialect rules solely in prompts, auto-transpile dialects via `sqlglot.transpile`, and rely on an extra LLM critique pass.
- **Trade-off:** `1:N` fan-out queries are syntactically valid SQL so dry-runs will not catch inflated totals, blind transpilation can subtly alter expressions, and extra LLM calls double latency and token cost.

### Approach 3 (Rejected) — Approach 1 + Redis Metadata Cache & Alembic `023` Enum Table
- Store profiled enum values in a new `column_enum_values` table (migration `023`) and cache Mongo catalogs in Redis.
- **Trade-off:** Duplicates `ColumnMetadata.sample_data` with unnecessary migration churn and adds Redis serialization/fallback complexity for metadata that self-keys cleanly by `config_hash` in memory.

### Owner Decision for `CE-1.1-B-T01` — Option A (Strict When Governed, FK-Catalog Fallback When Unconfigured)
- Whenever a connection has `ApprovedJoin` policies configured, enforce `ApprovedJoin` strictly on every `JOIN` edge in the generated SQL AST.
- When a connection has **zero** `ApprovedJoin` policies configured yet (e.g., a newly connected DB before admin review), permit declared foreign-key edges from `TableRelationship` / `ColumnMetadata.foreign_key_target`.
- In all cases, block cartesian/unkeyed joins (`CROSS JOIN` or `JOIN` without an `ON`/`USING` equality predicate), block `many_to_many` joins, and reject `SUM`/`AVG` aggregations over parent-side columns joined directly to a `1:N` child table unless pre-aggregated in a CTE or subquery.

---

## 4. Component Design (12 Tasks Across 3 Sprints)

### Milestone `CE-1.1` — Relational NL-to-SQL Accuracy & Safety

#### Sprint `CE-1.1-A` — Catalog Pruning, PII-Safe Enum Linking & Pooled Execution

1. **`CE-1.1-A-T01` — Remove Live `NullPool` Reflection from `query_router.py`**
   - **Owned File:** `backend/services/query_router.py`
   - **Design:**
     - Remove `create_engine(..., poolclass=NullPool)` / `inspect(engine).get_table_names()` from both `classify_query_route()` and `auto_select_database()`, and remove live `open_database(conn)` from `auto_select_database()`.
     - Read relational table and column names strictly from `DatabaseSchema` / `TableMetadata` / `ColumnMetadata`.
     - If a relational connection has an empty catalog (no `DatabaseSchema` or 0 `TableMetadata` rows), trigger lazy `sync_database_catalog(conn, db)` once so subsequent turns hit the cached catalog.
     - For MongoDB connections in `auto_select_database()`, read collection/field names from `get_cached_mongo_catalog(conn)` (`CE-1.2-A-T01`).

2. **`CE-1.1-A-T02` — `SchemaLinker` Table Pruning in `sql_agent.py`**
   - **Owned File:** `backend/services/sql_agent.py`
   - **Design:**
     - Add `SchemaLinker` to score tables against `user_question`, `structured_context_text`, and approved glossary terms using table-name, column-name, and token overlap.
     - When total accessible tables `> 12` (respecting `allowed_tables` if provided), select the top-scoring tables and expand 1-hop `TableRelationship` / `ApprovedJoin` neighbors while keeping the pruned schema bounded to `K <= 12` tables (never dropping direct query-matched tables).
     - Format the pruned schema (plus matched enum hints from `CE-1.1-A-T03`) for `SQLAgent.run()` while still validating AST identifiers against the full `known_schema` (filtered by `allowed_tables`).

3. **`CE-1.1-A-T03` — PII-Safe Enum Value Profiling & Prompt Linking**
   - **Owned Files:** `backend/services/schema_profiler.py`, `backend/services/sql_engine.py`, `backend/services/sql_agent.py`, `backend/scripts/seed_enterprise_tenants.py`
   - **Design:**
     - Create `backend/services/schema_profiler.py` with a canonical PII-column detector (`is_pii_column_name`) that unions both existing regexes in `sql_engine.py` (`email|e.?mail|password|passwd|secret|token|ssn|phone|credit|card|cvv|hash|salary|auth|address|street_address|dob|date.?of.?birth|api.?key|private.?key`) *(author call)*, and `profile_non_pii_enums(db_conn, db_session, max_distinct=50)`.
     - Eligibility filter: only text/categorical/enum columns where `ColumnMetadata.is_pii == False` and `not is_pii_column_name(col_name)`. Never profile or populate `sample_data` for `is_pii == True` columns (explicitly keep/clear to `None`).
     - Run bounded `SELECT DISTINCT <quoted_col> FROM <quoted_tbl> WHERE <quoted_col> IS NOT NULL LIMIT 51` using catalog-validated identifiers and pooled/read-only execution; store sorted string values in `ColumnMetadata.sample_data` iff `1 <= len(values) <= 50`. If a profiled non-PII column has `> 50` distinct values or `0` non-null values, store `[]` as a profiled sentinel so lazy backfill (`sample_data is None`) does not re-probe high-cardinality columns on every turn *(author call)*.
     - Hook `profile_non_pii_enums()` into `sync_database_catalog()`, `seed_enterprise_tenants.py`, and lazy one-time backfill when a queried non-PII categorical column has `sample_data is None`.
     - Inject relevant column enum values into `SQLAgent` prompts (including coded-value hints such as `"California" -> 'CA'`, `"delivered" -> 'DELIV'`).

4. **`CE-1.1-A-T04` — Short-TTL Bounded `Engine` Pool per `(connection_id, config_hash)`**
   - **Owned Files:** `backend/services/db_pool.py`, `backend/services/sql_engine.py`, `backend/services/sql_agent.py`, `backend/routers/connections.py`, `backend/routers/databases.py`
   - **Design:**
     - Extend the existing `backend/services/db_pool.py` (rather than creating a competing second cache) with TTL expiration (`ttl_seconds=300`) and a `(connection_id, config_hash)` index (`evict_connection_engines(connection_id)`), while preserving `invalidate_engine()` and `clear_engine_cache()` for existing tests *(author call)*.
     - Expose `get_pooled_engine(db_conn, connect_args=None)` and `evict_engine_pool(connection_id)` in `sql_engine.py` delegating to `db_pool.py`, with `pool_pre_ping=True`, `pool_size=2`, `max_overflow=3`, strict read-only session setup, MariaDB-safe post-connect `MAX_EXECUTION_TIME` inside `try/except` (never `init_command`), and SQLite-safe handling (disposing cleanly on eviction/expiry).
     - Reuse pooled engines in `execute_safe_sql()`, `SQLAgent.execute_dry_run_rollback()`, and `sync_database_catalog()` (while honoring `create_engine` monkeypatches in unit tests).
     - Call `evict_engine_pool(connection_id)` on connection update and delete in `backend/routers/connections.py` and `backend/routers/databases.py`.

#### Sprint `CE-1.1-B` — Governed Joins, Semantic SQL Lints & Honest Abstention

5. **`CE-1.1-B-T01` — `ApprovedJoin` Prompt Injection, Edge Validation & `1:N` Fan-Out Guard**
   - **Owned Files:** `backend/services/join_service.py`, `backend/services/sql_agent.py`
   - **Design:**
     - Add `get_approved_joins_prompt_context(db_session, tenant_id, connection_id)` in `join_service.py` to inject tenant `ApprovedJoin` edges, cardinality (`one_to_many`, `many_to_one`), and explicit CTE pre-aggregation instructions into `SQLAgent` prompts.
     - Add `validate_sql_joins_ast(parsed_ast, db_conn, db_session, tenant_id)` implementing **Option A**:
       - Always block `CROSS JOIN` or any `JOIN` without an `ON`/`USING` equality predicate.
       - If the connection has `ApprovedJoin` rows, require every `JOIN` edge to match an `status='approved'` `ApprovedJoin` edge (either direction, matching join columns); block `many_to_many`.
       - If zero `ApprovedJoin` rows exist on the connection, fall back to declared FK edges (`TableRelationship` / `ColumnMetadata.foreign_key_target`), inferring `one_to_one` if the FK column has `is_primary_key`/`is_unique` and `one_to_many` from parent to child otherwise *(author call)*.
       - Detect `one_to_many` fan-out risk within each `SELECT` block (including transitive `1:N` hops): if `SUM(...)` or `AVG(...)` aggregates a parent-side column while joined to a `1:N` child table without CTE or subquery pre-aggregation, reject the query with a concrete error instructing `SQLAgent` to pre-aggregate the child/parent in a CTE (`WITH ... AS (...)`). `COUNT(*)` and `COUNT(DISTINCT ...)` remain allowed *(author call)*.

6. **`CE-1.1-B-T02` — Deterministic SQL Semantic Lints (`NULLIF`, Date Truncation, `GROUP BY`)**
   - **Owned Files:** `backend/services/sql_agent.py`, `backend/services/sql_engine.py`
   - **Design:**
     - Add `lint_sql_semantics(sql_query, dialect) -> tuple[str, list[str], bool]` (`(rewritten_sql, errors, was_rewritten)`) using `sqlglot` before dry-run execution *(author call)*:
       1. **Division-by-zero guard (in-place AST rewrite):** Wrap non-constant or potentially-zero denominators in `NULLIF(denom, 0)` unless already wrapped in `NULLIF(...)` or inside a `CASE` branch that checks the denominator against `0` (`!= 0`, `> 0`, `<> 0`). Rewrites do not consume an LLM retry attempt and set `corrections_made=True` when applied.
       2. **Dialect-correct date truncation (in-place AST rewrite when unambiguous, else error):** Rewrite/normalize mismatched date truncation calls to the target dialect (`DATE_TRUNC('month', col)` for PostgreSQL, `DATE_FORMAT(col, '%Y-%m-01')` for MySQL/MariaDB, `strftime('%Y-%m', col)` for SQLite).
       3. **`GROUP BY` completeness (reject for LLM retry):** When `SELECT` mixes aggregate functions (`SUM`, `COUNT`, `AVG`, `MIN`, `MAX`) with non-aggregated column projections, verify those columns appear in `GROUP BY` and return an actionable correction error if missing.

7. **`CE-1.1-B-T03` — `0`-Row Filter-Mismatch Diagnosis & Bounded Repair**
   - **Owned Files:** `backend/services/sql_agent.py`, `backend/services/sql_engine.py`, `backend/routers/chat.py`, `backend/routers/widget.py`
   - **Design:**
     - Add `diagnose_zero_row_filters(db_conn, sql_query, db_session)` and a combined `execute_sql_with_zero_row_repair(db_conn, nl_res, user_question, db_session=..., allowed_tables=..., max_rows=..., timeout_ceiling=...)` helper in `sql_engine.py`, and wire `chat.py` (SQL + Hybrid branches) and `widget.py` to call it *(author call)*.
     - When `execute_safe_sql()` returns `row_count == 0`, inspect the `sqlglot` AST `WHERE` equality predicates (`col = 'literal'` or `LOWER(col) = 'literal'`) on columns where `ColumnMetadata.is_pii == False` and `not is_pii_column_name(col)` (never probe PII columns).
     - Check cached `ColumnMetadata.sample_data` first; if `sample_data is None`, run at most 1 bounded `SELECT DISTINCT <col> FROM <tbl> WHERE <col> IS NOT NULL LIMIT 25` probe.
     - If actual distinct values exist and the queried literal is absent (e.g., `'California'` vs `'CA'`, `'delivered'` vs `'DELIV'`), feed the actual values back to `SQLAgent` for **1 bounded repair attempt**, re-validate `validate_widget_sql(allowed_tables=...)` when `allowed_tables` is set, and re-execute `execute_safe_sql()` before returning empty.

8. **`CE-1.1-B-T04` — Remove `SELECT * LIMIT 10` Fallback; Return Honest Abstention**
   - **Owned Files:** `backend/services/sql_agent.py`, `backend/services/sql_engine.py`, `backend/routers/chat.py`, `backend/routers/widget.py`, `tests/test_phase7_2_1_sql_agent.py`
   - **Design:**
     - Remove `SELECT * FROM {fallback_table} LIMIT 10;` from both `SQLAgent.run()` (`sql_agent.py:L424-L444`) and `generate_sql_from_nl()` (`sql_engine.py:L525-L544`).
     - On generation failure or exhausted retries, return `{"sql": "", "status": "failed", "error": <reason>, "explanation": <actionable schema/clarification guidance>, "schema_context": ..., "attempts": ..., "corrections_made": ...}`.
     - Ensure `chat.py` (SQL and Hybrid branches) and `widget.py` check `nl_res.get("status") == "failed"` / empty `nl_res.get("sql")` cleanly, returning actionable guidance without executing any fallback table scan or mislabeling a generation failure as a widget table-permission denial.
     - Update `tests/test_phase7_2_1_sql_agent.py:test_sql_agent_exhausted_retries_returns_safe_fallback` to assert `result["status"] == "failed"` and `result["sql"] == ""`.

---

### Milestone `CE-1.2` — First-Class MongoDB Conversational Engine

#### Sprint `CE-1.2-A` — First-Class MongoDB Conversational Engine Hardening

9. **`CE-1.2-A-T01` — Short-TTL Tenant-Scoped MongoDB Catalog Cache**
   - **Owned Files:** `backend/services/mongo_query.py`, `backend/routers/connections.py`, `backend/routers/databases.py`
   - **Design:**
     - Add a thread-safe TTL cache (`get_cached_mongo_catalog(connection, ttl_seconds=120)` and `evict_mongo_catalog_cache(connection_id)`) keyed by `(tenant_id, connection_id, config_hash)` so `auto_select_database()`, `generate_mongo_query()`, and `execute_mongo_query()` share a single `discover_catalog()` call per turn.
     - Hook `evict_mongo_catalog_cache(connection_id)` on connection update, delete, and explicit schema/catalog refresh.

10. **`CE-1.2-A-T02` — Forward `db_session`, `tenant_id`, and `structured_context_text` + `"plan"` Parity**
    - **Owned Files:** `backend/services/sql_engine.py`, `backend/services/mongo_query.py`, `backend/routers/chat.py`
    - **Design:**
      - Update `generate_sql_from_nl()` (`sql_engine.py:L511-L514`) to pass `db_session=db_session`, `tenant_id=tenant_id`, and `structured_context_text=structured_context_text` into `generate_mongo_query()`.
      - Update `generate_mongo_query()` to accept `structured_context_text=None`, inject both `structured_context_text` and approved Glossary terms (`get_approved_glossary_context(db_session, t_id, conn_id)`) into the MongoDB prompt, and return `"plan": plan.model_dump()` alongside `"sql": plan.model_dump_json()` (resolving `KeyError: 'plan'` in `run_ce0_baseline.py`).

11. **`CE-1.2-A-T03` — Bounded `2`-Attempt Validation & Repair Loop in `generate_mongo_query()`**
    - **Owned File:** `backend/services/mongo_query.py`
    - **Design:**
      - Wrap LLM generation + `validate_plan()` in a `max_attempts=2` loop. If attempt 1 raises JSON/Pydantic/allowlist `ValueError`, feed the exact validation error back to `llm_gateway.generate_sync` on attempt 2.
      - Report accurate `"attempts"` (`1` or `2`) and `"corrections_made"` (`attempts > 1`), while preserving `_deterministic_fallback_plan()` when the LLM provider is unavailable/unreachable.

12. **`CE-1.2-A-T04` — Safe Bounded `$unwind` Stage & Multi-DB Disambiguation Scoring**
    - **Owned Files:** `backend/services/mongo_query.py`, `backend/services/query_router.py`
    - **Design:**
      - Add `"$unwind"` to `STAGES` in `mongo_query.py`.
      - In `validate_plan()`, validate `$unwind` in both string form (`"$tags"`) and object form (`{"path": "$tags", "preserveNullAndEmptyArrays": bool}`):
        - Strip leading `$` to get the field path; reject `$$` system variables and any `PRIVATE`/PII path.
        - When `catalog` is provided, verify the field exists in the collection's catalog and has `"array"` in its BSON types (or is a known array path), and register unwound sub-fields if present in the catalog.
      - Update the MongoDB generation prompt to document `$unwind` for array fields.
      - Enhance `auto_select_database()` in `query_router.py` to score both relational connections (cached `TableMetadata`/`ColumnMetadata` table + column name matches) and MongoDB connections (cached collection + field name matches) so multi-DB tenants like `CloudPulse` route accurately between PostgreSQL and MongoDB.

---

## 5. What's Left to the Builder

- Exact scoring weights in `SchemaLinker` and `auto_select_database()`.
- Internal helper function/class names beyond the public contracts named above.
- Exact default TTL values within the 60–300s range for `Engine` pools and MongoDB catalog cache.
- Test fixture organization inside `tests/test_ce1_sql_hardening.py` and `tests/test_ce1_mongo_hardening.py`.

---

## 6. Verification Plan

1. `python -m pytest tests/test_ce1_sql_hardening.py tests/test_ce1_mongo_hardening.py -v`
2. `python -m pytest tests/test_phase7_2_1_sql_agent.py tests/test_governed_joins.py tests/test_ce0_enterprise_seed.py tests/test_ce0_engine_trace.py -v`
3. `python -m pytest tests -q --ignore=tests/manual`
4. `trail.cmd check`
