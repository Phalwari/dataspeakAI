"""TDD tests for grounded LLMGateway synthesis, fallback & non-destructive archival."""

import json
import os
import sys
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from database import Base  # noqa: E402
import models  # noqa: E402
from services import insights_engine as ie  # noqa: E402


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSession()

    tenant = models.Tenant(id=1, name="Northstar Retail", plan="Pro")
    session.add(tenant)
    session.flush()

    conn = models.DatabaseConnection(
        id=1,
        tenant_id=1,
        name="Orders DB",
        db_type="postgresql",
        status="connected",
    )
    session.add(conn)
    session.commit()

    try:
        yield session
    finally:
        session.close()


def _sample_fact_packet():
    chart_payload = {
        "kind": "trend",
        "title": "Monthly Revenue ($)",
        "unit": "$",
        "x_key": "period",
        "y_key": "value",
        "data": [
            {"period": "2026-10", "value": 42000},
            {"period": "2026-11", "value": 48500},
        ],
        "delta_pct": 15.5,
    }
    sources_payload = [{"type": "database", "id": 1, "name": "Orders DB"}]
    evidence_payload = {
        "metrics": [{"label": "Total Revenue", "value": "$48,500", "source": "Orders DB"}],
        "sql": "SELECT SUM(amount) FROM orders",
        "time_window": "Last 14 days",
        "chat_samples": [],
    }
    actions_payload = [
        {
            "action_kind": "create_alert",
            "action_step": "Create KPI alert for Total Revenue on Orders DB",
            "priority": "high",
            "action_type": "navigate_analytics",
            "action_url": "/dashboard/alerts",
            "action_payload_json": {
                "connection_id": 1,
                "title": "Orders DB: Total Revenue Alert",
                "glossary_sql": "SELECT SUM(amount) FROM orders",
                "threshold_value": 41225.0,
                "comparison_op": "lt",
                "cadence": "daily",
            },
        },
        {
            "action_kind": "open_db_insights",
            "action_step": "Explore Orders DB insights",
            "priority": "low",
            "action_type": "navigate_databases",
            "action_url": "/dashboard/insights?connection_id=1",
            "action_payload_json": {"connection_id": 1},
        },
    ]
    return {
        "tenant_name": "Northstar Retail",
        "database_id": None,
        "has_data": True,
        "facts": [
            {
                "fact_id": "db_1_kpi_0",
                "category": "Revenue",
                "severity": "opportunity",
                "database_id": 1,
                "db_type": "postgresql",
                "headline": "Orders DB: Total Revenue ($48,500)",
                "summary_facts": {
                    "source": "Orders DB",
                    "metric_label": "Total Revenue",
                    "value": "$48,500",
                    "raw_value": 48500.0,
                    "delta_pct": 15.5,
                    "table": "orders",
                },
                "chart_json": chart_payload,
                "sources_json": sources_payload,
                "evidence_json": evidence_payload,
                "available_actions": actions_payload,
            },
            {
                "fact_id": "chat_channel_mix",
                "category": "Customer Success",
                "severity": "opportunity",
                "database_id": None,
                "db_type": None,
                "headline": "18 conversations across 2 channels",
                "summary_facts": {"conversations_14d": 18},
                "chart_json": {
                    "kind": "bar",
                    "title": "14-Day Conversations by Channel",
                    "unit": None,
                    "x_key": "channel",
                    "y_key": "count",
                    "data": [{"channel": "web", "count": 12}, {"channel": "widget", "count": 6}],
                    "delta_pct": None,
                },
                "sources_json": [{"type": "chat", "id": None, "name": "Chat Channels"}],
                "evidence_json": {"metrics": [], "sql": None, "time_window": "Last 14 days", "chat_samples": []},
                "available_actions": [
                    {
                        "action_kind": "ask_chat",
                        "action_step": "Review recent chat conversations",
                        "priority": "low",
                        "action_type": "general",
                        "action_url": "/dashboard/chat",
                        "action_payload_json": {"prompt": "Summarize recent chat topics"},
                    }
                ],
            },
        ],
        "source_warnings": [],
        "telemetry": {"databases": {}, "chat": {}, "queries": {}},
    }


def test_grounded_llm_synthesis_attaches_fact_charts_and_remaps_analytics(db_session):
    packet = _sample_fact_packet()
    expected_fact = packet["facts"][0]

    llm_output = json.dumps(
        [
            {
                "title": "Revenue Momentum on Orders DB",
                "category": "Revenue",
                "severity": "opportunity",
                "summary": "Total Revenue reached $48,500 (+15.5%).",
                "impact_score": 8.4,
                "confidence_score": 0.93,
                "fact_ids": ["db_1_kpi_0"],
                "recommendations": [
                    {
                        "action_step": "Inspect revenue breakdown",
                        "priority": "high",
                        "action_type": "navigate_analytics",
                        "action_url": "/dashboard/analytics",
                    }
                ],
            }
        ]
    )

    with (
        patch.object(ie, "collect_fact_packet", return_value=packet, create=True),
        patch.object(ie, "generate", return_value=llm_output),
    ):
        persisted = ie.InsightsEngine.refresh_tenant_insights(
            tenant_id=1, database_id=None, db=db_session
        )

    assert len(persisted) == 1
    ins = persisted[0]
    assert ins.chart_json == expected_fact["chart_json"]
    assert ins.sources_json == expected_fact["sources_json"]
    assert ins.evidence_json == expected_fact["evidence_json"]
    assert ins.generation_mode == "llm"
    assert ins.database_id == 1
    assert ins.recommendations[0].action_url == "/dashboard/insights"


