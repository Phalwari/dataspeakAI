"""033_mcp_oauth_and_byok_eval_matrix: SI-1 MCP OAuth, external servers, eval matrix & embedding overrides.

- mcp_access_tokens: scoped hashed mcp_live_... tokens & single-use PKCE auth codes
- mcp_external_servers: tenant-approved external MCP servers with Fernet-encrypted auth header
- evaluation_matrix_runs: grouped multi-model BYOK evaluation matrix runs
- tenant_settings: nullable embedding_provider_override, embedding_model_override, embedding_dimensions
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "033_mcp_oauth_and_byok_eval_matrix"
down_revision: Union[str, None] = "032_billing_sandbox_and_walkthrough"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(table_name: str) -> bool:
    bind = op.get_bind()
    return table_name in set(sa.inspect(bind).get_table_names())


def _add_column_if_missing(table_name: str, column: sa.Column) -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table_name not in set(inspector.get_table_names()):
        return
    existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
    if column.name not in existing_cols:
        op.add_column(table_name, column)


def _drop_column_if_present(table_name: str, column_name: str) -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table_name not in set(inspector.get_table_names()):
        return
    existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
    if column_name in existing_cols:
        with op.batch_alter_table(table_name) as batch_op:
            batch_op.drop_column(column_name)


def upgrade() -> None:
    if not _has_table("mcp_access_tokens"):
        op.create_table(
            "mcp_access_tokens",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("token_prefix", sa.String(length=24), nullable=False),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column("scopes_json", sa.JSON(), nullable=False),
            sa.Column("code_challenge", sa.String(length=128), nullable=True),
            sa.Column("code_challenge_method", sa.String(length=16), nullable=True),
            sa.Column("code_used_at", sa.DateTime(), nullable=True),
            sa.Column("last_used_at", sa.DateTime(), nullable=True),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("token_hash", name="uq_mcp_access_tokens_token_hash"),
        )
        op.create_index("ix_mcp_access_tokens_tenant_id", "mcp_access_tokens", ["tenant_id"])
        op.create_index("ix_mcp_access_tokens_user_id", "mcp_access_tokens", ["user_id"])
        op.create_index("ix_mcp_access_tokens_token_hash", "mcp_access_tokens", ["token_hash"], unique=True)

    if not _has_table("mcp_external_servers"):
        op.create_table(
            "mcp_external_servers",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("endpoint_url", sa.String(length=500), nullable=False),
            sa.Column("auth_header_encrypted", sa.Text(), nullable=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("allowed_tools_json", sa.JSON(), nullable=True),
            sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="10"),
            sa.Column("last_health_check_at", sa.DateTime(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_mcp_external_servers_tenant_id", "mcp_external_servers", ["tenant_id"])

    if not _has_table("evaluation_matrix_runs"):
        op.create_table(
            "evaluation_matrix_runs",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("dataset_id", sa.Integer(), sa.ForeignKey("evaluation_datasets.id", ondelete="CASCADE"), nullable=False),
            sa.Column("prompt_version_id", sa.Integer(), sa.ForeignKey("prompt_versions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="queued"),
            sa.Column("baseline_run_id", sa.Integer(), sa.ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True),
            sa.Column("candidates_json", sa.JSON(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_evaluation_matrix_runs_tenant_id", "evaluation_matrix_runs", ["tenant_id"])
        op.create_index("ix_evaluation_matrix_runs_dataset_id", "evaluation_matrix_runs", ["dataset_id"])

    _add_column_if_missing(
        "tenant_settings",
        sa.Column("embedding_provider_override", sa.String(length=64), nullable=True),
    )
    _add_column_if_missing(
        "tenant_settings",
        sa.Column("embedding_model_override", sa.String(length=128), nullable=True),
    )
    _add_column_if_missing(
        "tenant_settings",
        sa.Column("embedding_dimensions", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    _drop_column_if_present("tenant_settings", "embedding_dimensions")
    _drop_column_if_present("tenant_settings", "embedding_model_override")
    _drop_column_if_present("tenant_settings", "embedding_provider_override")

    if _has_table("evaluation_matrix_runs"):
        op.drop_table("evaluation_matrix_runs")
    if _has_table("mcp_external_servers"):
        op.drop_table("mcp_external_servers")
    if _has_table("mcp_access_tokens"):
        op.drop_table("mcp_access_tokens")
