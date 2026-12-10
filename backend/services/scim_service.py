"""SCIM 2.0 provisioning, bearer token management, user deprovisioning & ownership transfer (NR-5.2-A)."""

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

import auth
import models
import schemas
from services import audit_service

ALLOWED_SSO_ROLES = {"Admin", "Developer", "Business Owner", "Analyst", "Viewer"}
ROLE_PRIORITY = {
    "Admin": 5,
    "Developer": 4,
    "Business Owner": 3,
    "Analyst": 2,
    "Viewer": 1,
}
SCIM_USER_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:User"
SCIM_GROUP_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:Group"
SCIM_LIST_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:ListResponse"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def create_scim_token(
    db: Session,
    tenant_id: int,
    created_by_user_id: Optional[int],
    name: str,
    expires_in_days: Optional[int] = None,
    *,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> Tuple[models.ScimToken, str]:
    raw_token = f"scim_{secrets.token_urlsafe(32)}"
    token_prefix = raw_token[:12]
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    expires_at = _utc_now() + timedelta(days=expires_in_days) if expires_in_days else None

    record = models.ScimToken(
        tenant_id=tenant_id,
        created_by_user_id=created_by_user_id,
        name=name.strip(),
        token_prefix=token_prefix,
        token_hash=token_hash,
        is_active=True,
        expires_at=expires_at,
    )
    db.add(record)
    db.flush()

    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=created_by_user_id,
        actor_email=actor_email,
        action="scim.token_created",
        target_type="scim_token",
        target_id=str(record.id),
        ip_address=ip_address,
        details={"name": record.name, "token_prefix": token_prefix},
        commit=False,
    )
    db.commit()
    db.refresh(record)
    return record, raw_token


def list_scim_tokens(db: Session, tenant_id: int) -> List[models.ScimToken]:
    return (
        db.query(models.ScimToken)
        .filter(
            models.ScimToken.tenant_id == tenant_id,
            models.ScimToken.is_active == True,  # noqa: E712
        )
        .order_by(models.ScimToken.created_at.desc(), models.ScimToken.id.desc())
        .all()
    )


def revoke_scim_token(
    db: Session,
    tenant_id: int,
    token_id: int,
    *,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> None:
    token_row = (
        db.query(models.ScimToken)
        .filter(
            models.ScimToken.id == token_id,
            models.ScimToken.tenant_id == tenant_id,
        )
        .first()
    )
    if not token_row:
        raise HTTPException(status_code=404, detail="SCIM token not found")

    token_row.is_active = False
    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="scim.token_revoked",
        target_type="scim_token",
        target_id=str(token_row.id),
        ip_address=ip_address,
        details={"name": token_row.name, "token_prefix": token_row.token_prefix},
        commit=False,
    )
    db.commit()


