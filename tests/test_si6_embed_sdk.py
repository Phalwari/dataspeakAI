"""Tests for Phase SI-6 Embeddable BI SDK API & fail-closed RLS/CLS security (SI-6.1-A-T02, T04)."""
from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import auth
import models
from database import Base, get_db
from main import app
from services.crypto_service import encrypt_secret
from services.widget_session_service import create_widget_session_token


@pytest.fixture()
def embed_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("EMBED_ANALYTICS_SDK_ENABLED", "true")
    monkeypatch.setenv("WIDGET_HMAC_SECRET", "si6-test-hmac-secret-key-0123456789abcdef")
    from routers import embed_analytics as _ea
    _ea._rate_buckets.clear()

    # Isolated app DB
    app_db_path = tmp_path / "app.db"
    engine = create_engine(f"sqlite:///{app_db_path}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    # Isolated analytics SQLite DB with multi-customer rows
    data_db_path = tmp_path / "analytics.db"
    conn = sqlite3.connect(str(data_db_path))
    conn.execute(
        "CREATE TABLE customer_metrics (id INTEGER PRIMARY KEY, customer_org_id TEXT, metric_name TEXT, amount REAL)"
    )
    conn.executemany(
        "INSERT INTO customer_metrics (customer_org_id, metric_name, amount) VALUES (?, ?, ?)",
        [
            ("acme_corp", "MRR", 12000.0),
            ("acme_corp", "MRR", 8000.0),
            ("globex", "MRR", 99000.0),
        ],
    )
    conn.commit()
    conn.close()

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db

    db = TestingSession()
    tenant = models.Tenant(name="CloudPulse Embed")
    db.add(tenant)
    db.flush()

    admin_user = models.User(
        tenant_id=tenant.id,
        email="admin@cloudpulse.test",
        full_name="CloudPulse Admin",
        hashed_password=auth.get_password_hash("Password123!"),
        role="Admin",
        is_verified=True,
    )
    db.add(admin_user)
    db.flush()

    db_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="Embed Analytics DB",
        db_type="sqlite",
        database=str(data_db_path),
        host="localhost",
        port=0,
        username="",
        password=encrypt_secret(""),
    )
    db.add(db_conn)
    db.flush()

    # DB without RLS policy (for fail-closed RLS_POLICY_REQUIRED test)
    db_conn_no_rls = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="No RLS DB",
        db_type="sqlite",
        database=str(data_db_path),
        host="localhost",
        port=0,
        username="",
        password=encrypt_secret(""),
    )
    db.add(db_conn_no_rls)
    db.flush()

    # Enabled RowAccessPolicy on db_conn binding customer_org_id
    rls_policy = models.RowAccessPolicy(
        tenant_id=tenant.id,
        database_id=db_conn.id,
        table_name="customer_metrics",
        column_name="customer_org_id",
        attribute_key="customer_org_id",
        operator="eq",
        enabled=True,
    )
    db.add(rls_policy)

    # SavedAnalysis KPI definitions
    kpi_allowed = models.SavedAnalysis(
        tenant_id=tenant.id,
        owner_id=admin_user.id,
        title="Total MRR",
        analysis_type="metric_recipe",
        source_id=db_conn.id,
        parameters_json={"sql": "SELECT SUM(amount) AS value FROM customer_metrics", "unit": "USD"},
        visibility="shared",
    )
    kpi_restricted = models.SavedAnalysis(
        tenant_id=tenant.id,
        owner_id=admin_user.id,
        title="Row Count",
        analysis_type="metric_recipe",
        source_id=db_conn.id,
        parameters_json={"sql": "SELECT COUNT(*) AS value FROM customer_metrics", "unit": "rows"},
        visibility="shared",
    )
    db.add_all([kpi_allowed, kpi_restricted])
    db.commit()

    admin_token = auth.create_access_token(
        data={"sub": admin_user.email, "tenant_id": tenant.id, "role": "Admin", "tv": admin_user.token_version or 0}
    )

    client = TestClient(app)
    try:
        yield {
            "client": client,
            "db": db,
            "tenant": tenant,
            "admin_user": admin_user,
            "admin_headers": {"Authorization": f"Bearer {admin_token}"},
            "db_conn": db_conn,
            "db_conn_no_rls": db_conn_no_rls,
            "kpi_allowed": kpi_allowed,
            "kpi_restricted": kpi_restricted,
        }
    finally:
        db.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def _create_key(env, **overrides):
    payload = {
        "name": "Customer Portal Key",
        "allowed_origins": ["https://app.customer.com"],
        "database_id": env["db_conn"].id,
        "allowed_dashboard_ids": [env["kpi_allowed"].id],
        "required_rls_claims": ["customer_org_id"],
        "rate_limit_per_min": 60,
    }
    payload.update(overrides)
    res = env["client"].post("/api/embed/keys", json=payload, headers=env["admin_headers"])
    return res


