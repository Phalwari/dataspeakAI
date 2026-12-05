# Phase CE-1 — Production NL-to-SQL & NL-to-MongoDB Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Harden DataSpeakAI's relational NL-to-SQL (`SQLAgent`, `sql_engine.py`, `query_router.py`, `schema_profiler.py`, `join_service.py`) and NL-to-MongoDB (`mongo_query.py`) engines across all 12 tasks of Phase `CE-1` (`CE-1.1-A`, `CE-1.1-B`, `CE-1.2-A`) with `$0` offline deterministic verification.

**Architecture:** Composable `sqlglot` AST validation/linting passes (governed `ApprovedJoin` + FK-fallback edge validation, `1:N` fan-out pre-aggregation guard, `NULLIF` division guard, dialect date truncation, `GROUP BY` completeness) paired with `(tenant_id, connection_id, config_hash)` short-TTL in-process caches for SQLAlchemy engines and MongoDB catalogs, PII-safe enum profiling into `ColumnMetadata.sample_data`, bounded `0`-row repair, honest abstention without `SELECT * LIMIT 10`, and first-class MongoDB parity.

**Tech Stack:** Python 3.10+, FastAPI, SQLAlchemy 2.0, `sqlglot`, Pydantic v2, `pytest`

**Spec:** [2026-12-05-phase-ce1-sql-mongo-hardening-design.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/pull_latest_main_trail/docs/superpowers/specs/2026-12-05-phase-ce1-sql-mongo-hardening-design.md)

## Global Constraints

- Zero new Alembic migrations (reuse `ColumnMetadata.sample_data` JSON column in `backend/models.py:L201`).
- Never store `sample_data` or execute `SELECT DISTINCT` probes on `ColumnMetadata.is_pii == True` columns or PII-named columns.
- Never execute `SELECT * FROM <table> LIMIT 10` on failed SQL generation.
- Never pass `init_command: SET SESSION MAX_EXECUTION_TIME=6000` in `pymysql` `connect_args` for MariaDB pooled engines (apply post-connect inside `try/except`).
- Never expose MongoDB `PRIVATE`/PII fields in catalog cache, `$unwind` paths, or query results.
- All Phase `CE-1` verification runs `$0` offline via `pytest` against the 3-tenant `CE-0` fixtures; run `trail.cmd check` before final commit.

## Review Focus

- Empty/stale relational catalog on a newly connected DB in `query_router.py` triggers exactly 1 lazy `sync_database_catalog()` and 0 live connections on subsequent turns (pinned in Task 1).
- High-cardinality non-PII text columns (`> 50` distinct values) store `[]` sentinel in `ColumnMetadata.sample_data` so lazy backfill does not re-probe on every turn (pinned in Task 3).
- Division already guarded by `NULLIF(...)` or `CASE WHEN denom > 0 THEN ...` is not double-wrapped by `lint_sql_semantics()` (pinned in Task 6).
- Widget SQL `0`-row repair re-runs `validate_widget_sql(allowed_tables=...)` on the repaired SQL before executing, blocking any repair that escapes `allowed_tables` (pinned in Task 7).
- MongoDB `$unwind` rejects `$$` system variables, `PRIVATE` paths (e.g., `$user_email`), and non-array catalog fields (pinned in Task 12).

## File Structure

| File | Responsibility |
|---|---|
| `backend/services/schema_profiler.py` | Canonical PII column detector and PII-safe low-cardinality enum profiler (`ColumnMetadata.sample_data`) + prompt hint builder |
| `backend/services/db_pool.py` | Short-TTL (`300s`) bounded SQLAlchemy `Engine` pool keyed by `(connection_id, config_hash)` with `evict_connection_engines` |
| `backend/services/query_router.py` | Catalog-only table/column routing in `auto_select_database` & `classify_query_route`, plus Postgres vs MongoDB disambiguation scoring |
| `backend/services/sql_agent.py` | `SchemaLinker` pruning (`<= 12` tables + 1-hop neighbors), `lint_sql_semantics`, `diagnose_zero_row_filters`, `1:N` join AST check, honest abstention |
| `backend/services/join_service.py` | Option A `get_approved_joins_prompt_context` & `validate_sql_joins_ast` |
| `backend/services/sql_engine.py` | `evict_engine_pool`, `execute_sql_with_zero_row_repair`, `sync_database_catalog` enum hook, honest abstention, Mongo forwarding |
| `backend/services/mongo_query.py` | Short-TTL tenant-scoped catalog cache, glossary/structured context parity, `"plan"` key, 2-attempt repair loop, safe `$unwind` |
| `backend/routers/connections.py`, `backend/routers/databases.py` | Evict SQL engine pool & Mongo catalog cache on connection update/delete/refresh |
| `backend/routers/chat.py`, `backend/routers/widget.py` | Wire `execute_sql_with_zero_row_repair` and clean failed-generation abstention |
| `backend/scripts/seed_enterprise_tenants.py` | Populate non-PII enum `sample_data` during 3-tenant seed |
| `tests/test_ce1_sql_hardening.py`, `tests/test_ce1_mongo_hardening.py`, `tests/test_phase7_2_1_sql_agent.py` | Deterministic `$0` offline verification for all 12 tasks + updated abstention test |

