"""Tests for NR-4.2-B: Feedback & Evaluation Workspace (T01..T07)."""

import os
import sys
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

import models
from database import Base, get_db
from dependencies import get_current_user
from main import app


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def seeded_env(db_session):
    t1 = models.Tenant(name="Tenant One")
    t2 = models.Tenant(name="Tenant Two")
    db_session.add_all([t1, t2])
    db_session.flush()

    admin_user = models.User(
        email="admin@t1.com",
        hashed_password="x",
        tenant_id=t1.id,
        role="admin",
        is_verified=True,
    )
    member_user = models.User(
        email="member@t1.com",
        hashed_password="x",
        tenant_id=t1.id,
        role="member",
        is_verified=True,
    )
    other_tenant_user = models.User(
        email="admin@t2.com",
        hashed_password="x",
        tenant_id=t2.id,
        role="admin",
        is_verified=True,
    )
    db_session.add_all([admin_user, member_user, other_tenant_user])
    db_session.flush()

    conv = models.Conversation(tenant_id=t1.id, user_id=member_user.id, title="Q4 Revenue")
    db_session.add(conv)
    db_session.flush()

    user_msg = models.Message(
        conversation_id=conv.id,
        sender_role="user",
        content="What was Q4 revenue for alice@example.com with postgresql://user:secret@db:5432/prod?",
    )
    assistant_msg = models.Message(
        conversation_id=conv.id,
        sender_role="assistant",
        content="Q4 revenue was $100.",
        metadata_json={
            "request_id": "req-123",
            "prompt_version": "v1.0",
            "model_name": "gemini-2.5-flash",
            "query_type": "sql",
            "sources": [{"document_id": 10, "filename": "q4.pdf", "version": 2}],
        },
    )
    db_session.add_all([user_msg, assistant_msg])
    db_session.commit()

    return {
        "t1": t1,
        "t2": t2,
        "admin": admin_user,
        "member": member_user,
        "other": other_tenant_user,
        "assistant_msg": assistant_msg,
    }


def _make_client(db_session, user):
    def override_get_db():
        yield db_session

    def override_get_user():
        return user

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_user
    return TestClient(app)


def test_feedback_capture_provenance_triage_and_promotion(db_session, seeded_env):
    member_client = _make_client(db_session, seeded_env["member"])
    msg_id = seeded_env["assistant_msg"].id

    # T01 & T02: Submit feedback and verify sanitized provenance
    res = member_client.post(
        "/api/feedback",
        json={
            "message_id": msg_id,
            "category": "wrong_calculation",
            "comment": "Contact alice@example.com for details",
            "user_correction": "Q4 revenue was $250.",
        },
    )
    assert res.status_code == 201, res.text
    fb = res.json()
    assert fb["category"] == "wrong_calculation"
    assert fb["status"] == "new"
    prov = fb["provenance_json"]
    assert prov["request_id"] == "req-123"
    assert "secret@db" not in (prov.get("query_preview") or "")
    assert "[REDACTED_CONNECTION_URI]" in (prov.get("query_preview") or "")

    # Non-reviewer cannot triage
    triage_forbidden = member_client.patch(f"/api/feedback/{fb['id']}/triage", json={"status": "triaged"})
    assert triage_forbidden.status_code == 403

    # T03: Admin triages and links duplicate
    admin_client = _make_client(db_session, seeded_env["admin"])
    res2 = admin_client.post(
        "/api/feedback",
        json={"message_id": msg_id, "category": "unclear_response"},
    )
    fb2 = res2.json()
    triage_res = admin_client.patch(
        f"/api/feedback/{fb2['id']}/triage",
        json={
            "status": "duplicate",
            "assigned_to_user_id": seeded_env["admin"].id,
            "duplicate_of_feedback_id": fb["id"],
            "disposition_notes": "Duplicate of calculation issue",
        },
    )
    assert triage_res.status_code == 200
    assert triage_res.json()["duplicate_of_feedback_id"] == fb["id"]

    # T04 & T05: Create shared dataset, require redaction, promote feedback to executable case
    ds_res = admin_client.post(
        "/api/evaluations/datasets",
        json={"name": "Core Regression", "version": "v1", "scope": "shared"},
    )
    assert ds_res.status_code == 201
    ds_id = ds_res.json()["id"]

    # Shared dataset without redaction must be rejected
    no_redact = admin_client.post(
        f"/api/feedback/{fb['id']}/promote",
        json={"dataset_id": ds_id, "redact_pii": False},
    )
    assert no_redact.status_code == 400

    promote_res = admin_client.post(
        f"/api/feedback/{fb['id']}/promote",
        json={
            "dataset_id": ds_id,
            "redact_pii": True,
            "assertions": {"required_keywords": ["250"], "must_abstain": False},
        },
    )
    assert promote_res.status_code == 201, promote_res.text
    case = promote_res.json()
    assert case["is_redacted"] is True
    assert "alice@example.com" not in case["redacted_query"]
    assert "[REDACTED_EMAIL]" in case["redacted_query"]

    # T06 & T07: Freeze dataset, run candidate comparison, promote & rollback prompt
    freeze_res = admin_client.post(f"/api/evaluations/datasets/{ds_id}/freeze")
    assert freeze_res.status_code == 200
    assert freeze_res.json()["is_frozen"] is True

    p1 = admin_client.post(
        "/api/evaluations/prompts",
        json={"name": "sql_gen", "version_tag": "v1", "template_text": "Return 250", "model_name": "gemini-2.5-flash"},
    ).json()
    p2 = admin_client.post(
        "/api/evaluations/prompts",
        json={"name": "sql_gen", "version_tag": "v2", "template_text": "Return 250 with abstain", "model_name": "gemini-2.5-pro"},
    ).json()

    r1 = admin_client.post("/api/evaluations/runs", json={"dataset_id": ds_id, "prompt_version_id": p1["id"]}).json()
    r2 = admin_client.post("/api/evaluations/runs", json={"dataset_id": ds_id, "prompt_version_id": p2["id"]}).json()

    cmp_res = admin_client.get(f"/api/evaluations/runs/compare?baseline_id={r1['id']}&candidate_id={r2['id']}")
    assert cmp_res.status_code == 200
    assert "deltas" in cmp_res.json()
    assert cmp_res.json()["deltas"]["estimated_cost_usd"] > 0

    # Non-reviewer blocked from promoting prompt
    member_client = _make_client(db_session, seeded_env["member"])
    assert member_client.post(f"/api/evaluations/prompts/{p1['id']}/promote").status_code == 403

    # Admin promotes p1, then p2, then rolls back p2 -> p1
    admin_client = _make_client(db_session, seeded_env["admin"])
    assert admin_client.post(f"/api/evaluations/prompts/{p1['id']}/promote").json()["status"] == "active"
    p2_active = admin_client.post(f"/api/evaluations/prompts/{p2['id']}/promote").json()
    assert p2_active["status"] == "active"
    assert p2_active["rollback_parent_id"] == p1["id"]

    rolled_back = admin_client.post(f"/api/evaluations/prompts/{p2['id']}/rollback").json()
    assert rolled_back["id"] == p1["id"]
    assert rolled_back["status"] == "active"

    app.dependency_overrides.clear()
