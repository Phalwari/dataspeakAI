"""Task GR-1.2-A-T02: Plan-gated embed referral branding enforcement & JWT claims."""

from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import auth  # noqa: E402
import models  # noqa: E402
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402
from services.widget_session_service import get_widget_hmac_secret  # noqa: E402


@pytest.fixture()
def embed_ctx(monkeypatch):
    monkeypatch.setenv("EMBED_ANALYTICS_SDK_ENABLED", "true")
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, TestingSession
    app.dependency_overrides.pop(get_db, None)
    engine.dispose()


def _seed_tenant_and_admin(SessionLocal, *, name: str, plan_tier: str):
    with SessionLocal() as db:
        tenant = models.Tenant(name=name)
        db.add(tenant)
        db.flush()
        sub = models.Subscription(
            tenant_id=tenant.id,
            plan_tier=plan_tier,
            plan_version=1,
            status="active",
            currency="usd",
            unit_amount_minor=0 if plan_tier == "free" else 4900,
        )
        user = models.User(
            email=f"admin@{name.lower().replace(' ', '')}.test",
            hashed_password=auth.get_password_hash("StrongPass123!"),
            role="Admin",
            is_verified=True,
            tenant_id=tenant.id,
        )
        db.add(sub)
        db.add(user)
        db.commit()
        token = auth.create_access_token(
            data={"sub": user.email, "tv": 1},
            expires_delta=timedelta(minutes=30),
        )
        return tenant.id, {"Authorization": f"Bearer {token}"}


def test_free_tier_embed_key_blocks_hiding_branding_on_create_and_update(embed_ctx) -> None:
    client, SessionLocal = embed_ctx
    _tenant_id, headers = _seed_tenant_and_admin(SessionLocal, name="FreeOrg", plan_tier="free")

    nested = client.post(
        "/api/embed/keys",
        json={
            "name": "Free Nested",
            "allowed_origins": ["https://free.example.com"],
            "appearance": {"branding": {"show_branding": False}},
        },
        headers=headers,
    )
    assert nested.status_code == 403
    assert nested.json()["detail"]["code"] == "BRANDING_REMOVAL_REQUIRES_PAID_PLAN"

    flat = client.post(
        "/api/embed/keys",
        json={
            "name": "Free Flat",
            "allowed_origins": ["https://free.example.com"],
            "appearance": {"show_branding": False},
        },
        headers=headers,
    )
    assert flat.status_code == 403
    assert flat.json()["detail"]["code"] == "BRANDING_REMOVAL_REQUIRES_PAID_PLAN"

    created = client.post(
        "/api/embed/keys",
        json={
            "name": "Free Allowed",
            "allowed_origins": ["https://free.example.com"],
            "appearance": {"branding": {"show_branding": True}},
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    key_id = created.json()["id"]

    patch_blocked = client.patch(
        f"/api/embed/keys/{key_id}",
        json={"appearance": {"branding": {"show_branding": False}}},
        headers=headers,
    )
    assert patch_blocked.status_code == 403
    assert patch_blocked.json()["detail"]["code"] == "BRANDING_REMOVAL_REQUIRES_PAID_PLAN"


def test_pro_tier_can_hide_branding_and_jwt_reflects_gate(embed_ctx) -> None:
    client, SessionLocal = embed_ctx
    _tenant_id, headers = _seed_tenant_and_admin(SessionLocal, name="ProOrg", plan_tier="pro")

    created = client.post(
        "/api/embed/keys",
        json={
            "name": "Pro White Label",
            "allowed_origins": ["https://pro.example.com"],
            "appearance": {"branding": {"show_branding": False}},
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    raw_key = created.json()["embed_key"]

    sess = client.post(
        "/api/embed/sessions",
        json={"origin": "https://pro.example.com", "rls_context": {}},
        headers={"X-Embed-Key": raw_key},
    )
    assert sess.status_code == 200, sess.text
    body = sess.json()
    assert body["show_branding"] is False
    claims = jwt.decode(body["session_token"], get_widget_hmac_secret(), algorithms=["HS256"])
    assert claims["show_branding"] is False

    # Verify /api/embed/kpis returns show_branding=False for paid tenant too
    with SessionLocal() as db:
        conn = models.DatabaseConnection(
            tenant_id=_tenant_id,
            name="ProDB",
            db_type="sqlite",
            host="localhost",
            port=0,
            username="",
            password="",
            database=":memory:",
        )
        db.add(conn)
        db.flush()
        key_row = db.query(models.EmbedAnalyticsKey).first()
        key_row.database_id = conn.id
        db.commit()
    sess2 = client.post(
        "/api/embed/sessions",
        json={"origin": "https://pro.example.com", "rls_context": {}},
        headers={"X-Embed-Key": raw_key},
    )
    assert sess2.status_code == 200, sess2.text
    pro_kpis = client.post(
        "/api/embed/kpis",
        json={"limit": 5},
        headers={
            "Authorization": f"Bearer {sess2.json()['session_token']}",
            "Origin": "https://pro.example.com",
        },
    )
    assert pro_kpis.status_code == 200, pro_kpis.text
    assert pro_kpis.json()["show_branding"] is False


def test_free_tier_downgraded_key_forces_show_branding_true_in_session(embed_ctx) -> None:
    client, SessionLocal = embed_ctx
    _tenant_id, headers = _seed_tenant_and_admin(SessionLocal, name="DowngradedOrg", plan_tier="free")

    created = client.post(
        "/api/embed/keys",
        json={"name": "Legacy", "allowed_origins": ["https://down.example.com"]},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    key_id = created.json()["id"]
    raw_key = created.json()["embed_key"]

    # Simulate a key saved before downgrade with show_branding: False
    with SessionLocal() as db:
        row = db.query(models.EmbedAnalyticsKey).filter(models.EmbedAnalyticsKey.id == key_id).first()
        row.appearance_json = {"branding": {"show_branding": False}}
        db.commit()

    sess = client.post(
        "/api/embed/sessions",
        json={"origin": "https://down.example.com", "rls_context": {}},
        headers={"X-Embed-Key": raw_key},
    )
    assert sess.status_code == 200, sess.text
    body = sess.json()
    assert body["show_branding"] is True
    claims = jwt.decode(body["session_token"], get_widget_hmac_secret(), algorithms=["HS256"])
    assert claims["show_branding"] is True

    with SessionLocal() as db:
        conn = models.DatabaseConnection(
            tenant_id=_tenant_id,
            name="FreeDB",
            db_type="sqlite",
            host="localhost",
            port=0,
            username="",
            password="",
            database=":memory:",
        )
        db.add(conn)
        db.flush()
        key_row = db.query(models.EmbedAnalyticsKey).filter(models.EmbedAnalyticsKey.id == key_id).first()
        key_row.database_id = conn.id
        db.commit()
    sess2 = client.post(
        "/api/embed/sessions",
        json={"origin": "https://down.example.com", "rls_context": {}},
        headers={"X-Embed-Key": raw_key},
    )
    assert sess2.status_code == 200, sess2.text
    free_kpis = client.post(
        "/api/embed/kpis",
        json={"limit": 5},
        headers={
            "Authorization": f"Bearer {sess2.json()['session_token']}",
            "Origin": "https://down.example.com",
        },
    )
    assert free_kpis.status_code == 200, free_kpis.text
    assert free_kpis.json()["show_branding"] is True
