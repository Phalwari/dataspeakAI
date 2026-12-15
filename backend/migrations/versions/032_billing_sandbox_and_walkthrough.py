"""032_billing_sandbox_and_walkthrough: Additive billing sandbox & walkthrough columns.

- subscriptions: checkout_mode (nullable, default 'stripe')
- invoices: receipt_number (nullable, indexed)
- users: walkthrough_completed_at (nullable)
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "032_billing_sandbox_and_walkthrough"
down_revision: Union[str, None] = "031_ai_insights_decision_hub"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_RECEIPT_INDEX_NAME = "ix_invoices_receipt_number"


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
        "subscriptions",
        sa.Column("checkout_mode", sa.String(length=32), nullable=True, server_default="stripe"),
    )
    _add_column_if_missing(
        "invoices",
        sa.Column("receipt_number", sa.String(length=64), nullable=True),
    )

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "invoices" in set(inspector.get_table_names()):
        existing_indexes = {idx["name"] for idx in inspector.get_indexes("invoices")}
        if _RECEIPT_INDEX_NAME not in existing_indexes:
            op.create_index(_RECEIPT_INDEX_NAME, "invoices", ["receipt_number"], unique=False)

    _add_column_if_missing(
        "users",
        sa.Column("walkthrough_completed_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "invoices" in set(inspector.get_table_names()):
        existing_indexes = {idx["name"] for idx in inspector.get_indexes("invoices")}
        if _RECEIPT_INDEX_NAME in existing_indexes:
            op.drop_index(_RECEIPT_INDEX_NAME, table_name="invoices")

    _drop_column_if_present("users", "walkthrough_completed_at")
    _drop_column_if_present("invoices", "receipt_number")
    _drop_column_if_present("subscriptions", "checkout_mode")
