from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
import models, schemas
from database import get_db
from dependencies import get_current_user, require_key_manager
import uuid
import string
import random
import secrets
from datetime import datetime, timezone, timedelta

router = APIRouter(prefix="/api/keys", tags=["api_keys"])

def generate_public_widget_key():
    # Format: pk_live_[32 hex chars]
    return f"pk_live_{secrets.token_hex(16)}"


# -------------------------------------------------------------
# Standalone Widget Publishable Keys (Phase 2)
# -------------------------------------------------------------

@router.get("/widget", response_model=List[schemas.WidgetKeyResponse])
def get_widget_keys(
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
    return db.query(models.WidgetKey).filter(models.WidgetKey.tenant_id == current_user.tenant_id).all()

@router.post("/widget", response_model=schemas.WidgetKeyResponse)
def create_widget_key(
    key_data: schemas.WidgetKeyCreate,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    if not key_data.allowed_origins:
        raise HTTPException(status_code=400, detail="allowed_origins cannot be empty")
    for o in key_data.allowed_origins:
        if o == "*":
            raise HTTPException(status_code=400, detail="Wildcard origins ('*') are strictly disallowed")

    # Strict Tenant Scoping: Verify any assigned database IDs belong to the current tenant
    if key_data.allowed_database_ids:
        valid_db_count = db.query(models.DatabaseConnection.id).filter(
            models.DatabaseConnection.id.in_(key_data.allowed_database_ids),
            models.DatabaseConnection.tenant_id == current_user.tenant_id
        ).count()
        if valid_db_count != len(set(key_data.allowed_database_ids)):
            raise HTTPException(status_code=404, detail="Database connection not found")

    new_key = models.WidgetKey(
        tenant_id=current_user.tenant_id,
        public_key=generate_public_widget_key(),
        name=key_data.name,
        allowed_origins=key_data.allowed_origins,
        enabled=True,
        monthly_message_cap=key_data.monthly_message_cap or 1000,
        allow_sql=key_data.allow_sql or False,
        allow_connector_tools=bool(key_data.allow_connector_tools),
        allowed_database_ids=key_data.allowed_database_ids or [],
        allowed_tables=key_data.allowed_tables or []
    )
    db.add(new_key)
    db.flush()
    # FE-2: curated public answers (managed public FAQ) reach every widget key.
    from services.knowledge_gap_service import bind_public_faq_to_widget_key
    bind_public_faq_to_widget_key(db, new_key)
    db.commit()
    db.refresh(new_key)
    return new_key

@router.put("/widget/{key_id}", response_model=schemas.WidgetKeyResponse)
def update_widget_key(
    key_id: int,
    key_data: schemas.WidgetKeyUpdate,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    widget_key = db.query(models.WidgetKey).filter(
        models.WidgetKey.id == key_id,
        models.WidgetKey.tenant_id == current_user.tenant_id
    ).first()

    if not widget_key:
        raise HTTPException(status_code=404, detail="Widget key not found")

    if key_data.name is not None:
        widget_key.name = key_data.name
    if key_data.allowed_origins is not None:
        for o in key_data.allowed_origins:
            if o == "*":
                raise HTTPException(status_code=400, detail="Wildcard origins ('*') are strictly disallowed")
        widget_key.allowed_origins = key_data.allowed_origins
    if key_data.enabled is not None:
        widget_key.enabled = key_data.enabled
    if key_data.monthly_message_cap is not None:
        widget_key.monthly_message_cap = key_data.monthly_message_cap
    if key_data.allow_sql is not None:
        widget_key.allow_sql = key_data.allow_sql
    if key_data.allow_connector_tools is not None:
        widget_key.allow_connector_tools = key_data.allow_connector_tools
    if key_data.allowed_database_ids is not None:
        if key_data.allowed_database_ids:
            valid_db_count = db.query(models.DatabaseConnection.id).filter(
                models.DatabaseConnection.id.in_(key_data.allowed_database_ids),
                models.DatabaseConnection.tenant_id == current_user.tenant_id
            ).count()
            if valid_db_count != len(set(key_data.allowed_database_ids)):
                raise HTTPException(status_code=404, detail="Database connection not found")
        widget_key.allowed_database_ids = key_data.allowed_database_ids
    if key_data.allowed_tables is not None:
        widget_key.allowed_tables = key_data.allowed_tables

    db.commit()
    db.refresh(widget_key)
    return widget_key


# -------------------------------------------------------------
# A widget's own look (independent full copy of the organization look)
# -------------------------------------------------------------

def _owned_widget_key(db: Session, current_user: models.User, key_id: int) -> models.WidgetKey:
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
    widget_key = db.query(models.WidgetKey).filter(
        models.WidgetKey.id == key_id,
        models.WidgetKey.tenant_id == current_user.tenant_id,
    ).first()
    if not widget_key:
        raise HTTPException(status_code=404, detail="Widget key not found")
    return widget_key


def _key_appearance_response(db: Session, widget_key: models.WidgetKey) -> schemas.WidgetKeyAppearanceResponse:
    from services import widget_appearance_service

    cfg = db.query(models.ChatbotConfig).filter(
        models.ChatbotConfig.tenant_id == widget_key.tenant_id
    ).first()
    texts = widget_appearance_service.effective_texts(cfg, widget_key)
    return schemas.WidgetKeyAppearanceResponse(
        widget_key_id=widget_key.id,
        uses_own_look=widget_key.uses_own_look,
        appearance=widget_appearance_service.effective_appearance(
            db, cfg, widget_key.tenant_id, widget_key=widget_key
        ),
        widget_title=texts["widget_title"],
        greeting_message=texts["greeting_message"],
        can_remove_branding=widget_appearance_service.can_remove_branding(db, widget_key.tenant_id),
    )


@router.get("/widget/{key_id}/appearance", response_model=schemas.WidgetKeyAppearanceResponse)
def get_widget_key_appearance(
    key_id: int,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db),
):
    """The look this widget renders: its own copy, or the organization's while it has none."""
    return _key_appearance_response(db, _owned_widget_key(db, current_user, key_id))


@router.put("/widget/{key_id}/appearance", response_model=schemas.WidgetKeyAppearanceResponse)
def set_widget_key_appearance(
    key_id: int,
    payload: schemas.WidgetKeyAppearanceUpdate,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db),
):
    """Give this widget its own look, title and greeting. Organization changes no longer reach it."""
    from services import widget_appearance_service

    widget_key = _owned_widget_key(db, current_user, key_id)
    widget_appearance_service.assert_branding_allowed(db, current_user.tenant_id, payload.appearance)
    widget_key.appearance_json = payload.appearance.model_dump(mode="json")
    widget_key.widget_title = payload.widget_title
    widget_key.greeting_message = payload.greeting_message
    db.commit()
    db.refresh(widget_key)
    return _key_appearance_response(db, widget_key)


@router.delete("/widget/{key_id}/appearance", response_model=schemas.WidgetKeyAppearanceResponse)
def clear_widget_key_appearance(
    key_id: int,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db),
):
    """Drop this widget's own look so it follows the organization look again."""
    widget_key = _owned_widget_key(db, current_user, key_id)
    widget_key.appearance_json = None
    widget_key.widget_title = None
    widget_key.greeting_message = None
    db.commit()
    db.refresh(widget_key)
    return _key_appearance_response(db, widget_key)

