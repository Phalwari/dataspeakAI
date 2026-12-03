"""Tests for NR-4.1-C: Structured Conversational Follow-ups (F-03)."""

import os
import sys
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

import models
from auth import create_access_token
from database import Base, get_db
from main import app

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = override_get_db
    yield
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()


def _seed_tenant_user_db_and_metric(db, tenant_name="Acme", email="alice@acme.com", role="Admin"):
    tenant = models.Tenant(name=tenant_name)
    db.add(tenant)
    db.flush()

    user = models.User(
        email=email,
        hashed_password="x",
        full_name="Alice",
        tenant_id=tenant.id,
        role=role,
        is_verified=True,
        is_active=True,
    )
    db.add(user)
    db.flush()

    db_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="SalesDB",
        db_type="sqlite",
        host="localhost",
        database=":memory:",
    )
    db.add(db_conn)
    db.flush()

    db.add(models.UserDatabaseAccess(user_id=user.id, database_id=db_conn.id))

    metric = models.GlossaryTerm(
        tenant_id=tenant.id,
        connection_id=db_conn.id,
        term="Net Revenue",
        definition="Gross revenue minus refunds",
        synonyms=["revenue"],
        sql_expression="SUM(net_amount)",
        status="approved",
        created_by=user.id,
        approved_by=user.id,
    )
    db.add(metric)
    db.commit()
    db.refresh(tenant)
    db.refresh(user)
    db.refresh(db_conn)
    db.refresh(metric)
    return tenant.id, user.email, user.role, db_conn.id, metric.id


def test_multiturn_sql_followups_preserve_and_update_context():
    db = TestingSessionLocal()
    tenant_id, user_email, user_role, db_conn_id, _ = _seed_tenant_user_db_and_metric(db)
    token = create_access_token({"sub": user_email, "tenant_id": tenant_id, "role": user_role, "tv": 1})
    db.close()

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}

    with patch("routers.chat.generate_sql_from_nl") as mock_gen, \
         patch("routers.chat.execute_safe_sql") as mock_exec, \
         patch("routers.chat.llm_gateway.generate_sync", return_value="Summary"):
        mock_gen.return_value = {"sql": "SELECT city, SUM(net_amount) AS rev FROM orders GROUP BY city", "explanation": "ok", "attempts": 1}
        mock_exec.return_value = {
            "columns": ["city", "rev"],
            "rows": [{"city": "Lahore", "rev": 500}, {"city": "Karachi", "rev": 700}],
            "row_count": 2,
            "execution_time_ms": 5.0,
        }

        # Turn 1: Initial query with approved metric + period
        r1 = client.post(
            "/api/chat",
            json={"query": "Show Net Revenue in Q1 2026", "database_id": db_conn_id},
            headers=headers,
        )
        assert r1.status_code == 200
        d1 = r1.json()
        conv_id = d1["conversation_id"]
        assert d1["context_version"] == 1
        assert d1["context_state"]["database_id"] == db_conn_id
        assert d1["context_state"]["metric"]["name"] == "Net Revenue"
        assert d1["context_state"]["date_range"]["label"] == "Q1 2026"

        # Turn 2: "only Lahore" preserves DB, metric, and date_range while adding filter
        r2 = client.post(
            "/api/chat",
            json={"conversation_id": conv_id, "query": "only Lahore", "expected_context_version": d1["context_version"]},
            headers=headers,
        )
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["context_version"] == 2
        assert d2["context_state"]["database_id"] == db_conn_id
        assert d2["context_state"]["metric"]["name"] == "Net Revenue"
        assert d2["context_state"]["date_range"]["label"] == "Q1 2026"
        assert any(f["value"] == "Lahore" for f in d2["context_state"]["filters"])
        assert "Lahore" in mock_gen.call_args.kwargs.get("structured_context_text", "")

        # Turn 3: "compare with the previous quarter"
        r3 = client.post(
            "/api/chat",
            json={"conversation_id": conv_id, "query": "compare with the previous quarter", "expected_context_version": d2["context_version"]},
            headers=headers,
        )
        assert r3.status_code == 200
        d3 = r3.json()
        assert d3["context_state"]["comparison"]["type"] == "previous_quarter"

        # Turn 4: "same period last year"
        r4 = client.post(
            "/api/chat",
            json={"conversation_id": conv_id, "query": "same period last year", "expected_context_version": d3["context_version"]},
            headers=headers,
        )
        assert r4.status_code == 200
        d4 = r4.json()
        assert d4["context_state"]["comparison"]["type"] == "same_period_last_year"


