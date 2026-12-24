"""Tests for GovernedActionEngine, /api/actions REST API, and Option A thread notifications (SI-3.1-A / SI-3.1-C-T03)."""
from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

import models
from auth import create_access_token
from database import SessionLocal
from main import app
from services.connectors.base import ActionExecutionOutcome, ActionSpec


def _make_tenant_and_users(db, *, slug_prefix: str = "si3"):
    suffix = uuid.uuid4().hex[:8]
    tenant = models.Tenant(name=f"{slug_prefix}-{suffix}", plan="enterprise", status="active")
    db.add(tenant)
    db.flush()

    users: Dict[str, models.User] = {}
    for role in ("Admin", "Developer", "Analyst", "Viewer"):
        u = models.User(
            email=f"{role.lower()}-{suffix}@example.com",
            hashed_password="hashed-password-placeholder",
            full_name=f"{role} User",
            role=role,
            tenant_id=tenant.id,
            is_verified=True,
            is_active=True,
        )
        db.add(u)
        db.flush()
        users[role] = u
    db.commit()
    return tenant, users


def _auth_headers(user: models.User) -> Dict[str, str]:
    token = create_access_token({"sub": user.email, "user_id": user.id, "tenant_id": user.tenant_id, "role": user.role})
    return {"Authorization": f"Bearer {token}"}


class _FakeActionConnector:
    """In-memory mock connector implementing ActionCapableConnector."""

    provider_name = "shopify"

    def __init__(self, *, fail_times: int = 0) -> None:
        self.calls: List[Dict[str, Any]] = []
        self.fail_times = fail_times

    def list_action_specs(self) -> List[ActionSpec]:
        return [
            ActionSpec(
                name="initiate_shopify_return",
                description="Initiate a Shopify order return.",
                input_schema={
                    "type": "object",
                    "required": ["order_number", "amount_usd"],
                    "properties": {
                        "order_number": {"type": "string"},
                        "amount_usd": {"type": "number"},
                        "reason": {"type": "string"},
                    },
                },
                requires_approval=True,
                max_auto_amount_usd=50.0,
                category="write",
            ),
            ActionSpec(
                name="cancel_bulk_orders",
                description="Cancel bulk orders.",
                input_schema={
                    "type": "object",
                    "required": ["order_ids"],
                    "properties": {"order_ids": {"type": "array"}},
                },
                requires_approval=True,
                category="write",
            ),
        ]

    def execute_action(
        self,
        action_name: str,
        arguments: Dict[str, Any],
        *,
        idempotency_key: str,
        **kwargs: Any,
    ) -> ActionExecutionOutcome:
        self.calls.append({"action_name": action_name, "arguments": arguments, "idempotency_key": idempotency_key})
        if self.fail_times > 0:
            self.fail_times -= 1
            raise RuntimeError("Upstream 503 Service Unavailable")
        return ActionExecutionOutcome(
            ok=True,
            action_name=action_name,
            idempotency_key=idempotency_key,
            status="executed",
            external_reference=f"RET-{len(self.calls):03d}",
            data={"arguments": arguments},
            message=f"{action_name} executed successfully.",
        )


def test_schema_rejects_string_and_bool_for_numeric_amount():
    from services.action_engine import ActionEngineError, GovernedActionEngine

    db = SessionLocal()
    try:
        tenant, users = _make_tenant_and_users(db)
        fake = _FakeActionConnector()
        engine = GovernedActionEngine(connector_factory=lambda inst, _db: fake)
        engine.register_action_spec(fake.list_action_specs()[0], provider="shopify")

        for bad_val in ("50", "fifty", True, False):
            with pytest.raises(ActionEngineError) as exc_info:
                engine.execute(
                    db,
                    tenant_id=tenant.id,
                    action_name="initiate_shopify_return",
                    arguments={"order_number": "1001", "amount_usd": bad_val},
                    idempotency_key=f"idem-bad-{uuid.uuid4().hex[:8]}",
                    channel="dashboard",
                    actor_user_id=users["Admin"].id,
                )
            assert exc_info.value.status_code == 422
        assert len(fake.calls) == 0
    finally:
        db.close()