def authenticate_scim_bearer(db: Session, authorization: Optional[str]) -> models.ScimToken:
    """Authenticate SCIM 2.0 bearer token; tenant_id is derived strictly from the token row."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing SCIM bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    raw_token = authorization.split(" ", 1)[1].strip()
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid SCIM bearer token")

    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    token_row = (
        db.query(models.ScimToken)
        .filter(
            models.ScimToken.token_hash == token_hash,
            models.ScimToken.is_active == True,  # noqa: E712
        )
        .first()
    )
    if not token_row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or revoked SCIM token")

    if token_row.expires_at is not None and _as_utc(token_row.expires_at) <= _utc_now():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="SCIM token has expired")

    token_row.last_used_at = _utc_now()
    db.flush()
    return token_row


def deprovision_or_deactivate_user(
    db: Session,
    user: models.User,
    *,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
    reason: str = "deprovisioned",
    commit: bool = True,
) -> models.User:
    """
    Shared deprovisioning/deactivation workflow (NR-5.2-A):
    1. Marks user inactive and bumps token_version to revoke active JWTs immediately.
    2. Deletes UserDatabaseAccess grants.
    3. Pauses owned AnalysisSchedule rows with pause reason.
    4. Pauses active AlertRule rows created by the user.
    5. Writes a sanitized AuditLog entry.
    """
    user.is_active = False
    user.token_version = getattr(user, "token_version", 1) + 1

    revoked_db_access_count = (
        db.query(models.UserDatabaseAccess)
        .filter(models.UserDatabaseAccess.user_id == user.id)
        .delete(synchronize_session=False)
    )

    schedules = (
        db.query(models.AnalysisSchedule)
        .filter(models.AnalysisSchedule.owner_id == user.id)
        .all()
    )
    paused_schedules = 0
    for sched in schedules:
        sched.is_paused = True
        sched.pause_reason = "Owner deactivated; transfer ownership to resume"
        paused_schedules += 1

    alert_rules = (
        db.query(models.AlertRule)
        .filter(
            models.AlertRule.created_by_user_id == user.id,
            models.AlertRule.status == "active",
        )
        .all()
    )
    paused_alerts = 0
    for rule in alert_rules:
        rule.status = "paused"
        paused_alerts += 1

    audit_service.record_audit_event(
        db=db,
        tenant_id=user.tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="user.deprovisioned",
        target_type="user",
        target_id=str(user.id),
        ip_address=ip_address,
        details={
            "target_email": user.email,
            "reason": reason,
            "token_version": user.token_version,
            "revoked_db_access_count": int(revoked_db_access_count or 0),
            "paused_schedules": paused_schedules,
            "paused_alert_rules": paused_alerts,
        },
        commit=False,
    )

    if commit:
        db.commit()
        db.refresh(user)
    else:
        db.flush()
    return user


def _get_tenant_group_role_map(db: Session, tenant_id: int) -> Dict[str, str]:
    providers = (
        db.query(models.TenantIdentityProvider)
        .filter(models.TenantIdentityProvider.tenant_id == tenant_id)
        .order_by(models.TenantIdentityProvider.is_enabled.desc(), models.TenantIdentityProvider.id.asc())
        .all()
    )
    merged: Dict[str, str] = {}
    for p in providers:
        for grp, role_name in (p.group_role_mapping or {}).items():
            if role_name in ALLOWED_SSO_ROLES and grp not in merged:
                merged[str(grp)] = role_name
    return merged


def _resolve_scim_role(
    db: Session,
    tenant_id: int,
    groups: Optional[List[Dict[str, Any]]] = None,
    roles: Optional[List[Any]] = None,
    *,
    default_role: Optional[str] = "Viewer",
) -> Optional[str]:
    group_map = _get_tenant_group_role_map(db, tenant_id)
    candidates: List[str] = []

    for g in (groups or []):
        if isinstance(g, dict):
            name = g.get("display") or g.get("displayName") or g.get("value")
        else:
            name = str(g)
        if name and str(name) in group_map:
            candidates.append(group_map[str(name)])

    for r in (roles or []):
        if isinstance(r, dict):
            val = r.get("value") or r.get("display")
        else:
            val = str(r)
        if val in ALLOWED_SSO_ROLES:
            candidates.append(str(val))
        elif val and str(val) in group_map:
            candidates.append(group_map[str(val)])

    if candidates:
        candidates.sort(key=lambda r: ROLE_PRIORITY.get(r, 0), reverse=True)
        return candidates[0]
    return default_role


def _sync_user_role(db: Session, user: models.User, role_name: str) -> None:
    if role_name not in ALLOWED_SSO_ROLES:
        return
    user.role = role_name
    user.is_platform_admin = False
    user.platform_role = None
    matched_role = db.query(models.Role).filter(models.Role.name == role_name).first()
    membership = (
        db.query(models.Membership)
        .filter(models.Membership.user_id == user.id, models.Membership.tenant_id == user.tenant_id)
        .first()
    )
    if membership and matched_role:
        membership.role_id = matched_role.id


def user_to_scim_resource(user: models.User) -> Dict[str, Any]:
    return {
        "schemas": [SCIM_USER_SCHEMA],
        "id": str(user.id),
        "externalId": user.scim_external_id,
        "userName": user.email,
        "name": {"formatted": user.full_name or ""},
        "displayName": user.full_name or user.email,
        "emails": [{"value": user.email, "primary": True, "type": "work"}],
        "active": bool(getattr(user, "is_active", True)),
        "roles": [{"value": user.role, "display": user.role}],
        "meta": {"resourceType": "User"},
    }


def _extract_scim_email(payload: schemas.ScimUserPayload) -> str:
    if payload.emails:
        primary = next((e for e in payload.emails if e.primary), payload.emails[0])
        if primary.value and primary.value.strip():
            return primary.value.strip().lower()
    if payload.userName and payload.userName.strip():
        return payload.userName.strip().lower()
    raise HTTPException(status_code=400, detail="SCIM user payload requires userName or emails")


def _extract_scim_full_name(payload: schemas.ScimUserPayload, fallback_email: str) -> str:
    if payload.displayName and payload.displayName.strip():
        return payload.displayName.strip()
    if payload.name:
        if payload.name.formatted and payload.name.formatted.strip():
            return payload.name.formatted.strip()
        parts = [p for p in (payload.name.givenName, payload.name.familyName) if p and p.strip()]
        if parts:
            return " ".join(parts)
    return fallback_email.split("@")[0]


def list_scim_users(
    db: Session,
    tenant_id: int,
    *,
    filter_expr: Optional[str] = None,
    start_index: int = 1,
    count: int = 50,
) -> Dict[str, Any]:
    query = db.query(models.User).filter(models.User.tenant_id == tenant_id)

    if filter_expr:
        m = re.match(
            r'^\s*(userName|externalId|email)\s+eq\s+"([^"]+)"\s*$',
            filter_expr.strip(),
            re.IGNORECASE,
        )
        if m:
            attr = m.group(1).lower()
            val = m.group(2).strip()
            if attr in ("username", "email"):
                query = query.filter(func.lower(models.User.email) == val.lower())
            elif attr == "externalid":
                query = query.filter(models.User.scim_external_id == val)

    total = query.count()
    offset = max(0, start_index - 1)
    limit = min(max(1, count), 200)
    users = query.order_by(models.User.id.asc()).offset(offset).limit(limit).all()

    return {
        "schemas": [SCIM_LIST_SCHEMA],
        "totalResults": total,
        "startIndex": max(1, start_index),
        "itemsPerPage": len(users),
        "Resources": [user_to_scim_resource(u) for u in users],
    }


def create_or_update_scim_user(
    db: Session,
    tenant_id: int,
    payload: schemas.ScimUserPayload,
    *,
    ip_address: Optional[str] = None,
) -> Tuple[Dict[str, Any], bool]:
    """Idempotently provision or update a SCIM user strictly inside tenant_id. Returns (resource, created)."""
    email = _extract_scim_email(payload)
    external_id = payload.externalId.strip() if payload.externalId else None
    full_name = _extract_scim_full_name(payload, email)
    active = True if payload.active is None else bool(payload.active)

    user = None
    if external_id:
        user = (
            db.query(models.User)
            .filter(
                models.User.tenant_id == tenant_id,
                models.User.scim_external_id == external_id,
            )
            .first()
        )
    if not user:
        user = (
            db.query(models.User)
            .filter(
                models.User.tenant_id == tenant_id,
                func.lower(models.User.email) == email,
            )
            .first()
        )

    if not user:
        # Prevent cross-tenant email hijack
        other_tenant_user = (
            db.query(models.User)
            .filter(
                func.lower(models.User.email) == email,
                or_(models.User.tenant_id != tenant_id, models.User.tenant_id.is_(None)),
            )
            .first()
        )
        if other_tenant_user:
            raise HTTPException(status_code=409, detail="Email belongs to another organization")

        role_name = _resolve_scim_role(db, tenant_id, payload.groups, payload.roles, default_role="Viewer") or "Viewer"
        user = models.User(
            email=email,
            full_name=full_name,
            hashed_password=auth.get_password_hash(secrets.token_urlsafe(32)),
            tenant_id=tenant_id,
            role=role_name,
            platform_role=None,
            is_platform_admin=False,
            is_active=active,
            is_verified=True,
            scim_external_id=external_id,
        )
        db.add(user)
        db.flush()

        matched_role = db.query(models.Role).filter(models.Role.name == role_name).first()
        db.add(
            models.Membership(
                user_id=user.id,
                tenant_id=tenant_id,
                role_id=matched_role.id if matched_role else None,
                is_owner=False,
            )
        )
        if not active:
            deprovision_or_deactivate_user(db, user, ip_address=ip_address, reason="scim_provisioned_inactive", commit=False)
        else:
            audit_service.record_audit_event(
                db=db,
                tenant_id=tenant_id,
                actor_user_id=None,
                actor_email="scim-provisioning",
                action="scim.user_created",
                target_type="user",
                target_id=str(user.id),
                ip_address=ip_address,
                details={"email": user.email, "external_id": external_id, "role": user.role},
                commit=False,
            )
        db.commit()
        db.refresh(user)
        return user_to_scim_resource(user), True

    # Idempotent update of existing user inside this tenant
    if external_id:
        user.scim_external_id = external_id
    if full_name:
        user.full_name = full_name
    mapped_role = _resolve_scim_role(db, tenant_id, payload.groups, payload.roles, default_role=None)
    if mapped_role:
        _sync_user_role(db, user, mapped_role)
    user.is_platform_admin = False
    user.platform_role = None

    if not active:
        deprovision_or_deactivate_user(db, user, ip_address=ip_address, reason="scim_deactivated", commit=False)
    else:
        user.is_active = True
        audit_service.record_audit_event(
            db=db,
            tenant_id=tenant_id,
            actor_user_id=None,
            actor_email="scim-provisioning",
            action="scim.user_synced",
            target_type="user",
            target_id=str(user.id),
            ip_address=ip_address,
            details={"email": user.email, "external_id": user.scim_external_id, "role": user.role},
            commit=False,
        )
    db.commit()
    db.refresh(user)
    return user_to_scim_resource(user), False


def get_scim_user(db: Session, tenant_id: int, user_id: int) -> models.User:
    user = (
        db.query(models.User)
        .filter(models.User.id == user_id, models.User.tenant_id == tenant_id)
        .first()
    )
    if not user:
        raise HTTPException(status_code=404, detail="SCIM user not found")
    return user


def replace_scim_user(
    db: Session,
    tenant_id: int,
    user_id: int,
    payload: schemas.ScimUserPayload,
    *,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    user = get_scim_user(db, tenant_id, user_id)
    email = _extract_scim_email(payload)
    if email != user.email.lower():
        conflict = (
            db.query(models.User)
            .filter(func.lower(models.User.email) == email, models.User.id != user.id)
            .first()
        )
        if conflict:
            raise HTTPException(status_code=409, detail="Email is already in use")
        user.email = email

    if payload.externalId is not None:
        user.scim_external_id = payload.externalId.strip() or None
    user.full_name = _extract_scim_full_name(payload, user.email)
    mapped_role = _resolve_scim_role(db, tenant_id, payload.groups, payload.roles, default_role=None)
    if mapped_role:
        _sync_user_role(db, user, mapped_role)
    user.is_platform_admin = False
    user.platform_role = None

    active = True if payload.active is None else bool(payload.active)
    if not active:
        deprovision_or_deactivate_user(db, user, ip_address=ip_address, reason="scim_put_inactive", commit=False)
    else:
        user.is_active = True
        audit_service.record_audit_event(
            db=db,
            tenant_id=tenant_id,
            actor_user_id=None,
            actor_email="scim-provisioning",
            action="scim.user_updated",
            target_type="user",
            target_id=str(user.id),
            ip_address=ip_address,
            details={"email": user.email, "role": user.role},
            commit=False,
        )
    db.commit()
    db.refresh(user)
    return user_to_scim_resource(user)


def patch_scim_user(
    db: Session,
    tenant_id: int,
    user_id: int,
    payload: schemas.ScimPatchRequest,
    *,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    user = get_scim_user(db, tenant_id, user_id)
    deactivated = False

    for op in payload.Operations:
        op_name = (op.op or "").strip().lower()
        path = (op.path or "").strip().lower()
        val = op.value

        if op_name not in ("replace", "add", "remove"):
            continue

        if not path and isinstance(val, dict):
            if "active" in val:
                if val["active"] is False:
                    deactivated = True
                elif val["active"] is True:
                    user.is_active = True
            if "displayName" in val and val["displayName"]:
                user.full_name = str(val["displayName"]).strip()
            if "externalId" in val:
                user.scim_external_id = str(val["externalId"]).strip() if val["externalId"] else None
            if "groups" in val or "roles" in val:
                mapped = _resolve_scim_role(db, tenant_id, val.get("groups"), val.get("roles"), default_role=None)
                if mapped:
                    _sync_user_role(db, user, mapped)
        elif path == "active":
            if val is False or str(val).lower() == "false":
                deactivated = True
            elif val is True or str(val).lower() == "true":
                user.is_active = True
        elif path in ("displayname", "name.formatted"):
            if val is not None:
                user.full_name = str(val).strip()
        elif path == "externalid":
            user.scim_external_id = str(val).strip() if val else None
        elif path in ("groups", "roles"):
            items = val if isinstance(val, list) else [val]
            mapped = _resolve_scim_role(
                db,
                tenant_id,
                items if path == "groups" else None,
                items if path == "roles" else None,
                default_role=None,
            )
            if mapped:
                _sync_user_role(db, user, mapped)

    user.is_platform_admin = False
    user.platform_role = None
    if deactivated:
        deprovision_or_deactivate_user(db, user, ip_address=ip_address, reason="scim_patch_deactivated", commit=False)
    else:
        audit_service.record_audit_event(
            db=db,
            tenant_id=tenant_id,
            actor_user_id=None,
            actor_email="scim-provisioning",
            action="scim.user_patched",
            target_type="user",
            target_id=str(user.id),
            ip_address=ip_address,
            details={"email": user.email, "active": user.is_active, "role": user.role},
            commit=False,
        )
    db.commit()
    db.refresh(user)
    return user_to_scim_resource(user)


def delete_scim_user(
    db: Session,
    tenant_id: int,
    user_id: int,
    *,
    ip_address: Optional[str] = None,
) -> None:
    user = get_scim_user(db, tenant_id, user_id)
    deprovision_or_deactivate_user(
        db,
        user,
        actor_user_id=None,
        actor_email="scim-provisioning",
        ip_address=ip_address,
        reason="scim_deleted",
        commit=True,
    )


def list_scim_groups(db: Session, tenant_id: int) -> Dict[str, Any]:
    group_map = _get_tenant_group_role_map(db, tenant_id)
    users = db.query(models.User).filter(models.User.tenant_id == tenant_id, models.User.is_active == True).all()  # noqa: E712

    resources = []
    for idx, (group_name, role_name) in enumerate(sorted(group_map.items()), start=1):
        members = [
            {"value": str(u.id), "display": u.email}
            for u in users
            if (u.role or "").lower() == role_name.lower()
        ]
        resources.append(
            {
                "schemas": [SCIM_GROUP_SCHEMA],
                "id": f"grp-{idx}",
                "displayName": group_name,
                "members": members,
                "meta": {"resourceType": "Group", "mappedRole": role_name},
            }
        )

    return {
        "schemas": [SCIM_LIST_SCHEMA],
        "totalResults": len(resources),
        "startIndex": 1,
        "itemsPerPage": len(resources),
        "Resources": resources,
    }


def sync_scim_group(
    db: Session,
    tenant_id: int,
    payload: schemas.ScimGroupPayload,
    *,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    """Map SCIM Group displayName via tenant OIDC group_role_mapping; never grants is_platform_admin."""
    group_map = _get_tenant_group_role_map(db, tenant_id)
    display_name = payload.displayName.strip()
    mapped_role = group_map.get(display_name, "Viewer")
    if mapped_role not in ALLOWED_SSO_ROLES:
        mapped_role = "Viewer"

    updated_members: List[Dict[str, str]] = []
    for member in (payload.members or []):
        raw_val = str(member.value).strip()
        target_user = None
        if raw_val.isdigit():
            target_user = (
                db.query(models.User)
                .filter(models.User.id == int(raw_val), models.User.tenant_id == tenant_id)
                .first()
            )
        if not target_user:
            target_user = (
                db.query(models.User)
                .filter(
                    models.User.tenant_id == tenant_id,
                    (models.User.scim_external_id == raw_val) | (func.lower(models.User.email) == raw_val.lower()),
                )
                .first()
            )
        if target_user:
            _sync_user_role(db, target_user, mapped_role)
            updated_members.append({"value": str(target_user.id), "display": target_user.email})

    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=None,
        actor_email="scim-provisioning",
        action="scim.group_synced",
        target_type="scim_group",
        target_id=display_name,
        ip_address=ip_address,
        details={
            "display_name": display_name,
            "mapped_role": mapped_role,
            "updated_member_count": len(updated_members),
        },
        commit=False,
    )
    db.commit()

    return {
        "schemas": [SCIM_GROUP_SCHEMA],
        "id": payload.externalId or display_name,
        "externalId": payload.externalId,
        "displayName": display_name,
        "members": updated_members,
        "meta": {"resourceType": "Group", "mappedRole": mapped_role},
    }


def revoke_user_sessions(
    db: Session,
    tenant_id: int,
    target_user_id: int,
    *,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    target_user = (
        db.query(models.User)
        .filter(models.User.id == target_user_id, models.User.tenant_id == tenant_id)
        .first()
    )
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found in this organization")

    target_user.token_version = getattr(target_user, "token_version", 1) + 1
    revoked_at = _utc_now()

    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="user.sessions_revoked",
        target_type="user",
        target_id=str(target_user.id),
        ip_address=ip_address,
        details={"target_email": target_user.email, "token_version": target_user.token_version},
        commit=False,
    )
    db.commit()
    db.refresh(target_user)
    return {
        "user_id": target_user.id,
        "token_version": target_user.token_version,
        "revoked_at": revoked_at,
    }


def _compute_next_run_utc(tz_name: str, recurrence: str) -> datetime:
    try:
        tz = ZoneInfo(tz_name or "UTC")
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        tz = ZoneInfo("UTC")
    now_local = datetime.now(tz)
    current = now_local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    return current.astimezone(timezone.utc).replace(tzinfo=None)


def transfer_schedule_owner(
    db: Session,
    tenant_id: int,
    schedule_id: int,
    new_owner_id: int,
    *,
    resume: bool = False,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> models.AnalysisSchedule:
    schedule = (
        db.query(models.AnalysisSchedule)
        .filter(
            models.AnalysisSchedule.id == schedule_id,
            models.AnalysisSchedule.tenant_id == tenant_id,
        )
        .first()
    )
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found in this organization")

    new_owner = (
        db.query(models.User)
        .filter(
            models.User.id == new_owner_id,
            models.User.tenant_id == tenant_id,
        )
        .first()
    )
    if not new_owner:
        raise HTTPException(status_code=404, detail="Target owner not found in this organization")
    if not getattr(new_owner, "is_active", True):
        raise HTTPException(status_code=400, detail="Target owner must be an active user")

    previous_owner_id = schedule.owner_id
    schedule.owner_id = new_owner.id
    if resume:
        schedule.is_paused = False
        schedule.pause_reason = None
        schedule.next_run_at = _compute_next_run_utc(schedule.timezone, schedule.recurrence)

    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="schedule.ownership_transferred",
        target_type="analysis_schedule",
        target_id=str(schedule.id),
        ip_address=ip_address,
        details={
            "previous_owner_id": previous_owner_id,
            "new_owner_id": new_owner.id,
            "resumed": bool(resume),
        },
        commit=False,
    )
    db.commit()
    db.refresh(schedule)
    return schedule
