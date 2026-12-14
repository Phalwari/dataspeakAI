"""
tests/test_insights_router_and_executor.py
------------------------------------------
TDD suite for Task 4:
1. GET /api/insights strict database_id scoping (no opportunistic generation when scoped) & alert severity counting.
2. POST /api/insights/recommendations/{id}/execute for create_alert + idempotency.
3. POST /api/insights/recommendations/{id}/execute for resolve_knowledge_gap + RBAC enforcement.
4. POST /api/insights/recommendations/{id}/execute for save_analysis + POST /api/insights/{id}/feedback.
5. GET /api/insights/refresh/stream SSE stage events and complete payload.
"""

import json
import os
import sys
from datetime import datetime, timezone

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import auth
import models
from database import Base, get_db
from dependencies import get_current_user
from main import app
from services.insights_engine import insights_engine


@pytest.fixture
def env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSession()

    tenant = models.Tenant(id=1, name="DecisionHub Corp", plan="Pro")
    session.add(tenant)
    session.commit()

    hashed_pw = auth.get_password_hash("TestPassword123!")
    admin_user = models.User(
        id=1,
        email="admin@decisionhub.com",
        hashed_password=hashed_pw,
        full_name="Admin User",
        role="admin",
        is_active=True,
        is_verified=True,
        tenant_id=1,
    )
    member_user = models.User(
        id=2,
        email="member@decisionhub.com",
        hashed_password=hashed_pw,
        full_name="Member User",
        role="user",
        is_active=True,
        is_verified=True,
        tenant_id=1,
    )
    session.add_all([admin_user, member_user])
    session.commit()

    db1 = models.DatabaseConnection(
        id=1,
        tenant_id=1,
        name="Primary Orders DB",
        db_type="postgresql",
        host="localhost",
        port=5432,
        database="orders",
        username="readonly",
    )
    db2 = models.DatabaseConnection(
        id=2,
        tenant_id=1,
        name="Secondary Billing DB",
        db_type="postgresql",
        host="localhost",
        port=5432,
        database="billing",
        username="readonly",
    )
    session.add_all([db1, db2])
    session.commit()

    active_user = {"user": admin_user}

    def override_get_db():
        try:
            yield session
        finally:
            pass

    def override_get_current_user():
        return active_user["user"]

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user

    client = TestClient(app)
    try:
        yield {
            "client": client,
            "db": session,
            "tenant": tenant,
            "admin": admin_user,
            "member": member_user,
            "active_user": active_user,
            "db1": db1,
            "db2": db2,
        }
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_get_insights_does_not_generate_on_db_filter_and_counts_alerts(env, monkeypatch):
    db = env["db"]
    client = env["client"]

    # Seed an insight on DB 1 with severity="alert" and a legacy/unwhitelisted action_url
    insight = models.GeneratedInsight(
        tenant_id=1,
        database_id=1,
        title="Revenue Alert Spike",
        category="Revenue",
        severity="alert",
        summary="Revenue dropped below threshold.",
        impact_score=0.9,
        confidence_score=0.95,
        status="active",
        batch_id="batch-1",
    )
    db.add(insight)
    db.flush()
    rec = models.Recommendation(
        insight_id=insight.id,
        action_step="Inspect analytics",
        priority="high",
        action_type="navigate_analytics",
        action_url="/dashboard/analytics",
        status="pending",
    )
    db.add(rec)
    db.commit()

    called = {"refresh": False}

    def fake_refresh(*args, **kwargs):
        called["refresh"] = True
        return []

    monkeypatch.setattr(insights_engine, "refresh_tenant_insights", fake_refresh)

    # Filtering by database_id=2 when DB 2 has 0 insights must return [] and NOT call refresh_tenant_insights
    res_db2 = client.get("/api/insights?database_id=2")
    assert res_db2.status_code == 200
    data_db2 = res_db2.json()
    assert data_db2["insights"] == []
    assert called["refresh"] is False

    # Filtering by database_id=1 counts severity="alert" in critical_count and remaps /dashboard/analytics -> /dashboard/insights
    res_db1 = client.get("/api/insights?database_id=1")
    assert res_db1.status_code == 200
    data_db1 = res_db1.json()
    assert len(data_db1["insights"]) == 1
    assert data_db1["summary"]["critical_count"] == 1
    assert data_db1["insights"][0]["recommendations"][0]["action_url"] == "/dashboard/insights"


