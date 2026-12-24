"""Unified Workplace & Messaging Channels router (SI-4).

Signed webhook ingress (no JWT; cryptographically verified per channel):
- POST /api/channels/slack/events
- POST /api/channels/slack/interactions
- POST /api/channels/teams/messages
- GET  /api/channels/whatsapp/webhook
- POST /api/channels/whatsapp/webhook

Tenant Admin CRUD (require_tenant_admin):
- GET/POST/PUT/DELETE /api/channels/installations
- GET/POST/DELETE     /api/channels/bindings
"""

from __future__ import annotations

import json
import urllib.parse
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import require_tenant_admin
from services.channels import slack_adapter, teams_adapter, whatsapp_adapter
from services.channels.base import (
    ChannelError,
    encrypt_channel_secret,
    register_channel_resolution_hooks,
)

router = APIRouter(prefix="/api/channels", tags=["Messaging Channels (SI-4)"])
register_channel_resolution_hooks()


def _raise_http(exc: ChannelError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.detail},
    ) from exc


def _to_installation_out(inst: models.ChannelInstallation) -> schemas.ChannelInstallationOut:
    return schemas.ChannelInstallationOut(
        id=inst.id,
        tenant_id=inst.tenant_id,
        provider=inst.provider,
        display_name=inst.display_name,
        workspace_id=inst.workspace_id,
        bot_app_id=inst.bot_app_id,
        has_bot_token=bool(inst.encrypted_bot_token),
        has_signing_secret=bool(inst.encrypted_signing_secret),
        verify_token=inst.verify_token,
        default_channel_id=inst.default_channel_id,
        default_widget_key_id=inst.default_widget_key_id,
        service_url=inst.service_url,
        config_json=inst.config_json,
        enabled=bool(inst.enabled),
        created_by_user_id=inst.created_by_user_id,
        created_at=inst.created_at,
        updated_at=inst.updated_at,
    )


def _find_installation(
    db: Session,
    *,
    provider: str,
    workspace_id: Optional[str] = None,
    installation_id: Optional[int] = None,
) -> models.ChannelInstallation:
    q = db.query(models.ChannelInstallation).filter(
        models.ChannelInstallation.provider == provider,
        models.ChannelInstallation.enabled.is_(True),
    )
    inst = None
    if installation_id is not None:
        inst = q.filter(models.ChannelInstallation.id == installation_id).first()
    elif workspace_id:
        inst = q.filter(models.ChannelInstallation.workspace_id == str(workspace_id)).first()
    if inst is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "installation_not_found", "message": f"Active {provider} installation not found."},
        )
    return inst


