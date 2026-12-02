"""Feedback capture, provenance recording, reviewer triage, and promotion router (NR-4.2-B-T01..T05)."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user
from models import utc_now
from services.evaluation_service import extract_authorized_provenance, redact_sensitive_text

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


def _require_tenant(user: models.User) -> int:
    if not user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
    return user.tenant_id


def _is_reviewer(user: models.User) -> bool:
    return bool(
        getattr(user, "is_platform_admin", False)
        or getattr(user, "role", "") in ("admin", "owner", "reviewer", "analyst")
    )


@router.post("", response_model=schemas.FeedbackResponse, status_code=201)
def submit_feedback(
    payload: schemas.FeedbackCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Capture categorized user feedback linked to a specific assistant message with sanitized provenance."""
    tenant_id = _require_tenant(current_user)
    if payload.category not in schemas.FEEDBACK_CATEGORIES:
        raise HTTPException(status_code=400, detail=f"Invalid category. Must be one of {schemas.FEEDBACK_CATEGORIES}")

    row = (
        db.query(models.Message, models.Conversation)
        .join(models.Conversation, models.Message.conversation_id == models.Conversation.id)
        .filter(
            models.Message.id == payload.message_id,
            models.Conversation.tenant_id == tenant_id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Message not found")

    msg, conv = row
    prev_user_msg = (
        db.query(models.Message)
        .filter(
            models.Message.conversation_id == conv.id,
            models.Message.id < msg.id,
            models.Message.sender_role == "user",
        )
        .order_by(models.Message.id.desc())
        .first()
    )

    provenance = extract_authorized_provenance(msg, prev_user_msg.content if prev_user_msg else None)

    fb = models.MessageFeedback(
        tenant_id=tenant_id,
        user_id=current_user.id,
        message_id=msg.id,
        conversation_id=conv.id,
        category=payload.category,
        comment=payload.comment,
        user_correction=payload.user_correction,
        provenance_json=provenance,
        status="new",
    )
    db.add(fb)
    db.commit()
    db.refresh(fb)
    return fb


@router.get("", response_model=List[schemas.FeedbackResponse])
def list_feedback_queue(
    status: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    assigned_to_user_id: Optional[int] = Query(None),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List tenant-scoped feedback items for the reviewer triage queue."""
    tenant_id = _require_tenant(current_user)
    q = db.query(models.MessageFeedback).filter(models.MessageFeedback.tenant_id == tenant_id)
    if status:
        q = q.filter(models.MessageFeedback.status == status)
    if category:
        q = q.filter(models.MessageFeedback.category == category)
    if assigned_to_user_id is not None:
        q = q.filter(models.MessageFeedback.assigned_to_user_id == assigned_to_user_id)
    return q.order_by(models.MessageFeedback.created_at.desc(), models.MessageFeedback.id.desc()).all()


@router.patch("/{feedback_id}/triage", response_model=schemas.FeedbackResponse)
def triage_feedback(
    feedback_id: int,
    payload: schemas.FeedbackTriageRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update reviewer ownership, disposition, correction, or duplicate link (NR-4.2-B-T03)."""
    tenant_id = _require_tenant(current_user)
    if not _is_reviewer(current_user):
        raise HTTPException(status_code=403, detail="Reviewer permissions required")
    if payload.status not in schemas.FEEDBACK_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of {schemas.FEEDBACK_STATUSES}")

    fb = (
        db.query(models.MessageFeedback)
        .filter(models.MessageFeedback.id == feedback_id, models.MessageFeedback.tenant_id == tenant_id)
        .first()
    )
    if not fb:
        raise HTTPException(status_code=404, detail="Feedback item not found")

    if payload.duplicate_of_feedback_id is not None:
        if payload.duplicate_of_feedback_id == fb.id:
            raise HTTPException(status_code=400, detail="Feedback cannot be duplicate of itself")
        dup = (
            db.query(models.MessageFeedback)
            .filter(
                models.MessageFeedback.id == payload.duplicate_of_feedback_id,
                models.MessageFeedback.tenant_id == tenant_id,
            )
            .first()
        )
        if not dup:
            raise HTTPException(status_code=404, detail="Duplicate target feedback not found")
        fb.duplicate_of_feedback_id = dup.id

    fb.status = payload.status
    if payload.assigned_to_user_id is not None:
        fb.assigned_to_user_id = payload.assigned_to_user_id
    if payload.disposition_notes is not None:
        fb.disposition_notes = payload.disposition_notes
    if payload.user_correction is not None:
        fb.user_correction = payload.user_correction
    fb.reviewed_at = utc_now()
    fb.updated_at = utc_now()

    db.commit()
    db.refresh(fb)
    return fb


@router.post("/{feedback_id}/promote", response_model=schemas.EvaluationCaseResponse, status_code=201)
def promote_feedback_to_eval(
    feedback_id: int,
    payload: schemas.FeedbackPromoteRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Redact sensitive data and promote a reviewed feedback item into an executable EvaluationCase (NR-4.2-B-T04, T05)."""
    tenant_id = _require_tenant(current_user)
    if not _is_reviewer(current_user):
        raise HTTPException(status_code=403, detail="Reviewer permissions required")

    fb = (
        db.query(models.MessageFeedback)
        .filter(models.MessageFeedback.id == feedback_id, models.MessageFeedback.tenant_id == tenant_id)
        .first()
    )
    if not fb:
        raise HTTPException(status_code=404, detail="Feedback item not found")

    dataset = (
        db.query(models.EvaluationDataset)
        .filter(models.EvaluationDataset.id == payload.dataset_id)
        .first()
    )
    if not dataset:
        raise HTTPException(status_code=404, detail="Evaluation dataset not found")
    if dataset.scope == "tenant" and dataset.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Evaluation dataset not found")
    if dataset.is_frozen:
        raise HTTPException(status_code=400, detail="Cannot add cases to a frozen evaluation dataset")
    if dataset.scope == "shared" and not payload.redact_pii:
        raise HTTPException(status_code=400, detail="Shared evaluation datasets require PII/secret redaction")

    provenance = fb.provenance_json if isinstance(fb.provenance_json, dict) else {}
    raw_query = provenance.get("query_preview") or f"Message #{fb.message_id}"
    raw_answer = payload.expected_answer or fb.user_correction or ""

    redacted_query = redact_sensitive_text(raw_query) if payload.redact_pii else raw_query
    redacted_answer = redact_sensitive_text(raw_answer) if payload.redact_pii else raw_answer
    redacted_sql = redact_sensitive_text(payload.expected_sql) if (payload.expected_sql and payload.redact_pii) else payload.expected_sql

    case = models.EvaluationCase(
        dataset_id=dataset.id,
        source_feedback_id=fb.id,
        tenant_id=None if dataset.scope == "shared" else tenant_id,
        is_redacted=bool(payload.redact_pii),
        redacted_query=redacted_query,
        redacted_context=redact_sensitive_text(fb.comment) if (fb.comment and payload.redact_pii) else fb.comment,
        expected_answer=redacted_answer,
        expected_sql=redacted_sql,
        expected_source_ids_json=payload.expected_source_ids,
        assertions_json=payload.assertions or {"must_abstain": fb.category == "missing_answer"},
    )
    db.add(case)
    fb.status = "promoted"
    fb.reviewed_at = utc_now()
    fb.updated_at = utc_now()
    db.commit()
    db.refresh(case)
    return case
