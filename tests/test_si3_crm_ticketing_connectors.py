"""Offline CRM, ticketing, webhook HMAC/replay, PII flag, and SSRF test suite (SI-3.1-B-T04)."""
from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import uuid
from typing import Any, Dict, List

import httpx
import pytest
from fastapi.testclient import TestClient

import models
from auth import create_access_token
from database import SessionLocal
from main import app
from services.action_engine import ActionEngineError, GovernedActionEngine, list_all_action_specs
from services.connectors import (
    hubspot_connector,
    jira_connector,
    salesforce_connector,
    shopify_connector,
    zendesk_connector,
)
from services.connectors.base import ActionCapableConnector
from services.connectors.hubspot_connector import HubSpotConnector
from services.connectors.jira_connector import JiraConnector
from services.connectors.registry import default_registry
from services.connectors.salesforce_connector import SalesforceConnector
from services.connectors.shopify_connector import ShopifyConnector
from services.connectors.warehouse import ConnectorWarehouseManager
from services.connectors.zendesk_connector import ZendeskConnector
from services.crypto_service import encrypt_secret


def _make_tenant_admin(db):
    suffix = uuid.uuid4().hex[:8]
    tenant = models.Tenant(name=f"si3-conn-{suffix}", plan="enterprise", status="active")
    db.add(tenant)
    db.flush()
    admin = models.User(
        email=f"admin-{suffix}@example.com",
        hashed_password="hashed-password-placeholder",
        full_name="Admin",
        role="Admin",
        tenant_id=tenant.id,
        is_verified=True,
        is_active=True,
    )
    db.add(admin)
    db.commit()
    token = create_access_token({"sub": admin.email, "user_id": admin.id, "tenant_id": tenant.id, "role": admin.role})
    return tenant, admin, {"Authorization": f"Bearer {token}"}


def test_registry_parity_all_five_providers():
    providers = set(default_registry.list_providers())
    assert {"hubspot", "jira", "salesforce", "shopify", "zendesk"}.issubset(providers)
    assert issubclass(ShopifyConnector, ActionCapableConnector)
    assert issubclass(ZendeskConnector, ActionCapableConnector)
    assert issubclass(JiraConnector, ActionCapableConnector)
    assert issubclass(HubSpotConnector, ActionCapableConnector)

    spec_names = {s["name"] for s in list_all_action_specs()}
    assert {
        "initiate_shopify_return",
        "create_zendesk_ticket",
        "create_jira_issue",
        "log_hubspot_note",
        "reschedule_appointment",
    }.issubset(spec_names)


def test_zendesk_sync_pii_flags_and_create_ticket_with_transcript(tmp_path, monkeypatch):
    monkeypatch.setenv("CONNECTOR_WAREHOUSE_DIR", str(tmp_path))
    db = SessionLocal()
    try:
        tenant, admin, _ = _make_tenant_admin(db)
        inst = models.ConnectorInstallation(
            tenant_id=tenant.id, provider="zendesk", external_account_id="ns-support", status="active"
        )
        db.add(inst)
        db.commit()

        captured: List[Dict[str, Any]] = []

        def fake_transport(method, path, payload):
            captured.append({"method": method, "path": path, "payload": payload})
            return {"ticket": {"id": 4455}}

        wh = ConnectorWarehouseManager()
        conn = ZendeskConnector(
            tenant_id=tenant.id,
            installation_id=inst.id,
            account_identifier="ns-support",
            transport=fake_transport,
            warehouse=wh,
        )
        res = conn.sync_initial(
            override_bundle={
                "tickets": [{"id": "1", "subject": "Order late", "status": "open", "priority": "high"}],
                "users": [{"id": "u1", "name": "Jane", "email": "jane@example.com", "phone": "+15551234567"}],
                "organizations": [{"id": "o1", "name": "NorthStar", "domain": "northstar.shop"}],
            }
        )
        assert res.records_synced == 3
        db_conn = wh.register_database_connection(
            db, tenant_id=tenant.id, installation=inst, shop_domain="ns-support"
        )
        pii_cols = (
            db.query(models.ColumnMetadata)
            .join(models.TableMetadata, models.ColumnMetadata.table_id == models.TableMetadata.id)
            .join(models.DatabaseSchema, models.TableMetadata.schema_id == models.DatabaseSchema.id)
            .filter(
                models.DatabaseSchema.connection_id == db_conn.id,
                models.TableMetadata.table_name == "users",
                models.ColumnMetadata.is_pii.is_(True),
            )
            .all()
        )
        assert {"email", "phone"}.issubset({c.column_name for c in pii_cols})

        # SI-ACT-07: create_zendesk_ticket attaches transcript
        out = conn.execute_action(
            "create_zendesk_ticket",
            {"subject": "Refund Help", "description": "Customer asked for refund", "transcript": "User: Where is order #1001?"},
            idempotency_key="idem-zd-07",
        )
        assert out.ok is True
        assert out.external_reference == "4455"
        assert out.data["has_transcript"] is True
        assert "Where is order #1001?" in captured[0]["payload"]["ticket"]["comment"]["body"]
    finally:
        db.close()


