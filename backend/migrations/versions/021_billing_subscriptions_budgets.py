"""021_billing_subscriptions_budgets: Extend subscriptions/invoices/payments and add billing_webhook_events & tenant_budget_policies (NR-5.2-B)."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "021_billing_subscriptions_budgets"
down_revision: Union[str, None] = "020_usage_ledger_quotas"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _add_missing_columns(inspector, table_name: str, columns: list[sa.Column]) -> None:
    existing = {c["name"] for c in inspector.get_columns(table_name)}
    to_add = [col for col in columns if col.name not in existing]
    if to_add:
        with op.batch_alter_table(table_name) as batch_op:
            for col in to_add:
                batch_op.add_column(col)


def _ensure_index(inspector, table_name: str, index_name: str, cols: list[str], *, unique: bool = False) -> None:
    existing = {i["name"] for i in inspector.get_indexes(table_name)}
    if index_name not in existing:
        op.create_index(index_name, table_name, cols, unique=unique)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "subscriptions" in existing_tables:
        _add_missing_columns(
            inspector,
            "subscriptions",
            [
                sa.Column("stripe_customer_id", sa.String(255), nullable=True),
                sa.Column("stripe_price_id", sa.String(255), nullable=True),
                sa.Column("plan_version", sa.Integer(), nullable=False, server_default="1"),
                sa.Column("currency", sa.String(10), nullable=False, server_default="usd"),
                sa.Column("unit_amount_minor", sa.Integer(), nullable=False, server_default="0"),
                sa.Column("cancel_at_period_end", sa.Boolean(), nullable=False, server_default="0"),
                sa.Column("grace_period_ends_at", sa.DateTime(), nullable=True),
                sa.Column("last_event_created", sa.Integer(), nullable=False, server_default="0"),
                sa.Column("updated_at", sa.DateTime(), nullable=True),
            ],
        )
        _ensure_index(inspector, "subscriptions", "ix_subscriptions_stripe_customer_id", ["stripe_customer_id"])

    if "invoices" in existing_tables:
        _add_missing_columns(
            inspector,
            "invoices",
            [
                sa.Column("tenant_id", sa.Integer(), nullable=True),
                sa.Column("stripe_invoice_id", sa.String(255), nullable=True),
                sa.Column("amount_due_minor", sa.Integer(), nullable=False, server_default="0"),
                sa.Column("amount_paid_minor", sa.Integer(), nullable=False, server_default="0"),
                sa.Column("currency", sa.String(10), nullable=False, server_default="usd"),
                sa.Column("hosted_invoice_url", sa.String(500), nullable=True),
                sa.Column("failure_reason", sa.Text(), nullable=True),
            ],
        )
        _ensure_index(inspector, "invoices", "ix_invoices_tenant_id", ["tenant_id"])
        _ensure_index(inspector, "invoices", "ix_invoices_stripe_invoice_id", ["stripe_invoice_id"], unique=True)

    if "payments" in existing_tables:
        _add_missing_columns(
            inspector,
            "payments",
            [
                sa.Column("tenant_id", sa.Integer(), nullable=True),
                sa.Column("stripe_payment_intent_id", sa.String(255), nullable=True),
                sa.Column("amount_minor", sa.Integer(), nullable=False, server_default="0"),
                sa.Column("currency", sa.String(10), nullable=False, server_default="usd"),
                sa.Column("failure_message", sa.Text(), nullable=True),
            ],
        )
        _ensure_index(inspector, "payments", "ix_payments_tenant_id", ["tenant_id"])
        _ensure_index(inspector, "payments", "ix_payments_stripe_payment_intent_id", ["stripe_payment_intent_id"], unique=True)

    if "billing_webhook_events" not in existing_tables:
        op.create_table(
            "billing_webhook_events",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("event_id", sa.String(255), nullable=False, unique=True, index=True),
            sa.Column("event_type", sa.String(100), nullable=False, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("event_created", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(32), nullable=False, server_default="processed"),
            sa.Column("payload_json", sa.JSON(), nullable=True),
            sa.Column("processed_at", sa.DateTime(), nullable=True),
        )

    if "tenant_budget_policies" not in existing_tables:
        op.create_table(
            "tenant_budget_policies",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, unique=True, index=True),
            sa.Column("monthly_budget_minor", sa.Integer(), nullable=True),
            sa.Column("currency", sa.String(10), nullable=False, server_default="usd"),
            sa.Column("hard_limit_action", sa.String(32), nullable=False, server_default="alert_only"),
            sa.Column("downgrade_provider", sa.String(64), nullable=True),
            sa.Column("downgrade_model", sa.String(128), nullable=True),
            sa.Column("warning_threshold_pct", sa.Integer(), nullable=False, server_default="80"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "tenant_budget_policies" in existing_tables:
        op.drop_table("tenant_budget_policies")
    if "billing_webhook_events" in existing_tables:
        op.drop_table("billing_webhook_events")

    if "payments" in existing_tables:
        p_idx = {i["name"] for i in inspector.get_indexes("payments")}
        for idx_name in ("ix_payments_stripe_payment_intent_id", "ix_payments_tenant_id"):
            if idx_name in p_idx:
                op.drop_index(idx_name, table_name="payments")
        p_cols = {c["name"] for c in inspector.get_columns("payments")}
        drop_p = [c for c in ("failure_message", "currency", "amount_minor", "stripe_payment_intent_id", "tenant_id") if c in p_cols]
        if drop_p:
            with op.batch_alter_table("payments") as batch_op:
                for c in drop_p:
                    batch_op.drop_column(c)

    if "invoices" in existing_tables:
        i_idx = {i["name"] for i in inspector.get_indexes("invoices")}
        for idx_name in ("ix_invoices_stripe_invoice_id", "ix_invoices_tenant_id"):
            if idx_name in i_idx:
                op.drop_index(idx_name, table_name="invoices")
        i_cols = {c["name"] for c in inspector.get_columns("invoices")}
        drop_i = [c for c in ("failure_reason", "hosted_invoice_url", "currency", "amount_paid_minor", "amount_due_minor", "stripe_invoice_id", "tenant_id") if c in i_cols]
        if drop_i:
            with op.batch_alter_table("invoices") as batch_op:
                for c in drop_i:
                    batch_op.drop_column(c)

    if "subscriptions" in existing_tables:
        s_idx = {i["name"] for i in inspector.get_indexes("subscriptions")}
        if "ix_subscriptions_stripe_customer_id" in s_idx:
            op.drop_index("ix_subscriptions_stripe_customer_id", table_name="subscriptions")
        s_cols = {c["name"] for c in inspector.get_columns("subscriptions")}
        drop_s = [
            c for c in (
                "updated_at", "last_event_created", "grace_period_ends_at", "cancel_at_period_end",
                "unit_amount_minor", "currency", "plan_version", "stripe_price_id", "stripe_customer_id",
            ) if c in s_cols
        ]
        if drop_s:
            with op.batch_alter_table("subscriptions") as batch_op:
                for c in drop_s:
                    batch_op.drop_column(c)