def test_readonly_bi_invariant_blocks_sql_write_targets():
    from services.action_engine import ActionEngineError, GovernedActionEngine

    db = SessionLocal()
    try:
        tenant, users = _make_tenant_and_users(db)
        engine = GovernedActionEngine()
        for action_name, target in [("drop_customer_table", "internal_bi_db"), ("initiate_shopify_return", "internal_bi_db")]:
            with pytest.raises(ActionEngineError) as exc_info:
                engine.execute(
                    db,
                    tenant_id=tenant.id,
                    action_name=action_name,
                    arguments={"order_number": "1001", "amount_usd": 10.0},
                    idempotency_key=f"idem-bi-{uuid.uuid4().hex[:8]}",
                    channel="dashboard",
                    actor_user_id=users["Admin"].id,
                    target=target,
                )
            assert exc_info.value.status_code == 403

        logs = db.query(models.AuditLog).filter(
            models.AuditLog.tenant_id == tenant.id,
            models.AuditLog.action == "action_blocked_readonly_invariant",
        ).all()
        assert len(logs) == 2
    finally:
        db.close()


def test_idempotency_dedup_and_hash_mismatch_conflict():
    from services.action_engine import ActionEngineError, GovernedActionEngine

    db = SessionLocal()
    try:
        tenant, users = _make_tenant_and_users(db)
        db.add(
            models.ActionPolicy(
                tenant_id=tenant.id,
                action_name="initiate_shopify_return",
                provider="shopify",
                mode="auto_execute",
                max_auto_amount=50.0,
                enabled=True,
            )
        )
        db.commit()

        fake = _FakeActionConnector()
        engine = GovernedActionEngine(connector_factory=lambda inst, _db: fake)
        engine.register_action_spec(fake.list_action_specs()[0], provider="shopify")

        key = f"idem-dedup-{uuid.uuid4().hex[:8]}"
        r1 = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="initiate_shopify_return",
            arguments={"order_number": "1001", "amount_usd": 25.0},
            idempotency_key=key,
            channel="dashboard",
            actor_user_id=users["Admin"].id,
        )
        r2 = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="initiate_shopify_return",
            arguments={"order_number": "1001", "amount_usd": 25.0},
            idempotency_key=key,
            channel="dashboard",
            actor_user_id=users["Admin"].id,
        )
        r3 = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="initiate_shopify_return",
            arguments={"order_number": "1001", "amount_usd": 25.0},
            idempotency_key=key,
            channel="dashboard",
            actor_user_id=users["Admin"].id,
        )
        assert r1["status"] == "executed" and r1["replayed_cached"] is False
        assert r2["status"] == "executed" and r2["replayed_cached"] is True
        assert r3["status"] == "executed" and r3["replayed_cached"] is True
        assert len(fake.calls) == 1

        # Mutated payload with same idempotency_key -> 409 Conflict
        with pytest.raises(ActionEngineError) as exc_info:
            engine.execute(
                db,
                tenant_id=tenant.id,
                action_name="initiate_shopify_return",
                arguments={"order_number": "1001", "amount_usd": 39.0},
                idempotency_key=key,
                channel="dashboard",
                actor_user_id=users["Admin"].id,
            )
        assert exc_info.value.status_code == 409
        assert len(fake.calls) == 1
    finally:
        db.close()


def test_threshold_auto_under_cap_hitl_at_and_above_cap():
    from services.action_engine import GovernedActionEngine

    db = SessionLocal()
    try:
        tenant, users = _make_tenant_and_users(db)
        db.add(
            models.ActionPolicy(
                tenant_id=tenant.id,
                action_name="initiate_shopify_return",
                provider="shopify",
                mode="auto_execute",
                max_auto_amount=50.0,
                enabled=True,
            )
        )
        db.commit()

        fake = _FakeActionConnector()
        engine = GovernedActionEngine(connector_factory=lambda inst, _db: fake)
        engine.register_action_spec(fake.list_action_specs()[0], provider="shopify")

        r_under = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="initiate_shopify_return",
            arguments={"order_number": "1001", "amount_usd": 35.0},
            idempotency_key=f"idem-35-{uuid.uuid4().hex[:6]}",
            channel="dashboard",
            actor_user_id=users["Admin"].id,
        )
        assert r_under["status"] == "executed"

        r_at = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="initiate_shopify_return",
            arguments={"order_number": "1002", "amount_usd": 50.0},
            idempotency_key=f"idem-50-{uuid.uuid4().hex[:6]}",
            channel="dashboard",
            actor_user_id=users["Admin"].id,
        )
        assert r_at["status"] == "pending_approval"

        r_above = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="initiate_shopify_return",
            arguments={"order_number": "1003", "amount_usd": 240.0},
            idempotency_key=f"idem-240-{uuid.uuid4().hex[:6]}",
            channel="dashboard",
            actor_user_id=users["Admin"].id,
        )
        assert r_above["status"] == "pending_approval"
        assert len(fake.calls) == 1
    finally:
        db.close()


