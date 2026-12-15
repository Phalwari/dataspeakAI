"""HP2-2 End-to-End Payment Gateway Integration & Subscription Lifecycle tests."""

from unittest.mock import MagicMock

import models
from auth import create_access_token, get_password_hash
from services import billing_service


def _seed_tenant_admin(db, suffix: str):
    tenant = models.Tenant(name=f"HP2 Billing Org {suffix}", plan="free", status="active")
    db.add(tenant)
    db.flush()
    user = models.User(
        email=f"admin-{suffix}@hp2billing.io",
        hashed_password=get_password_hash("StrongPass123!"),
        full_name="HP2 Billing Admin",
        role="Admin",
        is_active=True,
        is_verified=True,
        tenant_id=tenant.id,
        token_version=1,
    )
    db.add(user)
    db.commit()
    db.refresh(tenant)
    db.refresh(user)
    token = create_access_token(
        {
            "sub": user.email,
            "user_id": user.id,
            "tenant_id": tenant.id,
            "role": user.role,
            "tv": user.token_version,
        }
    )
    return tenant, user, {"Authorization": f"Bearer {token}"}


def test_activate_subscription_checkout_is_idempotent(isolated_db):
    tenant, user, _ = _seed_tenant_admin(isolated_db, "idemp")

    first = billing_service.activate_subscription_checkout(
        isolated_db,
        tenant_id=tenant.id,
        plan_tier="pro",
        reference_id="cs_ref_abc123",
        checkout_mode="sandbox",
        actor_user_id=user.id,
        actor_email=user.email,
    )
    assert first["already_processed"] is False
    assert first["subscription"].plan_tier == "pro"
    assert first["invoice"].receipt_number.startswith("RCP-")

    second = billing_service.activate_subscription_checkout(
        isolated_db,
        tenant_id=tenant.id,
        plan_tier="pro",
        reference_id="cs_ref_abc123",
        checkout_mode="sandbox",
        actor_user_id=user.id,
        actor_email=user.email,
    )
    assert second["already_processed"] is True
    assert second["invoice"].id == first["invoice"].id
    assert (
        isolated_db.query(models.Invoice).filter(models.Invoice.tenant_id == tenant.id).count()
        == 1
    )
    assert (
        isolated_db.query(models.Payment).filter(models.Payment.tenant_id == tenant.id).count()
        == 1
    )


