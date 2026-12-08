"""023_tenant_llm_byok_and_privacy: Add strict_privacy_mode/byok_fallback_to_system and tenant_llm_providers."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "023_tenant_llm_byok_and_privacy"
down_revision: Union[str, None] = "022_structured_conversation_context"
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

    if "tenant_settings" in existing_tables:
        _add_missing_columns(
            inspector,
            "tenant_settings",
            [
                sa.Column("strict_privacy_mode", sa.Boolean(), nullable=False, server_default=sa.false()),
                sa.Column("byok_fallback_to_system", sa.Boolean(), nullable=False, server_default=sa.false()),
            ],
        )

    if "tenant_llm_providers" not in existing_tables:
        op.create_table(
            "tenant_llm_providers",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.Integer(),
                sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("provider", sa.String(length=50), nullable=False),
            sa.Column("label", sa.String(length=100), nullable=True),
            sa.Column("api_key_encrypted", sa.Text(), nullable=False),
            sa.Column("base_url", sa.String(length=500), nullable=True),
            sa.Column("model", sa.String(length=150), nullable=True),
            sa.Column("priority", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_tenant_llm_providers_tenant_id", "tenant_llm_providers", ["tenant_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "tenant_llm_providers" in existing_tables:
        op.drop_index("ix_tenant_llm_providers_tenant_id", table_name="tenant_llm_providers")
        op.drop_table("tenant_llm_providers")

    if "tenant_settings" in existing_tables:
        existing = {c["name"] for c in inspector.get_columns("tenant_settings")}
        to_drop = [col for col in ("byok_fallback_to_system", "strict_privacy_mode") if col in existing]
        if to_drop:
            with op.batch_alter_table("tenant_settings") as batch_op:
                for col_name in to_drop:
                    batch_op.drop_column(col_name)