---

### Task 1 (`CE-1.1-A-T01`): Catalog-Only Routing in `query_router.py`

**Files:**
- Modify: `backend/services/query_router.py:114-190,334-360`
- Test: `tests/test_ce1_sql_hardening.py`

**Interfaces:**
- Consumes: `models.DatabaseSchema`, `models.TableMetadata`, `models.ColumnMetadata`, `services.sql_engine.sync_database_catalog`, `services.mongo_query.get_cached_mongo_catalog` (Task 9, with safe fallback to `open_database`+`discover_catalog` until Task 9 lands).
- Produces: `_get_catalog_table_and_column_names(conn: models.DatabaseConnection, db: Session) -> tuple[set[str], set[str]]`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ce1_sql_hardening.py
def test_router_no_reflection_on_cataloged_db(ce0_seeded_db, monkeypatch):
    def fail_create_engine(*args, **kwargs):
        raise AssertionError("Live create_engine must not run on cataloged DB")
    monkeypatch.setattr("services.query_router.create_engine", fail_create_engine)
    decision = classify_query_route("Show total NorthStar orders by state", northstar_tenant_id, ce0_seeded_db)
    assert decision.route_type in {"sql", "hybrid"}
    assert decision.database_id is not None

def test_router_lazy_sync_once_on_empty_catalog(db_session, uncataloged_sqlite_conn, monkeypatch):
    sync_calls = []
    monkeypatch.setattr("services.sql_engine.sync_database_catalog", lambda c, db: sync_calls.append(c.id))
    _get_catalog_table_and_column_names(uncataloged_sqlite_conn, db_session)
    assert len(sync_calls) == 1
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k router_no_reflection -v`
Expected: FAIL (`_get_catalog_table_and_column_names` not defined / `create_engine` called).

- [ ] **Step 3: Implement `_get_catalog_table_and_column_names` and update `auto_select_database` and `classify_query_route` in `backend/services/query_router.py`**

Read `DatabaseSchema -> TableMetadata -> ColumnMetadata` for relational DBs; if no `DatabaseSchema` or 0 `TableMetadata` rows exist, call `sync_database_catalog(conn, db)` once and re-query. Remove `create_engine(..., poolclass=NullPool)` / `inspect(engine)` from both `auto_select_database()` and `classify_query_route()`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k "router_no_reflection or router_lazy_sync" -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/query_router.py tests/test_ce1_sql_hardening.py
git commit -m "feat(ce-1): remove live NullPool reflection from query_router (CE-1.1-A-T01)"
```

---

### Task 2 (`CE-1.1-A-T02`): `SchemaLinker` Table Pruning in `sql_agent.py`

**Files:**
- Modify: `backend/services/sql_agent.py:32-115,269-325`
- Test: `tests/test_ce1_sql_hardening.py`

**Interfaces:**
- Consumes: `models.DatabaseSchema`, `models.TableMetadata`, `models.ColumnMetadata`, `models.TableRelationship`, `models.ApprovedJoin`.
- Produces: `class SchemaLinker` with:
  - `select_tables(self, user_question: str, db_conn: models.DatabaseConnection, db_session: Optional[Session], allowed_tables: Optional[List[str]] = None, glossary_text: Optional[str] = None, structured_context_text: Optional[str] = None, max_tables: int = 12) -> List[str]`
  - `format_pruned_schema_context(self, db_conn: models.DatabaseConnection, db_session: Optional[Session], selected_tables: List[str], enum_hints: Optional[str] = None) -> str`

- [ ] **Step 1: Write the failing test**

```python
def test_schema_linker_prunes_large_schema_with_neighbors(db_session, thirty_table_conn):
    linker = SchemaLinker(max_tables=12)
    selected = linker.select_tables(
        "What is the total invoice amount per organization?",
        thirty_table_conn,
        db_session,
        allowed_tables=None,
    )
    assert len(selected) <= 12
    assert "invoices" in selected
    assert "organizations" in selected  # 1-hop FK/ApprovedJoin neighbor preserved
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k schema_linker -v`
Expected: FAIL (`SchemaLinker` not defined).