def test_sandbox_checkout_approve_decline_and_receipt(isolated_app, isolated_db, monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "")
    tenant, _user, headers = _seed_tenant_admin(isolated_db, "sandbox")

    res = isolated_app.post(
        "/api/billing/checkout-session",
        json={
            "plan_tier": "pro",
            "success_url": "http://localhost:5173/dashboard/billing?checkout=success",
            "cancel_url": "http://localhost:5173/dashboard/billing?checkout=canceled",
        },
        headers=headers,
    )
    assert res.status_code == 200
    session_id = res.json()["checkout_session_id"]

    # Card 4000 -> 402 declined, plan stays free
    declined = isolated_app.post(
        "/api/billing/sandbox/complete",
        json={"session_id": session_id, "card_number": "4000 0000 0000 0002"},
        headers=headers,
    )
    assert declined.status_code == 402
    ent_before = billing_service.get_effective_entitlements(isolated_db, tenant.id)
    assert ent_before["plan_tier"] == "free"

    # Card 4242 -> 200 activated, invoice + receipt created
    approved = isolated_app.post(
        "/api/billing/sandbox/complete",
        json={"session_id": session_id, "card_number": "4242 4242 4242 4242"},
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "succeeded"
    assert body["plan_tier"] == "pro"
    assert body["receipt_number"].startswith("RCP-")
    assert "session_id=" in body["redirect_url"]

    ent_after = billing_service.get_effective_entitlements(isolated_db, tenant.id)
    assert ent_after["plan_tier"] == "pro"
    assert ent_after["max_databases"] == 15

    # Confirm return URL is idempotent and returns already_active
    confirm = isolated_app.post(
        "/api/billing/checkout-session/confirm",
        json={"session_id": session_id},
        headers=headers,
    )
    assert confirm.status_code == 200
    assert confirm.json()["status"] == "already_active"
    assert confirm.json()["invoice_id"] == body["invoice_id"]

    # Receipt endpoint works for owning tenant and 404s for another tenant
    receipt = isolated_app.get(
        f"/api/billing/invoices/{body['invoice_id']}/receipt",
        headers=headers,
    )
    assert receipt.status_code == 200
    assert receipt.json()["amount_paid_minor"] == 4900
    assert receipt.json()["checkout_mode"] == "sandbox"

    _other_t, _other_u, other_headers = _seed_tenant_admin(isolated_db, "other")
    cross_receipt = isolated_app.get(
        f"/api/billing/invoices/{body['invoice_id']}/receipt",
        headers=other_headers,
    )
    assert cross_receipt.status_code == 404

    cross_complete = isolated_app.post(
        "/api/billing/sandbox/complete",
        json={"session_id": session_id, "card_number": "4242 4242 4242 4242"},
        headers=other_headers,
    )
    assert cross_complete.status_code == 403

    tampered = isolated_app.post(
        "/api/billing/sandbox/complete",
        json={"session_id": f"{session_id}tampered", "card_number": "4242 4242 4242 4242"},
        headers=headers,
    )
    assert tampered.status_code == 400


def test_stripe_checkout_confirm_and_cancel_resume_lifecycle(isolated_app, isolated_db, monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_mocked_key")
    tenant, _user, headers = _seed_tenant_admin(isolated_db, "stripe")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "id": "cs_live_test_123",
        "payment_status": "paid",
        "client_reference_id": str(tenant.id),
        "customer": "cus_test_123",
        "subscription": "sub_test_123",
        "invoice": "in_test_123",
        "metadata": {"tenant_id": str(tenant.id), "plan_tier": "enterprise"},
    }
    monkeypatch.setattr(billing_service.httpx, "get", lambda *a, **kw: mock_resp)

    confirm = isolated_app.post(
        "/api/billing/checkout-session/confirm",
        json={"session_id": "cs_live_test_123"},
        headers=headers,
    )
    assert confirm.status_code == 200, confirm.text
    assert confirm.json()["status"] == "activated"
    assert confirm.json()["plan_tier"] == "enterprise"

    # Mock Stripe POST/DELETE for cancel & resume
    mock_post = MagicMock()
    mock_post.status_code = 200
    mock_delete = MagicMock()
    mock_delete.status_code = 200
    monkeypatch.setattr(billing_service.httpx, "post", lambda *a, **kw: mock_post)
    monkeypatch.setattr(billing_service.httpx, "delete", lambda *a, **kw: mock_delete)

    # Option A: Schedule cancel at period end
    sched_cancel = isolated_app.post(
        "/api/billing/subscription/cancel",
        json={"immediate": False, "reason": "Switching plans"},
        headers=headers,
    )
    assert sched_cancel.status_code == 200
    assert sched_cancel.json()["cancel_at_period_end"] is True
    assert sched_cancel.json()["plan_tier"] == "enterprise"

    # Resume subscription
    resumed = isolated_app.post("/api/billing/subscription/resume", headers=headers)
    assert resumed.status_code == 200
    assert resumed.json()["cancel_at_period_end"] is False
    assert resumed.json()["status"] == "active"

    # Immediate downgrade to Free
    imm_cancel = isolated_app.post(
        "/api/billing/subscription/cancel",
        json={"immediate": True},
        headers=headers,
    )
    assert imm_cancel.status_code == 200
    assert imm_cancel.json()["plan_tier"] == "free"
    assert imm_cancel.json()["status"] == "canceled"
    ent_final = billing_service.get_effective_entitlements(isolated_db, tenant.id)
    assert ent_final["plan_tier"] == "free"
