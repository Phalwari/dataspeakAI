from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
import jwt
from jwt.exceptions import InvalidTokenError
from database import get_db
import models
import auth

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/auth/login")

TENANT_SUSPENDED_DETAIL = {
    "code": "TENANT_SUSPENDED",
    "detail": "Organization account is suspended. Contact platform support.",
}

PLATFORM_STAFF_NO_WORKSPACE_DETAIL = {
    "code": "PLATFORM_STAFF_NO_WORKSPACE",
    "detail": "Platform staff accounts do not own a customer workspace.",
}

_PLATFORM_STAFF_ALLOWED_PREFIXES = ("/api/auth/", "/api/admin/", "/api/system/")


def is_tenant_suspended(db: Session, tenant_id: Optional[int]) -> bool:
    """Return True when the tenant exists and is marked suspended (FE-0.1-A-T02)."""
    if tenant_id is None:
        return False
    status_value = (
        db.query(models.Tenant.status)
        .filter(models.Tenant.id == tenant_id)
        .scalar()
    )
    return status_value == "suspended"


def assert_tenant_active(db: Session, tenant_id: Optional[int]) -> None:
    """
    Hard kill-switch for suspended tenants (FE-0.1-A-T02).

    Raises ``403`` with ``{"code": "TENANT_SUSPENDED"}`` when the tenant is
    suspended. A missing tenant id (e.g. a platform operator without a tenant)
    is not blocked here; callers decide platform-admin bypass explicitly.
    """
    if is_tenant_suspended(db, tenant_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=dict(TENANT_SUSPENDED_DETAIL),
        )


def assert_query_quota_available(db: Session, tenant_id: Optional[int]) -> None:
    """
    Enforce a platform-operator ``monthly_query_limit`` override (FE-1 follow-up).

    Raises ``429`` with ``{"code": "QUERY_QUOTA_EXCEEDED"}`` and ``Retry-After``
    (seconds until the next UTC month) when the tenant has reached the limit.
    Tenants without an override are unaffected.
    """
    if tenant_id is None:
        return
    from services.usage_ledger_service import QuotaExceededError, enforce_query_override

    try:
        enforce_query_override(db, int(tenant_id))
    except QuotaExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "QUERY_QUOTA_EXCEEDED", "message": exc.detail, "limit": exc.limit, "used": exc.used},
            headers={"Retry-After": str(exc.retry_after)},
        )


def assert_database_capacity(db: Session, tenant_id: Optional[int]) -> None:
    """Enforce a platform-operator ``max_databases`` override with ``403 {"code": "DATABASE_LIMIT_EXCEEDED"}``."""
    if tenant_id is None:
        return
    from services.usage_ledger_service import DatabaseLimitExceededError, enforce_database_override

    try:
        enforce_database_override(db, int(tenant_id))
    except DatabaseLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "DATABASE_LIMIT_EXCEEDED", "message": exc.detail, "limit": exc.limit, "used": exc.used},
        )


def get_current_user(
    request: Request = None,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise credentials_exception
    except InvalidTokenError:
        raise credentials_exception
    
    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None:
        raise credentials_exception

    # Check whether user account is active (Task NR-1.1-A-T05)
    if not getattr(user, "is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive or disabled"
        )

    # Check token version for revocable sessions (Task NR-1.1-A-T05)
    token_version = payload.get("tv")
    user_token_version = getattr(user, "token_version", 1)
    if token_version is not None and token_version != user_token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # FE-0.1-A-T02: Suspended tenant kill-switch. Platform staff are never
    # locked out so they can manage and inspect tenants via /api/admin/*.
    if not auth.is_platform_staff(user):
        assert_tenant_active(db, getattr(user, "tenant_id", None))

    # Pure platform staff (tenant_id is None) cannot access customer workspace routes.
    if (
        request is not None
        and auth.is_platform_staff(user)
        and getattr(user, "tenant_id", None) is None
    ):
        path = request.url.path
        if path.startswith("/api/") and not path.startswith(_PLATFORM_STAFF_ALLOWED_PREFIXES):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=dict(PLATFORM_STAFF_NO_WORKSPACE_DETAIL),
            )

    return user


def require_platform_staff(current_user: models.User = Depends(get_current_user)) -> models.User:
    """Enforce active platform staff authority ('superadmin' or 'support')."""
    if not auth.is_platform_staff(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator access required",
        )
    return current_user


def require_platform_superadmin(current_user: models.User = Depends(get_current_user)) -> models.User:
    """Enforce active platform superadmin authority."""
    if not auth.is_platform_superadmin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator access required",
        )
    return current_user


