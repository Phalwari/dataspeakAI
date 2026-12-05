"""Phase CE-1 Sprint CE-1.1-A & CE-1.1-B deterministic offline SQL hardening tests."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Dict

import pytest
from sqlalchemy.orm import Session

import models
from services.crypto_service import encrypt_secret
from services.query_router import (
    _get_catalog_table_and_column_names,
    auto_select_database,
    classify_query_route,
)
from tests.fixtures.ce_tenants.schemas_and_data import (
    APPROVED_JOIN_SPECS,
    build_sqlite_databases,
    get_sqlite_schema_metadata,
)


def _create_ce_tenant_with_catalog(
    db: Session,
    tmp_path: Path,
    slug: str = "northstar",
    db_key: str = "northstar_ops",
    with_catalog: bool = True,
) -> tuple[models.Tenant, models.DatabaseConnection, Path]:
    db_paths = build_sqlite_databases(tmp_path / "sql")
    sqlite_path = db_paths[db_key]

    tenant = models.Tenant(name=f"Tenant_{slug}")
    db.add(tenant)
    db.flush()

    conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name=f"{slug} | {db_key}",
        db_type="sqlite",
        host="localhost",
        port=0,
        database=str(sqlite_path),
        username="",
        password="",
        connection_string=encrypt_secret(f"sqlite:///{sqlite_path.as_posix()}"),
        status="active",
    )
    db.add(conn)
    db.flush()

    if with_catalog:
        schema = models.DatabaseSchema(connection_id=conn.id, schema_name="main")
        db.add(schema)
        db.flush()
        for t_spec in get_sqlite_schema_metadata(sqlite_path, db_key):
            tbl = models.TableMetadata(
                schema_id=schema.id,
                table_name=t_spec["table_name"],
                row_count_estimate=t_spec["row_count_estimate"],
            )
            db.add(tbl)
            db.flush()
            for c_spec in t_spec["columns"]:
                db.add(
                    models.ColumnMetadata(
                        table_id=tbl.id,
                        column_name=c_spec["column_name"],
                        data_type=c_spec["data_type"],
                        is_pii=c_spec["is_pii"],
                        is_primary_key=c_spec["is_primary_key"],
                        is_foreign_key=c_spec["is_foreign_key"],
                        foreign_key_target=c_spec["foreign_key_target"],
                        is_nullable=c_spec["is_nullable"],
                    )
                )
        for j_spec in APPROVED_JOIN_SPECS.get(db_key, []):
            db.add(
                models.ApprovedJoin(
                    tenant_id=tenant.id,
                    connection_id=conn.id,
                    schema_id=schema.id,
                    source_table=j_spec["source_table"],
                    source_columns=j_spec["source_columns"],
                    target_table=j_spec["target_table"],
                    target_columns=j_spec["target_columns"],
                    cardinality=j_spec["cardinality"],
                    direction=j_spec["direction"],
                    source_kind="foreign_key",
                    status="approved",
                )
            )
    db.commit()
    return tenant, conn, sqlite_path


def test_router_no_reflection_on_cataloged_db(isolated_db: Session, tmp_path: Path, monkeypatch):
    tenant, conn, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path, "northstar", "northstar_ops", True)

    def fail_create_engine(*args, **kwargs):
        raise AssertionError("Live create_engine must not run on cataloged DB")

    monkeypatch.setattr("sqlalchemy.create_engine", fail_create_engine)
    decision = classify_query_route("Show total orders by state_code", tenant.id, isolated_db)
    assert decision.route_type in {"sql", "hybrid"}
    assert decision.database_id == conn.id

    # Also ensure auto_select_database with multiple cataloged DBs performs 0 live connections
    _, conn2, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path / "c2", "cloudpulse", "cloudpulse_billing", True)
    conn2.tenant_id = tenant.id
    isolated_db.commit()
    selected = auto_select_database("Show total orders", tenant.id, isolated_db)
    assert selected is not None and selected.id == conn.id


def test_router_lazy_sync_once_on_empty_catalog(isolated_db: Session, tmp_path: Path, monkeypatch):
    tenant, conn, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path, "northstar_empty", "northstar_ops", False)

    import services.sql_engine as sql_engine_mod
    orig_sync = sql_engine_mod.sync_database_catalog
    sync_calls = []

    def spy_sync(c, db):
        sync_calls.append(c.id)
        return orig_sync(c, db)

    monkeypatch.setattr("services.sql_engine.sync_database_catalog", spy_sync)

    tables_1, cols_1 = _get_catalog_table_and_column_names(conn, isolated_db)
    assert len(sync_calls) == 1
    assert "orders" in tables_1
    assert "state_code" in cols_1

    # Second call reads persisted catalog with 0 additional syncs
    tables_2, _ = _get_catalog_table_and_column_names(conn, isolated_db)
    assert len(sync_calls) == 1
    assert "orders" in tables_2


def test_schema_linker_prunes_large_schema_with_neighbors(isolated_db: Session):
    from services.sql_agent import SchemaLinker

    tenant = models.Tenant(name="BigOrg")
    isolated_db.add(tenant)
    isolated_db.flush()
    conn = models.DatabaseConnection(
        tenant_id=tenant.id, name="big_pg", db_type="postgresql",
        host="db.example.com", port=5432, database="bigdb", status="active",
    )
    isolated_db.add(conn)
    isolated_db.flush()
    schema = models.DatabaseSchema(connection_id=conn.id, schema_name="public")
    isolated_db.add(schema)
    isolated_db.flush()

    tbl_map = {}
    for idx in range(30):
        t_name = "invoices" if idx == 0 else ("organizations" if idx == 1 else f"extra_table_{idx:02d}")
        tbl = models.TableMetadata(schema_id=schema.id, table_name=t_name, row_count_estimate=100)
        isolated_db.add(tbl)
        isolated_db.flush()
        tbl_map[t_name] = tbl
        col_name = "org_id" if t_name == "invoices" else ("org_name" if t_name == "organizations" else f"col_{idx}")
        isolated_db.add(models.ColumnMetadata(table_id=tbl.id, column_name=col_name, data_type="TEXT"))

    isolated_db.add(
        models.ApprovedJoin(
            tenant_id=tenant.id, connection_id=conn.id, schema_id=schema.id,
            source_table="organizations", source_columns=["id"],
            target_table="invoices", target_columns=["org_id"],
            cardinality="one_to_many", direction="left", status="approved",
        )
    )
    isolated_db.commit()

    linker = SchemaLinker(max_tables=12)
    selected = linker.select_tables(
        "What is the total for invoices?",
        conn,
        isolated_db,
        allowed_tables=None,
    )
    assert len(selected) <= 12
    assert "invoices" in selected
    assert "organizations" in selected  # 1-hop neighbor preserved


def test_enum_linking_skips_pii_and_caches_high_cardinality(isolated_db: Session, tmp_path: Path, monkeypatch):
    from services.schema_profiler import get_enum_prompt_hints, is_pii_column_name, profile_non_pii_enums

    assert is_pii_column_name("street_address") is True
    assert is_pii_column_name("email") is True
    assert is_pii_column_name("state_code") is False

    _, ns_conn, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path / "ns", "northstar", "northstar_ops", True)
    _, mv_conn, mv_path = _create_ce_tenant_with_catalog(isolated_db, tmp_path / "mv", "medvista", "medvista_clinical_ops", True)

    # Add a high-cardinality (> 50 distinct) non-PII text column to NorthStar SQLite + catalog
    sqlite_con = sqlite3.connect(str(ns_conn.database))
    sqlite_con.execute("CREATE TABLE high_card_items (id INTEGER PRIMARY KEY, item_code TEXT)")
    sqlite_con.executemany(
        "INSERT INTO high_card_items (id, item_code) VALUES (?, ?)",
        [(i, f"CODE_{i:03d}") for i in range(1, 65)],
    )
    sqlite_con.commit()
    sqlite_con.close()

    ns_schema = isolated_db.query(models.DatabaseSchema).filter(models.DatabaseSchema.connection_id == ns_conn.id).first()
    hc_tbl = models.TableMetadata(schema_id=ns_schema.id, table_name="high_card_items", row_count_estimate=64)
    isolated_db.add(hc_tbl)
    isolated_db.flush()
    hc_col = models.ColumnMetadata(table_id=hc_tbl.id, column_name="item_code", data_type="TEXT", is_pii=False)
    isolated_db.add(hc_col)
    isolated_db.commit()

    profile_non_pii_enums(mv_conn, isolated_db)
    med_pii_cols = (
        isolated_db.query(models.ColumnMetadata)
        .join(models.TableMetadata)
        .join(models.DatabaseSchema)
        .filter(models.DatabaseSchema.connection_id == mv_conn.id, models.ColumnMetadata.is_pii == True)
        .all()
    )
    assert len(med_pii_cols) > 0
    assert all(c.sample_data is None for c in med_pii_cols)

    profile_non_pii_enums(ns_conn, isolated_db)
    isolated_db.refresh(hc_col)
    assert hc_col.sample_data == []  # Sentinel for >50 distinct prevents re-probing

    hints = get_enum_prompt_hints("Show California delivered orders", ns_conn, isolated_db, ["orders", "customers"])
    assert "CA" in hints
    assert "DELIV" in hints

    # Verify lazy backfill (only_missing=True) executes 0 SELECT DISTINCT queries once profiled
    orig_exec = sqlite3.Connection.execute
    distinct_calls = []

    def spy_get_url(c):
        distinct_calls.append(c.id)
        return None

    monkeypatch.setattr("services.schema_profiler.get_connection_url", spy_get_url)
    profile_non_pii_enums(ns_conn, isolated_db, only_missing=True)
    assert distinct_calls == []


def test_engine_pool_reuses_and_evicts_on_change(isolated_db: Session, tmp_path: Path):
    from services.db_pool import clear_engine_cache
    from services.sql_engine import evict_engine_pool, get_pooled_engine

    clear_engine_cache()
    _, ns_conn, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path, "northstar_pool", "northstar_ops", True)

    e1 = get_pooled_engine(ns_conn)
    e2 = get_pooled_engine(ns_conn)
    assert e1 is e2

    evicted = evict_engine_pool(ns_conn.id)
    assert evicted >= 1

    e3 = get_pooled_engine(ns_conn)
    assert e3 is not e1


def test_engine_pool_raw_url_override_wins_over_hashed_cache():
    from sqlalchemy import create_engine
    from services import db_pool

    db_pool.clear_engine_cache()
    try:
        cached = db_pool.get_engine("sqlite:///:memory:")
        custom = create_engine("sqlite:///:memory:")
        db_pool._engine_cache["sqlite:///:memory:"] = custom
        resolved = db_pool.get_engine("sqlite:///:memory:")
        assert resolved is custom
        assert resolved is not cached
    finally:
        db_pool.clear_engine_cache()


def test_fanout_and_governed_join_validation(isolated_db: Session, tmp_path: Path):
    import sqlglot
    from services.join_service import get_approved_joins_prompt_context, validate_sql_joins_ast

    tenant, ns_conn, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path / "ns", "northstar", "northstar_ops", True)
    prompt_ctx = get_approved_joins_prompt_context(isolated_db, tenant.id, ns_conn.id)
    assert "orders" in prompt_ctx and "order_items" in prompt_ctx

    # 1. Direct SUM(orders.total_amount) joined to 1:N order_items without CTE is blocked
    bad_sql = "SELECT SUM(o.total_amount) FROM orders o JOIN order_items oi ON o.id = oi.order_id"
    ok, err = validate_sql_joins_ast(sqlglot.parse_one(bad_sql), ns_conn, isolated_db, tenant.id)
    assert not ok and err is not None and "fan-out" in err.lower()

    # 2. CTE pre-aggregated query is allowed
    good_sql = (
        "WITH line_totals AS (SELECT order_id, SUM(line_total) AS items_total FROM order_items GROUP BY order_id) "
        "SELECT SUM(o.total_amount) FROM orders o JOIN line_totals lt ON o.id = lt.order_id"
    )
    ok2, err2 = validate_sql_joins_ast(sqlglot.parse_one(good_sql), ns_conn, isolated_db, tenant.id)
    assert ok2 and err2 is None

    # 3. COUNT(DISTINCT ...) across 1:N is allowed
    cnt_sql = "SELECT COUNT(DISTINCT o.id) FROM orders o JOIN order_items oi ON o.id = oi.order_id"
    ok_cnt, err_cnt = validate_sql_joins_ast(sqlglot.parse_one(cnt_sql), ns_conn, isolated_db, tenant.id)
    assert ok_cnt and err_cnt is None

    # 4. CROSS JOIN / cartesian join is always blocked
    cross_sql = "SELECT o.id FROM orders o CROSS JOIN customers c"
    ok3, _ = validate_sql_joins_ast(sqlglot.parse_one(cross_sql), ns_conn, isolated_db, tenant.id)
    assert not ok3

    # 5. Option A: unapproved edge blocked when ApprovedJoin rows exist, FK fallback allowed when 0 ApprovedJoin rows exist
    unapproved_sql = "SELECT o.id FROM orders o JOIN products p ON o.id = p.id"
    ok4, _ = validate_sql_joins_ast(sqlglot.parse_one(unapproved_sql), ns_conn, isolated_db, tenant.id)
    assert not ok4

    isolated_db.query(models.ApprovedJoin).filter(models.ApprovedJoin.connection_id == ns_conn.id).delete()
    isolated_db.commit()
    fk_sql = "SELECT o.id, c.state_code FROM orders o JOIN customers c ON o.customer_id = c.id"
    ok5, err5 = validate_sql_joins_ast(sqlglot.parse_one(fk_sql), ns_conn, isolated_db, tenant.id)
    assert ok5 and err5 is None


def test_semantic_lint_nullif_date_trunc_and_groupby():
    from services.sql_agent import lint_sql_semantics

    # 1. Unguarded division rewritten with NULLIF(..., 0); already-guarded CASE/NULLIF untouched
    rewritten, errs, changed = lint_sql_semantics("SELECT revenue / total_orders FROM metrics", "postgres")
    assert changed and not errs and "NULLIF(total_orders, 0)" in rewritten

    already_nullif, errs_n, changed_n = lint_sql_semantics("SELECT revenue / NULLIF(total_orders, 0) FROM metrics", "postgres")
    assert not errs_n and not changed_n and already_nullif.count("NULLIF") == 1

    already_safe = "SELECT CASE WHEN total_orders > 0 THEN revenue / total_orders ELSE 0 END FROM metrics"
    rewritten_safe, errs_safe, _ = lint_sql_semantics(already_safe, "postgres")
    assert not errs_safe and "NULLIF" not in rewritten_safe

    # 2. Dialect date truncation normalized for sqlite vs mysql vs postgres
    sq_sql, sq_errs, sq_changed = lint_sql_semantics(
        "SELECT DATE_TRUNC('month', created_at) AS m, COUNT(*) FROM orders GROUP BY 1",
        "sqlite",
    )
    assert sq_changed and not sq_errs and "strftime" in sq_sql.lower()

    my_sql, my_errs, my_changed = lint_sql_semantics(
        "SELECT DATE_TRUNC('month', created_at) AS m, COUNT(*) FROM orders GROUP BY 1",
        "mysql",
    )
    assert my_changed and not my_errs and "date_format" in my_sql.lower()

    # 3. Missing GROUP BY column returns error for LLM retry
    _, gb_errs, _ = lint_sql_semantics("SELECT region, SUM(total_amount) FROM orders", "postgres")
    assert len(gb_errs) >= 1 and "GROUP BY" in gb_errs[0]


def test_zero_row_repair_recovers_coded_enum_without_probing_pii(isolated_db: Session, tmp_path: Path, monkeypatch):
    from services.sql_agent import SQLAgent
    from services.sql_engine import execute_sql_with_zero_row_repair

    _, ns_conn, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path / "ns", "northstar", "northstar_ops", True)
    _, mv_conn, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path / "mv", "medvista", "medvista_clinical_ops", True)

    # 1. NorthStar: initial SQL filters state_code = 'California' (0 rows) -> repair uses 'CA' and returns rows
    repaired_calls = []

    def fake_gen(**kw):
        repaired_calls.append(kw["prompt"])
        return "```sql\nSELECT COUNT(*) AS cnt FROM customers WHERE state_code = 'CA'\n```\nExplanation: Count CA customers."

    monkeypatch.setattr("services.sql_agent.llm_gateway.generate_sync", fake_gen)
    nl_res = {
        "sql": "SELECT COUNT(*) AS cnt FROM customers WHERE state_code = 'California'",
        "explanation": "Initial query",
        "attempts": 1,
        "corrections_made": False,
        "status": "success",
    }
    exec_res, updated_nl = execute_sql_with_zero_row_repair(
        ns_conn,
        nl_res,
        "How many customers in California?",
        db_session=isolated_db,
        allowed_tables=["customers"],
    )
    assert len(repaired_calls) == 1
    assert "CA" in repaired_calls[0]
    assert updated_nl["corrections_made"] is True
    assert exec_res["rows"][0]["cnt"] >= 1

    # 2. Widget allowed_tables guard: if repair attempts an unpermitted table, it is blocked
    monkeypatch.setattr(
        "services.sql_agent.SQLAgent.run",
        lambda self, **kw: {"sql": "SELECT COUNT(*) AS cnt FROM orders", "status": "success", "explanation": ""},
    )
    with pytest.raises(ValueError, match="not permitted"):
        execute_sql_with_zero_row_repair(
            ns_conn,
            nl_res,
            "How many customers in California?",
            db_session=isolated_db,
            allowed_tables=["customers"],
        )

    # 3. MedVista: equality filter on is_pii=True column (ssn) triggers 0 probes and 0 repair attempts
    agent = SQLAgent()
    mismatches = agent.diagnose_zero_row_filters(
        mv_conn,
        "SELECT id FROM patients WHERE ssn = '000-00-0000'",
        db_session=isolated_db,
    )
    assert mismatches == []


def test_honest_abstention_never_runs_select_star(isolated_db: Session, tmp_path: Path, monkeypatch):
    from services.sql_agent import SQLAgent
    from services.sql_engine import generate_sql_from_nl

    _, ns_conn, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path / "ns", "northstar", "northstar_ops", True)
    monkeypatch.setattr("services.sql_agent.llm_gateway.generate_sync", lambda **kw: "SELECT nonexistent_col FROM orders")

    res = SQLAgent(max_attempts=2).run(ns_conn, "Show unknown metric", db_session=isolated_db)
    assert res["status"] == "failed"
    assert res["sql"] == ""
    assert "SELECT *" not in res["sql"]
    assert res.get("error")

    monkeypatch.setattr("services.sql_agent.SQLAgent.run", lambda self, **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    res_engine = generate_sql_from_nl(ns_conn, "Show unknown metric", db_session=isolated_db)
    assert res_engine["status"] == "failed"
    assert res_engine["sql"] == ""
    assert "SELECT *" not in res_engine["sql"]


def test_review_fixes_sql_joins_lints_and_allowlists(isolated_db: Session, tmp_path: Path, monkeypatch):
    import sqlglot
    from services.join_service import validate_sql_joins_ast
    from services.sql_agent import SQLAgent, lint_sql_semantics

    tenant, ns_conn, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path / "ns", "northstar", "northstar_ops", True)
    _, cp_conn, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path / "cp", "cloudpulse", "cloudpulse_billing", True)

    # Important #1a: Unqualified SUM(total_amount) across 1:N join is blocked
    ok, err = validate_sql_joins_ast(
        sqlglot.parse_one("SELECT SUM(total_amount) FROM orders o JOIN order_items oi ON o.id = oi.order_id"),
        ns_conn, isolated_db, tenant.id,
    )
    assert not ok and "fan-out" in (err or "").lower()

    # Important #1b: JOIN ... USING (...) on unapproved edge is blocked
    ok_u, _ = validate_sql_joins_ast(
        sqlglot.parse_one("SELECT o.id FROM orders o JOIN products p USING (id)"),
        ns_conn, isolated_db, tenant.id,
    )
    assert not ok_u

    # Important #1c: many_to_one edge (subscriptions -> plan_catalog) still guards parent plan_catalog fan-out
    ok_m2o, err_m2o = validate_sql_joins_ast(
        sqlglot.parse_one("SELECT SUM(pc.monthly_price) FROM plan_catalog pc JOIN subscriptions s ON pc.id = s.plan_id"),
        cp_conn, isolated_db, cp_conn.tenant_id,
    )
    assert not ok_m2o and "fan-out" in (err_m2o or "").lower()

    # Important #4: Empty/disjoint allowed_tables must not leak enum hints from other tables
    monkeypatch.setattr("services.sql_agent.llm_gateway.generate_sync", lambda **kw: "SELECT 1")
    res_empty = SQLAgent(max_attempts=1).run(
        ns_conn, "Show orders", db_session=isolated_db, allowed_tables=["nonexistent_table"]
    )
    assert "KNOWN NON-PII ENUM" not in res_empty["schema_context"]
    assert "state_code" not in res_empty["schema_context"]

    # Important #5: Valid GROUP BY <expression> is not falsely rejected
    _, gb_expr_errs, _ = lint_sql_semantics(
        "SELECT DATE_TRUNC('month', created_at) AS m, COUNT(*) FROM orders GROUP BY DATE_TRUNC('month', created_at)",
        "postgres",
    )
    assert gb_expr_errs == []

    # Important #6: Unsupported DATE_TRUNC unit ('quarter') on sqlite returns error instead of silent day rewrite
    _, q_errs, _ = lint_sql_semantics(
        "SELECT DATE_TRUNC('quarter', created_at) AS q, COUNT(*) FROM orders GROUP BY 1",
        "sqlite",
    )
    assert len(q_errs) >= 1
