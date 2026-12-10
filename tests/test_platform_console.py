"""
tests/test_platform_console.py
------------------------------
Platform Superadmin & Support Console tests (Task 1: Migration 028, User.platform_role,
and Platform schemas). All tests run $0 and 100% offline.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import get_args

import pytest
from pydantic import ValidationError
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

import models
import schemas


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_migration_028_roundtrip_and_user_response_fallback(tmp_path):
    db_file = tmp_path / "alembic_028.db"
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file}")

    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert heads == ["028_platform_roles_and_team"], f"Expected single head 028_platform_roles_and_team, got {heads}"
    assert script.get_revision("028_platform_roles_and_team") is not None

    # Upgrade to 027 first and seed a legacy platform admin row and a regular user row
    command.upgrade(cfg, "027_voice_sessions_and_escalations")
    engine = sa.create_engine(f"sqlite:///{db_file}")
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "INSERT INTO users (email, hashed_password, full_name, role, is_platform_admin, "
                "llm_key_mode, token_version, is_active, is_verified, tenant_id) "
                "VALUES (:email, :pw, :name, :role, :is_admin, :mode, 1, :active, :verified, NULL)"
            ),
            [
                {
                    "email": "legacy-admin@dataspeak.ai",
                    "pw": "hashed",
                    "name": "Legacy Admin",
                    "role": "Admin",
                    "is_admin": True,
                    "mode": "inherit",
                    "active": True,
                    "verified": True,
                },
                {
                    "email": "customer@acme.com",
                    "pw": "hashed",
                    "name": "Customer User",
                    "role": "Admin",
                    "is_admin": False,
                    "mode": "inherit",
                    "active": True,
                    "verified": True,
                },
            ],
        )

    # Upgrade to head (028) and verify column, index, and backfill
    command.upgrade(cfg, "head")
    insp = sa.inspect(engine)
    cols = {c["name"]: c for c in insp.get_columns("users")}
    assert "platform_role" in cols
    assert cols["platform_role"]["nullable"] is True
    indexes = {idx["name"] for idx in insp.get_indexes("users")}
    assert "ix_users_platform_role" in indexes

    with engine.connect() as conn:
        rows = {
            row[0]: row[1]
            for row in conn.execute(sa.text("SELECT email, platform_role FROM users")).fetchall()
        }
    assert rows["legacy-admin@dataspeak.ai"] == "superadmin"
    assert rows["customer@acme.com"] is None

    # Downgrade -1 and verify index + column removed
    command.downgrade(cfg, "-1")
    insp_down = sa.inspect(engine)
    cols_down = {c["name"] for c in insp_down.get_columns("users")}
    indexes_down = {idx["name"] for idx in insp_down.get_indexes("users")}
    assert "platform_role" not in cols_down
    assert "ix_users_platform_role" not in indexes_down

    # Re-upgrade to head and verify idempotent backfill
    command.upgrade(cfg, "head")
    insp_up = sa.inspect(engine)
    cols_up = {c["name"] for c in insp_up.get_columns("users")}
    indexes_up = {idx["name"] for idx in insp_up.get_indexes("users")}
    assert "platform_role" in cols_up
    assert "ix_users_platform_role" in indexes_up

    with engine.connect() as conn:
        rows_up = {
            row[0]: row[1]
            for row in conn.execute(sa.text("SELECT email, platform_role FROM users")).fetchall()
        }
    assert rows_up["legacy-admin@dataspeak.ai"] == "superadmin"
    assert rows_up["customer@acme.com"] is None
    engine.dispose()

    # ORM column & UserResponse legacy fallback check
    assert hasattr(models.User, "platform_role")

    legacy_resp = schemas.UserResponse.model_validate(
        SimpleNamespace(
            id=1,
            email="legacy-admin@dataspeak.ai",
            full_name="Legacy Admin",
            avatar_url=None,
            phone=None,
            role="Admin",
            is_platform_admin=True,
            platform_role=None,
            token_version=1,
            is_active=True,
            is_verified=True,
            tenant_id=None,
            scim_external_id=None,
        )
    )
    assert legacy_resp.platform_role == "superadmin"

    support_resp = schemas.UserResponse.model_validate(
        SimpleNamespace(
            id=2,
            email="support@dataspeak.ai",
            full_name="Support Agent",
            avatar_url=None,
            phone=None,
            role="Platform Support",
            is_platform_admin=False,
            platform_role="support",
            token_version=1,
            is_active=True,
            is_verified=True,
            tenant_id=None,
            scim_external_id=None,
        )
    )
    assert support_resp.platform_role == "support"

    customer_resp = schemas.UserResponse.model_validate(
        SimpleNamespace(
            id=3,
            email="customer@acme.com",
            full_name="Customer",
            avatar_url=None,
            phone=None,
            role="Admin",
            is_platform_admin=False,
            platform_role=None,
            token_version=1,
            is_active=True,
            is_verified=True,
            tenant_id=10,
            scim_external_id=None,
        )
    )
    assert customer_resp.platform_role is None


def test_platform_schemas_and_team_contracts():
    actions = set(get_args(schemas.PlatformAdminAction))
    assert {
        "tenant.suspend",
        "tenant.reactivate",
        "tenant.quota_override",
        "tenant.revoke_keys",
        "tenant.rebuild_index",
        "team.member_created",
        "team.role_updated",
        "team.deactivated",
        "team.reactivated",
        "team.password_reset",
    }.issubset(actions)

    overview = schemas.PlatformOverviewResponse(
        tenants=schemas.PlatformOverviewTenants(total=10, active=6, trialing=3, suspended=1),
        capabilities=schemas.PlatformOverviewCapabilities(
            total_enabled=14, databases=5, widgets=4, voice_configs=2, connectors=3
        ),
        new_this_month=schemas.PlatformOverviewCountCard(count=2),
        billing_attention_30d=schemas.PlatformOverviewCountCard(count=3),
        near_quota_limit=schemas.PlatformOverviewCountCard(count=1),
        operational_alerts=schemas.PlatformOverviewOperationalAlerts(
            total=2, llm_keys_in_cooldown=1, failed_connector_syncs=1
        ),
        suspended_or_cancelled=schemas.PlatformOverviewSuspendedOrCancelled(
            total=2, suspended=1, cancelled=1
        ),
    )
    assert overview.capabilities.total_enabled == 14
    assert overview.operational_alerts.total == 2

    member = schemas.PlatformTeamMemberOut.model_validate(
        SimpleNamespace(
            id=42,
            email="legacy-op@dataspeak.ai",
            full_name="Legacy Operator",
            is_platform_admin=True,
            platform_role=None,
            is_active=True,
            created_at=None,
        )
    )
    assert member.platform_role == "superadmin"

    create_req = schemas.PlatformTeamCreateRequest(
        email="support@dataspeak.ai",
        full_name=" Support Agent ",
        platform_role="support",
        reason="  New support hire  ",
    )
    assert create_req.full_name == "Support Agent"
    assert create_req.reason == "New support hire"

    with pytest.raises(ValidationError):
        schemas.PlatformTeamCreateRequest(
            email="bad@dataspeak.ai",
            full_name="Bad",
            platform_role="support",
            password="short",
            reason="Valid reason",
        )

    with pytest.raises(ValidationError):
        schemas.PlatformTeamUpdateRequest(platform_role="superadmin", reason="  ")

    with pytest.raises(ValidationError):
        schemas.PlatformTeamResetPasswordRequest(password="1234567", reason="Valid reason")

    reset_resp = schemas.PlatformTeamResetPasswordResponse(temporary_password="TempPassword123")
    assert reset_resp.temporary_password == "TempPassword123"


def test_platform_role_rbac_and_workspace_isolation(isolated_app, isolated_db):
    from datetime import timedelta
    from unittest.mock import patch
    from fastapi import HTTPException
    import auth
    from services import oidc_service

    # 1. Seed tenant and actors: superadmin, support (no tenant), and customer Admin
    t1 = models.Tenant(name="Acme Corp", plan="Starter", status="active")
    isolated_db.add(t1)
    isolated_db.commit()
    isolated_db.refresh(t1)

    superadmin = models.User(
        email="superadmin@dataspeak.ai",
        hashed_password="hashed_pw",
        full_name="Platform Superadmin",
        role="Admin",
        is_platform_admin=True,
        platform_role="superadmin",
        is_active=True,
        is_verified=True,
        tenant_id=None,
    )
    support = models.User(
        email="support@dataspeak.ai",
        hashed_password="hashed_pw",
        full_name="Platform Support",
        role="Platform Support",
        is_platform_admin=False,
        platform_role="support",
        is_active=True,
        is_verified=True,
        tenant_id=None,
    )
    customer_admin = models.User(
        email="admin@acme.com",
        hashed_password="hashed_pw",
        full_name="Acme Admin",
        role="Admin",
        is_platform_admin=False,
        platform_role=None,
        is_active=True,
        is_verified=True,
        tenant_id=t1.id,
    )
    isolated_db.add_all([superadmin, support, customer_admin])
    isolated_db.commit()
    isolated_db.refresh(superadmin)
    isolated_db.refresh(support)
    isolated_db.refresh(customer_admin)

    def _headers(u):
        tok = auth.create_access_token({"sub": u.email, "tv": u.token_version, "tenant_id": u.tenant_id})
        return {"Authorization": f"Bearer {tok}"}

    sa_hdrs = _headers(superadmin)
    sup_hdrs = _headers(support)
    cust_hdrs = _headers(customer_admin)

    # 2. Support gets 200 on platform read routes & rebuild-index
    for path in (
        "/api/admin/stats",
        "/api/admin/system-health",
        "/api/system/llm-metrics",
        "/api/admin/llm-telemetry",
        "/api/admin/audit-logs",
        f"/api/admin/tenants/{t1.id}",
    ):
        resp = isolated_app.get(path, headers=sup_hdrs)
        assert resp.status_code == 200, f"support GET {path} returned {resp.status_code}: {resp.text}"

    resp = isolated_app.post(
        f"/api/admin/tenants/{t1.id}/rebuild-index",
        json={"reason": "Customer ticket #101"},
        headers=sup_hdrs,
    )
    assert resp.status_code == 200, f"support rebuild-index returned {resp.status_code}: {resp.text}"

    # 3. Support gets 403 on destructive/billing-impacting superadmin write routes
    assert isolated_app.post(
        f"/api/admin/tenants/{t1.id}/suspend",
        json={"reason": "Test suspend"},
        headers=sup_hdrs,
    ).status_code == 403
    assert isolated_app.post(
        f"/api/admin/tenants/{t1.id}/reactivate",
        json={"reason": "Test reactivate"},
        headers=sup_hdrs,
    ).status_code == 403
    assert isolated_app.put(
        f"/api/admin/tenants/{t1.id}/quota-override",
        json={"monthly_query_limit": 500, "reason": "Test quota"},
        headers=sup_hdrs,
    ).status_code == 403
    assert isolated_app.post(
        f"/api/admin/tenants/{t1.id}/revoke-keys",
        json={"reason": "Test revoke"},
        headers=sup_hdrs,
    ).status_code == 403

    # Customer admin gets 403 on platform routes
    assert isolated_app.get("/api/admin/stats", headers=cust_hdrs).status_code == 403
    assert isolated_app.get("/api/admin/audit-logs", headers=cust_hdrs).status_code == 403

    # 4. Workspace isolation: pure platform staff (tenant_id=None) get 403 PLATFORM_STAFF_NO_WORKSPACE
    #    on customer workspace routes, while /api/auth/me returns 200.
    for hdrs, label in ((sa_hdrs, "superadmin"), (sup_hdrs, "support")):
        me_resp = isolated_app.get("/api/auth/me", headers=hdrs)
        assert me_resp.status_code == 200, f"{label} /api/auth/me failed: {me_resp.text}"

        for method, path, kwargs in (
            ("get", "/api/databases", {}),
            ("get", "/api/tenant/current", {}),
            ("post", "/api/chat", {"json": {"message": "hello"}}),
            ("get", "/api/documents", {}),
        ):
            r = getattr(isolated_app, method)(path, headers=hdrs, **kwargs)
            assert r.status_code == 403, f"{label} {method.upper()} {path} expected 403, got {r.status_code}: {r.text}"
            body = r.json()
            detail = body.get("detail") if isinstance(body, dict) else body
            assert isinstance(detail, dict) and detail.get("code") == "PLATFORM_STAFF_NO_WORKSPACE", (
                f"{label} {method.upper()} {path} expected PLATFORM_STAFF_NO_WORKSPACE, got {body}"
            )

    # 5. OIDC callback matching support or superadmin email raises 403 without clearing platform_role
    provider = models.TenantIdentityProvider(
        tenant_id=t1.id,
        name="Acme SSO",
        slug="acme-sso",
        provider_type="oidc",
        issuer_url="https://idp.acme.example.com",
        client_id="acme-client-1",
        is_enabled=True,
    )
    isolated_db.add(provider)
    isolated_db.commit()
    isolated_db.refresh(provider)

    for staff_user, expected_role in ((support, "support"), (superadmin, "superadmin")):
        state_jwt = auth.create_access_token(
            {
                "purpose": "oidc_state",
                "provider_id": provider.id,
                "tenant_id": t1.id,
                "nonce": "nonce-123",
                "redirect_uri": "http://localhost:5173/sso/callback",
            },
            expires_delta=timedelta(minutes=5),
        )
        id_tok = auth.jwt.encode(
            {
                "iss": provider.issuer_url,
                "aud": provider.client_id,
                "sub": f"sub-{staff_user.id}",
                "email": staff_user.email,
                "email_verified": True,
                "nonce": "nonce-123",
                "exp": 9999999999,
            },
            "hs256-test-secret",
            algorithm="HS256",
        )
        cb_payload = schemas.OIDCCallbackRequest(
            provider_id=provider.id,
            state=state_jwt,
            id_token=id_tok,
        )
        with patch("services.oidc_service._resolve_verification_key", return_value=("hs256-test-secret", "HS256")):
            with pytest.raises(HTTPException) as exc_info:
                oidc_service.process_callback(isolated_db, cb_payload)
            assert exc_info.value.status_code == 403

        isolated_db.refresh(staff_user)
        assert staff_user.platform_role == expected_role


