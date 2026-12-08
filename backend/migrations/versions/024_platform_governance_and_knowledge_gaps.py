"""024_platform_governance_and_knowledge_gaps: Tenant suspension, quota overrides, platform audit log, knowledge gaps (FE-0.1-A-T01)."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "024_platform_governance_and_knowledge_gaps"
down_revision: Union[str, None] = "023_tenant_llm_byok_and_privacy"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_TENANT_COLUMNS = ("status", "suspended_at", "suspended_reason")


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "tenants" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("tenants")}
        to_add = [
            col
            for col in (
                sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
                sa.Column("suspended_at", sa.DateTime(), nullable=True),
                sa.Column("suspended_reason", sa.Text(), nullable=True),
            )
            if col.name not in existing_cols
        ]
        if to_add:
            with op.batch_alter_table("tenants") as batch_op:
                for col in to_add:
                    batch_op.add_column(col)
        existing_indexes = {ix["name"] for ix in sa.inspect(bind).get_indexes("tenants")}
        if "ix_tenants_status" not in existing_indexes:
            op.create_index("ix_tenants_status", "tenants", ["status"])

    if "tenant_quota_overrides" not in existing_tables:
        op.create_table(
            "tenant_quota_overrides",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("monthly_query_limit", sa.Integer(), nullable=True),
            sa.Column("monthly_voice_minutes_limit", sa.Integer(), nullable=True),
            sa.Column("max_databases", sa.Integer(), nullable=True),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_tenant_quota_overrides_tenant_id", "tenant_quota_overrides", ["tenant_id"], unique=True)

    if "platform_audit_logs" not in existing_tables:
        op.create_table(
            "platform_audit_logs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("actor_email", sa.String(length=255), nullable=True),
            sa.Column("action", sa.String(length=120), nullable=False),
            sa.Column("target_tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True),
            sa.Column("target_resource", sa.String(length=255), nullable=True),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_platform_audit_logs_actor_user_id", "platform_audit_logs", ["actor_user_id"])
        op.create_index("ix_platform_audit_logs_action", "platform_audit_logs", ["action"])
        op.create_index("ix_platform_audit_logs_target_tenant_id", "platform_audit_logs", ["target_tenant_id"])
        op.create_index("ix_platform_audit_logs_created_at", "platform_audit_logs", ["created_at"])

    if "knowledge_gaps" not in existing_tables:
        op.create_table(
            "knowledge_gaps",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("normalized_hash", sa.String(length=64), nullable=False),
            sa.Column("scrubbed_question", sa.Text(), nullable=False),
            sa.Column("source_channel", sa.String(length=30), nullable=False, server_default="dashboard"),
            sa.Column("capture_reason", sa.String(length=40), nullable=False),
            sa.Column("visibility", sa.String(length=20), nullable=False, server_default="internal"),
            sa.Column("occurrence_count", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
            sa.Column("curated_answer", sa.Text(), nullable=True),
            sa.Column("resolved_document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
            sa.Column("resolved_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("last_seen_at", sa.DateTime(), nullable=True),
            sa.Column("resolved_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("tenant_id", "normalized_hash", name="uq_knowledge_gaps_tenant_hash"),
        )
        op.create_index("ix_knowledge_gaps_tenant_id", "knowledge_gaps", ["tenant_id"])
        op.create_index("ix_knowledge_gaps_status", "knowledge_gaps", ["status"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "knowledge_gaps" in existing_tables:
        op.drop_index("ix_knowledge_gaps_status", table_name="knowledge_gaps")
        op.drop_index("ix_knowledge_gaps_tenant_id", table_name="knowledge_gaps")
        op.drop_table("knowledge_gaps")

    if "platform_audit_logs" in existing_tables:
        for ix in (
            "ix_platform_audit_logs_created_at",
            "ix_platform_audit_logs_target_tenant_id",
            "ix_platform_audit_logs_action",
            "ix_platform_audit_logs_actor_user_id",
        ):
            op.drop_index(ix, table_name="platform_audit_logs")
        op.drop_table("platform_audit_logs")

    if "tenant_quota_overrides" in existing_tables:
        op.drop_index("ix_tenant_quota_overrides_tenant_id", table_name="tenant_quota_overrides")
        op.drop_table("tenant_quota_overrides")

    if "tenants" in existing_tables:
        existing_indexes = {ix["name"] for ix in inspector.get_indexes("tenants")}
        if "ix_tenants_status" in existing_indexes:
            op.drop_index("ix_tenants_status", table_name="tenants")
        existing_cols = {c["name"] for c in inspector.get_columns("tenants")}
        to_drop = [c for c in reversed(_TENANT_COLUMNS) if c in existing_cols]
        if to_drop:
            with op.batch_alter_table("tenants") as batch_op:
                for col_name in to_drop:
                    batch_op.drop_column(col_name)