def test_unknown_fact_ids_trigger_data_grounded_fallback(db_session):
    packet = _sample_fact_packet()
    hallucinated = json.dumps(
        [
            {
                "title": "Fake",
                "category": "Revenue",
                "severity": "critical",
                "summary": "999% growth",
                "fact_ids": ["nonexistent_99"],
                "recommendations": [],
            }
        ]
    )

    with (
        patch.object(ie, "collect_fact_packet", return_value=packet, create=True),
        patch.object(ie, "generate", return_value=hallucinated),
    ):
        persisted = ie.InsightsEngine.refresh_tenant_insights(
            tenant_id=1, database_id=None, db=db_session
        )

    assert len(persisted) >= 2
    assert all(ins.generation_mode == "deterministic" for ins in persisted)
    assert all("999% growth" not in ins.summary for ins in persisted)
    assert all(ins.chart_json is not None for ins in persisted)


def test_refresh_archives_prior_active_insights_without_orphans(db_session):
    packet = _sample_fact_packet()

    with (
        patch.object(ie, "collect_fact_packet", return_value=packet, create=True),
        patch.object(ie, "generate", side_effect=RuntimeError("offline")),
    ):
        batch_1 = ie.InsightsEngine.refresh_tenant_insights(
            tenant_id=1, database_id=None, db=db_session
        )
        batch_2 = ie.InsightsEngine.refresh_tenant_insights(
            tenant_id=1, database_id=None, db=db_session
        )

    assert len(batch_1) > 0
    assert len(batch_2) > 0

    batch_1_ids = {i.id for i in batch_1}
    batch_2_ids = {i.id for i in batch_2}
    assert batch_1_ids.isdisjoint(batch_2_ids)

    refreshed_1 = (
        db_session.query(models.GeneratedInsight)
        .filter(models.GeneratedInsight.id.in_(batch_1_ids))
        .all()
    )
    refreshed_2 = (
        db_session.query(models.GeneratedInsight)
        .filter(models.GeneratedInsight.id.in_(batch_2_ids))
        .all()
    )

    assert all(i.status == "archived" for i in refreshed_1)
    assert all(i.status == "active" for i in refreshed_2)
    assert refreshed_1[0].batch_id is not None
    assert refreshed_2[0].batch_id is not None
    assert refreshed_1[0].batch_id != refreshed_2[0].batch_id

    orphaned_count = (
        db_session.query(models.Recommendation)
        .filter(models.Recommendation.insight_id.is_(None))
        .count()
    )
    assert orphaned_count == 0
    total_recs = db_session.query(models.Recommendation).count()
    expected_recs = sum(len(i.recommendations) for i in refreshed_1) + sum(
        len(i.recommendations) for i in refreshed_2
    )
    assert total_recs == expected_recs


def test_build_grounded_recommendations_does_not_blindly_attach_first_payload():
    primary_fact = {
        "available_actions": [
            {
                "action_kind": "create_alert",
                "action_step": "Create alert",
                "action_url": "/dashboard/alerts",
                "action_payload_json": {"action_kind": "create_alert", "threshold_value": 100},
            }
        ]
    }
    recs_unmatched = ie._build_grounded_recommendations(
        [{"action_step": "Check logs", "action_url": "/dashboard/logs"}],
        primary_fact,
    )
    assert len(recs_unmatched) == 1
    assert recs_unmatched[0]["action_url"] == "/dashboard/logs"
    assert recs_unmatched[0]["action_payload_json"] is None

    recs_by_kind_no_url = ie._build_grounded_recommendations(
        [{"action_kind": "create_alert", "action_step": "Alert on drop"}],
        primary_fact,
    )
    assert recs_by_kind_no_url[0]["action_url"] == "/dashboard/alerts"
    assert recs_by_kind_no_url[0]["action_payload_json"]["action_kind"] == "create_alert"


def test_generate_records_resolved_provider_and_ai_insights_purpose():
    captured = {}

    class _FakeGateway:
        def __init__(self):
            self.last_provider = None

        def generate_sync(self, **kwargs):
            captured.update(kwargs)
            self.last_provider = "groq"
            return "[]"

    with patch.object(ie, "LLMGateway", _FakeGateway):
        ie.generate("test prompt", provider="auto")

    assert captured["purpose"] == "ai_insights"
    assert ie._last_llm_provider.get() == "groq"


def test_empty_fact_packet_never_falls_back_to_zero_tables_mapped():
    telemetry = {
        "has_data": True,
        "queries": {"total": 0, "failed": 0, "failure_rate_pct": 0.0, "avg_latency_ms": 0.0},
        "databases": {"count": 1, "total_tables": 0, "connections": [{"id": 1, "name": "DB", "db_type": "postgresql", "tables_count": 0}]},
        "knowledge_base": {"documents_count": 0, "chunks_count": 0},
    }
    packet_with_warning = {
        "facts": [],
        "source_warnings": ["Primary DB is currently unreachable or timed out."],
    }
    res_warn = ie.InsightsEngine.synthesize_insights_with_ai(
        telemetry, [], database_id=1, fact_packet=packet_with_warning
    )
    assert len(res_warn) == 1
    assert res_warn[0]["title"] == "Data Source Collection Notice"
    assert "0 Tables" not in str(res_warn)
    assert "Unprofiled" not in str(res_warn)

    res_empty = ie.InsightsEngine.generate_deterministic_fallback(
        telemetry, [], database_id=1, fact_packet={"facts": [], "source_warnings": []}
    )
    assert res_empty == []