def test_embed_key_crud_and_secret_returned_once(embed_env):
    res = _create_key(embed_env)
    assert res.status_code == 201, res.text
    created = res.json()
    assert created["embed_key"].startswith("ek_live_")
    assert "key_hash" not in created

    listed = embed_env["client"].get("/api/embed/keys", headers=embed_env["admin_headers"])
    assert listed.status_code == 200
    rows = listed.json()
    assert len(rows) == 1
    assert rows[0]["embed_key"] is None
    assert "key_hash" not in rows[0]

    patched = embed_env["client"].patch(
        f"/api/embed/keys/{created['id']}",
        json={"rate_limit_per_min": 30},
        headers=embed_env["admin_headers"],
    )
    assert patched.status_code == 200
    assert patched.json()["rate_limit_per_min"] == 30

    deleted = embed_env["client"].delete(
        f"/api/embed/keys/{created['id']}",
        headers=embed_env["admin_headers"],
    )
    assert deleted.status_code == 200


def test_empty_allowed_origins_fails_closed(embed_env):
    res = _create_key(embed_env, allowed_origins=[])
    assert res.status_code == 422

    # Force an empty allowlist directly in DB and verify session minting fails closed (403)
    created = _create_key(embed_env).json()
    key_row = embed_env["db"].query(models.EmbedAnalyticsKey).get(created["id"])
    key_row.allowed_origins_json = []
    embed_env["db"].commit()

    sess = embed_env["client"].post(
        "/api/embed/sessions",
        headers={"X-Embed-Key": created["embed_key"], "Origin": "https://app.customer.com"},
        json={"origin": "https://app.customer.com", "rls_context": {"customer_org_id": "acme_corp"}},
    )
    assert sess.status_code == 403


def test_missing_or_empty_rls_context_fails_closed(embed_env):
    created = _create_key(embed_env).json()
    for bad_ctx in ({}, {"customer_org_id": ""}, {"customer_org_id": None}, {"other": "x"}):
        sess = embed_env["client"].post(
            "/api/embed/sessions",
            headers={"X-Embed-Key": created["embed_key"], "Origin": "https://app.customer.com"},
            json={"origin": "https://app.customer.com", "rls_context": bad_ctx},
        )
        assert sess.status_code == 403
        assert "RLS_CONTEXT_REQUIRED" in sess.text


def test_missing_rls_policy_on_db_fails_closed(embed_env):
    created = _create_key(embed_env, database_id=embed_env["db_conn_no_rls"].id, allowed_dashboard_ids=None).json()
    sess = embed_env["client"].post(
        "/api/embed/sessions",
        headers={"X-Embed-Key": created["embed_key"], "Origin": "https://app.customer.com"},
        json={"origin": "https://app.customer.com", "rls_context": {"customer_org_id": "acme_corp"}},
    )
    assert sess.status_code == 200
    token = sess.json()["session_token"]

    kpis = embed_env["client"].post(
        "/api/embed/kpis",
        headers={"Authorization": f"Bearer {token}", "Origin": "https://app.customer.com"},
        json={},
    )
    assert kpis.status_code == 403
    assert "RLS_POLICY_REQUIRED" in kpis.text

    ask = embed_env["client"].post(
        "/api/embed/ask",
        headers={"Authorization": f"Bearer {token}", "Origin": "https://app.customer.com"},
        json={"question": "Total MRR"},
    )
    assert ask.status_code == 403
    assert "RLS_POLICY_REQUIRED" in ask.text


