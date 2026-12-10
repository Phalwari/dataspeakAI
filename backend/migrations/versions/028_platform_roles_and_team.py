"""028_platform_roles_and_team: Tiered platform roles (superadmin vs support) on users.

- users.platform_role: nullable VARCHAR(24) ("superadmin" | "support" | NULL) with index ix_users_platform_role.
- Backfills existing is_platform_admin = True rows to platform_role = 'superadmin'.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "028_platform_roles_and_team"
down_revision: Union[str, None] = "027_voice_sessions_and_escalations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    if "users" not in existing_tables:
        return

    existing_cols = {col["name"] for col in inspector.get_columns("users")}
    if "platform_role" not in existing_cols:
        op.add_column(
            "users",
            sa.Column("platform_role", sa.String(length=24), nullable=True),
        )

    existing_indexes = {idx["name"] for idx in sa.inspect(bind).get_indexes("users")}
    if "ix_users_platform_role" not in existing_indexes:
        op.create_index("ix_users_platform_role", "users", ["platform_role"], unique=False)

    user_cols = {col["name"] for col in sa.inspect(bind).get_columns("users")}
    if "is_platform_admin" in user_cols:
        op.execute(
            sa.text(
                "UPDATE users SET platform_role = 'superadmin' "
                "WHERE is_platform_admin = :is_true AND platform_role IS NULL"
            ).bindparams(is_true=True)
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    if "users" not in existing_tables:
        return

    existing_indexes = {idx["name"] for idx in inspector.get_indexes("users")}
    if "ix_users_platform_role" in existing_indexes:
        op.drop_index("ix_users_platform_role", table_name="users")

    existing_cols = {col["name"] for col in inspector.get_columns("users")}
    if "platform_role" in existing_cols:
        op.drop_column("users", "platform_role")
