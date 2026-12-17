import bcrypt
import jwt
from datetime import datetime, timedelta
import os
import secrets
from typing import Any, List, Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session
import models

DEV_DEFAULT_SECRET_KEY = "dataspeakai-default-encryption-secret-key-32b"


def validate_secret_key(secret: str | None, env: str | None) -> str:
    """Validate SECRET_KEY, failing closed in production if missing, blank, or default."""
    normalized = (secret or "").strip()
    if (env or "").strip().lower() == "production":
        if not normalized or normalized == DEV_DEFAULT_SECRET_KEY:
            raise RuntimeError(
                "CRITICAL SECURITY CONFIGURATION ERROR: SECRET_KEY must be explicitly set to a strong non-default value when ENVIRONMENT=production."
            )
        return normalized
    if not normalized:
        return secrets.token_hex(32)
    return normalized


SECRET_KEY = validate_secret_key(os.getenv("SECRET_KEY"), os.getenv("ENVIRONMENT"))
ALGORITHM = os.getenv("ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 60 * 24))

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))

def get_password_hash(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')


def create_access_token(data: dict, expires_delta: timedelta | None = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


# ===========================================================================
# Centralized Tenant Role & Permission Matrix (Task NR-1.1-A-T02)
# ===========================================================================

# Capability Constants
CAP_ADMIN_WRITES = "admin:writes"        # Tenant settings, invite/remove members, update roles
CAP_SOURCE_GRANTS = "source:grants"      # Add/edit/delete DB connections, upload/delete docs
CAP_QUERY_EXECUTE = "query:execute"      # Run SQL queries, execute KPI recipes, preview data
CAP_KEY_MANAGEMENT = "key:management"    # Create/revoke/delete API keys and widget keys
CAP_CONV_SHARE = "conv:share"            # Grant/revoke chat conversation read access
CAP_RAG_READ = "rag:read"                # Read-only Knowledge Base search & RAG chat

# Canonical 2 Platform Actors + 5 Tenant Actors (HP2-5.1-A-T01 / T02)
CANONICAL_PLATFORM_ROLES = ("superadmin", "support")
CANONICAL_TENANT_ROLES = ("Admin", "Developer", "Business Owner", "Analyst", "Viewer")

PLATFORM_ROLE_DISPLAY_LABELS = {
    "superadmin": "Platform Superadmin",
    "support": "Platform Support",
}

TENANT_ROLE_DISPLAY_LABELS = {
    "Admin": "Tenant Admin",
    "Developer": "Developer",
    "Business Owner": "Business Owner",
    "Analyst": "Analyst",
    "Viewer": "Viewer",
}

LEGACY_ROLE_ALIASES = {
    "admin": "Admin",
    "owner": "Admin",
    "tenant admin": "Admin",
    "tenant_admin": "Admin",
    "developer": "Developer",
    "business owner": "Business Owner",
    "business_owner": "Business Owner",
    "analyst": "Analyst",
    "member": "Analyst",
    "business_analyst": "Analyst",
    "business analyst": "Analyst",
    "viewer": "Viewer",
    "team member": "Viewer",
    "team_member": "Viewer",
}


def normalize_tenant_role(role: Optional[str]) -> Optional[str]:
    """Map canonical or legacy tenant role strings to the 5 canonical tenant roles."""
    if role is None:
        return None
    cleaned = str(role).strip().lower()
    if not cleaned:
        return None
    return LEGACY_ROLE_ALIASES.get(cleaned)


def format_role_display_name(
    role: Optional[str],
    platform_role: Optional[str] = None,
) -> str:
    """Return the canonical UML/UI actor label for a platform or tenant role."""
    if platform_role:
        plat = str(platform_role).strip().lower()
        if plat in PLATFORM_ROLE_DISPLAY_LABELS:
            return PLATFORM_ROLE_DISPLAY_LABELS[plat]
    if role:
        cleaned = str(role).strip().lower()
        if cleaned in PLATFORM_ROLE_DISPLAY_LABELS:
            return PLATFORM_ROLE_DISPLAY_LABELS[cleaned]
        if cleaned in ("platform superadmin", "platform_superadmin"):
            return PLATFORM_ROLE_DISPLAY_LABELS["superadmin"]
        if cleaned in ("platform support", "platform_support"):
            return PLATFORM_ROLE_DISPLAY_LABELS["support"]
        canonical = normalize_tenant_role(role)
        if canonical and canonical in TENANT_ROLE_DISPLAY_LABELS:
            return TENANT_ROLE_DISPLAY_LABELS[canonical]
        return str(role).strip().capitalize()
    return "Viewer"


# Role Capabilities Mapping (strictly keyed by the 5 canonical tenant actors)
ROLE_CAPABILITIES = {
    "Admin": {
        CAP_ADMIN_WRITES,
        CAP_SOURCE_GRANTS,
        CAP_QUERY_EXECUTE,
        CAP_KEY_MANAGEMENT,
        CAP_CONV_SHARE,
        CAP_RAG_READ,
    },
    "Developer": {
        CAP_SOURCE_GRANTS,
        CAP_QUERY_EXECUTE,
        CAP_KEY_MANAGEMENT,
        CAP_RAG_READ,
    },
    "Business Owner": {
        CAP_QUERY_EXECUTE,
        CAP_CONV_SHARE,
        CAP_RAG_READ,
    },
    "Analyst": {
        CAP_QUERY_EXECUTE,
        CAP_RAG_READ,
    },
    "Viewer": {
        CAP_RAG_READ,
    },
}

def is_user_active(user) -> bool:
    """Check whether user account is active."""
    if user is None:
        return False
    val = getattr(user, "is_active", None)
    if val is None:
        return True
    return bool(val)


def get_platform_role(user: Any) -> Optional[str]:
    """Return 'superadmin', 'support', or None (with legacy is_platform_admin fallback)."""
    if user is None:
        return None
    role = getattr(user, "platform_role", None)
    if role in ("superadmin", "support"):
        return role
    if bool(getattr(user, "is_platform_admin", False)):
        return "superadmin"
    return None


def is_platform_staff(user: Any) -> bool:
    """Return True when the user is active platform staff ('superadmin' or 'support')."""
    if user is None or not is_user_active(user):
        return False
    return get_platform_role(user) in ("superadmin", "support")


def is_platform_superadmin(user: Any) -> bool:
    """Return True when the user is an active platform superadmin."""
    if user is None or not is_user_active(user):
        return False
    return get_platform_role(user) == "superadmin"

def _get_user_role(user) -> str:
    """Helper to extract and normalize user role case-insensitively."""
    if user is None:
        return ""
    role = getattr(user, "role", None)
    if not role:
        # Default in models.User is "Admin"
        role = "Admin"
    return str(role).strip().lower()

def can_manage_tenant(user) -> bool:
    """
    Check if user has tenant-level administrative write authority.
    Granted to: Platform Superadmin, Tenant Admin (or legacy Owner).
    """
    if not is_user_active(user):
        return False
    if getattr(user, "is_platform_admin", False):
        return True
    raw = _get_user_role(user)
    if raw == "superadmin":
        return True
    return normalize_tenant_role(raw) == "Admin"

def can_manage_sources(user) -> bool:
    """
    Check if user can add, edit, or delete database connections and documents.
    Granted to: Platform Superadmin, Tenant Admin, Developer.
    """
    if not is_user_active(user):
        return False
    if getattr(user, "is_platform_admin", False):
        return True
    return normalize_tenant_role(_get_user_role(user)) in ("Admin", "Developer")

def can_execute_queries(user) -> bool:
    """
    Check if user can execute queries, inspect schema, and run KPI recipes.
    Granted to: Platform Superadmin, Tenant Admin, Developer, Business Owner, Analyst (incl. legacy Member/business_analyst).
    """
    if not is_user_active(user):
        return False
    if getattr(user, "is_platform_admin", False):
        return True
    return normalize_tenant_role(_get_user_role(user)) in (
        "Admin",
        "Developer",
        "Business Owner",
        "Analyst",
    )


def can_read_rag(user) -> bool:
    """
    Check if user can run read-only Knowledge Base search and RAG/conversational chat.
    Granted to all active tenant roles including Viewer.
    """
    return has_capability(user, CAP_RAG_READ)

def can_manage_keys(user) -> bool:
    """
    Check if user can create, list, revoke, and delete API/widget keys.
    Granted to: Platform Superadmin, Tenant Admin, Developer.
    """
    if not is_user_active(user):
        return False
    if getattr(user, "is_platform_admin", False):
        return True
    return normalize_tenant_role(_get_user_role(user)) in ("Admin", "Developer")

def can_share_conversations(user) -> bool:
    """
    Check if user has capability to share conversations.
    Granted to: Platform Superadmin, Tenant Admin, Developer, Business Owner.
    """
    if not is_user_active(user):
        return False
    if getattr(user, "is_platform_admin", False):
        return True
    return normalize_tenant_role(_get_user_role(user)) in (
        "Admin",
        "Developer",
        "Business Owner",
    )

def has_capability(user, capability: str) -> bool:
    """
    Generic capability verification function.
    """
    if not is_user_active(user):
        return False
    if getattr(user, "is_platform_admin", False):
        return True
    canonical = normalize_tenant_role(_get_user_role(user))
    if not canonical:
        return False
    return capability in ROLE_CAPABILITIES.get(canonical, set())


def _is_db_admin_user(current_user: Any) -> bool:
    if current_user is None:
        return False
    if bool(getattr(current_user, "is_platform_admin", False)):
        return True
    raw = _get_user_role(current_user)
    if raw == "superadmin":
        return True
    return normalize_tenant_role(raw) == "Admin"


def get_accessible_databases(
    db: Session,
    current_user: Any,
    tenant_id: Optional[int] = None,
) -> List[models.DatabaseConnection]:
    """Return tenant DatabaseConnections accessible to current_user."""
    effective_tenant_id = tenant_id if tenant_id is not None else getattr(current_user, "tenant_id", None)
    if effective_tenant_id is None:
        return []

    base_q = db.query(models.DatabaseConnection).filter(
        models.DatabaseConnection.tenant_id == int(effective_tenant_id)
    )
    if _is_db_admin_user(current_user):
        return base_q.order_by(models.DatabaseConnection.id.asc()).all()

    user_id = getattr(current_user, "id", None)
    if user_id is None:
        return []

    return (
        base_q.join(
            models.UserDatabaseAccess,
            models.DatabaseConnection.id == models.UserDatabaseAccess.database_id,
        )
        .filter(models.UserDatabaseAccess.user_id == int(user_id))
        .order_by(models.DatabaseConnection.id.asc())
        .all()
    )


def get_visible_databases(
    db: Session,
    current_user: Any,
    tenant_id: Optional[int] = None,
) -> List[models.DatabaseConnection]:
    """Return tenant DatabaseConnections visible on /databases and /overview."""
    effective_tenant_id = tenant_id if tenant_id is not None else getattr(current_user, "tenant_id", None)
    if effective_tenant_id is None:
        return []

    base_q = db.query(models.DatabaseConnection).filter(
        models.DatabaseConnection.tenant_id == int(effective_tenant_id)
    )
    if can_manage_sources(current_user):
        return base_q.order_by(models.DatabaseConnection.id.asc()).all()

    user_id = getattr(current_user, "id", None)
    if user_id is None:
        return []

    return (
        base_q.join(
            models.UserDatabaseAccess,
            models.DatabaseConnection.id == models.UserDatabaseAccess.database_id,
        )
        .filter(models.UserDatabaseAccess.user_id == int(user_id))
        .order_by(models.DatabaseConnection.id.asc())
        .all()
    )


def resolve_accessible_database(
    db: Session,
    current_user: Any,
    database_id: int,
    tenant_id: Optional[int] = None,
) -> models.DatabaseConnection:
    """Resolve a tenant DatabaseConnection or raise 404/403 without disclosing schema details."""
    effective_tenant_id = tenant_id if tenant_id is not None else getattr(current_user, "tenant_id", None)
    conn = None
    if effective_tenant_id is not None:
        conn = (
            db.query(models.DatabaseConnection)
            .filter(
                models.DatabaseConnection.id == int(database_id),
                models.DatabaseConnection.tenant_id == int(effective_tenant_id),
            )
            .first()
        )
    if not conn:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database connection not found",
        )

    if _is_db_admin_user(current_user):
        return conn

    user_id = getattr(current_user, "id", None)
    grant = None
    if user_id is not None:
        grant = (
            db.query(models.UserDatabaseAccess)
            .filter(
                models.UserDatabaseAccess.user_id == int(user_id),
                models.UserDatabaseAccess.database_id == conn.id,
            )
            .first()
        )
    if not grant:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to the requested database",
        )
    return conn