def test_jira_sync_and_create_issue_external_reference(tmp_path, monkeypatch):
    monkeypatch.setenv("CONNECTOR_WAREHOUSE_DIR", str(tmp_path))
    wh = ConnectorWarehouseManager()
    conn = JiraConnector(
        tenant_id=101,
        installation_id=102,
        account_identifier="northstar.atlassian.net",
        transport=lambda m, p, b: {"key": "NS-108"},
        warehouse=wh,
    )
    res = conn.sync_initial(
        override_bundle={
            "issues": [{"id": "100", "key": "NS-100", "project_key": "NS", "summary": "Bug", "status": "Open"}],
            "projects": [{"id": "p1", "key": "NS", "name": "NorthStar"}],
        }
    )
    assert res.records_synced == 2
    out = conn.execute_action(
        "create_jira_issue",
        {"project": "NS", "summary": "Checkout error", "description": "500 on payment"},
        idempotency_key="idem-jira-08",
    )
    assert out.ok is True
    assert out.external_reference == "NS-108"


def test_hubspot_sync_pii_flags_lookup_and_log_note_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("CONNECTOR_WAREHOUSE_DIR", str(tmp_path))
    db = SessionLocal()
    try:
        tenant, admin, _ = _make_tenant_admin(db)
        inst = models.ConnectorInstallation(
            tenant_id=tenant.id, provider="hubspot", external_account_id="portal-cp", status="active"
        )
        db.add(inst)
        db.commit()

        wh = ConnectorWarehouseManager()
        conn = HubSpotConnector(
            tenant_id=tenant.id,
            installation_id=inst.id,
            account_identifier="portal-cp",
            transport=lambda m, p, b: {"id": "HS-99"},
            warehouse=wh,
        )
        res = conn.sync_initial(
            override_bundle={
                "contacts": [{"id": "c1", "first_name": "Sam", "last_name": "Lee", "email": "sam@acme.io", "phone": "555-0100"}],
                "companies": [{"id": "co1", "name": "Acme Corp", "domain": "acme.io", "industry": "SaaS"}],
                "deals": [{"id": "d1", "deal_name": "Acme Renewal", "stage": "closedwon", "amount": 12000.0}],
            }
        )
        assert res.records_synced == 3
        db_conn = wh.register_database_connection(
            db, tenant_id=tenant.id, installation=inst, shop_domain="portal-cp"
        )
        pii_cols = (
            db.query(models.ColumnMetadata)
            .join(models.TableMetadata, models.ColumnMetadata.table_id == models.TableMetadata.id)
            .join(models.DatabaseSchema, models.TableMetadata.schema_id == models.DatabaseSchema.id)
            .filter(
                models.DatabaseSchema.connection_id == db_conn.id,
                models.TableMetadata.table_name == "contacts",
                models.ColumnMetadata.is_pii.is_(True),
            )
            .all()
        )
        assert {"email", "phone"}.issubset({c.column_name for c in pii_cols})

        lookup = conn.get_agent_tools()["lookup_crm_account"](query="Acme")
        assert lookup.ok is True
        assert lookup.data["companies"][0]["name"] == "Acme Corp"

        # SI-ACT-14: log_hubspot_note via GovernedActionEngine idempotently
        engine = GovernedActionEngine(connector_factory=lambda _i, _db: conn)
        r1 = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="log_hubspot_note",
            arguments={"body": "Follow-up call completed", "company_id": "co1"},
            idempotency_key=f"idem-cp-014-{uuid.uuid4().hex[:6]}",
            channel="dashboard",
            actor_user_id=admin.id,
        )
        r2 = engine.execute(
            db,
            tenant_id=tenant.id,
            action_name="log_hubspot_note",
            arguments={"body": "Follow-up call completed", "company_id": "co1"},
            idempotency_key=r1["idempotency_key"],
            channel="dashboard",
            actor_user_id=admin.id,
        )
        assert r1["status"] == "executed"
        assert r2["replayed_cached"] is True
    finally:
        db.close()


