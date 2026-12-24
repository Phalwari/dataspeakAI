"""SI-2.1-A-T01: Migration 034 roundtrip, idempotency, ORM models & Pydantic schemas."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

import models
import schemas

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"


def _make_alembic_cfg(db_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_alembic_single_head_is_034():
    from alembic.script import ScriptDirectory

    env = {**os.environ, "PYTHONPATH": str(BACKEND_DIR)}
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "heads"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 1, f"Expected single Alembic head, got: {lines}"

    script = ScriptDirectory.from_config(_make_alembic_cfg("sqlite:///:memory:"))
    revisions = {rev.revision for rev in script.walk_revisions()}
    assert "034_rls_cls_and_warehouse_cost_policies" in revisions


def test_migration_034_upgrade_idempotent_and_downgrade(tmp_path: Path):
    db_file = tmp_path / "mig034.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    cfg = _make_alembic_cfg(db_url)

    # Upgrade to 033 first, then 034
    command.upgrade(cfg, "033_mcp_oauth_and_byok_eval_matrix")
    command.upgrade(cfg, "034_rls_cls_and_warehouse_cost_policies")

    engine = create_engine(db_url)
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    assert "row_access_policies" in tables
    assert "column_access_policies" in tables

    db_conn_cols = {c["name"] for c in insp.get_columns("database_connections")}
    assert "max_bytes_scanned" in db_conn_cols
    assert "warehouse_auth_json_encrypted" in db_conn_cols

    user_cols = {c["name"] for c in insp.get_columns("users")}
    assert "rls_attributes_json" in user_cols

    # Idempotent re-upgrade
    command.upgrade(cfg, "034_rls_cls_and_warehouse_cost_policies")

    # Downgrade back to 033
    command.downgrade(cfg, "033_mcp_oauth_and_byok_eval_matrix")
    insp_after = inspect(engine)
    tables_after = set(insp_after.get_table_names())
    assert "row_access_policies" not in tables_after
    assert "column_access_policies" not in tables_after
    assert "max_bytes_scanned" not in {c["name"] for c in insp_after.get_columns("database_connections")}
    assert "warehouse_auth_json_encrypted" not in {c["name"] for c in insp_after.get_columns("database_connections")}
    assert "rls_attributes_json" not in {c["name"] for c in insp_after.get_columns("users")}
    engine.dispose()


def test_si2_orm_models_and_schemas_exist():
    assert hasattr(models, "RowAccessPolicy")
    assert hasattr(models, "ColumnAccessPolicy")
    assert hasattr(models.DatabaseConnection, "max_bytes_scanned")
    assert hasattr(models.DatabaseConnection, "warehouse_auth_json_encrypted")
    assert hasattr(models.User, "rls_attributes_json")

    for schema_name in (
        "RowAccessPolicyCreate",
        "RowAccessPolicyUpdate",
        "RowAccessPolicyOut",
        "ColumnAccessPolicyCreate",
        "ColumnAccessPolicyUpdate",
        "ColumnAccessPolicyOut",
        "PolicyDryRunPreviewRequest",
        "PolicyDryRunPreviewResponse",
        "UserRlsAttributesUpdate",
        "PiiRedactionRulesUpdate",
        "PiiRedactionRulesOut",
    ):
        assert hasattr(schemas, schema_name), f"Missing schema: {schema_name}"

    conn_create = schemas.DatabaseConnectionCreate(
        db_type="snowflake",
        database="ANALYTICS",
        max_bytes_scanned=1073741824,
        warehouse_auth={"account": "xy12345", "private_key": "SECRET"},
    )
    assert conn_create.max_bytes_scanned == 1073741824
    assert "warehouse_auth" not in schemas.DatabaseConnectionResponse.model_fields
    assert "warehouse_auth_json_encrypted" not in schemas.DatabaseConnectionResponse.model_fields
