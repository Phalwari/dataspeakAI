"""
QA 2026-12-10 M9: the dashboard's widget live preview runs in a srcdoc iframe
without allow-same-origin. Its requests therefore carry "Origin: null", so it uses a
dashboard-minted preview session instead of the public origin-checked handshake.

These tests pin that:
- only an authenticated key manager of the owning tenant can mint a preview session;
- a preview token is accepted only from the opaque "null" origin;
- the public /api/widget/session handshake still rejects "Origin: null";
- ordinary visitor tokens never gain the preview exemption.
"""

import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import auth
import models
from database import Base, get_db
from main import app
from services.widget_session_service import (
    PREVIEW_ORIGIN,
    create_widget_session_token,
    is_session_origin_allowed,
    verify_widget_session_token,
)

ALLOWED = "https://acme-store.com"


@pytest.fixture
def env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = Session()
    db.add_all([
        models.Tenant(id=1, name="Acme Corp"),
        models.Tenant(id=2, name="Beta Ltd"),
    ])
    db.add_all([
        models.User(id=1, tenant_id=1, email="alice@acme.com", full_name="Alice",
                    hashed_password=auth.get_password_hash("Secret123!"), role="Admin", is_verified=True),
        models.User(id=2, tenant_id=2, email="bob@beta.com", full_name="Bob",
                    hashed_password=auth.get_password_hash("Secret123!"), role="Admin", is_verified=True),
        models.User(id=3, tenant_id=1, email="vic@acme.com", full_name="Vic",
                    hashed_password=auth.get_password_hash("Secret123!"), role="Viewer", is_verified=True),
    ])
    db.commit()

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    h1 = {"Authorization": f"Bearer {auth.create_access_token({'sub': 'alice@acme.com'})}"}
    h2 = {"Authorization": f"Bearer {auth.create_access_token({'sub': 'bob@beta.com'})}"}
    hv = {"Authorization": f"Bearer {auth.create_access_token({'sub': 'vic@acme.com'})}"}
    resp = client.post("/api/keys/widget", json={"name": "Acme", "allowed_origins": [ALLOWED]}, headers=h1)
    assert resp.status_code == 200, resp.text
    key = resp.json()
    yield {"db": db, "client": client, "h1": h1, "h2": h2, "hv": hv, "key": key}
    db.close()
    app.dependency_overrides.clear()


def _mint(env, headers=None):
    return env["client"].post(
        f"/api/keys/widget/{env['key']['id']}/preview-session",
        headers=headers or env["h1"],
    )


def test_preview_session_is_bound_to_null_origin_and_short_lived(env):
    resp = _mint(env)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["expires_in"] == 30 * 60
    assert data["tenant_id"] == 1
    assert data["continuity_token"] is None

    claims = verify_widget_session_token(data["session_token"], expected_origin=PREVIEW_ORIGIN)
    assert claims["preview"] is True
    assert claims["origin"] == "null"
    assert claims["public_key"] == env["key"]["public_key"]

    conv = env["db"].get(models.Conversation, data["conversation_id"])
    assert conv.tenant_id == 1 and conv.platform == "widget"


def test_preview_session_requires_owning_key_manager(env):
    assert env["client"].post(f"/api/keys/widget/{env['key']['id']}/preview-session").status_code == 401
    assert _mint(env, env["h2"]).status_code == 404  # other tenant's key
    assert _mint(env, env["hv"]).status_code == 403  # viewer cannot manage keys

    env["client"].put(f"/api/keys/widget/{env['key']['id']}/revoke", headers=env["h1"])
    assert _mint(env).status_code == 403  # disabled key


def test_public_handshake_still_rejects_null_origin(env):
    resp = env["client"].post(
        "/api/widget/session",
        json={"public_key": env["key"]["public_key"]},
        headers={"Origin": "null"},
    )
    assert resp.status_code == 403


def test_widget_chat_accepts_preview_token_only_from_null_origin(env):
    token = _mint(env).json()["session_token"]
    body = {"query": "hello", "session_token": token, "conversation_id": 999999}

    # Passes the origin checks and stops at the later conversation-switch guard.
    resp = env["client"].post("/api/widget/chat", json=body, headers={"Origin": "null"})
    assert resp.status_code == 403
    assert "Conversation ID mismatch" in resp.json()["detail"]

    # The same token from a real site is an origin mismatch.
    resp = env["client"].post("/api/widget/chat", json=body, headers={"Origin": ALLOWED})
    assert resp.status_code == 403
    assert "Origin mismatch" in resp.json()["detail"]


def test_widget_config_honours_preview_token_from_null_origin(env):
    pub = env["key"]["public_key"]
    token = _mint(env).json()["session_token"]
    client = env["client"]

    assert client.get(f"/api/widget/config?key={pub}", headers={"Origin": "null"}).status_code == 403
    ok = client.get(
        f"/api/widget/config?key={pub}",
        headers={"Origin": "null", "Authorization": f"Bearer {token}"},
    )
    assert ok.status_code == 200


def test_session_origin_helper_never_exempts_visitor_tokens():
    visitor = {"origin": ALLOWED}
    forged = {"origin": ALLOWED, "preview": True}  # preview flag but bound to a real origin
    preview = {"origin": "null", "preview": True}

    assert is_session_origin_allowed(ALLOWED, visitor, [ALLOWED]) is True
    assert is_session_origin_allowed("null", visitor, [ALLOWED]) is False
    assert is_session_origin_allowed("null", forged, [ALLOWED]) is False
    assert is_session_origin_allowed("https://evil.example", preview, [ALLOWED]) is False
    assert is_session_origin_allowed("null", preview, [ALLOWED]) is True
    assert is_session_origin_allowed("null", None, [ALLOWED]) is False

    # A token minted without the preview flag is never treated as one.
    token = create_widget_session_token(
        tenant_id=1, public_key="pk_live_x", origin="null", conversation_id=1
    )
    claims = verify_widget_session_token(token)
    assert "preview" not in claims
    assert is_session_origin_allowed("null", claims, [ALLOWED]) is False