def test_salesforce_sync_pii_flags_and_lookup_crm_account(tmp_path, monkeypatch):
    monkeypatch.setenv("CONNECTOR_WAREHOUSE_DIR", str(tmp_path))
    db = SessionLocal()
    try:
        tenant, admin, _ = _make_tenant_admin(db)
        inst = models.ConnectorInstallation(
            tenant_id=tenant.id, provider="salesforce", external_account_id="org-sf", status="active"
        )
        db.add(inst)
        db.commit()

        wh = ConnectorWarehouseManager()
        conn = SalesforceConnector(
            tenant_id=tenant.id,
            installation_id=inst.id,
            account_identifier="org-sf",
            warehouse=wh,
        )
        res = conn.sync_initial(
            override_bundle={
                "accounts": [{"id": "a1", "name": "Globex", "domain": "globex.com", "industry": "Tech", "annual_revenue": 500000.0}],
                "contacts": [{"id": "c1", "name": "Pat", "email": "pat@globex.com", "phone": "555-0200", "mobile_phone": "555-0201"}],
                "opportunities": [],
                "cases": [],
            }
        )
        assert res.records_synced == 2
        db_conn = wh.register_database_connection(
            db, tenant_id=tenant.id, installation=inst, shop_domain="org-sf"
        )
        pii_cols = (
            db.query(models.ColumnMetadata)
            .join(models.TableMetadata, models.ColumnMetadata.table_id == models.TableMetadata.id)
            .join(models.DatabaseSchema, models.TableMetadata.schema_id == models.DatabaseSchema.id)
            .filter(
                models.DatabaseSchema.connection_id == db_conn.id,
                models.TableMetadata.table_name == "contacts",
                models.ColumnMetadata.is_pii.is_(True),
            )
            .all()
        )
        assert {"email", "phone", "mobile_phone"}.issubset({c.column_name for c in pii_cols})
        found = conn.get_agent_tools()["lookup_crm_account"](query="Globex")
        assert found.ok is True
        assert found.data["accounts"][0]["name"] == "Globex"
    finally:
        db.close()


def test_shopify_return_action_spec_and_execution():
    conn = ShopifyConnector(shop_domain="northstar.myshopify.com", tenant_id=1, installation_id=1)
    specs = conn.list_action_specs()
    assert specs[0].name == "initiate_shopify_return"
    assert specs[0].max_auto_amount_usd == 50.0
    out = conn.execute_action(
        "initiate_shopify_return",
        {"order_number": "#1001", "amount_usd": 35.0, "reason": "damaged"},
        idempotency_key="idem-sh-01",
        action_transport=lambda _name, payload: {"return_id": f"RET-{payload['order_number']}-OK"},
    )
    assert out.ok is True
    assert out.external_reference.startswith("RET-1001-")


