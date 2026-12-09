"""026_pluggable_connectors_and_shopify: Pluggable connectors, Shopify & widget tool flag.

- connector_installations: tenant-scoped connector configs, encrypted secrets, warehouse FK, cursor state.
- connector_sync_runs: per-run sync audit/progress records.
- connector_webhook_events: replay-protection deduplication table keyed on (provider, external_event_id).
- widget_keys.allow_connector_tools: opt-in toggle (default False) for public widget connector tools.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "026_pluggable_connectors_and_shopify"
down_revision: Union[str, None] = "025_llm_key_modes_and_usage"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "connector_installations" not in existing_tables:
        op.create_table(
            "connector_installations",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("provider", sa.String(length=50), nullable=False, index=True),
            sa.Column("external_account_id", sa.String(length=255), nullable=False),
            sa.Column("encrypted_credentials", sa.Text(), nullable=True),
            sa.Column("encrypted_webhook_secret", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
            sa.Column("database_connection_id", sa.Integer(), sa.ForeignKey("database_connections.id", ondelete="SET NULL"), nullable=True),
            sa.Column("cursor_json", sa.JSON(), nullable=True),
            sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("tenant_id", "provider", "external_account_id", name="uq_connector_tenant_provider_account"),
        )

    if "connector_sync_runs" not in existing_tables:
        op.create_table(
            "connector_sync_runs",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("installation_id", sa.Integer(), sa.ForeignKey("connector_installations.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("sync_type", sa.String(length=32), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="running"),
            sa.Column("records_synced", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("error_detail", sa.Text(), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        )

    if "connector_webhook_events" not in existing_tables:
        op.create_table(
            "connector_webhook_events",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("provider", sa.String(length=50), nullable=False, index=True),
            sa.Column("external_event_id", sa.String(length=255), nullable=False),
            sa.Column("topic", sa.String(length=128), nullable=False),
            sa.Column("installation_id", sa.Integer(), sa.ForeignKey("connector_installations.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="processed"),
            sa.Column("processed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("provider", "external_event_id", name="uq_connector_webhook_provider_event"),
        )

    if "widget_keys" in existing_tables:
        wk_cols = {c["name"] for c in sa.inspect(bind).get_columns("widget_keys")}
        if "allow_connector_tools" not in wk_cols:
            with op.batch_alter_table("widget_keys") as batch_op:
                batch_op.add_column(
                    sa.Column("allow_connector_tools", sa.Boolean(), nullable=False, server_default=sa.false())
                )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "widget_keys" in existing_tables:
        wk_cols = {c["name"] for c in inspector.get_columns("widget_keys")}
        if "allow_connector_tools" in wk_cols:
            with op.batch_alter_table("widget_keys") as batch_op:
                batch_op.drop_column("allow_connector_tools")

    if "connector_webhook_events" in existing_tables:
        op.drop_table("connector_webhook_events")

    if "connector_sync_runs" in existing_tables:
        op.drop_table("connector_sync_runs")

    if "connector_installations" in existing_tables:
        op.drop_table("connector_installations")
