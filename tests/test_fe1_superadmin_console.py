"""
tests/test_fe1_superadmin_console.py
------------------------------------
Phase FE-1.1-A — Platform Superadmin telemetry & audited write controls.

Select subsets with ``-k telemetry``, ``-k llm``, ``-k write``, ``-k audit``, ``-k privacy``.
"""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

import models
from auth import create_access_token
from dependencies import get_authenticated_api_key
from services.usage_ledger_service import current_billing_period

REASON = {"reason": "Abuse investigation ticket #42"}


def _bearer(user):
    token = create_access_token({"sub": user.email, "tv": user.token_version, "tenant_id": user.tenant_id})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def actors(nr0_scenario):
    users = nr0_scenario["users"]
    return {
        "platform": _bearer(users["u0_superadmin"]),
        "tenant_admin": _bearer(users["u1_admin"]),
    }


@pytest.fixture
def t1(nr0_scenario):
    return nr0_scenario["tenants"]["t1"]


def _audit_count(db, action=None):
    q = db.query(models.PlatformAuditLog)
    if action:
        q = q.filter(models.PlatformAuditLog.action == action)
    return q.count()


def _add_api_key(db, tenant_id, raw="omq_live_fe1_console_test_key_0001"):
    key = models.ApiKey(
        tenant_id=tenant_id, name="FE-1 key",
        hashed_key=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        key_prefix=raw[:12], status="active",
    )
    db.add(key)
    db.commit()
    return raw, key


