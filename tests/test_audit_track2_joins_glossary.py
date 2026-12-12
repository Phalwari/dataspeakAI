"""Track 2 (SQL-03) tests: SchemaLinker, glossary ranking, and join/fan-out validation."""
import sys
from pathlib import Path

import pytest
import sqlglot
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import models
from database import Base
from services.glossary_service import get_approved_glossary_context
from services.join_service import validate_sql_joins_ast
from services.sql_agent import SchemaLinker, SQLAgent


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def _seed_tenant_and_conn(db, name="Track2 Corp", db_type="sqlite"):
    tenant = models.Tenant(name=name)
    db.add(tenant)
    db.flush()
    conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name=f"{name} DB",
        db_type=db_type,
        database="test_db",
    )
    db.add(conn)
    db.flush()
    schema = models.DatabaseSchema(connection_id=conn.id)
    db.add(schema)
    db.flush()
    return tenant, conn, schema


def _add_table(db, schema, table_name, columns):
    """columns: list of (name, data_type, is_pk, fk_target)"""
    tbl = models.TableMetadata(schema_id=schema.id, table_name=table_name)
    db.add(tbl)
    db.flush()
    for col_name, col_type, is_pk, fk_target in columns:
        db.add(
            models.ColumnMetadata(
                table_id=tbl.id,
                column_name=col_name,
                data_type=col_type,
                is_primary_key=is_pk,
                foreign_key_target=fk_target,
            )
        )
    db.flush()
    return tbl


def test_schema_linker_uses_word_boundaries_and_reserves_1hop_neighbors(db_session):
    tenant, conn, schema = _seed_tenant_and_conn(db_session)

    # Distractor table whose name is a substring of "average"
    _add_table(db_session, schema, "age", [("id", "INTEGER", True, None), ("val", "INTEGER", False, None)])

    # 15 matching tables all containing "metric" token; table_01 has a 1-hop FK partner "fk_partner"
    _add_table(db_session, schema, "fk_partner", [("id", "INTEGER", True, None), ("label", "TEXT", False, None)])
    for i in range(1, 16):
        fk = "fk_partner.id" if i == 1 else None
        _add_table(
            db_session,
            schema,
            f"metric_{i:02d}",
            [
                ("id", "INTEGER", True, None),
                ("partner_id", "INTEGER", False, fk),
                ("score", "REAL", False, None),
            ],
        )
    # Add an unrelated table
    _add_table(db_session, schema, "unrelated_xyz", [("id", "INTEGER", True, None)])
    db_session.commit()

    linker = SchemaLinker(max_tables=12)

    # "average" must NOT match table "age" via substring
    selected_avg = linker.select_tables(
        user_question="What is the average metric_01 score?",
        db_conn=conn,
        db_session=db_session,
    )
    assert "age" not in selected_avg
    assert "metric_01" in selected_avg
    assert "fk_partner" in selected_avg

    # Even with 15 direct matches exceeding max_tables=12, 1-hop FK partner of top match is reserved
    question_15 = "Compare " + " ".join(f"metric_{i:02d}" for i in range(1, 16))
    selected_15 = linker.select_tables(
        user_question=question_15,
        db_conn=conn,
        db_session=db_session,
    )
    assert len(selected_15) == 12
    assert "fk_partner" in selected_15


def test_glossary_ranks_by_question_and_excludes_sql_for_mongo(db_session):
    tenant, conn, _ = _seed_tenant_and_conn(db_session)
    user = models.User(
        tenant_id=tenant.id,
        email="owner@track2.test",
        hashed_password="hash",
        role="admin",
        is_verified=True,
    )
    db_session.add(user)
    db_session.flush()

    # Insert 30 approved terms alphabetically (a_term_01 .. z_target_term)
    for i in range(1, 30):
        db_session.add(
            models.GlossaryTerm(
                tenant_id=tenant.id,
                connection_id=conn.id,
                term=f"a_term_{i:02d}",
                definition=f"Filler definition {i}",
                sql_expression=f"SUM(col_{i})",
                status="approved",
                created_by=user.id,
            )
        )
    db_session.add(
        models.GlossaryTerm(
            tenant_id=tenant.id,
            connection_id=conn.id,
            term="z_target_revenue",
            definition="Net recognized revenue excluding refunds.",
            sql_expression="SUM(orders.total - orders.refund)",
            status="approved",
            created_by=user.id,
        )
    )
    db_session.commit()

    # Term #30 alphabetically must be returned when mentioned in user_question
    ctx_sql = get_approved_glossary_context(
        db_session,
        tenant.id,
        conn.id,
        user_question="What is our z_target_revenue this month?",
        include_sql_expressions=True,
        limit=25,
    )
    assert "z_target_revenue" in ctx_sql
    assert "[Expression: SUM(orders.total - orders.refund)]" in ctx_sql

    # MongoDB mode omits SQL expressions
    ctx_mongo = get_approved_glossary_context(
        db_session,
        tenant.id,
        conn.id,
        user_question="What is our z_target_revenue this month?",
        include_sql_expressions=False,
        limit=25,
    )
    assert "z_target_revenue" in ctx_mongo
    assert "Net recognized revenue excluding refunds." in ctx_mongo
    assert "[Expression:" not in ctx_mongo
    assert "SUM(orders.total - orders.refund)" not in ctx_mongo


