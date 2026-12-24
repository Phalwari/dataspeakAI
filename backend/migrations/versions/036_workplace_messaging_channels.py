"""036_workplace_messaging_channels: SI-4 Slack, Microsoft Teams & WhatsApp Business channels.

- channel_installations: per-tenant channel credentials (Fernet-encrypted) & default widget/channel bindings
- channel_user_bindings: external_user_id <-> internal user_id for RBAC/RLS parity
- channel_webhook_events: restart-safe webhook event/message deduplication (e.g. WhatsApp wamid, Slack event_id)
- support_escalations.external_thread_id: nullable thread reference for 2-way WhatsApp replies
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "036_workplace_messaging_channels"
down_revision: Union[str, None] = "035_governed_action_engine_and_hitl"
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


def upgrade() -> None:
    if not _has_table("channel_installations"):
        op.create_table(
            "channel_installations",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("display_name", sa.String(length=128), nullable=True),
            sa.Column("workspace_id", sa.String(length=128), nullable=True),
            sa.Column("bot_app_id", sa.String(length=128), nullable=True),
            sa.Column("encrypted_bot_token", sa.Text(), nullable=True),
            sa.Column("encrypted_signing_secret", sa.Text(), nullable=True),
            sa.Column("verify_token", sa.String(length=255), nullable=True),
            sa.Column("default_channel_id", sa.String(length=128), nullable=True),
            sa.Column(
                "default_widget_key_id",
                sa.Integer(),
                sa.ForeignKey("widget_keys.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("service_url", sa.String(length=512), nullable=True),
            sa.Column("config_json", sa.JSON(), nullable=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column(
                "created_by_user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint(
                "tenant_id",
                "provider",
                "workspace_id",
                name="uq_channel_installations_tenant_provider_ws",
            ),
        )
        op.create_index("ix_channel_installations_tenant_id", "channel_installations", ["tenant_id"])
        op.create_index("ix_channel_installations_provider", "channel_installations", ["provider"])
        op.create_index("ix_channel_installations_workspace_id", "channel_installations", ["workspace_id"])

    if not _has_table("channel_user_bindings"):
        op.create_table(
            "channel_user_bindings",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column(
                "installation_id",
                sa.Integer(),
                sa.ForeignKey("channel_installations.id", ondelete="CASCADE"),
                nullable=True,
            ),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("external_user_id", sa.String(length=128), nullable=False),
            sa.Column("external_email", sa.String(length=255), nullable=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("verified_via", sa.String(length=32), nullable=False, server_default="admin"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint(
                "tenant_id",
                "provider",
                "external_user_id",
                name="uq_channel_user_bindings_tenant_provider_ext",
            ),
        )
        op.create_index("ix_channel_user_bindings_tenant_id", "channel_user_bindings", ["tenant_id"])
        op.create_index("ix_channel_user_bindings_installation_id", "channel_user_bindings", ["installation_id"])
        op.create_index("ix_channel_user_bindings_external_user_id", "channel_user_bindings", ["external_user_id"])
        op.create_index("ix_channel_user_bindings_user_id", "channel_user_bindings", ["user_id"])

    if not _has_table("channel_webhook_events"):
        op.create_table(
            "channel_webhook_events",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("external_event_id", sa.String(length=191), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="processed"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint(
                "tenant_id",
                "provider",
                "external_event_id",
                name="uq_channel_webhook_events_dedup",
            ),
        )
        op.create_index("ix_channel_webhook_events_tenant_id", "channel_webhook_events", ["tenant_id"])

    if _has_table("support_escalations") and not _has_column("support_escalations", "external_thread_id"):
        with op.batch_alter_table("support_escalations") as batch_op:
            batch_op.add_column(sa.Column("external_thread_id", sa.String(length=191), nullable=True))


def downgrade() -> None:
    if _has_table("support_escalations") and _has_column("support_escalations", "external_thread_id"):
        with op.batch_alter_table("support_escalations") as batch_op:
            batch_op.drop_column("external_thread_id")

    if _has_table("channel_webhook_events"):
        op.drop_table("channel_webhook_events")
    if _has_table("channel_user_bindings"):
        op.drop_table("channel_user_bindings")
    if _has_table("channel_installations"):
        op.drop_table("channel_installations")
