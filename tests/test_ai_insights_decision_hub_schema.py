"""Schema, Alembic migration 031, Pydantic contract, and SQLite path redaction tests
for the AI Insights Decision Hub (Task 1).
"""

from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError


BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"


def test_sqlite_path_redaction_across_os_formats():
    from schemas import DatabaseConnectionResponse
    from services.crypto_service import encrypt_secret

    posix = DatabaseConnectionResponse(
        id=1,
        name="Shopify",
        db_type="sqlite",
        status="connected",
        connection_string="sqlite:////app/data/sqlite_dbs/shopify_t21_5.db",
    )
    win = DatabaseConnectionResponse(
        id=2,
        name="Win",
        db_type="sqlite",
        status="connected",
        connection_string="sqlite:///C:/Users/app/demo.db",
    )
    win_backslash = DatabaseConnectionResponse(
        id=3,
        name="WinBackslash",
        db_type="sqlite",
        status="connected",
        connection_string=r"sqlite:///C:\Users\app\demo.db",
    )
    mem = DatabaseConnectionResponse(
        id=4,
        name="Mem",
        db_type="sqlite",
        status="connected",
        connection_string="sqlite:///:memory:",
    )
    encrypted_posix = DatabaseConnectionResponse(
        id=5,
        name="EncryptedShopify",
        db_type="sqlite",
        status="connected",
        connection_string=encrypt_secret("sqlite:////app/data/sqlite_dbs/shopify_t21_5.db"),
    )
    pg = DatabaseConnectionResponse(
        id=6,
        name="Postgres",
        db_type="postgresql",
        status="connected",
        connection_string="postgresql://analyst:topsecret@db.example.com:5432/analytics",
    )
    bare = DatabaseConnectionResponse(
        id=7,
        name="Bare",
        db_type="sqlite",
        status="connected",
        connection_string="sqlite:///demo.db",
    )

    assert posix.connection_string == "sqlite:///.../shopify_t21_5.db"
    assert win.connection_string == "sqlite:///.../demo.db"
    assert win_backslash.connection_string == "sqlite:///.../demo.db"
    assert mem.connection_string == "sqlite:///:memory:"
    assert bare.connection_string == "sqlite:///demo.db"
    assert encrypted_posix.connection_string == "sqlite:///.../shopify_t21_5.db"
    assert pg.connection_string == "postgresql://analyst:***@db.example.com:5432/analytics"


def test_generated_insight_and_recommendation_decision_hub_columns(isolated_db):
    from models import GeneratedInsight, Recommendation, Tenant
    from schemas import (
        GeneratedInsightItem,
        InsightChartPayload,
        InsightEvidencePayload,
        InsightFeedbackRequest,
        InsightSourceChip,
        RecommendationExecuteRequest,
        RecommendationExecuteResponse,
        RecommendationItem,
    )

    for col in (
        "batch_id",
        "chart_json",
        "sources_json",
        "evidence_json",
        "generation_mode",
        "llm_provider",
        "helpful_vote",
    ):
        assert hasattr(GeneratedInsight, col), f"Missing GeneratedInsight.{col}"

    for col in (
        "action_payload_json",
        "executed_resource_type",
        "executed_resource_id",
        "executed_resource_url",
        "executed_at",
    ):
        assert hasattr(Recommendation, col), f"Missing Recommendation.{col}"

    chart = InsightChartPayload(
        kind="trend",
        title="Weekly Revenue",
        unit="$",
        x_key="week",
        y_key="revenue",
        data=[{"week": "W1", "revenue": 1200}, {"week": "W2", "revenue": 1540}],
        delta_pct=28.3,
    )
    chip = InsightSourceChip(type="database", id=18, name="Shopify")
    evidence = InsightEvidencePayload(
        metrics=[{"label": "MRR", "value": "$42,100", "source": "Shopify"}],
        sql="SELECT SUM(total_amount) FROM orders",
        time_window="Last 14 days",
        chat_samples=["What is our refund policy for Shopify?"],
    )
    exec_req = RecommendationExecuteRequest(
        action_kind="create_alert",
        title="Revenue Drop Alert",
        threshold_value=1000.0,
        comparison_op="<",
        cadence="daily",
    )
    exec_resp = RecommendationExecuteResponse(
        recommendation_id=10,
        status="completed",
        action_kind="create_alert",
        executed_resource_type="alert_rule",
        executed_resource_id=77,
        executed_resource_url="/dashboard/alerts",
        executed_at=datetime.now(timezone.utc),
    )
    fb_up = InsightFeedbackRequest(helpful_vote=1)
    assert fb_up.helpful_vote == 1
    with pytest.raises(ValidationError):
        InsightFeedbackRequest(helpful_vote=2)

    assert chart.model_dump()["kind"] == "trend"
    assert chip.model_dump()["name"] == "Shopify"
    assert evidence.model_dump()["time_window"] == "Last 14 days"
    assert exec_req.model_dump()["action_kind"] == "create_alert"
    assert exec_resp.model_dump()["executed_resource_url"] == "/dashboard/alerts"

    # Persist ORM rows and verify model_validate works for both populated and NULL columns
    tenant = Tenant(name="CloudPulse B2B SaaS")
    isolated_db.add(tenant)
    isolated_db.commit()
    isolated_db.refresh(tenant)

    now = datetime.now(timezone.utc)
    insight_full = GeneratedInsight(
        tenant_id=tenant.id,
        title="Revenue surged 28.3%",
        category="Revenue",
        severity="opportunity",
        summary="Shopify revenue grew week over week.",
        batch_id="batch-001",
        chart_json=chart.model_dump(),
        sources_json=[chip.model_dump()],
        evidence_json=evidence.model_dump(),
        generation_mode="llm",
        llm_provider="gemini",
        helpful_vote=1,
    )
    rec_full = Recommendation(
        action_step="Create revenue alert",
        priority="high",
        action_type="create_alert",
        action_url="/dashboard/alerts",
        status="completed",
        action_payload_json={"action_kind": "create_alert", "connection_id": 18},
        executed_resource_type="alert_rule",
        executed_resource_id=77,
        executed_resource_url="/dashboard/alerts",
        executed_at=now,
    )
    insight_full.recommendations.append(rec_full)

    insight_legacy = GeneratedInsight(
        tenant_id=tenant.id,
        title="Legacy insight with nulls",
        category="Operational",
        severity="warning",
        summary="Legacy row without decision hub columns populated.",
    )
    insight_legacy.recommendations.append(
        Recommendation(action_step="Inspect logs", priority="low")
    )

    isolated_db.add_all([insight_full, insight_legacy])
    isolated_db.commit()
    isolated_db.refresh(insight_full)
    isolated_db.refresh(insight_legacy)

    full_item = GeneratedInsightItem.model_validate(insight_full)
    assert full_item.batch_id == "batch-001"
    assert full_item.chart_json is not None and full_item.chart_json.kind == "trend"
    assert len(full_item.sources_json) == 1 and full_item.sources_json[0].name == "Shopify"
    assert full_item.evidence_json is not None and full_item.evidence_json.sql
    assert full_item.generation_mode == "llm"
    assert full_item.llm_provider == "gemini"
    assert full_item.helpful_vote == 1
    assert full_item.recommendations[0].executed_resource_url == "/dashboard/alerts"

    legacy_item = GeneratedInsightItem.model_validate(insight_legacy)
    assert legacy_item.batch_id is None
    assert legacy_item.chart_json is None
    assert legacy_item.sources_json == []
    assert legacy_item.evidence_json is None
    assert legacy_item.recommendations[0].action_payload_json is None
    assert RecommendationItem.model_validate(insight_legacy.recommendations[0]).executed_at is None


