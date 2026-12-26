"""039_platform_announcements: global operator announcements & maintenance banners.

- platform_announcements: info | warning | maintenance banners managed by superadmins
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "039_platform_announcements"
down_revision: Union[str, None] = "038_embedded_bi_sdk_and_semantic_packages"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(table_name: str) -> bool:
    bind = op.get_bind()
    return table_name in set(sa.inspect(bind).get_table_names())


def _has_index(table_name: str, index_name: str) -> bool:
    bind = op.get_bind()
    if not _has_table(table_name):
        return False
    return index_name in {ix["name"] for ix in sa.inspect(bind).get_indexes(table_name)}


def upgrade() -> None:
    if not _has_table("platform_announcements"):
        op.create_table(
            "platform_announcements",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("title", sa.String(length=160), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("severity", sa.String(length=24), nullable=False, server_default="info"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("starts_at", sa.DateTime(), nullable=True),
            sa.Column("ends_at", sa.DateTime(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
    if not _has_index("platform_announcements", "ix_platform_announcements_id"):
        op.create_index("ix_platform_announcements_id", "platform_announcements", ["id"])
    if not _has_index("platform_announcements", "ix_platform_announcements_active"):
        op.create_index("ix_platform_announcements_active", "platform_announcements", ["is_active"])


def downgrade() -> None:
    if _has_index("platform_announcements", "ix_platform_announcements_active"):
        op.drop_index("ix_platform_announcements_active", table_name="platform_announcements")
    if _has_index("platform_announcements", "ix_platform_announcements_id"):
        op.drop_index("ix_platform_announcements_id", table_name="platform_announcements")
    if _has_table("platform_announcements"):
        op.drop_table("platform_announcements")