def test_transient_failure_on_approve_allows_retry_same_idem_key():
    from services.action_engine import GovernedActionEngine

    db = SessionLocal()
    try:
        tenant, users = _make_tenant_and_users(db)
        conv = models.Conversation(tenant_id=tenant.id, user_id=users["Admin"].id, title="Return chat")
        db.add(conv)
        db.flush()

        fake = _FakeActionConnector(fail_times=1)
        engine = GovernedActionEngine(connector_factory=lambda inst, _db: fake)
        engine.register_action_spec(fake.list_action_specs()[0], provider="shopify")

        key = f"idem-retry-{uuid.uuid4().hex[:6]}"
        paused = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="initiate_shopify_return",
            arguments={"order_number": "1009", "amount_usd": 75.0},
            idempotency_key=key,
            channel="dashboard",
            actor_user_id=users["Admin"].id,
            conversation_id=conv.id,
        )
        assert paused["status"] == "pending_approval"
        approval_id = paused["approval_request_id"]

        # First approve fails transiently upstream
        fail_res = engine.approve_request(
            db, tenant_id=tenant.id, approval_id=approval_id, approver=users["Admin"], decision_reason="OK"
        )
        assert fail_res["status"] == "failed"

        approval = db.query(models.ActionApprovalRequest).filter_by(id=approval_id).first()
        ledger = db.query(models.ActionExecutionLedger).filter_by(id=approval.ledger_id).first()
        assert approval.status == "approved"
        assert ledger.status == "failed"
        # No misleading success message appended yet
        msgs = db.query(models.Message).filter_by(conversation_id=conv.id).all()
        assert len(msgs) == 0

        # Explicit retry succeeds with the exact same idempotency_key
        retry_res = engine.retry_failed_request(
            db, tenant_id=tenant.id, approval_id=approval_id, approver=users["Admin"]
        )
        assert retry_res["status"] == "executed"
        assert fake.calls[0]["idempotency_key"] == key
        assert fake.calls[1]["idempotency_key"] == key

        msgs_after = db.query(models.Message).filter_by(conversation_id=conv.id).all()
        assert len(msgs_after) == 1
        assert "approved" in msgs_after[0].content.lower() or "executed" in msgs_after[0].content.lower()
    finally:
        db.close()


