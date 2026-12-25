"""Tests for Alembic migration 036_workplace_messaging_channels (SI-4.1-A-T01)."""
from __future__ import annotations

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


def test_migration_036_roundtrip(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "mig036.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = _make_alembic_config(db_url)
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1, f"Expected single linear head, got {heads}"
    assert "036_workplace_messaging_channels" in {
        rev.revision for rev in script.walk_revisions()
    }, "Expected revision 036 in linear Alembic chain"

    # Upgrade to 036 explicitly (chain may have later revisions such as 037)
    command.upgrade(cfg, "036_workplace_messaging_channels")

    engine = create_engine(db_url)
    try:
        insp = inspect(engine)
        tables = set(insp.get_table_names())
        assert "channel_installations" in tables
        assert "channel_user_bindings" in tables
        assert "channel_webhook_events" in tables

        inst_cols = {c["name"] for c in insp.get_columns("channel_installations")}
        assert {
            "id",
            "tenant_id",
            "provider",
            "display_name",
            "workspace_id",
            "bot_app_id",
            "encrypted_bot_token",
            "encrypted_signing_secret",
            "verify_token",
            "default_channel_id",
            "default_widget_key_id",
            "service_url",
            "config_json",
            "enabled",
            "created_by_user_id",
            "created_at",
            "updated_at",
        }.issubset(inst_cols)

        binding_cols = {c["name"] for c in insp.get_columns("channel_user_bindings")}
        assert {
            "id",
            "tenant_id",
            "installation_id",
            "provider",
            "external_user_id",
            "external_email",
            "user_id",
            "verified_via",
            "is_active",
            "created_at",
            "updated_at",
        }.issubset(binding_cols)

        event_cols = {c["name"] for c in insp.get_columns("channel_webhook_events")}
        assert {
            "id",
            "tenant_id",
            "provider",
            "external_event_id",
            "status",
            "created_at",
        }.issubset(event_cols)

        esc_cols = {c["name"] for c in insp.get_columns("support_escalations")}
        assert "external_thread_id" in esc_cols

        inst_uqs = {uq["name"] for uq in insp.get_unique_constraints("channel_installations")}
        binding_uqs = {uq["name"] for uq in insp.get_unique_constraints("channel_user_bindings")}
        event_uqs = {uq["name"] for uq in insp.get_unique_constraints("channel_webhook_events")}
        assert "uq_channel_installations_tenant_provider_ws" in inst_uqs
        assert "uq_channel_user_bindings_tenant_provider_ext" in binding_uqs
        assert "uq_channel_webhook_events_dedup" in event_uqs
    finally:
        engine.dispose()

    # Idempotent re-upgrade
    command.upgrade(cfg, "036_workplace_messaging_channels")

    # Downgrade cleanly back to 035
    command.downgrade(cfg, "035_governed_action_engine_and_hitl")
    engine = create_engine(db_url)
    try:
        insp = inspect(engine)
        tables_after = set(insp.get_table_names())
        assert "channel_installations" not in tables_after
        assert "channel_user_bindings" not in tables_after
        assert "channel_webhook_events" not in tables_after
        esc_cols_after = {c["name"] for c in insp.get_columns("support_escalations")}
        assert "external_thread_id" not in esc_cols_after
    finally:
        engine.dispose()

    # Re-upgrade back to head cleanly
    command.upgrade(cfg, "036_workplace_messaging_channels")
