import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from services import mongo_query, sql_agent, sql_engine


def test_true_zero_scalar_aggregate_is_not_rewritten():
    """
    SQL-04: SELECT COUNT(*) FROM orders WHERE status = 'CANCELLED' returning [[0]]
    when 'CANCELLED' is present in distinct_vals must NOT trigger repair rewrite,
    and _is_effectively_empty_result must not treat scalar 0 as empty without a mismatch.
    """
    exec_res = {"columns": ["cnt"], "rows": [{"cnt": 0}], "row_count": 1, "is_truncated": False, "execution_time_ms": 1.2}
    assert sql_engine._is_effectively_empty_result(exec_res) is False

    db_conn = SimpleNamespace(id=1, tenant_id=1, db_type="sqlite", database="test")
    nl_res = {"sql": "SELECT COUNT(*) AS cnt FROM orders WHERE status = 'CANCELLED'", "explanation": "Count cancelled orders", "attempts": 1}

    calls = []

    def fake_exec(conn, query, max_rows=100, timeout_ceiling=12.0):
        calls.append(query)
        return exec_res

    with patch("services.sql_agent.SQLAgent.diagnose_zero_row_filters", return_value=[]) as mock_diag, \
         patch("services.sql_agent.SQLAgent.run") as mock_run:
        out_exec, out_nl = sql_engine.execute_sql_with_zero_row_repair(
            db_conn=db_conn,
            nl_res=nl_res,
            user_question="How many cancelled orders?",
            db_session=None,
            executor=fake_exec,
        )

    assert out_exec == exec_res
    assert out_nl == nl_res
    assert len(calls) == 1
    mock_run.assert_not_called()
    # Even when diagnose_zero_row_filters checks a valid literal present in sample_data
    col_meta = SimpleNamespace(column_name="status", is_pii=False, sample_data=["PAID", "PENDING", "CANCELLED"])
    tbl_meta = SimpleNamespace(table_name="orders", columns=[col_meta])
    schema_row = SimpleNamespace(id=10)
    db_session = MagicMock()

    def query_side_effect(model):
        q = MagicMock()
        if getattr(model, "__name__", "") == "DatabaseSchema":
            q.filter.return_value.all.return_value = [schema_row]
        else:
            q.filter.return_value.all.return_value = [tbl_meta]
        return q

    db_session.query.side_effect = query_side_effect
    agent = sql_agent.SQLAgent(max_attempts=1)
    assert agent.diagnose_zero_row_filters(db_conn, nl_res["sql"], db_session=db_session) == []
    mock_diag.assert_called_once()


def test_diagnose_zero_row_filters_handles_in_like_and_upper():
    """
    SQL-04: diagnose_zero_row_filters inspects IN (...), LIKE, ILIKE, and UPPER(col) predicates.
    """
    db_conn = SimpleNamespace(id=2, tenant_id=1, db_type="postgres", database="test")
    status_col = SimpleNamespace(column_name="status", is_pii=False, sample_data=["PAID", "PENDING", "CANCELLED"])
    region_col = SimpleNamespace(column_name="region", is_pii=False, sample_data=["CA", "NY", "TX"])
    tier_col = SimpleNamespace(column_name="tier", is_pii=False, sample_data=["GOLD", "SILVER"])
    tbl_meta = SimpleNamespace(table_name="orders", columns=[status_col, region_col, tier_col])
    schema_row = SimpleNamespace(id=20)
    db_session = MagicMock()

    def query_side_effect(model):
        q = MagicMock()
        if getattr(model, "__name__", "") == "DatabaseSchema":
            q.filter.return_value.all.return_value = [schema_row]
        else:
            q.filter.return_value.all.return_value = [tbl_meta]
        return q

    db_session.query.side_effect = query_side_effect
    agent = sql_agent.SQLAgent(max_attempts=1)

    # 1. IN (...)
    m_in = agent.diagnose_zero_row_filters(
        db_conn,
        "SELECT * FROM orders WHERE status IN ('PAID', 'UNKNOWN_STATE')",
        db_session=db_session,
    )
    assert any(m["column"] == "status" and m["queried_value"] == "UNKNOWN_STATE" for m in m_in)

    # 2. LIKE
    m_like = agent.diagnose_zero_row_filters(
        db_conn,
        "SELECT * FROM orders WHERE region LIKE '%FLORIDA%'",
        db_session=db_session,
    )
    assert any(m["column"] == "region" and "FLORIDA" in m["queried_value"] for m in m_like)

    # 3. UPPER(col) = '...'
    m_upper = agent.diagnose_zero_row_filters(
        db_conn,
        "SELECT * FROM orders WHERE UPPER(tier) = 'PLATINUM'",
        db_session=db_session,
    )
    assert any(m["column"] == "tier" and m["queried_value"] == "PLATINUM" for m in m_upper)


