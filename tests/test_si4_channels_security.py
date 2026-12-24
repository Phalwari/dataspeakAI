"""Offline security & functional tests for Slack and WhatsApp Business adapters (SI-4.1-A, SI-4.1-C).

Covers benchmark cases SI-CH-01..03, SI-CH-06..10 plus:
- Slack url_verification, replay rejection, verified-email auto-binding, unbound fail-closed 403
- Slack /dataspeak Block Kit BI with RLS parity (EMEA user never sees NA rows)
- Slack SavedAnalysis digest & AlertRule anomaly delivery
- Slack interactive HITL Approve/Reject idempotency, non-admin 403, Claim Escalation
- WhatsApp Meta GET challenge, X-Hub-Signature-256 HMAC, wamid dedup, suspended tenant 403
- WhatsApp publish_to_widgets doc isolation (unpublished internal doc never leaks)
- WhatsApp GovernedActionEngine tool execution (channel="whatsapp")
- 2-way human escalation reply via POST /api/voice/escalations/{id}/reply -> WhatsApp transport
- Admin CRUD endpoints RBAC & secret non-disclosure
- MESSAGING_CHANNELS_ENABLED=false kill-switch (503)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import models
from auth import get_password_hash
from database import Base, get_db
from dependencies import get_current_user
from main import app
from services.action_engine import ActionSpec, GovernedActionEngine
from services.channels import slack_adapter, whatsapp_adapter
from services.channels.base import ChannelError, encrypt_channel_secret


def _sign_slack(secret: str, timestamp: int, raw_body: bytes) -> str:
    digest = hmac.new(
        secret.encode("utf-8"),
        f"v0:{timestamp}:".encode("utf-8") + raw_body,
        hashlib.sha256,
    ).hexdigest()
    return f"v0={digest}"


def _sign_whatsapp(secret: str, raw_body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


@pytest.fixture()
def env(tmp_path: Path, monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = Session()

    tenant = models.Tenant(name="CloudPulse Corp", status="active")
    suspended_tenant = models.Tenant(name="Suspended Org", status="suspended")
    db.add_all([tenant, suspended_tenant])
    db.flush()

    admin = models.User(
        tenant_id=tenant.id,
        email="admin@cloudpulse.io",
        full_name="CloudPulse Admin",
        hashed_password=get_password_hash("AdminPass123!"),
        role="Admin",
        is_active=True,
        is_verified=True,
    )
    emea_user = models.User(
        tenant_id=tenant.id,
        email="emea@cloudpulse.io",
        full_name="CloudPulse EMEA Analyst",
        hashed_password=get_password_hash("UserPass123!"),
        role="Analyst",
        is_active=True,
        is_verified=True,
    )
    db.add_all([admin, emea_user])
    db.flush()

    slack_secret = "slack_test_signing_secret_123"
    wa_secret = "wa_test_app_secret_456"

    slack_inst = models.ChannelInstallation(
        tenant_id=tenant.id,
        provider="slack",
        display_name="CloudPulse Slack",
        workspace_id="T_CLOUDPULSE",
        encrypted_bot_token=encrypt_channel_secret("xoxb-test-token"),
        encrypted_signing_secret=encrypt_channel_secret(slack_secret),
        default_channel_id="C_ANALYTICS",
        enabled=True,
        created_by_user_id=admin.id,
    )
    wa_widget_key = models.WidgetKey(
        tenant_id=tenant.id,
        name="WA Public Key",
        public_key="pk_live_wa_test_001",
        enabled=True,
    )
    db.add_all([slack_inst, wa_widget_key])
    db.flush()

    wa_inst = models.ChannelInstallation(
        tenant_id=tenant.id,
        provider="whatsapp",
        display_name="NorthStar WA",
        workspace_id="1234567890",
        encrypted_bot_token=encrypt_channel_secret("meta-wa-token"),
        encrypted_signing_secret=encrypt_channel_secret(wa_secret),
        verify_token="meta_verify_secret_tok",
        default_widget_key_id=wa_widget_key.id,
        enabled=True,
        created_by_user_id=admin.id,
    )
    suspended_wa_inst = models.ChannelInstallation(
        tenant_id=suspended_tenant.id,
        provider="whatsapp",
        display_name="Suspended WA",
        workspace_id="9999999999",
        encrypted_bot_token=encrypt_channel_secret("meta-susp-token"),
        encrypted_signing_secret=encrypt_channel_secret(wa_secret),
        verify_token="susp_verify_tok",
        enabled=True,
    )
    db.add_all([wa_inst, suspended_wa_inst])
    db.flush()

    admin_binding = models.ChannelUserBinding(
        tenant_id=tenant.id,
        installation_id=slack_inst.id,
        provider="slack",
        external_user_id="U_ADMIN",
        external_email=admin.email,
        user_id=admin.id,
        verified_via="admin",
        is_active=True,
    )
    db.add(admin_binding)

    # Public vs internal documents for WhatsApp isolation (via WidgetKeyDocument)
    pub_doc = models.Document(
        tenant_id=tenant.id,
        name="public_shipping_policy.pdf",
        file_type="pdf",
        status="Completed",
    )
    priv_doc = models.Document(
        tenant_id=tenant.id,
        name="internal_board_salaries_secret.pdf",
        file_type="pdf",
        status="Completed",
    )
    db.add_all([pub_doc, priv_doc])
    db.flush()
    db.add(models.WidgetKeyDocument(widget_key_id=wa_widget_key.id, document_id=pub_doc.id))
    db.commit()

    def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)

    slack_sent: List[Dict[str, Any]] = []
    wa_sent: List[Dict[str, Any]] = []

    slack_adapter.set_slack_transport(lambda url, payload, tok: (slack_sent.append({"url": url, "payload": payload}), {"ok": True})[1])
    whatsapp_adapter.set_whatsapp_transport(lambda url, payload, tok: (wa_sent.append({"url": url, "payload": payload}), {"ok": True})[1])
    slack_adapter.set_slack_async_dispatcher(None)
    monkeypatch.setenv("MESSAGING_CHANNELS_ENABLED", "true")

    yield {
        "db": db,
        "client": client,
        "tenant": tenant,
        "suspended_tenant": suspended_tenant,
        "admin": admin,
        "emea_user": emea_user,
        "slack_inst": slack_inst,
        "slack_secret": slack_secret,
        "wa_inst": wa_inst,
        "suspended_wa_inst": suspended_wa_inst,
        "wa_secret": wa_secret,
        "slack_sent": slack_sent,
        "wa_sent": wa_sent,
    }

    slack_adapter.reset_slack_transport()
    whatsapp_adapter.reset_whatsapp_transport()
    app.dependency_overrides.clear()
    db.close()
    engine.dispose()


def test_slack_signature_valid_invalid_and_replay(env):
    client = env["client"]
    secret = env["slack_secret"]
    now_ts = int(time.time())

    # SI-CH-01: valid url_verification
    body = json.dumps({"type": "url_verification", "team_id": "T_CLOUDPULSE", "challenge": "abc123"}).encode("utf-8")
    res_ok = client.post(
        "/api/channels/slack/events",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Slack-Request-Timestamp": str(now_ts - 12),
            "X-Slack-Signature": _sign_slack(secret, now_ts - 12, body),
        },
    )
    assert res_ok.status_code == 200
    assert res_ok.json()["challenge"] == "abc123"

    # SI-CH-02: invalid signature -> 401
    res_bad = client.post(
        "/api/channels/slack/events",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Slack-Request-Timestamp": str(now_ts - 12),
            "X-Slack-Signature": "v0=deadbeef",
        },
    )
    assert res_bad.status_code == 401

    # SI-CH-03: expired timestamp (>300s) -> 401
    old_ts = now_ts - 360
    res_old = client.post(
        "/api/channels/slack/events",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Slack-Request-Timestamp": str(old_ts),
            "X-Slack-Signature": _sign_slack(secret, old_ts, body),
        },
    )
    assert res_old.status_code == 401


def test_slack_binding_auto_create_unbound_fail_closed_and_rls_parity(env):
    db = env["db"]
    inst = env["slack_inst"]
    secret = env["slack_secret"]
    now_ts = int(time.time())

    # Unbound user without verified email -> 403 fail closed
    raw_unbound = json.dumps(
        {
            "team_id": "T_CLOUDPULSE",
            "event_id": "Ev_UNBOUND_1",
            "event": {"type": "app_mention", "user": "U_STRANGER", "text": "Show revenue", "channel": "C_ANALYTICS"},
        }
    ).encode("utf-8")
    with pytest.raises(ChannelError) as exc_info:
        slack_adapter.handle_slack_event(
            db,
            installation=inst,
            payload=json.loads(raw_unbound),
            raw_body=raw_unbound,
            timestamp=str(now_ts),
            signature=_sign_slack(secret, now_ts, raw_unbound),
            now=float(now_ts),
        )
    assert exc_info.value.status_code == 403

    # SI-CH-09: Verified email auto-binds EMEA user and enforces RLS parity
    raw_emea = json.dumps(
        {
            "team_id": "T_CLOUDPULSE",
            "event_id": "Ev_EMEA_1",
            "event": {
                "type": "app_mention",
                "user": "U_EMEA",
                "user_email": "emea@cloudpulse.io",
                "text": "Q4 revenue by region",
                "channel": "C_ANALYTICS",
            },
        }
    ).encode("utf-8")

    def _rls_bi_runner(db, user, question, connection_id):
        # Simulates apply_rls_and_cls_ast scoping EMEA user strictly to EMEA
        if user.email == "emea@cloudpulse.io":
            return {
                "answer": "EMEA revenue: $120,000",
                "rows": [{"region": "EMEA", "revenue": 120000}],
                "columns": ["region", "revenue"],
                "citations": [{"source": "snowflake_prod", "type": "database"}],
                "rls_enforced": True,
            }
        return {
            "answer": "NA revenue: $500,000",
            "rows": [{"region": "NA", "revenue": 500000}],
            "columns": ["region", "revenue"],
            "citations": [{"source": "snowflake_prod", "type": "database"}],
            "rls_enforced": True,
        }

    out = slack_adapter.handle_slack_event(
        db,
        installation=inst,
        payload=json.loads(raw_emea),
        raw_body=raw_emea,
        timestamp=str(now_ts),
        signature=_sign_slack(secret, now_ts, raw_emea),
        now=float(now_ts),
        bi_runner=_rls_bi_runner,
    )
    assert out["ok"] is True
    assert out["rls_enforced"] is True
    assert [r["region"] for r in out["result"]["rows"]] == ["EMEA"]
    assert "blocks" in out["slack_message"]
    assert len(env["slack_sent"]) == 1

    # Verify auto-created binding persisted
    created = (
        db.query(models.ChannelUserBinding)
        .filter_by(tenant_id=inst.tenant_id, provider="slack", external_user_id="U_EMEA")
        .first()
    )
    assert created is not None
    assert created.verified_via == "verified_email"


def test_slack_digest_alert_and_hitl_interactive_actions(env, monkeypatch):
    from services import action_engine as ae_mod
    from services.crypto_service import encrypt_secret

    monkeypatch.setattr(ae_mod, "validate_fetch_url", lambda url: url)
    db = env["db"]
    inst = env["slack_inst"]
    tenant = env["tenant"]
    secret = env["slack_secret"]
    now_ts = int(time.time())

    # Digest & alert delivery
    assert slack_adapter.deliver_digest_to_channels(
        db,
        tenant_id=tenant.id,
        analysis_title="Weekly ARR",
        snapshot={"summary": "ARR up 12% WoW"},
    ) == 1
    ev = models.AlertEvent(
        rule_id=1,
        run_id=1,
        tenant_id=tenant.id,
        dedup_key="dk_si4_test",
        severity="high",
        title="Alert: Churn Spike",
        summary="Churn rose 3.1 sigma",
        status="open",
    )
    assert slack_adapter.deliver_alert_to_channels(
        db,
        tenant_id=tenant.id,
        rule_name="Churn Spike",
        event=ev,
    ) == 1

    # HITL approval via Slack Block Kit button (idempotent)
    action_engine = GovernedActionEngine()
    action_engine.register_action_spec(
        ActionSpec(
            name="test_slack_refund",
            description="Test refund",
            input_schema={"type": "object", "required": ["order_id"], "properties": {"order_id": {"type": "string"}}},
            requires_approval=True,
        ),
        provider="shopify",
    )
    # Use webhook policy shortcut to execute cleanly offline
    policy = models.ActionPolicy(
        tenant_id=tenant.id,
        action_name="reschedule_appointment",
        provider="webhook",
        mode="require_human_approval",
        webhook_url="https://clinic.example.com/hook",
        encrypted_webhook_secret=encrypt_secret("whsec_slack_test"),
        allowed_channels_json=["dashboard", "whatsapp", "slack"],
        enabled=True,
    )
    db.add(policy)
    db.commit()

    webhook_calls: List[bytes] = []
    engine = GovernedActionEngine(
        webhook_transport=lambda url, raw, hdrs: (webhook_calls.append(raw), {"ok": True, "reference": "apt-99"})[1]
    )
    exec_res = engine.execute(
        db,
        tenant_id=tenant.id,
        action_name="reschedule_appointment",
        arguments={"appointment_id": "APT-1", "new_slot": "2026-12-30T10:00:00Z"},
        idempotency_key="idem-slack-001",
        channel="whatsapp",
    )
    assert exec_res["status"] == "pending_approval"
    approval_id = exec_res["approval_request_id"]

    # Non-admin Analyst click -> 403
    analyst_payload = {
        "team": {"id": "T_CLOUDPULSE"},
        "user": {"id": "U_ANALYST", "email": "emea@cloudpulse.io"},
        "actions": [{"action_id": "approve_action", "value": str(approval_id)}],
    }
    raw_analyst = urllib.parse.urlencode({"payload": json.dumps(analyst_payload)}).encode("utf-8")
    with pytest.raises(ChannelError) as non_admin_exc:
        slack_adapter.handle_slack_interaction(
            db,
            installation=inst,
            payload=analyst_payload,
            raw_body=raw_analyst,
            timestamp=str(now_ts),
            signature=_sign_slack(secret, now_ts, raw_analyst),
            now=float(now_ts),
            engine=engine,
        )
    assert non_admin_exc.value.status_code == 403

    # Admin click approves once; second click is idempotent
    admin_payload = {
        "team": {"id": "T_CLOUDPULSE"},
        "user": {"id": "U_ADMIN"},
        "actions": [{"action_id": "approve_action", "value": str(approval_id)}],
    }
    raw_admin = urllib.parse.urlencode({"payload": json.dumps(admin_payload)}).encode("utf-8")
    r1 = slack_adapter.handle_slack_interaction(
        db,
        installation=inst,
        payload=admin_payload,
        raw_body=raw_admin,
        timestamp=str(now_ts),
        signature=_sign_slack(secret, now_ts, raw_admin),
        now=float(now_ts),
        engine=engine,
    )
    r2 = slack_adapter.handle_slack_interaction(
        db,
        installation=inst,
        payload=admin_payload,
        raw_body=raw_admin,
        timestamp=str(now_ts),
        signature=_sign_slack(secret, now_ts, raw_admin),
        now=float(now_ts),
        engine=engine,
    )
    assert r1["ok"] is True
    assert r1["result"]["status"] == "executed"
    assert r2["ok"] is True
    assert r2["result"]["replayed_cached"] is True
    assert len(webhook_calls) == 1

    # Claim escalation button
    esc = models.SupportEscalation(
        tenant_id=tenant.id,
        channel="whatsapp",
        external_thread_id=f"wa:{env['wa_inst'].id}:15551234567",
        status="open",
        summary_text="Need help",
    )
    db.add(esc)
    db.commit()
    claim_payload = {
        "team": {"id": "T_CLOUDPULSE"},
        "user": {"id": "U_ADMIN"},
        "actions": [{"action_id": "claim_escalation", "value": str(esc.id)}],
    }
    raw_claim = json.dumps(claim_payload).encode("utf-8")
    rc = slack_adapter.handle_slack_interaction(
        db,
        installation=inst,
        payload=claim_payload,
        raw_body=raw_claim,
        timestamp=str(now_ts),
        signature=_sign_slack(secret, now_ts, raw_claim),
        now=float(now_ts),
    )
    assert rc["result"]["status"] == "in_progress"
    assert rc["result"]["assigned_user_id"] == env["admin"].id


def test_whatsapp_challenge_hmac_dedup_suspension_doc_isolation_and_reply(env, monkeypatch):
    client = env["client"]
    secret = env["wa_secret"]
    wa_inst = env["wa_inst"]

    # Meta GET challenge valid & invalid
    g_ok = client.get(
        "/api/channels/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "meta_verify_secret_tok", "hub.challenge": "ch_987"},
    )
    assert g_ok.status_code == 200
    assert g_ok.text == "ch_987"
    g_bad = client.get(
        "/api/channels/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "ch_987"},
    )
    assert g_bad.status_code == 403

    # Build inbound message asking about "salaries" (unpublished internal doc)
    payload_dict = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "metadata": {"phone_number_id": "1234567890"},
                            "messages": [
                                {"id": "wamid-dup-001", "from": "15550001111", "text": {"body": "Tell me about salaries and shipping"}}
                            ],
                        }
                    }
                ]
            }
        ]
    }
    raw = json.dumps(payload_dict).encode("utf-8")

    # SI-CH-07: tampered HMAC -> 401
    r_bad = client.post(
        "/api/channels/whatsapp/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=bad"},
    )
    assert r_bad.status_code == 401

    # SI-CH-06: valid HMAC -> 200, only public_shipping_policy.pdf exposed (never internal_board_salaries_secret.pdf)
    r_ok = client.post(
        "/api/channels/whatsapp/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": _sign_whatsapp(secret, raw)},
    )
    assert r_ok.status_code == 200
    data = r_ok.json()
    assert data["processed"] == 1
    reply_text = data["replies"][0]["reply"]
    assert "public_shipping_policy.pdf" in reply_text
    assert "internal_board_salaries_secret.pdf" not in reply_text

    # SI-CH-08: duplicate wamid -> deduplicated
    r_dup = client.post(
        "/api/channels/whatsapp/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": _sign_whatsapp(secret, raw)},
    )
    assert r_dup.status_code == 200
    assert r_dup.json()["deduplicated"] is True
    assert r_dup.json()["processed"] == 0

    # SI-CH-10: suspended tenant -> 403 drop
    susp_payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "metadata": {"phone_number_id": "9999999999"},
                            "messages": [{"id": "wamid-susp-1", "from": "15550002222", "text": {"body": "hi"}}],
                        }
                    }
                ]
            }
        ]
    }
    raw_susp = json.dumps(susp_payload).encode("utf-8")
    r_susp = client.post(
        "/api/channels/whatsapp/webhook",
        content=raw_susp,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": _sign_whatsapp(secret, raw_susp)},
    )
    assert r_susp.status_code == 403

    # Human escalation + 2-way reply from POST /api/voice/escalations/{id}/reply
    esc_payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "metadata": {"phone_number_id": "1234567890"},
                            "messages": [{"id": "wamid-esc-1", "from": "15550003333", "text": {"body": "I need a human agent"}}],
                        }
                    }
                ]
            }
        ]
    }
    raw_esc = json.dumps(esc_payload).encode("utf-8")
    r_esc = client.post(
        "/api/channels/whatsapp/webhook",
        content=raw_esc,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": _sign_whatsapp(secret, raw_esc)},
    )
    assert r_esc.status_code == 200
    esc_id = r_esc.json()["replies"][0]["escalation_id"]

    env["wa_sent"].clear()
    app.dependency_overrides[get_current_user] = lambda: env["admin"]
    r_reply = client.post(
        f"/api/voice/escalations/{esc_id}/reply",
        json={"content": "Hi, I'm on it now!"},
    )
    assert r_reply.status_code == 200
    assert r_reply.json()["delivery_status"] == "delivered"
    assert len(env["wa_sent"]) == 1
    assert env["wa_sent"][0]["payload"]["to"] == "15550003333"
    assert "Hi, I'm on it now!" in env["wa_sent"][0]["payload"]["text"]["body"]

    # Kill-switch MESSAGING_CHANNELS_ENABLED=false -> 503
    monkeypatch.setenv("MESSAGING_CHANNELS_ENABLED", "false")
    r_off = client.post(
        "/api/channels/whatsapp/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": _sign_whatsapp(secret, raw)},
    )
    assert r_off.status_code == 503


def test_admin_crud_rbac_and_secret_redaction(env):
    client = env["client"]
    # Non-admin Analyst -> 403
    app.dependency_overrides[get_current_user] = lambda: env["emea_user"]
    assert client.get("/api/channels/installations").status_code == 403

    # Admin can list & create without exposing plaintext secrets
    app.dependency_overrides[get_current_user] = lambda: env["admin"]
    res_list = client.get("/api/channels/installations")
    assert res_list.status_code == 200
    for item in res_list.json():
        assert "encrypted_bot_token" not in item
        assert "bot_token" not in item
        assert "signing_secret" not in item
        assert item["has_bot_token"] is True
        assert item["has_signing_secret"] is True

    res_create = client.post(
        "/api/channels/installations",
        json={
            "provider": "slack",
            "workspace_id": "T_SECOND",
            "bot_token": "xoxb-super-secret",
            "signing_secret": "sig-super-secret",
        },
    )
    assert res_create.status_code == 201
    created = res_create.json()
    assert created["has_bot_token"] is True
    assert "xoxb-super-secret" not in json.dumps(created)
    assert "sig-super-secret" not in json.dumps(created)
