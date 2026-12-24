"""SI-2.2-B-T02: Governance Policies CRUD API, RBAC, tenant isolation, dry-run preview & PHI toggle tests."""
from __future__ import annotations

import auth
import models


def _auth_header(user: models.User) -> dict[str, str]:
    token = auth.create_access_token(
        data={"sub": user.email, "tenant_id": user.tenant_id, "role": user.role, "tv": user.token_version}
    )
    return {"Authorization": f"Bearer {token}"}


def test_governance_policies_crud_preview_and_pii_toggles(isolated_app, isolated_db):
    client = isolated_app
    t1 = models.Tenant(name="GovTenant1")
    t2 = models.Tenant(name="GovTenant2")
    isolated_db.add_all([t1, t2])
    isolated_db.flush()

    admin1 = models.User(
        email="admin1@gov.test", hashed_password="x", role="Admin", tenant_id=t1.id, is_active=True, is_verified=True
    )
    viewer1 = models.User(
        email="viewer1@gov.test", hashed_password="x", role="Viewer", tenant_id=t1.id, is_active=True, is_verified=True
    )
    admin2 = models.User(
        email="admin2@gov.test", hashed_password="x", role="Admin", tenant_id=t2.id, is_active=True, is_verified=True
    )
    db1 = models.DatabaseConnection(tenant_id=t1.id, name="dw1", db_type="sqlite", database=":memory:")
    isolated_db.add_all([admin1, viewer1, admin2, db1])
    isolated_db.commit()

    # Viewer forbidden
    r_forbid = client.get("/api/governance/rls-policies", headers=_auth_header(viewer1))
    assert r_forbid.status_code == 403

    # Create RLS policy
    r_rls = client.post(
        "/api/governance/rls-policies",
        headers=_auth_header(admin1),
        json={
            "database_id": db1.id,
            "table_name": "invoices",
            "column_name": "region",
            "attribute_key": "region",
            "operator": "eq",
        },
    )
    assert r_rls.status_code == 201
    rls_id = r_rls.json()["id"]

    # Cross-tenant cannot see or delete
    assert client.get("/api/governance/rls-policies", headers=_auth_header(admin2)).json() == []
    assert client.delete(f"/api/governance/rls-policies/{rls_id}", headers=_auth_header(admin2)).status_code == 404

    # Create CLS policy
    r_cls = client.post(
        "/api/governance/cls-policies",
        headers=_auth_header(admin1),
        json={
            "database_id": db1.id,
            "table_name": "invoices",
            "column_name": "ssn",
            "allowed_roles_json": ["Admin"],
            "action": "deny",
        },
    )
    assert r_cls.status_code == 201

    # Dry-run preview rewrites allowed query
    r_prev = client.post(
        "/api/governance/policies/preview",
        headers=_auth_header(admin1),
        json={
            "database_id": db1.id,
            "sql": "SELECT id, amount FROM invoices",
            "subject_role": "Analyst",
            "subject_attributes": {"region": ["EMEA"]},
        },
    )
    assert r_prev.status_code == 200
    assert r_prev.json()["allowed"] is True
    assert "EMEA" in r_prev.json()["rewritten_sql"]

    # Dry-run preview blocks restricted column
    r_prev_bad = client.post(
        "/api/governance/policies/preview",
        headers=_auth_header(admin1),
        json={
            "database_id": db1.id,
            "sql": "SELECT id, ssn FROM invoices",
            "subject_role": "Analyst",
            "subject_attributes": {"region": ["EMEA"]},
        },
    )
    assert r_prev_bad.status_code == 200
    assert r_prev_bad.json()["allowed"] is False

    # User RLS attributes update
    r_attr = client.put(
        f"/api/governance/users/{viewer1.id}/rls-attributes",
        headers=_auth_header(admin1),
        json={"rls_attributes_json": {"region": ["NA"]}},
    )
    assert r_attr.status_code == 200
    assert r_attr.json()["rls_attributes_json"] == {"region": ["NA"]}

    # PII redaction rules toggle round-trip
    r_pii_get = client.get("/api/governance/pii-redaction-rules", headers=_auth_header(admin1))
    assert r_pii_get.status_code == 200
    assert r_pii_get.json() == {"healthcare_phi": False, "fintech": False}

    r_pii_put = client.put(
        "/api/governance/pii-redaction-rules",
        headers=_auth_header(admin1),
        json={"healthcare_phi": True, "fintech": True},
    )
    assert r_pii_put.status_code == 200
    assert r_pii_put.json() == {"healthcare_phi": True, "fintech": True}
