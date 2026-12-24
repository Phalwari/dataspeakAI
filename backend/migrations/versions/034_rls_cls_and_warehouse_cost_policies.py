"""034_rls_cls_and_warehouse_cost_policies: SI-2 RLS/CLS policies, user attributes & warehouse cost config.

- row_access_policies: intra-tenant row-level security predicates per database table
- column_access_policies: intra-tenant column-level security rules (deny / mask)
- database_connections: nullable max_bytes_scanned (BigInteger), warehouse_auth_json_encrypted (Text)
- users: nullable rls_attributes_json (JSON)
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "034_rls_cls_and_warehouse_cost_policies"
down_revision: Union[str, None] = "033_mcp_oauth_and_byok_eval_matrix"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(table_name: str) -> bool:
    bind = op.get_bind()
    return table_name in set(sa.inspect(bind).get_table_names())


def _add_column_if_missing(table_name: str, column: sa.Column) -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table_name not in set(inspector.get_table_names()):
        return
    existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
    if column.name not in existing_cols:
        op.add_column(table_name, column)


def _drop_column_if_present(table_name: str, column_name: str) -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table_name not in set(inspector.get_table_names()):
        return
    existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
    if column_name in existing_cols:
        with op.batch_alter_table(table_name) as batch_op:
            batch_op.drop_column(column_name)


def upgrade() -> None:
    _add_column_if_missing(
        "database_connections",
        sa.Column("max_bytes_scanned", sa.BigInteger(), nullable=True),
    )
    _add_column_if_missing(
        "database_connections",
        sa.Column("warehouse_auth_json_encrypted", sa.Text(), nullable=True),
    )
    _add_column_if_missing(
        "users",
        sa.Column("rls_attributes_json", sa.JSON(), nullable=True),
    )

    if not _has_table("row_access_policies"):
        op.create_table(
            "row_access_policies",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("database_id", sa.Integer(), sa.ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False),
            sa.Column("table_name", sa.String(length=255), nullable=False),
            sa.Column("column_name", sa.String(length=255), nullable=False),
            sa.Column("attribute_key", sa.String(length=128), nullable=False),
            sa.Column("operator", sa.String(length=16), nullable=False, server_default="in"),
            sa.Column("bypass_roles_json", sa.JSON(), nullable=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_row_access_policies_tenant_id", "row_access_policies", ["tenant_id"])
        op.create_index("ix_row_access_policies_database_id", "row_access_policies", ["database_id"])
        op.create_index("ix_row_access_policies_table_name", "row_access_policies", ["table_name"])

    if not _has_table("column_access_policies"):
        op.create_table(
            "column_access_policies",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("database_id", sa.Integer(), sa.ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False),
            sa.Column("table_name", sa.String(length=255), nullable=False),
            sa.Column("column_name", sa.String(length=255), nullable=False),
            sa.Column("allowed_roles_json", sa.JSON(), nullable=True),
            sa.Column("action", sa.String(length=16), nullable=False, server_default="deny"),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_column_access_policies_tenant_id", "column_access_policies", ["tenant_id"])
        op.create_index("ix_column_access_policies_database_id", "column_access_policies", ["database_id"])
        op.create_index("ix_column_access_policies_table_name", "column_access_policies", ["table_name"])


def downgrade() -> None:
    if _has_table("column_access_policies"):
        op.drop_table("column_access_policies")
    if _has_table("row_access_policies"):
        op.drop_table("row_access_policies")
    _drop_column_if_present("users", "rls_attributes_json")
    _drop_column_if_present("database_connections", "warehouse_auth_json_encrypted")
    _drop_column_if_present("database_connections", "max_bytes_scanned")
