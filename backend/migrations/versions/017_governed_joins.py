"""017_governed_joins: Add approved_joins table (NR-5.1-B)."""

from alembic import op
import sqlalchemy as sa


revision = "017_governed_joins"
down_revision = "016_kpi_alerts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("approved_joins"):
        return

    op.create_table(
        "approved_joins",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("connection_id", sa.Integer(), sa.ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("schema_id", sa.Integer(), sa.ForeignKey("database_schemas.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("source_table", sa.String(255), nullable=False, index=True),
        sa.Column("source_columns", sa.JSON(), nullable=False),
        sa.Column("target_table", sa.String(255), nullable=False, index=True),
        sa.Column("target_columns", sa.JSON(), nullable=False),
        sa.Column("cardinality", sa.String(30), nullable=False, server_default="many_to_one"),
        sa.Column("direction", sa.String(20), nullable=False, server_default="left"),
        sa.Column("source_kind", sa.String(30), nullable=False, server_default="foreign_key"),
        sa.Column("status", sa.String(30), nullable=False, server_default="approved", index=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("constraint_name", sa.String(255), nullable=True),
        sa.Column("reviewed_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_approved_joins_conn_status", "approved_joins", ["connection_id", "status"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("approved_joins"):
        existing_indexes = {idx["name"] for idx in inspector.get_indexes("approved_joins")}
        if "idx_approved_joins_conn_status" in existing_indexes:
            op.drop_index("idx_approved_joins_conn_status", table_name="approved_joins")
        op.drop_table("approved_joins")
