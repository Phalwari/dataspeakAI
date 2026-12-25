"""Comprehensive test suite for NR-5.2-A: Enterprise OIDC SSO, SCIM 2.0, Session Revocation, Ownership Transfer & Audit History."""

import base64
import csv
import io
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Tuple

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

import auth
import models
from services import audit_service


def _b64url_uint(val: int) -> str:
    raw = val.to_bytes((val.bit_length() + 7) // 8, byteorder="big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _generate_rsa_jwk_pair(kid: str = "test-rsa-key-1") -> Tuple[Any, Dict[str, Any]]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_numbers = private_key.public_key().public_numbers()
    jwk = {
        "kty": "RSA",
        "kid": kid,
        "use": "sig",
        "alg": "RS256",
        "n": _b64url_uint(pub_numbers.n),
        "e": _b64url_uint(pub_numbers.e),
    }
    return private_key, {"keys": [jwk]}


def _seed_tenant_user(
    db,
    *,
    tenant_name: str,
    email: str,
    role: str = "Admin",
    password: str = "StrongPass123!",
    is_verified: bool = True,
    is_active: bool = True,
    tenant=None,
) -> Tuple[models.Tenant, models.User]:
    if tenant is None:
        tenant = models.Tenant(name=tenant_name)
        db.add(tenant)
        db.flush()

    user = models.User(
        email=email.lower(),
        full_name=email.split("@")[0].title(),
        hashed_password=auth.get_password_hash(password),
        tenant_id=tenant.id,
        role=role,
        is_platform_admin=False,
        is_active=is_active,
        is_verified=is_verified,
    )
    db.add(user)
    db.flush()

    membership = models.Membership(user_id=user.id, tenant_id=tenant.id, is_owner=(role == "Admin"))
    db.add(membership)
    db.commit()
    db.refresh(tenant)
    db.refresh(user)
    return tenant, user


def _auth_header(user: models.User) -> Dict[str, str]:
    token = auth.create_access_token(
        data={"sub": user.email, "tv": getattr(user, "token_version", 1)},
        expires_delta=timedelta(minutes=30),
    )
    return {"Authorization": f"Bearer {token}"}


def test_oidc_provider_crud_secret_non_leakage_and_tenant_isolation(isolated_app, isolated_db):
    """NR-5.2-A-T01: Provider CRUD, URL/SSRF validation, Fernet encryption, secret redaction, cross-tenant 404."""
    tenant_a, admin_a = _seed_tenant_user(isolated_db, tenant_name="Acme", email="admin@acme.com")
    _, viewer_a = _seed_tenant_user(isolated_db, tenant_name="Acme", email="viewer@acme.com", role="Viewer", tenant=tenant_a)
    _, admin_b = _seed_tenant_user(isolated_db, tenant_name="Beta", email="admin@beta.com")

    # Non-admin cannot create provider
    forbidden = isolated_app.post(
        "/api/enterprise/oidc/providers",
        headers=_auth_header(viewer_a),
        json={
            "name": "Okta",
            "issuer_url": "https://acme.okta.com/oauth2/default",
            "client_id": "client-1",
        },
    )
    assert forbidden.status_code == 403

    # Non-HTTPS non-localhost issuer rejected
    bad_scheme = isolated_app.post(
        "/api/enterprise/oidc/providers",
        headers=_auth_header(admin_a),
        json={
            "name": "Insecure",
            "issuer_url": "http://acme.okta.com/oauth2/default",
            "client_id": "client-1",
        },
    )
    assert bad_scheme.status_code == 422

    # Link-local / private SSRF IP rejected
    bad_ssrf = isolated_app.post(
        "/api/enterprise/oidc/providers",
        headers=_auth_header(admin_a),
        json={
            "name": "MetadataSSRF",
            "issuer_url": "https://169.254.169.254/latest",
            "client_id": "client-1",
        },
    )
    assert bad_ssrf.status_code == 422

    # Invalid role in group_role_mapping rejected (cannot map to Superadmin)
    bad_role = isolated_app.post(
        "/api/enterprise/oidc/providers",
        headers=_auth_header(admin_a),
        json={
            "name": "BadRole",
            "issuer_url": "https://acme.okta.com/oauth2/default",
            "client_id": "client-1",
            "group_role_mapping": {"root": "Superadmin"},
        },
    )
    assert bad_role.status_code == 422

    # Create valid OIDC provider with client_secret
    res = isolated_app.post(
        "/api/enterprise/oidc/providers",
        headers=_auth_header(admin_a),
        json={
            "name": "Okta Corporate",
            "slug": "okta-acme",
            "issuer_url": "https://acme.okta.com/oauth2/default",
            "client_id": "okta-client-123",
            "client_secret": "super-secret-value-xyz",
            "authorization_endpoint": "https://acme.okta.com/oauth2/default/v1/authorize",
            "token_endpoint": "https://acme.okta.com/oauth2/default/v1/token",
            "jwks_uri": "https://acme.okta.com/oauth2/default/v1/keys",
            "allowed_domains": ["Acme.com"],
            "group_role_mapping": {"okta-admins": "Admin", "okta-analysts": "Analyst"},
            "default_role": "Viewer",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["has_client_secret"] is True
    assert "client_secret" not in body
    assert "encrypted_client_secret" not in body
    assert "super-secret-value-xyz" not in json.dumps(body)
    assert body["allowed_domains"] == ["acme.com"]

    provider_id = body["id"]
    db_row = isolated_db.query(models.TenantIdentityProvider).filter_by(id=provider_id).first()
    assert db_row is not None
    assert db_row.encrypted_client_secret is not None
    assert db_row.encrypted_client_secret.startswith("v1:")
    assert "super-secret-value-xyz" not in db_row.encrypted_client_secret

    # List hides secret
    list_res = isolated_app.get("/api/enterprise/oidc/providers", headers=_auth_header(admin_a))
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1
    assert list_res.json()[0]["has_client_secret"] is True
    assert "super-secret-value-xyz" not in list_res.text

    # Blank client_secret on PATCH preserves existing secret
    patch_res = isolated_app.patch(
        f"/api/enterprise/oidc/providers/{provider_id}",
        headers=_auth_header(admin_a),
        json={"name": "Okta Corporate Updated", "client_secret": ""},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["has_client_secret"] is True

    # Discovery by email domain and slug
    disc_email = isolated_app.get("/api/enterprise/oidc/discover", params={"email": "alice@acme.com"})
    assert disc_email.status_code == 200
    assert disc_email.json()["provider_id"] == provider_id
    assert disc_email.json()["slug"] == "okta-acme"

    disc_slug = isolated_app.get("/api/enterprise/oidc/discover", params={"slug": "okta-acme"})
    assert disc_slug.status_code == 200
    assert disc_slug.json()["provider_id"] == provider_id

    # Cross-tenant isolation (Admin B gets 404)
    cross_patch = isolated_app.patch(
        f"/api/enterprise/oidc/providers/{provider_id}",
        headers=_auth_header(admin_b),
        json={"name": "Hijacked"},
    )
    assert cross_patch.status_code == 404
    cross_delete = isolated_app.delete(
        f"/api/enterprise/oidc/providers/{provider_id}",
        headers=_auth_header(admin_b),
    )
    assert cross_delete.status_code == 404

    # Delete by owner admin
    del_res = isolated_app.delete(
        f"/api/enterprise/oidc/providers/{provider_id}",
        headers=_auth_header(admin_a),
    )
    assert del_res.status_code == 200


def test_oidc_token_validation_rejects_malicious_claims_and_ssrf_jwks(isolated_app, isolated_db, monkeypatch):
    """NR-5.2-A-T02: Reject bad iss, aud, exp, sig, state, nonce, alg=none, and SSRF JWKS URLs."""
    _, admin_a = _seed_tenant_user(isolated_db, tenant_name="Acme", email="admin@acme.com")
    private_key, jwks = _generate_rsa_jwk_pair("rsa-key-1")

    create_res = isolated_app.post(
        "/api/enterprise/oidc/providers",
        headers=_auth_header(admin_a),
        json={
            "name": "RSA IdP",
            "slug": "rsa-idp",
            "issuer_url": "https://idp.acme.com",
            "client_id": "dataspeak-app",
            "jwks_static_json": jwks,
            "allowed_domains": ["acme.com"],
        },
    )
    assert create_res.status_code == 201
    provider_id = create_res.json()["id"]

    auth_res = isolated_app.post(
        "/api/enterprise/oidc/authorize",
        json={"provider_id": provider_id, "redirect_uri": "https://app.dataspeak.ai/login"},
    )
    assert auth_res.status_code == 200
    state = auth_res.json()["state"]
    nonce = auth_res.json()["nonce"]

    now = datetime.now(timezone.utc)
    base_claims = {
        "iss": "https://idp.acme.com",
        "aud": "dataspeak-app",
        "sub": "user-sub-001",
        "email": "newuser@acme.com",
        "email_verified": True,
        "nonce": nonce,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
    }

    # 1. Wrong issuer
    bad_iss = jwt.encode({**base_claims, "iss": "https://evil.example.com"}, private_key, algorithm="RS256", headers={"kid": "rsa-key-1"})
    r = isolated_app.post("/api/enterprise/oidc/callback", json={"provider_id": provider_id, "state": state, "id_token": bad_iss})
    assert r.status_code == 401

    # 2. Wrong audience
    bad_aud = jwt.encode({**base_claims, "aud": "other-client"}, private_key, algorithm="RS256", headers={"kid": "rsa-key-1"})
    r = isolated_app.post("/api/enterprise/oidc/callback", json={"provider_id": provider_id, "state": state, "id_token": bad_aud})
    assert r.status_code == 401

    # 3. Expired token
    expired = jwt.encode({**base_claims, "exp": int((now - timedelta(minutes=5)).timestamp())}, private_key, algorithm="RS256", headers={"kid": "rsa-key-1"})
    r = isolated_app.post("/api/enterprise/oidc/callback", json={"provider_id": provider_id, "state": state, "id_token": expired})
    assert r.status_code == 401

    # 4. Wrong nonce
    bad_nonce = jwt.encode({**base_claims, "nonce": "tampered-nonce"}, private_key, algorithm="RS256", headers={"kid": "rsa-key-1"})
    r = isolated_app.post("/api/enterprise/oidc/callback", json={"provider_id": provider_id, "state": state, "id_token": bad_nonce})
    assert r.status_code == 401

    # 5. Tampered signature (different RSA key)
    other_key, _ = _generate_rsa_jwk_pair("rsa-key-1")
    bad_sig = jwt.encode(base_claims, other_key, algorithm="RS256", headers={"kid": "rsa-key-1"})
    r = isolated_app.post("/api/enterprise/oidc/callback", json={"provider_id": provider_id, "state": state, "id_token": bad_sig})
    assert r.status_code == 401

    # 6. alg=none rejected
    header_b64 = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    payload_b64 = base64.urlsafe_b64encode(json.dumps(base_claims).encode()).rstrip(b"=").decode()
    none_tok = f"{header_b64}.{payload_b64}."
    r = isolated_app.post("/api/enterprise/oidc/callback", json={"provider_id": provider_id, "state": state, "id_token": none_tok})
    assert r.status_code == 401

    # 7. Tampered state rejected
    r = isolated_app.post("/api/enterprise/oidc/callback", json={"provider_id": provider_id, "state": state + "tamper", "id_token": bad_iss})
    assert r.status_code == 401

    # 8. Outbound JWKS SSRF IP blocked (even if DNS resolves to 10.0.0.5)
    provider_row = isolated_db.query(models.TenantIdentityProvider).filter_by(id=provider_id).first()
    provider_row.jwks_static_json = None
    provider_row.jwks_uri = "https://internal-jwks.acme.local/keys"
    isolated_db.commit()

    import socket
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443))],
    )
    good_tok = jwt.encode(base_claims, private_key, algorithm="RS256", headers={"kid": "rsa-key-1"})
    r = isolated_app.post("/api/enterprise/oidc/callback", json={"provider_id": provider_id, "state": state, "id_token": good_tok})
    assert r.status_code == 400