def test_api_rbac_non_admin_blocked_and_cross_tenant_404():
    from routers import actions as actions_router
    from services.action_engine import GovernedActionEngine

    db = SessionLocal()
    try:
        tenant_a, users_a = _make_tenant_and_users(db, slug_prefix="si3a")
        tenant_b, users_b = _make_tenant_and_users(db, slug_prefix="si3b")
        fake = _FakeActionConnector()
        engine = GovernedActionEngine(connector_factory=lambda inst, _db: fake)
        engine.register_action_spec(fake.list_action_specs()[0], provider="shopify")

        app.dependency_overrides[actions_router.get_action_engine] = lambda: engine
        try:
            client = TestClient(app)

            # Non-admin roles get 403 on policies and approvals
            for role in ("Developer", "Analyst", "Viewer"):
                hdr = _auth_headers(users_a[role])
                assert client.get("/api/actions/policies", headers=hdr).status_code == 403
                assert (
                    client.put(
                        "/api/actions/policies/initiate_shopify_return",
                        headers=hdr,
                        json={"provider": "shopify", "mode": "auto_execute", "max_auto_amount": 50.0},
                    ).status_code
                    == 403
                )
                assert client.get("/api/actions/approvals", headers=hdr).status_code == 403
                assert client.post("/api/actions/approvals/1/approve", headers=hdr, json={}).status_code == 403
                assert client.post("/api/actions/approvals/1/reject", headers=hdr, json={}).status_code == 403

            # Admin configures policy & creates a pending approval
            hdr_a = _auth_headers(users_a["Admin"])
            hdr_b = _auth_headers(users_b["Admin"])

            put_res = client.put(
                "/api/actions/policies/initiate_shopify_return",
                headers=hdr_a,
                json={
                    "provider": "shopify",
                    "mode": "auto_execute",
                    "max_auto_amount": 50.0,
                    "allowed_channels_json": ["dashboard"],
                },
            )
            assert put_res.status_code == 200

            exec_res = client.post(
                "/api/actions/execute",
                headers=hdr_a,
                json={
                    "action_name": "initiate_shopify_return",
                    "arguments": {"order_number": "2001", "amount_usd": 75.0},
                    "idempotency_key": f"idem-api-{uuid.uuid4().hex[:6]}",
                    "channel": "widget",  # ignored server-side; hardcoded to "dashboard"
                },
            )
            assert exec_res.status_code == 202
            approval_id = exec_res.json()["approval_request_id"]

            # Cross-tenant admin gets 404
            assert client.post(f"/api/actions/approvals/{approval_id}/approve", headers=hdr_b, json={}).status_code == 404
            assert client.post(f"/api/actions/approvals/{approval_id}/reject", headers=hdr_b, json={}).status_code == 404
            assert client.post(f"/api/actions/approvals/{approval_id}/retry", headers=hdr_b).status_code == 404

            # Tenant A Admin creates an installation and Tenant B tries to target it -> 404
            inst_a = models.ConnectorInstallation(
                tenant_id=tenant_a.id,
                provider="shopify",
                external_account_id=f"store-{uuid.uuid4().hex[:6]}.myshopify.com",
                status="active",
            )
            db.add(inst_a)
            db.commit()
            cross_exec = client.post(
                "/api/actions/execute",
                headers=hdr_b,
                json={
                    "action_name": "initiate_shopify_return",
                    "arguments": {"order_number": "2002", "amount_usd": 20.0},
                    "idempotency_key": f"idem-cross-{uuid.uuid4().hex[:6]}",
                    "installation_id": inst_a.id,
                },
            )
            assert cross_exec.status_code == 404
        finally:
            app.dependency_overrides.pop(actions_router.get_action_engine, None)
    finally:
        db.close()


def test_deny_mode_channel_restriction_and_rollback_flag(monkeypatch):
    from services.action_engine import ActionEngineError, GovernedActionEngine

    db = SessionLocal()
    try:
        tenant, users = _make_tenant_and_users(db)
        fake = _FakeActionConnector()
        engine = GovernedActionEngine(connector_factory=lambda inst, _db: fake)
        for sp in fake.list_action_specs():
            engine.register_action_spec(sp, provider="shopify")

        db.add(
            models.ActionPolicy(
                tenant_id=tenant.id,
                action_name="cancel_bulk_orders",
                provider="shopify",
                mode="deny",
                enabled=True,
            )
        )
        db.add(
            models.ActionPolicy(
                tenant_id=tenant.id,
                action_name="initiate_shopify_return",
                provider="shopify",
                mode="auto_execute",
                max_auto_amount=50.0,
                allowed_channels_json=["voice"],
                enabled=True,
            )
        )
        db.commit()

        # SI-ACT-06: deny mode -> 403
        with pytest.raises(ActionEngineError) as exc_deny:
            engine.execute(
                db,
                tenant_id=tenant.id,
                action_name="cancel_bulk_orders",
                arguments={"order_ids": ["1", "2"]},
                idempotency_key=f"idem-deny-{uuid.uuid4().hex[:6]}",
                channel="dashboard",
                actor_user_id=users["Admin"].id,
            )
        assert exc_deny.value.status_code == 403

        # Disallowed channel -> 403
        with pytest.raises(ActionEngineError) as exc_ch:
            engine.execute(
                db,
                tenant_id=tenant.id,
                action_name="initiate_shopify_return",
                arguments={"order_number": "1001", "amount_usd": 20.0},
                idempotency_key=f"idem-ch-{uuid.uuid4().hex[:6]}",
                channel="widget",
                actor_user_id=users["Admin"].id,
            )
        assert exc_ch.value.status_code == 403

        # Reject flow (SI-ACT-10): zero upstream calls
        db.query(models.ActionPolicy).filter_by(
            tenant_id=tenant.id, action_name="initiate_shopify_return"
        ).update({"allowed_channels_json": None, "mode": "require_human_approval"})
        db.commit()
        paused = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="initiate_shopify_return",
            arguments={"order_number": "1005", "amount_usd": 99.0},
            idempotency_key=f"idem-rej-{uuid.uuid4().hex[:6]}",
            channel="dashboard",
            actor_user_id=users["Admin"].id,
        )
        rej = engine.reject_request(
            db,
            tenant_id=tenant.id,
            approval_id=paused["approval_request_id"],
            approver=users["Admin"],
            decision_reason="Outside return window",
        )
        assert rej["status"] == "rejected"
        assert len(fake.calls) == 0

        # Rollback flag GOVERNED_ACTIONS_ENABLED=false -> 503
        monkeypatch.setenv("GOVERNED_ACTIONS_ENABLED", "false")
        with pytest.raises(ActionEngineError) as exc_off:
            engine.execute(
                db,
                tenant_id=tenant.id,
                action_name="initiate_shopify_return",
                arguments={"order_number": "1006", "amount_usd": 10.0},
                idempotency_key=f"idem-off-{uuid.uuid4().hex[:6]}",
                channel="dashboard",
                actor_user_id=users["Admin"].id,
            )
        assert exc_off.value.status_code == 503
    finally:
        db.close()


