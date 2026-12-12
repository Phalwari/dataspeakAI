"""030_widget_key_appearance: A widget key can have its own look.

- widget_keys.appearance_json: nullable JSON (schemas.WidgetAppearance). NULL = the widget
  follows the organization's chatbot_configs look, so existing widgets render unchanged.
- widget_keys.widget_title / greeting_message: the widget's own header title and greeting,
  used only while appearance_json is set.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "030_widget_key_appearance"
down_revision: Union[str, None] = "029_widget_appearance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = (
    ("appearance_json", sa.JSON()),
    ("widget_title", sa.String(length=80)),
    ("greeting_message", sa.Text()),
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "widget_keys" not in set(inspector.get_table_names()):
        return

    existing_cols = {col["name"] for col in inspector.get_columns("widget_keys")}
    for name, col_type in _COLUMNS:
        if name not in existing_cols:
            op.add_column("widget_keys", sa.Column(name, col_type, nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "widget_keys" not in set(inspector.get_table_names()):
        return

    existing_cols = {col["name"] for col in inspector.get_columns("widget_keys")}
    to_drop = [name for name, _ in _COLUMNS if name in existing_cols]
    if to_drop:
        with op.batch_alter_table("widget_keys") as batch_op:
            for name in to_drop:
                batch_op.drop_column(name)
