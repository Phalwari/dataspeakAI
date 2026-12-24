"""SI-2.2-A-T04: Mandatory RLS/CLS + WarehouseCostGuard choke-point integration tests."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

import models
from services import sql_engine
from services.rls_cls_service import ClsPolicyViolation, RlsPolicyViolation


def _setup_sqlite_invoices(tmp_path: Path) -> Path:
    db_path = tmp_path / "rls_int.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE invoices (id INTEGER PRIMARY KEY, region TEXT, amount REAL, ssn TEXT)")
    conn.executemany(
        "INSERT INTO invoices (id, region, amount, ssn) VALUES (?, ?, ?, ?)",
        [
            (1, "NA", 100.0, "111-11-1111"),
            (2, "EMEA", 200.0, "222-22-2222"),
            (3, "APAC", 300.0, "333-33-3333"),
        ],
    )
    conn.commit()
    conn.close()
    return db_path


def test_execute_safe_sql_enforces_rls_and_cls_end_to_end(isolated_db, tmp_path: Path):
    db_session = isolated_db
    db_path = _setup_sqlite_invoices(tmp_path)
    tenant = models.Tenant(name="RLSTenant")
    db_session.add(tenant)
    db_session.flush()

    user = models.User(
        email="emea@rls-tenant.test",
        hashed_password="x",
        role="Analyst",
        tenant_id=tenant.id,
        rls_attributes_json={"region": ["EMEA"]},
    )
    db_session.add(user)

    db_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="rls_sqlite",
        db_type="sqlite",
        database=str(db_path),
    )
    db_session.add(db_conn)
    db_session.flush()

    db_session.add(
        models.RowAccessPolicy(
            tenant_id=tenant.id,
            database_id=db_conn.id,
            table_name="invoices",
            column_name="region",
            attribute_key="region",
            operator="in",
            enabled=True,
        )
    )
    db_session.add(
        models.ColumnAccessPolicy(
            tenant_id=tenant.id,
            database_id=db_conn.id,
            table_name="invoices",
            column_name="ssn",
            allowed_roles_json=["Admin"],
            action="deny",
            enabled=True,
        )
    )
    db_session.commit()

    # Allowed query returns only EMEA row
    res = sql_engine.execute_safe_sql(
        db_conn,
        "SELECT id, region, amount FROM invoices",
        db_session=db_session,
        current_user=user,
    )
    assert res["row_count"] == 1
    assert res["rows"][0]["region"] == "EMEA"

    # Restricted column rejected
    with pytest.raises(ClsPolicyViolation):
        sql_engine.execute_safe_sql(
            db_conn,
            "SELECT id, ssn FROM invoices",
            db_session=db_session,
            current_user=user,
        )

    # Anonymous caller (e.g. public widget with no user / rls_context) fails closed!
    with pytest.raises(RlsPolicyViolation):
        sql_engine.execute_safe_sql(
            db_conn,
            "SELECT id, region FROM invoices",
            db_session=db_session,
            current_user=None,
            rls_context=None,
        )

    # Explicit rls_context (e.g. evaluation runner or future embed session) overrides cleanly
    res_ctx = sql_engine.execute_safe_sql(
        db_conn,
        "SELECT id, region FROM invoices",
        db_session=db_session,
        current_user=None,
        rls_context={"region": ["APAC"]},
    )
    assert res_ctx["row_count"] == 1
    assert res_ctx["rows"][0]["region"] == "APAC"


def test_execute_safe_sql_accepts_rls_fields_on_request():
    req = sql_engine.SafeExecutionRequest(
        sql_query="SELECT 1",
        rls_context={"region": ["NA"]},
    )
    assert req.rls_context == {"region": ["NA"]}