def _parse_slack_payload(raw_body: bytes, content_type: str) -> Dict[str, Any]:
    ct = (content_type or "").lower()
    if "application/x-www-form-urlencoded" in ct:
        parsed = urllib.parse.parse_qs(raw_body.decode("utf-8", errors="replace"), keep_blank_values=True)
        if "payload" in parsed and parsed["payload"]:
            return json.loads(parsed["payload"][0])
        return {k: v[0] for k, v in parsed.items() if v}
    try:
        return json.loads(raw_body.decode("utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.") from exc


# ── Signed Webhook Ingress ────────────────────────────────────────────────────


@router.post("/slack/events")
async def slack_events_webhook(
    request: Request,
    installation_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    payload = _parse_slack_payload(raw_body, request.headers.get("content-type", ""))
    workspace_id = payload.get("team_id") or (payload.get("authorizations") or [{}])[0].get("team_id")
    inst = _find_installation(db, provider="slack", workspace_id=workspace_id, installation_id=installation_id)
    try:
        res = slack_adapter.handle_slack_event(
            db,
            installation=inst,
            payload=payload,
            raw_body=raw_body,
            timestamp=request.headers.get("x-slack-request-timestamp"),
            signature=request.headers.get("x-slack-signature"),
        )
        return JSONResponse(status_code=200, content=res)
    except ChannelError as exc:
        _raise_http(exc)


@router.post("/slack/interactions")
async def slack_interactions_webhook(
    request: Request,
    installation_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    payload = _parse_slack_payload(raw_body, request.headers.get("content-type", ""))
    team = payload.get("team") or {}
    workspace_id = team.get("id") or payload.get("team_id")
    inst = _find_installation(db, provider="slack", workspace_id=workspace_id, installation_id=installation_id)
    try:
        res = slack_adapter.handle_slack_interaction(
            db,
            installation=inst,
            payload=payload,
            raw_body=raw_body,
            timestamp=request.headers.get("x-slack-request-timestamp"),
            signature=request.headers.get("x-slack-signature"),
        )
        return JSONResponse(status_code=200, content=res)
    except ChannelError as exc:
        _raise_http(exc)


@router.post("/teams/messages")
async def teams_messages_webhook(
    request: Request,
    installation_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    try:
        activity = json.loads(raw_body.decode("utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON activity.") from exc
    tenant_obj = (activity.get("channelData") or {}).get("tenant") or {}
    workspace_id = tenant_obj.get("id") or (activity.get("conversation") or {}).get("tenantId")
    inst = _find_installation(db, provider="teams", workspace_id=workspace_id, installation_id=installation_id)
    try:
        res = teams_adapter.handle_teams_activity(
            db,
            installation=inst,
            activity=activity,
            auth_header=request.headers.get("authorization"),
        )
        return JSONResponse(status_code=200, content=res)
    except ChannelError as exc:
        _raise_http(exc)


@router.get("/whatsapp/webhook")
def whatsapp_webhook_verify(
    hub_mode: Optional[str] = Query(default=None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(default=None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(default=None, alias="hub.challenge"),
    db: Session = Depends(get_db),
):
    try:
        challenge = whatsapp_adapter.verify_meta_challenge(
            db,
            hub_mode=hub_mode,
            hub_verify_token=hub_verify_token,
            hub_challenge=hub_challenge,
        )
        return PlainTextResponse(content=challenge, status_code=200)
    except ChannelError as exc:
        _raise_http(exc)


@router.post("/whatsapp/webhook")
async def whatsapp_webhook_ingest(
    request: Request,
    installation_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.") from exc

    phone_number_id: Optional[str] = None
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            meta = ((change.get("value") or {}).get("metadata") or {})
            if meta.get("phone_number_id"):
                phone_number_id = str(meta["phone_number_id"])
                break
        if phone_number_id:
            break

    inst = _find_installation(
        db,
        provider="whatsapp",
        workspace_id=phone_number_id,
        installation_id=installation_id,
    )
    try:
        res = whatsapp_adapter.handle_whatsapp_webhook(
            db,
            installation=inst,
            payload=payload,
            raw_body=raw_body,
            signature_header=request.headers.get("x-hub-signature-256"),
        )
        return JSONResponse(status_code=200, content=res)
    except ChannelError as exc:
        _raise_http(exc)


# ── Tenant Admin CRUD ─────────────────────────────────────────────────────────


@router.get("/installations", response_model=List[schemas.ChannelInstallationOut])
def list_channel_installations(
    provider: Optional[str] = Query(default=None),
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    q = db.query(models.ChannelInstallation).filter(
        models.ChannelInstallation.tenant_id == current_user.tenant_id
    )
    if provider:
        q = q.filter(models.ChannelInstallation.provider == provider)
    return [_to_installation_out(i) for i in q.order_by(models.ChannelInstallation.id.desc()).all()]


@router.post("/installations", response_model=schemas.ChannelInstallationOut, status_code=201)
def create_channel_installation(
    payload: schemas.ChannelInstallationCreate,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    inst = models.ChannelInstallation(
        tenant_id=current_user.tenant_id,
        provider=payload.provider,
        display_name=payload.display_name,
        workspace_id=payload.workspace_id,
        bot_app_id=payload.bot_app_id,
        encrypted_bot_token=encrypt_channel_secret(payload.bot_token),
        encrypted_signing_secret=encrypt_channel_secret(payload.signing_secret),
        verify_token=payload.verify_token,
        default_channel_id=payload.default_channel_id,
        default_widget_key_id=payload.default_widget_key_id,
        service_url=payload.service_url,
        config_json=payload.config_json,
        enabled=payload.enabled,
        created_by_user_id=current_user.id,
    )
    db.add(inst)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Channel installation already exists for this workspace.") from exc
    db.refresh(inst)
    return _to_installation_out(inst)


@router.put("/installations/{installation_id}", response_model=schemas.ChannelInstallationOut)
def update_channel_installation(
    installation_id: int,
    payload: schemas.ChannelInstallationUpdate,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    inst = (
        db.query(models.ChannelInstallation)
        .filter(
            models.ChannelInstallation.id == installation_id,
            models.ChannelInstallation.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if inst is None:
        raise HTTPException(status_code=404, detail="Channel installation not found.")
    data = payload.model_dump(exclude_unset=True)
    if "bot_token" in data:
        inst.encrypted_bot_token = encrypt_channel_secret(data.pop("bot_token"))
    if "signing_secret" in data:
        inst.encrypted_signing_secret = encrypt_channel_secret(data.pop("signing_secret"))
    for k, v in data.items():
        setattr(inst, k, v)
    db.commit()
    db.refresh(inst)
    return _to_installation_out(inst)


@router.delete("/installations/{installation_id}")
def delete_channel_installation(
    installation_id: int,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    inst = (
        db.query(models.ChannelInstallation)
        .filter(
            models.ChannelInstallation.id == installation_id,
            models.ChannelInstallation.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if inst is None:
        raise HTTPException(status_code=404, detail="Channel installation not found.")
    db.delete(inst)
    db.commit()
    return {"ok": True, "deleted_id": installation_id}


@router.get("/bindings", response_model=List[schemas.ChannelUserBindingOut])
def list_channel_bindings(
    provider: Optional[str] = Query(default=None),
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    q = db.query(models.ChannelUserBinding).filter(
        models.ChannelUserBinding.tenant_id == current_user.tenant_id
    )
    if provider:
        q = q.filter(models.ChannelUserBinding.provider == provider)
    return q.order_by(models.ChannelUserBinding.id.desc()).all()


@router.post("/bindings", response_model=schemas.ChannelUserBindingOut, status_code=201)
def create_channel_binding(
    payload: schemas.ChannelUserBindingCreate,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    target_user = (
        db.query(models.User)
        .filter(
            models.User.id == payload.user_id,
            models.User.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if target_user is None:
        raise HTTPException(status_code=404, detail="Target user not found in this tenant.")
    binding = models.ChannelUserBinding(
        tenant_id=current_user.tenant_id,
        installation_id=payload.installation_id,
        provider=payload.provider,
        external_user_id=payload.external_user_id,
        external_email=payload.external_email,
        user_id=target_user.id,
        verified_via=payload.verified_via,
        is_active=payload.is_active,
    )
    db.add(binding)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Binding already exists for this external user.") from exc
    db.refresh(binding)
    return binding


@router.delete("/bindings/{binding_id}")
def delete_channel_binding(
    binding_id: int,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    binding = (
        db.query(models.ChannelUserBinding)
        .filter(
            models.ChannelUserBinding.id == binding_id,
            models.ChannelUserBinding.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if binding is None:
        raise HTTPException(status_code=404, detail="Channel binding not found.")
    db.delete(binding)
    db.commit()
    return {"ok": True, "deleted_id": binding_id}