@router.post("/widget/{key_id}/preview-session", response_model=schemas.WidgetSessionResponse)
def create_widget_preview_session(
    key_id: int,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db)
):
    """Mint a short-lived widget session for the dashboard's sandboxed live preview.

    The preview runs in a srcdoc iframe without allow-same-origin, so it has an opaque
    origin and cannot pass the public /api/widget/session origin check. Instead the
    authenticated dashboard mints a token bound to the "null" origin and marked as a
    preview; widget routes accept it only from that origin (is_session_origin_allowed).
    """
    from dependencies import assert_tenant_active
    from services.widget_session_service import (
        PREVIEW_ORIGIN,
        PREVIEW_SESSION_MINUTES,
        create_widget_session_token,
    )

    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
    widget_key = db.query(models.WidgetKey).filter(
        models.WidgetKey.id == key_id,
        models.WidgetKey.tenant_id == current_user.tenant_id
    ).first()
    if not widget_key:
        raise HTTPException(status_code=404, detail="Widget key not found")
    if not widget_key.enabled:
        raise HTTPException(status_code=403, detail="Widget key is disabled or revoked")
    assert_tenant_active(db, widget_key.tenant_id)

    conv = models.Conversation(
        tenant_id=widget_key.tenant_id,
        title="Widget Preview",
        platform="widget"
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)

    visitor_id = f"preview-{secrets.token_hex(12)}"
    token = create_widget_session_token(
        tenant_id=widget_key.tenant_id,
        public_key=widget_key.public_key,
        origin=PREVIEW_ORIGIN,
        conversation_id=int(conv.id),
        widget_key_id=widget_key.id,
        visitor_id=visitor_id,
        allow_sql=bool(widget_key.allow_sql),
        expires_minutes=PREVIEW_SESSION_MINUTES,
        preview=True,
    )
    return schemas.WidgetSessionResponse(
        session_token=token,
        token=token,
        expires_in=PREVIEW_SESSION_MINUTES * 60,
        tenant_id=widget_key.tenant_id,
        conversation_id=int(conv.id),
        visitor_id=visitor_id,
        continuity_token=None,
    )

