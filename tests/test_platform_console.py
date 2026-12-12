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
    # Later phases add revisions on top; 028 must stay on the single linear chain.
    assert len(heads) == 1, f"Expected a single Alembic head, got {heads}"
    assert "028_platform_roles_and_team" in {rev.revision for rev in script.walk_revisions("base", heads[0])}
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

    # Upgrade to 028 and verify column, index, and backfill
    command.upgrade(cfg, "028_platform_roles_and_team")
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

    # Downgrade to 027 and verify index + column removed
    command.downgrade(cfg, "027_voice_sessions_and_escalations")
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


def test_signup_and_github_create_14_day_trial_subscription(isolated_app, isolated_db, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    monkeypatch.setattr("routers.users.send_otp_email", lambda *args, **kwargs: None)

    reg_res = isolated_app.post(
        "/api/auth/register",
        json={
            "email": "founder@trialco.com",
            "password": "StrongPassword123!",
            "full_name": "Trial Founder",
            "company_name": "TrialCo",
        },
    )
    assert reg_res.status_code == 200, reg_res.text
    reg_body = reg_res.json()
    tenant_id = reg_body["tenant_id"]
    assert tenant_id is not None

    reg_user = isolated_db.query(models.User).filter(models.User.email == "founder@trialco.com").first()
    assert reg_user is not None
    assert reg_user.platform_role is None
    assert reg_user.is_platform_admin is False

    sub = isolated_db.query(models.Subscription).filter(models.Subscription.tenant_id == tenant_id).first()
    assert sub is not None
    assert sub.status == "trialing"
    assert sub.plan_tier == "free"
    assert sub.plan_version == 1
    assert sub.currency == "usd"
    assert sub.unit_amount_minor == 0
    assert sub.current_period_end is not None
    end_utc = (
        sub.current_period_end.replace(tzinfo=timezone.utc)
        if sub.current_period_end.tzinfo is None
        else sub.current_period_end.astimezone(timezone.utc)
    )
    delta = end_utc - datetime.now(timezone.utc)
    assert timedelta(days=13, hours=23) <= delta <= timedelta(days=14, minutes=5)

    # Mocked first-time GitHub OAuth login creates a 14-day trialing subscription
    monkeypatch.setenv("GITHUB_CLIENT_ID", "test-gh-client-id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "test-gh-client-secret")

    def fake_post(url, *args, **kwargs):
        return SimpleNamespace(json=lambda: {"access_token": "gho_test_token"})

    def fake_get(url, *args, **kwargs):
        if url == "https://api.github.com/user":
            return SimpleNamespace(
                json=lambda: {
                    "name": "GitHub Founder",
                    "login": "ghfounder",
                    "email": "ghfounder@trialco.com",
                }
            )
        return SimpleNamespace(json=lambda: [])

    monkeypatch.setattr("routers.users.sync_requests.post", fake_post)
    monkeypatch.setattr("routers.users.sync_requests.get", fake_get)

    gh_res = isolated_app.post("/api/auth/github-login", json={"code": "mock-gh-code"})
    assert gh_res.status_code == 200, gh_res.text
    gh_user = isolated_db.query(models.User).filter(models.User.email == "ghfounder@trialco.com").first()
    assert gh_user is not None
    assert gh_user.tenant_id is not None
    assert gh_user.platform_role is None
    assert gh_user.is_platform_admin is False

    gh_sub = isolated_db.query(models.Subscription).filter(models.Subscription.tenant_id == gh_user.tenant_id).first()
    assert gh_sub is not None
    assert gh_sub.status == "trialing"
    assert gh_sub.plan_tier == "free"
    assert gh_sub.current_period_end is not None


def test_change_password_returns_fresh_token_valid_after_version_bump(isolated_app, isolated_db):
    import auth

    operator = models.User(
        email="support-op@dataspeak.ai",
        hashed_password=auth.get_password_hash("OldPassword123!"),
        full_name="Support Operator",
        role="Platform Support",
        is_platform_admin=False,
        platform_role="support",
        is_active=True,
        is_verified=True,
        tenant_id=None,
        token_version=1,
    )
    isolated_db.add(operator)
    isolated_db.commit()
    isolated_db.refresh(operator)

    old_token = auth.create_access_token(
        {"sub": operator.email, "tv": operator.token_version, "tenant_id": operator.tenant_id}
    )

    me_before = isolated_app.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"})
    assert me_before.status_code == 200

    chg_res = isolated_app.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {old_token}"},
        json={"current_password": "OldPassword123!", "new_password": "NewPassword456!"},
    )
    assert chg_res.status_code == 200, chg_res.text
    chg_body = chg_res.json()
    assert chg_body["message"] == "Password updated successfully"
    assert chg_body["token_type"] == "bearer"
    new_token = chg_body.get("access_token")
    assert new_token
    assert new_token != old_token

    me_new = isolated_app.get("/api/auth/me", headers={"Authorization": f"Bearer {new_token}"})
    assert me_new.status_code == 200

    me_old = isolated_app.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"})
    assert me_old.status_code == 401


def test_seed_superadmin_detaches_and_cleans_legacy_tenant(isolated_db_engine, monkeypatch):
    from sqlalchemy.orm import sessionmaker
    import auth
    import scripts.seed_admin as sa

    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=isolated_db_engine)
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("ENABLE_DEV_STARTUP_DDL", "false")
    monkeypatch.setattr(sa, "SessionLocal", TestSession)
    monkeypatch.setattr(sa, "engine", isolated_db_engine)

    custom_hash = auth.get_password_hash("CustomAdminSecret99!")
    with TestSession() as db:
        legacy = models.Tenant(name="DataSpeak Enterprise", plan="Starter")
        db.add(legacy)
        db.flush()
        legacy_id = legacy.id
        admin_user = models.User(
            email=sa.DEFAULT_ADMIN_EMAIL,
            full_name="Legacy Superadmin",
            hashed_password=custom_hash,
            role="Admin",
            is_platform_admin=True,
            is_active=True,
            is_verified=True,
            tenant_id=legacy_id,
        )
        db.add(admin_user)
        db.add(models.ChatbotConfig(tenant_id=legacy_id, widget_title="Legacy Bot"))
        db.add(models.TenantSettings(tenant_id=legacy_id, theme_mode="light"))
        db.commit()

    seeded_admin = sa.seed_superadmin()
    assert seeded_admin.hashed_password == custom_hash
    assert seeded_admin.tenant_id is None
    assert seeded_admin.platform_role == "superadmin"

    with TestSession() as db:
        assert db.query(models.Tenant).filter_by(name="DataSpeak Enterprise").first() is None
        sup = db.query(models.User).filter_by(email=sa.DEFAULT_SUPPORT_EMAIL).first()
        assert sup is not None
        assert sup.tenant_id is None
        assert sup.platform_role == "support"
        assert sup.is_platform_admin is False

        # Re-create non-empty "DataSpeak Enterprise" with a remaining customer user: must NOT be deleted
        busy_legacy = models.Tenant(name="DataSpeak Enterprise", plan="Starter")
        db.add(busy_legacy)
        db.flush()
        db.add(
            models.User(
                email="customer@legacy-ent.com",
                full_name="Customer User",
                hashed_password="hashed",
                role="Admin",
                is_platform_admin=False,
                is_active=True,
                is_verified=True,
                tenant_id=busy_legacy.id,
            )
        )
        db.commit()

    sa.seed_superadmin()
    with TestSession() as db:
        assert db.query(models.Tenant).filter_by(name="DataSpeak Enterprise").first() is not None