def _add_ledger(db, tenant_id, tokens, cost, units=10, created_at=None, request_id=None):
    entry = models.UsageLedgerEntry(
        request_id=request_id or f"req-{tenant_id}-{tokens}-{cost}",
        tenant_id=tenant_id, feature="query", billing_period=current_billing_period(),
        provider="gemini", model_name="gemini-2.5-flash",
        provider_total_tokens=tokens, billable_units=units, operational_cost_usd=cost,
        created_at=created_at or datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(entry)
    db.commit()
    return entry


def _write_routes(tenant_id):
    return [
        ("post", f"/api/admin/tenants/{tenant_id}/suspend", REASON),
        ("post", f"/api/admin/tenants/{tenant_id}/reactivate", REASON),
        ("put", f"/api/admin/tenants/{tenant_id}/quota-override", {"monthly_query_limit": 10, **REASON}),
        ("post", f"/api/admin/tenants/{tenant_id}/revoke-keys", REASON),
        ("post", f"/api/admin/tenants/{tenant_id}/rebuild-index", REASON),
    ]


def _all_routes(tenant_id):
    return [
        ("get", f"/api/admin/tenants/{tenant_id}", None),
        ("get", "/api/admin/llm-telemetry", None),
        ("get", "/api/admin/audit-logs", None),
        *_write_routes(tenant_id),
    ]


def _call(client, method, path, body, headers=None):
    kwargs = {"headers": headers or {}}
    if body is not None:
        kwargs["json"] = body
    return getattr(client, method)(path, **kwargs)


# ---------------------------------------------------------------------------
# RBAC boundary (every FE-1 route)
# ---------------------------------------------------------------------------

def test_fe1_every_admin_route_rejects_unauthenticated_and_tenant_admin(isolated_app, actors, t1, isolated_db):
    for method, path, body in _all_routes(t1.id):
        assert _call(isolated_app, method, path, body).status_code == 401, path
        resp = _call(isolated_app, method, path, body, actors["tenant_admin"])
        assert resp.status_code == 403, f"{path}: {resp.text}"
    isolated_db.refresh(t1)
    assert t1.status == "active"
    assert _audit_count(isolated_db) == 0


# ---------------------------------------------------------------------------
# FE-1.1-A-T01 — telemetry
# ---------------------------------------------------------------------------

def test_fe1_telemetry_tenant_list_reports_real_period_cost_and_limits(isolated_app, actors, nr0_scenario, isolated_db):
    t1, t2 = nr0_scenario["tenants"]["t1"], nr0_scenario["tenants"]["t2"]
    _add_ledger(isolated_db, t1.id, tokens=1200, cost=0.25, request_id="a")
    _add_ledger(isolated_db, t1.id, tokens=800, cost=0.15, request_id="b")
    _add_ledger(isolated_db, t2.id, tokens=50, cost=0.01, request_id="c")

    resp = isolated_app.get("/api/admin/tenants", headers=actors["platform"])
    assert resp.status_code == 200, resp.text
    rows = {r["id"]: r for r in resp.json()}
    assert rows[t1.id]["period_tokens"] == 2000
    assert rows[t1.id]["period_cost_usd"] == pytest.approx(0.40)
    assert rows[t2.id]["period_tokens"] == 50
    assert rows[t1.id]["databases"] == 1 and rows[t1.id]["status"] == "active"
    assert rows[t1.id]["quota_source"] != "override"


def test_fe1_telemetry_tenant_detail_counts_and_override(isolated_app, actors, t1, isolated_db):
    _add_api_key(isolated_db, t1.id)
    isolated_db.add(models.TenantQuotaOverride(tenant_id=t1.id, monthly_query_limit=4, max_databases=3, reason="Pilot"))
    isolated_db.add(models.QueryLog(tenant_id=t1.id, status="success"))
    isolated_db.commit()

    resp = isolated_app.get(f"/api/admin/tenants/{t1.id}", headers=actors["platform"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "active"
    assert body["counts"] == {
        "users": body["counts"]["users"], "databases": 1, "documents": 2,
        "active_api_keys": 1, "enabled_widget_keys": 1, "total_queries": 1,
    }
    assert body["counts"]["users"] >= 2
    assert body["limits"]["quota_source"] == "override"
    assert body["limits"]["monthly_query_limit"] == 4 and body["limits"]["max_databases"] == 3
    assert body["usage_percent"] == 25  # 1 period query / 4

    listing = {r["id"]: r for r in isolated_app.get("/api/admin/tenants", headers=actors["platform"]).json()}
    assert listing[t1.id]["quota_source"] == "override" and listing[t1.id]["usage"] == 25


def test_fe1_telemetry_tenant_detail_unknown_tenant_404(isolated_app, actors):
    assert isolated_app.get("/api/admin/tenants/987654", headers=actors["platform"]).status_code == 404


# ---------------------------------------------------------------------------
# FE-1.1-A-T02 — LLM gateway telemetry
# ---------------------------------------------------------------------------

def test_fe1_llm_telemetry_masks_keys_and_zero_fills_30_days(isolated_app, actors, t1, isolated_db):
    from services.llm_metrics import llm_metrics

    llm_metrics.reset()
    try:
        llm_metrics.record_request("gemini", "gemini-2.5-flash", tenant_id=t1.id, prompt_tokens=10,
                                   completion_tokens=5, latency_ms=120.0, masked_key="...abcd", tier="fast")
        llm_metrics.record_request("groq", "llama", tenant_id=t1.id, latency_ms=300.0, status_code=429,
                                   error="rate limited", masked_key="...wxyz", tier="strong")
        llm_metrics.record_key_cooldown("...wxyz", "groq", 60.0)
        _add_ledger(isolated_db, t1.id, tokens=300, cost=0.05, request_id="today")
        _add_ledger(isolated_db, t1.id, tokens=999, cost=9.0, request_id="old",
                    created_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=45))

        resp = isolated_app.get("/api/admin/llm-telemetry", headers=actors["platform"])
        assert resp.status_code == 200, resp.text
        body = resp.json()
        gw = body["gateway"]
        assert gw["total_requests"] == 2
        assert gw["requests_by_tier"] == {"fast": 1, "strong": 1}
        assert gw["error_count"] >= 1 and 0 < gw["error_rate"] <= 1
        assert {k["masked_key"] for k in gw["keys"]["details"]} == {"...abcd", "...wxyz"}
        assert all(k["masked_key"].startswith("...") and len(k["masked_key"]) <= 7 for k in gw["keys"]["details"])
        cooling = next(k for k in gw["keys"]["details"] if k["masked_key"] == "...wxyz")
        assert cooling["in_cooldown"] is True and cooling["cooldown_remaining_sec"] > 0
        assert "tenant_usage" not in json.dumps(body)

        series = body["daily_usage"]
        assert len(series) == 30
        assert series[-1]["date"] == datetime.now(timezone.utc).date().isoformat()
        assert series[-1]["tokens"] == 300
        assert sum(p["tokens"] for p in series) == 300  # 45-day-old entry excluded
    finally:
        llm_metrics.reset()


# ---------------------------------------------------------------------------
# FE-1.1-A-T03 — audited write controls
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad_reason", [None, "", "   ", "ab"])
def test_fe1_write_requires_non_blank_reason(isolated_app, actors, t1, isolated_db, bad_reason):
    for method, path, body in _write_routes(t1.id):
        payload = {k: v for k, v in body.items() if k != "reason"}
        if bad_reason is not None:
            payload["reason"] = bad_reason
        resp = _call(isolated_app, method, path, payload, actors["platform"])
        assert resp.status_code == 422, f"{path}: {resp.text}"
    isolated_db.refresh(t1)
    assert t1.status == "active"
    assert _audit_count(isolated_db) == 0
    assert isolated_db.query(models.TenantQuotaOverride).count() == 0


def test_fe1_write_each_mutation_writes_exactly_one_audit_row(isolated_app, actors, nr0_scenario, isolated_db):
    t2 = nr0_scenario["tenants"]["t2"]
    expected_actions = ["tenant.suspend", "tenant.reactivate", "tenant.quota_override", "tenant.revoke_keys", "tenant.rebuild_index"]
    with patch("routers.documents.reembed_stored_chunks"):
        for (method, path, body), action in zip(_write_routes(t2.id), expected_actions):
            before = _audit_count(isolated_db)
            resp = _call(isolated_app, method, path, body, actors["platform"])
            assert resp.status_code == 200, f"{path}: {resp.text}"
            assert _audit_count(isolated_db) == before + 1
            row = isolated_db.query(models.PlatformAuditLog).order_by(models.PlatformAuditLog.id.desc()).first()
            assert row.action == action and row.target_tenant_id == t2.id
            assert row.reason == REASON["reason"] and row.actor_email == nr0_scenario["users"]["u0_superadmin"].email
            assert resp.json()["audit_log_id"] == row.id


def test_fe1_write_suspend_blocks_tenant_then_reactivate_restores(isolated_app, actors, nr0_scenario, t1, isolated_db):
    tenant_admin = nr0_scenario["users"]["u1_admin"]
    raw, _ = _add_api_key(isolated_db, t1.id)
    assert isolated_app.get("/api/auth/me", headers=_bearer(tenant_admin)).status_code == 200

    resp = isolated_app.post(f"/api/admin/tenants/{t1.id}/suspend", json=REASON, headers=actors["platform"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "suspended" and resp.json()["changed"] is True

    blocked = isolated_app.get("/api/auth/me", headers=_bearer(tenant_admin))
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "TENANT_SUSPENDED"
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        get_authenticated_api_key(raw_api_key=raw, db=isolated_db)
    assert exc.value.detail["code"] == "TENANT_SUSPENDED"
    widget = isolated_app.post("/api/widget/session", json={"public_key": nr0_scenario["widget_keys"]["wk1"].public_key},
                               headers={"Origin": "https://acme.com"})
    assert widget.status_code == 403 and widget.json()["detail"]["code"] == "TENANT_SUSPENDED"

    # Idempotent: a second suspend changes nothing but is still audited.
    again = isolated_app.post(f"/api/admin/tenants/{t1.id}/suspend", json=REASON, headers=actors["platform"])
    assert again.status_code == 200 and again.json()["changed"] is False

    back = isolated_app.post(f"/api/admin/tenants/{t1.id}/reactivate", json=REASON, headers=actors["platform"])
    assert back.status_code == 200 and back.json()["changed"] is True
    assert isolated_app.get("/api/auth/me", headers=_bearer(tenant_admin)).status_code == 200
    assert get_authenticated_api_key(raw_api_key=raw, db=isolated_db) is not None
    isolated_db.refresh(t1)
    assert (t1.status, t1.suspended_at, t1.suspended_reason) == ("active", None, None)


def test_fe1_write_refuses_to_suspend_acting_admins_own_tenant(isolated_app, nr0_scenario, t1, isolated_db):
    superadmin = nr0_scenario["users"]["u0_superadmin"]
    superadmin.tenant_id = t1.id
    isolated_db.commit()
    resp = isolated_app.post(f"/api/admin/tenants/{t1.id}/suspend", json=REASON, headers=_bearer(superadmin))
    assert resp.status_code == 409
    isolated_db.refresh(t1)
    assert t1.status == "active" and _audit_count(isolated_db) == 0


def test_fe1_write_unknown_tenant_404_without_audit(isolated_app, actors, isolated_db):
    resp = isolated_app.post("/api/admin/tenants/987654/suspend", json=REASON, headers=actors["platform"])
    assert resp.status_code == 404 and _audit_count(isolated_db) == 0


def test_fe1_write_quota_override_upserts(isolated_app, actors, t1, isolated_db):
    path = f"/api/admin/tenants/{t1.id}/quota-override"
    first = isolated_app.put(path, json={"monthly_query_limit": 100, **REASON}, headers=actors["platform"])
    assert first.status_code == 200, first.text
    second = isolated_app.put(path, json={"monthly_query_limit": 250, "max_databases": 2, **REASON}, headers=actors["platform"])
    assert second.status_code == 200, second.text
    rows = isolated_db.query(models.TenantQuotaOverride).filter_by(tenant_id=t1.id).all()
    assert len(rows) == 1 and rows[0].monthly_query_limit == 250 and rows[0].max_databases == 2
    audit = isolated_db.query(models.PlatformAuditLog).order_by(models.PlatformAuditLog.id.desc()).first()
    assert audit.metadata_json["previous"]["monthly_query_limit"] == 100
    assert audit.metadata_json["new"]["monthly_query_limit"] == 250


def test_fe1_write_revoke_keys_disables_api_and_widget_keys(isolated_app, actors, nr0_scenario, t1, isolated_db):
    raw, _ = _add_api_key(isolated_db, t1.id)
    resp = isolated_app.post(f"/api/admin/tenants/{t1.id}/revoke-keys", json=REASON, headers=actors["platform"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["api_keys_revoked"] == 1 and resp.json()["widget_keys_disabled"] == 1
    isolated_db.expire_all()
    assert isolated_db.query(models.ApiKey).filter_by(tenant_id=t1.id, status="active").count() == 0
    assert isolated_db.query(models.WidgetKey).filter_by(tenant_id=t1.id, enabled=True).count() == 0
    # Other tenant untouched
    assert isolated_db.query(models.WidgetKey).filter_by(tenant_id=nr0_scenario["tenants"]["t2"].id, enabled=True).count() == 1
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        get_authenticated_api_key(raw_api_key=raw, db=isolated_db)


def test_fe1_write_rebuild_index_queues_tenant_documents(isolated_app, actors, nr0_scenario, t1, isolated_db, monkeypatch):
    monkeypatch.delenv("CELERY_BROKER_URL", raising=False)
    with patch("routers.documents.reembed_stored_chunks") as reembed, \
         patch("services.llm_cache_service.llm_cache.bump_tenant_doc_epoch") as bump:
        resp = isolated_app.post(f"/api/admin/tenants/{t1.id}/rebuild-index", json=REASON, headers=actors["platform"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["documents_queued"] == 2 and resp.json()["dispatch"] == "background"
    assert sorted(c.args[0] for c in reembed.call_args_list) == [201, 202]
    assert all(c.args[1] == t1.id for c in reembed.call_args_list)
    bump.assert_called_once_with(t1.id)
    assert nr0_scenario["documents"]["doc3"].status == "Completed"  # other tenant untouched


def test_fe1_write_actions_disabled_flag_returns_403(isolated_app, actors, t1, isolated_db, monkeypatch):
    monkeypatch.setenv("SUPERADMIN_WRITE_ACTIONS_ENABLED", "false")
    for method, path, body in _write_routes(t1.id):
        resp = _call(isolated_app, method, path, body, actors["platform"])
        assert resp.status_code == 403, path
        assert resp.json()["detail"]["code"] == "SUPERADMIN_WRITES_DISABLED"
    # Reads stay available
    assert isolated_app.get(f"/api/admin/tenants/{t1.id}", headers=actors["platform"]).status_code == 200
    isolated_db.refresh(t1)
    assert t1.status == "active" and _audit_count(isolated_db) == 0


# ---------------------------------------------------------------------------
# FE-1.1-A-T04 — audit log API
# ---------------------------------------------------------------------------

def test_fe1_audit_logs_paginate_filter_and_order_newest_first(isolated_app, actors, nr0_scenario, isolated_db):
    t1, t2 = nr0_scenario["tenants"]["t1"], nr0_scenario["tenants"]["t2"]
    for tenant in (t1, t2, t1):
        isolated_app.post(f"/api/admin/tenants/{tenant.id}/suspend", json=REASON, headers=actors["platform"])
    isolated_app.post(f"/api/admin/tenants/{t1.id}/reactivate", json=REASON, headers=actors["platform"])

    page = isolated_app.get("/api/admin/audit-logs?limit=2", headers=actors["platform"]).json()
    assert page["total"] == 4 and len(page["items"]) == 2 and page["limit"] == 2
    assert page["items"][0]["action"] == "tenant.reactivate"
    ids = [i["id"] for i in page["items"]]
    assert ids == sorted(ids, reverse=True)

    second = isolated_app.get("/api/admin/audit-logs?limit=2&offset=2", headers=actors["platform"]).json()
    assert {i["id"] for i in second["items"]}.isdisjoint(ids)

    suspends = isolated_app.get("/api/admin/audit-logs?action=tenant.suspend", headers=actors["platform"]).json()
    assert suspends["total"] == 3
    t2_only = isolated_app.get(f"/api/admin/audit-logs?target_tenant_id={t2.id}", headers=actors["platform"]).json()
    assert t2_only["total"] == 1 and t2_only["items"][0]["target_tenant_id"] == t2.id

    assert isolated_app.get("/api/admin/audit-logs?limit=201", headers=actors["platform"]).status_code == 422
    assert isolated_app.get("/api/admin/audit-logs?action=drop.tables", headers=actors["platform"]).status_code == 422


# ---------------------------------------------------------------------------
# Privacy boundary — no tenant content or secrets in any admin response
# ---------------------------------------------------------------------------

FORBIDDEN_KEYS = {"content", "message", "messages", "sql", "generated_sql", "natural_query", "text",
                  "hashed_key", "key_hash", "public_key", "api_key", "encrypted", "secret", "password", "connection_string"}
SEEDED_SECRETS = ["EBITDA", "Project Falcon", "business hours", "pk_live_acme_widget", "omq_live_fe1", "sqlite:///"]


def _keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _keys(v)


def test_fe1_privacy_no_admin_response_contains_tenant_content(isolated_app, actors, t1, isolated_db):
    _add_api_key(isolated_db, t1.id)
    isolated_db.add(models.QueryLog(tenant_id=t1.id, natural_query="EBITDA by region", generated_sql="SELECT secret FROM x"))
    isolated_db.commit()
    isolated_app.post(f"/api/admin/tenants/{t1.id}/suspend", json=REASON, headers=actors["platform"])

    for path in ["/api/admin/tenants", f"/api/admin/tenants/{t1.id}", "/api/admin/llm-telemetry", "/api/admin/audit-logs"]:
        resp = isolated_app.get(path, headers=actors["platform"])
        assert resp.status_code == 200, path
        body = resp.json()
        leaked_keys = {k.lower() for k in _keys(body)} & FORBIDDEN_KEYS
        assert not leaked_keys, f"{path} leaked fields {leaked_keys}"
        text = json.dumps(body)
        for marker in SEEDED_SECRETS:
            assert marker not in text, f"{path} leaked {marker!r}"


# ---------------------------------------------------------------------------
# FE-1 follow-up — operator quota overrides are enforced at request time
# ---------------------------------------------------------------------------

from services import usage_ledger_service  # noqa: E402


def _override(db, tenant_id, **limits):
    db.add(models.TenantQuotaOverride(tenant_id=tenant_id, reason="Operator cap", **limits))
    db.commit()


def _log_queries(db, tenant_id, n, created_at=None):
    for _ in range(n):
        db.add(models.QueryLog(tenant_id=tenant_id, status="success",
                               created_at=created_at or datetime.now(timezone.utc).replace(tzinfo=None)))
    db.commit()


def _assert_query_quota_429(resp):
    assert resp.status_code == 429, resp.text
    detail = resp.json()["detail"]
    assert detail["code"] == "QUERY_QUOTA_EXCEEDED" and detail["limit"] == 2 and detail["used"] == 2
    assert int(resp.headers["Retry-After"]) > 0


def test_fe1_quota_query_override_counts_only_current_month(nr0_scenario, t1, isolated_db):
    _override(isolated_db, t1.id, monthly_query_limit=2)
    last_month = datetime.now(timezone.utc).replace(tzinfo=None, day=1) - timedelta(days=3)
    _log_queries(isolated_db, t1.id, 5, created_at=last_month)
    _log_queries(isolated_db, t1.id, 1)
    usage_ledger_service.enforce_query_override(isolated_db, t1.id)  # 1/2 this month → allowed

    _log_queries(isolated_db, t1.id, 1)
    with pytest.raises(usage_ledger_service.QuotaExceededError) as exc:
        usage_ledger_service.enforce_query_override(isolated_db, t1.id)
    assert (exc.value.limit, exc.value.used) == (2, 2)
    # Other tenants are never affected by t1's override
    t2 = nr0_scenario["tenants"]["t2"]
    _log_queries(isolated_db, t2.id, 10)
    usage_ledger_service.enforce_query_override(isolated_db, t2.id)


def test_fe1_quota_no_override_never_blocks(t1, isolated_db):
    _log_queries(isolated_db, t1.id, 50)
    usage_ledger_service.enforce_query_override(isolated_db, t1.id)
    usage_ledger_service.enforce_database_override(isolated_db, t1.id)
    _override(isolated_db, t1.id, max_databases=3)  # query limit left unset
    usage_ledger_service.enforce_query_override(isolated_db, t1.id)


def test_fe1_quota_query_limit_blocks_dashboard_chat_and_query(isolated_app, nr0_scenario, t1, isolated_db):
    _override(isolated_db, t1.id, monthly_query_limit=2)
    _log_queries(isolated_db, t1.id, 2)
    headers = _bearer(nr0_scenario["users"]["u1_admin"])
    _assert_query_quota_429(isolated_app.post("/api/chat", json={"query": "revenue by region"}, headers=headers))
    _assert_query_quota_429(isolated_app.post("/api/query", json={"database_id": 101, "query": "revenue"}, headers=headers))


@pytest.mark.parametrize("path", ["/api/widget/chat", "/api/chat/widget"])
def test_fe1_quota_query_limit_blocks_widget_chat(path, isolated_app, nr0_scenario, t1, isolated_db):
    session = isolated_app.post(
        "/api/widget/session", json={"public_key": nr0_scenario["widget_keys"]["wk1"].public_key},
        headers={"Origin": "https://acme.com"},
    )
    assert session.status_code == 200, session.text
    _override(isolated_db, t1.id, monthly_query_limit=2)
    _log_queries(isolated_db, t1.id, 2)
    resp = isolated_app.post(path, json={"session_token": session.json()["session_token"], "query": "hello"},
                             headers={"Origin": "https://acme.com"})
    _assert_query_quota_429(resp)


def test_fe1_quota_max_databases_blocks_new_connections(isolated_app, nr0_scenario, t1, isolated_db):
    _override(isolated_db, t1.id, max_databases=1)  # t1 already owns 1 connection
    before = isolated_db.query(models.DatabaseConnection).filter_by(tenant_id=t1.id).count()
    resp = isolated_app.post(
        "/api/databases", json={"name": "Extra", "db_type": "postgresql", "host": "db.example.com", "port": 5432,
                                "username": "u", "password": "p", "database": "x"},
        headers=_bearer(nr0_scenario["users"]["u1_admin"]),
    )
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"]["code"] == "DATABASE_LIMIT_EXCEEDED"
    assert isolated_db.query(models.DatabaseConnection).filter_by(tenant_id=t1.id).count() == before

    # Raising the override lifts the block at the guard
    isolated_db.query(models.TenantQuotaOverride).filter_by(tenant_id=t1.id).update({"max_databases": 5})
    isolated_db.commit()
    usage_ledger_service.enforce_database_override(isolated_db, t1.id)
