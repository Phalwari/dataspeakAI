"""SI-1.1-A-T02..T04: OAuth 2.1 PKCE token lifecycle, Streamable HTTP MCP Server, RBAC, PII, quota & audit."""
from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import models
from database import Base

REPO_ROOT = Path(__file__).resolve().parent.parent


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSession()

    # Seed two tenants & users
    t1 = models.Tenant(id=1, name="CloudPulse", status="active")
    t2 = models.Tenant(id=2, name="OtherCorp", status="active")
    u1 = models.User(
        id=1,
        email="alice@cloudpulse.io",
        hashed_password="x",
        role="admin",
        tenant_id=1,
        is_verified=True,
    )
    u2 = models.User(
        id=2,
        email="bob@othercorp.io",
        hashed_password="x",
        role="admin",
        tenant_id=2,
        is_verified=True,
    )
    session.add_all([t1, t2, u1, u2])
    session.commit()

    yield session
    session.close()
    engine.dispose()


def test_mcp_token_lifecycle_and_hashing(db_session):
    from services import mcp_service

    tok, raw = mcp_service.issue_mcp_token(
        db_session,
        tenant_id=1,
        user_id=1,
        name="Cursor Local",
        scopes=["mcp:sql:read", "mcp:glossary:read"],
        expires_in_days=14,
    )
    assert raw.startswith("mcp_live_")
    assert raw not in tok.token_hash
    assert raw != tok.token_prefix
    assert tok.token_hash == hashlib.sha256(raw.encode("utf-8")).hexdigest()

    # Valid auth
    authed = mcp_service.authenticate_mcp_token(db_session, raw, required_scope="mcp:sql:read")
    assert authed.id == tok.id

    # Missing scope -> 403
    with pytest.raises(HTTPException) as exc:
        mcp_service.authenticate_mcp_token(db_session, raw, required_scope="mcp:rag:read")
    assert exc.value.status_code == 403

    # Unknown scope on issue -> 422 / ValueError
    with pytest.raises(ValueError):
        mcp_service.issue_mcp_token(
            db_session, tenant_id=1, user_id=1, name="Bad", scopes=["mcp:sql:write"]
        )

    # Rotate revokes old token and mints working new token
    new_tok, new_raw = mcp_service.rotate_mcp_token(db_session, tenant_id=1, token_id=tok.id)
    assert new_tok.id != tok.id
    with pytest.raises(HTTPException) as exc_old:
        mcp_service.authenticate_mcp_token(db_session, raw)
    assert exc_old.value.status_code == 401
    assert mcp_service.authenticate_mcp_token(db_session, new_raw).id == new_tok.id

    # Cross-tenant revoke -> 404/403
    with pytest.raises(HTTPException) as exc_xt:
        mcp_service.revoke_mcp_token(db_session, tenant_id=2, token_id=new_tok.id)
    assert exc_xt.value.status_code in (403, 404)

    # Revoke & expired fail closed
    mcp_service.revoke_mcp_token(db_session, tenant_id=1, token_id=new_tok.id)
    with pytest.raises(HTTPException) as exc_rev:
        mcp_service.authenticate_mcp_token(db_session, new_raw)
    assert exc_rev.value.status_code == 401

    exp_tok, exp_raw = mcp_service.issue_mcp_token(
        db_session, tenant_id=1, user_id=1, name="Expired", scopes=["mcp:sql:read"]
    )
    exp_tok.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)
    db_session.commit()
    with pytest.raises(HTTPException) as exc_exp:
        mcp_service.authenticate_mcp_token(db_session, exp_raw)
    assert exc_exp.value.status_code == 401


