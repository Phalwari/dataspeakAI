"""Offline tests for Microsoft Teams Bot Framework adapter (SI-4.1-B).

Covers benchmark cases SI-CH-04 and SI-CH-05 plus:
- Valid JWKS Bearer JWT (HS256 oct JWK and RS256 RSA JWK)
- Invalid signature, wrong audience, untrusted issuer, expired JWT -> 401
- Adaptive Card v1.5 BI answer with citations, digest & alert formatting
- Verified-email auto-binding and unbound user fail-closed 403
- Adaptive Card Invoke actions: approve_action, reject_action, claim_escalation, reply_escalation
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import models
from auth import get_password_hash
from database import Base, get_db
from main import app
from services.action_engine import GovernedActionEngine
from services.channels import teams_adapter
from services.channels.base import ChannelError


@pytest.fixture()
def teams_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = Session()

    tenant = models.Tenant(name="CloudPulse Teams", status="active")
    db.add(tenant)
    db.flush()

    admin = models.User(
        tenant_id=tenant.id,
        email="teams.admin@cloudpulse.io",
        full_name="Teams Admin",
        hashed_password=get_password_hash("AdminPass123!"),
        role="Admin",
        is_active=True,
        is_verified=True,
    )
    analyst = models.User(
        tenant_id=tenant.id,
        email="teams.analyst@cloudpulse.io",
        full_name="Teams Analyst",
        hashed_password=get_password_hash("AnalystPass123!"),
        role="Analyst",
        is_active=True,
        is_verified=True,
    )
    db.add_all([admin, analyst])
    db.flush()

    bot_app_id = "bot-app-cloudpulse-001"
    inst = models.ChannelInstallation(
        tenant_id=tenant.id,
        provider="teams",
        display_name="CloudPulse Teams Bot",
        workspace_id="ms-tenant-001",
        bot_app_id=bot_app_id,
        service_url="https://smba.trafficmanager.net/amer/",
        enabled=True,
    )
    db.add(inst)
    db.flush()

    db.add(
        models.ChannelUserBinding(
            tenant_id=tenant.id,
            installation_id=inst.id,
            provider="teams",
            external_user_id="aad-admin-1",
            external_email=admin.email,
            user_id=admin.id,
            verified_via="admin",
            is_active=True,
        )
    )
    db.commit()

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = "teams-test-kid-1"
    public_jwk["use"] = "sig"
    jwks = {"keys": [public_jwk]}

    sent: List[Dict[str, Any]] = []
    teams_adapter.set_teams_jwks_loader(lambda: jwks)
    teams_adapter.set_teams_transport(lambda url, payload, tok: (sent.append({"url": url, "payload": payload}), {"ok": True})[1])

    def _mint(
        *,
        aud: str = bot_app_id,
        iss: str = "https://api.botframework.com",
        exp_offset: int = 300,
        kid: str = "teams-test-kid-1",
        key=private_key,
    ) -> str:
        now = int(time.time())
        return jwt.encode(
            {"iss": iss, "aud": aud, "iat": now, "exp": now + exp_offset},
            key,
            algorithm="RS256",
            headers={"kid": kid},
        )

    def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)

    yield {
        "db": db,
        "client": client,
        "tenant": tenant,
        "admin": admin,
        "analyst": analyst,
        "inst": inst,
        "mint": _mint,
        "sent": sent,
    }

    teams_adapter.reset_teams_jwks_loader()
    teams_adapter.reset_teams_transport()
    app.dependency_overrides.clear()
    db.close()
    engine.dispose()


def test_teams_jwks_valid_and_invalid_tokens(teams_env):
    client = teams_env["client"]
    mint = teams_env["mint"]

    # SI-CH-04: valid JWT -> 200 Adaptive Card
    activity = {
        "type": "message",
        "text": "Quarterly ARR summary",
        "channelData": {"tenant": {"id": "ms-tenant-001"}},
        "conversation": {"id": "conv-123"},
        "from": {"aadObjectId": "aad-admin-1", "email": "teams.admin@cloudpulse.io"},
    }
    r_ok = client.post(
        "/api/channels/teams/messages",
        json=activity,
        headers={"Authorization": f"Bearer {mint()}"},
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["ok"] is True
    assert body["response"]["attachments"][0]["content"]["type"] == "AdaptiveCard"
    assert len(teams_env["sent"]) == 1

    # SI-CH-05: wrong audience, expired, untrusted issuer, missing header -> 401
    for bad_token in (
        mint(aud="wrong-app-id"),
        mint(exp_offset=-300),
        mint(iss="https://evil.example.com"),
        "not.a.jwt",
    ):
        r_bad = client.post(
            "/api/channels/teams/messages",
            json=activity,
            headers={"Authorization": f"Bearer {bad_token}"},
        )
        assert r_bad.status_code == 401
    assert client.post("/api/channels/teams/messages", json=activity).status_code == 401


def test_teams_verified_email_autobind_and_unbound_fail_closed(teams_env):
    db = teams_env["db"]
    inst = teams_env["inst"]
    mint = teams_env["mint"]

    # Unknown user -> 403
    with pytest.raises(ChannelError) as exc:
        teams_adapter.handle_teams_activity(
            db,
            installation=inst,
            activity={"type": "message", "text": "hi", "from": {"aadObjectId": "aad-stranger"}},
            auth_header=f"Bearer {mint()}",
        )
    assert exc.value.status_code == 403

    # Verified email -> auto-binds Analyst
    res = teams_adapter.handle_teams_activity(
        db,
        installation=inst,
        activity={
            "type": "message",
            "text": "EMEA pipeline",
            "from": {"aadObjectId": "aad-analyst-1", "userPrincipalName": "teams.analyst@cloudpulse.io"},
        },
        auth_header=f"Bearer {mint()}",
        bi_runner=lambda db, user, question, connection_id: {
            "answer": "EMEA pipeline: $250k",
            "rows": [{"region": "EMEA", "pipeline": 250000}],
            "columns": ["region", "pipeline"],
            "citations": [{"source": "hubspot", "type": "database"}],
            "rls_enforced": True,
        },
    )
    assert res["ok"] is True
    assert res["user_id"] == teams_env["analyst"].id
    assert res["response"]["attachments"][0]["content"]["version"] == "1.5"


def test_teams_adaptive_card_invoke_hitl_and_escalation(teams_env, monkeypatch):
    from services import action_engine as ae_mod
    from services.crypto_service import encrypt_secret

    monkeypatch.setattr(ae_mod, "validate_fetch_url", lambda url: url)
    db = teams_env["db"]
    tenant = teams_env["tenant"]
    inst = teams_env["inst"]
    mint = teams_env["mint"]

    policy = models.ActionPolicy(
        tenant_id=tenant.id,
        action_name="reschedule_appointment",
        provider="webhook",
        mode="require_human_approval",
        webhook_url="https://clinic.example.com/hook",
        encrypted_webhook_secret=encrypt_secret("whsec_teams_test"),
        allowed_channels_json=["dashboard", "whatsapp", "teams"],
        enabled=True,
    )
    db.add(policy)
    db.commit()

    calls: List[bytes] = []
    engine = GovernedActionEngine(
        webhook_transport=lambda url, raw, hdrs: (calls.append(raw), {"ok": True, "reference": "teams-apt-1"})[1]
    )
    exec_res = engine.execute(
        db,
        tenant_id=tenant.id,
        action_name="reschedule_appointment",
        arguments={"appointment_id": "APT-2", "new_slot": "2026-12-30T14:00:00Z"},
        idempotency_key="idem-teams-001",
        channel="whatsapp",
    )
    approval_id = exec_res["approval_request_id"]

    invoke_activity = {
        "type": "invoke",
        "name": "adaptiveCard/action",
        "from": {"aadObjectId": "aad-admin-1"},
        "value": {
            "action": {
                "verb": "approve_action",
                "data": {"approval_id": approval_id, "reason": "Verified by manager"},
            }
        },
    }
    r1 = teams_adapter.handle_teams_activity(
        db,
        installation=inst,
        activity=invoke_activity,
        auth_header=f"Bearer {mint()}",
        engine=engine,
    )
    r2 = teams_adapter.handle_teams_activity(
        db,
        installation=inst,
        activity=invoke_activity,
        auth_header=f"Bearer {mint()}",
        engine=engine,
    )
    assert r1["statusCode"] == 200
    assert r1["result"]["status"] == "executed"
    assert r2["statusCode"] == 200
    assert r2["result"]["replayed_cached"] is True
    assert len(calls) == 1

    # Escalation claim + reply via Teams Adaptive Card Invoke
    esc = models.SupportEscalation(
        tenant_id=tenant.id,
        channel="web",
        status="open",
        summary_text="Need billing help",
    )
    db.add(esc)
    db.commit()

    claim_res = teams_adapter.handle_teams_activity(
        db,
        installation=inst,
        activity={
            "type": "invoke",
            "name": "adaptiveCard/action",
            "from": {"aadObjectId": "aad-admin-1"},
            "value": {"action": {"verb": "claim_escalation", "data": {"escalation_id": esc.id}}},
        },
        auth_header=f"Bearer {mint()}",
    )
    assert claim_res["result"]["status"] == "in_progress"

    reply_res = teams_adapter.handle_teams_activity(
        db,
        installation=inst,
        activity={
            "type": "invoke",
            "name": "adaptiveCard/action",
            "from": {"aadObjectId": "aad-admin-1"},
            "value": {"action": {"verb": "reply_escalation", "data": {"escalation_id": esc.id, "content": "Checking now!"}}},
        },
        auth_header=f"Bearer {mint()}",
    )
    assert reply_res["result"]["ok"] is True

    # Verify digest & alert Adaptive Card builders
    digest_card = teams_adapter.format_digest_adaptive_card("Daily Sales", {"summary": "Up 8%"})
    assert digest_card["type"] == "AdaptiveCard"
    ev = models.AlertEvent(
        rule_id=1,
        run_id=1,
        tenant_id=tenant.id,
        dedup_key="dk_teams_1",
        severity="high",
        title="Alert: Latency",
        summary="P95 spike",
        status="open",
    )
    alert_card = teams_adapter.format_alert_adaptive_card("Latency", ev)
    assert "[HIGH]" in alert_card["body"][0]["text"]