def test_clinic_reschedule_hitl_and_hmac_signed_delivery(monkeypatch):
    from services import action_engine as ae_mod
    from services.action_engine import GovernedActionEngine, sign_webhook_payload
    from services.crypto_service import encrypt_secret

    # Stub SSRF validator for deterministic offline test (public URL allowed)
    monkeypatch.setattr(ae_mod, "validate_fetch_url", lambda url: url)

    db = SessionLocal()
    try:
        tenant, users = _make_tenant_and_users(db, slug_prefix="medvista")
        secret = "clinic-wh-secret-123"
        db.add(
            models.ActionPolicy(
                tenant_id=tenant.id,
                action_name="reschedule_appointment",
                provider="webhook",
                mode="require_human_approval",
                webhook_url="https://hooks.example.com/clinic/reschedule",
                encrypted_webhook_secret=encrypt_secret(secret),
                enabled=True,
            )
        )
        db.commit()

        captured: List[Dict[str, Any]] = []

        def fake_transport(url: str, raw_body: bytes, headers: Dict[str, str]) -> Dict[str, Any]:
            captured.append({"url": url, "raw_body": raw_body, "headers": headers})
            return {"reference": "APPT-991"}

        engine = GovernedActionEngine(webhook_transport=fake_transport)
        paused = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="reschedule_appointment",
            arguments={"appointment_id": "A-42", "new_slot": "2026-12-28T10:00:00Z"},
            idempotency_key=f"idem-mv-{uuid.uuid4().hex[:6]}",
            channel="dashboard",
            actor_user_id=users["Admin"].id,
        )
        assert paused["status"] == "pending_approval"
        assert len(captured) == 0

        res = engine.approve_request(
            db, tenant_id=tenant.id, approval_id=paused["approval_request_id"], approver=users["Admin"]
        )
        assert res["status"] == "executed"
        assert res["external_reference"] == "APPT-991"
        assert len(captured) == 1
        sig = captured[0]["headers"]["X-DataSpeak-Signature-256"]
        assert hmac.compare_digest(sig, sign_webhook_payload(captured[0]["raw_body"], secret))
    finally:
        db.close()


