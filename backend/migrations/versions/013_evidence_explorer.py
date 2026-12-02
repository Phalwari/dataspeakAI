"""Add grounding_data column to messages table for Evidence Explorer (NR-4.1-B)

Revision ID: 013_evidence_explorer
Revises: 012_business_glossary
Create Date: 2026-12-02 13:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "013_evidence_explorer"
down_revision: Union[str, None] = "012_business_glossary"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add grounding_data JSON column to messages idempotently."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = [c["name"] for c in inspector.get_columns("messages")]
    if "grounding_data" not in columns:
        op.add_column("messages", sa.Column("grounding_data", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Remove grounding_data column from messages."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = [c["name"] for c in inspector.get_columns("messages")]
    if "grounding_data" in columns:
        op.drop_column("messages", "grounding_data")
