"""Tests for Alembic migration 035_governed_action_engine_and_hitl (SI-3.1-A-T01)."""
from __future__ import annotations

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

REPO_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = REPO_ROOT / "backend" / "alembic.ini"


def _make_alembic_config(db_url: str) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_migration_035_roundtrip(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "mig035.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = _make_alembic_config(db_url)
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1, f"Expected single linear head, got {heads}"
    assert "035_governed_action_engine_and_hitl" in {
        rev.revision for rev in script.walk_revisions()
    }, "Expected revision 035 in linear Alembic chain"

    # Upgrade to head
    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    try:
        insp = inspect(engine)
        tables = set(insp.get_table_names())
        assert "action_policies" in tables
        assert "action_execution_ledger" in tables
        assert "action_approval_requests" in tables

        policy_cols = {c["name"] for c in insp.get_columns("action_policies")}
        assert {
            "id",
            "tenant_id",
            "action_name",
            "provider",
            "mode",
            "max_auto_amount",
            "min_confidence",
            "allowed_channels_json",
            "webhook_url",
            "encrypted_webhook_secret",
            "enabled",
            "created_by_user_id",
            "created_at",
            "updated_at",
        }.issubset(policy_cols)

        ledger_cols = {c["name"] for c in insp.get_columns("action_execution_ledger")}
        assert {
            "id",
            "tenant_id",
            "installation_id",
            "idempotency_key",
            "action_name",
            "provider",
            "payload_hash",
            "status",
            "external_reference",
            "result_json",
            "channel",
            "actor_user_id",
            "conversation_id",
            "escalation_id",
            "created_at",
            "updated_at",
        }.issubset(ledger_cols)

        approval_cols = {c["name"] for c in insp.get_columns("action_approval_requests")}
        assert {
            "id",
            "tenant_id",
            "ledger_id",
            "installation_id",
            "action_name",
            "provider",
            "arguments_json",
            "amount_usd",
            "confidence_score",
            "channel",
            "transcript_excerpt",
            "conversation_id",
            "escalation_id",
            "status",
            "approver_id",
            "decision_reason",
            "expires_at",
            "decided_at",
            "created_at",
            "updated_at",
        }.issubset(approval_cols)

        policy_uqs = {uq["name"] for uq in insp.get_unique_constraints("action_policies")}
        ledger_uqs = {uq["name"] for uq in insp.get_unique_constraints("action_execution_ledger")}
        assert "uq_action_policies_tenant_action" in policy_uqs
        assert "uq_action_ledger_tenant_idem_key" in ledger_uqs
    finally:
        engine.dispose()

    # Idempotent re-upgrade
    command.upgrade(cfg, "035_governed_action_engine_and_hitl")

    # Downgrade cleanly back to 034
    command.downgrade(cfg, "034_rls_cls_and_warehouse_cost_policies")
    engine = create_engine(db_url)
    try:
        tables_after = set(inspect(engine).get_table_names())
        assert "action_policies" not in tables_after
        assert "action_execution_ledger" not in tables_after
        assert "action_approval_requests" not in tables_after
    finally:
        engine.dispose()