def test_connector_429_retry_after_backoff():
    calls = {"n": 0}
    sleeps: List[float] = []

    def flaky_transport(method, path, payload):
        calls["n"] += 1
        if calls["n"] == 1:
            req = httpx.Request(method, f"https://ns.zendesk.com{path}")
            resp = httpx.Response(429, headers={"Retry-After": "0.5"}, request=req)
            raise httpx.HTTPStatusError("Rate limited", request=req, response=resp)
        return {"ticket": {"id": 9001}}

    conn = ZendeskConnector(transport=flaky_transport, sleep_fn=sleeps.append)
    out = conn.execute_action(
        "create_zendesk_ticket",
        {"subject": "Retry test", "description": "Testing 429 backoff"},
        idempotency_key="idem-429",
    )
    assert out.ok is True
    assert calls["n"] == 2
    assert sleeps == [0.5]


def test_webhook_hmac_verification_and_replay_dedup():
    db = SessionLocal()
    try:
        tenant, admin, hdr = _make_tenant_admin(db)
        client = TestClient(app)
        secret = "zd-secret-xyz"
        account_id = f"zd-acct-{uuid.uuid4().hex[:6]}"
        connect_res = client.post(
            "/api/connectors/zendesk/connect",
            headers=hdr,
            json={"account_identifier": account_id, "access_token": "tok-123", "email": "ops@ns.io", "webhook_secret": secret},
        )
        assert connect_res.status_code == 200

        raw = json.dumps({"id": "t-1", "subject": "Hello", "status": "open"}).encode("utf-8")
        good_sig = "sha256=" + hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        event_id = f"evt-{uuid.uuid4().hex[:8]}"
        base_hdrs = {
            "X-DataSpeak-Account-Id": account_id,
            "X-DataSpeak-Event-Id": event_id,
            "X-DataSpeak-Topic": "ticket.created",
            "Content-Type": "application/json",
        }

        bad = client.post("/api/connectors/zendesk/webhooks", content=raw, headers={**base_hdrs, "X-DataSpeak-Signature-256": "sha256=deadbeef"})
        assert bad.status_code == 401

        r1 = client.post("/api/connectors/zendesk/webhooks", content=raw, headers={**base_hdrs, "X-DataSpeak-Signature-256": good_sig})
        r2 = client.post("/api/connectors/zendesk/webhooks", content=raw, headers={**base_hdrs, "X-DataSpeak-Signature-256": good_sig})
        assert r1.status_code == 200 and r1.json()["status"] == "processed"
        assert r2.status_code == 200 and r2.json()["status"] == "duplicate_ignored"
    finally:
        db.close()


def test_clinic_reschedule_webhook_blocks_ssrf():
    db = SessionLocal()
    try:
        tenant, admin, _ = _make_tenant_admin(db)
        called = []
        engine = GovernedActionEngine(webhook_transport=lambda u, b, h: called.append(u) or {"reference": "NO"})

        for ssrf_url in ("http://169.254.169.254/latest/meta-data/", "http://127.0.0.1:8000/internal"):
            policy = db.query(models.ActionPolicy).filter_by(tenant_id=tenant.id, action_name="reschedule_appointment").first()
            if policy is None:
                policy = models.ActionPolicy(
                    tenant_id=tenant.id,
                    action_name="reschedule_appointment",
                    provider="webhook",
                    mode="auto_execute",
                    webhook_url=ssrf_url,
                    encrypted_webhook_secret=encrypt_secret("s"),
                    enabled=True,
                )
                db.add(policy)
            else:
                policy.webhook_url = ssrf_url
            db.commit()

            with pytest.raises(ActionEngineError) as exc_info:
                engine.execute(
                    db,
                    tenant_id=tenant.id,
                    action_name="reschedule_appointment",
                    arguments={"appointment_id": "A-1", "new_slot": "2026-12-29T09:00:00Z"},
                    idempotency_key=f"idem-ssrf-{uuid.uuid4().hex[:6]}",
                    channel="dashboard",
                    actor_user_id=admin.id,
                )
            assert exc_info.value.status_code == 403
            assert exc_info.value.code == "ssrf_blocked"
        assert len(called) == 0
    finally:
        db.close()
