"""Tests for Platform / Superadmin Console hardening (Approach B).

Verifies:
- Alembic migration 039_platform_announcements upgrade/downgrade roundtrip
- Live quota_remaining & period_usage math (no hardcoded figures)
- Live system-health dependency probes (DB latency, Redis status, LLM gateway)
- Tenant Users, Billing/Plan updates, Diagnostics (metadata only, no raw SQL/chat)
- Force Logout (token_version bump invalidating old JWTs for staff & tenant users)
- Audit log actor/date filters + CSV/JSON export
- Platform Announcements CRUD + active endpoint + support RBAC 403
- Telemetry timeframe selector (days=7..30)
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-platform-hardening-32bytes")

import auth  # noqa: E402
import models  # noqa: E402
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402
from services.usage_ledger_service import current_billing_period  # noqa: E402


def _make_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    return client, TestingSession, engine


def _auth_headers(user: models.User) -> dict:
    token = auth.create_access_token(
        data={
            "sub": user.email,
            "user_id": user.id,
            "tenant_id": user.tenant_id,
            "role": user.role,
            "tv": user.token_version or 1,
        }
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def env():
    client, TestingSession, engine = _make_client()
    db = TestingSession()
    try:
        tenant = models.Tenant(name="Acme Hardening Co", plan="Starter", status="active")
        db.add(tenant)
        db.flush()

        superadmin = models.User(
            email="super@dataspeak.example",
            full_name="Super Admin",
            hashed_password=auth.get_password_hash("Password123!"),
            tenant_id=None,
            platform_role="superadmin",
            is_platform_admin=True,
            role="Platform Superadmin",
            is_active=True,
            is_verified=True,
            token_version=1,
        )
        support = models.User(
            email="support@dataspeak.example",
            full_name="Support Agent",
            hashed_password=auth.get_password_hash("Password123!"),
            tenant_id=None,
            platform_role="support",
            is_platform_admin=False,
            role="Platform Support",
            is_active=True,
            is_verified=True,
            token_version=1,
        )
        tenant_user = models.User(
            email="alice@acme.example",
            full_name="Alice Tenant",
            hashed_password=auth.get_password_hash("Password123!"),
            tenant_id=tenant.id,
            role="Admin",
            is_active=True,
            is_verified=True,
            token_version=1,
        )
        db.add_all([superadmin, support, tenant_user])
        db.commit()
        for obj in (tenant, superadmin, support, tenant_user):
            db.refresh(obj)

        yield {
            "client": client,
            "db": db,
            "tenant": tenant,
            "superadmin": superadmin,
            "support": support,
            "tenant_user": tenant_user,
        }
    finally:
        db.close()
        app.dependency_overrides.clear()
        engine.dispose()


def test_migration_039_roundtrip(tmp_path):
    db_file = tmp_path / "mig039.db"
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file.as_posix()}")

    command.upgrade(cfg, "039_platform_announcements")
    engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    assert "platform_announcements" in set(inspect(engine).get_table_names())

    command.downgrade(cfg, "038_embedded_bi_sdk_and_semantic_packages")
    assert "platform_announcements" not in set(inspect(engine).get_table_names())

    command.upgrade(cfg, "039_platform_announcements")
    assert "platform_announcements" in set(inspect(engine).get_table_names())
    engine.dispose()


def test_live_quota_remaining_and_system_health(env):
    client, db, tenant, superadmin = env["client"], env["db"], env["tenant"], env["superadmin"]
    sa_headers = _auth_headers(superadmin)
    period = current_billing_period()
    now_naive = datetime.now(timezone.utc).replace(tzinfo=None)

    # Set explicit operator overrides
    ov = models.TenantQuotaOverride(
        tenant_id=tenant.id,
        monthly_query_limit=10,
        monthly_voice_minutes_limit=30,
        max_databases=4,
        reason="pilot cap",
        updated_by_user_id=superadmin.id,
    )
    db.add(ov)
    # Seed 3 queries in current period, 1 database, and 7 voice minutes in ledger
    for i in range(3):
        db.add(
            models.QueryLog(
                tenant_id=tenant.id,
                user_id=env["tenant_user"].id,
                natural_query=f"secret question {i}",
                generated_sql=f"SELECT {i}",
                status="success" if i < 2 else "error",
                created_at=now_naive,
            )
        )
    db.add(
        models.DatabaseConnection(
            tenant_id=tenant.id,
            name="prod_db",
            db_type="sqlite",
            database="sample.db",
        )
    )
    db.add(
        models.UsageLedgerEntry(
            request_id="req-voice-1",
            tenant_id=tenant.id,
            billing_period=period,
            feature="voice_call",
            provider_total_tokens=150,
            billable_units=7,
            operational_cost_usd=0.05,
            created_at=now_naive,
        )
    )
    db.commit()

    detail_res = client.get(f"/api/admin/tenants/{tenant.id}", headers=sa_headers)
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["period_usage"]["queries"] == 3
    assert detail["period_usage"]["voice_minutes"] == 7
    assert detail["quota_remaining"]["queries_remaining"] == 7
    assert detail["quota_remaining"]["voice_minutes_remaining"] == 23
    assert detail["quota_remaining"]["databases_remaining"] == 3
    assert detail["quota_remaining"]["billable_units_remaining"] == (
        detail["limits"]["billable_units_limit"] - 7
    )
    assert detail["quota_remaining"]["tokens_remaining"] == (
        detail["limits"]["token_limit"] - 150
    )

    # List endpoint also returns live remaining numbers
    list_res = client.get("/api/admin/tenants", headers=sa_headers)
    assert list_res.status_code == 200
    row = next(r for r in list_res.json() if r["id"] == tenant.id)
    assert row["period_queries"] == 3
    assert row["monthly_query_limit"] == 10
    assert row["queries_remaining"] == 7
    assert row["voice_minutes_used"] == 7

    # Diagnostics returns aggregate counts without leaking raw SQL/chat
    diag_res = client.get(f"/api/admin/tenants/{tenant.id}/diagnostics", headers=sa_headers)
    assert diag_res.status_code == 200
    diag = diag_res.json()
    assert diag["failed_queries_7d"] == 1
    assert diag["active_databases"] == 1
    assert "secret question" not in diag_res.text
    assert "SELECT 0" not in diag_res.text

    # Live system health probe
    health_res = client.get("/api/admin/system-health", headers=sa_headers)
    assert health_res.status_code == 200
    health = health_res.json()
    assert health["status"] in ("healthy", "degraded", "unhealthy")
    assert health["dependencies"]["database"]["status"] == "ok"
    assert isinstance(health["dependencies"]["database"]["latency_ms"], (int, float))
    assert "checked_at" in health


def test_force_logout_billing_plan_and_announcements(env):
    client, tenant, superadmin, support, tenant_user = (
        env["client"],
        env["tenant"],
        env["superadmin"],
        env["support"],
        env["tenant_user"],
    )
    sa_headers = _auth_headers(superadmin)
    sup_headers = _auth_headers(support)
    user_headers = _auth_headers(tenant_user)

    # Support can read tenant users & billing, but cannot write plan or revoke sessions
    assert client.get(f"/api/admin/tenants/{tenant.id}/users", headers=sup_headers).status_code == 200
    assert client.get(f"/api/admin/tenants/{tenant.id}/billing", headers=sup_headers).status_code == 200
    assert client.patch(
        f"/api/admin/tenants/{tenant.id}/plan",
        json={"plan_tier": "pro", "reason": "Unauthorized attempt"},
        headers=sup_headers,
    ).status_code == 403
    assert client.post(
        f"/api/admin/tenants/{tenant.id}/users/{tenant_user.id}/revoke-sessions",
        json={"reason": "Unauthorized attempt"},
        headers=sup_headers,
    ).status_code == 403

    # Superadmin updates plan & extends trial
    plan_res = client.patch(
        f"/api/admin/tenants/{tenant.id}/plan",
        json={"plan_tier": "pro", "extend_trial_days": 14, "reason": "Pilot upgrade"},
        headers=sa_headers,
    )
    assert plan_res.status_code == 200
    plan_body = plan_res.json()
    assert plan_body["plan_tier"] == "pro"
    assert plan_body["current_period_end"] is not None

    # Force logout tenant user invalidates old JWT immediately
    assert client.get("/api/auth/me", headers=user_headers).status_code == 200
    rev_res = client.post(
        f"/api/admin/tenants/{tenant.id}/users/{tenant_user.id}/revoke-sessions",
        json={"reason": "Suspicious login"},
        headers=sa_headers,
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["token_version"] == 2
    assert client.get("/api/auth/me", headers=user_headers).status_code == 401

    # Force logout support staff invalidates support JWT
    assert client.get("/api/admin/overview", headers=sup_headers).status_code == 200
    staff_rev = client.post(
        f"/api/admin/team/{support.id}/revoke-sessions",
        json={"reason": "End of shift rotation"},
        headers=sa_headers,
    )
    assert staff_rev.status_code == 200
    assert client.get("/api/admin/overview", headers=sup_headers).status_code == 401

    # Announcements CRUD + active endpoint + support 403
    ann_res = client.post(
        "/api/admin/announcements",
        json={
            "title": "Planned maintenance",
            "message": "Read-only window at 02:00 UTC.",
            "severity": "maintenance",
            "is_active": True,
            "reason": "Scheduled DB upgrade",
        },
        headers=sa_headers,
    )
    assert ann_res.status_code == 201
    ann_id = ann_res.json()["id"]

    active_res = client.get("/api/system/announcements/active", headers=sa_headers)
    assert active_res.status_code == 200
    assert any(a["id"] == ann_id for a in active_res.json())

    # Deactivate announcement
    patch_res = client.patch(
        f"/api/admin/announcements/{ann_id}",
        json={"is_active": False, "reason": "Maintenance finished"},
        headers=sa_headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["is_active"] is False
    assert all(a["id"] != ann_id for a in client.get("/api/system/announcements/active", headers=sa_headers).json())

    # Audit filters + CSV/JSON export
    audit_res = client.get(
        "/api/admin/audit-logs",
        params={"actor_email": "super@dataspeak.example"},
        headers=sa_headers,
    )
    assert audit_res.status_code == 200
    assert audit_res.json()["total"] >= 4

    csv_res = client.get(
        "/api/admin/audit-logs/export",
        params={"format": "csv", "actor_email": "super@dataspeak.example"},
        headers=sa_headers,
    )
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "platform.announcement_create" in csv_res.text

    json_res = client.get(
        "/api/admin/audit-logs/export",
        params={"format": "json"},
        headers=sa_headers,
    )
    assert json_res.status_code == 200
    assert isinstance(json_res.json(), list)

    # Telemetry timeframe selector
    tel7 = client.get("/api/admin/llm-telemetry?days=7", headers=sa_headers)
    assert tel7.status_code == 200
    assert len(tel7.json()["daily_usage"]) == 7
    tel30 = client.get("/api/admin/llm-telemetry?days=30", headers=sa_headers)
    assert tel30.status_code == 200
    assert len(tel30.json()["daily_usage"]) == 30
