"""038_embedded_bi_sdk_and_semantic_packages: SI-6 embeddable BI SDK & semantic package audit.

- embed_analytics_keys: per-tenant ek_live_... hashed keys with origin/RLS/rate-limit rules
- semantic_package_exports: audit log for Open Semantic YAML (osi_v1) exports and imports
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "038_embedded_bi_sdk_and_semantic_packages"
down_revision: Union[str, None] = "037_live_knowledge_sync_and_chunk_acls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(table_name: str) -> bool:
    bind = op.get_bind()
    return table_name in set(sa.inspect(bind).get_table_names())


def _has_index(table_name: str, index_name: str) -> bool:
    bind = op.get_bind()
    if not _has_table(table_name):
        return False
    return index_name in {idx["name"] for idx in sa.inspect(bind).get_indexes(table_name)}


def upgrade() -> None:
    if not _has_table("embed_analytics_keys"):
        op.create_table(
            "embed_analytics_keys",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(length=128), nullable=False),
            sa.Column("key_prefix", sa.String(length=24), nullable=False),
            sa.Column("key_hash", sa.String(length=128), nullable=False),
            sa.Column("allowed_origins_json", sa.JSON(), nullable=False),
            sa.Column("database_id", sa.Integer(), sa.ForeignKey("database_connections.id", ondelete="SET NULL"), nullable=True),
            sa.Column("allowed_dashboard_ids_json", sa.JSON(), nullable=True),
            sa.Column("required_rls_claims_json", sa.JSON(), nullable=False),
            sa.Column("appearance_json", sa.JSON(), nullable=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("rate_limit_per_min", sa.Integer(), nullable=False, server_default="60"),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("last_used_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
    if not _has_index("embed_analytics_keys", "ix_embed_analytics_keys_tenant_id"):
        op.create_index("ix_embed_analytics_keys_tenant_id", "embed_analytics_keys", ["tenant_id"])
    if not _has_index("embed_analytics_keys", "ix_embed_analytics_keys_key_hash"):
        op.create_index("ix_embed_analytics_keys_key_hash", "embed_analytics_keys", ["key_hash"], unique=True)

    if not _has_table("semantic_package_exports"):
        op.create_table(
            "semantic_package_exports",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("direction", sa.String(length=16), nullable=False),
            sa.Column("format", sa.String(length=32), nullable=False, server_default="osi_v1"),
            sa.Column("connection_id", sa.Integer(), sa.ForeignKey("database_connections.id", ondelete="SET NULL"), nullable=True),
            sa.Column("term_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("join_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("sha256_digest", sa.String(length=64), nullable=False),
            sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
    if not _has_index("semantic_package_exports", "ix_semantic_package_exports_tenant_id"):
        op.create_index("ix_semantic_package_exports_tenant_id", "semantic_package_exports", ["tenant_id"])


def downgrade() -> None:
    if _has_table("semantic_package_exports"):
        op.drop_table("semantic_package_exports")
    if _has_table("embed_analytics_keys"):
        op.drop_table("embed_analytics_keys")
