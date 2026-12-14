"""Tests for the Multi-Source Fact Collector (Task 2: insights_fact_collector.py)."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from schemas import InsightChartPayload, InsightEvidencePayload, InsightSourceChip


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def test_collect_fact_packet_combines_db_v2_chats_and_gaps(isolated_db):
    import models
    from services.insights_fact_collector import collect_fact_packet

    tenant = models.Tenant(name="Northstar Commerce")
    isolated_db.add(tenant)
    isolated_db.flush()

    user = models.User(
        tenant_id=tenant.id,
        email="owner@northstar.test",
        hashed_password="x",
        role="admin",
        is_verified=True,
    )
    isolated_db.add(user)
    isolated_db.flush()

    conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="Shopify",
        db_type="sqlite",
        connection_string="sqlite:///:memory:",
        status="connected",
        tables_metadata={"orders": {"columns": ["id", "total_amount", "created_at"]}},
    )
    isolated_db.add(conn)
    isolated_db.flush()

    now = _utc_now()
    conv_web = models.Conversation(
        tenant_id=tenant.id,
        user_id=user.id,
        title="Revenue check",
        platform="web",
        created_at=now - timedelta(days=2),
    )
    conv_widget = models.Conversation(
        tenant_id=tenant.id,
        title="Visitor support",
        platform="widget",
        created_at=now - timedelta(days=1),
    )
    isolated_db.add_all([conv_web, conv_widget])
    isolated_db.flush()

    msg_user = models.Message(
        conversation_id=conv_widget.id,
        sender_role="user",
        content="What is our refund policy for Shopify?",
        created_at=now - timedelta(days=1),
    )
    msg_assistant = models.Message(
        conversation_id=conv_widget.id,
        sender_role="assistant",
        content="I do not have enough information on that policy.",
        created_at=now - timedelta(days=1),
    )
    isolated_db.add_all([msg_user, msg_assistant])
    isolated_db.flush()

    fb = models.MessageFeedback(
        tenant_id=tenant.id,
        user_id=user.id,
        message_id=msg_assistant.id,
        conversation_id=conv_widget.id,
        category="missing_answer",
        comment="Did not answer Shopify refund policy",
        status="new",
        created_at=now - timedelta(days=1),
    )
    gap = models.KnowledgeGap(
        tenant_id=tenant.id,
        normalized_hash="hash_refund_shopify_01",
        scrubbed_question="What is our refund policy for Shopify?",
        source_channel="widget",
        capture_reason="abstained",
        visibility="public",
        occurrence_count=4,
        status="open",
        last_seen_at=now - timedelta(hours=3),
    )
    isolated_db.add_all([fb, gap])
    isolated_db.commit()

    fake_v2_payload = {
        "planner_mode": "v2",
        "success": True,
        "status": "success",
        "db_type": "sqlite",
        "available_tables": ["orders"],
        "key_metrics": [
            {
                "id": "revenue_total",
                "kind": "sum",
                "label": "Gross Revenue (all statuses)",
                "value": "$42,100.00",
                "raw_value": 42100.0,
                "status": "available",
                "format": "currency",
                "table": "orders",
                "measure": "total_amount",
                "semantic": "revenue",
                "tier": "headline",
                "sql": "SELECT SUM(total_amount) AS revenue_total FROM orders",
            }
        ],
        "charts": [
            {
                "id": "revenue_trend",
                "title": "Revenue Trend",
                "type": "line",
                "kind": "trend",
                "xKey": "name",
                "yKey": "value",
                "format": "currency",
                "semantic": "revenue",
                "table": "orders",
                "data": [
                    {"name": "2026-10", "value": 31000.0},
                    {"name": "2026-11", "value": 36500.0},
                    {"name": "2026-12", "value": 42100.0},
                ],
            }
        ],
        "data_quality": {"warnings": [], "unavailable_charts": []},
    }

    progress_events = []
    with patch(
        "services.db_pipeline_service.db_pipeline_service.run_db_pipeline",
        return_value=fake_v2_payload,
    ):
        packet = collect_fact_packet(
            isolated_db,
            tenant.id,
            progress_cb=lambda stage, detail: progress_events.append((stage, detail)),
        )

    assert packet["tenant_name"] == "Northstar Commerce"
    assert packet["has_data"] is True
    assert packet["source_warnings"] == []
    assert len(progress_events) >= 1

    facts = packet["facts"]
    assert len(facts) >= 3

    # Verify no internal IDs leak into human-facing headlines or summary text
    for fact in facts:
        assert f"Tenant #{tenant.id}" not in fact["headline"]
        assert f"database #{conn.id}" not in fact["headline"].lower()
        assert fact["category"] in {"Revenue", "Performance", "Customer Success", "Operational"}
        assert fact["severity"] in {"critical", "warning", "alert", "opportunity"}

        # Validate schema compatibility
        InsightChartPayload.model_validate(fact["chart_json"])
        assert len(fact["chart_json"]["data"]) <= 12
        for chip in fact["sources_json"]:
            InsightSourceChip.model_validate(chip)
        InsightEvidencePayload.model_validate(fact["evidence_json"])

    # DB fact should have trend chart, create_alert + save_analysis
    db_facts = [f for f in facts if f["database_id"] == conn.id]
    assert len(db_facts) >= 1
    rev_fact = next(f for f in db_facts if f["category"] == "Revenue")
    assert rev_fact["chart_json"]["kind"] == "trend"
    assert rev_fact["chart_json"]["delta_pct"] is not None
    rev_actions = {a["action_kind"]: a for a in rev_fact["available_actions"]}
    assert "create_alert" in rev_actions
    alert_payload = rev_actions["create_alert"]["action_payload_json"]
    assert alert_payload["connection_id"] == conn.id
    assert alert_payload["glossary_sql"].upper().startswith("SELECT ")
    assert alert_payload["threshold_value"] is not None
    assert alert_payload["comparison_op"] in {"gt", "gte", "lt", "lte", "eq"}
    assert "save_analysis" in rev_actions

    # Chat channel mix + KnowledgeGap + cross_source pairing
    assert any(f["fact_id"] == "chat_channel_mix" for f in facts)
    gap_facts = [f for f in facts if f["fact_id"].startswith("gap_")]
    assert len(gap_facts) == 1
    cross_facts = [f for f in facts if f["fact_id"].startswith("cross_")]
    assert len(cross_facts) >= 1
    cross_fact = cross_facts[0]
    assert cross_fact["database_id"] is None
    source_types = {s["type"] for s in cross_fact["sources_json"]}
    assert {"database", "knowledge_gap"}.issubset(source_types)

    # Uncorroborated gap ("refund policy for Shopify") must keep draft_answer=None
    for gf in gap_facts + cross_facts:
        gap_actions = [a for a in gf["available_actions"] if a["action_kind"] == "resolve_knowledge_gap"]
        assert len(gap_actions) == 1
        assert gap_actions[0]["action_payload_json"]["gap_id"] == gap.id
        assert gap_actions[0]["action_payload_json"]["draft_answer"] is None


def test_collect_fact_packet_mongo_and_offline_db_resilience(isolated_db):
    import models
    from services.insights_fact_collector import collect_fact_packet

    tenant = models.Tenant(name="Atlas Retail")
    isolated_db.add(tenant)
    isolated_db.flush()

    pg_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="Primary Postgres",
        db_type="postgresql",
        connection_string="postgresql://user:pass@unreachable.local:5432/prod",
        status="connected",
    )
    mongo_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="Orders Mongo",
        db_type="mongodb",
        connection_string="mongodb://mongo.local:27017/orders",
        status="connected",
    )
    isolated_db.add_all([pg_conn, mongo_conn])
    isolated_db.commit()

    mongo_payload = {
        "planner_mode": "v2",
        "success": True,
        "status": "success",
        "db_type": "mongodb",
        "available_tables": ["orders"],
        "key_metrics": [
            {
                "id": "orders_revenue_total",
                "kind": "sum",
                "label": "Gross Revenue (all statuses)",
                "value": "$18,400.00",
                "raw_value": 18400.0,
                "status": "available",
                "format": "currency",
                "table": "orders",
                "measure": "total",
                "semantic": "revenue",
                "tier": "headline",
                "metric_recipe": {
                    "metric_id": "orders_revenue_total",
                    "title": "Gross Revenue",
                    "table": "orders",
                    "measure": "total",
                    "aggregation": "sum",
                },
            }
        ],
        "charts": [],
        "data_quality": {"warnings": [], "unavailable_charts": []},
    }

    def _fake_pipeline(**kwargs):
        if kwargs.get("connection_id") == pg_conn.id:
            raise TimeoutError("Connection timed out after 3.0s")
        return mongo_payload

    with patch(
        "services.db_pipeline_service.db_pipeline_service.run_db_pipeline",
        side_effect=_fake_pipeline,
    ):
        packet = collect_fact_packet(isolated_db, tenant.id, budget_seconds=3.5)

    assert packet["has_data"] is True
    assert len(packet["source_warnings"]) >= 1
    assert any("Primary Postgres" in w for w in packet["source_warnings"])

    # Never emit "0 Tables Mapped" anywhere
    serialized = str(packet)
    assert "0 Tables Mapped" not in serialized

    # MongoDB telemetry has tables_count=None
    mongo_tel = next(
        c for c in packet["telemetry"]["databases"]["connections"] if c["name"] == "Orders Mongo"
    )
    assert mongo_tel["tables_count"] is None

    # MongoDB fact excludes create_alert while allowing save_analysis
    mongo_facts = [f for f in packet["facts"] if f["database_id"] == mongo_conn.id]
    assert len(mongo_facts) >= 1
    mongo_actions = {a["action_kind"] for a in mongo_facts[0]["available_actions"]}
    assert "create_alert" not in mongo_actions
    assert "save_analysis" in mongo_actions


def test_collect_fact_packet_query_log_only_when_anomalous(isolated_db):
    import models
    from services.insights_fact_collector import collect_fact_packet

    tenant = models.Tenant(name="Healthy Ops Co")
    isolated_db.add(tenant)
    isolated_db.flush()

    now = _utc_now()
    # 10 healthy logs (0% error, 120ms)
    for i in range(10):
        isolated_db.add(
            models.QueryLog(
                tenant_id=tenant.id,
                natural_query=f"healthy query {i}",
                status="success",
                execution_time_ms=120,
                created_at=now - timedelta(hours=i + 1),
            )
        )
    isolated_db.commit()

    healthy_packet = collect_fact_packet(isolated_db, tenant.id)
    perf_facts = [f for f in healthy_packet["facts"] if f["category"] == "Performance"]
    assert perf_facts == []

    # Add 2 failed queries -> 2/12 = 16.7% (>= 5%)
    for i in range(2):
        isolated_db.add(
            models.QueryLog(
                tenant_id=tenant.id,
                natural_query=f"failing query {i}",
                status="failed",
                error_message="Timeout connecting to warehouse",
                execution_time_ms=3200,
                created_at=now - timedelta(minutes=10 + i),
            )
        )
    isolated_db.commit()

    anomalous_packet = collect_fact_packet(isolated_db, tenant.id)
    perf_facts = [f for f in anomalous_packet["facts"] if f["category"] == "Performance"]
    assert len(perf_facts) == 1
    action_kinds = {a["action_kind"] for a in perf_facts[0]["available_actions"]}
    assert "open_logs" in action_kinds
