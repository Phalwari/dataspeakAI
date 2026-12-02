"""020_usage_ledger_quotas: Add usage_reservations and usage_ledger_entries tables (NR-3.1-B)."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "020_usage_ledger_quotas"
down_revision: Union[str, None] = "019_enterprise_identity_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "usage_reservations" not in existing_tables:
        op.create_table(
            "usage_reservations",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("request_id", sa.String(128), nullable=False, unique=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("feature", sa.String(64), nullable=False, server_default="query"),
            sa.Column("billing_period", sa.String(16), nullable=False, index=True),
            sa.Column("reserved_units", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("status", sa.String(24), nullable=False, server_default="reserved", index=True),
            sa.Column("expires_at", sa.DateTime(), nullable=False, index=True),
            sa.Column("settled_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index(
            "idx_usage_res_tenant_period_status",
            "usage_reservations",
            ["tenant_id", "billing_period", "status"],
        )

    if "usage_ledger_entries" not in existing_tables:
        op.create_table(
            "usage_ledger_entries",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("request_id", sa.String(128), nullable=False, index=True),
            sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("feature", sa.String(64), nullable=False, server_default="query"),
            sa.Column("billing_period", sa.String(16), nullable=False, index=True),
            sa.Column("provider", sa.String(64), nullable=True),
            sa.Column("model_name", sa.String(128), nullable=True),
            sa.Column("provider_input_tokens", sa.Integer(), nullable=True),
            sa.Column("provider_output_tokens", sa.Integer(), nullable=True),
            sa.Column("provider_total_tokens", sa.Integer(), nullable=True),
            sa.Column("is_estimated", sa.Boolean(), nullable=False, server_default="0"),
            sa.Column("billable_units", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("operational_cost_usd", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("outcome", sa.String(24), nullable=False, server_default="completed", index=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("request_id", "attempt_number", name="uq_usage_ledger_req_attempt"),
        )
        op.create_index(
            "idx_usage_ledger_tenant_period",
            "usage_ledger_entries",
            ["tenant_id", "billing_period"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "usage_ledger_entries" in existing_tables:
        ledger_indexes = {idx["name"] for idx in inspector.get_indexes("usage_ledger_entries")}
        if "idx_usage_ledger_tenant_period" in ledger_indexes:
            op.drop_index("idx_usage_ledger_tenant_period", table_name="usage_ledger_entries")
        op.drop_table("usage_ledger_entries")

    if "usage_reservations" in existing_tables:
        res_indexes = {idx["name"] for idx in inspector.get_indexes("usage_reservations")}
        if "idx_usage_res_tenant_period_status" in res_indexes:
            op.drop_index("idx_usage_res_tenant_period_status", table_name="usage_reservations")
        op.drop_table("usage_reservations")