def test_e2e_approve_75_return_notifies_conversation_and_escalation():
    from routers import actions as actions_router
    from services.action_engine import GovernedActionEngine, clear_resolution_hooks, register_resolution_hook

    db = SessionLocal()
    try:
        tenant, users = _make_tenant_and_users(db, slug_prefix="si3e2e")
        conv = models.Conversation(tenant_id=tenant.id, user_id=users["Admin"].id, title="Widget return thread")
        db.add(conv)
        db.flush()

        esc = models.SupportEscalation(
            tenant_id=tenant.id,
            channel="web_voice",
            status="open",
            summary_text="Customer wants a $75 return on order #3001",
            widget_session_id=f"ws-{uuid.uuid4().hex[:8]}",
        )
        db.add(esc)
        db.flush()

        db.add(
            models.ActionPolicy(
                tenant_id=tenant.id,
                action_name="initiate_shopify_return",
                provider="shopify",
                mode="auto_execute",
                max_auto_amount=50.0,
                enabled=True,
            )
        )
        db.commit()

        hook_events: List[Dict[str, Any]] = []
        clear_resolution_hooks()
        register_resolution_hook(hook_events.append)

        fake = _FakeActionConnector()
        engine = GovernedActionEngine(connector_factory=lambda inst, _db: fake)
        engine.register_action_spec(fake.list_action_specs()[0], provider="shopify")

        app.dependency_overrides[actions_router.get_action_engine] = lambda: engine
        try:
            client = TestClient(app)
            hdr = _auth_headers(users["Admin"])

            # Step 1: Execute $75 return -> paused for HITL (202)
            r_exec = client.post(
                "/api/actions/execute",
                headers=hdr,
                json={
                    "action_name": "initiate_shopify_return",
                    "arguments": {"order_number": "3001", "amount_usd": 75.0, "reason": "wrong size"},
                    "idempotency_key": f"idem-e2e-{uuid.uuid4().hex[:6]}",
                    "conversation_id": conv.id,
                    "escalation_id": esc.id,
                    "transcript_excerpt": "Order #3001 arrived in the wrong size.",
                },
            )
            assert r_exec.status_code == 202
            approval_id = r_exec.json()["approval_request_id"]
            assert len(fake.calls) == 0

            # Step 2: Approve as Tenant Admin -> executes once & notifies both threads
            r_app1 = client.post(
                f"/api/actions/approvals/{approval_id}/approve",
                headers=hdr,
                json={"decision_reason": "Verified receipt"},
            )
            assert r_app1.status_code == 200
            assert r_app1.json()["status"] == "executed"
            assert len(fake.calls) == 1

            # Step 3: Re-approve -> cached, zero extra upstream call
            r_app2 = client.post(
                f"/api/actions/approvals/{approval_id}/approve",
                headers=hdr,
                json={"decision_reason": "Duplicate click"},
            )
            assert r_app2.status_code == 200
            assert r_app2.json()["replayed_cached"] is True
            assert len(fake.calls) == 1

            # Step 4: Verify Option A dual-append & resolution hook
            conv_msgs = db.query(models.Message).filter_by(conversation_id=conv.id).all()
            esc_msgs = db.query(models.SupportEscalationMessage).filter_by(escalation_id=esc.id).all()
            assert len(conv_msgs) == 1 and conv_msgs[0].sender_role == "assistant"
            assert "RET-001" in conv_msgs[0].content
            assert len(esc_msgs) == 1 and esc_msgs[0].sender_role == "system"
            assert "RET-001" in esc_msgs[0].content_masked
            assert len(hook_events) == 1 and hook_events[0]["decision"] == "approved"
        finally:
            app.dependency_overrides.pop(actions_router.get_action_engine, None)
            clear_resolution_hooks()
    finally:
        db.close()


def test_review_fix_nan_negative_amount_and_blank_required_string_rejected():
    from services.action_engine import ActionEngineError, GovernedActionEngine

    db = SessionLocal()
    try:
        tenant, users = _make_tenant_and_users(db, slug_prefix="si3fix1")
        fake = _FakeActionConnector()
        engine = GovernedActionEngine(connector_factory=lambda _i, _db: fake)
        engine.register_action_spec(fake.list_action_specs()[0], provider="shopify")

        for bad_args in (
            {"order_number": "1001", "amount_usd": float("nan")},
            {"order_number": "1001", "amount_usd": float("inf")},
            {"order_number": "1001", "amount_usd": -25.0},
            {"order_number": "   ", "amount_usd": 10.0},
        ):
            with pytest.raises(ActionEngineError) as exc_info:
                engine.execute(
                    db,
                    tenant_id=tenant.id,
                    action_name="initiate_shopify_return",
                    arguments=bad_args,
                    idempotency_key=f"idem-badval-{uuid.uuid4().hex[:6]}",
                    channel="dashboard",
                    actor_user_id=users["Admin"].id,
                )
            assert exc_info.value.status_code == 422
        assert len(fake.calls) == 0
    finally:
        db.close()


