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


def test_sql_synthesis_for_v2_metrics_and_runner_measure_field(isolated_db):
    import models
    from services.insights.planner import MetricSpec
    from services.insights.runner import _metric_payload
    from services.insights_fact_collector import collect_fact_packet

    spec = MetricSpec(
        id="orders_avg",
        kind="average",
        table="orders",
        measure="total_amount",
        semantic="revenue",
    )

    class _FakeRes:
        status = "available"
        value = 42.5
        reason = None

    payload = _metric_payload(spec, _FakeRes())
    assert payload["measure"] == "total_amount"

    tenant = models.Tenant(name="V2 SQL Synth Co")
    isolated_db.add(tenant)
    isolated_db.flush()
    pg_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="Warehouse",
        db_type="postgresql",
        connection_string="postgresql://u:p@localhost:5432/dw",
        status="connected",
    )
    isolated_db.add(pg_conn)
    isolated_db.commit()

    v2_payload = {
        "planner_mode": "v2",
        "success": True,
        "key_metrics": [
            {
                "id": "orders_avg",
                "kind": "average",
                "label": "Avg Order Value",
                "value": "$42.50",
                "raw_value": 42.5,
                "status": "available",
                "format": "currency",
                "table": "orders",
                "measure": "total_amount",
                "semantic": "revenue",
            }
        ],
        "charts": [],
    }
    with patch(
        "services.db_pipeline_service.db_pipeline_service.run_db_pipeline",
        return_value=v2_payload,
    ):
        packet = collect_fact_packet(isolated_db, tenant.id)

    db_facts = [f for f in packet["facts"] if f["database_id"] == pg_conn.id]
    assert len(db_facts) == 1
    sql = db_facts[0]["evidence_json"]["sql"]
    assert sql == "SELECT ROUND(AVG(total_amount), 2) AS metric_value FROM orders"

    actions = {a["action_kind"]: a for a in db_facts[0]["available_actions"]}
    assert "create_alert" in actions
    assert actions["create_alert"]["action_payload_json"]["glossary_sql"] == sql
    assert "save_analysis" in actions
    defn = actions["save_analysis"]["action_payload_json"]["definition_json"]
    assert defn["sql"] == sql
    assert defn["database_id"] == pg_conn.id
    assert defn["target_ref"] == "orders.total_amount"
    assert defn["aggregation"] == "AVG"


def test_mongo_without_target_ref_omits_save_analysis_and_alert():
    import models
    from services.insights_fact_collector import _build_db_actions

    conn = models.DatabaseConnection(id=9, tenant_id=1, name="Mongo", db_type="mongodb")
    actions = _build_db_actions(
        conn,
        {"label": "Docs", "metric_recipe": {"metric_id": "m1"}},
        sql_text=None,
        raw_value=10,
        category="Operational",
    )
    kinds = {a["action_kind"] for a in actions}
    assert "create_alert" not in kinds
    assert "save_analysis" not in kinds


def test_query_log_latency_1200ms_threshold_and_headline(isolated_db):
    import models
    from services.insights_fact_collector import collect_fact_packet

    tenant = models.Tenant(name="Latency Co")
    isolated_db.add(tenant)
    isolated_db.flush()
    now = _utc_now()
    for i in range(4):
        isolated_db.add(
            models.QueryLog(
                tenant_id=tenant.id,
                natural_query=f"slow query {i}",
                status="success",
                execution_time_ms=1350,
                created_at=now - timedelta(minutes=10 + i),
            )
        )
    isolated_db.commit()

    packet = collect_fact_packet(isolated_db, tenant.id)
    perf = [f for f in packet["facts"] if f["fact_id"] == "query_perf_anomaly"]
    assert len(perf) == 1
    assert "Average query latency elevated at 1350" in perf[0]["headline"]


def test_cross_source_pairing_requires_keyword_overlap(isolated_db):
    import models
    from services.insights_fact_collector import _pair_cross_source_facts

    db_facts = [
        {
            "fact_id": "db_1_kpi_0",
            "headline": "Warehouse: Gross Revenue at $12,000",
            "summary_facts": {"table": "orders", "metric_label": "Gross Revenue"},
            "chart_json": {"kind": "kpi_delta", "title": "Gross Revenue", "data": []},
            "sources_json": [{"type": "database", "id": 1, "name": "Warehouse"}],
            "evidence_json": {"metrics": [], "sql": None},
        }
    ]
    unrelated_gap = models.KnowledgeGap(
        id=77,
        tenant_id=1,
        scrubbed_question="How do I reset my SSO password?",
        source_channel="widget",
        occurrence_count=3,
        visibility="public",
    )
    assert _pair_cross_source_facts(db_facts, [unrelated_gap]) == []

    related_gap = models.KnowledgeGap(
        id=78,
        tenant_id=1,
        scrubbed_question="Why are orders missing from revenue reports?",
        source_channel="widget",
        occurrence_count=2,
        visibility="internal",
    )
    paired = _pair_cross_source_facts(db_facts, [related_gap])
    assert len(paired) == 1
    assert paired[0]["fact_id"] == "cross_1_gap_78"


def test_collect_fact_packet_caps_connections_at_six(isolated_db):
    import models
    from services.insights_fact_collector import collect_fact_packet

    tenant = models.Tenant(name="Many DBs Co")
    isolated_db.add(tenant)
    isolated_db.flush()
    for i in range(8):
        isolated_db.add(
            models.DatabaseConnection(
                tenant_id=tenant.id,
                name=f"DB_{i}",
                db_type="postgresql",
                connection_string="postgresql://u:p@localhost:5432/db",
                status="connected",
            )
        )
    isolated_db.commit()

    called_ids = []

    def _fake_pipeline(**kwargs):
        called_ids.append(kwargs["connection_id"])
        return {"planner_mode": "v2", "success": True, "key_metrics": [], "charts": []}

    with patch(
        "services.db_pipeline_service.db_pipeline_service.run_db_pipeline",
        side_effect=_fake_pipeline,
    ):
        packet = collect_fact_packet(isolated_db, tenant.id)

    assert len(called_ids) == 6
    assert any("first 6 of 8" in w for w in packet["source_warnings"])