@router.post("/widget/{key_id}/rotate", response_model=schemas.WidgetKeyRotateResponse)
def rotate_widget_key(
    key_id: int,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    widget_key = db.query(models.WidgetKey).filter(
        models.WidgetKey.id == key_id,
        models.WidgetKey.tenant_id == current_user.tenant_id
    ).first()

    if not widget_key:
        raise HTTPException(status_code=404, detail="Widget key not found")

    now = datetime.now(timezone.utc)
    old_key = widget_key.public_key
    new_key = generate_public_widget_key()

    widget_key.previous_key = old_key
    widget_key.previous_key_expires_at = now + timedelta(hours=24)
    widget_key.public_key = new_key
    widget_key.enabled = True

    db.commit()
    db.refresh(widget_key)

    return schemas.WidgetKeyRotateResponse(
        id=widget_key.id,
        new_key=widget_key.public_key,
        previous_key=widget_key.previous_key,
        previous_key_expires_at=widget_key.previous_key_expires_at,
        message="Widget key rotated successfully. Previous key will remain valid for 24 hours."
    )

@router.put("/widget/{key_id}/revoke", response_model=schemas.WidgetKeyResponse)
def revoke_widget_key(
    key_id: int,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    widget_key = db.query(models.WidgetKey).filter(
        models.WidgetKey.id == key_id,
        models.WidgetKey.tenant_id == current_user.tenant_id
    ).first()

    if not widget_key:
        raise HTTPException(status_code=404, detail="Widget key not found")

    widget_key.enabled = False
    widget_key.previous_key_expires_at = None
    db.commit()
    db.refresh(widget_key)
    return widget_key

@router.delete("/widget/{key_id}")
def delete_widget_key(
    key_id: int,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    widget_key = db.query(models.WidgetKey).filter(
        models.WidgetKey.id == key_id,
        models.WidgetKey.tenant_id == current_user.tenant_id
    ).first()

    if not widget_key:
        raise HTTPException(status_code=404, detail="Widget key not found")

    db.query(models.QueryLog).filter(models.QueryLog.widget_key_id == widget_key.id).update(
        {"widget_key_id": None}, synchronize_session=False
    )
    db.delete(widget_key)
    db.commit()
    return {"message": "Widget key deleted successfully"}


@router.get("/widget/{key_id}/documents", response_model=schemas.WidgetKeyDocumentResponse)
def get_widget_key_documents(
    key_id: int,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    widget_key = db.query(models.WidgetKey).filter(
        models.WidgetKey.id == key_id,
        models.WidgetKey.tenant_id == current_user.tenant_id
    ).first()
    if not widget_key:
        raise HTTPException(status_code=404, detail="Widget key not found")

    docs = db.query(models.WidgetKeyDocument.document_id).join(
        models.Document, models.WidgetKeyDocument.document_id == models.Document.id
    ).filter(
        models.WidgetKeyDocument.widget_key_id == key_id,
        models.Document.is_deleted == False
    ).all()
    return schemas.WidgetKeyDocumentResponse(
        widget_key_id=key_id,
        published_document_ids=[d[0] for d in docs]
    )


@router.post("/widget/{key_id}/documents", response_model=schemas.WidgetKeyDocumentResponse)
def assign_widget_key_documents(
    key_id: int,
    assign_req: schemas.WidgetKeyDocumentAssignRequest,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    widget_key = db.query(models.WidgetKey).filter(
        models.WidgetKey.id == key_id,
        models.WidgetKey.tenant_id == current_user.tenant_id
    ).first()
    if not widget_key:
        raise HTTPException(status_code=404, detail="Widget key not found")

    target_ids = list(assign_req.document_ids or [])
    if assign_req.document_id is not None and assign_req.document_id not in target_ids:
        target_ids.append(assign_req.document_id)

    if not target_ids:
        raise HTTPException(
            status_code=400,
            detail="No document IDs provided to assign"
        )

    tenant_docs = db.query(models.Document.id).filter(
        models.Document.id.in_(target_ids),
        models.Document.tenant_id == current_user.tenant_id,
        models.Document.is_deleted == False,
    ).all()
    valid_doc_ids = {d[0] for d in tenant_docs}

    from services.knowledge_gap_service import is_managed_internal_faq

    for doc_id in target_ids:
        if doc_id not in valid_doc_ids:
            raise HTTPException(
                status_code=400,
                detail=f"Document ID {doc_id} does not belong to your tenant or does not exist"
            )
        # FE-2: internal-only curated answers must never reach the public widget.
        if is_managed_internal_faq(db, current_user.tenant_id, doc_id):
            raise HTTPException(
                status_code=400,
                detail="The internal FAQ holds internal-only answers and cannot be published to a widget"
            )
        existing = db.query(models.WidgetKeyDocument).filter(
            models.WidgetKeyDocument.widget_key_id == key_id,
            models.WidgetKeyDocument.document_id == doc_id
        ).first()
        if not existing:
            assoc = models.WidgetKeyDocument(
                widget_key_id=key_id,
                document_id=doc_id
            )
            db.add(assoc)

    db.commit()
    try:
        from services.llm_cache_service import llm_cache
        llm_cache.bump_tenant_doc_epoch(current_user.tenant_id)
    except Exception:
        pass

    docs = db.query(models.WidgetKeyDocument.document_id).join(
        models.Document, models.WidgetKeyDocument.document_id == models.Document.id
    ).filter(
        models.WidgetKeyDocument.widget_key_id == key_id,
        models.Document.is_deleted == False
    ).all()
    return schemas.WidgetKeyDocumentResponse(
        widget_key_id=key_id,
        published_document_ids=[d[0] for d in docs]
    )


@router.delete("/widget/{key_id}/documents")
def unpublish_all_widget_key_documents(
    key_id: int,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    widget_key = db.query(models.WidgetKey).filter(
        models.WidgetKey.id == key_id,
        models.WidgetKey.tenant_id == current_user.tenant_id
    ).first()
    if not widget_key:
        raise HTTPException(status_code=404, detail="Widget key not found")

    deleted_count = db.query(models.WidgetKeyDocument).filter(
        models.WidgetKeyDocument.widget_key_id == key_id
    ).delete(synchronize_session=False)
    db.commit()
    try:
        from services.llm_cache_service import llm_cache
        llm_cache.bump_tenant_doc_epoch(current_user.tenant_id)
    except Exception:
        pass

    return {"message": f"Unpublished {deleted_count} documents from widget key {key_id}", "deleted_count": deleted_count}


@router.delete("/widget/{key_id}/documents/{document_id}")
def unpublish_widget_key_document(
    key_id: int,
    document_id: int,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    widget_key = db.query(models.WidgetKey).filter(
        models.WidgetKey.id == key_id,
        models.WidgetKey.tenant_id == current_user.tenant_id
    ).first()
    if not widget_key:
        raise HTTPException(status_code=404, detail="Widget key not found")

    assoc = db.query(models.WidgetKeyDocument).filter(
        models.WidgetKeyDocument.widget_key_id == key_id,
        models.WidgetKeyDocument.document_id == document_id
    ).first()
    if assoc:
        db.delete(assoc)
        db.commit()
        try:
            from services.llm_cache_service import llm_cache
            llm_cache.bump_tenant_doc_epoch(current_user.tenant_id)
        except Exception:
            pass

    return {"message": f"Document {document_id} unpublished from widget key {key_id}"}


