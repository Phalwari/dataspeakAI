"""Add BYOK LLM credentials and request usage tables.

Revision ID: 016_llm_byok_credentials
Revises: 015_feedback_evaluation
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa


revision = "016_llm_byok_credentials"
down_revision = "015_feedback_evaluation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())

    if "llm_credentials" not in existing:
        op.create_table(
            "llm_credentials",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("provider", sa.String(length=20), nullable=False),
            sa.Column("label", sa.String(length=100), nullable=False),
            sa.Column("encrypted_secret", sa.Text(), nullable=False),
            sa.Column("fingerprint", sa.String(length=64), nullable=False),
            sa.Column("suffix", sa.String(length=8), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
            sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("last_validated_at", sa.DateTime(), nullable=True),
            sa.Column("last_used_at", sa.DateTime(), nullable=True),
            sa.Column("cooldown_until", sa.DateTime(), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("user_id", "provider", "fingerprint", name="uq_llm_credential_user_provider_fingerprint"),
        )
        op.create_index("ix_llm_credentials_user_id", "llm_credentials", ["user_id"])
        op.create_index("ix_llm_credentials_provider", "llm_credentials", ["provider"])
        op.create_index("ix_llm_credentials_fingerprint", "llm_credentials", ["fingerprint"])
        op.create_index("ix_llm_credentials_user_provider_status", "llm_credentials", ["user_id", "provider", "status"])

    if "llm_request_usage" not in existing:
        op.create_table(
            "llm_request_usage",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("request_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("credential_id", sa.Integer(), sa.ForeignKey("llm_credentials.id", ondelete="SET NULL"), nullable=True),
            sa.Column("credential_label", sa.String(length=100), nullable=True),
            sa.Column("credential_suffix", sa.String(length=8), nullable=True),
            sa.Column("key_source", sa.String(length=20), nullable=False, server_default="system"),
            sa.Column("provider", sa.String(length=20), nullable=False),
            sa.Column("feature", sa.String(length=100), nullable=False, server_default="unknown"),
            sa.Column("requested_model", sa.String(length=150), nullable=True),
            sa.Column("actual_model", sa.String(length=150), nullable=True),
            sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="success"),
            sa.Column("http_status", sa.Integer(), nullable=True),
            sa.Column("error_code", sa.String(length=100), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("provider_request_id", sa.String(length=200), nullable=True),
            sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("cached_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("reasoning_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("estimated_cost_microusd", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("rate_limit", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_llm_request_usage_request_id", "llm_request_usage", ["request_id"])
        op.create_index("ix_llm_request_usage_user_id", "llm_request_usage", ["user_id"])
        op.create_index("ix_llm_request_usage_credential_id", "llm_request_usage", ["credential_id"])
        op.create_index("ix_llm_request_usage_provider", "llm_request_usage", ["provider"])
        op.create_index("ix_llm_request_usage_feature", "llm_request_usage", ["feature"])
        op.create_index("ix_llm_request_usage_created_at", "llm_request_usage", ["created_at"])
        op.create_index("ix_llm_usage_user_created", "llm_request_usage", ["user_id", "created_at"])
        op.create_index("ix_llm_usage_credential_created", "llm_request_usage", ["credential_id", "created_at"])
        op.create_index("ix_llm_usage_request_attempt", "llm_request_usage", ["request_id", "attempt_number"])


def downgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if "llm_request_usage" in existing:
        op.drop_table("llm_request_usage")
    if "llm_credentials" in existing:
        op.drop_table("llm_credentials")
