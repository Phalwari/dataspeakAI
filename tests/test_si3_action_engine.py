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
