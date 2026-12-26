"""Tests for Alembic migration 037_live_knowledge_sync_and_chunk_acls (SI-5.1-A-T01)."""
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


def test_migration_037_roundtrip(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "mig037.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = _make_alembic_config(db_url)
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1, f"Expected single linear head, got {heads}"
    assert "037_live_knowledge_sync_and_chunk_acls" in {
        rev.revision for rev in script.walk_revisions()
    }, "Expected revision 037 in linear Alembic chain"

    # Upgrade to 037 explicitly (chain may have later revisions such as 038)
    command.upgrade(cfg, "037_live_knowledge_sync_and_chunk_acls")

    engine = create_engine(db_url)
    try:
        insp = inspect(engine)
        tables = set(insp.get_table_names())
        assert "knowledge_source_connections" in tables

        src_cols = {c["name"] for c in insp.get_columns("knowledge_source_connections")}
        assert {
            "id",
            "tenant_id",
            "provider",
            "display_name",
            "external_workspace_id",
            "encrypted_credentials_json",
            "config_json",
            "delta_cursor",
            "sync_status",
            "last_synced_at",
            "last_error",
            "documents_synced_count",
            "enabled",
            "created_by_user_id",
            "created_at",
            "updated_at",
        }.issubset(src_cols)

        doc_cols = {c["name"] for c in insp.get_columns("documents")}
        assert {
            "source_connection_id",
            "external_source_id",
            "external_version",
            "acl_principals_json",
        }.issubset(doc_cols)

        chunk_cols = {c["name"] for c in insp.get_columns("document_chunks")}
        assert "acl_principals_json" in chunk_cols
    finally:
        engine.dispose()

    # Idempotent re-upgrade
    command.upgrade(cfg, "037_live_knowledge_sync_and_chunk_acls")

    # Downgrade cleanly back to 036
    command.downgrade(cfg, "036_workplace_messaging_channels")
    engine = create_engine(db_url)
    try:
        insp = inspect(engine)
        tables_after = set(insp.get_table_names())
        assert "knowledge_source_connections" not in tables_after
        doc_cols_after = {c["name"] for c in insp.get_columns("documents")}
        assert "source_connection_id" not in doc_cols_after
        assert "external_source_id" not in doc_cols_after
        assert "external_version" not in doc_cols_after
        assert "acl_principals_json" not in doc_cols_after
        chunk_cols_after = {c["name"] for c in insp.get_columns("document_chunks")}
        assert "acl_principals_json" not in chunk_cols_after
    finally:
        engine.dispose()

    # Re-upgrade back to head cleanly
    command.upgrade(cfg, "037_live_knowledge_sync_and_chunk_acls")