- [ ] **Step 3: Implement `SchemaLinker` and wire it into `SQLAgent.run()` in `backend/services/sql_agent.py`**

Score tables by token overlap across table names, column names, `glossary_text`, and `structured_context_text`; when accessible tables `> max_tables` (`12`), pick top-scoring tables and expand 1-hop `TableRelationship`/`ApprovedJoin` neighbors without exceeding `max_tables` or dropping direct matches, strictly respecting `allowed_tables`. Keep `validate_ast_identifiers()` validating against full `known_schema`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k schema_linker -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/sql_agent.py tests/test_ce1_sql_hardening.py
git commit -m "feat(ce-1): add SchemaLinker top-12 table pruning with 1-hop neighbors (CE-1.1-A-T02)"
```

---

### Task 3 (`CE-1.1-A-T03`): PII-Safe Enum Value Profiling & Prompt Linking

**Files:**
- Create: `backend/services/schema_profiler.py`
- Modify: `backend/services/sql_engine.py:109-155,548`
- Modify: `backend/services/sql_agent.py:292-325`
- Modify: `backend/scripts/seed_enterprise_tenants.py:420-445`
- Test: `tests/test_ce1_sql_hardening.py`

**Interfaces:**
- Consumes: `models.DatabaseSchema`, `models.TableMetadata`, `models.ColumnMetadata`, `services.sql_engine.get_connection_url` / `get_pooled_engine`.
- Produces in `backend/services/schema_profiler.py`:
  - `is_pii_column_name(col_name: str) -> bool`
  - `profile_non_pii_enums(db_conn: models.DatabaseConnection, db_session: Session, max_distinct: int = 50, only_missing: bool = False, table_names: Optional[List[str]] = None) -> Dict[str, List[str]]`
  - `get_enum_prompt_hints(user_question: str, db_conn: models.DatabaseConnection, db_session: Optional[Session], table_names: Optional[List[str]] = None) -> str`

- [ ] **Step 1: Write the failing tests**

```python
def test_enum_linking_skips_pii_and_caches_high_cardinality(ce0_seeded_db, northstar_conn, medvista_conn, monkeypatch):
    # 1. MedVista PII columns never store sample_data
    med_cols = (
        ce0_seeded_db.query(models.ColumnMetadata)
        .join(models.TableMetadata)
        .join(models.DatabaseSchema)
        .filter(models.DatabaseSchema.connection_id == medvista_conn.id, models.ColumnMetadata.is_pii == True)
        .all()
    )
    assert all(c.sample_data is None for c in med_cols)

    # 2. NorthStar coded enums populate sample_data (<= 50) & inject into prompt hints
    hints = get_enum_prompt_hints("Show California delivered orders", northstar_conn, ce0_seeded_db, ["orders", "customers"])
    assert "'CA'" in hints or "CA" in hints
    assert "DELIV" in hints

    # 3. High-cardinality (>50 distinct) stores [] sentinel so lazy backfill does not re-probe
    # Verify second call with only_missing=True executes 0 SELECT DISTINCT queries
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k enum_linking -v`
Expected: FAIL (`services.schema_profiler` not found).

- [ ] **Step 3: Create `backend/services/schema_profiler.py` and wire into `sync_database_catalog()`, `seed_enterprise_tenants.py`, and `SQLAgent.run()`**

Unify both PII regexes from `sql_engine.py` (`email|e.?mail|password|passwd|secret|token|ssn|phone|credit|card|cvv|hash|salary|auth|address|street_address|dob|date.?of.?birth|api.?key|private.?key`). Run `SELECT DISTINCT <quoted_col> FROM <quoted_tbl> WHERE <quoted_col> IS NOT NULL LIMIT 51` only for non-PII text/categorical columns; store sorted strings when `1 <= len <= 50` and `[]` sentinel when `> 50` or `0`. Clear/keep `None` on `is_pii == True`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k enum_linking -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/schema_profiler.py backend/services/sql_engine.py backend/services/sql_agent.py backend/scripts/seed_enterprise_tenants.py tests/test_ce1_sql_hardening.py
git commit -m "feat(ce-1): add PII-safe enum profiling and prompt linking (CE-1.1-A-T03)"
```

---

### Task 4 (`CE-1.1-A-T04`): Short-TTL Bounded `Engine` Pool per `(connection_id, config_hash)`

