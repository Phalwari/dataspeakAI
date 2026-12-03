"""019_enterprise_identity_audit: Add OIDC SSO, SCIM provisioning, recovery tokens, and audit log extensions (NR-5.2-A)."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "019_enterprise_identity_audit"
down_revision: Union[str, None] = "018_schema_quality_monitoring"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "users" in existing_tables:
        user_cols = {c["name"] for c in inspector.get_columns("users")}
        if "scim_external_id" not in user_cols:
            with op.batch_alter_table("users") as batch_op:
                batch_op.add_column(sa.Column("scim_external_id", sa.String(255), nullable=True))
        user_indexes = {idx["name"] for idx in inspector.get_indexes("users")}
        if "ix_users_scim_external_id" not in user_indexes:
            op.create_index("ix_users_scim_external_id", "users", ["scim_external_id"])

    if "audit_logs" in existing_tables:
        audit_cols = {c["name"] for c in inspector.get_columns("audit_logs")}
        cols_to_add = []
        if "actor_email" not in audit_cols:
            cols_to_add.append(sa.Column("actor_email", sa.String(255), nullable=True))
        if "target_type" not in audit_cols:
            cols_to_add.append(sa.Column("target_type", sa.String(64), nullable=True))
        if "target_id" not in audit_cols:
            cols_to_add.append(sa.Column("target_id", sa.String(128), nullable=True))
        if cols_to_add:
            with op.batch_alter_table("audit_logs") as batch_op:
                for col in cols_to_add:
                    batch_op.add_column(col)

        audit_indexes = {idx["name"] for idx in inspector.get_indexes("audit_logs")}
        if "ix_audit_logs_target_type" not in audit_indexes:
            op.create_index("ix_audit_logs_target_type", "audit_logs", ["target_type"])
        if "idx_audit_tenant_ts" not in audit_indexes:
            op.create_index("idx_audit_tenant_ts", "audit_logs", ["tenant_id", "timestamp"])
        if "idx_audit_tenant_action" not in audit_indexes:
            op.create_index("idx_audit_tenant_action", "audit_logs", ["tenant_id", "action"])

    if "tenant_identity_providers" not in existing_tables:
        op.create_table(
            "tenant_identity_providers",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("name", sa.String(150), nullable=False),
            sa.Column("slug", sa.String(100), nullable=False, unique=True, index=True),
            sa.Column("provider_type", sa.String(30), nullable=False, server_default="oidc"),
            sa.Column("issuer_url", sa.String(500), nullable=False),
            sa.Column("client_id", sa.String(255), nullable=False),
            sa.Column("encrypted_client_secret", sa.Text(), nullable=True),
            sa.Column("authorization_endpoint", sa.String(500), nullable=True),
            sa.Column("token_endpoint", sa.String(500), nullable=True),
            sa.Column("jwks_uri", sa.String(500), nullable=True),
            sa.Column("jwks_static_json", sa.JSON(), nullable=True),
            sa.Column("scopes", sa.String(255), nullable=False, server_default="openid email profile"),
            sa.Column("allowed_domains", sa.JSON(), nullable=False),
            sa.Column("group_role_mapping", sa.JSON(), nullable=False),
            sa.Column("default_role", sa.String(50), nullable=False, server_default="Viewer"),
            sa.Column("enforce_sso", sa.Boolean(), nullable=False, server_default="0"),
            sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )

    if "external_identity_links" not in existing_tables:
        op.create_table(
            "external_identity_links",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("provider_id", sa.Integer(), sa.ForeignKey("tenant_identity_providers.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("issuer", sa.String(500), nullable=False),
            sa.Column("subject", sa.String(255), nullable=False),
            sa.Column("email", sa.String(255), nullable=True),
            sa.Column("last_login_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("provider_id", "issuer", "subject", name="uq_ext_identity_provider_iss_sub"),
        )
        op.create_index("idx_ext_identity_tenant_user", "external_identity_links", ["tenant_id", "user_id"])

    if "scim_tokens" not in existing_tables:
        op.create_table(
            "scim_tokens",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("name", sa.String(150), nullable=False),
            sa.Column("token_prefix", sa.String(32), nullable=False, index=True),
            sa.Column("token_hash", sa.String(128), nullable=False, unique=True, index=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default="1"),
            sa.Column("last_used_at", sa.DateTime(), nullable=True),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )

    if "tenant_recovery_tokens" not in existing_tables:
        op.create_table(
            "tenant_recovery_tokens",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("token_prefix", sa.String(32), nullable=False),
            sa.Column("token_hash", sa.String(128), nullable=False, unique=True, index=True),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("used_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "tenant_recovery_tokens" in existing_tables:
        op.drop_table("tenant_recovery_tokens")
    if "scim_tokens" in existing_tables:
        op.drop_table("scim_tokens")
    if "external_identity_links" in existing_tables:
        ext_indexes = {idx["name"] for idx in inspector.get_indexes("external_identity_links")}
        if "idx_ext_identity_tenant_user" in ext_indexes:
            op.drop_index("idx_ext_identity_tenant_user", table_name="external_identity_links")
        op.drop_table("external_identity_links")
    if "tenant_identity_providers" in existing_tables:
        op.drop_table("tenant_identity_providers")

    if "audit_logs" in existing_tables:
        audit_indexes = {idx["name"] for idx in inspector.get_indexes("audit_logs")}
        for idx_name in ("idx_audit_tenant_action", "idx_audit_tenant_ts", "ix_audit_logs_target_type"):
            if idx_name in audit_indexes:
                op.drop_index(idx_name, table_name="audit_logs")
        audit_cols = {c["name"] for c in inspector.get_columns("audit_logs")}
        cols_to_drop = [c for c in ("target_id", "target_type", "actor_email") if c in audit_cols]
        if cols_to_drop:
            with op.batch_alter_table("audit_logs") as batch_op:
                for col in cols_to_drop:
                    batch_op.drop_column(col)

    if "users" in existing_tables:
        user_indexes = {idx["name"] for idx in inspector.get_indexes("users")}
        if "ix_users_scim_external_id" in user_indexes:
            op.drop_index("ix_users_scim_external_id", table_name="users")
        user_cols = {c["name"] for c in inspector.get_columns("users")}
        if "scim_external_id" in user_cols:
            with op.batch_alter_table("users") as batch_op:
                batch_op.drop_column("scim_external_id")