def test_ambiguity_returns_clarification_without_mutating_context():
    db = TestingSessionLocal()
    tenant_id, user_email, user_role, _, _ = _seed_tenant_user_db_and_metric(db)
    token = create_access_token({"sub": user_email, "tenant_id": tenant_id, "role": user_role, "tv": 1})
    db.close()

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}

    # "same period last year" with no prior date_range triggers clarification
    r = client.post(
        "/api/chat",
        json={"query": "same period last year"},
        headers=headers,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["clarification_needed"] is True
    assert data["query_type"] == "clarification"
    assert len(data["clarification_options"]) >= 2
    assert data["context_state"] is None
    assert data["context_version"] == 0

    # "compare those two" with no prior entities triggers clarification
    r2 = client.post(
        "/api/chat",
        json={"conversation_id": data["conversation_id"], "query": "compare those two"},
        headers=headers,
    )
    assert r2.status_code == 200
    assert r2.json()["clarification_needed"] is True


def test_topic_reset_and_rag_switch():
    db = TestingSessionLocal()
    tenant_id, user_email, user_role, db_conn_id, _ = _seed_tenant_user_db_and_metric(db)
    token = create_access_token({"sub": user_email, "tenant_id": tenant_id, "role": user_role, "tv": 1})
    db.close()

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}

    with patch("routers.chat.generate_sql_from_nl") as mock_gen, \
         patch("routers.chat.execute_safe_sql") as mock_exec, \
         patch("routers.chat.llm_gateway.generate_sync", return_value="Summary"), \
         patch("routers.chat.retrieve_rag_chunks", return_value=[]):
        mock_gen.return_value = {"sql": "SELECT 1 AS x", "explanation": "ok", "attempts": 1}
        mock_exec.return_value = {"columns": ["x"], "rows": [{"x": 1}], "row_count": 1, "execution_time_ms": 2.0}

        r1 = client.post("/api/chat", json={"query": "Show Net Revenue in Q1 2026", "database_id": db_conn_id}, headers=headers)
        conv_id = r1.json()["conversation_id"]
        assert r1.json()["context_state"]["database_id"] == db_conn_id

        # Topic reset clears prior metric/filters/DB
        r2 = client.post("/api/chat", json={"conversation_id": conv_id, "query": "new topic: switch to documents"}, headers=headers)
        assert r2.status_code == 200
        d2 = r2.json()
        assert not (d2["context_state"] or {}).get("database_id")
        assert not (d2["context_state"] or {}).get("metric")


def test_pre_execution_revalidation_strips_revoked_db_and_retired_metric():
    db = TestingSessionLocal()
    tenant_id, user_email, user_role, db_conn_id, metric_id = _seed_tenant_user_db_and_metric(db, role="Business Owner")
    user = db.query(models.User).filter_by(email=user_email).first()
    metric = db.query(models.GlossaryTerm).filter_by(id=metric_id).first()
    conv = models.Conversation(
        tenant_id=tenant_id,
        user_id=user.id,
        title="Analysis",
        platform="web",
        context_state={
            "source_mode": "sql",
            "database_id": db_conn_id,
            "database_name": "SalesDB",
            "metric": {"id": metric.id, "name": metric.term, "version": 1, "status": "approved"},
        },
        context_version=2,
    )
    db.add(conv)
    db.commit()
    conv_id = conv.id

    # Now revoke UserDatabaseAccess and deprecate GlossaryTerm
    db.query(models.UserDatabaseAccess).filter_by(user_id=user.id).delete()
    metric.status = "deprecated"
    db.commit()

    token = create_access_token({"sub": user_email, "tenant_id": tenant_id, "role": user_role, "tv": 1})
    db.close()

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}

    with patch("routers.chat.retrieve_rag_chunks", return_value=[]), \
         patch("routers.chat.llm_gateway.generate_sync", return_value="Fallback"):
        r = client.post(
            "/api/chat",
            json={"conversation_id": conv_id, "query": "what does the PDF document say about Q2 2026?"},
            headers=headers,
        )
        assert r.status_code == 200
        data = r.json()
        assert len(data["revalidation_notices"]) >= 2
        assert not (data["context_state"] or {}).get("database_id")
        assert not (data["context_state"] or {}).get("metric")