def _assert_no_forbidden_keys(payload):
    forbidden = {"messages", "sql", "query_text", "content", "api_key", "password", "secret"}
    if isinstance(payload, dict):
        for k, v in payload.items():
            assert k not in forbidden, f"Forbidden key {k!r} found in admin payload"
            _assert_no_forbidden_keys(v)
    elif isinstance(payload, list):
        for item in payload:
            _assert_no_forbidden_keys(item)


def test_platform_overview_7_cards_and_support_tenants_access(isolated_app, isolated_db):
    from datetime import datetime, timedelta, timezone
    import auth

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    # Seed 4 tenants
    t_paid = models.Tenant(name="Paid Corp", plan="Pro", status="active", created_at=now)
    t_trial_active = models.Tenant(name="Trial Active", plan="Starter", status="active", created_at=now)
    t_trial_expired = models.Tenant(name="Trial Expired", plan="Starter", status="active", created_at=now)
    t_suspended = models.Tenant(name="Suspended Corp", plan="Starter", status="suspended", created_at=now)
    isolated_db.add_all([t_paid, t_trial_active, t_trial_expired, t_suspended])
    isolated_db.flush()

    # Subscriptions
    isolated_db.add_all([
        models.Subscription(
            tenant_id=t_paid.id,
            plan_tier="pro",
            status="active",
            cancel_at_period_end=False,
            current_period_end=now + timedelta(days=60),
        ),
        models.Subscription(
            tenant_id=t_trial_active.id,
            plan_tier="starter",
            status="trialing",
            cancel_at_period_end=False,
            current_period_end=now + timedelta(days=10),
        ),
        models.Subscription(
            tenant_id=t_trial_expired.id,
            plan_tier="starter",
            status="trialing",
            cancel_at_period_end=False,
            current_period_end=now - timedelta(days=2),
        ),
        models.Subscription(
            tenant_id=t_suspended.id,
            plan_tier="starter",
            status="canceled",
            cancel_at_period_end=False,
            current_period_end=now - timedelta(days=5),
        ),
    ])

    # Tenant 1 capabilities: 1 DB, 1 enabled WidgetKey, 1 enabled VoiceConfig, 1 active ConnectorInstallation w/ failed latest sync
    db_conn = models.DatabaseConnection(tenant_id=t_paid.id, name="Primary PG", db_type="postgresql", status="connected")
    wk = models.WidgetKey(tenant_id=t_paid.id, public_key="pk_live_overview_test_1", name="Main Widget", enabled=True)
    isolated_db.add_all([db_conn, wk])
    isolated_db.flush()

    vc = models.VoiceConfig(tenant_id=t_paid.id, widget_key_id=wk.id, enabled=True)
    conn_inst = models.ConnectorInstallation(
        tenant_id=t_paid.id,
        provider="shopify",
        external_account_id="paid-shop.myshopify.com",
        status="active",
    )
    isolated_db.add_all([vc, conn_inst])
    isolated_db.flush()

    isolated_db.add(
        models.ConnectorSyncRun(
            installation_id=conn_inst.id,
            tenant_id=t_paid.id,
            sync_type="incremental",
            status="failed",
            records_synced=0,
        )
    )

    # Tenant 1 quota override at >=90% usage (9 / 10 queries this month)
    isolated_db.add(
        models.TenantQuotaOverride(
            tenant_id=t_paid.id,
            monthly_query_limit=10,
            reason="Test near-quota limit",
        )
    )
    for _ in range(9):
        isolated_db.add(models.QueryLog(tenant_id=t_paid.id, created_at=now))

    # Support user (tenant_id=None, is_platform_admin=False)
    support = models.User(
        email="support-overview@dataspeak.ai",
        hashed_password="hashed_pw",
        full_name="Platform Support",
        role="Platform Support",
        is_platform_admin=False,
        platform_role="support",
        is_active=True,
        is_verified=True,
        tenant_id=None,
    )
    isolated_db.add(support)
    isolated_db.commit()
    isolated_db.refresh(support)

    tok = auth.create_access_token({"sub": support.email, "tv": support.token_version, "tenant_id": support.tenant_id})
    sup_hdrs = {"Authorization": f"Bearer {tok}"}

    overview_resp = isolated_app.get("/api/admin/overview", headers=sup_hdrs)
    assert overview_resp.status_code == 200, overview_resp.text
    overview = overview_resp.json()

    assert overview["tenants"] == {"total": 4, "active": 1, "trialing": 2, "suspended": 1}
    assert overview["capabilities"] == {
        "total_enabled": 4,
        "databases": 1,
        "widgets": 1,
        "voice_configs": 1,
        "connectors": 1,
    }
    assert overview["new_this_month"]["count"] == 4
    assert overview["billing_attention_30d"]["count"] == 2
    assert overview["near_quota_limit"]["count"] == 1
    assert overview["operational_alerts"]["failed_connector_syncs"] == 1
    assert overview["suspended_or_cancelled"] == {"total": 1, "suspended": 1, "cancelled": 1}
    _assert_no_forbidden_keys(overview)

    tenants_resp = isolated_app.get("/api/admin/tenants", headers=sup_hdrs)
    assert tenants_resp.status_code == 200, tenants_resp.text
    tenants_list = tenants_resp.json()
    assert len(tenants_list) == 4
    _assert_no_forbidden_keys(tenants_list)

    by_id = {t["id"]: t for t in tenants_list}
    assert by_id[t_paid.id]["subscription_status"] == "active"
    assert by_id[t_paid.id]["cancel_at_period_end"] is False
    assert by_id[t_paid.id]["current_period_end"] is not None
    assert by_id[t_paid.id]["widgets_count"] == 1
    assert by_id[t_paid.id]["voice_enabled"] is True
    assert by_id[t_paid.id]["connectors_count"] == 1
    assert by_id[t_paid.id]["billing_attention_30d"] is False

    assert by_id[t_trial_active.id]["subscription_status"] == "trialing"
    assert by_id[t_trial_active.id]["billing_attention_30d"] is True

    assert by_id[t_trial_expired.id]["subscription_status"] == "trialing"
    assert by_id[t_trial_expired.id]["billing_attention_30d"] is True

    assert by_id[t_suspended.id]["subscription_status"] == "canceled"
    assert by_id[t_suspended.id]["billing_attention_30d"] is False