def test_execute_create_alert_and_idempotency(env, monkeypatch):
    db = env["db"]
    client = env["client"]

    # Avoid real DB connection during alert evaluation
    monkeypatch.setattr(
        "services.insights_action_executor.evaluate_alert_rule",
        lambda db, rule, preview_only=False: {"run": None, "event": None},
    )

    insight = models.GeneratedInsight(
        tenant_id=1,
        database_id=1,
        title="Order Volume Drop",
        category="Revenue",
        severity="warning",
        summary="Order volume dipped 18%.",
        impact_score=0.85,
        confidence_score=0.9,
        status="active",
    )
    db.add(insight)
    db.flush()
    rec = models.Recommendation(
        insight_id=insight.id,
        action_step="Create KPI alert for Orders",
        priority="high",
        action_type="navigate_analytics",
        action_url="/dashboard/alerts",
        status="pending",
        action_payload_json={
            "action_kind": "create_alert",
            "connection_id": 1,
            "title": "Orders Daily Alert",
            "glossary_sql": "SELECT COUNT(*) FROM orders",
            "threshold_value": 100.0,
            "comparison_op": "lt",
            "cadence": "daily",
        },
    )
    db.add(rec)
    db.commit()

    res1 = client.post(
        f"/api/insights/recommendations/{rec.id}/execute",
        json={"action_kind": "create_alert"},
    )
    assert res1.status_code == 200
    body1 = res1.json()
    assert body1["status"] == "completed"
    assert body1["executed_resource_type"] == "alert_rule"
    assert body1["executed_resource_url"] == "/dashboard/alerts"
    assert body1["executed_resource_id"] is not None
    assert body1["already_executed"] is False

    assert db.query(models.GlossaryTerm).filter(models.GlossaryTerm.tenant_id == 1).count() == 1
    assert db.query(models.AlertRule).filter(models.AlertRule.tenant_id == 1).count() == 1
    db.refresh(rec)
    assert rec.status == "completed"

    # Second execution must be idempotent
    res2 = client.post(
        f"/api/insights/recommendations/{rec.id}/execute",
        json={"action_kind": "create_alert"},
    )
    assert res2.status_code == 200
    body2 = res2.json()
    assert body2["already_executed"] is True
    assert body2["executed_resource_id"] == body1["executed_resource_id"]
    assert db.query(models.AlertRule).filter(models.AlertRule.tenant_id == 1).count() == 1


def test_execute_resolve_knowledge_gap_enforces_rbac_and_publishes_faq(env, monkeypatch):
    db = env["db"]
    client = env["client"]

    gap = models.KnowledgeGap(
        tenant_id=1,
        normalized_hash="abc123hash",
        scrubbed_question="What is our SLA for enterprise support?",
        source_channel="widget",
        capture_reason="abstained",
        visibility="public",
        status="open",
        occurrence_count=3,
    )
    db.add(gap)
    db.flush()

    insight = models.GeneratedInsight(
        tenant_id=1,
        database_id=None,
        title="Unanswered SLA Question",
        category="Customer Success",
        severity="warning",
        summary="3 visitors asked about enterprise SLA.",
        impact_score=0.7,
        confidence_score=0.9,
        status="active",
    )
    db.add(insight)
    db.flush()

    rec = models.Recommendation(
        insight_id=insight.id,
        action_step="Publish FAQ answer for widget gap",
        priority="high",
        action_type="general",
        action_url="/dashboard/knowledge-base",
        status="pending",
        action_payload_json={
            "action_kind": "resolve_knowledge_gap",
            "gap_id": gap.id,
            "question": gap.scrubbed_question,
            "visibility": "public",
            "draft_answer": None,
        },
    )
    db.add(rec)
    db.commit()

    # Non-source-manager (role="user") must get 403 and rec.status must remain "pending"
    env["active_user"]["user"] = env["member"]
    res_forbidden = client.post(
        f"/api/insights/recommendations/{rec.id}/execute",
        json={
            "action_kind": "resolve_knowledge_gap",
            "answer_markdown": "Enterprise SLA is 99.9% uptime with 1-hour response.",
            "visibility": "public",
        },
    )
    assert res_forbidden.status_code == 403
    db.refresh(rec)
    assert rec.status == "pending"

    # Admin resolves gap synchronously
    env["active_user"]["user"] = env["admin"]
    resolved_calls = []

    def fake_resolve_gap_to_kb(db_sess, gap_obj, answer_markdown, visibility, actor, question_override=None):
        resolved_calls.append((gap_obj.id, answer_markdown, visibility, actor.id))
        gap_obj.status = "resolved"
        db_sess.commit()
        return {"document_id": 99, "index_status": "Ready"}

    monkeypatch.setattr("services.insights_action_executor.resolve_gap_to_kb", fake_resolve_gap_to_kb)

    res_ok = client.post(
        f"/api/insights/recommendations/{rec.id}/execute",
        json={
            "action_kind": "resolve_knowledge_gap",
            "answer_markdown": "Enterprise SLA is 99.9% uptime with 1-hour response.",
            "visibility": "public",
        },
    )
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["status"] == "completed"
    assert body["executed_resource_type"] == "knowledge_gap"
    assert body["executed_resource_id"] == gap.id
    assert body["executed_resource_url"] == "/dashboard/knowledge-base"
    assert len(resolved_calls) == 1


