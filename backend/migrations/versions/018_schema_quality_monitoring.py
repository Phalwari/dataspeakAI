"""018_schema_quality_monitoring: Add schema & data-quality monitoring tables (NR-5.1-C)."""

from alembic import op
import sqlalchemy as sa


revision = "018_schema_quality_monitoring"
down_revision = "017_governed_joins"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("source_schema_snapshots"):
        return

    op.create_table(
        "source_schema_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("connection_id", sa.Integer(), sa.ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("schema_hash", sa.String(64), nullable=False, index=True),
        sa.Column("tables_json", sa.JSON(), nullable=False),
        sa.Column("profile_json", sa.JSON(), nullable=False),
        sa.Column("collected_at", sa.DateTime(), nullable=True, index=True),
    )
    op.create_index("idx_snapshots_conn_version", "source_schema_snapshots", ["connection_id", "version"])

    op.create_table(
        "schema_drift_events",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("connection_id", sa.Integer(), sa.ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("snapshot_id", sa.Integer(), sa.ForeignKey("source_schema_snapshots.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("previous_snapshot_id", sa.Integer(), sa.ForeignKey("source_schema_snapshots.id", ondelete="SET NULL"), nullable=True),
        sa.Column("event_type", sa.String(50), nullable=False, index=True),
        sa.Column("severity", sa.String(20), nullable=False, server_default="info", index=True),
        sa.Column("target_table", sa.String(255), nullable=False, index=True),
        sa.Column("target_column", sa.String(255), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("measurements_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="open", index=True),
        sa.Column("acknowledged_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("repair_mapping_json", sa.JSON(), nullable=True),
        sa.Column("repaired_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("repaired_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True, index=True),
    )

    op.create_table(
        "source_dependencies",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("connection_id", sa.Integer(), sa.ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("dependent_type", sa.String(40), nullable=False, index=True),
        sa.Column("dependent_id", sa.Integer(), nullable=False, index=True),
        sa.Column("dependent_name", sa.String(255), nullable=False),
        sa.Column("table_name", sa.String(255), nullable=False, index=True),
        sa.Column("column_name", sa.String(255), nullable=True),
        sa.Column("health_status", sa.String(30), nullable=False, server_default="healthy", index=True),
        sa.Column("status_reason", sa.Text(), nullable=True),
        sa.Column("last_validated_snapshot_id", sa.Integer(), sa.ForeignKey("source_schema_snapshots.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_source_deps_conn_table", "source_dependencies", ["connection_id", "table_name"])

    op.create_table(
        "quality_rules",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("connection_id", sa.Integer(), sa.ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("table_name", sa.String(255), nullable=False, index=True),
        sa.Column("column_name", sa.String(255), nullable=True),
        sa.Column("rule_type", sa.String(40), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("quality_rules"):
        op.drop_table("quality_rules")
    if inspector.has_table("source_dependencies"):
        if "idx_source_deps_conn_table" in {i["name"] for i in inspector.get_indexes("source_dependencies")}:
            op.drop_index("idx_source_deps_conn_table", table_name="source_dependencies")
        op.drop_table("source_dependencies")
    if inspector.has_table("schema_drift_events"):
        op.drop_table("schema_drift_events")
    if inspector.has_table("source_schema_snapshots"):
        if "idx_snapshots_conn_version" in {i["name"] for i in inspector.get_indexes("source_schema_snapshots")}:
            op.drop_index("idx_snapshots_conn_version", table_name="source_schema_snapshots")
        op.drop_table("source_schema_snapshots")
