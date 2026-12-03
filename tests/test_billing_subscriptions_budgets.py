"""Tests for NR-5.2-B: Subscriptions, Stripe Billing, Webhooks, Entitlements & Tenant Budgets."""

import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

import auth
import models
from services import analysis_scheduler, billing_service, usage_ledger_service


def _seed_tenant_user(
    db,
    *,
    name: str = "BillingCo",
    email: str = "admin@billingco.com",
    role: str = "Admin",
    plan: str = "Starter",
):
    tenant = models.Tenant(name=name, plan=plan)
    db.add(tenant)
    db.flush()

    user = models.User(
        email=email.lower(),
        full_name=email.split("@")[0].title(),
        hashed_password=auth.get_password_hash("StrongPass123!"),
        tenant_id=tenant.id,
        role=role,
        is_platform_admin=False,
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.flush()
    db.add(models.Membership(user_id=user.id, tenant_id=tenant.id, is_owner=(role == "Admin")))
    db.commit()
    db.refresh(tenant)
    db.refresh(user)
    return tenant, user


def _add_member(db, tenant_id: int, email: str, role: str = "Analyst"):
    user = models.User(
        email=email.lower(),
        full_name=email.split("@")[0].title(),
        hashed_password=auth.get_password_hash("StrongPass123!"),
        tenant_id=tenant_id,
        role=role,
        is_platform_admin=False,
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.flush()
    db.add(models.Membership(user_id=user.id, tenant_id=tenant_id, is_owner=False))
    db.commit()
    db.refresh(user)
    return user


def _auth_header(user: models.User):
    tok = auth.create_access_token(
        data={"sub": user.email, "tv": getattr(user, "token_version", 1)},
        expires_delta=timedelta(minutes=30),
    )
    return {"Authorization": f"Bearer {tok}"}


def _sign_stripe_payload(payload: dict, secret: str, *, timestamp: int | None = None) -> tuple[bytes, str]:
    raw_body = json.dumps(payload).encode("utf-8")
    ts = int(time.time()) if timestamp is None else timestamp
    signed = f"{ts}.".encode("utf-8") + raw_body
    sig = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return raw_body, f"t={ts},v1={sig}"


def test_plans_catalog_and_overview_minor_units(isolated_app, isolated_db):
    """NR-5.2-B-T01: Plan catalog exposes authoritative integer minor units and overview initializes subscription."""
    tenant, admin = _seed_tenant_user(isolated_db, name="PlanCo", email="owner@planco.com")

    plans_res = isolated_app.get("/api/billing/plans", headers=_auth_header(admin))
    assert plans_res.status_code == 200
    catalog = plans_res.json()
    assert catalog["plan_version"] >= 1
    assert catalog["currency"] == "usd"
    by_tier = {p["plan_tier"]: p for p in catalog["plans"]}
    assert by_tier["free"]["unit_amount_minor"] == 0
    assert by_tier["free"]["monthly_tokens"] == 500_000
    assert by_tier["free"]["monthly_billable_units"] == 500
    assert by_tier["pro"]["unit_amount_minor"] == 4900
    assert by_tier["pro"]["monthly_tokens"] == 2_500_000
    assert by_tier["pro"]["monthly_billable_units"] == 5_000
    assert by_tier["enterprise"]["unit_amount_minor"] == 19900
    assert by_tier["enterprise"]["monthly_tokens"] == 10_000_000
    assert by_tier["enterprise"]["monthly_billable_units"] == 50_000

    overview_res = isolated_app.get("/api/billing/overview", headers=_auth_header(admin))
    assert overview_res.status_code == 200
    ov = overview_res.json()
    assert ov["subscription"]["plan_tier"] == "free"
    assert ov["subscription"]["unit_amount_minor"] == 0
    assert ov["entitlements"]["plan_tier"] == "free"
    assert ov["measured_spend_minor"] == 0
    assert ov["billing_mode"] == "test"
    assert ov["payment_problem"] is None


def test_checkout_session_rbac_and_extra_forbid_does_not_upgrade(isolated_app, isolated_db):
    """NR-5.2-B-T02: Checkout requires Admin, rejects client-supplied pricing/entitlements, and does NOT activate plan."""
    tenant, admin = _seed_tenant_user(isolated_db, name="CheckoutCo", email="admin@checkoutco.com")
    analyst = _add_member(isolated_db, tenant.id, "analyst@checkoutco.com", role="Analyst")

    # Non-admin denied
    forbidden = isolated_app.post(
        "/api/billing/checkout-session",
        headers=_auth_header(analyst),
        json={
            "plan_tier": "pro",
            "success_url": "https://app.dataspeak.test/billing?success=1",
            "cancel_url": "https://app.dataspeak.test/billing?canceled=1",
        },
    )
    assert forbidden.status_code == 403

    # Extra client fields (price/entitlements tampering) rejected with 422
    for extra_payload in (
        {
            "plan_tier": "pro",
            "success_url": "https://app.dataspeak.test/ok",
            "cancel_url": "https://app.dataspeak.test/cancel",
            "unit_amount_minor": 1,
        },
        {
            "plan_tier": "pro",
            "success_url": "https://app.dataspeak.test/ok",
            "cancel_url": "https://app.dataspeak.test/cancel",
            "entitlements": {"monthly_tokens": 999_999_999},
        },
        {
            "plan_tier": "free",
            "success_url": "https://app.dataspeak.test/ok",
            "cancel_url": "https://app.dataspeak.test/cancel",
        },
    ):
        bad = isolated_app.post(
            "/api/billing/checkout-session",
            headers=_auth_header(admin),
            json=extra_payload,
        )
        assert bad.status_code == 422

    # Valid checkout succeeds in sandbox mode without upgrading subscription before webhook
    ok = isolated_app.post(
        "/api/billing/checkout-session",
        headers=_auth_header(admin),
        json={
            "plan_tier": "pro",
            "success_url": "https://app.dataspeak.test/dashboard/billing?success=1",
            "cancel_url": "https://app.dataspeak.test/dashboard/billing?canceled=1",
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["plan_tier"] == "pro"
    assert body["unit_amount_minor"] == 4900
    assert body["mode"] == "test"
    assert body["checkout_session_id"].startswith("cs_test_")

    isolated_db.refresh(tenant)
    assert tenant.plan == "Starter"
    sub = isolated_db.query(models.Subscription).filter(models.Subscription.tenant_id == tenant.id).first()
    assert sub is not None
    assert sub.plan_tier == "free"


def test_webhook_hmac_verification_dedup_and_stale_ordering(isolated_app, isolated_db, monkeypatch):
    """NR-5.2-B-T03: Invalid/missing/stale Stripe-Signature rejected (400); duplicates & older events ignored."""
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test_nr52b_secret")
    tenant, admin = _seed_tenant_user(isolated_db, name="WebhookCo", email="admin@webhookco.com")

    event_payload = {
        "id": "evt_sub_upgrade_100",
        "type": "checkout.session.completed",
        "created": 1_750_000_200,
        "data": {
            "object": {
                "id": "cs_test_100",
                "customer": "cus_webhook_1",
                "subscription": "sub_webhook_1",
                "metadata": {"tenant_id": str(tenant.id), "plan_tier": "pro"},
            }
        },
    }

    # Missing signature
    assert (
        isolated_app.post("/api/billing/webhooks/stripe", json=event_payload).status_code == 400
    )

    # Wrong signature
    raw_body, _ = _sign_stripe_payload(event_payload, "wrong_secret")
    assert (
        isolated_app.post(
            "/api/billing/webhooks/stripe",
            content=raw_body,
            headers={"Stripe-Signature": f"t={int(time.time())},v1=deadbeef", "Content-Type": "application/json"},
        ).status_code
        == 400
    )

    # Expired signature timestamp (> 300s)
    stale_raw, stale_sig = _sign_stripe_payload(
        event_payload, "whsec_test_nr52b_secret", timestamp=int(time.time()) - 600
    )
    assert (
        isolated_app.post(
            "/api/billing/webhooks/stripe",
            content=stale_raw,
            headers={"Stripe-Signature": stale_sig, "Content-Type": "application/json"},
        ).status_code
        == 400
    )

    # Valid signature processes cleanly
    valid_raw, valid_sig = _sign_stripe_payload(event_payload, "whsec_test_nr52b_secret")
    res1 = isolated_app.post(
        "/api/billing/webhooks/stripe",
        content=valid_raw,
        headers={"Stripe-Signature": valid_sig, "Content-Type": "application/json"},
    )
    assert res1.status_code == 200
    assert res1.json()["status"] == "processed"

    # Duplicate event_id is deduplicated
    res_dup = isolated_app.post(
        "/api/billing/webhooks/stripe",
        content=valid_raw,
        headers={"Stripe-Signature": valid_sig, "Content-Type": "application/json"},
    )
    assert res_dup.status_code == 200
    assert res_dup.json()["status"] == "duplicate"

    # Out-of-order older event (created < 1_750_000_200) does not overwrite active Pro state
    older_event = {
        "id": "evt_sub_older_050",
        "type": "customer.subscription.deleted",
        "created": 1_750_000_050,
        "data": {
            "object": {
                "id": "sub_webhook_1",
                "customer": "cus_webhook_1",
                "metadata": {"tenant_id": str(tenant.id)},
            }
        },
    }
    old_raw, old_sig = _sign_stripe_payload(older_event, "whsec_test_nr52b_secret")
    res_old = isolated_app.post(
        "/api/billing/webhooks/stripe",
        content=old_raw,
        headers={"Stripe-Signature": old_sig, "Content-Type": "application/json"},
    )
    assert res_old.status_code == 200
    assert res_old.json()["status"] == "ignored_stale"

    isolated_db.expire_all()
    sub = isolated_db.query(models.Subscription).filter(models.Subscription.tenant_id == tenant.id).first()
    assert sub.plan_tier == "pro"
    assert sub.status == "active"


def test_subscription_lifecycle_grace_reconcile_and_entitlement_sync(isolated_app, isolated_db, monkeypatch):
    """NR-5.2-B-T04: Webhook lifecycle syncs entitlements, records invoices, handles past_due grace & reconcile downgrade."""
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test_lifecycle")
    tenant, admin = _seed_tenant_user(isolated_db, name="LifecycleCo", email="admin@lifecycle.com")

    # 1. Upgrade to Enterprise via webhook
    upgrade_evt = {
        "id": "evt_life_upgrade",
        "type": "customer.subscription.created",
        "created": 1_750_001_000,
        "data": {
            "object": {
                "id": "sub_life_1",
                "customer": "cus_life_1",
                "status": "active",
                "current_period_end": int((datetime.now(timezone.utc) + timedelta(days=30)).timestamp()),
                "metadata": {"tenant_id": str(tenant.id), "plan_tier": "enterprise"},
            }
        },
    }
    raw, sig = _sign_stripe_payload(upgrade_evt, "whsec_test_lifecycle")
    assert (
        isolated_app.post(
            "/api/billing/webhooks/stripe",
            content=raw,
            headers={"Stripe-Signature": sig, "Content-Type": "application/json"},
        ).status_code
        == 200
    )

    # usage_ledger_service delegates limits to billing_service entitlements
    limits = usage_ledger_service.get_tenant_plan_limits(isolated_db, tenant.id)
    assert limits["plan"] == "Enterprise"
    assert limits["token_limit"] == 10_000_000
    assert limits["billable_units_limit"] == 50_000
    assert limits["quota_source"] == "subscription"

    # 2. Paid invoice recorded
    paid_evt = {
        "id": "evt_life_inv_paid",
        "type": "invoice.paid",
        "created": 1_750_001_100,
        "data": {
            "object": {
                "id": "in_life_1",
                "customer": "cus_life_1",
                "subscription": "sub_life_1",
                "amount_paid": 19900,
                "currency": "usd",
                "hosted_invoice_url": "https://invoice.stripe.test/in_life_1",
            }
        },
    }
    raw, sig = _sign_stripe_payload(paid_evt, "whsec_test_lifecycle")
    assert (
        isolated_app.post(
            "/api/billing/webhooks/stripe",
            content=raw,
            headers={"Stripe-Signature": sig, "Content-Type": "application/json"},
        ).status_code
        == 200
    )

    inv_res = isolated_app.get("/api/billing/invoices", headers=_auth_header(admin))
    assert inv_res.status_code == 200
    invoices = inv_res.json()
    assert len(invoices) == 1
    assert invoices[0]["amount_paid_minor"] == 19900
    assert invoices[0]["status"] == "paid"

    # 3. Payment failure moves subscription to past_due with grace period & payment_problem flag
    fail_evt = {
        "id": "evt_life_inv_fail",
        "type": "invoice.payment_failed",
        "created": 1_750_001_200,
        "data": {
            "object": {
                "id": "in_life_2",
                "customer": "cus_life_1",
                "subscription": "sub_life_1",
                "amount_due": 19900,
                "currency": "usd",
            }
        },
    }
    raw, sig = _sign_stripe_payload(fail_evt, "whsec_test_lifecycle")
    assert (
        isolated_app.post(
            "/api/billing/webhooks/stripe",
            content=raw,
            headers={"Stripe-Signature": sig, "Content-Type": "application/json"},
        ).status_code
        == 200
    )

    ov_past_due = isolated_app.get("/api/billing/overview", headers=_auth_header(admin)).json()
    assert ov_past_due["subscription"]["status"] == "past_due"
    assert ov_past_due["payment_problem"] and "payment failed" in ov_past_due["payment_problem"].lower()
    # Still within grace period -> retains enterprise entitlements
    assert ov_past_due["entitlements"]["plan_tier"] == "enterprise"

    # 4. Expire grace period and reconcile -> downgrades cleanly to free/Starter
    isolated_db.expire_all()
    sub = isolated_db.query(models.Subscription).filter(models.Subscription.tenant_id == tenant.id).first()
    sub.grace_period_ends_at = (datetime.now(timezone.utc) - timedelta(hours=1)).replace(tzinfo=None)
    isolated_db.commit()

    rec_res = isolated_app.post("/api/billing/reconcile", headers=_auth_header(admin))
    assert rec_res.status_code == 200
    rec = rec_res.json()
    assert rec["downgraded_for_grace_expiry"] is True
    assert rec["plan_tier"] == "free"
    assert rec["status"] == "canceled"

    limits_after = usage_ledger_service.get_tenant_plan_limits(isolated_db, tenant.id)
    assert limits_after["plan"] == "Starter"
    assert limits_after["token_limit"] == 500_000


def test_measured_spend_vs_estimated_and_budget_alert_only(isolated_app, isolated_db):
    """NR-5.2-B-T05: Budget spend uses only UsageLedgerEntry(is_estimated=False), ignoring legacy QueryLog & estimated entries."""
    tenant, admin = _seed_tenant_user(isolated_db, name="MeasuredCo", email="admin@measured.com")
    now = datetime.now(timezone.utc)

    # Legacy QueryLog & estimated UsageLedgerEntry must NOT count toward measured_spend_minor
    isolated_db.add(
        models.QueryLog(
            tenant_id=tenant.id,
            user_id=admin.id,
            source="web",
            natural_query="legacy",
            status="success",
            tokens_used=50_000,
            created_at=now.replace(tzinfo=None),
        )
    )
    isolated_db.commit()

    usage_ledger_service.settle_usage_reservation(
        isolated_db,
        "req-est-ignored",
        tenant_id=tenant.id,
        user_id=admin.id,
        feature="widget_chat",
        provider="llm_gateway",
        input_tokens=5000,
        output_tokens=5000,
        is_estimated=True,
        billable_units=1,
        outcome="completed",
        operational_cost_usd=50.0,  # 5000 cents estimated -> must be ignored
        now=now,
    )

    # Measured entry = $1.25 -> 125 cents
    usage_ledger_service.settle_usage_reservation(
        isolated_db,
        "req-measured-125",
        tenant_id=tenant.id,
        user_id=admin.id,
        feature="query",
        provider="gemini",
        model_name="gemini-2.5-flash",
        input_tokens=1000,
        output_tokens=500,
        is_estimated=False,
        billable_units=1,
        outcome="completed",
        operational_cost_usd=1.25,
        now=now,
    )

    # Put budget at 200 cents ($2.00) with warning at 50% -> 125/200 = 62.5% -> warning
    put_res = isolated_app.put(
        "/api/billing/budget",
        headers=_auth_header(admin),
        json={
            "monthly_budget_minor": 200,
            "currency": "usd",
            "hard_limit_action": "alert_only",
            "warning_threshold_pct": 50,
        },
    )
    assert put_res.status_code == 200
    pol = put_res.json()
    assert pol["measured_spend_minor"] == 125
    assert pol["budget_status"] == "warning"

    # Lower cap to 100 cents with alert_only -> budget_status="exceeded", decision="allow"
    put_res2 = isolated_app.put(
        "/api/billing/budget",
        headers=_auth_header(admin),
        json={
            "monthly_budget_minor": 100,
            "currency": "usd",
            "hard_limit_action": "alert_only",
            "warning_threshold_pct": 80,
        },
    )
    assert put_res2.status_code == 200
    assert put_res2.json()["budget_status"] == "exceeded"

    decision = billing_service.evaluate_tenant_budget(isolated_db, tenant.id)
    assert decision["decision"] == "allow"
    assert decision["budget_status"] == "exceeded"
    assert decision["measured_spend_minor"] == 125


def test_widget_budget_enforcement_reject_and_downgrade(isolated_app, isolated_db, nr0_scenario):
    """NR-5.2-B-T06: Widget returns 402 on budget reject and routes to downgrade_provider/model on downgrade_model."""
    wk1 = nr0_scenario["widget_keys"]["wk1"]
    t1 = nr0_scenario["tenants"]["t1"]
    u1 = nr0_scenario["users"]["u1_admin"]

    # Seed measured spend of $5.00 (500 cents) for tenant t1
    usage_ledger_service.settle_usage_reservation(
        isolated_db,
        "req-widget-budget-seed",
        tenant_id=t1.id,
        user_id=u1.id,
        feature="widget_chat",
        provider="gemini",
        model_name="gemini-2.5-flash",
        input_tokens=1000,
        output_tokens=1000,
        is_estimated=False,
        billable_units=1,
        outcome="completed",
        operational_cost_usd=5.0,
    )

    sess_res = isolated_app.post(
        "/api/widget/session",
        json={"public_key": wk1.public_key},
        headers={"Origin": "https://acme.com"},
    )
    assert sess_res.status_code == 200
    session_token = sess_res.json()["session_token"]

    # 1. Hard reject -> HTTP 402
    assert (
        isolated_app.put(
            "/api/billing/budget",
            headers=_auth_header(u1),
            json={
                "monthly_budget_minor": 400,
                "currency": "usd",
                "hard_limit_action": "reject",
                "warning_threshold_pct": 80,
            },
        ).status_code
        == 200
    )

    chat_reject = isolated_app.post(
        "/api/widget/chat",
        json={"session_token": session_token, "query": "What is our Q3 revenue?", "stream": False},
        headers={"Origin": "https://acme.com"},
    )
    assert chat_reject.status_code == 402
    assert "budget" in chat_reject.json()["detail"].lower()

    # 2. Downgrade model -> passes downgrade_provider & downgrade_model into gateway
    assert (
        isolated_app.put(
            "/api/billing/budget",
            headers=_auth_header(u1),
            json={
                "monthly_budget_minor": 400,
                "currency": "usd",
                "hard_limit_action": "downgrade_model",
                "downgrade_provider": "groq",
                "downgrade_model": "llama-3.1-8b-instant",
                "warning_threshold_pct": 80,
            },
        ).status_code
        == 200
    )

    with patch("routers.widget.call_gemini_api", return_value="Downgraded answer") as mock_call:
        chat_dg = isolated_app.post(
            "/api/widget/chat",
            json={"session_token": session_token, "query": "Summarize status", "stream": False},
            headers={"Origin": "https://acme.com"},
        )
    assert chat_dg.status_code == 200
    assert chat_dg.json()["answer"] == "Downgraded answer"
    call_kwargs = mock_call.call_args.kwargs
    assert call_kwargs["provider"] == "groq"
    assert call_kwargs["model"] == "llama-3.1-8b-instant"


def test_scheduler_budget_enforcement_reject_and_downgrade(isolated_app, isolated_db):
    """NR-5.2-B-T07: Scheduled analysis run records failed run + pauses schedule on budget reject; records downgrade metadata."""
    tenant, admin = _seed_tenant_user(isolated_db, name="SchedCo", email="admin@schedco.com")

    analysis = models.SavedAnalysis(
        tenant_id=tenant.id,
        owner_id=admin.id,
        title="Weekly Sales",
        analysis_type="query_template",
        source_id=None,
        parameters_json={"period": "7d"},
    )
    isolated_db.add(analysis)
    isolated_db.flush()

    schedule = models.AnalysisSchedule(
        tenant_id=tenant.id,
        analysis_id=analysis.id,
        owner_id=admin.id,
        recurrence="daily",
        timezone="UTC",
        is_paused=False,
    )
    isolated_db.add(schedule)
    isolated_db.flush()

    # Exceed measured spend ($3.00 = 300 cents)
    usage_ledger_service.settle_usage_reservation(
        isolated_db,
        "req-sched-measured",
        tenant_id=tenant.id,
        user_id=admin.id,
        feature="analysis_schedule",
        provider="gemini",
        model_name="gemini-2.5-flash",
        input_tokens=500,
        output_tokens=500,
        is_estimated=False,
        billable_units=1,
        outcome="completed",
        operational_cost_usd=3.0,
    )

    # 1. Downgrade policy writes downgrade decision into snapshot_json
    isolated_app.put(
        "/api/billing/budget",
        headers=_auth_header(admin),
        json={
            "monthly_budget_minor": 200,
            "currency": "usd",
            "hard_limit_action": "downgrade_model",
            "downgrade_provider": "groq",
            "downgrade_model": "llama-3.1-8b-instant",
            "warning_threshold_pct": 80,
        },
    )
    run_dg = analysis_scheduler.execute_scheduled_run(isolated_db, schedule.id, "run-dg-1")
    assert run_dg.status == "completed"
    assert run_dg.snapshot_json["budget_decision"] == "downgrade"
    assert run_dg.snapshot_json["downgraded_model"] == "llama-3.1-8b-instant"

    # 2. Reject policy fails the run and pauses the schedule
    isolated_app.put(
        "/api/billing/budget",
        headers=_auth_header(admin),
        json={
            "monthly_budget_minor": 200,
            "currency": "usd",
            "hard_limit_action": "reject",
            "warning_threshold_pct": 80,
        },
    )
    run_rej = analysis_scheduler.execute_scheduled_run(isolated_db, schedule.id, "run-rej-1")
    assert run_rej.status == "failed"
    assert "budget_exceeded:" in (run_rej.failure_reason or "")

    isolated_db.refresh(schedule)
    assert schedule.is_paused is True
    assert "budget exceeded" in (schedule.pause_reason or "").lower()


def test_alembic_021_upgrade_and_downgrade_idempotent(tmp_path):
    """NR-5.2-B-T08: Migration 021_billing_subscriptions_budgets upgrades from 020, downgrades cleanly, and re-upgrades."""
    db_file = tmp_path / "mig_021.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_engine(db_url)

    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE tenants (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL)"))
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR NOT NULL, tenant_id INTEGER)"))
        conn.execute(
            text(
                "CREATE TABLE subscriptions ("
                "id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL, stripe_id VARCHAR, "
                "plan_tier VARCHAR, status VARCHAR, current_period_end DATETIME)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE invoices ("
                "id INTEGER PRIMARY KEY, subscription_id INTEGER NOT NULL, "
                "amount_due FLOAT NOT NULL, status VARCHAR, paid_at DATETIME)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE payments ("
                "id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL, "
                "amount FLOAT NOT NULL, provider VARCHAR, status VARCHAR, created_at DATETIME)"
            )
        )

    backend_dir = Path(__file__).parent.parent / "backend"
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.stamp(cfg, "020_usage_ledger_quotas")
    command.upgrade(cfg, "head")

    insp = inspect(engine)
    assert {"billing_webhook_events", "tenant_budget_policies"}.issubset(set(insp.get_table_names()))
    sub_cols = {c["name"] for c in insp.get_columns("subscriptions")}
    assert {"plan_version", "unit_amount_minor", "last_event_created", "grace_period_ends_at"}.issubset(sub_cols)
    inv_cols = {c["name"] for c in insp.get_columns("invoices")}
    assert {"tenant_id", "stripe_invoice_id", "amount_due_minor", "amount_paid_minor", "currency"}.issubset(inv_cols)
    pay_cols = {c["name"] for c in insp.get_columns("payments")}
    assert {"tenant_id", "amount_minor", "currency", "stripe_payment_intent_id"}.issubset(pay_cols)

    command.downgrade(cfg, "020_usage_ledger_quotas")
    insp_down = inspect(engine)
    assert "billing_webhook_events" not in set(insp_down.get_table_names())
    assert "tenant_budget_policies" not in set(insp_down.get_table_names())

    command.upgrade(cfg, "head")
    insp_reup = inspect(engine)
    assert {"billing_webhook_events", "tenant_budget_policies"}.issubset(set(insp_reup.get_table_names()))
    engine.dispose()