def test_execute_save_analysis_and_insight_feedback(env, monkeypatch):
    db = env["db"]
    client = env["client"]

    monkeypatch.setattr(
        "services.insights_action_executor.build_analysis_snapshot",
        lambda db_sess, analysis, now=None: ({"completeness": "complete", "results": {"row_count": 5}}, None),
    )

    insight = models.GeneratedInsight(
        tenant_id=1,
        database_id=1,
        title="Top Revenue Segment",
        category="Revenue",
        severity="opportunity",
        summary="Enterprise segment grew 22%.",
        impact_score=0.8,
        confidence_score=0.92,
        status="active",
    )
    db.add(insight)
    db.flush()

    rec = models.Recommendation(
        insight_id=insight.id,
        action_step="Save Revenue Segment analysis",
        priority="medium",
        action_type="navigate_analytics",
        action_url="/dashboard/analyses",
        status="pending",
        action_payload_json={
            "action_kind": "save_analysis",
            "connection_id": 1,
            "analysis_type": "query_template",
            "title": "Enterprise Revenue Segment",
            "definition_json": {"sql": "SELECT segment, SUM(amount) FROM orders GROUP BY segment"},
        },
    )
    db.add(rec)
    db.commit()

    res_exec = client.post(
        f"/api/insights/recommendations/{rec.id}/execute",
        json={"action_kind": "save_analysis"},
    )
    assert res_exec.status_code == 200
    body = res_exec.json()
    assert body["status"] == "completed"
    assert body["executed_resource_type"] == "saved_analysis"
    assert body["executed_resource_url"] == "/dashboard/analyses"
    assert db.query(models.SavedAnalysis).filter(models.SavedAnalysis.tenant_id == 1).count() == 1
    assert db.query(models.AnalysisRun).filter(models.AnalysisRun.tenant_id == 1).count() == 1

    # Feedback endpoint
    res_fb = client.post(
        f"/api/insights/{insight.id}/feedback",
        json={"helpful_vote": 1},
    )
    assert res_fb.status_code == 200
    fb_body = res_fb.json()
    assert fb_body["helpful_vote"] == 1
    db.refresh(insight)
    assert insight.helpful_vote == 1


def test_refresh_stream_sse_emits_stages_and_complete(env, monkeypatch):
    db = env["db"]
    client = env["client"]

    def fake_refresh(tenant_id, database_id, db, *, user=None, progress_cb=None):
        if progress_cb:
            progress_cb("collecting", "Collecting multi-source telemetry")
            progress_cb("synthesize", "Synthesizing grounded executive insights")
        ins = models.GeneratedInsight(
            tenant_id=tenant_id,
            database_id=database_id,
            title="Streamed Insight",
            category="Operational",
            severity="opportunity",
            summary="Streamed summary.",
            impact_score=0.75,
            confidence_score=0.9,
            status="active",
        )
        db.add(ins)
        db.commit()
        db.refresh(ins)
        return [ins]

    monkeypatch.setattr(insights_engine, "refresh_tenant_insights", fake_refresh)

    with client.stream("GET", "/api/insights/refresh/stream") as res:
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("text/event-stream")
        raw_lines = [line for line in res.iter_lines() if line.startswith("data: ")]

    events = [json.loads(line[len("data: "):]) for line in raw_lines]
    stages = [ev.get("stage") for ev in events]
    assert "collecting" in stages
    assert "synthesize" in stages
    assert stages[-1] == "complete"
    complete_ev = events[-1]
    assert complete_ev["refreshed_count"] == 1
    assert len(complete_ev["insights"]) == 1
    assert complete_ev["insights"][0]["title"] == "Streamed Insight"
    assert res.headers.get("cache-control") == "no-cache"
    assert res.headers.get("x-accel-buffering") == "no"