def test_oidc_subject_isolation_explicit_linking_and_role_mapping(isolated_app, isolated_db):
    """NR-5.2-A-T03 & T04: Cross-tenant subject isolation, 409 link_required on email collision, explicit link, group role mapping without platform admin."""
    tenant_a, admin_a = _seed_tenant_user(isolated_db, tenant_name="Acme", email="admin@acme.com")
    _, bob_a = _seed_tenant_user(isolated_db, tenant_name="Acme", email="bob@acme.com", role="Viewer", tenant=tenant_a)
    tenant_b, admin_b = _seed_tenant_user(isolated_db, tenant_name="Beta", email="admin@beta.com")

    priv_a, jwks_a = _generate_rsa_jwk_pair("key-a")
    priv_b, jwks_b = _generate_rsa_jwk_pair("key-b")

    res_a = isolated_app.post(
        "/api/enterprise/oidc/providers",
        headers=_auth_header(admin_a),
        json={
            "name": "Acme IdP",
            "slug": "acme-idp",
            "issuer_url": "https://shared-idp.example.com",
            "client_id": "acme-client",
            "jwks_static_json": jwks_a,
            "allowed_domains": ["acme.com"],
            "group_role_mapping": {"eng-admins": "Admin", "data-analysts": "Analyst"},
            "default_role": "Viewer",
        },
    )
    assert res_a.status_code == 201
    prov_a_id = res_a.json()["id"]

    res_b = isolated_app.post(
        "/api/enterprise/oidc/providers",
        headers=_auth_header(admin_b),
        json={
            "name": "Beta IdP",
            "slug": "beta-idp",
            "issuer_url": "https://shared-idp.example.com",
            "client_id": "beta-client",
            "jwks_static_json": jwks_b,
            "allowed_domains": ["beta.com"],
        },
    )
    assert res_b.status_code == 201
    prov_b_id = res_b.json()["id"]

    now = datetime.now(timezone.utc)

    # 1. Existing local user bob@acme.com -> 409 link_required (no auto-merge!)
    auth_a1 = isolated_app.post("/api/enterprise/oidc/authorize", json={"provider_id": prov_a_id, "redirect_uri": "https://app.dataspeak.ai/cb"}).json()
    bob_id_token = jwt.encode(
        {
            "iss": "https://shared-idp.example.com",
            "aud": "acme-client",
            "sub": "sub-shared-999",
            "email": "bob@acme.com",
            "email_verified": True,
            "nonce": auth_a1["nonce"],
            "groups": ["data-analysts"],
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        priv_a,
        algorithm="RS256",
        headers={"kid": "key-a"},
    )
    cb_collision = isolated_app.post(
        "/api/enterprise/oidc/callback",
        json={"provider_id": prov_a_id, "state": auth_a1["state"], "id_token": bob_id_token},
    )
    assert cb_collision.status_code == 409
    coll_json = cb_collision.json()
    assert coll_json["link_required"] is True
    link_token = coll_json["link_token"]

    # Another user (admin_b) cannot redeem Bob's link_token
    bad_link = isolated_app.post(
        "/api/enterprise/oidc/link",
        headers=_auth_header(admin_b),
        json={"link_token": link_token},
    )
    assert bad_link.status_code == 403

    # Bob authenticates and explicitly links
    good_link = isolated_app.post(
        "/api/enterprise/oidc/link",
        headers=_auth_header(bob_a),
        json={"link_token": link_token},
    )
    assert good_link.status_code == 200
    assert good_link.json()["linked"] is True

    # Subsequent login via OIDC succeeds, syncs Analyst role, never grants is_platform_admin
    auth_a2 = isolated_app.post("/api/enterprise/oidc/authorize", json={"provider_id": prov_a_id, "redirect_uri": "https://app.dataspeak.ai/cb"}).json()
    bob_id_token_2 = jwt.encode(
        {
            "iss": "https://shared-idp.example.com",
            "aud": "acme-client",
            "sub": "sub-shared-999",
            "email": "bob@acme.com",
            "nonce": auth_a2["nonce"],
            "groups": ["data-analysts"],
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        priv_a,
        algorithm="RS256",
        headers={"kid": "key-a"},
    )
    cb_ok = isolated_app.post(
        "/api/enterprise/oidc/callback",
        json={"provider_id": prov_a_id, "state": auth_a2["state"], "id_token": bob_id_token_2},
    )
    assert cb_ok.status_code == 200
    assert cb_ok.json()["user"]["id"] == bob_a.id
    assert cb_ok.json()["user"]["role"] == "Analyst"
    assert cb_ok.json()["user"]["is_platform_admin"] is False

    # 2. Cross-tenant subject isolation: same issuer + same subject "sub-shared-999" on Tenant B's provider
    auth_b = isolated_app.post("/api/enterprise/oidc/authorize", json={"provider_id": prov_b_id, "redirect_uri": "https://app.dataspeak.ai/cb"}).json()
    beta_tok = jwt.encode(
        {
            "iss": "https://shared-idp.example.com",
            "aud": "beta-client",
            "sub": "sub-shared-999",
            "email": "carol@beta.com",
            "email_verified": True,
            "nonce": auth_b["nonce"],
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        priv_b,
        algorithm="RS256",
        headers={"kid": "key-b"},
    )
    cb_beta = isolated_app.post(
        "/api/enterprise/oidc/callback",
        json={"provider_id": prov_b_id, "state": auth_b["state"], "id_token": beta_tok},
    )
    assert cb_beta.status_code == 200
    assert cb_beta.json()["user"]["tenant_id"] == tenant_b.id
    assert cb_beta.json()["user"]["id"] != bob_a.id
    assert cb_beta.json()["user"]["email"] == "carol@beta.com"
    assert cb_beta.json()["user"]["is_platform_admin"] is False

    # 3. Disallowed domain rejected on JIT creation
    auth_a3 = isolated_app.post("/api/enterprise/oidc/authorize", json={"provider_id": prov_a_id, "redirect_uri": "https://app.dataspeak.ai/cb"}).json()
    outsider_tok = jwt.encode(
        {
            "iss": "https://shared-idp.example.com",
            "aud": "acme-client",
            "sub": "sub-outsider",
            "email": "eve@gmail.com",
            "email_verified": True,
            "nonce": auth_a3["nonce"],
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        priv_a,
        algorithm="RS256",
        headers={"kid": "key-a"},
    )
    cb_outsider = isolated_app.post(
        "/api/enterprise/oidc/callback",
        json={"provider_id": prov_a_id, "state": auth_a3["state"], "id_token": outsider_tok},
    )
    assert cb_outsider.status_code == 403


def test_scim_provisioning_deprovisioning_session_revoke_and_schedule_transfer(isolated_app, isolated_db):
    """NR-5.2-A-T05 & T06: SCIM token, idempotent user/group sync, deprovision pauses schedules/alerts & revokes JWT, transfer-owner resumes."""
    tenant_a, admin_a = _seed_tenant_user(isolated_db, tenant_name="Acme", email="admin@acme.com")
    _, successor_a = _seed_tenant_user(isolated_db, tenant_name="Acme", email="successor@acme.com", role="Developer", tenant=tenant_a)
    tenant_b, admin_b = _seed_tenant_user(isolated_db, tenant_name="Beta", email="admin@beta.com")

    # Configure OIDC provider with group mapping + HS256 secret
    prov_res = isolated_app.post(
        "/api/enterprise/oidc/providers",
        headers=_auth_header(admin_a),
        json={
            "name": "Acme Corp SSO",
            "slug": "acme-corp",
            "issuer_url": "https://sso.acme.com",
            "client_id": "acme-app",
            "client_secret": "hs256-shared-secret-at-least-32-bytes-long",
            "group_role_mapping": {"platform-devs": "Developer", "bi-analysts": "Analyst"},
            "default_role": "Viewer",
        },
    )
    assert prov_res.status_code == 201

    # Create SCIM bearer token
    tok_res = isolated_app.post(
        "/api/enterprise/scim/tokens",
        headers=_auth_header(admin_a),
        json={"name": "Okta SCIM"},
    )
    assert tok_res.status_code == 201
    tok_json = tok_res.json()
    raw_scim_token = tok_json["token"]
    assert raw_scim_token.startswith("scim_")
    assert tok_json["token_prefix"] == raw_scim_token[:12]

    scim_headers = {"Authorization": f"Bearer {raw_scim_token}"}

    # Idempotent SCIM create + replay
    scim_payload = {
        "externalId": "okta-u-100",
        "userName": "alice.scim@acme.com",
        "displayName": "Alice Scim",
        "emails": [{"value": "alice.scim@acme.com", "primary": True}],
        "active": True,
        "groups": [{"display": "bi-analysts"}],
    }
    create_1 = isolated_app.post("/api/scim/v2/Users", headers=scim_headers, json=scim_payload)
    assert create_1.status_code == 201
    alice_id = int(create_1.json()["id"])

    create_2 = isolated_app.post("/api/scim/v2/Users", headers=scim_headers, json=scim_payload)
    assert create_2.status_code == 200
    assert int(create_2.json()["id"]) == alice_id

    alice_row = isolated_db.query(models.User).filter_by(id=alice_id).first()
    assert alice_row.tenant_id == tenant_a.id
    assert alice_row.role == "Analyst"
    assert alice_row.is_platform_admin is False

    # SCIM Group sync promotes Alice to Developer (never is_platform_admin)
    grp_res = isolated_app.post(
        "/api/scim/v2/Groups",
        headers=scim_headers,
        json={"displayName": "platform-devs", "members": [{"value": str(alice_id)}]},
    )
    assert grp_res.status_code == 200
    isolated_db.refresh(alice_row)
    assert alice_row.role == "Developer"
    assert alice_row.is_platform_admin is False

    # Attach DB connection access, AnalysisSchedule, and AlertRule owned by Alice
    db_conn = models.DatabaseConnection(
        tenant_id=tenant_a.id,
        name="Warehouse",
        db_type="postgresql",
        host="db.acme.internal",
        port=5432,
        database="analytics",
        username="readonly",
    )
    isolated_db.add(db_conn)
    isolated_db.flush()
    isolated_db.add(models.UserDatabaseAccess(user_id=alice_id, database_id=db_conn.id))

    analysis = models.SavedAnalysis(
        tenant_id=tenant_a.id,
        owner_id=alice_id,
        title="Weekly Revenue",
        analysis_type="query_template",
    )
    isolated_db.add(analysis)
    isolated_db.flush()

    schedule = models.AnalysisSchedule(
        analysis_id=analysis.id,
        tenant_id=tenant_a.id,
        owner_id=alice_id,
        timezone="UTC",
        recurrence="weekly",
        is_paused=False,
    )
    isolated_db.add(schedule)

    alert_rule = models.AlertRule(
        tenant_id=tenant_a.id,
        created_by_user_id=alice_id,
        connection_id=db_conn.id,
        name="Drop Alert",
        status="active",
    )
    isolated_db.add(alert_rule)
    isolated_db.commit()
    isolated_db.refresh(schedule)
    isolated_db.refresh(alert_rule)

    # Alice has active JWT before session revocation/deprovision
    alice_headers = _auth_header(alice_row)
    me_before = isolated_app.get("/api/auth/me", headers=alice_headers)
    assert me_before.status_code == 200

    # Test manual session revocation first on successor_a
    succ_headers = _auth_header(successor_a)
    rev_res = isolated_app.post(
        f"/api/enterprise/users/{successor_a.id}/revoke-sessions",
        headers=_auth_header(admin_a),
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["token_version"] == 2
    assert isolated_app.get("/api/auth/me", headers=succ_headers).status_code == 401

    # Cross-tenant revoke rejected
    assert isolated_app.post(
        f"/api/enterprise/users/{successor_a.id}/revoke-sessions",
        headers=_auth_header(admin_b),
    ).status_code == 404

    # Deactivate Alice via SCIM PATCH active=false
    patch_deact = isolated_app.patch(
        f"/api/scim/v2/Users/{alice_id}",
        headers=scim_headers,
        json={"Operations": [{"op": "replace", "path": "active", "value": False}]},
    )
    assert patch_deact.status_code == 200
    assert patch_deact.json()["active"] is False

    isolated_db.refresh(alice_row)
    isolated_db.refresh(schedule)
    isolated_db.refresh(alert_rule)

    assert alice_row.is_active is False
    assert alice_row.token_version >= 2
    assert isolated_app.get("/api/auth/me", headers=alice_headers).status_code in (401, 403)
    assert isolated_db.query(models.UserDatabaseAccess).filter_by(user_id=alice_id).count() == 0
    assert schedule.is_paused is True
    assert schedule.pause_reason == "Owner deactivated; transfer ownership to resume"
    assert alert_rule.status == "paused"

    # Transfer schedule ownership to active successor & resume
    xfer_res = isolated_app.post(
        f"/api/enterprise/schedules/{schedule.id}/transfer-owner",
        headers=_auth_header(admin_a),
        json={"new_owner_id": successor_a.id, "resume": True},
    )
    assert xfer_res.status_code == 200
    xfer_json = xfer_res.json()
    assert xfer_json["owner_id"] == successor_a.id
    assert xfer_json["is_paused"] is False
    assert xfer_json["pause_reason"] is None
    assert xfer_json["next_run_at"] is not None

    # Cross-tenant transfer blocked
    assert isolated_app.post(
        f"/api/enterprise/schedules/{schedule.id}/transfer-owner",
        headers=_auth_header(admin_b),
        json={"new_owner_id": admin_b.id, "resume": True},
    ).status_code == 404

    # Revoke SCIM token -> subsequent SCIM call fails 401
    del_tok = isolated_app.delete(f"/api/enterprise/scim/tokens/{tok_json['id']}", headers=_auth_header(admin_a))
    assert del_tok.status_code == 200
    assert isolated_app.get("/api/scim/v2/Users", headers=scim_headers).status_code == 401


def test_break_glass_recovery_and_enforce_sso_login_block(isolated_app, isolated_db):
    """NR-5.2-A-T07: enforce_sso blocks password login (403); break-glass codes come as a long-lived
    set, each works once, a new set replaces unused codes, and expired codes fail."""
    tenant_a, admin_a = _seed_tenant_user(isolated_db, tenant_name="Acme", email="admin@acme.com", password="AdminSecret123!")
    _, member_a = _seed_tenant_user(isolated_db, tenant_name="Acme", email="member@acme.com", role="Analyst", password="MemberSecret123!", tenant=tenant_a)
    provider_body = {
        "name": "Enforced SSO",
        "slug": "enforced-sso",
        "issuer_url": "https://sso.acme.com",
        "client_id": "acme-app",
        "enforce_sso": True,
        "is_enabled": True,
    }

    # Enforce SSO is refused until an admin holds break-glass codes (no self-lockout)
    refused = isolated_app.post("/api/enterprise/oidc/providers", headers=_auth_header(admin_a), json=provider_body)
    assert refused.status_code == 409
    assert "break-glass" in refused.json()["detail"].lower()

    # Non-admin cannot generate recovery codes
    assert isolated_app.post("/api/enterprise/oidc/recovery/generate", headers=_auth_header(member_a)).status_code == 403

    # Admin generates a set of codes that last long enough to store safely
    gen_res = isolated_app.post("/api/enterprise/oidc/recovery/generate", headers=_auth_header(admin_a))
    assert gen_res.status_code == 200
    body = gen_res.json()
    codes = body["recovery_codes"]
    assert body["count"] == len(codes) == 10
    assert len(set(codes)) == 10 and all(c.startswith("dsr_") for c in codes)
    assert body["recovery_code"] == codes[0]
    expires_at = datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00"))
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    assert expires_at - datetime.now(timezone.utc) > timedelta(days=360)

    # Only hashes are stored; plaintext never in DB rows or audit logs
    stored = {r.token_hash for r in isolated_db.query(models.TenantRecoveryToken).filter_by(user_id=admin_a.id)}
    assert not (stored & set(codes))
    audit_rows = isolated_db.query(models.AuditLog).filter_by(tenant_id=tenant_a.id).all()
    for row in audit_rows:
        for code in codes:
            assert code not in json.dumps(row.details or {})

    # Now Enforce SSO can be turned on, and password login is blocked with 403
    res = isolated_app.post("/api/enterprise/oidc/providers", headers=_auth_header(admin_a), json=provider_body)
    assert res.status_code == 201
    login_blocked = isolated_app.post(
        "/api/auth/login",
        json={"email": "admin@acme.com", "password": "AdminSecret123!"},
    )
    assert login_blocked.status_code == 403

    # Redeem succeeds once
    redeem_1 = isolated_app.post(
        "/api/enterprise/oidc/recovery/redeem",
        json={"email": "admin@acme.com", "recovery_code": codes[0]},
    )
    assert redeem_1.status_code == 200
    assert redeem_1.json()["access_token"]
    assert redeem_1.json()["user"]["email"] == "admin@acme.com"
    redeemed_audit = (
        isolated_db.query(models.AuditLog)
        .filter_by(tenant_id=tenant_a.id, action="oidc.recovery_redeemed")
        .order_by(models.AuditLog.id.desc())
        .first()
    )
    assert redeemed_audit.details["remaining_codes"] == 9

    # Replay fails (single-use); another code of the set still works
    redeem_2 = isolated_app.post(
        "/api/enterprise/oidc/recovery/redeem",
        json={"email": "admin@acme.com", "recovery_code": codes[0]},
    )
    assert redeem_2.status_code == 401
    assert isolated_app.post(
        "/api/enterprise/oidc/recovery/redeem",
        json={"email": "admin@acme.com", "recovery_code": codes[1]},
    ).status_code == 200

    # A new set replaces the unused codes of the old set
    new_codes = isolated_app.post("/api/enterprise/oidc/recovery/generate", headers=_auth_header(admin_a)).json()["recovery_codes"]
    assert isolated_app.post(
        "/api/enterprise/oidc/recovery/redeem",
        json={"email": "admin@acme.com", "recovery_code": codes[2]},
    ).status_code == 401

    # Expired codes fail
    for row in isolated_db.query(models.TenantRecoveryToken).filter_by(user_id=admin_a.id, used_at=None):
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    isolated_db.commit()
    redeem_exp = isolated_app.post(
        "/api/enterprise/oidc/recovery/redeem",
        json={"email": "admin@acme.com", "recovery_code": new_codes[0]},
    )
    assert redeem_exp.status_code == 401


def test_break_glass_status_and_enforce_sso_guard_on_update(isolated_app, isolated_db, monkeypatch):
    """Turning Enforce SSO on later is guarded too; only live codes of active admins in the same
    organization count; status reports what is left; validity follows BREAK_GLASS_CODE_VALID_DAYS."""
    tenant_a, admin_a = _seed_tenant_user(isolated_db, tenant_name="Acme", email="admin@acme.com")
    _, admin_b = _seed_tenant_user(isolated_db, tenant_name="Acme", email="admin2@acme.com", tenant=tenant_a)
    _, other_admin = _seed_tenant_user(isolated_db, tenant_name="Other", email="admin@other.com")

    status_0 = isolated_app.get("/api/enterprise/oidc/recovery/status", headers=_auth_header(admin_a)).json()
    assert status_0["unused_codes"] == 0 and status_0["organization_covered"] is False

    prov = isolated_app.post(
        "/api/enterprise/oidc/providers",
        headers=_auth_header(admin_a),
        json={"name": "Acme SSO", "slug": "acme-guard", "issuer_url": "https://sso.acme.com", "client_id": "c"},
    )
    assert prov.status_code == 201
    pid = prov.json()["id"]
    patch = lambda body: isolated_app.patch(f"/api/enterprise/oidc/providers/{pid}", headers=_auth_header(admin_a), json=body)

    # Codes held by another organization's admin do not count
    isolated_app.post("/api/enterprise/oidc/recovery/generate", headers=_auth_header(other_admin))
    assert patch({"enforce_sso": True}).status_code == 409

    # Codes held by a deactivated admin do not count
    isolated_app.post("/api/enterprise/oidc/recovery/generate", headers=_auth_header(admin_b))
    admin_b.is_active = False
    isolated_db.commit()
    assert patch({"enforce_sso": True}).status_code == 409
    assert isolated_db.get(models.TenantIdentityProvider, pid).enforce_sso is False

    # Any active admin's live codes are enough
    monkeypatch.setenv("BREAK_GLASS_CODE_VALID_DAYS", "30")
    gen = isolated_app.post("/api/enterprise/oidc/recovery/generate", headers=_auth_header(admin_a)).json()
    exp = datetime.fromisoformat(gen["expires_at"].replace("Z", "+00:00"))
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    assert timedelta(days=29) < exp - datetime.now(timezone.utc) <= timedelta(days=30)
    assert patch({"enforce_sso": True}).status_code == 200

    status_1 = isolated_app.get("/api/enterprise/oidc/recovery/status", headers=_auth_header(admin_a)).json()
    assert status_1["unused_codes"] == 10 and status_1["organization_covered"] is True
    assert status_1["expires_at"] is not None

    # Already enforcing: editing other fields is not blocked even if codes later run out
    for row in isolated_db.query(models.TenantRecoveryToken).filter_by(user_id=admin_a.id):
        row.used_at = datetime.now(timezone.utc)
    isolated_db.commit()
    assert patch({"name": "Acme SSO (renamed)"}).status_code == 200
    assert isolated_app.get("/api/enterprise/oidc/recovery/status", headers=_auth_header(admin_a)).json()["organization_covered"] is False

    # Out-of-range validity settings are clamped
    monkeypatch.setenv("BREAK_GLASS_CODE_VALID_DAYS", "99999")
    from services import oidc_service
    assert oidc_service.recovery_code_valid_days() == 730
    monkeypatch.setenv("BREAK_GLASS_CODE_VALID_DAYS", "not-a-number")
    assert oidc_service.recovery_code_valid_days() == 365


def test_audit_log_redaction_search_export_and_retention_pruning(isolated_app, isolated_db):
    """NR-5.2-A-T08: Recursive secret/content redaction, tenant-scoped search, CSV/JSON export, and pruning."""
    tenant_a, admin_a = _seed_tenant_user(isolated_db, tenant_name="Acme", email="admin@acme.com")
    tenant_b, admin_b = _seed_tenant_user(isolated_db, tenant_name="Beta", email="admin@beta.com")

    # Record event with sensitive keys & credential strings
    audit_service.record_audit_event(
        db=isolated_db,
        tenant_id=tenant_a.id,
        actor_user_id=admin_a.id,
        actor_email=admin_a.email,
        action="database.connected",
        target_type="database_connection",
        target_id="42",
        ip_address="203.0.113.10",
        details={
            "db_name": "analytics",
            "client_secret": "raw-client-secret-999",
            "password": "raw-db-password-999",
            "api_key": "sk_live_secret_value_123456",
            "connection_string": "postgresql://dbuser:dbpass@db.acme.com:5432/prod",
            "nested": {
                "authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.secret.sig",
                "prompt": "Sensitive user prompt text",
                "message_body": "Private message body",
                "content": "Private content",
                "private_key": "-----BEGIN PRIVATE KEY-----",
                "note": "Auth header was Bearer supersecrettoken123 and url postgres://u:p@host/db",
            },
        },
    )

    # Record an event in Tenant B to verify isolation
    audit_service.record_audit_event(
        db=isolated_db,
        tenant_id=tenant_b.id,
        actor_user_id=admin_b.id,
        actor_email=admin_b.email,
        action="tenant.secret_event",
        target_type="tenant",
        target_id=str(tenant_b.id),
        details={"info": "beta-only-marker"},
    )

    # Search Tenant A audit logs
    search_res = isolated_app.get(
        "/api/audit-logs",
        headers=_auth_header(admin_a),
        params={"action": "database.connected", "target_type": "database_connection", "q": "analytics"},
    )
    assert search_res.status_code == 200
    data = search_res.json()
    assert data["total"] == 1
    item = data["items"][0]
    serialized = json.dumps(item)
    for leaked in (
        "raw-client-secret-999",
        "raw-db-password-999",
        "sk_live_secret_value_123456",
        "dbpass",
        "eyJhbGciOiJIUzI1NiJ9.secret.sig",
        "Sensitive user prompt text",
        "Private message body",
        "Private content",
        "BEGIN PRIVATE KEY",
        "supersecrettoken123",
    ):
        assert leaked not in serialized
    assert item["details"]["client_secret"] == "[REDACTED]"
    assert item["details"]["password"] == "[REDACTED]"
    assert item["details"]["nested"]["prompt"] == "[REDACTED]"
    assert "[REDACTED]" in item["details"]["nested"]["note"]

    # Ensure Tenant A never sees Tenant B logs
    all_a = isolated_app.get("/api/audit-logs", headers=_auth_header(admin_a)).json()
    assert "beta-only-marker" not in json.dumps(all_a)

    # Export JSON and CSV
    json_exp = isolated_app.get("/api/audit-logs/export", headers=_auth_header(admin_a), params={"format": "json"})
    assert json_exp.status_code == 200
    assert "raw-client-secret-999" not in json_exp.text
    parsed_json = json.loads(json_exp.text)
    assert len(parsed_json) >= 1

    csv_exp = isolated_app.get("/api/audit-logs/export", headers=_auth_header(admin_a), params={"format": "csv"})
    assert csv_exp.status_code == 200
    assert "raw-client-secret-999" not in csv_exp.text
    rows = list(csv.DictReader(io.StringIO(csv_exp.text)))
    assert len(rows) >= 1
    assert rows[0]["action"] == "database.connected"

    # Retention pruning validation (rejects < 7)
    bad_prune = isolated_app.post(
        "/api/audit-logs/retention/prune",
        headers=_auth_header(admin_a),
        json={"retention_days": 3},
    )
    assert bad_prune.status_code == 422

    # Insert an aged audit log entry (45 days old) and prune with retention_days=30
    old_entry = models.AuditLog(
        tenant_id=tenant_a.id,
        user_id=admin_a.id,
        actor_email=admin_a.email,
        action="legacy.old_event",
        target_type="user",
        target_id="1",
        timestamp=(datetime.now(timezone.utc) - timedelta(days=45)).replace(tzinfo=None),
    )
    isolated_db.add(old_entry)
    isolated_db.commit()

    prune_res = isolated_app.post(
        "/api/audit-logs/retention/prune",
        headers=_auth_header(admin_a),
        json={"retention_days": 30},
    )
    assert prune_res.status_code == 200
    assert prune_res.json()["deleted_count"] == 1
    assert prune_res.json()["retention_days"] == 30

    # Recent log and audit.retention_pruned remain
    remaining_actions = {
        r["action"]
        for r in isolated_app.get("/api/audit-logs", headers=_auth_header(admin_a)).json()["items"]
    }
    assert "database.connected" in remaining_actions
    assert "audit.retention_pruned" in remaining_actions
    assert "legacy.old_event" not in remaining_actions


def test_oidc_hs256_client_secret_and_tenant_user_audit_wiring(isolated_app, isolated_db):
    """Verify HS256 OIDC verification with decrypted client_secret, SCIM DELETE/PUT/filter, and tenants/users audit wiring."""
    tenant_a, admin_a = _seed_tenant_user(
        isolated_db, tenant_name="Acme", email="admin@acme.com", password="OldPassword123!"
    )
    _, dev_a = _seed_tenant_user(
        isolated_db, tenant_name="Acme", email="dev@acme.com", role="Developer", password="DevPassword123!", tenant=tenant_a
    )
    _, temp_a = _seed_tenant_user(
        isolated_db, tenant_name="Acme", email="temp@acme.com", role="Viewer", password="TempPassword123!", tenant=tenant_a
    )

    # 1. HS256 OIDC callback using encrypted client_secret
    shared_secret = "hs256-test-secret-minimum-32-bytes-123456"
    prov = isolated_app.post(
        "/api/enterprise/oidc/providers",
        headers=_auth_header(admin_a),
        json={
            "name": "Symmetric SSO",
            "slug": "sym-sso",
            "issuer_url": "https://sym.acme.com",
            "client_id": "sym-client",
            "client_secret": shared_secret,
            "allowed_domains": ["acme.com"],
            "group_role_mapping": {"analysts": "Analyst"},
            "default_role": "Viewer",
        },
    ).json()
    auth_req = isolated_app.post(
        "/api/enterprise/oidc/authorize",
        json={"provider_id": prov["id"], "redirect_uri": "https://app.dataspeak.ai/cb"},
    ).json()
    now = datetime.now(timezone.utc)
    hs_tok = jwt.encode(
        {
            "iss": "https://sym.acme.com",
            "aud": "sym-client",
            "sub": "sym-sub-1",
            "email": "symuser@acme.com",
            "email_verified": True,
            "nonce": auth_req["nonce"],
            "groups": ["analysts"],
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        shared_secret,
        algorithm="HS256",
    )
    cb = isolated_app.post(
        "/api/enterprise/oidc/callback",
        json={"provider_id": prov["id"], "state": auth_req["state"], "id_token": hs_tok},
    )
    assert cb.status_code == 200
    assert cb.json()["user"]["role"] == "Analyst"
    assert cb.json()["user"]["is_platform_admin"] is False

    # 2. Password login, change-password, and reset-password audit events (without leaking secrets)
    login_res = isolated_app.post(
        "/api/auth/login",
        json={"email": "admin@acme.com", "password": "OldPassword123!"},
    )
    assert login_res.status_code == 200

    chg_res = isolated_app.post(
        "/api/auth/change-password",
        headers=_auth_header(admin_a),
        json={"current_password": "OldPassword123!", "new_password": "NewPassword456!"},
    )
    assert chg_res.status_code == 200

    from routers.users import OTP_PURPOSE_RESET_PASSWORD, build_otp_record_code

    isolated_db.add(
        models.PasswordResetOTP(
            email="admin@acme.com",
            otp_code=build_otp_record_code(OTP_PURPOSE_RESET_PASSWORD, "admin@acme.com", "654321"),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        )
    )
    isolated_db.commit()
    rst_res = isolated_app.post(
        "/api/auth/reset-password",
        json={"email": "admin@acme.com", "otp_code": "654321", "new_password": "ResetPassword789!"},
    )
    assert rst_res.status_code == 200
    isolated_db.refresh(admin_a)

    # 3. Tenant invite, deactivate via PATCH /api/tenant/members/{id}, and remove
    inv_res = isolated_app.post(
        "/api/tenant/invite",
        headers=_auth_header(admin_a),
        json={"email": "invited@acme.com", "role": "Viewer"},
    )
    assert inv_res.status_code == 200

    db_conn = models.DatabaseConnection(
        tenant_id=tenant_a.id,
        name="SalesDB",
        db_type="postgresql",
        host="db.acme.internal",
        port=5432,
        database="sales",
        username="ro",
    )
    isolated_db.add(db_conn)
    isolated_db.flush()
    isolated_db.add(models.UserDatabaseAccess(user_id=dev_a.id, database_id=db_conn.id))
    analysis = models.SavedAnalysis(
        tenant_id=tenant_a.id, owner_id=dev_a.id, title="Sales", analysis_type="query_template"
    )
    isolated_db.add(analysis)
    isolated_db.flush()
    sched = models.AnalysisSchedule(
        analysis_id=analysis.id, tenant_id=tenant_a.id, owner_id=dev_a.id, timezone="UTC", recurrence="daily"
    )
    isolated_db.add(sched)
    isolated_db.commit()

    dev_headers = _auth_header(dev_a)
    deact_res = isolated_app.patch(
        f"/api/tenant/members/{dev_a.id}",
        headers=_auth_header(admin_a),
        json={"is_active": False},
    )
    assert deact_res.status_code == 200
    isolated_db.refresh(sched)
    assert sched.is_paused is True
    assert isolated_app.get("/api/auth/me", headers=dev_headers).status_code in (401, 403)
    assert isolated_db.query(models.UserDatabaseAccess).filter_by(user_id=dev_a.id).count() == 0

    rem_res = isolated_app.delete(
        f"/api/tenant/members/{temp_a.id}",
        headers=_auth_header(admin_a),
    )
    assert rem_res.status_code == 200

    # 4. SCIM GET filter, PUT, DELETE, Groups list
    scim_tok = isolated_app.post(
        "/api/enterprise/scim/tokens",
        headers=_auth_header(admin_a),
        json={"name": "Entra"},
    ).json()["token"]
    scim_h = {"Authorization": f"Bearer {scim_tok}"}

    scim_u = isolated_app.post(
        "/api/scim/v2/Users",
        headers=scim_h,
        json={"externalId": "ext-9", "userName": "scimdel@acme.com", "displayName": "Scim Del"},
    ).json()
    filtered = isolated_app.get(
        "/api/scim/v2/Users",
        headers=scim_h,
        params={"filter": 'userName eq "scimdel@acme.com"'},
    )
    assert filtered.status_code == 200
    assert filtered.json()["totalResults"] == 1

    put_res = isolated_app.put(
        f"/api/scim/v2/Users/{scim_u['id']}",
        headers=scim_h,
        json={"externalId": "ext-9", "userName": "scimdel@acme.com", "displayName": "Scim Updated", "active": True},
    )
    assert put_res.status_code == 200
    assert put_res.json()["displayName"] == "Scim Updated"

    groups_list = isolated_app.get("/api/scim/v2/Groups", headers=scim_h)
    assert groups_list.status_code == 200
    assert groups_list.json()["totalResults"] >= 1

    del_res = isolated_app.delete(f"/api/scim/v2/Users/{scim_u['id']}", headers=scim_h)
    assert del_res.status_code == 204

    # Verify audit trail captured all events without leaking passwords/OTPs
    logs_dump = json.dumps(isolated_app.get("/api/audit-logs", headers=_auth_header(admin_a)).json())
    for action_name in (
        "auth.login",
        "auth.password_changed",
        "auth.password_reset",
        "tenant.member_invited",
        "user.deprovisioned",
        "tenant.member_removed",
    ):
        assert action_name in logs_dump
    for secret_str in ("OldPassword123!", "NewPassword456!", "ResetPassword789!", "654321", shared_secret):
        assert secret_str not in logs_dump


def test_alembic_019_upgrade_and_downgrade_idempotent(tmp_path):
    """Verify 019_enterprise_identity_audit upgrades from 018 schema, downgrades cleanly, and upgrades idempotently."""
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect, text

    db_file = tmp_path / "mig_019.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_engine(db_url)

    # Create pre-019 minimal tables (tenants, users, database_connections, audit_logs without 019 columns)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE tenants (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL)"))
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR NOT NULL, tenant_id INTEGER)"))
        conn.execute(text(
            "CREATE TABLE audit_logs (id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL, user_id INTEGER, "
            "action VARCHAR(255) NOT NULL, ip_address VARCHAR(50), details JSON, timestamp DATETIME)"
        ))

    backend_dir = Path(__file__).parent.parent / "backend"
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.stamp(cfg, "018_schema_quality_monitoring")
    command.upgrade(cfg, "head")

    insp = inspect(engine)
    tables = set(insp.get_table_names())
    assert {
        "tenant_identity_providers",
        "external_identity_links",
        "scim_tokens",
        "tenant_recovery_tokens",
    }.issubset(tables)
    user_cols = {c["name"] for c in insp.get_columns("users")}
    assert "scim_external_id" in user_cols
    audit_cols = {c["name"] for c in insp.get_columns("audit_logs")}
    assert {"actor_email", "target_type", "target_id"}.issubset(audit_cols)
    audit_indexes = {i["name"] for i in insp.get_indexes("audit_logs")}
    assert {"idx_audit_tenant_ts", "idx_audit_tenant_action", "ix_audit_logs_target_type"}.issubset(audit_indexes)

    # Downgrade back to 018
    command.downgrade(cfg, "018_schema_quality_monitoring")
    insp_after_down = inspect(engine)
    tables_after_down = set(insp_after_down.get_table_names())
    assert "tenant_identity_providers" not in tables_after_down
    assert "scim_tokens" not in tables_after_down
    assert "scim_external_id" not in {c["name"] for c in insp_after_down.get_columns("users")}
    assert "target_type" not in {c["name"] for c in insp_after_down.get_columns("audit_logs")}

    # Upgrade again to head
    command.upgrade(cfg, "head")
    assert "tenant_identity_providers" in set(inspect(engine).get_table_names())
    engine.dispose()


def test_github_login_blocked_when_enforce_sso_and_oidc_code_exchange_invalid_json(
    isolated_app, isolated_db, monkeypatch
):
    """Verify GitHub OAuth cannot bypass enforce_sso=True and invalid token_endpoint JSON returns 502."""
    import os
    import socket
    from types import SimpleNamespace
    import requests as req_lib

    tenant_a, admin_a = _seed_tenant_user(
        isolated_db, tenant_name="Acme", email="ghuser@acme.com", password="Password123!"
    )
    private_key, jwks = _generate_rsa_jwk_pair("code-ex-key")
    # Enforce SSO needs an admin holding break-glass codes first
    assert isolated_app.post("/api/enterprise/oidc/recovery/generate", headers=_auth_header(admin_a)).status_code == 200

    prov = isolated_app.post(
        "/api/enterprise/oidc/providers",
        headers=_auth_header(admin_a),
        json={
            "name": "Acme SSO",
            "slug": "acme-gh-block",
            "issuer_url": "https://sso.acme.com",
            "client_id": "acme-client",
            "client_secret": "client-secret-value",
            "token_endpoint": "https://sso.acme.com/oauth/token",
            "jwks_static_json": jwks,
            "enforce_sso": True,
            "is_enabled": True,
        },
    ).json()

    monkeypatch.setenv("GITHUB_CLIENT_ID", "gh-id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "gh-secret")

    def fake_gh_post(url, *args, **kwargs):
        if "github.com" in url:
            return SimpleNamespace(status_code=200, json=lambda: {"access_token": "gh-tok"})
        raise AssertionError(f"Unexpected URL {url}")

    def fake_gh_get(url, *args, **kwargs):
        if "api.github.com/user" in url:
            return SimpleNamespace(status_code=200, json=lambda: {"email": "ghuser@acme.com", "name": "GH User"})
        raise AssertionError(f"Unexpected URL {url}")

    monkeypatch.setattr(req_lib, "post", fake_gh_post)
    monkeypatch.setattr(req_lib, "get", fake_gh_get)

    gh_res = isolated_app.post("/api/auth/github-login", json={"code": "gh-auth-code"})
    assert gh_res.status_code == 403
    assert "SSO is enforced" in gh_res.json()["detail"]

    logs = isolated_app.get(
        "/api/audit-logs",
        headers=_auth_header(admin_a),
        params={"action": "auth.login_blocked_sso_enforced"},
    ).json()
    assert logs["total"] == 1
    assert logs["items"][0]["details"]["method"] == "github"

    # Now test OIDC authorization code exchange returning invalid JSON -> 502 (not 500)
    auth_req = isolated_app.post(
        "/api/enterprise/oidc/authorize",
        json={"provider_id": prov["id"], "redirect_uri": "https://app.dataspeak.ai/login"},
    ).json()

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )

    def fake_bad_json_post(url, *args, **kwargs):
        def raise_val_err():
            raise ValueError("Expecting value: line 1 column 1")
        return SimpleNamespace(status_code=200, json=raise_val_err)

    monkeypatch.setattr(req_lib, "post", fake_bad_json_post)

    cb_bad = isolated_app.post(
        "/api/enterprise/oidc/callback",
        json={
            "provider_id": prov["id"],
            "state": auth_req["state"],
            "code": "oidc-code-123",
            "redirect_uri": "https://app.dataspeak.ai/login",
        },
    )
    assert cb_bad.status_code == 502
    assert "invalid JSON" in cb_bad.json()["detail"]
    assert os.getenv("GITHUB_CLIENT_ID") == "gh-id"