def test_failed_sql_and_cas_conflict_do_not_corrupt_context():
    db = TestingSessionLocal()
    tenant_id, user_email, user_role, db_conn_id, _ = _seed_tenant_user_db_and_metric(db)
    token = create_access_token({"sub": user_email, "tenant_id": tenant_id, "role": user_role, "tv": 1})
    db.close()

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}

    with patch("routers.chat.generate_sql_from_nl") as mock_gen, \
         patch("routers.chat.execute_safe_sql") as mock_exec, \
         patch("routers.chat.llm_gateway.generate_sync", return_value="Summary"):
        mock_gen.return_value = {"sql": "SELECT 1", "explanation": "ok", "attempts": 1}
        mock_exec.return_value = {"columns": ["x"], "rows": [{"x": 1}], "row_count": 1, "execution_time_ms": 2.0}

        r1 = client.post("/api/chat", json={"query": "Show Net Revenue in Q1 2026", "database_id": db_conn_id}, headers=headers)
        conv_id = r1.json()["conversation_id"]
        assert r1.json()["context_version"] == 1

        # Simulate failed SQL generation on turn 2 -> committed context_version must remain 1
        mock_gen.return_value = {"error": "syntax error", "explanation": "bad"}
        r_fail = client.post("/api/chat", json={"conversation_id": conv_id, "query": "only Lahore"}, headers=headers)
        assert r_fail.status_code == 200
        assert r_fail.json()["context_version"] == 1
        assert not any(f["value"] == "Lahore" for f in (r_fail.json()["context_state"] or {}).get("filters", []))

        # Stale expected_context_version=0 triggers CAS conflict without clobbering
        mock_gen.return_value = {"sql": "SELECT 1", "explanation": "ok", "attempts": 1}
        r_stale = client.post(
            "/api/chat",
            json={"conversation_id": conv_id, "query": "only Karachi", "expected_context_version": 0},
            headers=headers,
        )
        assert r_stale.status_code == 200
        d_stale = r_stale.json()
        assert d_stale["context_conflict"] is True
        assert any(f["value"] == "Karachi" for f in d_stale["interpreted_context"]["filters"])


def test_context_patch_delete_and_rbac():
    db = TestingSessionLocal()
    tenant_id, user_email, user_role, db_conn_id, _ = _seed_tenant_user_db_and_metric(db)
    user = db.query(models.User).filter_by(email=user_email).first()
    conv = models.Conversation(
        tenant_id=tenant_id,
        user_id=user.id,
        title="Context Edit",
        platform="web",
        context_state={
            "source_mode": "sql",
            "database_id": db_conn_id,
            "database_name": "SalesDB",
            "filters": [{"field": "entity", "op": "=", "value": "Lahore"}],
        },
        context_version=3,
    )
    db.add(conv)
    db.flush()

    other_user = models.User(
        email="bob@acme.com",
        hashed_password="x",
        full_name="Bob",
        tenant_id=tenant_id,
        role="Viewer",
        is_verified=True,
        is_active=True,
    )
    db.add(other_user)
    db.flush()
    db.add(models.ConversationShare(conversation_id=conv.id, shared_with_user_id=other_user.id, granted_by_user_id=user.id))
    db.commit()

    owner_token = create_access_token({"sub": user_email, "tenant_id": tenant_id, "role": user_role, "tv": 1})
    shared_token = create_access_token({"sub": other_user.email, "tenant_id": tenant_id, "role": other_user.role, "tv": 1})
    conv_id = conv.id
    db.close()

    client = TestClient(app)

    # Read-only shared user gets 403 on PATCH and DELETE
    r_ro = client.patch(
        f"/api/conversations/{conv_id}/context",
        json={"remove_field": "filter", "remove_key": "entity=Lahore"},
        headers={"Authorization": f"Bearer {shared_token}"},
    )
    assert r_ro.status_code == 403

    # Owner removes filter chip via PATCH
    r_patch = client.patch(
        f"/api/conversations/{conv_id}/context",
        json={"expected_context_version": 3, "remove_field": "filter", "remove_key": "entity=Lahore"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["context_version"] == 4
    assert "filters" not in (r_patch.json()["context_state"] or {})

    # Stale PATCH returns 409
    r_409 = client.patch(
        f"/api/conversations/{conv_id}/context",
        json={"expected_context_version": 3, "remove_field": "database"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert r_409.status_code == 409

    # Owner resets context via DELETE
    r_del = client.delete(
        f"/api/conversations/{conv_id}/context",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert r_del.status_code == 200
    assert r_del.json()["context_state"] is None
    assert r_del.json()["context_version"] == 5