def test_platform_team_crud_guards_and_audit(isolated_app, isolated_db, monkeypatch):
    import auth

    sent_emails = []
    monkeypatch.setattr(
        "services.email_service.send_email",
        lambda **kwargs: sent_emails.append(kwargs) or True,
    )

    # Deactivate any startup-seeded superadmins so `superadmin` is genuinely the sole active superadmin
    seeded_superadmins = (
        isolated_db.query(models.User)
        .filter(models.User.platform_role == "superadmin")
        .all()
    )
    for sa in seeded_superadmins:
        sa.is_active = False
    isolated_db.commit()

    # Seed one customer tenant + customer admin, one superadmin, and one support user
    t1 = models.Tenant(name="Team Test Tenant", plan="Starter", status="active")
    isolated_db.add(t1)
    isolated_db.flush()

    superadmin = models.User(
        email="team-sa@dataspeak.ai",
        hashed_password=auth.get_password_hash("InitialPass123!"),
        full_name="Lead Superadmin",
        role="Platform Superadmin",
        is_platform_admin=True,
        platform_role="superadmin",
        is_active=True,
        is_verified=True,
        tenant_id=None,
    )
    support = models.User(
        email="team-sup@dataspeak.ai",
        hashed_password=auth.get_password_hash("InitialPass123!"),
        full_name="Existing Support",
        role="Platform Support",
        is_platform_admin=False,
        platform_role="support",
        is_active=True,
        is_verified=True,
        tenant_id=None,
    )
    customer = models.User(
        email="cust-user@acme.com",
        hashed_password=auth.get_password_hash("InitialPass123!"),
        full_name="Customer User",
        role="Admin",
        is_platform_admin=False,
        platform_role=None,
        is_active=True,
        is_verified=True,
        tenant_id=t1.id,
    )
    isolated_db.add_all([superadmin, support, customer])
    isolated_db.commit()
    isolated_db.refresh(superadmin)
    isolated_db.refresh(support)
    isolated_db.refresh(customer)

    def _headers(u):
        tok = auth.create_access_token({"sub": u.email, "tv": u.token_version, "tenant_id": u.tenant_id})
        return {"Authorization": f"Bearer {tok}"}

    sa_hdrs = _headers(superadmin)
    sup_hdrs = _headers(support)
    cust_hdrs = _headers(customer)

    # Support can GET /api/admin/team (200) — customer is excluded
    list_resp = isolated_app.get("/api/admin/team", headers=sup_hdrs)
    assert list_resp.status_code == 200, list_resp.text
    emails = {m["email"] for m in list_resp.json()}
    assert {"team-sa@dataspeak.ai", "team-sup@dataspeak.ai"}.issubset(emails)
    assert "cust-user@acme.com" not in emails

    # Customer gets 403 on GET /api/admin/team
    assert isolated_app.get("/api/admin/team", headers=cust_hdrs).status_code == 403

    # Support gets 403 on all /api/admin/team write routes
    assert isolated_app.post(
        "/api/admin/team",
        headers=sup_hdrs,
        json={"email": "blocked@dataspeak.ai", "full_name": "Blocked", "platform_role": "support", "reason": "Try create"},
    ).status_code == 403
    assert isolated_app.patch(
        f"/api/admin/team/{support.id}",
        headers=sup_hdrs,
        json={"full_name": "Nope", "reason": "Try patch"},
    ).status_code == 403
    assert isolated_app.post(
        f"/api/admin/team/{support.id}/reset-password",
        headers=sup_hdrs,
        json={"reason": "Try reset"},
    ).status_code == 403

    # Superadmin creates a new Support member (201)
    create_resp = isolated_app.post(
        "/api/admin/team",
        headers=sa_hdrs,
        json={
            "email": "new-support@dataspeak.ai",
            "full_name": "New Support Agent",
            "platform_role": "support",
            "reason": "Onboard L2 support engineer",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    created_payload = create_resp.json()
    new_member = created_payload["member"]
    temp_pw = created_payload["temporary_password"]
    assert temp_pw and len(temp_pw) >= 8
    assert new_member["email"] == "new-support@dataspeak.ai"
    assert new_member["platform_role"] == "support"
    assert new_member["is_active"] is True

    created_user = isolated_db.query(models.User).filter(models.User.id == new_member["id"]).first()
    assert created_user is not None
    assert created_user.tenant_id is None
    assert created_user.is_platform_admin is False
    assert created_user.is_verified is True
    assert auth.verify_password(temp_pw, created_user.hashed_password)

    assert len(sent_emails) == 1
    assert sent_emails[0]["to"] == "new-support@dataspeak.ai"
    assert temp_pw not in sent_emails[0]["text_body"]
    if sent_emails[0].get("html_body"):
        assert temp_pw not in sent_emails[0]["html_body"]

    create_audit = (
        isolated_db.query(models.PlatformAuditLog)
        .filter(
            models.PlatformAuditLog.action == "team.member_created",
            models.PlatformAuditLog.target_resource == f"user:{created_user.id}",
        )
        .first()
    )
    assert create_audit is not None
    assert create_audit.target_tenant_id is None

    # Duplicate email returns 400
    dup_resp = isolated_app.post(
        "/api/admin/team",
        headers=sa_hdrs,
        json={
            "email": "new-support@dataspeak.ai",
            "full_name": "Duplicate",
            "platform_role": "support",
            "reason": "Duplicate email check",
        },
    )
    assert dup_resp.status_code == 400

    # Mutating a customer user ID returns 404
    assert isolated_app.patch(
        f"/api/admin/team/{customer.id}",
        headers=sa_hdrs,
        json={"platform_role": "support", "reason": "Cross boundary test"},
    ).status_code == 404
    assert isolated_app.post(
        f"/api/admin/team/{customer.id}/reset-password",
        headers=sa_hdrs,
        json={"reason": "Cross boundary reset test"},
    ).status_code == 404

    # Self-deactivation returns 400
    assert isolated_app.patch(
        f"/api/admin/team/{superadmin.id}",
        headers=sa_hdrs,
        json={"is_active": False, "reason": "Self deactivate"},
    ).status_code == 400

    # Demoting the last active superadmin returns 400
    assert isolated_app.patch(
        f"/api/admin/team/{superadmin.id}",
        headers=sa_hdrs,
        json={"platform_role": "support", "reason": "Demote last superadmin"},
    ).status_code == 400

    # Promote Support -> Superadmin: bumps token_version (old JWT -> 401) and sets is_platform_admin=True
    old_sup_hdrs = _headers(support)
    old_tv = support.token_version
    promo_resp = isolated_app.patch(
        f"/api/admin/team/{support.id}",
        headers=sa_hdrs,
        json={"platform_role": "superadmin", "reason": "Promote support to superadmin"},
    )
    assert promo_resp.status_code == 200, promo_resp.text
    assert promo_resp.json()["platform_role"] == "superadmin"

    isolated_db.expire_all()
    promoted = isolated_db.query(models.User).filter(models.User.id == support.id).first()
    assert promoted.is_platform_admin is True
    assert promoted.token_version == old_tv + 1
    assert isolated_app.get("/api/admin/team", headers=old_sup_hdrs).status_code == 401

    role_audit = (
        isolated_db.query(models.PlatformAuditLog)
        .filter(
            models.PlatformAuditLog.action == "team.role_updated",
            models.PlatformAuditLog.target_resource == f"user:{support.id}",
        )
        .first()
    )
    assert role_audit is not None

    # Deactivate and reactivate the second superadmin (now allowed because lead superadmin remains active)
    deact_resp = isolated_app.patch(
        f"/api/admin/team/{support.id}",
        headers=sa_hdrs,
        json={"is_active": False, "reason": "Temporary leave"},
    )
    assert deact_resp.status_code == 200, deact_resp.text
    assert deact_resp.json()["is_active"] is False
    assert (
        isolated_db.query(models.PlatformAuditLog)
        .filter(
            models.PlatformAuditLog.action == "team.deactivated",
            models.PlatformAuditLog.target_resource == f"user:{support.id}",
        )
        .first()
    ) is not None

    # Now lead superadmin is again the last active superadmin -> cannot deactivate or demote
    assert isolated_app.patch(
        f"/api/admin/team/{superadmin.id}",
        headers=sa_hdrs,
        json={"platform_role": "support", "reason": "Still last active superadmin"},
    ).status_code == 400

    react_resp = isolated_app.patch(
        f"/api/admin/team/{support.id}",
        headers=sa_hdrs,
        json={"is_active": True, "reason": "Return from leave"},
    )
    assert react_resp.status_code == 200, react_resp.text
    assert react_resp.json()["is_active"] is True
    assert (
        isolated_db.query(models.PlatformAuditLog)
        .filter(
            models.PlatformAuditLog.action == "team.reactivated",
            models.PlatformAuditLog.target_resource == f"user:{support.id}",
        )
        .first()
    ) is not None

    # Reset password returns new temporary_password, bumps token_version, and logs team.password_reset
    isolated_db.expire_all()
    pre_reset_tv = isolated_db.query(models.User).filter(models.User.id == created_user.id).first().token_version
    new_sup_hdrs = _headers(created_user)
    reset_resp = isolated_app.post(
        f"/api/admin/team/{created_user.id}/reset-password",
        headers=sa_hdrs,
        json={"reason": "Lost credentials"},
    )
    assert reset_resp.status_code == 200, reset_resp.text
    new_temp_pw = reset_resp.json()["temporary_password"]
    assert new_temp_pw and new_temp_pw != temp_pw

    isolated_db.expire_all()
    reset_user = isolated_db.query(models.User).filter(models.User.id == created_user.id).first()
    assert reset_user.token_version == pre_reset_tv + 1
    assert auth.verify_password(new_temp_pw, reset_user.hashed_password)
    assert isolated_app.get("/api/admin/team", headers=new_sup_hdrs).status_code == 401

    reset_audit = (
        isolated_db.query(models.PlatformAuditLog)
        .filter(
            models.PlatformAuditLog.action == "team.password_reset",
            models.PlatformAuditLog.target_resource == f"user:{created_user.id}",
        )
        .first()
    )
    assert reset_audit is not None


def test_scim_create_collides_with_platform_staff_email_409(isolated_db):
    import pytest
    from fastapi import HTTPException
    from services import scim_service

    t1 = models.Tenant(name="SCIM Org", plan="Starter", status="active")
    isolated_db.add(t1)
    isolated_db.commit()
    isolated_db.refresh(t1)

    staff = models.User(
        email="staff@dataspeak.ai",
        hashed_password="hashed_pw",
        full_name="Platform Staff",
        role="Platform Support",
        is_platform_admin=False,
        platform_role="support",
        is_active=True,
        is_verified=True,
        tenant_id=None,
    )
    isolated_db.add(staff)
    isolated_db.commit()

    payload = schemas.ScimUserPayload(
        userName="staff@dataspeak.ai",
        emails=[schemas.ScimEmail(value="staff@dataspeak.ai", primary=True)],
    )
    with pytest.raises(HTTPException) as exc:
        scim_service.create_or_update_scim_user(isolated_db, t1.id, payload)
    assert exc.value.status_code == 409


def test_require_rag_reader_and_support_resource_health(isolated_app, isolated_db):
    import pytest
    from fastapi import HTTPException
    import auth
    import dependencies

    support = models.User(
        email="support-health@dataspeak.ai",
        hashed_password="hashed_pw",
        full_name="Support Health",
        role="Platform Support",
        is_platform_admin=False,
        platform_role="support",
        is_active=True,
        is_verified=True,
        tenant_id=None,
    )
    superadmin = models.User(
        email="sa-health@dataspeak.ai",
        hashed_password="hashed_pw",
        full_name="SA Health",
        role="Platform Superadmin",
        is_platform_admin=True,
        platform_role="superadmin",
        is_active=True,
        is_verified=True,
        tenant_id=None,
    )
    isolated_db.add_all([support, superadmin])
    isolated_db.commit()
    isolated_db.refresh(support)
    isolated_db.refresh(superadmin)

    for actor in (support, superadmin):
        with pytest.raises(HTTPException) as exc:
            dependencies.require_rag_reader(actor)
        assert exc.value.status_code == 403
        assert exc.value.detail["code"] == "PLATFORM_STAFF_NO_WORKSPACE"

    sup_tok = auth.create_access_token({"sub": support.email, "tv": support.token_version, "tenant_id": None})
    resp = isolated_app.get(
        "/api/system/resource-health",
        headers={"Authorization": f"Bearer {sup_tok}"},
    )
    assert resp.status_code == 200, resp.text


def test_overview_excludes_suspended_from_near_quota_and_includes_unpaid_billing_attention(isolated_db):
    from datetime import datetime, timezone
    from services import platform_admin_service
    from services.usage_ledger_service import current_billing_period

    t_unpaid = models.Tenant(name="Unpaid Active", plan="Starter", status="active")
    t_susp = models.Tenant(name="Suspended Near Quota", plan="Starter", status="suspended")
    isolated_db.add_all([t_unpaid, t_susp])
    isolated_db.commit()
    isolated_db.refresh(t_unpaid)
    isolated_db.refresh(t_susp)

    sub_unpaid = models.Subscription(
        tenant_id=t_unpaid.id,
        plan_tier="pro",
        plan_version="v1",
        status="unpaid",
    )
    override_susp = models.TenantQuotaOverride(
        tenant_id=t_susp.id,
        monthly_query_limit=10,
        reason="Test quota",
    )
    isolated_db.add_all([sub_unpaid, override_susp])
    isolated_db.commit()

    # Push suspended tenant to 100% query usage in current billing period
    period = current_billing_period()
    month_dt = datetime.strptime(period + "-01", "%Y-%m-%d").replace(tzinfo=timezone.utc)
    for idx in range(10):
        isolated_db.add(
            models.QueryLog(
                tenant_id=t_susp.id,
                natural_query=f"q{idx}",
                created_at=month_dt,
            )
        )
    isolated_db.commit()

    assert platform_admin_service.is_billing_attention_30d("active", sub_unpaid, datetime.now(timezone.utc)) is True
    overview = platform_admin_service.platform_overview(isolated_db)
    assert overview["billing_attention_30d"]["count"] == 1
    assert overview["near_quota_limit"]["count"] == 0







