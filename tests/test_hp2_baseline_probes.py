"""HP2-0.1-A Baseline Defect-Reproduction Probes (HP2-I03, HP2-I06, HP2-I07, HP2-I12).

Each test executes offline in < 5s and deterministically reproduces a baseline
defect documented in docs/hardening_phase2_implementation_pathway.md prior to
the HP2-1 through HP2-5 fixes.
"""

from pathlib import Path
import re

import models
from auth import ROLE_CAPABILITIES, create_access_token, get_password_hash
from schemas import TENANT_ASSIGNABLE_ROLES


REPO_ROOT = Path(__file__).resolve().parent.parent


def _seed_tenant_admin(isolated_db, slug_suffix: str = "probe"):
    tenant = models.Tenant(
        name=f"HP2 Probe Org {slug_suffix}",
        plan="free",
        status="active",
    )
    isolated_db.add(tenant)
    isolated_db.flush()

    user = models.User(
        email=f"admin-{slug_suffix}@hp2probe.io",
        hashed_password=get_password_hash("StrongPass123!"),
        full_name="HP2 Probe Admin",
        role="Admin",
        is_active=True,
        is_verified=True,
        tenant_id=tenant.id,
        token_version=1,
    )
    isolated_db.add(user)
    isolated_db.commit()
    isolated_db.refresh(tenant)
    isolated_db.refresh(user)

    token = create_access_token(
        {
            "sub": user.email,
            "user_id": user.id,
            "tenant_id": tenant.id,
            "role": user.role,
            "tv": user.token_version,
        }
    )
    headers = {"Authorization": f"Bearer {token}"}
    return tenant, user, headers


def test_hp2_i03_billing_stub_mode_checkout_is_noop(isolated_app, isolated_db, monkeypatch):
    """HP2-0.1-A-T02 / HP2-2.1-B: When STRIPE_SECRET_KEY is unset, checkout redirects
    to the Interactive Sandbox Checkout gateway (/checkout/sandbox/cs_test_...) while
    keeping plan_tier on 'free' and zero Invoice/Payment rows until payment completes.
    """
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "")

    tenant, _user, headers = _seed_tenant_admin(isolated_db, "billing")

    res = isolated_app.post(
        "/api/billing/checkout-session",
        json={
            "plan_tier": "pro",
            "success_url": "http://localhost:5173/dashboard/billing?checkout=success",
            "cancel_url": "http://localhost:5173/dashboard/billing?checkout=canceled",
        },
        headers=headers,
    )
    assert res.status_code == 200, res.text
    payload = res.json()

    assert payload["mode"] == "test"
    assert payload["gateway_mode"] == "sandbox"
    assert payload["checkout_url"].startswith(
        "http://localhost:5173/checkout/sandbox/cs_test_"
    )

    sub = (
        isolated_db.query(models.Subscription)
        .filter(models.Subscription.tenant_id == tenant.id)
        .first()
    )
    assert sub is not None
    assert sub.plan_tier == "free"
    assert (
        isolated_db.query(models.Invoice)
        .filter(models.Invoice.tenant_id == tenant.id)
        .count()
        == 0
    )
    assert (
        isolated_db.query(models.Payment)
        .filter(models.Payment.tenant_id == tenant.id)
        .count()
        == 0
    )


def test_hp2_i06_csv_cp1252_semicolon_upload_succeeds(isolated_app, isolated_db):
    """HP2-0.1-A-T03 / HP2-3.1-B-T01: Resilient CSV parser handles cp1252 / semicolon-delimited CSVs."""
    _tenant, _user, headers = _seed_tenant_admin(isolated_db, "csv-cp1252")

    raw_bytes = (
        "customer;city;revenue\n"
        "Müller;Zürich;1250\n"
        "Café Noir;Montréal;980\n"
    ).encode("cp1252")

    res = isolated_app.post(
        "/api/files/upload-dataset",
        files={"file": ("legacy_export.csv", raw_bytes, "text/csv")},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["columns"] == ["customer", "city", "revenue"]
    assert payload["row_count"] == 2


def test_hp2_i07_csv_missing_backing_file_flagged_and_returns_404(isolated_app, isolated_db):
    """HP2-0.1-A-T03 / HP2-3.1-B-T02: Orphaned Dataset rows are flagged storage_available=False
    in /api/files/datasets while direct ML analysis still returns 404.
    """
    tenant, user, headers = _seed_tenant_admin(isolated_db, "csv-orphan")

    orphan = models.Dataset(
        tenant_id=tenant.id,
        user_id=user.id,
        name="orphaned_sales.csv",
        file_type="csv",
        file_path=f"datasets/tenant_{tenant.id}/nonexistent_missing_file.csv",
        file_size="12 KB",
        columns=["date", "revenue"],
        row_count=100,
        indexing_status="ready",
    )
    isolated_db.add(orphan)
    isolated_db.commit()
    isolated_db.refresh(orphan)

    list_res = isolated_app.get("/api/files/datasets", headers=headers)
    assert list_res.status_code == 200
    listed = [item for item in list_res.json() if item["id"] == orphan.id]
    assert len(listed) == 1
    assert listed[0]["storage_available"] is False

    ml_res = isolated_app.get(
        f"/api/file-insights/ml-analysis/{orphan.id}", headers=headers
    )
    assert ml_res.status_code == 404
    assert "Underlying dataset file not found on disk." in ml_res.json()["detail"]


def test_hp2_i12_roles_cross_stack_drift_baseline():
    """HP2-0.1-A-T04: Enumerates baseline role vocabulary drift across backend auth/schemas
    and frontend permissions.ts prior to HP2-5.1-A.
    """
    permissions_ts = (REPO_ROOT / "src" / "app" / "utils" / "permissions.ts").read_text(
        encoding="utf-8"
    )

    backend_capability_roles = set(ROLE_CAPABILITIES.keys())
    backend_assignable_roles = set(TENANT_ASSIGNABLE_ROLES)

    # Backend drift: ROLE_CAPABILITIES has 'Member', while TENANT_ASSIGNABLE_ROLES omits it.
    assert "Member" in backend_capability_roles
    assert "Member" not in backend_assignable_roles

    # Frontend drift: formatRoleName handles 'business_analyst' / 'business analyst'
    # but lacks cases for 'business owner', 'analyst', and 'member'.
    fmt_match = re.search(
        r"export function formatRoleName.*?^\}",
        permissions_ts,
        flags=re.DOTALL | re.MULTILINE,
    )
    assert fmt_match is not None
    fmt_body = fmt_match.group(0)
    assert 'case "business_analyst":' in fmt_body
    assert 'case "business owner":' not in fmt_body
    assert 'case "analyst":' not in fmt_body
    assert 'case "member":' not in fmt_body