**Files:**
- Modify: `backend/services/db_pool.py:1-90`
- Modify: `backend/services/sql_engine.py:60-158,660-735`
- Modify: `backend/services/sql_agent.py:225-268`
- Modify: `backend/routers/connections.py:235-285`
- Modify: `backend/routers/databases.py:176-200`
- Test: `tests/test_ce1_sql_hardening.py`

**Interfaces:**
- Consumes: `services.db_pool.get_engine`, `invalidate_engine`, `clear_engine_cache`.
- Produces:
  - `backend/services/db_pool.py`: `get_engine(url: str, connect_args: Mapping[str, Any] | None = None, connection_id: int | None = None, ttl_seconds: float = 300.0) -> Engine`, `evict_connection_engines(connection_id: int) -> int`
  - `backend/services/sql_engine.py`: `get_pooled_engine(db_conn_or_url: models.DatabaseConnection | str, connect_args: Mapping[str, Any] | None = None) -> Engine`, `evict_engine_pool(connection_id: int) -> int`

- [ ] **Step 1: Write the failing test**

```python
def test_engine_pool_reuses_and_evicts_on_change(northstar_conn):
    clear_engine_cache()
    e1 = get_pooled_engine(northstar_conn)
    e2 = get_pooled_engine(northstar_conn)
    assert e1 is e2
    evicted = evict_engine_pool(northstar_conn.id)
    assert evicted >= 1
    e3 = get_pooled_engine(northstar_conn)
    assert e3 is not e1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k engine_pool -v`
Expected: FAIL (`evict_engine_pool` not defined / `get_pooled_engine` signature mismatch).

- [ ] **Step 3: Implement TTL & `connection_id` indexing in `db_pool.py`, wire `get_pooled_engine`/`evict_engine_pool` in `sql_engine.py`, `sql_agent.py`, `connections.py`, and `databases.py`**

Preserve `invalidate_engine()`, `clear_engine_cache()`, and `create_engine` mock detection for existing tests. Apply MariaDB `MAX_EXECUTION_TIME` post-connect inside `try/except`, never in `connect_args["init_command"]`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k engine_pool -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/db_pool.py backend/services/sql_engine.py backend/services/sql_agent.py backend/routers/connections.py backend/routers/databases.py tests/test_ce1_sql_hardening.py
git commit -m "feat(ce-1): extend db_pool with TTL and connection_id eviction (CE-1.1-A-T04)"
```

---

### Task 5 (`CE-1.1-B-T01`): Option A `ApprovedJoin` Prompt Injection, Edge Validation & `1:N` Fan-Out Guard

**Files:**
- Modify: `backend/services/join_service.py:183-286`
- Modify: `backend/services/sql_agent.py:115-202,292-415`
- Test: `tests/test_ce1_sql_hardening.py`

**Interfaces:**
- Consumes: `models.ApprovedJoin`, `models.TableRelationship`, `models.ColumnMetadata`, `sqlglot.exp`.
- Produces in `backend/services/join_service.py`:
  - `get_approved_joins_prompt_context(db_session: Optional[Session], tenant_id: Optional[int], connection_id: Optional[int]) -> str`
  - `validate_sql_joins_ast(parsed_ast: Any, db_conn: models.DatabaseConnection, db_session: Optional[Session], tenant_id: Optional[int]) -> Tuple[bool, Optional[str]]`

- [ ] **Step 1: Write the failing test**

```python
def test_fanout_and_governed_join_validation(ce0_seeded_db, northstar_conn, cloudpulse_pg_conn):
    # 1. Direct SUM(orders.total_amount) joined to 1:N order_items without CTE is blocked
    bad_sql = "SELECT SUM(o.total_amount) FROM orders o JOIN order_items oi ON o.id = oi.order_id"
    ok, err = validate_sql_joins_ast(sqlglot.parse_one(bad_sql), northstar_conn, ce0_seeded_db, northstar_conn.tenant_id)
    assert not ok and "fan-out" in err.lower()

    # 2. CTE pre-aggregated query is allowed
    good_sql = (
        "WITH line_totals AS (SELECT order_id, SUM(line_total) AS items_total FROM order_items GROUP BY order_id) "
        "SELECT SUM(o.total_amount) FROM orders o JOIN line_totals lt ON o.id = lt.order_id"
    )
    ok2, err2 = validate_sql_joins_ast(sqlglot.parse_one(good_sql), northstar_conn, ce0_seeded_db, northstar_conn.tenant_id)
    assert ok2 and err2 is None

    # 3. CROSS JOIN / cartesian join is always blocked
    cross_sql = "SELECT o.id FROM orders o CROSS JOIN customers c"
    ok3, _ = validate_sql_joins_ast(sqlglot.parse_one(cross_sql), northstar_conn, ce0_seeded_db, northstar_conn.tenant_id)
    assert not ok3
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k fanout -v`
Expected: FAIL (`validate_sql_joins_ast` not defined).

- [ ] **Step 3: Implement `get_approved_joins_prompt_context` and `validate_sql_joins_ast` in `join_service.py` and wire into `SQLAgent.run()`**

Implement **Option A**: enforce `ApprovedJoin` when policies exist on the connection; fall back to `TableRelationship`/`ColumnMetadata.foreign_key_target` when zero `ApprovedJoin` rows exist (inferring `one_to_one` if FK is PK/unique, else `one_to_many`). Block `CROSS JOIN`/unkeyed joins, `many_to_many`, and `SUM`/`AVG` on parent-side columns across direct/transitive `1:N` joins unless pre-aggregated in a CTE/subquery (allowing `COUNT(*)`/`COUNT(DISTINCT ...)`).

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k fanout -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/join_service.py backend/services/sql_agent.py tests/test_ce1_sql_hardening.py
git commit -m "feat(ce-1): enforce Option A ApprovedJoin edges and 1:N fan-out guard (CE-1.1-B-T01)"
```