def test_migration_031_upgrade_and_downgrade_idempotent(tmp_path):
    import importlib.util
    import sqlalchemy as sa
    from alembic import command
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory

    db_path = tmp_path / "alembic_031.db"
    db_url = f"sqlite:///{db_path}"

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == ["031_ai_insights_decision_hub"]
    rev = script.get_revision("031_ai_insights_decision_hub")
    assert rev is not None
    assert rev.down_revision == "030_widget_key_appearance"

    engine = sa.create_engine(db_url)
    insight_new_cols = {
        "batch_id",
        "chart_json",
        "sources_json",
        "evidence_json",
        "generation_mode",
        "llm_provider",
        "helpful_vote",
    }
    rec_new_cols = {
        "action_payload_json",
        "executed_resource_type",
        "executed_resource_id",
        "executed_resource_url",
        "executed_at",
    }

    def cols(table_name: str) -> set[str]:
        return {c["name"] for c in sa.inspect(engine).get_columns(table_name)}

    def indexes(table_name: str) -> set[str]:
        return {idx["name"] for idx in sa.inspect(engine).get_indexes(table_name)}

    try:
        # 001_initial_baseline uses Base.metadata.create_all, so upgrading to 031
        # exercises the idempotent path when columns already exist.
        command.upgrade(cfg, "031_ai_insights_decision_hub")
        assert insight_new_cols <= cols("generated_insights")
        assert "ix_generated_insights_batch_id" in indexes("generated_insights")
        assert rec_new_cols <= cols("recommendations")

        # Verify clean downgrade removes all 031 columns and index
        command.downgrade(cfg, "030_widget_key_appearance")
        assert not (insight_new_cols & cols("generated_insights"))
        assert "ix_generated_insights_batch_id" not in indexes("generated_insights")
        assert "title" in cols("generated_insights")
        assert not (rec_new_cols & cols("recommendations"))
        assert "action_step" in cols("recommendations")

        # Verify upgrade from 030 -> 031 creates all columns and index cleanly
        command.upgrade(cfg, "031_ai_insights_decision_hub")
        assert insight_new_cols <= cols("generated_insights")
        assert "ix_generated_insights_batch_id" in indexes("generated_insights")
        assert rec_new_cols <= cols("recommendations")

        # Verify migration module's upgrade() is idempotent when columns/index already exist
        spec = importlib.util.spec_from_file_location(
            "mig_031",
            BACKEND_DIR / "migrations" / "versions" / "031_ai_insights_decision_hub.py",
        )
        mig_031 = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mig_031)
        with engine.begin() as conn:
            mc = MigrationContext.configure(conn)
            with Operations.context(mc):
                mig_031.upgrade()

        assert insight_new_cols <= cols("generated_insights")
        assert "ix_generated_insights_batch_id" in indexes("generated_insights")
        assert rec_new_cols <= cols("recommendations")
    finally:
        engine.dispose()