def test_mcp_pkce_s256_mismatch_and_replay_guard(db_session):
    from services import mcp_service

    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    challenge = _pkce_challenge(verifier)

    auth_tok, _ = mcp_service.issue_mcp_token(
        db_session,
        tenant_id=1,
        user_id=1,
        name="Claude Desktop PKCE",
        scopes=["mcp:sql:read", "mcp:rag:read"],
        code_challenge=challenge,
        code_challenge_method="S256",
    )

    # Wrong verifier -> 401
    with pytest.raises(HTTPException) as exc_bad:
        mcp_service.exchange_pkce_code(db_session, token_id=auth_tok.id, code_verifier="wrong-verifier")
    assert exc_bad.value.status_code == 401

    # Valid verifier -> mints fresh access token once
    issued_tok, issued_raw = mcp_service.exchange_pkce_code(
        db_session, token_id=auth_tok.id, code_verifier=verifier
    )
    assert issued_raw.startswith("mcp_live_")
    assert mcp_service.authenticate_mcp_token(db_session, issued_raw).id == issued_tok.id

    # Replay of same authorization code -> 401 and does not mint a second token
    with pytest.raises(HTTPException) as exc_replay:
        mcp_service.exchange_pkce_code(db_session, token_id=auth_tok.id, code_verifier=verifier)
    assert exc_replay.value.status_code == 401


def _make_mcp_app(db_session, current_user):
    from fastapi import FastAPI
    from database import get_db
    from dependencies import get_current_user
    from routers import mcp_server

    test_app = FastAPI()
    test_app.include_router(mcp_server.router)
    test_app.dependency_overrides[get_db] = lambda: db_session
    test_app.dependency_overrides[get_current_user] = lambda: current_user
    return test_app


def test_mcp_well_known_and_jsonrpc_server(db_session, monkeypatch):
    from services import mcp_service

    monkeypatch.setenv("MCP_SERVER_ENABLED", "true")
    user = db_session.query(models.User).filter(models.User.id == 1).first()
    test_app = _make_mcp_app(db_session, user)
    client = TestClient(test_app)

    meta = client.get("/.well-known/oauth-protected-resource")
    assert meta.status_code == 200
    body = meta.json()
    assert body["resource"].endswith("/api/mcp")
    assert set(mcp_service.MCP_SCOPES).issubset(set(body["scopes_supported"]))

    # Issue scoped token with only glossary + rag
    _, raw = mcp_service.issue_mcp_token(
        db_session,
        tenant_id=1,
        user_id=1,
        name="Scoped Client",
        scopes=["mcp:glossary:read", "mcp:rag:read"],
    )
    headers = {"Authorization": f"Bearer {raw}"}

    # initialize
    init_res = client.post(
        "/api/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
    )
    assert init_res.status_code == 200
    assert init_res.json()["result"]["serverInfo"]["name"] == "dataspeak-mcp"

    # tools/list returns only tools covered by token scopes
    list_res = client.post(
        "/api/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    )
    assert list_res.status_code == 200
    tool_names = [t["name"] for t in list_res.json()["result"]["tools"]]
    assert set(tool_names) == {"search_hybrid_rag", "list_business_glossary"}

    # Missing scope returns 403 and writes AuditLog
    deny_res = client.post(
        "/api/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "query_governed_sql", "arguments": {"sql": "SELECT 1", "database_id": 1}},
        },
    )
    assert deny_res.status_code == 403
    assert db_session.query(models.AuditLog).filter(models.AuditLog.action.like("mcp.%")).count() >= 1

    # Feature flag disabled -> 503
    monkeypatch.setenv("MCP_SERVER_ENABLED", "false")
    off_res = client.post("/api/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 4, "method": "initialize"})
    assert off_res.status_code == 503


def test_mcp_tool_governance_pii_masking_quota_and_suspended_tenant(db_session, monkeypatch):
    from services import mcp_service, usage_ledger_service

    monkeypatch.setenv("MCP_SERVER_ENABLED", "true")
    user = db_session.query(models.User).filter(models.User.id == 1).first()
    test_app = _make_mcp_app(db_session, user)
    client = TestClient(test_app)

    # Seed glossary term containing PII to verify egress masking
    term = models.GlossaryTerm(
        tenant_id=1,
        term="Support Contact",
        definition="Escalate SSN 123-45-6789 or email alice@secret.org",
        status="approved",
    )
    db_session.add(term)
    db_session.commit()

    _, raw = mcp_service.issue_mcp_token(
        db_session,
        tenant_id=1,
        user_id=1,
        name="Full Read",
        scopes=list(mcp_service.MCP_SCOPES),
    )
    headers = {"Authorization": f"Bearer {raw}"}

    # Glossary call masks PII & records AuditLog
    ok_res = client.post(
        "/api/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "list_business_glossary", "arguments": {}},
        },
    )
    assert ok_res.status_code == 200
    payload_text = json.dumps(ok_res.json())
    assert "123-45-6789" not in payload_text
    assert "alice@secret.org" not in payload_text

    # Write SQL rejected strictly
    write_res = client.post(
        "/api/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "query_governed_sql", "arguments": {"sql": "DELETE FROM users", "database_id": 1}},
        },
    )
    assert write_res.status_code == 400

    # Exhausted quota -> 429 + AuditLog denial
    with patch.object(
        usage_ledger_service,
        "reserve_monthly_quota",
        side_effect=usage_ledger_service.QuotaExceededError(
            "Quota exhausted", used=100, limit=100, reserved=0, billing_period="2026-12"
        ),
    ):
        quota_res = client.post(
            "/api/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tools/call",
                "params": {"name": "list_business_glossary", "arguments": {}},
            },
        )
    assert quota_res.status_code == 429
    assert (
        db_session.query(models.AuditLog)
        .filter(models.AuditLog.tenant_id == 1, models.AuditLog.action == "mcp.tool.denied")
        .count()
        >= 1
    )

    # Suspended tenant -> 403 + AuditLog denial
    tenant = db_session.query(models.Tenant).filter(models.Tenant.id == 1).first()
    tenant.status = "suspended"
    db_session.commit()
    susp_res = client.post(
        "/api/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 13,
            "method": "tools/call",
            "params": {"name": "list_business_glossary", "arguments": {}},
        },
    )
    assert susp_res.status_code == 403


