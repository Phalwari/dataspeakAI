"""029_widget_appearance: Full chatbot widget appearance settings.

- chatbot_configs.appearance_json: nullable JSON (schemas.WidgetAppearance). NULL keeps the
  legacy look, derived from theme_color, so existing widgets render unchanged.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "029_widget_appearance"
down_revision: Union[str, None] = "028_platform_roles_and_team"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "chatbot_configs" not in set(inspector.get_table_names()):
        return

    existing_cols = {col["name"] for col in inspector.get_columns("chatbot_configs")}
    if "appearance_json" not in existing_cols:
        op.add_column(
            "chatbot_configs",
            sa.Column("appearance_json", sa.JSON(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "chatbot_configs" not in set(inspector.get_table_names()):
        return

    existing_cols = {col["name"] for col in inspector.get_columns("chatbot_configs")}
    if "appearance_json" in existing_cols:
        with op.batch_alter_table("chatbot_configs") as batch_op:
            batch_op.drop_column("appearance_json")
