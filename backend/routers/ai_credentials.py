"""AI Credentials: choose which keys power the AI, and manage your own keys.

System keys are the default. An organization admin can switch the organization to
its own keys; any member can add personal keys and choose to use them for their
own requests. Keys are only ever returned masked.
"""
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

import auth
import models
import schemas
from database import get_db
from dependencies import get_current_user
from services import audit_service
from services.byok_service import (
    MAX_KEYS_PER_PROVIDER,
    SUPPORTED_PROVIDERS,
    CredentialError,
    create_credential,
    list_credentials,
    mask_credential,
    promote_replacement_default,
    set_default,
    usage_report,
    validate_provider_key,
)
from services.crypto_service import decrypt_secret
from services.tenant_llm_config_service import invalidate_tenant_llm_config, naive_utc_now

router = APIRouter(prefix="/api/ai-credentials", tags=["ai_credentials"])


def _tenant_id(user: models.User) -> int:
    if not user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated organization.")
    return user.tenant_id


def _require_org_admin(user: models.User) -> None:
    if not auth.can_manage_tenant(user):
        raise HTTPException(status_code=403, detail="Only organization admins can manage organization keys.")


def _owner_for_scope(user: models.User, scope: str) -> Optional[int]:
    """Return the key owner for a scope: None (organization) or the member's id."""
    if scope == "org":
        _require_org_admin(user)
        return None
    return user.id


def _settings(db: Session, tenant_id: int) -> models.TenantSettings:
    settings = db.query(models.TenantSettings).filter(models.TenantSettings.tenant_id == tenant_id).first()
    if not settings:
        settings = models.TenantSettings(tenant_id=tenant_id)
        db.add(settings)
        db.flush()
    return settings


