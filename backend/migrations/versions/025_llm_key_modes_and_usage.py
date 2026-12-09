"""025_llm_key_modes_and_usage: AI Credentials key-source choice, key health and usage log.

- tenant_settings.llm_key_mode: "system" (default) | "own".
- users.llm_key_mode: "inherit" (default) | "own".
- tenant_llm_providers: personal keys (user_id), key health (status, cooldown,
  last validated/used, last error), default flag, fingerprint and suffix.
- llm_request_usage: append-only per-attempt usage log (no prompts or secrets).

Organizations that already had an enabled BYOK key before this revision used
those keys automatically, so they are backfilled to llm_key_mode="own" to keep
their behaviour unchanged. Everyone else stays on system keys.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "025_llm_key_modes_and_usage"
down_revision: Union[str, None] = "024_platform_governance_and_knowledge_gaps"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _add_missing_columns(inspector, table_name: str, columns: list[sa.Column]) -> list[str]:
    existing = {c["name"] for c in inspector.get_columns(table_name)}
    to_add = [col for col in columns if col.name not in existing]
    if to_add:
        with op.batch_alter_table(table_name) as batch_op:
            for col in to_add:
                batch_op.add_column(col)
    return [col.name for col in to_add]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "tenant_settings" in existing_tables:
        added = _add_missing_columns(
            inspector,
            "tenant_settings",
            [sa.Column("llm_key_mode", sa.String(length=20), nullable=False, server_default="system")],
        )
        if "llm_key_mode" in added and "tenant_llm_providers" in existing_tables:
            op.execute(
                sa.text(
                    "UPDATE tenant_settings SET llm_key_mode = 'own' "
                    "WHERE tenant_id IN (SELECT DISTINCT tenant_id FROM tenant_llm_providers "
                    "WHERE is_enabled = :enabled)"
                ).bindparams(enabled=True)
            )
            op.execute(
                sa.text(
                    "INSERT INTO tenant_settings "
                    "(tenant_id, llm_key_mode, strict_privacy_mode, byok_fallback_to_system) "
                    "SELECT DISTINCT p.tenant_id, 'own', :off, :off FROM tenant_llm_providers p "
                    "WHERE p.is_enabled = :enabled AND NOT EXISTS "
                    "(SELECT 1 FROM tenant_settings s WHERE s.tenant_id = p.tenant_id)"
                ).bindparams(enabled=True, off=False)
            )

    if "users" in existing_tables:
        _add_missing_columns(
            sa.inspect(bind),
            "users",
            [sa.Column("llm_key_mode", sa.String(length=20), nullable=False, server_default="inherit")],
        )

    if "tenant_llm_providers" in existing_tables:
        _add_missing_columns(
            sa.inspect(bind),
            "tenant_llm_providers",
            [
                sa.Column("user_id", sa.Integer(), nullable=True),
                sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
                sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
                sa.Column("fingerprint", sa.String(length=64), nullable=True),
                sa.Column("suffix", sa.String(length=8), nullable=True),
                sa.Column("last_validated_at", sa.DateTime(), nullable=True),
                sa.Column("last_used_at", sa.DateTime(), nullable=True),
                sa.Column("cooldown_until", sa.DateTime(), nullable=True),
                sa.Column("last_error", sa.String(length=300), nullable=True),
            ],
        )
        existing_indexes = {ix["name"] for ix in sa.inspect(bind).get_indexes("tenant_llm_providers")}
        if "ix_tenant_llm_providers_user_id" not in existing_indexes:
            op.create_index("ix_tenant_llm_providers_user_id", "tenant_llm_providers", ["user_id"])
        if "ix_tenant_llm_providers_fingerprint" not in existing_indexes:
            op.create_index("ix_tenant_llm_providers_fingerprint", "tenant_llm_providers", ["fingerprint"])
        existing_fks = {fk.get("name") for fk in sa.inspect(bind).get_foreign_keys("tenant_llm_providers")}
        if "fk_tenant_llm_providers_user_id" not in existing_fks:
            with op.batch_alter_table("tenant_llm_providers") as batch_op:
                batch_op.create_foreign_key(
                    "fk_tenant_llm_providers_user_id", "users", ["user_id"], ["id"], ondelete="CASCADE"
                )

    if "llm_request_usage" not in existing_tables:
        op.create_table(
            "llm_request_usage",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("request_id", sa.String(length=64), nullable=False),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column(
                "credential_id",
                sa.Integer(),
                sa.ForeignKey("tenant_llm_providers.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("credential_label", sa.String(length=100), nullable=True),
            sa.Column("credential_suffix", sa.String(length=8), nullable=True),
            sa.Column("key_source", sa.String(length=20), nullable=False, server_default="system"),
            sa.Column("provider", sa.String(length=50), nullable=False),
            sa.Column("feature", sa.String(length=100), nullable=False, server_default="general"),
            sa.Column("requested_model", sa.String(length=150), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="success"),
            sa.Column("http_status", sa.Integer(), nullable=True),
            sa.Column("error_code", sa.String(length=50), nullable=True),
            sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_llm_request_usage_id", "llm_request_usage", ["id"])
        op.create_index("ix_llm_request_usage_request_id", "llm_request_usage", ["request_id"])
        op.create_index("ix_llm_request_usage_tenant_id", "llm_request_usage", ["tenant_id"])
        op.create_index("ix_llm_request_usage_credential_id", "llm_request_usage", ["credential_id"])
        op.create_index("ix_llm_request_usage_created_at", "llm_request_usage", ["created_at"])
        op.create_index("ix_llm_usage_tenant_created", "llm_request_usage", ["tenant_id", "created_at"])
        op.create_index("ix_llm_usage_user_created", "llm_request_usage", ["user_id", "created_at"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "llm_request_usage" in existing_tables:
        op.drop_table("llm_request_usage")

    if "tenant_llm_providers" in existing_tables:
        existing_fks = {fk.get("name") for fk in inspector.get_foreign_keys("tenant_llm_providers")}
        existing_indexes = {ix["name"] for ix in inspector.get_indexes("tenant_llm_providers")}
        existing_cols = {c["name"] for c in inspector.get_columns("tenant_llm_providers")}
        with op.batch_alter_table("tenant_llm_providers") as batch_op:
            if "fk_tenant_llm_providers_user_id" in existing_fks:
                batch_op.drop_constraint("fk_tenant_llm_providers_user_id", type_="foreignkey")
            for name in ("ix_tenant_llm_providers_user_id", "ix_tenant_llm_providers_fingerprint"):
                if name in existing_indexes:
                    batch_op.drop_index(name)
            for col in (
                "last_error", "cooldown_until", "last_used_at", "last_validated_at",
                "suffix", "fingerprint", "is_default", "status", "user_id",
            ):
                if col in existing_cols:
                    batch_op.drop_column(col)

    for table in ("users", "tenant_settings"):
        if table in existing_tables:
            cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
            if "llm_key_mode" in cols:
                with op.batch_alter_table(table) as batch_op:
                    batch_op.drop_column("llm_key_mode")
