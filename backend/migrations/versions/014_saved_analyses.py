"""014_saved_analyses: Add saved_analyses, analysis_schedules, and analysis_runs tables (NR-4.2-A)."""

from alembic import op
import sqlalchemy as sa


revision = "014_saved_analyses"
down_revision = "013_evidence_explorer"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("saved_analyses"):
        op.create_table(
            "saved_analyses",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("analysis_type", sa.String(50), nullable=False),
            sa.Column("source_id", sa.Integer(), nullable=True, index=True),
            sa.Column("parameters_json", sa.JSON(), nullable=True),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("visibility", sa.String(20), nullable=False, server_default="private", index=True),
            sa.Column("shared_with_user_ids_json", sa.JSON(), nullable=True),
            sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false(), index=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
    existing_sa_indexes = {idx["name"] for idx in inspector.get_indexes("saved_analyses")} if inspector.has_table("saved_analyses") else set()
    if "idx_saved_analyses_tenant_owner" not in existing_sa_indexes:
        op.create_index("idx_saved_analyses_tenant_owner", "saved_analyses", ["tenant_id", "owner_id"])
    if "idx_saved_analyses_tenant_vis" not in existing_sa_indexes:
        op.create_index("idx_saved_analyses_tenant_vis", "saved_analyses", ["tenant_id", "visibility", "is_archived"])

    if not inspector.has_table("analysis_schedules"):
        op.create_table(
            "analysis_schedules",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("analysis_id", sa.Integer(), sa.ForeignKey("saved_analyses.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
            sa.Column("recurrence", sa.String(20), nullable=False, server_default="weekly"),
            sa.Column("cron_expression", sa.String(100), nullable=True),
            sa.Column("recipients_json", sa.JSON(), nullable=True),
            sa.Column("is_paused", sa.Boolean(), nullable=False, server_default=sa.false(), index=True),
            sa.Column("pause_reason", sa.Text(), nullable=True),
            sa.Column("next_run_at", sa.DateTime(), nullable=True, index=True),
            sa.Column("last_run_at", sa.DateTime(), nullable=True),
            sa.Column("retention_days", sa.Integer(), nullable=False, server_default="90"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )

    if not inspector.has_table("analysis_runs"):
        op.create_table(
            "analysis_runs",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("analysis_id", sa.Integer(), sa.ForeignKey("saved_analyses.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("schedule_id", sa.Integer(), sa.ForeignKey("analysis_schedules.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("run_key", sa.String(200), nullable=False, unique=True, index=True),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending", index=True),
            sa.Column("snapshot_json", sa.JSON(), nullable=True),
            sa.Column("failure_reason", sa.Text(), nullable=True),
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("token_usage", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
            sa.Column("expires_at", sa.DateTime(), nullable=True, index=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("analysis_runs"):
        op.drop_table("analysis_runs")
    if inspector.has_table("analysis_schedules"):
        op.drop_table("analysis_schedules")
    if inspector.has_table("saved_analyses"):
        existing_sa_indexes = {idx["name"] for idx in inspector.get_indexes("saved_analyses")}
        if "idx_saved_analyses_tenant_vis" in existing_sa_indexes:
            op.drop_index("idx_saved_analyses_tenant_vis", table_name="saved_analyses")
        if "idx_saved_analyses_tenant_owner" in existing_sa_indexes:
            op.drop_index("idx_saved_analyses_tenant_owner", table_name="saved_analyses")
        op.drop_table("saved_analyses")