def test_dialect_strict_lint_and_group_by_and_wrap_limit_cte_union():
    """
    SQL-05:
    - Ungrouped column in SELECT user_id, SUM(amount) + tax_rate FROM orders -> flagged.
    - Foreign-dialect functions flagged in strict lint.
    - Parenthesized CTE UNION wrapped safely; duplicate projected columns do not trigger unbounded dry-run.
    - "sqlite3" triggers sqlite timeout/query_only; "mariadb" gets max_statement_time + ANSI_QUOTES.
    """
    # 1. GROUP BY completeness inside aggregate arithmetic
    _, errors, _ = sql_agent.lint_sql_semantics(
        "SELECT user_id, SUM(amount) + tax_rate FROM orders GROUP BY user_id",
        dialect="postgres",
    )
    assert any("tax_rate" in e for e in errors), f"Expected tax_rate error, got {errors}"

    # 2. Foreign-dialect function lint (both anonymous and typed AST nodes)
    _, pg_errors, _ = sql_agent.lint_sql_semantics(
        "SELECT strftime('%Y-%m', created_at) FROM orders",
        dialect="postgres",
    )
    assert pg_errors, "Expected foreign-dialect function error for strftime on postgres"

    _, pg_gc_errors, _ = sql_agent.lint_sql_semantics(
        "SELECT GROUP_CONCAT(status) FROM orders",
        dialect="postgres",
    )
    assert any("group_concat" in e.lower() for e in pg_gc_errors), f"Expected typed GROUP_CONCAT error on postgres, got {pg_gc_errors}"

    _, sqlite_sa_errors, _ = sql_agent.lint_sql_semantics(
        "SELECT TO_CHAR(created_at, 'YYYY-MM') FROM orders",
        dialect="sqlite",
    )
    assert any("to_char" in e.lower() for e in sqlite_sa_errors), f"Expected typed TO_CHAR error on sqlite, got {sqlite_sa_errors}"

    # 3. Parenthesized CTE UNION wrapped safely (hoisting WITH above outer SELECT)
    cte_union_sql = (
        "(WITH a AS (SELECT id FROM orders) SELECT id FROM a) "
        "UNION ALL SELECT id FROM archived_orders"
    )
    wrapped = sql_engine.wrap_sql_with_limit(cte_union_sql, 50, dialect="postgres")
    assert wrapped.upper().startswith("WITH "), f"Expected hoisted WITH CTE, got: {wrapped}"
    assert "LIMIT 50" in wrapped.upper()

    # 4. Duplicate projected columns bounded safely without unbounded dry-run fallback
    dup_sql = "SELECT a.id, b.id FROM orders a JOIN customers b ON a.customer_id = b.id"
    wrapped_dup = sql_engine.wrap_sql_with_limit(dup_sql, 10, dialect="sqlite3")
    assert "LIMIT 10" in wrapped_dup.upper()

    # 5. execute_dry_run_rollback handles sqlite3, mariadb, and has no unbounded fallback
    executed_sqlite3 = []
    mock_conn_sqlite = MagicMock()
    mock_nested_sqlite = MagicMock()
    mock_conn_sqlite.begin_nested.return_value.__enter__ = lambda self: mock_nested_sqlite
    mock_conn_sqlite.begin_nested.return_value.__exit__ = lambda self, *a: False
    mock_conn_sqlite.begin_nested.return_value.rollback = MagicMock()

    def sqlite_exec(stmt):
        executed_sqlite3.append(str(stmt))
        return MagicMock()

    mock_conn_sqlite.execute.side_effect = sqlite_exec
    mock_engine_sqlite = MagicMock()
    mock_engine_sqlite.connect.return_value.__enter__ = lambda self: mock_conn_sqlite
    mock_engine_sqlite.connect.return_value.__exit__ = lambda self, *a: False

    with patch("services.sql_agent.DatabaseConnectionFactory.get_connection_url", return_value="sqlite:///:memory:"), \
         patch("services.sql_engine.get_pooled_engine", return_value=mock_engine_sqlite):
        ok, err = sql_agent.SQLAgent().execute_dry_run_rollback(
            SimpleNamespace(id=1, db_type="sqlite3"),
            "SELECT 1",
        )
    assert ok is True and err is None
    assert any("query_only" in s.lower() for s in executed_sqlite3), f"Expected PRAGMA query_only for sqlite3, got {executed_sqlite3}"

    executed_mariadb = []
    mock_conn_maria = MagicMock()
    mock_conn_maria.begin_nested.return_value.__enter__ = lambda self: MagicMock()
    mock_conn_maria.begin_nested.return_value.__exit__ = lambda self, *a: False
    mock_conn_maria.begin_nested.return_value.rollback = MagicMock()
    mock_conn_maria.execute.side_effect = lambda stmt: executed_mariadb.append(str(stmt)) or MagicMock()
    mock_engine_maria = MagicMock()
    mock_engine_maria.connect.return_value.__enter__ = lambda self: mock_conn_maria
    mock_engine_maria.connect.return_value.__exit__ = lambda self, *a: False

    with patch("services.sql_agent.DatabaseConnectionFactory.get_connection_url", return_value="mysql+pymysql://u:p@h/d"), \
         patch("services.sql_engine.get_pooled_engine", return_value=mock_engine_maria):
        ok, err = sql_agent.SQLAgent().execute_dry_run_rollback(
            SimpleNamespace(id=2, db_type="mariadb"),
            "SELECT 1",
        )
    assert ok is True and err is None
    assert any("max_statement_time = 10.0" in s.lower() for s in executed_mariadb), executed_mariadb
    assert any("ansi_quotes" in s.lower() for s in executed_mariadb), executed_mariadb

    # 6. Failing dry-run does NOT fall back to unbounded conn.execute(text(sql_query))
    seen_fallback = []
    mock_conn_fail = MagicMock()
    mock_conn_fail.begin_nested.return_value.__enter__ = lambda self: MagicMock()
    mock_conn_fail.begin_nested.return_value.__exit__ = lambda self, *a: False
    mock_conn_fail.begin_nested.return_value.rollback = MagicMock()

    def fail_exec(stmt):
        s = str(stmt)
        seen_fallback.append(s)
        if "__dry_sub" in s or "LIMIT 1" in s.upper():
            raise RuntimeError("syntax error in subquery")
        return MagicMock()

    mock_conn_fail.execute.side_effect = fail_exec
    mock_engine_fail = MagicMock()
    mock_engine_fail.connect.return_value.__enter__ = lambda self: mock_conn_fail
    mock_engine_fail.connect.return_value.__exit__ = lambda self, *a: False

    raw_unbounded = "SELECT * FROM orders"
    with patch("services.sql_agent.DatabaseConnectionFactory.get_connection_url", return_value="sqlite:///:memory:"), \
         patch("services.sql_engine.get_pooled_engine", return_value=mock_engine_fail):
        ok, err = sql_agent.SQLAgent().execute_dry_run_rollback(
            SimpleNamespace(id=3, db_type="sqlite3"),
            raw_unbounded,
        )
    assert ok is False
    assert raw_unbounded not in seen_fallback