def test_validate_sql_joins_ast_blocks_unaggregated_cte_and_multichild_fanout(db_session):
    tenant, conn, schema = _seed_tenant_and_conn(db_session)
    _add_table(db_session, schema, "organizations", [("id", "INTEGER", True, None), ("name", "TEXT", False, None)])
    _add_table(
        db_session,
        schema,
        "orders",
        [("id", "INTEGER", True, None), ("total", "REAL", False, None), ("org_id", "INTEGER", False, "organizations.id")],
    )
    _add_table(
        db_session,
        schema,
        "order_items",
        [("id", "INTEGER", True, None), ("order_id", "INTEGER", False, "orders.id"), ("amount", "REAL", False, None)],
    )
    _add_table(
        db_session,
        schema,
        "shipments",
        [("id", "INTEGER", True, None), ("order_id", "INTEGER", False, "orders.id"), ("fee", "REAL", False, None)],
    )
    _add_table(
        db_session,
        schema,
        "invoices",
        [("id", "INTEGER", True, None), ("org_id", "INTEGER", False, "organizations.id"), ("amount", "REAL", False, None)],
    )
    _add_table(
        db_session,
        schema,
        "refunds",
        [("id", "INTEGER", True, None), ("invoice_id", "INTEGER", False, "invoices.id"), ("amount", "REAL", False, None)],
    )
    _add_table(
        db_session,
        schema,
        "payer_contracts",
        [("payer_id", "INTEGER", True, None), ("plan_id", "INTEGER", True, None), ("rate", "REAL", False, None)],
    )
    _add_table(
        db_session,
        schema,
        "claims",
        [("id", "INTEGER", True, None), ("payer_id", "INTEGER", False, None), ("plan_id", "INTEGER", False, None), ("amount", "REAL", False, None)],
    )
    db_session.add(
        models.TableRelationship(
            schema_id=schema.id,
            source_table="claims",
            source_columns=["payer_id", "plan_id"],
            target_table="payer_contracts",
            target_columns=["payer_id", "plan_id"],
        )
    )
    db_session.commit()

    # 1. Unaggregated CTE pass-through of 1:N child MUST be rejected
    cte_bypass_sql = (
        "WITH c AS (SELECT * FROM order_items) "
        "SELECT SUM(o.total) FROM orders o JOIN c ON o.id = c.order_id"
    )
    ok_cte, err_cte = validate_sql_joins_ast(sqlglot.parse_one(cte_bypass_sql), conn, db_session, tenant.id)
    assert not ok_cte and err_cte is not None

    # 2. Sibling-child M x N fan-out (orders -> order_items AND orders -> shipments) with SUM(...) MUST be rejected
    multichild_sql = (
        "SELECT SUM(oi.amount) FROM orders o "
        "JOIN order_items oi ON o.id = oi.order_id "
        "JOIN shipments s ON o.id = s.order_id"
    )
    ok_mc, err_mc = validate_sql_joins_ast(sqlglot.parse_one(multichild_sql), conn, db_session, tenant.id)
    assert not ok_mc and err_mc is not None

    # 3. COUNT(*) and COUNT(parent.id) inflation on 1:N join MUST be rejected
    count_star_sql = "SELECT COUNT(*) FROM orders o JOIN order_items oi ON o.id = oi.order_id"
    ok_cs, err_cs = validate_sql_joins_ast(sqlglot.parse_one(count_star_sql), conn, db_session, tenant.id)
    assert not ok_cs and err_cs is not None

    count_parent_sql = "SELECT COUNT(o.id) FROM orders o JOIN order_items oi ON o.id = oi.order_id"
    ok_cp, err_cp = validate_sql_joins_ast(sqlglot.parse_one(count_parent_sql), conn, db_session, tenant.id)
    assert not ok_cp and err_cp is not None

    # 4. Partial composite FK join (1 of 2 cols) MUST be rejected
    partial_fk_sql = (
        "SELECT c.id FROM claims c JOIN payer_contracts pc ON c.payer_id = pc.payer_id"
    )
    ok_pfk, err_pfk = validate_sql_joins_ast(sqlglot.parse_one(partial_fk_sql), conn, db_session, tenant.id)
    assert not ok_pfk and err_pfk is not None

    # 5. Full composite FK join (2 of 2 cols) MUST be allowed
    full_fk_sql = (
        "SELECT c.id FROM claims c "
        "JOIN payer_contracts pc ON c.payer_id = pc.payer_id AND c.plan_id = pc.plan_id"
    )
    ok_ffk, err_ffk = validate_sql_joins_ast(sqlglot.parse_one(full_fk_sql), conn, db_session, tenant.id)
    assert ok_ffk and err_ffk is None

    # 6. Declared multi-hop FK path (refunds -> invoices -> organizations) MUST be allowed
    multihop_sql = (
        "SELECT r.id, o.name FROM refunds r "
        "JOIN invoices i ON r.invoice_id = i.id "
        "JOIN organizations o ON i.org_id = o.id"
    )
    ok_mh, err_mh = validate_sql_joins_ast(sqlglot.parse_one(multihop_sql), conn, db_session, tenant.id)
    assert ok_mh and err_mh is None


def test_sql_agent_fail_closed_on_join_validation_exception(db_session, monkeypatch):
    tenant, conn, schema = _seed_tenant_and_conn(db_session)
    _add_table(db_session, schema, "orders", [("id", "INTEGER", True, None), ("total", "REAL", False, None)])
    db_session.commit()

    monkeypatch.setattr(
        "services.sql_agent.llm_gateway.generate_sync",
        lambda **kw: "```sql\nSELECT o.id FROM orders o\n```\nExplanation: list orders",
    )
    monkeypatch.setattr(
        "services.join_service.validate_sql_joins_ast",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    res = SQLAgent(max_attempts=1).run(conn, "list orders", db_session=db_session, tenant_id=tenant.id)
    assert res["status"] == "failed"
    assert "boom" in (res.get("error") or "") or "join validation" in (res.get("error") or "").lower()
