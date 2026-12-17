"""HP2-5.1-C-T01: End-to-End Re-Defense Rehearsal Gate.

Covers the complete HP2-R1 -> HP2-R2 -> HP2-R3 demo flow offline:
  1. Sandbox Checkout Pro upgrade + invoice receipt verification (HP2-2)
  2. Upload non-leaky showcase CSV (retail_subscription_churn.csv) (HP2-0 / HP2-3)
  3. Instant <2s pure-pandas quick-stats + SSE AutoML with target selection (HP2-3)
  4. 5-step Guided Walkthrough persistence via PATCH /api/users/me/walkthrough (HP2-4)
  5. Canonical RBAC role vocabulary & legacy alias verification (HP2-5)
"""

from __future__ import annotations

import json
from pathlib import Path
import time

import pytest

import models
from auth import (
    CANONICAL_PLATFORM_ROLES,
    CANONICAL_TENANT_ROLES,
    ROLE_CAPABILITIES,
    can_execute_queries,
    can_manage_tenant,
    create_access_token,
    format_role_display_name,
    get_password_hash,
    normalize_tenant_role,
)
from routers import file_insights
from services import automl_service, billing_service


SHOWCASE_CSV = (
    Path(__file__).resolve().parent.parent
    / "backend"
    / "scripts"
    / "ce_demo_data"
    / "showcase_csvs"
    / "retail_subscription_churn.csv"
)


@pytest.fixture(autouse=True)
def _isolate_file_insights_l1(monkeypatch):
    store: dict = {}
    monkeypatch.setattr(file_insights, "cache_get", lambda key: store.get(key))
    monkeypatch.setattr(
        file_insights,
        "cache_set",
        lambda key, val, ttl_seconds=86400: store.__setitem__(key, val),
    )


def _seed_free_admin(db, suffix: str = "e2e"):
    tenant = models.Tenant(name=f"HP2 E2E Org {suffix}", plan="free", status="active")
    db.add(tenant)
    db.flush()

    user = models.User(
        email=f"admin-{suffix}@dataspeak.io",
        hashed_password=get_password_hash("StrongPass123!"),
        full_name="HP2 E2E Admin",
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


def test_hp2_redefense_e2e_walkthrough(isolated_app, isolated_db, monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "")
    monkeypatch.setattr(
        automl_service,
        "_invoke_llm_with_timeout",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(TimeoutError("offline e2e")),
    )

    tenant, _user, headers = _seed_free_admin(isolated_db, "redefense")

    # 1. Sandbox Checkout Pro Upgrade + Receipt
    checkout_res = isolated_app.post(
        "/api/billing/checkout-session",
        json={
            "plan_tier": "pro",
            "success_url": "http://localhost:5173/dashboard/billing?checkout=success",
            "cancel_url": "http://localhost:5173/dashboard/billing?checkout=canceled",
        },
        headers=headers,
    )
    assert checkout_res.status_code == 200, checkout_res.text
    checkout_body = checkout_res.json()
    assert checkout_body["gateway_mode"] == "sandbox"
    session_id = checkout_body["checkout_session_id"]

    pay_res = isolated_app.post(
        "/api/billing/sandbox/complete",
        json={"session_id": session_id, "card_number": "4242 4242 4242 4242"},
        headers=headers,
    )
    assert pay_res.status_code == 200, pay_res.text
    pay_body = pay_res.json()
    assert pay_body["plan_tier"] == "pro"
    assert pay_body["receipt_number"].startswith("RCP-")

    entitlements = billing_service.get_effective_entitlements(isolated_db, tenant.id)
    assert entitlements["plan_tier"] == "pro"

    receipt_res = isolated_app.get(
        f"/api/billing/invoices/{pay_body['invoice_id']}/receipt",
        headers=headers,
    )
    assert receipt_res.status_code == 200
    assert receipt_res.json()["amount_paid_minor"] == 4900

    # 2. Upload non-leaky showcase CSV
    assert SHOWCASE_CSV.exists(), f"Missing showcase CSV: {SHOWCASE_CSV}"
    csv_bytes = SHOWCASE_CSV.read_bytes()
    upload_res = isolated_app.post(
        "/api/files/upload-dataset",
        files={"file": ("retail_subscription_churn.csv", csv_bytes, "text/csv")},
        headers=headers,
    )
    assert upload_res.status_code == 200, upload_res.text
    dataset_id = upload_res.json()["id"]

    # 3. Quick-stats (< 2s) + SSE AutoML with explicit target_column & problem_type
    t0 = time.perf_counter()
    qs_res = isolated_app.get(
        f"/api/file-insights/quick-stats/{dataset_id}",
        headers=headers,
    )
    elapsed = time.perf_counter() - t0
    assert qs_res.status_code == 200, qs_res.text
    assert elapsed < 2.0
    assert qs_res.json()["quick_stats"] is True
    available_cols = {item["column"] for item in qs_res.json()["available_targets"]}
    assert "churned" in available_cols

    with isolated_app.stream(
        "GET",
        f"/api/file-insights/stream-ml/{dataset_id}?target_column=churned&problem_type=classification",
        headers=headers,
    ) as stream_res:
        assert stream_res.status_code == 200
        events = []
        for line in stream_res.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:].strip()))

    stages = [e.get("stage") for e in events if e.get("type") == "progress"]
    assert "profiling" in stages
    assert "automl" in stages
    assert "complete" in stages

    results = [e for e in events if e.get("type") == "result"]
    assert len(results) == 1
    ml_payload = results[0]["data"]
    assert ml_payload["success"] is True
    assert ml_payload["selected_target"] == "churned"
    score = float(ml_payload["automl_results"]["best_model"]["test_score"])
    assert 0.70 <= score < 0.99

    # 4. Guided Walkthrough completion persistence
    wt_res = isolated_app.patch(
        "/api/users/me/walkthrough",
        json={"completed": True},
        headers=headers,
    )
    assert wt_res.status_code == 200
    completed_at = wt_res.json()["walkthrough_completed_at"]
    assert completed_at is not None

    me_res = isolated_app.get("/api/auth/me", headers=headers)
    assert me_res.status_code == 200
    assert me_res.json()["walkthrough_completed_at"] == completed_at

    # 5. Canonical RBAC role parity & legacy alias verification
    assert set(CANONICAL_PLATFORM_ROLES) == {"superadmin", "support"}
    assert set(CANONICAL_TENANT_ROLES) == {
        "Admin",
        "Developer",
        "Business Owner",
        "Analyst",
        "Viewer",
    }
    assert set(ROLE_CAPABILITIES.keys()) == set(CANONICAL_TENANT_ROLES)
    assert normalize_tenant_role("owner") == "Admin"
    assert normalize_tenant_role("member") == "Analyst"
    assert normalize_tenant_role("business_analyst") == "Analyst"
    assert format_role_display_name("Admin") == "Tenant Admin"
    assert format_role_display_name("business_analyst") == "Analyst"

    legacy_owner = type("U", (), {"role": "owner", "is_active": True, "is_platform_admin": False})()
    legacy_ba = type("U", (), {"role": "business_analyst", "is_active": True, "is_platform_admin": False})()
    assert can_manage_tenant(legacy_owner) is True
    assert can_manage_tenant(legacy_ba) is False
    assert can_execute_queries(legacy_ba) is True