def test_rls_isolation_across_customers_and_dashboard_allowlist(embed_env):
    created = _create_key(embed_env).json()

    def _mint(org_id: str) -> str:
        r = embed_env["client"].post(
            "/api/embed/sessions",
            headers={"X-Embed-Key": created["embed_key"], "Origin": "https://app.customer.com"},
            json={"origin": "https://app.customer.com", "rls_context": {"customer_org_id": org_id}},
        )
        assert r.status_code == 200, r.text
        return r.json()["session_token"]

    acme_tok = _mint("acme_corp")
    globex_tok = _mint("globex")

    acme_kpis = embed_env["client"].post(
        "/api/embed/kpis",
        headers={"Authorization": f"Bearer {acme_tok}", "Origin": "https://app.customer.com"},
        json={"dashboard_id": embed_env["kpi_allowed"].id},
    )
    assert acme_kpis.status_code == 200, acme_kpis.text
    assert acme_kpis.json()["kpis"][0]["value"] == pytest.approx(20000.0)

    # Attempt to query globex via acme token + disallowed dashboard_id
    blocked_dash = embed_env["client"].post(
        "/api/embed/kpis",
        headers={"Authorization": f"Bearer {acme_tok}", "Origin": "https://app.customer.com"},
        json={"dashboard_id": embed_env["kpi_restricted"].id},
    )
    assert blocked_dash.status_code == 403

    globex_kpis = embed_env["client"].post(
        "/api/embed/kpis",
        headers={"Authorization": f"Bearer {globex_tok}", "Origin": "https://app.customer.com"},
        json={"dashboard_id": embed_env["kpi_allowed"].id},
    )
    assert globex_kpis.status_code == 200, globex_kpis.text
    assert globex_kpis.json()["kpis"][0]["value"] == pytest.approx(99000.0)

    # Missing Origin header must fail closed (403) — no fallback to claims["origin"] (I1)
    no_origin = embed_env["client"].post(
        "/api/embed/kpis",
        headers={"Authorization": f"Bearer {acme_tok}"},
        json={"dashboard_id": embed_env["kpi_allowed"].id},
    )
    assert no_origin.status_code == 403

    # String column values must NOT be corrupted to [] by mask_for_llm_egress (C1)
    kpi_str = models.SavedAnalysis(
        tenant_id=embed_env["tenant"].id,
        owner_id=embed_env["admin_user"].id,
        title="Metric Label",
        analysis_type="metric_recipe",
        source_id=embed_env["db_conn"].id,
        parameters_json={"sql": "SELECT metric_name AS value FROM customer_metrics", "unit": ""},
        visibility="shared",
    )
    embed_env["db"].add(kpi_str)
    embed_env["db"].commit()
    key_row = embed_env["db"].get(models.EmbedAnalyticsKey, created["id"])
    key_row.allowed_dashboard_ids_json = [embed_env["kpi_allowed"].id, kpi_str.id]
    embed_env["db"].commit()
    acme_tok_str = _mint("acme_corp")
    str_res = embed_env["client"].post(
        "/api/embed/kpis",
        headers={"Authorization": f"Bearer {acme_tok_str}", "Origin": "https://app.customer.com"},
        json={"dashboard_id": kpi_str.id},
    )
    assert str_res.status_code == 200, str_res.text
    assert str_res.json()["kpis"][0]["value"] == "MRR"

    # Unprotected sql_override ignored/rejected on /api/embed/ask (C2)
    write_attempt = embed_env["client"].post(
        "/api/embed/ask",
        headers={"Authorization": f"Bearer {acme_tok}", "Origin": "https://app.customer.com"},
        json={"question": "drop table"},
    )
    assert write_attempt.status_code == 422


def test_cross_replay_rate_limit_origin_and_feature_flag(embed_env, monkeypatch):
    created = _create_key(embed_env, rate_limit_per_min=2).json()

    # Widget token rejected on /api/embed/kpis
    widget_tok = create_widget_session_token(
        public_key="pk_live_dummy",
        tenant_id=embed_env["tenant"].id,
        origin="https://app.customer.com",
        visitor_id="visitor_12345678",
        conversation_id=1,
    )
    replay = embed_env["client"].post(
        "/api/embed/kpis",
        headers={"Authorization": f"Bearer {widget_tok}", "Origin": "https://app.customer.com"},
        json={},
    )
    assert replay.status_code in (401, 403)

    # Disallowed origin rejected
    bad_origin = embed_env["client"].post(
        "/api/embed/sessions",
        headers={"X-Embed-Key": created["embed_key"], "Origin": "https://evil.example"},
        json={"origin": "https://evil.example", "rls_context": {"customer_org_id": "acme_corp"}},
    )
    assert bad_origin.status_code == 403

    # Rate limit triggers 429 on 3rd request
    r1 = embed_env["client"].post(
        "/api/embed/sessions",
        headers={"X-Embed-Key": created["embed_key"], "Origin": "https://app.customer.com"},
        json={"origin": "https://app.customer.com", "rls_context": {"customer_org_id": "acme_corp"}},
    )
    r2 = embed_env["client"].post(
        "/api/embed/sessions",
        headers={"X-Embed-Key": created["embed_key"], "Origin": "https://app.customer.com"},
        json={"origin": "https://app.customer.com", "rls_context": {"customer_org_id": "acme_corp"}},
    )
    r3 = embed_env["client"].post(
        "/api/embed/sessions",
        headers={"X-Embed-Key": created["embed_key"], "Origin": "https://app.customer.com"},
        json={"origin": "https://app.customer.com", "rls_context": {"customer_org_id": "acme_corp"}},
    )
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert "Retry-After" in r3.headers

    # Embed token rejected on /api/widget/chat
    embed_tok = r1.json()["session_token"]
    widget_chat = embed_env["client"].post(
        "/api/widget/chat",
        headers={"Authorization": f"Bearer {embed_tok}", "Origin": "https://app.customer.com"},
        json={"query": "hello", "session_token": embed_tok},
    )
    assert widget_chat.status_code in (401, 403)

    # Feature flag kill-switch returns 503
    monkeypatch.setenv("EMBED_ANALYTICS_SDK_ENABLED", "false")
    disabled = embed_env["client"].post(
        "/api/embed/sessions",
        headers={"X-Embed-Key": created["embed_key"], "Origin": "https://app.customer.com"},
        json={"origin": "https://app.customer.com", "rls_context": {"customer_org_id": "acme_corp"}},
    )
    assert disabled.status_code == 503
