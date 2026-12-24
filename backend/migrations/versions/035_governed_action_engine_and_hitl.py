"""035_governed_action_engine_and_hitl: SI-3 Governed Action Engine, idempotency ledger & HITL queue.

- action_policies: per-tenant action mode, thresholds, allowed channels, webhook config
- action_execution_ledger: unique (tenant_id, idempotency_key) mutation dedup ledger
- action_approval_requests: human-in-the-loop approval queue linked to ledger & threads
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "035_governed_action_engine_and_hitl"
down_revision: Union[str, None] = "034_rls_cls_and_warehouse_cost_policies"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(table_name: str) -> bool:
    bind = op.get_bind()
    return table_name in set(sa.inspect(bind).get_table_names())


def upgrade() -> None:
    if not _has_table("action_policies"):
        op.create_table(
            "action_policies",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("action_name", sa.String(length=128), nullable=False),
            sa.Column("provider", sa.String(length=64), nullable=False),
            sa.Column(
                "mode",
                sa.String(length=32),
                nullable=False,
                server_default="require_human_approval",
            ),
            sa.Column("max_auto_amount", sa.Float(), nullable=True),
            sa.Column("min_confidence", sa.Float(), nullable=True),
            sa.Column("allowed_channels_json", sa.JSON(), nullable=True),
            sa.Column("webhook_url", sa.String(length=1024), nullable=True),
            sa.Column("encrypted_webhook_secret", sa.Text(), nullable=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("tenant_id", "action_name", name="uq_action_policies_tenant_action"),
        )
        op.create_index("ix_action_policies_tenant_id", "action_policies", ["tenant_id"])
        op.create_index("ix_action_policies_action_name", "action_policies", ["action_name"])

    if not _has_table("action_execution_ledger"):
        op.create_table(
            "action_execution_ledger",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column(
                "installation_id",
                sa.Integer(),
                sa.ForeignKey("connector_installations.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("idempotency_key", sa.String(length=255), nullable=False),
            sa.Column("action_name", sa.String(length=128), nullable=False),
            sa.Column("provider", sa.String(length=64), nullable=False),
            sa.Column("payload_hash", sa.String(length=64), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("external_reference", sa.String(length=255), nullable=True),
            sa.Column("result_json", sa.JSON(), nullable=True),
            sa.Column("channel", sa.String(length=32), nullable=True),
            sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column(
                "conversation_id",
                sa.Integer(),
                sa.ForeignKey("conversations.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "escalation_id",
                sa.Integer(),
                sa.ForeignKey("support_escalations.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_action_ledger_tenant_idem_key"),
        )
        op.create_index("ix_action_execution_ledger_tenant_id", "action_execution_ledger", ["tenant_id"])
        op.create_index("ix_action_execution_ledger_installation_id", "action_execution_ledger", ["installation_id"])
        op.create_index("ix_action_execution_ledger_action_name", "action_execution_ledger", ["action_name"])
        op.create_index("ix_action_execution_ledger_status", "action_execution_ledger", ["status"])

    if not _has_table("action_approval_requests"):
        op.create_table(
            "action_approval_requests",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column(
                "ledger_id",
                sa.Integer(),
                sa.ForeignKey("action_execution_ledger.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "installation_id",
                sa.Integer(),
                sa.ForeignKey("connector_installations.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("action_name", sa.String(length=128), nullable=False),
            sa.Column("provider", sa.String(length=64), nullable=False),
            sa.Column("arguments_json", sa.JSON(), nullable=False),
            sa.Column("amount_usd", sa.Float(), nullable=True),
            sa.Column("confidence_score", sa.Float(), nullable=True),
            sa.Column("channel", sa.String(length=32), nullable=True),
            sa.Column("transcript_excerpt", sa.Text(), nullable=True),
            sa.Column(
                "conversation_id",
                sa.Integer(),
                sa.ForeignKey("conversations.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "escalation_id",
                sa.Integer(),
                sa.ForeignKey("support_escalations.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
            sa.Column("approver_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("decision_reason", sa.Text(), nullable=True),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.Column("decided_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_action_approval_requests_tenant_id", "action_approval_requests", ["tenant_id"])
        op.create_index("ix_action_approval_requests_ledger_id", "action_approval_requests", ["ledger_id"])
        op.create_index("ix_action_approval_requests_installation_id", "action_approval_requests", ["installation_id"])
        op.create_index("ix_action_approval_requests_status", "action_approval_requests", ["status"])


def downgrade() -> None:
    if _has_table("action_approval_requests"):
        op.drop_table("action_approval_requests")
    if _has_table("action_execution_ledger"):
        op.drop_table("action_execution_ledger")
    if _has_table("action_policies"):
        op.drop_table("action_policies")
