"""SI-1.1-A-T01: Guarded additive migration 033 roundtrip & idempotency tests."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.runtime.environment import EnvironmentContext
from alembic.config import Config
from alembic.script import ScriptDirectory
import sqlalchemy as sa

import models

REPO_ROOT = Path(__file__).resolve().parent.parent
MIGRATION_PATH = (
    REPO_ROOT / "backend" / "migrations" / "versions" / "033_mcp_oauth_and_byok_eval_matrix.py"
)


def _load_migration():
    assert MIGRATION_PATH.is_file(), f"Missing migration file: {MIGRATION_PATH}"
    spec = importlib.util.spec_from_file_location("mig_033", MIGRATION_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_base_schema(engine: sa.Engine) -> None:
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE tenants (id INTEGER PRIMARY KEY)"))
        conn.execute(sa.text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        conn.execute(sa.text("CREATE TABLE evaluation_datasets (id INTEGER PRIMARY KEY)"))
        conn.execute(sa.text("CREATE TABLE prompt_versions (id INTEGER PRIMARY KEY)"))
        conn.execute(sa.text("CREATE TABLE evaluation_runs (id INTEGER PRIMARY KEY)"))
        conn.execute(
            sa.text(
                "CREATE TABLE tenant_settings ("
                "id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL, theme_mode VARCHAR(20)"
                ")"
            )
        )
        conn.execute(sa.text("INSERT INTO tenants (id) VALUES (1)"))
        conn.execute(sa.text("INSERT INTO tenant_settings (id, tenant_id, theme_mode) VALUES (1, 1, 'dark')"))


def _run_op(engine: sa.Engine, fn) -> None:
    with engine.begin() as conn:
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            fn()


def test_migration_033_single_alembic_head():
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "migrations"))
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1, f"Expected single linear Alembic head, got: {heads}"
    rev = script.get_revision("033_mcp_oauth_and_byok_eval_matrix")
    assert rev is not None and rev.down_revision == "032_billing_sandbox_and_walkthrough"


def test_migration_033_upgrade_idempotent_and_downgrade():
    mig = _load_migration()
    assert mig.revision == "033_mcp_oauth_and_byok_eval_matrix"
    assert mig.down_revision == "032_billing_sandbox_and_walkthrough"

    engine = sa.create_engine("sqlite:///:memory:")
    _make_base_schema(engine)

    # First upgrade
    _run_op(engine, mig.upgrade)
    # Idempotent second upgrade
    _run_op(engine, mig.upgrade)

    insp = sa.inspect(engine)
    tables = set(insp.get_table_names())
    assert "mcp_access_tokens" in tables
    assert "mcp_external_servers" in tables
    assert "evaluation_matrix_runs" in tables

    ts_cols = {c["name"] for c in insp.get_columns("tenant_settings")}
    assert {"embedding_provider_override", "embedding_model_override", "embedding_dimensions"}.issubset(ts_cols)

    # Existing row preserved
    with engine.connect() as conn:
        row = conn.execute(sa.text("SELECT id, tenant_id, theme_mode FROM tenant_settings WHERE id = 1")).fetchone()
        assert row == (1, 1, "dark")

    # Downgrade cleanly removes additive tables & columns
    _run_op(engine, mig.downgrade)
    insp_after = sa.inspect(engine)
    tables_after = set(insp_after.get_table_names())
    assert "mcp_access_tokens" not in tables_after
    assert "mcp_external_servers" not in tables_after
    assert "evaluation_matrix_runs" not in tables_after
    ts_cols_after = {c["name"] for c in insp_after.get_columns("tenant_settings")}
    assert "embedding_provider_override" not in ts_cols_after
    assert "embedding_model_override" not in ts_cols_after
    assert "embedding_dimensions" not in ts_cols_after

    # Existing row still intact
    with engine.connect() as conn:
        row = conn.execute(sa.text("SELECT id, tenant_id, theme_mode FROM tenant_settings WHERE id = 1")).fetchone()
        assert row == (1, 1, "dark")


def test_si1_orm_models_present():
    assert hasattr(models, "McpAccessToken")
    assert hasattr(models, "McpExternalServer")
    assert hasattr(models, "EvaluationMatrixRun")
    ts_cols = {c.name for c in models.TenantSettings.__table__.columns}
    assert {"embedding_provider_override", "embedding_model_override", "embedding_dimensions"}.issubset(ts_cols)
    token_cols = {c.name for c in models.McpAccessToken.__table__.columns}
    assert {"token_hash", "token_prefix", "scopes_json", "code_challenge", "code_challenge_method", "code_used_at"}.issubset(token_cols)