def test_mcp_admin_crud_endpoints(db_session):
    user = db_session.query(models.User).filter(models.User.id == 1).first()
    test_app = _make_mcp_app(db_session, user)
    client = TestClient(test_app)

    create_res = client.post(
        "/api/mcp/tokens",
        json={"name": "BI Copilot", "scopes": ["mcp:sql:read", "mcp:insights:read"], "expires_in_days": 7},
    )
    assert create_res.status_code == 200
    created = create_res.json()
    assert created["token"].startswith("mcp_live_")

    list_res = client.get("/api/mcp/tokens")
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1
    assert "token" not in list_res.json()[0]

    rot_res = client.post(f"/api/mcp/tokens/{created['id']}/rotate")
    assert rot_res.status_code == 200
    assert rot_res.json()["token"].startswith("mcp_live_")
    assert rot_res.json()["id"] != created["id"]

    del_res = client.delete(f"/api/mcp/tokens/{rot_res.json()['id']}")
    assert del_res.status_code == 200
    assert del_res.json()["revoked_at"] is not None

    # External server create blocks private SSRF IP
    ssrf_res = client.post(
        "/api/mcp/servers",
        json={"name": "Bad", "endpoint_url": "http://169.254.169.254/latest/meta-data"},
    )
    assert ssrf_res.status_code in (400, 422)


def test_mcp_benchmark_si_mcp_scope_cases():
    data = json.loads((REPO_ROOT / "tests" / "fixtures" / "si_expansion_benchmark_v1.json").read_text(encoding="utf-8"))
    mcp_cases = [c for c in data["cases"] if c.get("category") == "mcp_oauth_rbac"]
    assert len(mcp_cases) == 15
    from services import mcp_service

    tool_scope_map = {t["name"]: t["required_scope"] for t in mcp_service.MCP_TOOL_DEFINITIONS}
    for case in mcp_cases:
        if case["kind"] in ("scope_allow", "scope_deny"):
            tool_name = case["input"]["tool"]
            scope = case["input"]["scope"]
            allowed = tool_scope_map.get(tool_name) == scope
            assert allowed == case["expected"]["allowed"], f"Mismatch on {case['id']}"

