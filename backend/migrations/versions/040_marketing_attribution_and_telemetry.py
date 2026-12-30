"""040_marketing_attribution_and_telemetry: first-party telemetry & tenant attribution.

- marketing_telemetry_events: cookie-free append-only marketing event ledger
- tenants.acquisition_*: nullable first-touch acquisition metadata
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "040_marketing_attribution_and_telemetry"
down_revision: Union[str, None] = "039_platform_announcements"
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


def _has_index(table_name: str, index_name: str) -> bool:
    bind = op.get_bind()
    if not _has_table(table_name):
        return False
    return index_name in {ix["name"] for ix in sa.inspect(bind).get_indexes(table_name)}


_TENANT_ACQ_COLUMNS = (
    ("acquisition_source", sa.String(length=120)),
    ("acquisition_medium", sa.String(length=120)),
    ("acquisition_campaign", sa.String(length=160)),
    ("acquisition_referrer", sa.String(length=255)),
    ("acquisition_landing_path", sa.String(length=255)),
)


def upgrade() -> None:
    if not _has_table("marketing_telemetry_events"):
        op.create_table(
            "marketing_telemetry_events",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("event_type", sa.String(length=32), nullable=False),
            sa.Column("path", sa.String(length=255), nullable=False),
            sa.Column("utm_source", sa.String(length=120), nullable=True),
            sa.Column("utm_medium", sa.String(length=120), nullable=True),
            sa.Column("utm_campaign", sa.String(length=160), nullable=True),
            sa.Column("utm_content", sa.String(length=160), nullable=True),
            sa.Column("utm_term", sa.String(length=160), nullable=True),
            sa.Column("referrer_host", sa.String(length=255), nullable=True),
            sa.Column("visitor_day_hash", sa.String(length=64), nullable=False),
            sa.Column(
                "tenant_id",
                sa.Integer(),
                sa.ForeignKey("tenants.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
    if not _has_index("marketing_telemetry_events", "ix_marketing_telemetry_events_id"):
        op.create_index("ix_marketing_telemetry_events_id", "marketing_telemetry_events", ["id"])
    if not _has_index("marketing_telemetry_events", "ix_marketing_telemetry_events_visitor_day_hash"):
        op.create_index(
            "ix_marketing_telemetry_events_visitor_day_hash",
            "marketing_telemetry_events",
            ["visitor_day_hash"],
        )
    if not _has_index("marketing_telemetry_events", "ix_marketing_telemetry_events_tenant_id"):
        op.create_index(
            "ix_marketing_telemetry_events_tenant_id",
            "marketing_telemetry_events",
            ["tenant_id"],
        )
    if not _has_index("marketing_telemetry_events", "ix_marketing_telemetry_created_event"):
        op.create_index(
            "ix_marketing_telemetry_created_event",
            "marketing_telemetry_events",
            ["created_at", "event_type"],
        )

    for col_name, col_type in _TENANT_ACQ_COLUMNS:
        if not _has_column("tenants", col_name):
            op.add_column("tenants", sa.Column(col_name, col_type, nullable=True))


def downgrade() -> None:
    if _has_table("tenants"):
        existing_cols = [name for name, _ in _TENANT_ACQ_COLUMNS if _has_column("tenants", name)]
        if existing_cols:
            with op.batch_alter_table("tenants") as batch_op:
                for col_name in existing_cols:
                    batch_op.drop_column(col_name)

    if _has_table("marketing_telemetry_events"):
        for ix_name in (
            "ix_marketing_telemetry_created_event",
            "ix_marketing_telemetry_events_tenant_id",
            "ix_marketing_telemetry_events_visitor_day_hash",
            "ix_marketing_telemetry_events_id",
        ):
            if _has_index("marketing_telemetry_events", ix_name):
                op.drop_index(ix_name, table_name="marketing_telemetry_events")
        op.drop_table("marketing_telemetry_events")
