"""027_voice_sessions_and_escalations: Dual-channel voice support & escalations (FE-4).

- voice_configs: per-widget-key voice settings (web/twilio enablement, numbers, greeting, voice_name).
- voice_call_sessions: tenant-scoped call sessions (web/twilio, engine, masked caller, duration, summary).
- voice_call_turns: PII-masked turn transcripts, citations, tool calls, grounding status.
- support_escalations: human handoff tickets linked to voice/widget sessions.
- support_escalation_messages: DB-backed takeover chat messages for short-poll widget & dashboard inbox.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "027_voice_sessions_and_escalations"
down_revision: Union[str, None] = "026_pluggable_connectors_and_shopify"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "voice_configs" not in existing_tables:
        op.create_table(
            "voice_configs",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("widget_key_id", sa.Integer(), sa.ForeignKey("widget_keys.id", ondelete="CASCADE"), nullable=False, unique=True, index=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("web_voice_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("twilio_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("twilio_phone_number", sa.String(length=32), nullable=True, index=True),
            sa.Column("forwarding_phone_number", sa.String(length=32), nullable=True),
            sa.Column("greeting_text", sa.Text(), nullable=True),
            sa.Column("voice_name", sa.String(length=64), nullable=False, server_default="en-US-AriaNeural"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )

    if "voice_call_sessions" not in existing_tables:
        op.create_table(
            "voice_call_sessions",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("widget_key_id", sa.Integer(), sa.ForeignKey("widget_keys.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("channel", sa.String(length=16), nullable=False),
            sa.Column("provider_engine", sa.String(length=32), nullable=False),
            sa.Column("external_call_sid", sa.String(length=128), nullable=True, index=True),
            sa.Column("caller_identifier_masked", sa.String(length=128), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
            sa.Column("duration_seconds", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("summary_text", sa.Text(), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        )

    if "voice_call_turns" not in existing_tables:
        op.create_table(
            "voice_call_turns",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("session_id", sa.Integer(), sa.ForeignKey("voice_call_sessions.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("role", sa.String(length=16), nullable=False),
            sa.Column("transcript_masked", sa.Text(), nullable=False),
            sa.Column("citations_json", sa.JSON(), nullable=True),
            sa.Column("tool_calls_json", sa.JSON(), nullable=True),
            sa.Column("grounding_status", sa.String(length=32), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )

    if "support_escalations" not in existing_tables:
        op.create_table(
            "support_escalations",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("voice_session_id", sa.Integer(), sa.ForeignKey("voice_call_sessions.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("widget_session_id", sa.String(length=128), nullable=True, index=True),
            sa.Column("channel", sa.String(length=16), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="open"),
            sa.Column("summary_text", sa.Text(), nullable=False),
            sa.Column("assigned_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        )

    if "support_escalation_messages" not in existing_tables:
        op.create_table(
            "support_escalation_messages",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("escalation_id", sa.Integer(), sa.ForeignKey("support_escalations.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("sender_role", sa.String(length=16), nullable=False),
            sa.Column("sender_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("content_masked", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "support_escalation_messages" in existing_tables:
        op.drop_table("support_escalation_messages")

    if "support_escalations" in existing_tables:
        op.drop_table("support_escalations")

    if "voice_call_turns" in existing_tables:
        op.drop_table("voice_call_turns")

    if "voice_call_sessions" in existing_tables:
        op.drop_table("voice_call_sessions")

    if "voice_configs" in existing_tables:
        op.drop_table("voice_configs")
