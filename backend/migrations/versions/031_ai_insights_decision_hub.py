"""031_ai_insights_decision_hub: Additive Decision Hub columns on insights & recommendations.

- generated_insights: batch_id (indexed), chart_json, sources_json, evidence_json,
  generation_mode, llm_provider, helpful_vote.
- recommendations: action_payload_json, executed_resource_type, executed_resource_id,
  executed_resource_url, executed_at.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "031_ai_insights_decision_hub"
down_revision: Union[str, None] = "030_widget_key_appearance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INSIGHT_COLUMNS = (
    ("batch_id", sa.String(length=64)),
    ("chart_json", sa.JSON()),
    ("sources_json", sa.JSON()),
    ("evidence_json", sa.JSON()),
    ("generation_mode", sa.String(length=32)),
    ("llm_provider", sa.String(length=64)),
    ("helpful_vote", sa.Integer()),
)

_RECOMMENDATION_COLUMNS = (
    ("action_payload_json", sa.JSON()),
    ("executed_resource_type", sa.String(length=50)),
    ("executed_resource_id", sa.Integer()),
    ("executed_resource_url", sa.String(length=255)),
    ("executed_at", sa.DateTime()),
)

_BATCH_INDEX_NAME = "ix_generated_insights_batch_id"


def _add_columns_if_missing(table_name: str, columns: tuple[tuple[str, sa.types.TypeEngine], ...]) -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table_name not in set(inspector.get_table_names()):
        return

    existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
    for name, col_type in columns:
        if name not in existing_cols:
            op.add_column(table_name, sa.Column(name, col_type, nullable=True))


def _drop_columns_if_present(table_name: str, columns: tuple[tuple[str, sa.types.TypeEngine], ...]) -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table_name not in set(inspector.get_table_names()):
        return

    existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
    to_drop = [name for name, _ in columns if name in existing_cols]
    if to_drop:
        with op.batch_alter_table(table_name) as batch_op:
            for name in to_drop:
                batch_op.drop_column(name)


def upgrade() -> None:
    _add_columns_if_missing("generated_insights", _INSIGHT_COLUMNS)

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "generated_insights" in set(inspector.get_table_names()):
        existing_indexes = {idx["name"] for idx in inspector.get_indexes("generated_insights")}
        if _BATCH_INDEX_NAME not in existing_indexes:
            op.create_index(_BATCH_INDEX_NAME, "generated_insights", ["batch_id"], unique=False)

    _add_columns_if_missing("recommendations", _RECOMMENDATION_COLUMNS)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "generated_insights" in set(inspector.get_table_names()):
        existing_indexes = {idx["name"] for idx in inspector.get_indexes("generated_insights")}
        if _BATCH_INDEX_NAME in existing_indexes:
            op.drop_index(_BATCH_INDEX_NAME, table_name="generated_insights")

    _drop_columns_if_present("generated_insights", _INSIGHT_COLUMNS)
    _drop_columns_if_present("recommendations", _RECOMMENDATION_COLUMNS)