def require_customer_tenant(current_user: models.User = Depends(get_current_user)) -> int:
    """Enforce that the caller belongs to a customer workspace tenant."""
    tenant_id = getattr(current_user, "tenant_id", None)
    if tenant_id is None:
        if auth.is_platform_staff(current_user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=dict(PLATFORM_STAFF_NO_WORKSPACE_DETAIL),
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer workspace membership required",
        )
    return int(tenant_id)


def get_current_admin_user(current_user: models.User = Depends(get_current_user)):
    return require_platform_superadmin(current_user)


# ===========================================================================
# Reusable RBAC Permission Dependencies (Task NR-1.1-A-T02)
# ===========================================================================

def require_tenant_admin(current_user: models.User = Depends(get_current_user)) -> models.User:
    """
    Dependency that enforces tenant-level administrative write privileges.
    Allows: Platform Superadmin, Tenant Admin.
    """
    if getattr(current_user, "tenant_id", None) is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=dict(PLATFORM_STAFF_NO_WORKSPACE_DETAIL),
        )
    if not auth.can_manage_tenant(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant administrator privileges required"
        )
    return current_user

def require_source_manager(current_user: models.User = Depends(get_current_user)) -> models.User:
    """
    Dependency that enforces data source management privileges (databases, documents).
    Allows: Platform Superadmin, Tenant Admin, Developer.
    """
    if getattr(current_user, "tenant_id", None) is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=dict(PLATFORM_STAFF_NO_WORKSPACE_DETAIL),
        )
    if not auth.can_manage_sources(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to manage data sources"
        )
    return current_user

def require_query_executor(current_user: models.User = Depends(get_current_user)) -> models.User:
    """
    Dependency that enforces query execution privileges.
    Allows: Platform Superadmin, Tenant Admin, Developer, Business Owner.
    """
    if getattr(current_user, "tenant_id", None) is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=dict(PLATFORM_STAFF_NO_WORKSPACE_DETAIL),
        )
    if not auth.can_execute_queries(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to execute queries"
        )
    return current_user


def require_rag_reader(current_user: models.User = Depends(get_current_user)) -> models.User:
    """
    Dependency that enforces read-only Knowledge Base search and RAG chat privileges.
    Allows all active tenant roles including Viewer.
    """
    if getattr(current_user, "tenant_id", None) is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=dict(PLATFORM_STAFF_NO_WORKSPACE_DETAIL),
        )
    if not auth.can_read_rag(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to access Knowledge Base"
        )
    return current_user

def require_key_manager(current_user: models.User = Depends(get_current_user)) -> models.User:
    """
    Dependency that enforces API key and widget key management privileges.
    Allows: Platform Superadmin, Tenant Admin, Developer.
    """
    if getattr(current_user, "tenant_id", None) is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=dict(PLATFORM_STAFF_NO_WORKSPACE_DETAIL),
        )
    if not auth.can_manage_keys(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to manage API keys"
        )
    return current_user


from fastapi.security import APIKeyHeader
from sqlalchemy import or_

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

def get_authenticated_api_key(
    raw_api_key: str = Depends(api_key_header),
    db: Session = Depends(get_db)
) -> models.ApiKey:
    """Authenticates external API requests using hashed API keys with plaintext fallback."""
    import hashlib
    if not raw_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header"
        )
    key_hash = hashlib.sha256(raw_api_key.encode("utf-8")).hexdigest()
    api_key = db.query(models.ApiKey).filter(
        or_(models.ApiKey.hashed_key == key_hash, models.ApiKey.key == raw_api_key),
        models.ApiKey.status == "active"
    ).first()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked API key"
        )
    # FE-0.1-A-T02: Suspended tenant API keys are rejected before usage is recorded.
    assert_tenant_active(db, api_key.tenant_id)
    api_key.total_requests = (api_key.total_requests or 0) + 1
    api_key.last_used_at = models.utc_now()
    db.commit()
    return api_key


from auth import get_accessible_databases, resolve_accessible_database

__all__ = [
    "oauth2_scheme",
    "TENANT_SUSPENDED_DETAIL",
    "PLATFORM_STAFF_NO_WORKSPACE_DETAIL",
    "is_tenant_suspended",
    "assert_tenant_active",
    "get_current_user",
    "require_platform_staff",
    "require_platform_superadmin",
    "require_customer_tenant",
    "get_current_admin_user",
    "require_tenant_admin",
    "require_source_manager",
    "require_query_executor",
    "require_key_manager",
    "api_key_header",
    "get_authenticated_api_key",
    "get_accessible_databases",
    "resolve_accessible_database",
]



