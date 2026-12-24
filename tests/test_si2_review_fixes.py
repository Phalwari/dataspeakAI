"""TDD regression tests for Phase SI-2 whole-branch review findings (Critical #1..6, Important #7..12)."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

import auth
import models
from services import sql_engine
from services.connection_factory import DatabaseConnectionFactory
from services.pii_service import mask_for_llm_egress
from services.rls_cls_service import (
    ClsPolicyViolation,
    RlsPolicyViolation,
    apply_rls_and_cls_ast,
)
from services.sql_agent import _try_get_local_onnx_embedder


def _rls(table: str = "invoices", col: str = "region", attr: str = "region", op: str = "eq"):
    return SimpleNamespace(
        table_name=table,
        column_name=col,
        attribute_key=attr,
        operator=op,
        bypass_roles_json=None,
        enabled=True,
    )


def _cls(table: str = "invoices", col: str = "ssn", allowed_roles=None, action: str = "deny"):
    return SimpleNamespace(
        table_name=table,
        column_name=col,
        allowed_roles_json=allowed_roles or ["Admin"],
        action=action,
        enabled=True,
    )


def test_review_c2_parenthesized_table_cannot_bypass_rls_or_cls():
    with pytest.raises(ClsPolicyViolation):
        apply_rls_and_cls_ast(
            "SELECT ssn FROM (invoices) AS i",
            policies_rls=[_rls()],
            policies_cls=[_cls()],
            subject_attributes={"region": ["EMEA"]},
            subject_role="Analyst",
        )
    res = apply_rls_and_cls_ast(
        "SELECT i.id FROM (invoices) AS i",
        policies_rls=[_rls()],
        policies_cls=[_cls()],
        subject_attributes={"region": ["EMEA"]},
        subject_role="Analyst",
    )
    assert "EMEA" in res.sql
    assert len(res.injected_predicates) >= 1


def test_review_c2_correlated_subquery_cannot_bypass_cls():
    for bad_sql in (
        "SELECT id, (SELECT invoices.ssn) AS leaked FROM invoices",
        "SELECT id FROM invoices AS i WHERE EXISTS (SELECT 1 FROM other o WHERE o.k = i.ssn)",
    ):
        with pytest.raises(ClsPolicyViolation):
            apply_rls_and_cls_ast(
                bad_sql,
                policies_rls=[_rls()],
                policies_cls=[_cls()],
                subject_attributes={"region": ["EMEA"]},
                subject_role="Analyst",
            )


def test_review_i8_select_star_expansion_preserves_aliases_and_self_joins():
    res = apply_rls_and_cls_ast(
        "SELECT * FROM customers c JOIN invoices i ON c.id = i.customer_id",
        policies_rls=[],
        policies_cls=[_cls("invoices", "ssn", ["Admin"], "deny")],
        subject_attributes={},
        subject_role="Analyst",
        known_schema={
            "customers": ["id", "name"],
            "invoices": ["id", "customer_id", "amount", "ssn"],
        },
    )
    sql_low = res.sql.lower()
    assert "ssn" not in sql_low
    assert "c.id" in sql_low and "i.amount" in sql_low

    res_self = apply_rls_and_cls_ast(
        "SELECT * FROM invoices a JOIN invoices b ON a.id = b.id",
        policies_rls=[],
        policies_cls=[_cls("invoices", "ssn", ["Admin"], "deny")],
        subject_attributes={},
        subject_role="Analyst",
        known_schema={"invoices": ["id", "amount", "ssn"]},
    )
    sql_self_low = res_self.sql.lower()
    assert "ssn" not in sql_self_low
    assert "a.id" in sql_self_low and "b.id" in sql_self_low


def test_review_c4_cls_mask_action_actually_masks_returned_rows(isolated_db, tmp_path: Path):
    db_path = tmp_path / "mask_cls.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE staff (id INTEGER PRIMARY KEY, name TEXT, salary TEXT)")
    conn.execute("INSERT INTO staff (id, name, salary) VALUES (1, 'Alice', '185000')")
    conn.commit()
    conn.close()

    t = models.Tenant(name="MaskTenant")
    isolated_db.add(t)
    isolated_db.flush()
    u = models.User(email="a@mask.test", hashed_password="x", role="Analyst", tenant_id=t.id)
    dc = models.DatabaseConnection(tenant_id=t.id, name="maskdb", db_type="sqlite", database=str(db_path))
    isolated_db.add_all([u, dc])
    isolated_db.flush()
    isolated_db.add(
        models.ColumnAccessPolicy(
            tenant_id=t.id,
            database_id=dc.id,
            table_name="staff",
            column_name="salary",
            allowed_roles_json=["Admin"],
            action="mask",
            enabled=True,
        )
    )
    isolated_db.commit()

    res = sql_engine.execute_safe_sql(dc, "SELECT id, name, salary FROM staff", db_session=isolated_db, current_user=u)
    assert res["rows"][0]["salary"] == "[REDACTED]"


def test_review_c1_zero_row_repair_threads_rls_and_cls(isolated_db, tmp_path: Path):
    db_path = tmp_path / "zrr_rls.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE invoices (id INTEGER PRIMARY KEY, region TEXT, amount REAL)")
    conn.executemany(
        "INSERT INTO invoices (id, region, amount) VALUES (?, ?, ?)",
        [(1, "NA", 100.0), (2, "EMEA", 200.0)],
    )
    conn.commit()
    conn.close()

    t = models.Tenant(name="ZrrTenant")
    isolated_db.add(t)
    isolated_db.flush()
    u = models.User(
        email="emea@zrr.test",
        hashed_password="x",
        role="Analyst",
        tenant_id=t.id,
        rls_attributes_json={"region": ["EMEA"]},
    )
    dc = models.DatabaseConnection(tenant_id=t.id, name="zrrdb", db_type="sqlite", database=str(db_path))
    isolated_db.add_all([u, dc])
    isolated_db.flush()
    isolated_db.add(
        models.RowAccessPolicy(
            tenant_id=t.id,
            database_id=dc.id,
            table_name="invoices",
            column_name="region",
            attribute_key="region",
            operator="eq",
            enabled=True,
        )
    )
    isolated_db.commit()

    res, _ = sql_engine.execute_sql_with_zero_row_repair(
        dc,
        {"sql": "SELECT id, region FROM invoices"},
        "show invoices",
        db_session=isolated_db,
        current_user=u,
    )
    assert res["row_count"] == 1
    assert res["rows"][0]["region"] == "EMEA"


def test_review_c6_connection_factory_resolves_warehouse_urls():
    dc = SimpleNamespace(
        db_type="snowflake",
        host="xy12345.snowflakecomputing.com",
        port=443,
        username="svc_ro",
        password=None,
        database="ANALYTICS",
        connection_string=None,
        warehouse_auth_json_encrypted=None,
    )
    url = DatabaseConnectionFactory.get_connection_url(dc)
    assert url is not None and "snowflake" in url.lower()


def test_review_i11_schema_linker_only_uses_onnx_provider():
    from services import embedding_provider

    fake_remote = SimpleNamespace(embed_query=lambda q: [1.0], embed_documents=lambda ds: [[1.0] for _ in ds])
    with embedding_provider._local_lock:
        old = dict(embedding_provider._local_instances)
        embedding_provider._local_instances.clear()
        embedding_provider._local_instances["gemini:fake"] = fake_remote
    try:
        assert _try_get_local_onnx_embedder() is None
    finally:
        with embedding_provider._local_lock:
            embedding_provider._local_instances.clear()
            embedding_provider._local_instances.update(old)


def test_review_i10_governance_preview_uses_known_schema(isolated_app, isolated_db):
    client = isolated_app
    t = models.Tenant(name="PrevTenant")
    isolated_db.add(t)
    isolated_db.flush()
    u = models.User(email="adm@prev.test", hashed_password="x", role="Admin", tenant_id=t.id, is_active=True, is_verified=True)
    dc = models.DatabaseConnection(tenant_id=t.id, name="prevdb", db_type="sqlite", database=":memory:")
    isolated_db.add_all([u, dc])
    isolated_db.flush()
    sch = models.DatabaseSchema(connection_id=dc.id, schema_name="public")
    isolated_db.add(sch)
    isolated_db.flush()
    tbl = models.TableMetadata(schema_id=sch.id, table_name="invoices")
    isolated_db.add(tbl)
    isolated_db.flush()
    for c_name in ("id", "amount", "ssn"):
        isolated_db.add(models.ColumnMetadata(table_id=tbl.id, column_name=c_name, data_type="TEXT"))
    isolated_db.add(
        models.ColumnAccessPolicy(
            tenant_id=t.id, database_id=dc.id, table_name="invoices", column_name="ssn", allowed_roles_json=["Admin"], action="deny", enabled=True
        )
    )
    isolated_db.commit()

    tok = auth.create_access_token(data={"sub": u.email, "tenant_id": t.id, "role": u.role, "tv": u.token_version})
    resp = client.post(
        "/api/governance/policies/preview",
        headers={"Authorization": f"Bearer {tok}"},
        json={"database_id": dc.id, "sql": "SELECT * FROM invoices", "subject_role": "Analyst"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["allowed"] is True
    assert "ssn" not in body["rewritten_sql"].lower()