def test_mongo_prompt_requires_named_project_and_catalog_samples_enums():
    """
    SQL-04 & SQL-07:
    - discover_catalog attaches distinct sample values for low-cardinality string fields.
    - generate_mongo_query prompt mandates named $project fields (not raw _id) and deterministic $sort.
    """
    # 1. discover_catalog samples low-cardinality string fields
    fake_docs = [
        {"status": "PAID", "amount": 100},
        {"status": "PENDING", "amount": 50},
        {"status": "PAID", "amount": 75},
    ]
    fake_collection = MagicMock()
    fake_collection.find.return_value.limit.return_value = fake_docs

    fake_db = MagicMock()
    fake_db.__getitem__.return_value = fake_collection

    fake_field_status = SimpleNamespace(bson_types=("string",), pii=False, distinct_count=2)
    fake_field_amount = SimpleNamespace(bson_types=("int",), pii=False, distinct_count=3)
    fake_col_catalog = SimpleNamespace(
        name="invoices",
        fields={"status": fake_field_status, "amount": fake_field_amount},
    )
    fake_catalog = SimpleNamespace(collections=(fake_col_catalog,))

    with patch("services.insights.mongo.discover_mongo_catalog", return_value=fake_catalog):
        discovered = mongo_query.discover_catalog(fake_db)

    assert "invoices" in discovered
    assert discovered["invoices"]["columns"]["status"] == ["string"]
    assert discovered["invoices"]["sample_values"]["status"] == ["PAID", "PENDING"]

    # 2. generate_mongo_query prompt mandates named $project and deterministic $sort
    captured_prompts = []

    def fake_generate_sync(prompt, **kwargs):
        captured_prompts.append(prompt)
        return '{"collection": "invoices", "pipeline": [{"$group": {"_id": "$status", "total": {"$sum": "$amount"}}}, {"$project": {"_id": 0, "status": "$_id", "total": 1}}, {"$sort": {"total": -1, "status": 1}}]}'

    conn = SimpleNamespace(id=99, tenant_id=1, db_type="mongodb", connection_string="enc", database="demo")
    with patch("services.mongo_query.get_cached_mongo_catalog", return_value=discovered), \
         patch("services.glossary_service.get_approved_glossary_context", return_value=""), \
         patch("services.llm_generation_service.llm_gateway.generate_sync", side_effect=fake_generate_sync):
        res = mongo_query.generate_mongo_query(conn, "Total invoice amount by status")

    assert captured_prompts, "Expected LLM prompt to be generated"
    prompt_lower = captured_prompts[0].lower()
    assert "$project" in prompt_lower
    assert "_id" in prompt_lower
    assert "$sort" in prompt_lower
    assert res.get("error") is None
    assert res.get("sql")