---

### Task 6 (`CE-1.1-B-T02`): Deterministic SQL Semantic Lints (`NULLIF`, Date Truncation, `GROUP BY`)

**Files:**
- Modify: `backend/services/sql_agent.py:115-202,375-415`
- Test: `tests/test_ce1_sql_hardening.py`

**Interfaces:**
- Produces in `backend/services/sql_agent.py`: `lint_sql_semantics(sql_query: str, dialect: Optional[str] = None) -> Tuple[str, List[str], bool]`

- [ ] **Step 1: Write the failing test**

```python
def test_semantic_lint_nullif_date_trunc_and_groupby():
    # 1. Unguarded division rewritten with NULLIF(..., 0); already-guarded CASE/NULLIF untouched
    rewritten, errs, changed = lint_sql_semantics("SELECT revenue / total_orders FROM metrics", "postgres")
    assert changed and not errs and "NULLIF(total_orders, 0)" in rewritten

    already_safe = "SELECT CASE WHEN total_orders > 0 THEN revenue / total_orders ELSE 0 END FROM metrics"
    rewritten_safe, errs_safe, changed_safe = lint_sql_semantics(already_safe, "postgres")
    assert not errs_safe and "NULLIF" not in rewritten_safe

    # 2. Dialect date truncation normalized for sqlite vs mysql vs postgres
    sq_sql, sq_errs, _ = lint_sql_semantics("SELECT DATE_TRUNC('month', created_at), COUNT(*) FROM orders GROUP BY 1", "sqlite")
    assert not sq_errs and "strftime" in sq_sql.lower()

    # 3. Missing GROUP BY column returns error for LLM retry
    _, gb_errs, _ = lint_sql_semantics("SELECT region, SUM(total_amount) FROM orders", "postgres")
    assert len(gb_errs) >= 1 and "GROUP BY" in gb_errs[0]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k semantic_lint -v`
Expected: FAIL (`lint_sql_semantics` not defined).

