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
