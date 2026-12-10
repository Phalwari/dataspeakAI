"""Regression tests for the 2026-12-10 QA report: ERD driver/schema (H4), alert
reason codes (H6), DB Insights summary coercion / partial periods / multi-filter
(M1-M3) and the seed helpers (M7, H6 seed casts)."""

import datetime as dt
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_qa_2026_12_10.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-qa-2026-12-10")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

import models
from crypto import encrypt_password
from database import Base
from services import erd_service
from services.erd_service import build_erd_connection_url, default_schema_for


# ---------------------------------------------------------------------------
# H4: ERD URL pins psycopg2 / pymysql, and the catalog schema name


@pytest.fixture
def no_host_dns(monkeypatch):
    monkeypatch.setattr(erd_service, "validate_db_host_security", lambda *a, **k: None)


def test_erd_url_from_fields_uses_psycopg2_driver(no_host_dns):
    conn = models.DatabaseConnection(
        db_type="postgresql", host="ep-cool.neon.tech", port=5432,
        username="u", password=encrypt_password("p@ss"), database="cloudpulse_billing",
    )
    url = make_url(build_erd_connection_url(conn))
    assert url.drivername == "postgresql+psycopg2"
    assert url.password == "p@ss"
    assert url.query.get("sslmode") == "require"


def test_erd_url_from_bare_connection_string_is_pinned_to_psycopg2(no_host_dns):
    conn = models.DatabaseConnection(
        db_type="postgresql",
        connection_string=encrypt_password("postgresql://u:p@db.example.com:5432/analytics"),
    )
    url = make_url(build_erd_connection_url(conn))
    assert url.drivername == "postgresql+psycopg2"
    assert url.database == "analytics"
    assert url.query.get("sslmode") == "require"


def test_erd_url_mysql_uses_pymysql(no_host_dns):
    conn = models.DatabaseConnection(
        db_type="mysql", connection_string=encrypt_password("mysql://u:p@db.example.com/shop?ssl-mode=REQUIRED"),
    )
    url = make_url(build_erd_connection_url(conn))
    assert url.drivername == "mysql+pymysql"
    assert "ssl-mode" not in url.query


def test_default_schema_for_each_dialect():
    assert default_schema_for(models.DatabaseConnection(db_type="postgresql", database="cloudpulse_billing")) == "public"
    assert default_schema_for(models.DatabaseConnection(db_type="mysql", database="shop")) == "shop"
    assert default_schema_for(models.DatabaseConnection(db_type="sqlite", database="/tmp/x.db")) == "main"


# ---------------------------------------------------------------------------
# H6: alert live evaluation reason codes (SQLite source)


@pytest.fixture
def alert_env(tmp_path):
    source = tmp_path / "metrics.db"
    with sqlite3.connect(source) as con:
        con.execute("CREATE TABLE sales (id INTEGER PRIMARY KEY, label TEXT, amount REAL)")
        con.executemany("INSERT INTO sales (label, amount) VALUES (?, ?)", [("a", 10.5), ("b", 20.0)])
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    tenant = models.Tenant(name="QA Tenant")
    db.add(tenant)
    db.flush()
    conn = models.DatabaseConnection(
        tenant_id=tenant.id, name="Metrics", db_type="sqlite", database=str(source), status="connected",
    )
    db.add(conn)
    db.commit()

    def make_rule(sql_expression):
        term = models.GlossaryTerm(
            tenant_id=tenant.id, connection_id=conn.id, term=f"T{sql_expression[:20]}",
            definition="d", sql_expression=sql_expression, status="approved",
        )
        db.add(term)
        db.flush()
        rule = models.AlertRule(
            tenant_id=tenant.id, name="r", glossary_term_id=term.id, connection_id=conn.id,
            rule_type="threshold", comparison_op="gt", threshold_value=15.0, status="active",
        )
        db.add(rule)
        db.commit()
        return rule

    yield db, make_rule
    db.close()


def _evaluate(db, rule):
    from services.alert_service import evaluate_alert_rule
    return evaluate_alert_rule(db, rule, preview_only=True)["run"]


def test_alert_non_numeric_reason(alert_env):
    db, make_rule = alert_env
    run = _evaluate(db, make_rule("SELECT label FROM sales"))
    assert run.status == "source_unhealthy"
    assert run.details_json["reason_code"] == "non_numeric"
    assert run.error_message.startswith("non_numeric")


