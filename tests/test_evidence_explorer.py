"""Tests for NR-4.1-B: Evidence Explorer."""

import os
import sys
from unittest.mock import MagicMock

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


def _seed_tenant_user_and_evidence(db, tenant_name="Acme", email="alice@acme.com", suffix="1"):
    tenant = models.Tenant(name=tenant_name)
    db.add(tenant)
    db.flush()

    user = models.User(
        email=email,
        hashed_password="x",
        full_name="Alice",
        tenant_id=tenant.id,
        role="admin",
        is_verified=True,
    )
    db.add(user)
    db.flush()

    conv = models.Conversation(
        tenant_id=tenant.id,
        user_id=user.id,
        title=f"Q4 Revenue {suffix}",
        platform="web",
    )
    db.add(conv)
    db.flush()

    user_msg = models.Message(
        conversation_id=conv.id,
        sender_role="user",
        content=f"What was Q4 revenue in {tenant_name}?",
        query_type="user",
    )
    db.add(user_msg)
    db.flush()

    asst_msg = models.Message(
        conversation_id=conv.id,
        sender_role="assistant",
        content=f"Q4 revenue for {tenant_name} was $1.2M.",
        query_type="rag",
        grounding_data={
            "status": "supported",
            "confidence": 0.92,
            "coverage_ratio": 1.0,
            "claims": [
                {
                    "claim": f"Q4 revenue for {tenant_name} was $1.2M.",
                    "grounding_status": "supported",
                    "confidence": 0.92,
                    "document_name": "q4_report.pdf",
                }
            ],
        },
        metadata_json={
            "sources": [
                {
                    "document_id": 10,
                    "document_name": "q4_report.pdf",
                    "page_number": 3,
                    "score": 0.92,
                    "snippet": "Q4 revenue reached $1.2M.",
                }
            ]
        },
    )
    db.add(asst_msg)
    db.commit()
    db.refresh(asst_msg)
    return tenant, user, asst_msg


def test_list_and_detail_evidence_and_tenant_isolation():
    db = TestingSessionLocal()
    _, user1, msg1 = _seed_tenant_user_and_evidence(db, "TenantOne", "u1@t1.com", "1")
    _, user2, msg2 = _seed_tenant_user_and_evidence(db, "TenantTwo", "u2@t2.com", "2")
    token1 = create_access_token({"sub": user1.email, "user_id": user1.id, "tenant_id": user1.tenant_id})
    msg1_id, msg2_id = msg1.id, msg2.id
    db.close()

    client = TestClient(app)

    # List returns only TenantOne's evidence
    res = client.get("/api/evidence", headers={"Authorization": f"Bearer {token1}"})
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 1
    assert body["items"][0]["message_id"] == msg1.id
    assert body["items"][0]["grounding_status"] == "supported"
    assert body["items"][0]["source_count"] == 1

    # Filter by grounding_status
    res_filtered = client.get(
        "/api/evidence?grounding_status=unsupported",
        headers={"Authorization": f"Bearer {token1}"},
    )
    assert res_filtered.status_code == 200
    assert res_filtered.json()["total"] == 0

    # Detail for own message
    detail_res = client.get(f"/api/evidence/{msg1.id}", headers={"Authorization": f"Bearer {token1}"})
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["message_id"] == msg1.id
    assert len(detail["sources"]) == 1
    assert detail["grounding_data"]["confidence"] == 0.92

    # Cross-tenant detail returns 404
    cross_res = client.get(f"/api/evidence/{msg2.id}", headers={"Authorization": f"Bearer {token1}"})
    assert cross_res.status_code == 404
