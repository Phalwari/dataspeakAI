"""015_feedback_evaluation: Add message_feedback, evaluation_datasets, evaluation_cases, prompt_versions, and evaluation_runs tables (NR-4.2-B)."""

from alembic import op
import sqlalchemy as sa


revision = "015_feedback_evaluation"
down_revision = "014_saved_analyses"
branch_labels = None
depends_on = None


_TABLES = (
    "message_feedback",
    "evaluation_datasets",
    "evaluation_cases",
    "prompt_versions",
    "evaluation_runs",
)


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())

    if "message_feedback" not in existing:
        op.create_table(
            "message_feedback",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("message_id", sa.Integer(), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("conversation_id", sa.Integer(), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("category", sa.String(50), nullable=False, index=True),
            sa.Column("comment", sa.Text(), nullable=True),
            sa.Column("user_correction", sa.Text(), nullable=True),
            sa.Column("provenance_json", sa.JSON(), nullable=True),
            sa.Column("status", sa.String(30), nullable=False, server_default="new", index=True),
            sa.Column("assigned_to_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("disposition_notes", sa.Text(), nullable=True),
            sa.Column("duplicate_of_feedback_id", sa.Integer(), sa.ForeignKey("message_feedback.id", ondelete="SET NULL"), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )

    if "evaluation_datasets" not in existing:
        op.create_table(
            "evaluation_datasets",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True),
            sa.Column("scope", sa.String(20), nullable=False, server_default="tenant", index=True),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("version", sa.String(50), nullable=False, server_default="v1"),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("is_frozen", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )

    if "evaluation_cases" not in existing:
        op.create_table(
            "evaluation_cases",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("dataset_id", sa.Integer(), sa.ForeignKey("evaluation_datasets.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("source_feedback_id", sa.Integer(), sa.ForeignKey("message_feedback.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True),
            sa.Column("is_redacted", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("redacted_query", sa.Text(), nullable=False),
            sa.Column("redacted_context", sa.Text(), nullable=True),
            sa.Column("expected_answer", sa.Text(), nullable=True),
            sa.Column("expected_sql", sa.Text(), nullable=True),
            sa.Column("expected_source_ids_json", sa.JSON(), nullable=True),
            sa.Column("assertions_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )

    if "prompt_versions" not in existing:
        op.create_table(
            "prompt_versions",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True),
            sa.Column("name", sa.String(100), nullable=False, index=True),
            sa.Column("version_tag", sa.String(50), nullable=False),
            sa.Column("template_text", sa.Text(), nullable=False),
            sa.Column("model_name", sa.String(100), nullable=False, server_default="gemini-2.5-flash"),
            sa.Column("status", sa.String(30), nullable=False, server_default="draft", index=True),
            sa.Column("rollback_parent_id", sa.Integer(), sa.ForeignKey("prompt_versions.id", ondelete="SET NULL"), nullable=True),
            sa.Column("approved_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("approved_at", sa.DateTime(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )

    if "evaluation_runs" not in existing:
        op.create_table(
            "evaluation_runs",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("dataset_id", sa.Integer(), sa.ForeignKey("evaluation_datasets.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("prompt_version_id", sa.Integer(), sa.ForeignKey("prompt_versions.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True),
            sa.Column("candidate_model_name", sa.String(100), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="completed", index=True),
            sa.Column("metrics_json", sa.JSON(), nullable=True),
            sa.Column("case_results_json", sa.JSON(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    for table in reversed(_TABLES):
        if table in existing:
            op.drop_table(table)