def test_execute_writes_audit_log_and_validates_alert_and_action_kind_override(env):
    db = env["db"]
    client = env["client"]

    insight = models.GeneratedInsight(
        tenant_id=1,
        database_id=1,
        title="Audit & Validation Insight",
        category="Operational",
        severity="warning",
        summary="Check alert validation",
        impact_score=0.7,
        confidence_score=0.9,
        status="active",
    )
    db.add(insight)
    db.flush()

    rec_bad_sql = models.Recommendation(
        insight_id=insight.id,
        action_step="Create alert without SQL",
        priority="high",
        action_type="navigate_analytics",
        action_url="/dashboard/alerts",
        status="pending",
        action_payload_json={
            "action_kind": "create_alert",
            "connection_id": 1,
            "title": "Missing SQL Alert",
            "threshold_value": 10,
        },
    )
    rec_bad_thresh = models.Recommendation(
        insight_id=insight.id,
        action_step="Create alert with bool threshold",
        priority="high",
        action_type="navigate_analytics",
        action_url="/dashboard/alerts",
        status="pending",
        action_payload_json={
            "action_kind": "create_alert",
            "connection_id": 1,
            "title": "Bad Threshold Alert",
            "glossary_sql": "SELECT 1 AS metric_value",
            "threshold_value": True,
        },
    )
    rec_valid = models.Recommendation(
        insight_id=insight.id,
        action_step="Create valid alert",
        priority="high",
        action_type="navigate_analytics",
        action_url="/dashboard/alerts",
        status="pending",
        action_payload_json={
            "action_kind": "create_alert",
            "connection_id": 1,
            "title": "Valid Alert",
            "glossary_sql": "SELECT COUNT(*) AS metric_value FROM orders",
            "threshold_value": 5,
            "comparison_op": "gt",
            "cadence": "daily",
        },
    )
    db.add_all([rec_bad_sql, rec_bad_thresh, rec_valid])
    db.commit()

    r1 = client.post(f"/api/insights/recommendations/{rec_bad_sql.id}/execute", json={})
    assert r1.status_code == 400

    r2 = client.post(f"/api/insights/recommendations/{rec_bad_thresh.id}/execute", json={})
    assert r2.status_code == 400

    r_mismatch = client.post(
        f"/api/insights/recommendations/{rec_valid.id}/execute",
        json={"action_kind": "save_analysis"},
    )
    assert r_mismatch.status_code == 400

    r_ok = client.post(
        f"/api/insights/recommendations/{rec_valid.id}/execute",
        json={"action_kind": "create_alert"},
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    audit = (
        db.query(models.AuditLog)
        .filter(
            models.AuditLog.tenant_id == 1,
            models.AuditLog.action == "insight_execute:create_alert",
        )
        .first()
    )
    assert audit is not None
    assert audit.target_type == "alert_rule"
    assert audit.target_id == str(body["executed_resource_id"])


def test_end_to_end_collect_refresh_and_execute_without_overrides(env, monkeypatch):
    db = env["db"]
    client = env["client"]

    v2_payload = {
        "planner_mode": "v2",
        "success": True,
        "key_metrics": [
            {
                "id": "orders_sum",
                "kind": "sum",
                "label": "Gross Sales",
                "value": "$5,000.00",
                "raw_value": 5000.0,
                "status": "available",
                "format": "currency",
                "table": "orders",
                "measure": "amount",
                "semantic": "revenue",
            }
        ],
        "charts": [],
    }
    monkeypatch.setattr(
        "services.db_pipeline_service.db_pipeline_service.run_db_pipeline",
        lambda **kwargs: v2_payload,
    )
    monkeypatch.setattr(
        "services.insights_engine.generate",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("offline")),
    )
    monkeypatch.setattr(
        "services.insights_action_executor.evaluate_alert_rule",
        lambda *args, **kwargs: None,
    )

    refreshed = insights_engine.refresh_tenant_insights(tenant_id=1, database_id=1, db=db)
    assert len(refreshed) >= 1

    list_res = client.get("/api/insights?database_id=1")
    assert list_res.status_code == 200
    items = list_res.json()["insights"]
    assert len(items) >= 1
    recs = items[0]["recommendations"]
    alert_rec = next(
        r for r in recs
        if isinstance(r.get("action_payload_json"), dict)
        and r["action_payload_json"].get("action_kind") == "create_alert"
    )
    assert alert_rec["action_payload_json"]["action_kind"] == "create_alert"

    exec_res = client.post(
        f"/api/insights/recommendations/{alert_rec['id']}/execute",
        json={},
    )
    assert exec_res.status_code == 200
    exec_body = exec_res.json()
    assert exec_body["action_kind"] == "create_alert"
    assert exec_body["executed_resource_type"] == "alert_rule"
    rule = db.query(models.AlertRule).filter(models.AlertRule.id == exec_body["executed_resource_id"]).first()
    assert rule is not None
