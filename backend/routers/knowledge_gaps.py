"""
Knowledge Gap triage and closed-loop resolution API (Phase FE-2).

Reads are tenant-scoped via ``get_current_user``. Mutations require
``require_source_manager``. Another tenant's gap id is indistinguishable from a
missing one (404). Gap text is PII-scrubbed at capture time; answers are scrubbed
again before they are published to the managed FAQ document.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user, require_source_manager
from services import knowledge_gap_service as svc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/knowledge-gaps", tags=["Knowledge Gaps"])


def _tenant_id(user: models.User) -> int:
    if not user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
    return user.tenant_id


def _get_gap(db: Session, tenant_id: int, gap_id: int) -> models.KnowledgeGap:
    gap = db.query(models.KnowledgeGap).filter(
        models.KnowledgeGap.id == gap_id,
        models.KnowledgeGap.tenant_id == tenant_id,
    ).first()
    if gap is None:
        raise HTTPException(status_code=404, detail="Knowledge gap not found")
    return gap


@router.get("", response_model=schemas.KnowledgeGapListResponse)
def list_knowledge_gaps(
    status_filter: Optional[schemas.KnowledgeGapStatus] = Query(default="open", alias="status"),
    source_channel: Optional[schemas.KnowledgeGapChannel] = Query(default=None),
    visibility: Optional[schemas.KnowledgeGapVisibility] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _tenant_id(current_user)
    query = db.query(models.KnowledgeGap).filter(models.KnowledgeGap.tenant_id == tenant_id)
    if status_filter:
        query = query.filter(models.KnowledgeGap.status == status_filter)
    if source_channel:
        query = query.filter(models.KnowledgeGap.source_channel == source_channel)
    if visibility:
        query = query.filter(models.KnowledgeGap.visibility == visibility)
    total = query.count()
    items = (
        query.order_by(
            models.KnowledgeGap.occurrence_count.desc(),
            models.KnowledgeGap.last_seen_at.desc(),
            models.KnowledgeGap.id.desc(),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )
    return schemas.KnowledgeGapListResponse(items=items, total=total, limit=limit, offset=offset)


@router.post("/{gap_id}/dismiss", response_model=schemas.KnowledgeGapResponse)
def dismiss_knowledge_gap(
    gap_id: int,
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db),
):
    gap = _get_gap(db, _tenant_id(current_user), gap_id)
    if gap.status == "resolved":
        raise HTTPException(status_code=409, detail="Knowledge gap is already resolved")
    gap.status = "dismissed"
    db.commit()
    db.refresh(gap)
    return gap


@router.patch("/{gap_id}/visibility", response_model=schemas.KnowledgeGapResponse)
def update_knowledge_gap_visibility(
    gap_id: int,
    payload: schemas.KnowledgeGapVisibilityUpdate,
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db),
):
    gap = _get_gap(db, _tenant_id(current_user), gap_id)
    if gap.status != "open":
        raise HTTPException(status_code=409, detail="Only open knowledge gaps can change visibility")
    gap.visibility = payload.visibility
    db.commit()
    db.refresh(gap)
    return gap


@router.post("/{gap_id}/resolve", response_model=schemas.KnowledgeGapResolveResponse)
def resolve_knowledge_gap(
    gap_id: int,
    payload: schemas.KnowledgeGapResolveRequest,
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db),
):
    gap = _get_gap(db, _tenant_id(current_user), gap_id)
    if gap.status != "open":
        raise HTTPException(status_code=409, detail=f"Knowledge gap is already {gap.status}")
    try:
        result = svc.resolve_gap_to_kb(
            db,
            gap,
            payload.answer_markdown,
            payload.visibility,
            current_user,
            question_override=payload.question_override,
        )
    except svc.GapAlreadyClosed as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Knowledge gap is already {exc}")
    except ValueError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="A non-blank answer is required")
    except Exception as exc:
        db.rollback()
        logger.warning("knowledge gap resolve failed: %s", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Failed to publish the answer to the knowledge base")

    gap = _get_gap(db, gap.tenant_id, gap_id)
    return schemas.KnowledgeGapResolveResponse(
        gap=gap,
        document_id=result["document_id"],
        index_status=result["index_status"],
    )
