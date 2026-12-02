"""Add glossary_terms table for Business Glossary & Approved Metrics

Revision ID: 012_business_glossary
Revises: 011_user_avatar_and_phone
Create Date: 2026-12-02 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "012_business_glossary"
down_revision: Union[str, None] = "011_user_avatar_and_phone"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create glossary_terms table idempotently."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "glossary_terms" in inspector.get_table_names():
        return

    op.create_table(
        "glossary_terms",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("connection_id", sa.Integer(), sa.ForeignKey("database_connections.id", ondelete="SET NULL"), nullable=True),
        sa.Column("term", sa.String(length=150), nullable=False),
        sa.Column("definition", sa.Text(), nullable=False),
        sa.Column("synonyms", sa.JSON(), nullable=True),
        sa.Column("sql_expression", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_glossary_tenant_status", "glossary_terms", ["tenant_id", "status"])
    op.create_index("idx_glossary_tenant_term", "glossary_terms", ["tenant_id", "term"])


def downgrade() -> None:
    """Drop glossary_terms table if present."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "glossary_terms" not in inspector.get_table_names():
        return

    op.drop_index("idx_glossary_tenant_term", table_name="glossary_terms")
    op.drop_index("idx_glossary_tenant_status", table_name="glossary_terms")
    op.drop_table("glossary_terms")