def _load_owned_key(db: Session, user: models.User, credential_id: int) -> models.TenantLLMProvider:
    """A key the caller may manage: an organization key (admins) or their own personal key."""
    row = (
        db.query(models.TenantLLMProvider)
        .filter(
            models.TenantLLMProvider.id == credential_id,
            models.TenantLLMProvider.tenant_id == _tenant_id(user),
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Credential not found.")
    if row.user_id is None:
        _require_org_admin(user)
    elif row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Credential not found.")
    return row


def _provider_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (CredentialError, ValueError)):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        try:
            body = exc.response.text.lower()
        except Exception:  # streamed/unread body
            body = ""
        # Gemini answers an invalid key with 400 + API_KEY_INVALID rather than 401.
        if code in {401, 403} or (code == 400 and ("api_key_invalid" in body or "api key not valid" in body)):
            return HTTPException(status_code=400, detail="The provider rejected this API key.")
        if code == 429:
            return HTTPException(status_code=400, detail="The provider says this key is rate limited right now.")
        return HTTPException(status_code=400, detail=f"Provider validation failed (HTTP {code}).")
    if isinstance(exc, httpx.HTTPError):
        return HTTPException(status_code=502, detail="Could not reach the provider to validate this key.")
    return HTTPException(status_code=400, detail="Could not validate this credential.")


def _audit(db: Session, user: models.User, request: Request, action: str, row: Optional[models.TenantLLMProvider], details: dict) -> None:
    audit_service.record_audit_event(
        db=db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        actor_email=user.email,
        action=action,
        target_type="tenant_llm_provider" if row is not None else "tenant_settings",
        target_id=str(row.id) if row is not None else str(user.tenant_id),
        ip_address=request.client.host if request.client else None,
        details=details,
        commit=False,
    )


@router.get("/config")
def get_config(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant_id = _tenant_id(current_user)
    settings = db.query(models.TenantSettings).filter(models.TenantSettings.tenant_id == tenant_id).first()
    org_keys = list_credentials(db, tenant_id, None)
    my_keys = list_credentials(db, tenant_id, current_user.id)
    return {
        "org_mode": (settings.llm_key_mode if settings else None) or "system",
        "byok_fallback_to_system": bool(settings.byok_fallback_to_system) if settings else False,
        "strict_privacy_mode": bool(settings.strict_privacy_mode) if settings else False,
        "my_mode": current_user.llm_key_mode or "inherit",
        "can_manage_org": auth.can_manage_tenant(current_user),
        "providers": list(SUPPORTED_PROVIDERS),
        "max_keys_per_provider": MAX_KEYS_PER_PROVIDER,
        "org_key_count": len(org_keys),
        "org_active_key_count": sum(1 for r in org_keys if r.is_enabled and (r.status or "active") != "invalid"),
        "my_key_count": len(my_keys),
        "my_active_key_count": sum(1 for r in my_keys if r.is_enabled and (r.status or "active") != "invalid"),
    }


@router.put("/mode")
def update_mode(
    payload: schemas.AICredentialModeUpdate,
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _tenant_id(current_user)
    if payload.scope == "org":
        _require_org_admin(current_user)
        if payload.mode not in ("system", "own"):
            raise HTTPException(status_code=422, detail="Organization mode must be 'system' or 'own'.")
        settings = _settings(db, tenant_id)
        settings.llm_key_mode = payload.mode
        if payload.byok_fallback_to_system is not None:
            settings.byok_fallback_to_system = payload.byok_fallback_to_system
        if payload.strict_privacy_mode is not None:
            settings.strict_privacy_mode = payload.strict_privacy_mode
        _audit(db, current_user, request, "tenant.llm_key_mode_updated", None, {
            "llm_key_mode": settings.llm_key_mode,
            "byok_fallback_to_system": bool(settings.byok_fallback_to_system),
            "strict_privacy_mode": bool(settings.strict_privacy_mode),
        })
    else:
        if payload.mode not in ("inherit", "own"):
            raise HTTPException(status_code=422, detail="Personal mode must be 'inherit' or 'own'.")
        current_user.llm_key_mode = payload.mode
    db.commit()
    invalidate_tenant_llm_config(tenant_id)
    return get_config(current_user=current_user, db=db)


@router.get("/keys")
def list_keys(
    scope: schemas.AICredentialScope = Query("me"),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    owner = _owner_for_scope(current_user, scope)
    rows = list_credentials(db, _tenant_id(current_user), owner)
    items = [mask_credential(r) for r in rows]
    db.commit()  # persists lazily backfilled suffix/fingerprint of older keys
    return {"scope": scope, "credentials": items}


@router.post("/keys/validate")
def validate_key(
    payload: schemas.AICredentialValidateRequest,
    current_user: models.User = Depends(get_current_user),
):
    """Dry-run check of a key with the provider. Nothing is stored."""
    try:
        return validate_provider_key(payload.provider, payload.api_key, base_url=payload.base_url, model=payload.model)
    except Exception as exc:
        raise _provider_error(exc) from exc


@router.post("/keys", status_code=201)
def add_key(
    payload: schemas.AICredentialCreate,
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _tenant_id(current_user)
    owner = _owner_for_scope(current_user, payload.scope)
    try:
        row = create_credential(
            db,
            tenant_id=tenant_id,
            user_id=owner,
            provider=payload.provider,
            label=payload.label,
            secret=payload.api_key,
            base_url=payload.base_url,
            model=payload.model,
            priority=payload.priority,
            make_default=payload.make_default,
            validate=True,
        )
    except Exception as exc:
        db.rollback()
        raise _provider_error(exc) from exc
    _audit(db, current_user, request, "tenant.llm_provider_added", row, {
        "provider": row.provider, "scope": payload.scope, "priority": row.priority,
    })
    db.commit()
    db.refresh(row)
    invalidate_tenant_llm_config(tenant_id)
    return {"credential": mask_credential(row)}


@router.patch("/keys/{credential_id}")
def update_key(
    credential_id: int,
    payload: schemas.AICredentialUpdate,
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _load_owned_key(db, current_user, credential_id)
    if payload.label is not None:
        row.label = payload.label.strip()[:100]
    if payload.priority is not None:
        row.priority = payload.priority
    if payload.status is not None:
        row.is_enabled = payload.status == "active"
        if payload.status == "active":
            # Resuming gives the key a fresh chance; a revoked key fails again on first use.
            row.cooldown_until = None
            row.last_error = None
            if (row.status or "active") == "invalid":
                row.status = "active"
    if payload.is_default:
        set_default(db, row)
    _audit(db, current_user, request, "tenant.llm_provider_updated", row, {
        "provider": row.provider, "is_enabled": bool(row.is_enabled), "priority": row.priority,
    })
    db.commit()
    db.refresh(row)
    invalidate_tenant_llm_config(row.tenant_id)
    return {"credential": mask_credential(row)}


@router.post("/keys/{credential_id}/validate")
def revalidate_key(
    credential_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _load_owned_key(db, current_user, credential_id)
    now = naive_utc_now()
    try:
        secret = decrypt_secret(row.api_key_encrypted) or ""
        result = validate_provider_key(row.provider, secret, base_url=row.base_url, model=row.model)
    except Exception as exc:
        error = _provider_error(exc)
        if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in {401, 403}:
            row.status = "invalid"
        row.last_error = str(error.detail)[:300]
        row.last_validated_at = now
        db.commit()
        invalidate_tenant_llm_config(row.tenant_id)
        raise error from exc
    row.status = "active"
    row.last_error = None
    row.cooldown_until = None
    row.last_validated_at = now
    db.commit()
    db.refresh(row)
    invalidate_tenant_llm_config(row.tenant_id)
    return {"credential": mask_credential(row), "validation": result}


@router.delete("/keys/{credential_id}")
def delete_key(
    credential_id: int,
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _load_owned_key(db, current_user, credential_id)
    tenant_id, owner, provider, was_default = row.tenant_id, row.user_id, row.provider, bool(row.is_default)
    _audit(db, current_user, request, "tenant.llm_provider_deleted", row, {"provider": provider})
    db.delete(row)
    db.flush()
    if was_default:
        promote_replacement_default(db, tenant_id, owner, provider)
    db.commit()
    invalidate_tenant_llm_config(tenant_id)
    return {"message": "Key deleted."}


@router.get("/usage")
def get_usage(
    scope: schemas.AICredentialScope = Query("me"),
    days: int = Query(30, ge=1, le=365),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _tenant_id(current_user)
    if scope == "org":
        _require_org_admin(current_user)
        return usage_report(db, tenant_id=tenant_id, user_id=None, days=days)
    return usage_report(db, tenant_id=tenant_id, user_id=current_user.id, days=days)
