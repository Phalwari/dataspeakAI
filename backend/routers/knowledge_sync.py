"""FastAPI router for SI-5 Live Knowledge Sync sources & webhook triggers."""

from __future__ import annotations

import hashlib
import hmac
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user, require_source_manager
from services.knowledge_sync.adapters.base_adapter import validate_adapter_url
from services.knowledge_sync.orchestrator import (
    KnowledgeSyncOrchestrator,
    decrypt_source_credentials,
    encrypt_source_credentials,
)

router = APIRouter(prefix="/api/knowledge-sync", tags=["knowledge-sync"])


def _to_response(conn: models.KnowledgeSourceConnection) -> schemas.KnowledgeSourceResponse:
    return schemas.KnowledgeSourceResponse(
        id=conn.id,
        tenant_id=conn.tenant_id,
        provider=conn.provider,
        display_name=conn.display_name,
        external_workspace_id=conn.external_workspace_id,
        has_credentials=bool(conn.encrypted_credentials_json),
        config_json=conn.config_json,
        delta_cursor=conn.delta_cursor,
        sync_status=conn.sync_status,
        last_synced_at=conn.last_synced_at,
        last_error=conn.last_error,
        documents_synced_count=conn.documents_synced_count,
        enabled=bool(conn.enabled),
        created_by_user_id=conn.created_by_user_id,
        created_at=conn.created_at,
        updated_at=conn.updated_at,
    )


@router.get("/sources", response_model=List[schemas.KnowledgeSourceResponse])
def list_knowledge_sources(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(models.KnowledgeSourceConnection)
        .filter(models.KnowledgeSourceConnection.tenant_id == current_user.tenant_id)
        .order_by(models.KnowledgeSourceConnection.created_at.desc())
        .all()
    )
    return [_to_response(r) for r in rows]


@router.post("/sources", response_model=schemas.KnowledgeSourceResponse, status_code=201)
def create_knowledge_source(
    payload: schemas.KnowledgeSourceCreate,
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db),
):
    cfg = dict(payload.config_json or {})
    for url_key in ("base_url", "endpoint_url"):
        if cfg.get(url_key):
            try:
                validate_adapter_url(str(cfg[url_key]))
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Invalid {url_key}: {exc}") from exc

    conn = models.KnowledgeSourceConnection(
        tenant_id=current_user.tenant_id,
        provider=payload.provider,
        display_name=payload.display_name.strip(),
        external_workspace_id=payload.external_workspace_id,
        encrypted_credentials_json=encrypt_source_credentials(payload.credentials),
        config_json=cfg,
        sync_status="idle",
        enabled=payload.enabled,
        created_by_user_id=current_user.id,
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)
    return _to_response(conn)


@router.delete("/sources/{source_id}")
def delete_knowledge_source(
    source_id: int,
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db),
):
    result = KnowledgeSyncOrchestrator().disconnect_source(
        db,
        tenant_id=current_user.tenant_id,
        connection_id=source_id,
    )
    if result.get("status") == "not_found":
        raise HTTPException(status_code=404, detail="Knowledge source not found.")
    return result


@router.post("/sources/{source_id}/sync", response_model=schemas.KnowledgeSourceSyncResponse)
def trigger_knowledge_source_sync(
    source_id: int,
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db),
):
    conn = (
        db.query(models.KnowledgeSourceConnection)
        .filter(
            models.KnowledgeSourceConnection.id == source_id,
            models.KnowledgeSourceConnection.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if conn is None:
        raise HTTPException(status_code=404, detail="Knowledge source not found.")

    result = KnowledgeSyncOrchestrator().sync_source(db, conn.id)
    return schemas.KnowledgeSourceSyncResponse(**result)


@router.post("/webhooks/{provider}")
async def knowledge_sync_webhook(
    provider: str,
    request: Request,
    source_id: Optional[int] = Query(default=None),
    external_workspace_id: Optional[str] = Query(default=None),
    x_dataspeak_webhook_signature: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(models.KnowledgeSourceConnection).filter(
        models.KnowledgeSourceConnection.provider == provider.strip().lower(),
        models.KnowledgeSourceConnection.enabled == True,  # noqa: E712
    )
    if source_id is not None:
        q = q.filter(models.KnowledgeSourceConnection.id == source_id)
    elif external_workspace_id:
        q = q.filter(models.KnowledgeSourceConnection.external_workspace_id == external_workspace_id)
    else:
        raise HTTPException(status_code=400, detail="source_id or external_workspace_id is required.")

    conn = q.first()
    if conn is None:
        raise HTTPException(status_code=404, detail="Knowledge source not found.")

    creds = decrypt_source_credentials(conn.encrypted_credentials_json)
    secret = str(creds.get("webhook_secret") or "").strip()
    if not secret:
        raise HTTPException(status_code=403, detail="Webhook secret is not configured for this source.")

    raw_body = await request.body()
    expected_sig = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    provided = (x_dataspeak_webhook_signature or "").strip()
    if provided.startswith("sha256="):
        provided = provided[7:]
    if not provided or not hmac.compare_digest(provided, expected_sig):
        raise HTTPException(status_code=401, detail="Invalid webhook signature.")

    payload = await request.json() if raw_body else {}
    return KnowledgeSyncOrchestrator().sync_source(db, conn.id, webhook_payload=payload)