def test_alert_query_error_reason_has_no_sql_text(alert_env):
    db, make_rule = alert_env
    run = _evaluate(db, make_rule("SELECT SUM(amount) FROM missing_table"))
    assert run.status == "source_unhealthy"
    assert run.details_json["reason_code"] in {"query_error", "guardrail"}
    assert "missing_table" not in (run.error_message or "")
    assert "SELECT" not in (run.error_message or "")


def test_alert_fragment_sql_reason(alert_env):
    db, make_rule = alert_env
    run = _evaluate(db, make_rule("SUM(amount)"))
    assert run.details_json["reason_code"] == "fragment_sql"


def test_alert_uses_first_numeric_column(alert_env):
    db, make_rule = alert_env
    run = _evaluate(db, make_rule("SELECT 'total' AS name, SUM(amount) AS total FROM sales"))
    assert run.status == "triggered"
    assert run.observed_value == pytest.approx(30.5)


def test_execute_safe_sql_internal_error_class_flag(alert_env):
    from services.sql_engine import SafeSqlExecutionError, execute_safe_sql
    db, _ = alert_env
    conn = db.query(models.DatabaseConnection).first()
    with pytest.raises(SafeSqlExecutionError) as exc:
        execute_safe_sql(conn, "SELECT nope FROM sales", return_error_class=True)
    assert "OperationalError" in exc.value.error_class
    assert "nope" not in str(exc.value)
    with pytest.raises(RuntimeError) as generic:
        execute_safe_sql(conn, "SELECT nope FROM sales")
    assert str(generic.value) == "Database execution failed"


# ---------------------------------------------------------------------------
# M3: partial periods


def test_period_is_partial_only_for_current_or_cut_period():
    from services.insights.planner import period_is_partial
    today = dt.date(2026, 12, 10)
    assert period_is_partial("month", "2026-12", today=today) is True
    # A finished month whose last row was early in the month is complete.
    assert period_is_partial("month", "2026-09", today=today) is False
    # date_to cuts September short.
    assert period_is_partial("month", "2026-09", today=today, date_to_excl="2026-09-16") is True
    # date_to on the month boundary leaves the month complete.
    assert period_is_partial("month", "2026-09", today=today, date_to_excl="2026-10-01") is False
    assert period_is_partial("week", "2026-12-07", today=today) is True
    assert period_is_partial("week", "2026-11-30", today=today) is False


def test_grain_flags_partial_only_in_current_month():
    from types import SimpleNamespace
    from services.insights import planner
    col = SimpleNamespace(date_min="2025-01-03", date_max="2026-09-10")
    profiles = SimpleNamespace(tables={"orders": SimpleNamespace(columns={"created": col})})
    assert planner._grain(profiles, "orders", "created", today=dt.date(2026, 12, 10)) == ("month", False)
    assert planner._grain(profiles, "orders", "created", today=dt.date(2026, 9, 20)) == ("month", True)


# ---------------------------------------------------------------------------
# M1: executive summary coercion


def test_parse_executive_summary_coerces_strings_and_objects():
    from services.db_pipeline_service import _parse_executive_summary
    parsed = _parse_executive_summary(json.dumps({
        "business_domain": "Retail",
        "executive_summary": "Revenue is concentrated.",
        "strategic_insights": ["Concentration: top category is 60% of revenue", {"title": "Growth", "finding": "Up"}],
        "tactical_recommendations": [{"title": "Diversify", "action": "Promote other categories"}, "Review pricing"],
    }))
    assert parsed["strategic_insights"][0] == {
        "title": "Concentration", "finding": "top category is 60% of revenue", "impact": "", "category": "",
    }
    assert parsed["strategic_insights"][1]["title"] == "Growth"
    assert parsed["tactical_recommendations"] == ["Diversify: Promote other categories", "Review pricing"]
    assert parsed["source"] == "llm"


def test_parse_executive_summary_still_rejects_garbage():
    from services.db_pipeline_service import _parse_executive_summary
    from services.llm_generation_service import LLMFailure
    with pytest.raises(LLMFailure):
        _parse_executive_summary(json.dumps({"executive_summary": "x", "strategic_insights": [1, 2]}))
    with pytest.raises(LLMFailure):
        _parse_executive_summary("not json")


# ---------------------------------------------------------------------------
# M2: multi-filter normalisation and compilation