- [ ] **Step 3: Implement `lint_sql_semantics` in `backend/services/sql_agent.py` and call it before `execute_dry_run_rollback` in `SQLAgent.run()`**

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k semantic_lint -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/sql_agent.py tests/test_ce1_sql_hardening.py
git commit -m "feat(ce-1): add deterministic NULLIF, date truncation, and GROUP BY lints (CE-1.1-B-T02)"
```

---

### Task 7 (`CE-1.1-B-T03`): `0`-Row Filter-Mismatch Diagnosis & Bounded Repair

**Files:**
- Modify: `backend/services/sql_agent.py:269-448`
- Modify: `backend/services/sql_engine.py:629-789`
- Modify: `backend/routers/chat.py:1402-1425,1627-1645`
- Modify: `backend/routers/widget.py:610-635`
- Test: `tests/test_ce1_sql_hardening.py`

**Interfaces:**
- Consumes: `services.schema_profiler.is_pii_column_name`, `services.sql_engine.validate_widget_sql`, `services.sql_engine.execute_safe_sql`.
- Produces:
  - `SQLAgent.diagnose_zero_row_filters(self, db_conn: models.DatabaseConnection, sql_query: str, db_session: Optional[Session] = None) -> List[Dict[str, Any]]`
  - `execute_sql_with_zero_row_repair(db_conn: models.DatabaseConnection, nl_res: Dict[str, Any], user_question: str, db_session: Optional[Session] = None, allowed_tables: Optional[List[str]] = None, max_rows: int = 100, timeout_ceiling: float = 12.0) -> Tuple[Dict[str, Any], Dict[str, Any]]` in `backend/services/sql_engine.py`.

- [ ] **Step 1: Write the failing test**

```python
def test_zero_row_repair_recovers_coded_enum_without_probing_pii(ce0_seeded_db, northstar_conn, medvista_conn, monkeypatch):
    # NorthStar: attempt 1 queries state = 'California' (0 rows) -> diagnosed 'CA' -> repaired SQL returns rows
    # Widget allowed_tables guard re-runs validate_widget_sql on repaired SQL
    # MedVista: equality filter on is_pii=True column (ssn) triggers 0 SELECT DISTINCT probes
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k zero_row_repair -v`
Expected: FAIL (`execute_sql_with_zero_row_repair` not defined).

- [ ] **Step 3: Implement `diagnose_zero_row_filters` in `sql_agent.py`, `execute_sql_with_zero_row_repair` in `sql_engine.py`, and wire into `chat.py` and `widget.py`**

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k zero_row_repair -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/sql_agent.py backend/services/sql_engine.py backend/routers/chat.py backend/routers/widget.py tests/test_ce1_sql_hardening.py
git commit -m "feat(ce-1): add bounded 0-row filter-mismatch diagnosis and repair (CE-1.1-B-T03)"
```

---

### Task 8 (`CE-1.1-B-T04`): Remove `SELECT * LIMIT 10` Fallback; Return Honest Abstention

**Files:**
- Modify: `backend/services/sql_agent.py:421-448`
- Modify: `backend/services/sql_engine.py:525-545`
- Modify: `backend/routers/chat.py:1390-1405,1625-1647`
- Modify: `backend/routers/widget.py:610-635`
- Modify: `tests/test_phase7_2_1_sql_agent.py:154-167`
- Test: `tests/test_ce1_sql_hardening.py`

**Interfaces:**
- Produces: `SQLAgent.run()` and `generate_sql_from_nl()` failure return contract: `{"sql": "", "status": "failed", "error": str, "explanation": str, "schema_context": str, "attempts": int, "corrections_made": bool}`.

- [ ] **Step 1: Write the failing test**

```python
def test_honest_abstention_never_runs_select_star(mock_db_conn, monkeypatch):
    monkeypatch.setattr("services.sql_agent.llm_gateway.generate_sync", lambda **kw: "INVALID SQL HERE")
    res = SQLAgent(max_attempts=2).run(mock_db_conn, "Show revenue")
    assert res["status"] == "failed"
    assert res["sql"] == ""
    assert "SELECT *" not in res["sql"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k honest_abstention -v`
Expected: FAIL (`res["sql"]` contains `SELECT * FROM ... LIMIT 10;`).

- [ ] **Step 3: Remove `SELECT * LIMIT 10` from `sql_agent.py` and `sql_engine.py`, handle `status == "failed"` / empty `sql` in `chat.py` and `widget.py`, and update `tests/test_phase7_2_1_sql_agent.py::test_sql_agent_exhausted_retries_returns_safe_fallback`**

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ce1_sql_hardening.py -k honest_abstention -v; python -m pytest tests/test_phase7_2_1_sql_agent.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/sql_agent.py backend/services/sql_engine.py backend/routers/chat.py backend/routers/widget.py tests/test_phase7_2_1_sql_agent.py tests/test_ce1_sql_hardening.py
git commit -m "feat(ce-1): remove SELECT * LIMIT 10 fallback and return honest abstention (CE-1.1-B-T04)"
```

---

### Task 9 (`CE-1.2-A-T01`): Short-TTL Tenant-Scoped MongoDB Catalog Cache

**Files:**
- Modify: `backend/services/mongo_query.py:138-145,214-276`
- Modify: `backend/services/query_router.py:153-168`
- Modify: `backend/routers/connections.py:244-283`
- Modify: `backend/routers/databases.py:193-198`
- Test: `tests/test_ce1_mongo_hardening.py`

**Interfaces:**
- Produces in `backend/services/mongo_query.py`:
  - `get_cached_mongo_catalog(connection: models.DatabaseConnection, ttl_seconds: float = 120.0) -> dict`
  - `evict_mongo_catalog_cache(connection_id: int | None = None) -> int`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_ce1_mongo_hardening.py
def test_catalog_cache_single_discovery_and_eviction(cloudpulse_mongo_conn, monkeypatch):
    evict_mongo_catalog_cache()
    calls = []
    orig = discover_catalog
    monkeypatch.setattr("services.mongo_query.discover_catalog", lambda db: calls.append(1) or orig(db))
    c1 = get_cached_mongo_catalog(cloudpulse_mongo_conn)
    c2 = get_cached_mongo_catalog(cloudpulse_mongo_conn)
    assert c1 == c2 and len(calls) == 1
    evict_mongo_catalog_cache(cloudpulse_mongo_conn.id)
    get_cached_mongo_catalog(cloudpulse_mongo_conn)
    assert len(calls) == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce1_mongo_hardening.py -k catalog_cache -v`