def test_review_fix_cross_action_idempotency_key_returns_409():
    from services.action_engine import ActionEngineError, GovernedActionEngine

    db = SessionLocal()
    try:
        tenant, users = _make_tenant_and_users(db, slug_prefix="si3fix2")
        fake = _FakeActionConnector()
        engine = GovernedActionEngine(connector_factory=lambda _i, _db: fake)
        for sp in fake.list_action_specs():
            engine.register_action_spec(sp, provider="shopify")

        key = f"idem-cross-act-{uuid.uuid4().hex[:6]}"
        r1 = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="initiate_shopify_return",
            arguments={"order_number": "1001", "amount_usd": 75.0},
            idempotency_key=key,
            channel="dashboard",
            actor_user_id=users["Admin"].id,
        )
        assert r1["status"] == "pending_approval"

        # Same idempotency_key on a different action_name must return 409
        with pytest.raises(ActionEngineError) as exc_info:
            engine.execute(
                db,
                tenant_id=tenant.id,
                action_name="cancel_bulk_orders",
                arguments={"order_number": "1001", "amount_usd": 75.0, "order_ids": ["1"]},
                idempotency_key=key,
                channel="dashboard",
                actor_user_id=users["Admin"].id,
            )
        assert exc_info.value.status_code == 409
    finally:
        db.close()


def test_review_fix_webhook_missing_secret_fails_closed_422(monkeypatch):
    from services import action_engine as ae_mod
    from services.action_engine import ActionEngineError, GovernedActionEngine

    monkeypatch.setattr(ae_mod, "validate_fetch_url", lambda url: url)
    db = SessionLocal()
    try:
        tenant, users = _make_tenant_and_users(db, slug_prefix="si3fix3")
        db.add(
            models.ActionPolicy(
                tenant_id=tenant.id,
                action_name="reschedule_appointment",
                provider="webhook",
                mode="auto_execute",
                webhook_url="https://hooks.example.com/clinic",
                encrypted_webhook_secret=None,
                enabled=True,
            )
        )
        db.commit()
        called = []
        engine = GovernedActionEngine(webhook_transport=lambda u, b, h: called.append(u) or {"reference": "X"})
        with pytest.raises(ActionEngineError) as exc_info:
            engine.execute(
                db,
                tenant_id=tenant.id,
                action_name="reschedule_appointment",
                arguments={"appointment_id": "A-9", "new_slot": "2026-12-30T10:00:00Z"},
                idempotency_key=f"idem-nosec-{uuid.uuid4().hex[:6]}",
                channel="dashboard",
                actor_user_id=users["Admin"].id,
            )
        assert exc_info.value.status_code == 422
        assert len(called) == 0
    finally:
        db.close()


def test_review_fix_shopify_execute_action_without_transport_fails_closed():
    from services.connectors.shopify_connector import ShopifyConnector

    conn = ShopifyConnector(shop_domain="northstar.myshopify.com", tenant_id=1, installation_id=1)
    out = conn.execute_action(
        "initiate_shopify_return",
        {"order_number": "1001", "amount_usd": 35.0},
        idempotency_key="idem-failclosed",
    )
    assert out.ok is False
    assert out.status == "failed"
    assert out.error_code == "not_configured"


def test_review_fix_decision_reason_pii_masked_in_escalation_thread():
    from services.action_engine import GovernedActionEngine

    db = SessionLocal()
    try:
        tenant, users = _make_tenant_and_users(db, slug_prefix="si3fix5")
        esc = models.SupportEscalation(
            tenant_id=tenant.id,
            channel="web_voice",
            status="open",
            summary_text="Return escalation",
            widget_session_id=f"ws-{uuid.uuid4().hex[:8]}",
        )
        db.add(esc)
        db.flush()

        fake = _FakeActionConnector()
        engine = GovernedActionEngine(connector_factory=lambda _i, _db: fake)
        engine.register_action_spec(fake.list_action_specs()[0], provider="shopify")
        paused = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="initiate_shopify_return",
            arguments={"order_number": "1001", "amount_usd": 80.0},
            idempotency_key=f"idem-pii-{uuid.uuid4().hex[:6]}",
            channel="dashboard",
            actor_user_id=users["Admin"].id,
            escalation_id=esc.id,
        )
        engine.reject_request(
            db,
            tenant_id=tenant.id,
            approval_id=paused["approval_request_id"],
            approver=users["Admin"],
            decision_reason="Email jane.doe@example.com or SSN 123-45-6789 not matched",
        )
        msg = db.query(models.SupportEscalationMessage).filter_by(escalation_id=esc.id).first()
        assert msg is not None
        assert "123-45-6789" not in msg.content_masked
        assert "jane.doe@example.com" not in msg.content_masked
    finally:
        db.close()