def test_normalize_dimension_filters_merges_legacy_and_list():
    from services.db_pipeline_service import InvalidInsightScope, normalize_dimension_filters
    pairs = normalize_dimension_filters("orders.region", "EMEA", [{"column": "orders.tier", "value": "Gold"}])
    assert pairs == [("orders.region", "EMEA"), ("orders.tier", "Gold")]
    assert normalize_dimension_filters(None, None, None) == []
    with pytest.raises(InvalidInsightScope):
        normalize_dimension_filters(None, None, [{"column": "a.b"}])
    with pytest.raises(InvalidInsightScope):
        normalize_dimension_filters("a.b", "1", [{"column": "a.b", "value": "2"}])


def test_compile_metric_ands_every_filter():
    from services.insights.catalog import Catalog, Column, Table
    from services.insights.planner import MetricSpec
    from services.insights.sql_compiler import compile_metric

    table = Table(
        "orders", "table",
        (Column("id", "INTEGER", False, 1), Column("region", "TEXT", True), Column("tier", "TEXT", True), Column("amount", "REAL", True)),
        ("id",), (),
    )
    catalog = Catalog("sqlite", None, (table,), "v1")
    metric = MetricSpec("sum_amount", "sum", "orders", measure="amount")
    compiled = compile_metric(
        metric, catalog, filter_column="orders.region", filter_value="EMEA",
        extra_filters=(("orders.tier", "Gold"),),
    )
    assert compiled.params["dimension_value"] == "EMEA"
    assert compiled.params["dimension_value_1"] == "Gold"
    assert ":dimension_value_1" in compiled.sql


# ---------------------------------------------------------------------------
# Seed helpers (H6 casts, M7 dependencies)


def test_seed_pg_round_cast_and_sql_refs():
    from scripts.ce_demo_data.rich_modules import _pg_numeric_round, _sql_table_column_refs
    sql = "SELECT ROUND(AVG(total_amount), 2) AS aov FROM orders"
    assert _pg_numeric_round(sql, "sqlite") == sql
    assert _pg_numeric_round(sql, "postgresql") == "SELECT ROUND(CAST(AVG(total_amount) AS NUMERIC), 2) AS aov FROM orders"
    assert _sql_table_column_refs("SELECT COALESCE(SUM(mrr), 0) AS mrr FROM subscriptions WHERE UPPER(status) = 'ACTIVE'")[0] == ("subscriptions", "mrr")
    join_refs = _sql_table_column_refs(
        "SELECT COUNT(*) AS eu FROM sla_incidents s JOIN organizations o ON s.org_id = o.id WHERE s.breached = 1"
    )
    assert ("sla_incidents", "breached") in join_refs
    assert all(table in {"sla_incidents", "organizations"} for table, _ in join_refs)
    assert _sql_table_column_refs(
        "SELECT substr(issued_at, 1, 7) AS month, SUM(total_amount) AS invoiced FROM invoices GROUP BY month ORDER BY month"
    )[0] == ("invoices", "total_amount")
    assert _sql_table_column_refs("SUM(mrr * 12)") == []
    assert _sql_table_column_refs("breached = 1") == []


def test_seed_saved_analyses_store_executable_definitions():
    """M8: parameters_json holds a definition (sql or metrics), never precomputed results."""
    from scripts.ce_demo_data.rich_modules import _analysis_specs, _ensure_metric_registry

    for slug in ("cloudpulse", "northstar", "medvista"):
        for spec in _analysis_specs(slug, {}, "postgresql"):
            params = spec["parameters_json"]
            if "sql" in params:
                assert set(params) == {"sql"}
                assert params["sql"].lstrip().upper().startswith("SELECT")
                assert "ROUND(" not in params["sql"] or "ROUND(CAST(" in params["sql"]
            else:
                assert set(params) == {"metrics"}
                for metric in params["metrics"]:
                    assert {"name", "target_ref", "aggregation"} <= set(metric)
                    assert "." in metric["target_ref"]

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    tenant = models.Tenant(name="Seed")
    db.add(tenant)
    db.flush()
    conn = models.DatabaseConnection(tenant_id=tenant.id, name="c", db_type="sqlite", database="x.db")
    db.add(conn)
    db.flush()
    specs = _analysis_specs("cloudpulse", {}, "sqlite")
    assert _ensure_metric_registry(db, conn.id, specs) == 3
    assert _ensure_metric_registry(db, conn.id, specs) == 0
    db.close()
