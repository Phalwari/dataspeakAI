"""Tests for Alembic migration 038_embedded_bi_sdk_and_semantic_packages (SI-6.1-A-T01)."""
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


def test_migration_038_roundtrip(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "mig038.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = _make_alembic_config(db_url)
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1, f"Expected single Alembic head, got {heads}"

    # Upgrade to revision 038 explicitly
    command.upgrade(cfg, "038_embedded_bi_sdk_and_semantic_packages")

    engine = create_engine(db_url)
    try:
        insp = inspect(engine)
        tables = set(insp.get_table_names())
        assert "embed_analytics_keys" in tables
        assert "semantic_package_exports" in tables

        embed_cols = {c["name"] for c in insp.get_columns("embed_analytics_keys")}
        assert {
            "id",
            "tenant_id",
            "name",
            "key_prefix",
            "key_hash",
            "allowed_origins_json",
            "database_id",
            "allowed_dashboard_ids_json",
            "required_rls_claims_json",
            "appearance_json",
            "enabled",
            "rate_limit_per_min",
            "created_by_user_id",
            "last_used_at",
            "created_at",
            "updated_at",
        }.issubset(embed_cols)

        sem_cols = {c["name"] for c in insp.get_columns("semantic_package_exports")}
        assert {
            "id",
            "tenant_id",
            "direction",
            "format",
            "connection_id",
            "term_count",
            "join_count",
            "sha256_digest",
            "actor_user_id",
            "metadata_json",
            "created_at",
        }.issubset(sem_cols)
    finally:
        engine.dispose()

    # Idempotent re-upgrade
    command.upgrade(cfg, "038_embedded_bi_sdk_and_semantic_packages")

    # Downgrade cleanly back to 037
    command.downgrade(cfg, "037_live_knowledge_sync_and_chunk_acls")
    engine = create_engine(db_url)
    try:
        insp = inspect(engine)
        tables_after = set(insp.get_table_names())
        assert "embed_analytics_keys" not in tables_after
        assert "semantic_package_exports" not in tables_after
    finally:
        engine.dispose()

    # Re-upgrade back to head cleanly
    command.upgrade(cfg, "038_embedded_bi_sdk_and_semantic_packages")
