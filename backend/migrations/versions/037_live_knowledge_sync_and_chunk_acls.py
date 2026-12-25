"""037_live_knowledge_sync_and_chunk_acls: SI-5 live knowledge sync and source ACL mirroring.

- knowledge_source_connections: per-tenant Google Drive / SharePoint / Notion / Confluence / S3 sync configs
- documents.{source_connection_id, external_source_id, external_version, acl_principals_json}: nullable sync & ACL columns
- document_chunks.acl_principals_json: nullable chunk-level canonical ACL principals
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "037_live_knowledge_sync_and_chunk_acls"
down_revision: Union[str, None] = "036_workplace_messaging_channels"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(table_name: str) -> bool:
    bind = op.get_bind()
    return table_name in set(sa.inspect(bind).get_table_names())


def _has_column(table_name: str, column_name: str) -> bool:
    bind = op.get_bind()
    if not _has_table(table_name):
        return False
    return column_name in {col["name"] for col in sa.inspect(bind).get_columns(table_name)}


def _has_index(table_name: str, index_name: str) -> bool:
    bind = op.get_bind()
    if not _has_table(table_name):
        return False
    return index_name in {idx["name"] for idx in sa.inspect(bind).get_indexes(table_name)}


def upgrade() -> None:
    if not _has_table("knowledge_source_connections"):
        op.create_table(
            "knowledge_source_connections",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("display_name", sa.String(length=128), nullable=False),
            sa.Column("external_workspace_id", sa.String(length=255), nullable=True),
            sa.Column("encrypted_credentials_json", sa.Text(), nullable=True),
            sa.Column("config_json", sa.JSON(), nullable=True),
            sa.Column("delta_cursor", sa.JSON(), nullable=True),
            sa.Column("sync_status", sa.String(length=32), nullable=False, server_default="idle"),
            sa.Column("last_synced_at", sa.DateTime(), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("documents_synced_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
    if not _has_index("knowledge_source_connections", "ix_knowledge_source_connections_tenant_provider"):
        op.create_index(
            "ix_knowledge_source_connections_tenant_provider",
            "knowledge_source_connections",
            ["tenant_id", "provider"],
        )

    if _has_table("documents"):
        if not _has_column("documents", "source_connection_id"):
            op.add_column("documents", sa.Column("source_connection_id", sa.Integer(), nullable=True))
        if not _has_index("documents", "ix_documents_source_connection_id"):
            op.create_index("ix_documents_source_connection_id", "documents", ["source_connection_id"])
        if not _has_column("documents", "external_source_id"):
            op.add_column("documents", sa.Column("external_source_id", sa.String(length=512), nullable=True))
        if not _has_index("documents", "ix_documents_external_source_id"):
            op.create_index("ix_documents_external_source_id", "documents", ["external_source_id"])
        if not _has_column("documents", "external_version"):
            op.add_column("documents", sa.Column("external_version", sa.String(length=255), nullable=True))
        if not _has_column("documents", "acl_principals_json"):
            op.add_column("documents", sa.Column("acl_principals_json", sa.JSON(), nullable=True))

    if _has_table("document_chunks"):
        if not _has_column("document_chunks", "acl_principals_json"):
            op.add_column("document_chunks", sa.Column("acl_principals_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    if _has_table("document_chunks") and _has_column("document_chunks", "acl_principals_json"):
        op.drop_column("document_chunks", "acl_principals_json")

    if _has_table("documents"):
        if _has_column("documents", "acl_principals_json"):
            op.drop_column("documents", "acl_principals_json")
        if _has_column("documents", "external_version"):
            op.drop_column("documents", "external_version")
        if _has_index("documents", "ix_documents_external_source_id"):
            op.drop_index("ix_documents_external_source_id", table_name="documents")
        if _has_column("documents", "external_source_id"):
            op.drop_column("documents", "external_source_id")
        if _has_index("documents", "ix_documents_source_connection_id"):
            op.drop_index("ix_documents_source_connection_id", table_name="documents")
        if _has_column("documents", "source_connection_id"):
            op.drop_column("documents", "source_connection_id")

    if _has_index("knowledge_source_connections", "ix_knowledge_source_connections_tenant_provider"):
        op.drop_index("ix_knowledge_source_connections_tenant_provider", table_name="knowledge_source_connections")
    if _has_table("knowledge_source_connections"):
        op.drop_table("knowledge_source_connections")
