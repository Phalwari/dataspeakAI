"""016_kpi_alerts: Add alert_rules, alert_evaluation_runs, alert_events, and alert_feedback tables (NR-5.1-A)."""

from alembic import op
import sqlalchemy as sa


revision = "016_kpi_alerts"
down_revision = "015_feedback_evaluation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("alert_rules"):
        return

    op.create_table(
        "alert_rules",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("kpi_id", sa.Integer(), sa.ForeignKey("kpi_definitions.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("glossary_term_id", sa.Integer(), sa.ForeignKey("glossary_terms.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("connection_id", sa.Integer(), sa.ForeignKey("database_connections.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("metric_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("rule_type", sa.String(30), nullable=False, server_default="threshold"),  # threshold | anomaly
        sa.Column("comparison_op", sa.String(10), nullable=False, server_default="gt"),  # gt | gte | lt | lte | eq
        sa.Column("threshold_value", sa.Float(), nullable=True),
        sa.Column("anomaly_z_threshold", sa.Float(), nullable=False, server_default="2.5"),
        sa.Column("baseline_window_days", sa.Integer(), nullable=False, server_default="28"),
        sa.Column("seasonal_period_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("min_data_points", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("filters_json", sa.JSON(), nullable=True),
        sa.Column("segment_column", sa.String(120), nullable=True),
        sa.Column("cadence", sa.String(30), nullable=False, server_default="daily"),  # hourly | daily | weekly
        sa.Column("cooldown_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("recipient_user_ids_json", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="preview", index=True),  # preview | active | paused | muted
        sa.Column("muted_until", sa.DateTime(), nullable=True),
        sa.Column("last_evaluated_at", sa.DateTime(), nullable=True),
        sa.Column("last_triggered_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "alert_evaluation_runs",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("rule_id", sa.Integer(), sa.ForeignKey("alert_rules.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("status", sa.String(30), nullable=False, index=True),  # ok | triggered | suppressed | insufficient_data | source_unhealthy
        sa.Column("observed_value", sa.Float(), nullable=True),
        sa.Column("baseline_value", sa.Float(), nullable=True),
        sa.Column("anomaly_score", sa.Float(), nullable=True),
        sa.Column("sample_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("details_json", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("evaluated_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "alert_events",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("rule_id", sa.Integer(), sa.ForeignKey("alert_rules.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("alert_evaluation_runs.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("dedup_key", sa.String(160), nullable=False, index=True),
        sa.Column("severity", sa.String(20), nullable=False, server_default="medium"),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("contributors_json", sa.JSON(), nullable=True),
        sa.Column("evidence_json", sa.JSON(), nullable=True),
        sa.Column("delivery_status", sa.String(30), nullable=False, server_default="pending"),  # pending | delivered | skipped | failed
        sa.Column("delivered_to_json", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="open", index=True),  # open | acknowledged | muted | resolved
        sa.Column("acknowledged_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "alert_feedback",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("event_id", sa.Integer(), sa.ForeignKey("alert_events.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("rule_id", sa.Integer(), sa.ForeignKey("alert_rules.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("is_false_positive", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table_name in ("alert_feedback", "alert_events", "alert_evaluation_runs", "alert_rules"):
        if inspector.has_table(table_name):
            op.drop_table(table_name)