Expected: FAIL (`get_cached_mongo_catalog` not defined).

- [ ] **Step 3: Implement `get_cached_mongo_catalog` and `evict_mongo_catalog_cache` in `mongo_query.py`, wire into `generate_mongo_query`, `execute_mongo_query`, `query_router.auto_select_database`, `connections.py`, and `databases.py`**

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce1_mongo_hardening.py -k catalog_cache -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/mongo_query.py backend/services/query_router.py backend/routers/connections.py backend/routers/databases.py tests/test_ce1_mongo_hardening.py
git commit -m "feat(ce-1): add short-TTL tenant-scoped MongoDB catalog cache (CE-1.2-A-T01)"
```

---

### Task 10 (`CE-1.2-A-T02`): Forward `db_session`, `tenant_id`, `structured_context_text` & `"plan"` Parity

**Files:**
- Modify: `backend/services/sql_engine.py:511-514`
- Modify: `backend/services/mongo_query.py:214-268`
- Modify: `backend/routers/chat.py:1621`
- Test: `tests/test_ce1_mongo_hardening.py`

**Interfaces:**
- Produces: `generate_mongo_query(connection, question, *, allowed_tables=None, conversation_history=None, tenant_id=None, db_session=None, structured_context_text=None) -> Dict[str, Any]` returning `"plan": plan.model_dump()` alongside `"sql": plan.model_dump_json()`.

- [ ] **Step 1: Write the failing test**

```python
def test_context_parity_glossary_and_plan_key(ce0_seeded_db, cloudpulse_mongo_conn, monkeypatch):
    captured = {}
    def fake_gen(**kw):
        captured["prompt"] = kw["prompt"]
        return '{"collection": "product_events", "pipeline": [{"$count": "total"}]}'
    monkeypatch.setattr("services.llm_generation_service.llm_gateway.generate_sync", fake_gen)
    res = generate_sql_from_nl(
        cloudpulse_mongo_conn,
        "Count product events",
        db_session=ce0_seeded_db,
        tenant_id=cloudpulse_mongo_conn.tenant_id,
        structured_context_text="Active filter: plan_tier=enterprise",
    )
    assert "plan" in res and res["plan"]["collection"] == "product_events"
    assert "Active filter: plan_tier=enterprise" in captured["prompt"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce1_mongo_hardening.py -k context_parity -v`
Expected: FAIL (`"plan"` missing / `structured_context_text` not forwarded).

- [ ] **Step 3: Update `sql_engine.py`, `mongo_query.py`, and `chat.py` Hybrid branch to forward `db_session`, `tenant_id`, and `structured_context_text` and include `"plan"` in Mongo return dicts**

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce1_mongo_hardening.py -k context_parity -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/sql_engine.py backend/services/mongo_query.py backend/routers/chat.py tests/test_ce1_mongo_hardening.py
git commit -m "feat(ce-1): forward context/glossary and return plan key in MongoDB path (CE-1.2-A-T02)"
```

---

### Task 11 (`CE-1.2-A-T03`): Bounded `2`-Attempt Validation & Repair Loop in `generate_mongo_query`

**Files:**
- Modify: `backend/services/mongo_query.py:214-268`
- Test: `tests/test_ce1_mongo_hardening.py`

**Interfaces:**
- Produces: `generate_mongo_query(..., max_attempts: int = 2)` returning accurate `"attempts"` (`1` or `2`) and `"corrections_made"` (`bool`), preserving `_deterministic_fallback_plan()` on provider outage.

- [ ] **Step 1: Write the failing test**

```python
def test_repair_loop_fixes_invalid_plan_in_two_attempts(cloudpulse_mongo_conn, monkeypatch):
    prompts = []
    responses = [
        '{"collection": "product_events", "pipeline": [{"$where": "1==1"}]}',
        '{"collection": "product_events", "pipeline": [{"$count": "total"}]}',
    ]
    def fake_gen(**kw):
        prompts.append(kw["prompt"])
        return responses.pop(0)
    monkeypatch.setattr("services.llm_generation_service.llm_gateway.generate_sync", fake_gen)
    res = generate_mongo_query(cloudpulse_mongo_conn, "How many product events?")
    assert res["attempts"] == 2
    assert res["corrections_made"] is True
    assert "not read-only or is unsupported" in prompts[1]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce1_mongo_hardening.py -k repair_loop -v`
Expected: FAIL (`attempts == 1` / falls back without retrying).

- [ ] **Step 3: Implement bounded `2`-attempt `validate_plan()` feedback loop in `generate_mongo_query()`**

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce1_mongo_hardening.py -k repair_loop -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/mongo_query.py tests/test_ce1_mongo_hardening.py
git commit -m "feat(ce-1): add bounded 2-attempt validation repair loop in mongo_query (CE-1.2-A-T03)"
```

---

### Task 12 (`CE-1.2-A-T04`): Safe Bounded `$unwind` Stage & Multi-DB Disambiguation Scoring

**Files:**
- Modify: `backend/services/mongo_query.py:28-105,225-240`
- Modify: `backend/services/query_router.py:114-190`
- Test: `tests/test_ce1_mongo_hardening.py`

**Interfaces:**
- Consumes: `get_cached_mongo_catalog`, `_get_catalog_table_and_column_names`.
- Produces: `$unwind` support in `STAGES` + `validate_plan()` (string & object form, array type check, `$$` and `PRIVATE` rejection), and multi-DB disambiguation scoring in `query_router.auto_select_database()`.

- [ ] **Step 1: Write the failing test**

```python
def test_unwind_validation_and_cloudpulse_multidb_routing(ce0_seeded_db, cloudpulse_pg_conn, cloudpulse_mongo_conn):
    cat = get_cached_mongo_catalog(cloudpulse_mongo_conn)
    # 1. Valid $unwind on array field 'tags' passes & executes
    plan = validate_plan({"collection": "support_ticket_threads", "pipeline": [{"$unwind": "$tags"}, {"$count": "total"}]}, cat)
    assert plan.collection == "support_ticket_threads"

    # 2. Reject $$ system var, PRIVATE field, and non-array field
    for bad_unwind in ("$$ROOT", "$user_email", "$status"):
        with pytest.raises(ValueError):
            validate_plan({"collection": "support_ticket_threads", "pipeline": [{"$unwind": bad_unwind}]}, cat)

    # 3. CloudPulse multi-DB disambiguation: product_events -> MongoDB, invoices -> Postgres
    assert auto_select_database("Count product_events by event_type", cloudpulse_pg_conn.tenant_id, ce0_seeded_db).id == cloudpulse_mongo_conn.id
    assert auto_select_database("Sum invoices total_amount", cloudpulse_pg_conn.tenant_id, ce0_seeded_db).id == cloudpulse_pg_conn.id
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce1_mongo_hardening.py -k unwind_validation -v`
Expected: FAIL (`$unwind` rejected as unsupported stage).

- [ ] **Step 3: Implement `$unwind` allowlist/validation in `mongo_query.py` and multi-DB table/column/collection/field scoring in `query_router.auto_select_database()`**

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ce1_mongo_hardening.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/mongo_query.py backend/services/query_router.py tests/test_ce1_mongo_hardening.py
git commit -m "feat(ce-1): add safe bounded unwind and multi-DB disambiguation scoring (CE-1.2-A-T04)"
```

---

### Task 13: Phase `CE-1` Verification, `todo.md` Archival & `CHANGELOG.md` Closeout

**Files:**
- Modify: `todo.md`
- Modify: `CHANGELOG.md`

- [ ] **Step 1: Run all Phase `CE-1` and regression verification commands**

```powershell
python -m pytest tests/test_ce1_sql_hardening.py tests/test_ce1_mongo_hardening.py -v
python -m pytest tests/test_phase7_2_1_sql_agent.py tests/test_governed_joins.py tests/test_ce0_enterprise_seed.py tests/test_ce0_engine_trace.py -v
python -m pytest tests -q --ignore=tests/manual
trail.cmd check
```
Expected: All pass with 0 failures and `trail.cmd check` passes cleanly.

- [ ] **Step 2: Archive all 12 completed `CE-1` tasks in `todo.md` and update `CHANGELOG.md` under `## [Unreleased]`**

- [ ] **Step 3: Commit closeout**

```bash
git add todo.md CHANGELOG.md
git commit -m "docs(ce-1): archive Phase CE-1 tasks and update CHANGELOG"
```
