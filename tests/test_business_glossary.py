"""Tests for NR-4.1-A: Business Glossary & Approved Metrics (Feature F-01)."""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import auth
import models
from database import Base, get_db
from main import app
from services.glossary_service import get_approved_glossary_context
from services.sql_agent import SQLAgent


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


@pytest.fixture()
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _seed_users(db):
    t1 = models.Tenant(name="Alpha Corp")
    t2 = models.Tenant(name="Beta Corp")
    db.add_all([t1, t2])
    db.flush()

    admin_t1 = models.User(
        tenant_id=t1.id,
        email="admin@alpha.test",
        hashed_password="x",
        role="Admin",
        is_verified=True,
    )
    member_t1 = models.User(
        tenant_id=t1.id,
        email="analyst@alpha.test",
        hashed_password="x",
        role="Member",
        is_verified=True,
    )
    admin_t2 = models.User(
        tenant_id=t2.id,
        email="admin@beta.test",
        hashed_password="x",
        role="Admin",
        is_verified=True,
    )
    db.add_all([admin_t1, member_t1, admin_t2])
    db.commit()
    return admin_t1, member_t1, admin_t2


def _auth_header(user):
    token = auth.create_access_token({"sub": user.email, "tenant_id": user.tenant_id, "role": user.role, "tv": user.token_version})
    return {"Authorization": f"Bearer {token}"}


def test_glossary_crud_and_admin_governance(client, db_session):
    admin_t1, member_t1, admin_t2 = _seed_users(db_session)

    # Member can create a draft term
    res = client.post(
        "/api/glossary",
        json={
            "term": "Net Revenue",
            "definition": "Revenue from delivered orders only.",
            "synonyms": ["Realized Revenue"],
            "sql_expression": "SUM(amount) WHERE status = 'delivered'",
        },
        headers=_auth_header(member_t1),
    )
    assert res.status_code == 201
    term_id = res.json()["id"]
    assert res.json()["status"] == "draft"

    # Non-admin cannot approve, deprecate, or delete
    assert client.post(f"/api/glossary/{term_id}/approve", headers=_auth_header(member_t1)).status_code == 403
    assert client.post(f"/api/glossary/{term_id}/deprecate", headers=_auth_header(member_t1)).status_code == 403
    assert client.delete(f"/api/glossary/{term_id}", headers=_auth_header(member_t1)).status_code == 403

    # Cross-tenant admin gets 404
    assert client.post(f"/api/glossary/{term_id}/approve", headers=_auth_header(admin_t2)).status_code == 404

    # Tenant Admin can approve
    res_app = client.post(f"/api/glossary/{term_id}/approve", headers=_auth_header(admin_t1))
    assert res_app.status_code == 200
    assert res_app.json()["status"] == "approved"
    assert res_app.json()["approved_by"] == admin_t1.id

    # Non-admin cannot edit an approved term
    assert (
        client.put(
            f"/api/glossary/{term_id}",
            json={"definition": "Tampered"},
            headers=_auth_header(member_t1),
        ).status_code
        == 403
    )

    # Tenant Admin can deprecate and delete
    res_dep = client.post(f"/api/glossary/{term_id}/deprecate", headers=_auth_header(admin_t1))
    assert res_dep.status_code == 200
    assert res_dep.json()["status"] == "deprecated"

    assert client.delete(f"/api/glossary/{term_id}", headers=_auth_header(admin_t1)).status_code == 204


def test_glossary_prompt_context_only_includes_approved(db_session):
    admin_t1, member_t1, _ = _seed_users(db_session)
    db_session.add_all([
        models.GlossaryTerm(
            tenant_id=admin_t1.tenant_id,
            term="Approved Metric",
            definition="Official definition.",
            sql_expression="COUNT(*)",
            status="approved",
            created_by=admin_t1.id,
        ),
        models.GlossaryTerm(
            tenant_id=admin_t1.tenant_id,
            term="Draft Metric",
            definition="Unapproved draft.",
            status="draft",
            created_by=member_t1.id,
        ),
    ])
    db_session.commit()

    ctx = get_approved_glossary_context(db_session, admin_t1.tenant_id)
    assert "Approved Metric: Official definition." in ctx
    assert "[Expression: COUNT(*)]" in ctx
    assert "Draft Metric" not in ctx


def test_sql_agent_injects_approved_glossary(db_session):
    admin_t1, _, _ = _seed_users(db_session)
    db_session.add(
        models.GlossaryTerm(
            tenant_id=admin_t1.tenant_id,
            term="Active Customers",
            definition="Customers with status = 'active'.",
            status="approved",
            created_by=admin_t1.id,
        )
    )
    conn = models.DatabaseConnection(
        tenant_id=admin_t1.tenant_id,
        name="TestDB",
        db_type="sqlite",
        database=":memory:",
        connection_string="sqlite:///:memory:",
    )
    db_session.add(conn)
    db_session.commit()

    captured = {}

    def fake_generate_sync(*, prompt, **kwargs):
        captured["prompt"] = prompt
        return "```sql\nSELECT 1\n```\nExplanation: ok"

    agent = SQLAgent(max_attempts=1)
    with patch("services.sql_agent.get_db_schema_context", return_value="Table: customers\n- id (INTEGER)"), \
         patch("services.sql_agent.llm_gateway.generate_sync", side_effect=fake_generate_sync):
        agent.run(conn, "Count active customers", db_session=db_session, tenant_id=admin_t1.tenant_id)

    assert "Active Customers: Customers with status = 'active'." in captured["prompt"]
