import os
import sys

# Ensure backend directory is in sys.path
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import models
from database import SessionLocal, engine, Base
from auth import get_password_hash

DEFAULT_ADMIN_EMAIL = os.getenv("DEFAULT_ADMIN_EMAIL", "admin@dataspeak.ai")
DEFAULT_ADMIN_PASSWORD = os.getenv("DEFAULT_ADMIN_PASSWORD", "AdminPassword123!")
DEFAULT_ADMIN_NAME = os.getenv("DEFAULT_ADMIN_NAME", "Super Admin")
DEFAULT_SUPPORT_EMAIL = os.getenv("DEFAULT_SUPPORT_EMAIL", "support@dataspeak.ai")
DEFAULT_SUPPORT_PASSWORD = os.getenv("DEFAULT_SUPPORT_PASSWORD", "SupportPassword123!")
DEFAULT_SUPPORT_NAME = os.getenv("DEFAULT_SUPPORT_NAME", "Platform Support")
DEFAULT_ORG_NAME = os.getenv("DEFAULT_ORG_NAME", "DataSpeak Enterprise")


def _seed_platform_staff_user(
    db,
    *,
    email: str,
    full_name: str,
    default_password: str,
    role_label: str,
    platform_role: str,
    is_platform_admin: bool,
    legacy_tenant_id: int | None,
):
    """Create or verify a platform staff user without overwriting existing passwords."""
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        user = models.User(
            email=email,
            full_name=full_name,
            hashed_password=get_password_hash(default_password),
            role=role_label,
            platform_role=platform_role,
            is_platform_admin=is_platform_admin,
            is_active=True,
            is_verified=True,
            tenant_id=None,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        print(f"[SEED] Successfully created Platform Staff User:")
        print(f"       Email:         {email}")
        print(f"       Platform Role: {platform_role} (is_platform_admin={is_platform_admin}, Verified=True)")
        return user

    user.platform_role = platform_role
    user.is_platform_admin = is_platform_admin
    user.role = role_label
    user.is_active = True
    user.is_verified = True
    if legacy_tenant_id is not None and user.tenant_id == legacy_tenant_id:
        user.tenant_id = None
        db.query(models.Membership).filter(
            models.Membership.user_id == user.id,
            models.Membership.tenant_id == legacy_tenant_id,
        ).delete(synchronize_session=False)
    db.commit()
    db.refresh(user)
    print(f"[SEED] Platform Staff User '{email}' already exists. Authority verified & active (existing password preserved).")
    return user


def seed_superadmin():
    # Strict production gate: development seeding is strictly forbidden in production
    if os.getenv("ENVIRONMENT", "development").lower() == "production":
        raise RuntimeError("Development seeding is strictly disabled when ENVIRONMENT=production.")

    # Only run DDL if explicitly in non-production development mode
    if os.getenv("ENABLE_DEV_STARTUP_DDL", "true").lower() == "true":
        Base.metadata.create_all(bind=engine)
        try:
            from services.db_migration import run_schema_migrations
            run_schema_migrations(engine)
        except Exception as err:
            print(f"[MIGRATION] Note during seed: {err}")
    db = SessionLocal()
    try:
        legacy_tenant = (
            db.query(models.Tenant)
            .filter(models.Tenant.name == DEFAULT_ORG_NAME)
            .first()
        )
        legacy_tenant_id = legacy_tenant.id if legacy_tenant else None

        # 1. Seed/verify platform superadmin and platform support staff (tenant_id=None)
        admin_user = _seed_platform_staff_user(
            db,
            email=DEFAULT_ADMIN_EMAIL,
            full_name=DEFAULT_ADMIN_NAME,
            default_password=DEFAULT_ADMIN_PASSWORD,
            role_label="Platform Superadmin",
            platform_role="superadmin",
            is_platform_admin=True,
            legacy_tenant_id=legacy_tenant_id,
        )
        _seed_platform_staff_user(
            db,
            email=DEFAULT_SUPPORT_EMAIL,
            full_name=DEFAULT_SUPPORT_NAME,
            default_password=DEFAULT_SUPPORT_PASSWORD,
            role_label="Platform Support",
            platform_role="support",
            is_platform_admin=False,
            legacy_tenant_id=legacy_tenant_id,
        )

        # 2. Delete legacy "DataSpeak Enterprise" tenant only when completely unused
        if legacy_tenant is not None:
            remaining_users = (
                db.query(models.User)
                .filter(models.User.tenant_id == legacy_tenant.id)
                .count()
            )
            remaining_dbs = (
                db.query(models.DatabaseConnection)
                .filter(models.DatabaseConnection.tenant_id == legacy_tenant.id)
                .count()
            )
            remaining_docs = (
                db.query(models.Document)
                .filter(models.Document.tenant_id == legacy_tenant.id)
                .count()
            )
            if remaining_users == 0 and remaining_dbs == 0 and remaining_docs == 0:
                db.query(models.ChatbotConfig).filter(
                    models.ChatbotConfig.tenant_id == legacy_tenant.id
                ).delete(synchronize_session=False)
                db.query(models.TenantSettings).filter(
                    models.TenantSettings.tenant_id == legacy_tenant.id
                ).delete(synchronize_session=False)
                db.query(models.Membership).filter(
                    models.Membership.tenant_id == legacy_tenant.id
                ).delete(synchronize_session=False)
                db.delete(legacy_tenant)
                db.commit()
                print(f"[SEED] Removed unused legacy tenant '{DEFAULT_ORG_NAME}' (ID: {legacy_tenant_id}).")

        # 3. Ensure all 5 canonical Tenant RBAC Roles & Permissions exist (HP2-5.1-A-T01)
        standard_roles = [
            ("Admin", "Full enterprise administrative control across all resources and configurations.", [
                ("manage", "all"), ("read", "all"), ("write", "all"), ("delete", "all")
            ]),
            ("Developer", "Database connections, SQL querying, schema introspection, and API key management.", [
                ("read", "databases"), ("write", "databases"), ("execute", "queries"),
                ("read", "documents"), ("write", "documents"), ("manage", "api_keys")
            ]),
            ("Business Owner", "Business dashboards, executive analytics, and AI insights management.", [
                ("read", "analytics"), ("read", "insights"), ("read", "dashboards"), ("write", "dashboards"),
                ("execute", "queries"), ("read", "reports")
            ]),
            ("Analyst", "SQL/CSV analytics, insight exploration, and read-only knowledge base access.", [
                ("read", "analytics"), ("read", "insights"), ("read", "dashboards"),
                ("execute", "queries"), ("read", "documents")
            ]),
            ("Viewer", "Read-only access to published dashboards and performance insights.", [
                ("read", "dashboards"), ("read", "insights"), ("read", "analytics")
            ]),
        ]

        for role_name, description, permissions in standard_roles:
            role = db.query(models.Role).filter(models.Role.name == role_name).first()
            if not role:
                role = models.Role(name=role_name, description=description)
                db.add(role)
                db.flush()
                for action, resource in permissions:
                    perm = models.Permission(role_id=role.id, action=action, resource=resource)
                    db.add(perm)
                db.commit()

        db.refresh(admin_user)
        db.expunge_all()
        return admin_user
    finally:
        db.close()

if __name__ == "__main__":
    seed_superadmin()
