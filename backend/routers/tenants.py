import os
import uuid
from html import escape
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user, require_tenant_admin
from services import audit_service, scim_service
from services.crypto_service import decrypt_secret, encrypt_secret
from services.email_service import send_email
from services.tenant_llm_config_service import (
    invalidate_tenant_llm_config,
    mask_api_key,
    validate_byok_base_url,
)

router = APIRouter(prefix="/api/tenant", tags=["tenant"])


@router.get("/current", response_model=schemas.TenantResponse)
def get_current_tenant(
    current_user: models.User = Depends(get_current_user), 
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
        
    tenant = db.query(models.Tenant).filter(models.Tenant.id == current_user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
        
    return tenant


@router.put("/current", response_model=schemas.TenantResponse)
def update_current_tenant(
    tenant_update: schemas.TenantUpdate,
    current_user: models.User = Depends(require_tenant_admin), 
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
        
    tenant = db.query(models.Tenant).filter(models.Tenant.id == current_user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
        
    if tenant_update.website is not None:
        tenant.website = tenant_update.website
    if tenant_update.industry is not None:
        tenant.industry = tenant_update.industry
    if tenant_update.address is not None:
        tenant.address = tenant_update.address
        
    db.commit()
    db.refresh(tenant)
    return tenant


@router.get("/members", response_model=List[schemas.UserResponse])
def get_tenant_members(
    current_user: models.User = Depends(get_current_user), 
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
        
    members = db.query(models.User).filter(models.User.tenant_id == current_user.tenant_id).all()
    return members


@router.post("/invite", response_model=schemas.InviteResponse)
def invite_member(
    invite: schemas.InviteCreate,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
    
    # Check if active user already exists with this email
    existing_user = db.query(models.User).filter(models.User.email == invite.email).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="User already exists")

    # Validate that all assigned database connection IDs strictly belong to current_user.tenant_id
    db_ids_str = None
    if invite.database_ids:
        tenant_db_ids = set(
            row[0] for row in db.query(models.DatabaseConnection.id).filter(
                models.DatabaseConnection.tenant_id == current_user.tenant_id
            ).all()
        )
        for db_id in invite.database_ids:
            if db_id not in tenant_db_ids:
                raise HTTPException(
                    status_code=404,
                    detail=f"Database connection {db_id} not found in this organization"
                )
        db_ids_str = ",".join(map(str, sorted(set(invite.database_ids))))

    token = str(uuid.uuid4())
    expires_at = datetime.now(timezone.utc) + timedelta(days=7)

    # Check for existing pending invite
    existing_invite = db.query(models.TenantInvite).filter(
        models.TenantInvite.email == invite.email,
        models.TenantInvite.tenant_id == current_user.tenant_id,
        models.TenantInvite.is_accepted == False
    ).first()

    if existing_invite:
        existing_invite.token = token
        existing_invite.role = invite.role
        existing_invite.database_ids = db_ids_str
        existing_invite.expires_at = expires_at
    else:
        new_invite = models.TenantInvite(
            email=invite.email,
            token=token,
            tenant_id=current_user.tenant_id,
            role=invite.role,
            database_ids=db_ids_str,
            expires_at=expires_at
        )
        db.add(new_invite)

    audit_service.record_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="tenant.member_invited",
        target_type="tenant_invite",
        target_id=invite.email.lower(),
        ip_address=request.client.host if request.client else None,
        details={"email": invite.email.lower(), "role": invite.role, "database_ids": invite.database_ids},
        commit=False,
    )
    db.commit()

    frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    invite_link = f"{frontend_url}/signup?invite_token={token}"
    safe_invite_link = escape(invite_link, quote=True)
    email_sent = send_email(
        to=invite.email,
        subject="You are invited to DataSpeakAI",
        text_body=(
            "You have been invited to join DataSpeakAI. "
            f"Open this link to create your account: {invite_link}"
        ),
        html_body=(
            "<p>You have been invited to join DataSpeakAI.</p>"
            f'<p><a href="{safe_invite_link}">Create your account</a></p>'
        ),
    )
    return {"invite_link": invite_link, "email": invite.email, "email_sent": email_sent}


@router.patch("/members/{user_id}", response_model=schemas.UserResponse)
@router.put("/members/{user_id}", response_model=schemas.UserResponse)
def update_tenant_member(
    user_id: int,
    member_update: schemas.TenantMemberUpdate,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    member = db.query(models.User).filter(
        models.User.id == user_id,
        models.User.tenant_id == current_user.tenant_id
    ).first()

    if not member:
        raise HTTPException(status_code=404, detail="Member not found in this organization")

    client_ip = request.client.host if request.client else None

    # If updating role
    if member_update.role is not None:
        if member.role == "Admin" and member_update.role != "Admin":
            admin_count = db.query(models.User).filter(
                models.User.tenant_id == current_user.tenant_id,
                models.User.role == "Admin",
                models.User.is_active == True
            ).count()
            if admin_count <= 1:
                raise HTTPException(status_code=400, detail="Cannot demote the last remaining tenant administrator")
        
        member.role = member_update.role

        matched_role = db.query(models.Role).filter(models.Role.name == member_update.role).first()
        membership = db.query(models.Membership).filter(
            models.Membership.user_id == member.id,
            models.Membership.tenant_id == current_user.tenant_id
        ).first()
        if membership and matched_role:
            membership.role_id = matched_role.id

    # If updating database_ids (skip re-granting if deactivating in same payload)
    if member_update.database_ids is not None and member_update.is_active is not False:
        if member_update.database_ids:
            tenant_db_ids = set(
                row[0] for row in db.query(models.DatabaseConnection.id).filter(
                    models.DatabaseConnection.tenant_id == current_user.tenant_id
                ).all()
            )
            for db_id in member_update.database_ids:
                if db_id not in tenant_db_ids:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Database connection {db_id} not found in this organization"
                    )

        db.query(models.UserDatabaseAccess).filter(
            models.UserDatabaseAccess.user_id == member.id
        ).delete()

        for db_id in set(member_update.database_ids):
            db.add(models.UserDatabaseAccess(user_id=member.id, database_id=db_id))

    # If updating active status (Task NR-1.1-A-T05 & NR-5.2-A deprovisioning)
    deactivated = False
    if member_update.is_active is not None:
        if member.role == "Admin" and member_update.is_active is False:
            admin_count = db.query(models.User).filter(
                models.User.tenant_id == current_user.tenant_id,
                models.User.role == "Admin",
                models.User.is_active == True
            ).count()
            if admin_count <= 1:
                raise HTTPException(status_code=400, detail="Cannot deactivate the last remaining tenant administrator")

        if member_update.is_active is False:
            scim_service.deprovision_or_deactivate_user(
                db,
                member,
                actor_user_id=current_user.id,
                actor_email=current_user.email,
                ip_address=client_ip,
                reason="admin_deactivated",
                commit=False,
            )
            deactivated = True
        else:
            member.is_active = True

    if not deactivated:
        audit_service.record_audit_event(
            db=db,
            tenant_id=current_user.tenant_id,
            actor_user_id=current_user.id,
            actor_email=current_user.email,
            action="tenant.member_updated",
            target_type="user",
            target_id=str(member.id),
            ip_address=client_ip,
            details={
                "target_email": member.email,
                "role": member.role,
                "is_active": member.is_active,
                "database_ids": member_update.database_ids,
            },
            commit=False,
        )
    db.commit()
    db.refresh(member)
    return member


@router.delete("/members/{user_id}")
def remove_tenant_member(
    user_id: int,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
        
    if current_user.id == user_id:
        raise HTTPException(status_code=400, detail="You cannot remove yourself")
        
    member_to_remove = db.query(models.User).filter(
        models.User.id == user_id, 
        models.User.tenant_id == current_user.tenant_id
    ).first()
    
    if not member_to_remove:
        raise HTTPException(status_code=404, detail="Member not found in this organization")

    # Prevent deleting the last Admin
    if member_to_remove.role == "Admin":
        admin_count = db.query(models.User).filter(
            models.User.tenant_id == current_user.tenant_id,
            models.User.role == "Admin",
            models.User.is_active == True
        ).count()
        if admin_count <= 1:
            raise HTTPException(status_code=400, detail="Cannot remove the last remaining tenant administrator")
        
    removed_email = member_to_remove.email
    db.query(models.UserDatabaseAccess).filter(models.UserDatabaseAccess.user_id == member_to_remove.id).delete()
    db.query(models.Membership).filter(models.Membership.user_id == member_to_remove.id).delete()
    db.delete(member_to_remove)
    audit_service.record_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="tenant.member_removed",
        target_type="user",
        target_id=str(user_id),
        ip_address=request.client.host if request.client else None,
        details={"removed_email": removed_email},
        commit=False,
    )
    db.commit()
    
    return {"message": "Member removed successfully"}


# ---------------------------------------------------------------------------
# Tenant Multi-Provider BYOK & Strict Privacy Configuration
# ---------------------------------------------------------------------------

def _serialize_byok_provider(row: models.TenantLLMProvider) -> schemas.TenantLLMProviderResponse:
    masked = "***"
    try:
        raw = decrypt_secret(row.api_key_encrypted)
        masked = mask_api_key(raw)
    except Exception:
        masked = "***"
    return schemas.TenantLLMProviderResponse(
        id=row.id,
        provider=row.provider,
        label=row.label,
        api_key_masked=masked,
        base_url=row.base_url,
        model=row.model,
        priority=row.priority,
        is_enabled=bool(row.is_enabled),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _build_tenant_llm_config_response(db: Session, tenant_id: int) -> schemas.TenantLLMConfigResponse:
    settings = (
        db.query(models.TenantSettings)
        .filter(models.TenantSettings.tenant_id == tenant_id)
        .first()
    )
    providers = (
        db.query(models.TenantLLMProvider)
        .filter(models.TenantLLMProvider.tenant_id == tenant_id)
        .filter(models.TenantLLMProvider.user_id.is_(None))  # organization keys only
        .order_by(models.TenantLLMProvider.priority.asc(), models.TenantLLMProvider.id.asc())
        .all()
    )
    return schemas.TenantLLMConfigResponse(
        strict_privacy_mode=bool(getattr(settings, "strict_privacy_mode", False)) if settings else False,
        byok_fallback_to_system=bool(getattr(settings, "byok_fallback_to_system", False)) if settings else False,
        providers=[_serialize_byok_provider(p) for p in providers],
    )


@router.get("/llm-config", response_model=schemas.TenantLLMConfigResponse)
def get_tenant_llm_config_endpoint(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
    return _build_tenant_llm_config_response(db, current_user.tenant_id)


@router.put("/llm-config", response_model=schemas.TenantLLMConfigResponse)
def update_tenant_llm_config_endpoint(
    payload: schemas.TenantLLMSettingsUpdate,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    settings = (
        db.query(models.TenantSettings)
        .filter(models.TenantSettings.tenant_id == current_user.tenant_id)
        .first()
    )
    if not settings:
        settings = models.TenantSettings(tenant_id=current_user.tenant_id)
        db.add(settings)
        db.flush()

    if payload.strict_privacy_mode is not None:
        settings.strict_privacy_mode = payload.strict_privacy_mode
    if payload.byok_fallback_to_system is not None:
        settings.byok_fallback_to_system = payload.byok_fallback_to_system

    audit_service.record_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="tenant.llm_policy_updated",
        target_type="tenant_settings",
        target_id=str(current_user.tenant_id),
        ip_address=request.client.host if request.client else None,
        details={
            "strict_privacy_mode": bool(settings.strict_privacy_mode),
            "byok_fallback_to_system": bool(settings.byok_fallback_to_system),
        },
        commit=False,
    )
    db.commit()
    invalidate_tenant_llm_config(current_user.tenant_id)
    return _build_tenant_llm_config_response(db, current_user.tenant_id)


@router.post("/llm-config/providers", response_model=schemas.TenantLLMProviderResponse, status_code=status.HTTP_201_CREATED)
def create_tenant_llm_provider(
    payload: schemas.TenantLLMProviderCreate,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    cleaned_key = payload.api_key.strip()
    if not cleaned_key:
        raise HTTPException(status_code=400, detail="API key cannot be empty")

    validated_base_url = None
    if payload.provider == "custom" or (payload.base_url and payload.base_url.strip()):
        try:
            validated_base_url = validate_byok_base_url(payload.base_url or "")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    row = models.TenantLLMProvider(
        tenant_id=current_user.tenant_id,
        provider=payload.provider,
        label=payload.label.strip() if payload.label else None,
        api_key_encrypted=encrypt_secret(cleaned_key),
        base_url=validated_base_url,
        model=payload.model.strip() if payload.model else None,
        priority=payload.priority,
        is_enabled=payload.is_enabled,
    )
    db.add(row)
    db.flush()
    audit_service.record_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="tenant.llm_provider_added",
        target_type="tenant_llm_provider",
        target_id=str(row.id),
        ip_address=request.client.host if request.client else None,
        details={"provider": row.provider, "priority": row.priority},
        commit=False,
    )
    db.commit()
    db.refresh(row)
    invalidate_tenant_llm_config(current_user.tenant_id)
    return _serialize_byok_provider(row)


@router.put("/llm-config/providers/{provider_id}", response_model=schemas.TenantLLMProviderResponse)
def update_tenant_llm_provider(
    provider_id: int,
    payload: schemas.TenantLLMProviderUpdate,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    row = (
        db.query(models.TenantLLMProvider)
        .filter(
            models.TenantLLMProvider.id == provider_id,
            models.TenantLLMProvider.tenant_id == current_user.tenant_id,
            models.TenantLLMProvider.user_id.is_(None),
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="BYOK provider not found")

    if payload.provider is not None:
        row.provider = payload.provider
    if payload.label is not None:
        row.label = payload.label.strip() or None
    if payload.api_key is not None and payload.api_key.strip():
        row.api_key_encrypted = encrypt_secret(payload.api_key.strip())
    if payload.base_url is not None:
        if payload.base_url.strip():
            try:
                row.base_url = validate_byok_base_url(payload.base_url)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        else:
            if row.provider == "custom":
                raise HTTPException(status_code=400, detail="Custom provider requires a base_url")
            row.base_url = None
    elif row.provider == "custom" and not row.base_url:
        raise HTTPException(status_code=400, detail="Custom provider requires a base_url")
    if payload.model is not None:
        row.model = payload.model.strip() or None
    if payload.priority is not None:
        row.priority = payload.priority
    if payload.is_enabled is not None:
        row.is_enabled = payload.is_enabled

    audit_service.record_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="tenant.llm_provider_updated",
        target_type="tenant_llm_provider",
        target_id=str(row.id),
        ip_address=request.client.host if request.client else None,
        details={"provider": row.provider, "priority": row.priority, "is_enabled": bool(row.is_enabled)},
        commit=False,
    )
    db.commit()
    db.refresh(row)
    invalidate_tenant_llm_config(current_user.tenant_id)
    return _serialize_byok_provider(row)


@router.delete("/llm-config/providers/{provider_id}")
def delete_tenant_llm_provider(
    provider_id: int,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    row = (
        db.query(models.TenantLLMProvider)
        .filter(
            models.TenantLLMProvider.id == provider_id,
            models.TenantLLMProvider.tenant_id == current_user.tenant_id,
            models.TenantLLMProvider.user_id.is_(None),
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="BYOK provider not found")

    prov_name = row.provider
    db.delete(row)
    audit_service.record_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="tenant.llm_provider_deleted",
        target_type="tenant_llm_provider",
        target_id=str(provider_id),
        ip_address=request.client.host if request.client else None,
        details={"provider": prov_name},
        commit=False,
    )
    db.commit()
    invalidate_tenant_llm_config(current_user.tenant_id)
    return {"message": "BYOK provider removed"}


@router.post("/llm-config/providers/{provider_id}/test", response_model=schemas.TenantLLMTestResponse)
async def test_tenant_llm_provider(
    provider_id: int,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    row = (
        db.query(models.TenantLLMProvider)
        .filter(
            models.TenantLLMProvider.id == provider_id,
            models.TenantLLMProvider.tenant_id == current_user.tenant_id,
            models.TenantLLMProvider.user_id.is_(None),
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="BYOK provider not found")

    try:
        raw_key = decrypt_secret(row.api_key_encrypted)
    except Exception:
        return schemas.TenantLLMTestResponse(
            ok=False,
            provider=row.provider,
            model=row.model,
            error_category="DecryptionError",
        )

    import time as _time
    from services.llm_generation_service import LLMFailure, llm_gateway

    started = _time.monotonic()
    try:
        await llm_gateway.generate_with_byok_provider(
            provider=row.provider,
            api_key=raw_key or "",
            model=row.model,
            base_url=row.base_url,
            prompt="Reply with OK.",
            temperature=0.0,
            tenant_id=current_user.tenant_id,
            purpose="byok_test",
        )
        return schemas.TenantLLMTestResponse(
            ok=True,
            provider=row.provider,
            model=row.model,
            latency_ms=round((_time.monotonic() - started) * 1000, 2),
        )
    except LLMFailure as exc:
        return schemas.TenantLLMTestResponse(
            ok=False,
            provider=row.provider,
            model=row.model,
            latency_ms=round((_time.monotonic() - started) * 1000, 2),
            error_category=exc.category,
        )
    except Exception:
        return schemas.TenantLLMTestResponse(
            ok=False,
            provider=row.provider,
            model=row.model,
            latency_ms=round((_time.monotonic() - started) * 1000, 2),
            error_category="ProviderError",
        )
