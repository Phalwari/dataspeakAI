"""022_structured_conversation_context: Add context_state and context_version to conversations (NR-4.1-C)."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "022_structured_conversation_context"
down_revision: Union[str, None] = "021_billing_subscriptions_budgets"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _add_missing_columns(inspector, table_name: str, columns: list[sa.Column]) -> None:
    existing = {c["name"] for c in inspector.get_columns(table_name)}
    to_add = [col for col in columns if col.name not in existing]
    if to_add:
        with op.batch_alter_table(table_name) as batch_op:
            for col in to_add:
                batch_op.add_column(col)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "conversations" in existing_tables:
        _add_missing_columns(
            inspector,
            "conversations",
            [
                sa.Column("context_state", sa.JSON(), nullable=True),
                sa.Column("context_version", sa.Integer(), nullable=False, server_default="0"),
            ],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "conversations" in existing_tables:
        existing = {c["name"] for c in inspector.get_columns("conversations")}
        to_drop = [col for col in ("context_version", "context_state") if col in existing]
        if to_drop:
            with op.batch_alter_table("conversations") as batch_op:
                for col_name in to_drop:
                    batch_op.drop_column(col_name)
