"""Enterprise Identity (OIDC SSO, Break-Glass Recovery), SCIM 2.0 Provisioning & Audit History Router (NR-5.2-A)."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user, require_tenant_admin
from services import audit_service, oidc_service, scim_service

enterprise_router = APIRouter(prefix="/api/enterprise", tags=["enterprise-identity"])
scim_router = APIRouter(prefix="/api/scim/v2", tags=["scim"])
audit_router = APIRouter(prefix="/api/audit-logs", tags=["audit-logs"])


def _client_ip(request: Request) -> Optional[str]:
    return request.client.host if request.client else None


def _ensure_tenant_id(user: models.User) -> int:
    if not user.tenant_id:
        raise HTTPException(status_code=403, detail="User is not associated with a tenant")
    return user.tenant_id


def _get_scim_token(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> models.ScimToken:
    return scim_service.authenticate_scim_bearer(db, authorization)


# ---------------------------------------------------------------------------
# OIDC SSO Provider Management & Authentication
# ---------------------------------------------------------------------------


@enterprise_router.get("/oidc/providers", response_model=List[schemas.OIDCProviderOut])
def list_oidc_providers(
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant_id(current_user)
    return oidc_service.list_providers(db, tenant_id)


@enterprise_router.post(
    "/oidc/providers",
    response_model=schemas.OIDCProviderOut,
    status_code=status.HTTP_201_CREATED,
)
def create_oidc_provider(
    payload: schemas.OIDCProviderCreate,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant_id(current_user)
    return oidc_service.create_provider(
        db,
        tenant_id,
        payload,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )


@enterprise_router.patch("/oidc/providers/{provider_id}", response_model=schemas.OIDCProviderOut)
def update_oidc_provider(
    provider_id: int,
    payload: schemas.OIDCProviderUpdate,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant_id(current_user)
    return oidc_service.update_provider(
        db,
        tenant_id,
        provider_id,
        payload,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )


@enterprise_router.delete("/oidc/providers/{provider_id}")
def delete_oidc_provider(
    provider_id: int,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant_id(current_user)
    oidc_service.delete_provider(
        db,
        tenant_id,
        provider_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )
    return {"status": "deleted", "provider_id": provider_id}


@enterprise_router.get("/oidc/discover", response_model=schemas.OIDCDiscoverOut)
def discover_oidc_provider(
    email: Optional[str] = Query(default=None),
    slug: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    provider = oidc_service.discover_provider(db, email=email, slug=slug)
    return schemas.OIDCDiscoverOut(
        provider_id=provider.id,
        tenant_id=provider.tenant_id,
        name=provider.name,
        slug=provider.slug,
        issuer_url=provider.issuer_url,
        authorization_endpoint=provider.authorization_endpoint,
        enforce_sso=provider.enforce_sso,
    )


@enterprise_router.post("/oidc/authorize", response_model=schemas.OIDCAuthorizeOut)
def authorize_oidc(
    payload: schemas.OIDCAuthorizeRequest,
    db: Session = Depends(get_db),
):
    return oidc_service.create_authorize_request(db, payload.provider_id, payload.redirect_uri)


@enterprise_router.post("/oidc/callback", response_model=schemas.Token)
def oidc_callback(
    payload: schemas.OIDCCallbackRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    return oidc_service.process_callback(db, payload, ip_address=_client_ip(request))


@enterprise_router.post("/oidc/link")
def link_oidc_identity(
    payload: schemas.OIDCLinkRequest,
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return oidc_service.link_oidc_account(
        db,
        current_user,
        payload.link_token,
        ip_address=_client_ip(request),
    )


@enterprise_router.post("/oidc/recovery/generate", response_model=schemas.OIDCRecoveryGenerateOut)
def generate_break_glass_recovery(
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    _ensure_tenant_id(current_user)
    return oidc_service.generate_recovery_code(db, current_user, ip_address=_client_ip(request))


@enterprise_router.get("/oidc/recovery/status", response_model=schemas.OIDCRecoveryStatusOut)
def break_glass_recovery_status(
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    return oidc_service.recovery_code_status(db, current_user)


@enterprise_router.post("/oidc/recovery/redeem", response_model=schemas.Token)
def redeem_break_glass_recovery(
    payload: schemas.OIDCRecoveryRedeemRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    return oidc_service.redeem_recovery_code(
        db,
        payload.email,
        payload.recovery_code,
        ip_address=_client_ip(request),
    )


# ---------------------------------------------------------------------------
# SCIM Token Management, Session Revocation & Schedule Ownership Transfer
# ---------------------------------------------------------------------------


@enterprise_router.get("/scim/tokens", response_model=List[schemas.ScimTokenOut])
def list_scim_tokens(
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant_id(current_user)
    return scim_service.list_scim_tokens(db, tenant_id)


@enterprise_router.post(
    "/scim/tokens",
    response_model=schemas.ScimTokenCreatedOut,
    status_code=status.HTTP_201_CREATED,
)
def create_scim_token(
    payload: schemas.ScimTokenCreate,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant_id(current_user)
    record, raw_token = scim_service.create_scim_token(
        db=db,
        tenant_id=tenant_id,
        created_by_user_id=current_user.id,
        name=payload.name,
        expires_in_days=payload.expires_in_days,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )
    return schemas.ScimTokenCreatedOut(
        id=record.id,
        name=record.name,
        token_prefix=record.token_prefix,
        is_active=record.is_active,
        last_used_at=record.last_used_at,
        expires_at=record.expires_at,
        created_at=record.created_at,
        token=raw_token,
    )


@enterprise_router.delete("/scim/tokens/{token_id}")
def revoke_scim_token(
    token_id: int,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant_id(current_user)
    scim_service.revoke_scim_token(
        db=db,
        tenant_id=tenant_id,
        token_id=token_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )
    return {"status": "revoked", "token_id": token_id}


@enterprise_router.post("/users/{user_id}/revoke-sessions", response_model=schemas.SessionRevokeOut)
def revoke_user_sessions(
    user_id: int,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant_id(current_user)
    return scim_service.revoke_user_sessions(
        db=db,
        tenant_id=tenant_id,
        target_user_id=user_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )


@enterprise_router.post(
    "/schedules/{schedule_id}/transfer-owner",
    response_model=schemas.AnalysisScheduleOut,
)
def transfer_schedule_owner(
    schedule_id: int,
    payload: schemas.ScheduleTransferOwnerRequest,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant_id(current_user)
    return scim_service.transfer_schedule_owner(
        db=db,
        tenant_id=tenant_id,
        schedule_id=schedule_id,
        new_owner_id=payload.new_owner_id,
        resume=payload.resume,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )


# ---------------------------------------------------------------------------
# SCIM 2.0 Provisioning Endpoints
# ---------------------------------------------------------------------------


@scim_router.get("/Users")
def scim_list_users(
    filter: Optional[str] = Query(default=None),
    startIndex: int = Query(default=1, ge=1),
    count: int = Query(default=50, ge=1, le=200),
    scim_token: models.ScimToken = Depends(_get_scim_token),
    db: Session = Depends(get_db),
):
    return scim_service.list_scim_users(
        db,
        scim_token.tenant_id,
        filter_expr=filter,
        start_index=startIndex,
        count=count,
    )


@scim_router.post("/Users")
def scim_create_user(
    payload: schemas.ScimUserPayload,
    request: Request,
    response: Response,
    scim_token: models.ScimToken = Depends(_get_scim_token),
    db: Session = Depends(get_db),
):
    resource, created = scim_service.create_or_update_scim_user(
        db,
        scim_token.tenant_id,
        payload,
        ip_address=_client_ip(request),
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return resource


@scim_router.get("/Users/{user_id}")
def scim_get_user(
    user_id: int,
    scim_token: models.ScimToken = Depends(_get_scim_token),
    db: Session = Depends(get_db),
):
    user = scim_service.get_scim_user(db, scim_token.tenant_id, user_id)
    return scim_service.user_to_scim_resource(user)


@scim_router.put("/Users/{user_id}")
def scim_replace_user(
    user_id: int,
    payload: schemas.ScimUserPayload,
    request: Request,
    scim_token: models.ScimToken = Depends(_get_scim_token),
    db: Session = Depends(get_db),
):
    return scim_service.replace_scim_user(
        db,
        scim_token.tenant_id,
        user_id,
        payload,
        ip_address=_client_ip(request),
    )


@scim_router.patch("/Users/{user_id}")
def scim_patch_user(
    user_id: int,
    payload: schemas.ScimPatchRequest,
    request: Request,
    scim_token: models.ScimToken = Depends(_get_scim_token),
    db: Session = Depends(get_db),
):
    return scim_service.patch_scim_user(
        db,
        scim_token.tenant_id,
        user_id,
        payload,
        ip_address=_client_ip(request),
    )


@scim_router.delete("/Users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def scim_delete_user(
    user_id: int,
    request: Request,
    scim_token: models.ScimToken = Depends(_get_scim_token),
    db: Session = Depends(get_db),
):
    scim_service.delete_scim_user(
        db,
        scim_token.tenant_id,
        user_id,
        ip_address=_client_ip(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@scim_router.get("/Groups")
def scim_list_groups(
    scim_token: models.ScimToken = Depends(_get_scim_token),
    db: Session = Depends(get_db),
):
    return scim_service.list_scim_groups(db, scim_token.tenant_id)


@scim_router.post("/Groups", status_code=status.HTTP_200_OK)
def scim_sync_group(
    payload: schemas.ScimGroupPayload,
    request: Request,
    scim_token: models.ScimToken = Depends(_get_scim_token),
    db: Session = Depends(get_db),
):
    return scim_service.sync_scim_group(
        db,
        scim_token.tenant_id,
        payload,
        ip_address=_client_ip(request),
    )


# ---------------------------------------------------------------------------
# Audit History Search, Export & Retention
# ---------------------------------------------------------------------------


@audit_router.get("", response_model=schemas.AuditLogSearchOut)
def search_audit_logs(
    action: Optional[str] = Query(default=None),
    actor_id: Optional[int] = Query(default=None),
    target_type: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    from_date: Optional[str] = Query(default=None),
    to_date: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant_id(current_user)
    return audit_service.search_audit_logs(
        db=db,
        tenant_id=tenant_id,
        action=action,
        actor_id=actor_id,
        target_type=target_type,
        q=q,
        from_date=from_date,
        to_date=to_date,
        limit=limit,
        offset=offset,
    )


@audit_router.get("/export")
def export_audit_logs(
    format: str = Query(default="csv", pattern="^(csv|json)$"),
    action: Optional[str] = Query(default=None),
    actor_id: Optional[int] = Query(default=None),
    target_type: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    from_date: Optional[str] = Query(default=None),
    to_date: Optional[str] = Query(default=None),
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant_id(current_user)
    content, media_type, filename = audit_service.export_audit_logs(
        db=db,
        tenant_id=tenant_id,
        export_format=format,
        action=action,
        actor_id=actor_id,
        target_type=target_type,
        q=q,
        from_date=from_date,
        to_date=to_date,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@audit_router.post("/retention/prune", response_model=schemas.AuditRetentionPruneOut)
def prune_audit_logs(
    payload: schemas.AuditRetentionPruneRequest,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant_id(current_user)
    try:
        return audit_service.prune_audit_logs(
            db=db,
            tenant_id=tenant_id,
            retention_days=payload.retention_days,
            actor_user_id=current_user.id,
            actor_email=current_user.email,
            ip_address=_client_ip(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


router = APIRouter()
router.include_router(enterprise_router)
router.include_router(scim_router)
router.include_router(audit_router)
