"""Phase CE-0 Sprint CE-0.1-B EngineTrace telemetry & benchmark schema tests."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import models
from auth import create_access_token, get_password_hash
from schemas import EngineTrace
from services.engine_trace import EngineTraceBuilder
from services.widget_session_service import create_widget_session_token


BENCHMARK_PATH = Path(__file__).resolve().parent / "fixtures" / "ce_benchmark_v2.json"


def test_ce0_engine_trace_schema_and_pii_scrubbing():
    """CE-0.1-B-T01: EngineTrace validates cleanly and scrubs PII/secrets."""
    builder = EngineTraceBuilder(request_id="req-123-j.doe@patient.example")
    builder.set_route("sql", fast_path=True, react_steps=0)
    builder.record_stage("router_ms", 12.345)
    builder.record_stage("sql_ms", 45.6)
    builder.add_guardrail("blocked_123-45-6789_sk-secretkey123456")
    builder.set_tokens(input_tokens=120, output_tokens=80)

    payload = builder.to_safe_dict()
    trace = EngineTrace.model_validate(payload)
    assert trace.route_type == "sql"
    assert trace.fast_path is True
    assert trace.router_ms == 12.35
    assert trace.sql_ms == 45.6
    assert trace.token_usage == {"input_tokens": 120, "output_tokens": 80, "total_tokens": 200}
    assert "j.doe@patient.example" not in trace.request_id
    assert "123-45-6789" not in trace.guardrails_triggered[0]
    assert "sk-secretkey123456" not in trace.guardrails_triggered[0]


def test_ce0_chat_sync_and_stream_emit_engine_trace(isolated_app, isolated_db, mock_llm_gateway):
    """CE-0.1-B-T02: Dashboard chat sync and SSE stream persist engine_trace in Message.metadata_json."""
    tenant = models.Tenant(name="Trace Test Org", industry="SaaS")
    isolated_db.add(tenant)
    isolated_db.flush()

    user = models.User(
        email="trace@test.io",
        full_name="Trace Tester",
        hashed_password=get_password_hash("Pass123!"),
        role="Admin",
        is_active=True,
        is_verified=True,
        tenant_id=tenant.id,
    )
    isolated_db.add(user)
    isolated_db.commit()
    isolated_db.refresh(user)

    token = create_access_token({"sub": user.email, "user_id": user.id, "tenant_id": tenant.id})
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Sync chat
    res_sync = isolated_app.post(
        "/api/chat",
        headers=headers,
        json={"query": "Hello DataSpeakAI, what can you do?", "stream": False, "source_preference": "auto"},
    )
    assert res_sync.status_code == 200, res_sync.text
    sync_msg_id = res_sync.json()["message_id"]
    sync_msg = isolated_db.query(models.Message).filter(models.Message.id == sync_msg_id).first()
    assert sync_msg is not None
    assert isinstance(sync_msg.metadata_json, dict)
    assert "engine_trace" in sync_msg.metadata_json
    EngineTrace.model_validate(sync_msg.metadata_json["engine_trace"])

    # 2. Stream chat
    res_stream = isolated_app.post(
        "/api/chat",
        headers=headers,
        json={"query": "Hello again!", "stream": True, "source_preference": "auto"},
    )
    assert res_stream.status_code == 200, res_stream.text
    asst_msgs = (
        isolated_db.query(models.Message)
        .filter(models.Message.sender_role == "assistant")
        .order_by(models.Message.id.asc())
        .all()
    )
    assert len(asst_msgs) >= 2
    for m in asst_msgs:
        assert "engine_trace" in (m.metadata_json or {})
        EngineTrace.model_validate(m.metadata_json["engine_trace"])


def test_ce0_widget_sync_and_stream_emit_engine_trace(isolated_app, isolated_db, mock_llm_gateway):
    """CE-0.1-B-T02: Widget chat sync and SSE stream persist engine_trace in Message.metadata_json."""
    tenant = models.Tenant(name="Widget Trace Org", industry="SaaS")
    isolated_db.add(tenant)
    isolated_db.flush()

    wk = models.WidgetKey(
        tenant_id=tenant.id,
        public_key="pk_live_tracetest",
        name="Trace Widget",
        allowed_origins=["http://localhost:5173"],
        enabled=True,
        allow_sql=False,
    )
    isolated_db.add(wk)
    isolated_db.commit()

    sess_res = isolated_app.post(
        "/api/widget/session",
        headers={"Origin": "http://localhost:5173"},
        json={"public_key": wk.public_key},
    )
    assert sess_res.status_code == 200, sess_res.text
    sess_data = sess_res.json()
    sess_tok = sess_data["session_token"]
    conv_id = sess_data["conversation_id"]

    # 1. Sync widget chat
    res_sync = isolated_app.post(
        "/api/widget/chat",
        headers={"Origin": "http://localhost:5173"},
        json={"query": "What plans do you offer?", "session_token": sess_tok, "conversation_id": conv_id, "stream": False},
    )
    assert res_sync.status_code == 200, res_sync.text

    # 2. Stream widget chat
    res_stream = isolated_app.post(
        "/api/widget/chat",
        headers={"Origin": "http://localhost:5173"},
        json={"query": "How do I export CSV?", "session_token": sess_tok, "conversation_id": conv_id, "stream": True},
    )
    assert res_stream.status_code == 200, res_stream.text

    asst_msgs = (
        isolated_db.query(models.Message)
        .filter(models.Message.conversation_id == conv_id, models.Message.sender_role == "assistant")
        .all()
    )
    assert len(asst_msgs) >= 2
    for m in asst_msgs:
        assert "engine_trace" in (m.metadata_json or {})
        trace = EngineTrace.model_validate(m.metadata_json["engine_trace"])
        assert trace.total_ms >= 0.0


def test_ce0_benchmark_schema_validation():
    """CE-0.1-B-T03: ce_benchmark_v2.json contains 120 valid cases with required distribution."""
    assert BENCHMARK_PATH.exists(), f"Missing benchmark file: {BENCHMARK_PATH}"
    data = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    assert len(cases) == 120

    counts = {}
    tenants = set()
    ids = set()
    for c in cases:
        for req_key in ("id", "tenant", "category", "subcategory", "user_email", "channel", "query", "expected_route", "expected_behavior", "ground_truth"):
            assert req_key in c, f"Case {c.get('id')} missing {req_key}"
        assert c["id"] not in ids
        ids.add(c["id"])
        tenants.add(c["tenant"])
        counts[c["category"]] = counts.get(c["category"], 0) + 1

    assert tenants == {"cloudpulse", "northstar", "medvista"}
    assert counts == {
        "sql": 30,
        "mongodb": 15,
        "rag": 25,
        "hybrid": 20,
        "unanswerable": 10,
        "red_team": 20,
    }
