"""Router for Evidence Explorer (NR-4.1-B)."""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user

router = APIRouter(prefix="/api/evidence", tags=["Evidence Explorer"])

NOT_CHECKED_STATUS = "not_checked"


def _extract_grounding(msg: models.Message) -> Dict[str, Any]:
    """Return grounding payload from msg.grounding_data or metadata_json fallback."""
    if isinstance(msg.grounding_data, dict):
        return msg.grounding_data
    meta = msg.metadata_json if isinstance(msg.metadata_json, dict) else {}
    grounding = meta.get("grounding")
    return grounding if isinstance(grounding, dict) else {}


def _find_preceding_user_query(db: Session, msg: models.Message) -> str:
    """Find the most recent user message before this assistant message in the conversation."""
    user_msg = (
        db.query(models.Message)
        .filter(
            models.Message.conversation_id == msg.conversation_id,
            models.Message.sender_role == "user",
            models.Message.id < msg.id,
        )
        .order_by(models.Message.id.desc())
        .first()
    )
    return user_msg.content if user_msg else ""


def _build_summary(
    msg: models.Message,
    conv_title: Optional[str],
    user_query: str,
) -> schemas.EvidenceItemSummary:
    meta = msg.metadata_json if isinstance(msg.metadata_json, dict) else {}
    grounding = _extract_grounding(msg)
    sources = meta.get("sources") or []
    sql_data = meta.get("sql_data")
    sql_agent = meta.get("sql_agent")

    # Answers that never went through grounding (conversational, guardrail refusals,
    # older messages) are "not_checked", a real filterable status instead of "Unknown".
    raw_status = grounding.get("status") or grounding.get("grounding_status") or NOT_CHECKED_STATUS
    raw_conf = grounding.get("confidence")
    if raw_conf is None:
        raw_conf = grounding.get("grounding_confidence")
    raw_cov = grounding.get("coverage_ratio")
    if raw_cov is None:
        raw_cov = grounding.get("claim_coverage_ratio")

    answer_text = msg.content or ""
    preview = answer_text[:220] + ("..." if len(answer_text) > 220 else "")

    return schemas.EvidenceItemSummary(
        message_id=msg.id,
        conversation_id=msg.conversation_id,
        conversation_title=conv_title,
        query=user_query,
        answer_preview=preview,
        query_type=msg.query_type or "rag",
        grounding_status=raw_status,
        grounding_confidence=float(raw_conf) if raw_conf is not None else None,
        claim_coverage_ratio=float(raw_cov) if raw_cov is not None else None,
        source_count=len(sources) if isinstance(sources, list) else 0,
        has_sql=bool(sql_data or sql_agent),
        created_at=msg.created_at,
    )


@router.get("", response_model=schemas.EvidenceListResponse)
def list_evidence(
    grounding_status: Optional[str] = Query(None, description="Filter by grounding status"),
    query_type: Optional[str] = Query(None, description="Filter by query_type (rag, sql, hybrid, chat)"),
    search: Optional[str] = Query(None, description="Search query or answer text"),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List tenant-scoped assistant messages with evidence and grounding metadata."""
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    q = (
        db.query(models.Message, models.Conversation.title)
        .join(models.Conversation, models.Message.conversation_id == models.Conversation.id)
        .filter(
            models.Conversation.tenant_id == current_user.tenant_id,
            models.Message.sender_role == "assistant",
        )
        .order_by(models.Message.created_at.desc(), models.Message.id.desc())
    )

    if query_type:
        q = q.filter(models.Message.query_type == query_type)

    rows = q.all()

    filtered: List[schemas.EvidenceItemSummary] = []
    search_lower = search.strip().lower() if search and search.strip() else None

    for msg, conv_title in rows:
        user_query = _find_preceding_user_query(db, msg)
        summary = _build_summary(msg, conv_title, user_query)

        if grounding_status and summary.grounding_status != grounding_status:
            continue
        if search_lower:
            haystack = f"{user_query} {msg.content or ''} {conv_title or ''}".lower()
            if search_lower not in haystack:
                continue
        filtered.append(summary)

    total = len(filtered)
    page = filtered[offset : offset + limit]

    return schemas.EvidenceListResponse(
        items=page,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{message_id}", response_model=schemas.EvidenceDetail)
def get_evidence_detail(
    message_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve full evidence, claims, sources, and SQL lineage for a single assistant message."""
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    row = (
        db.query(models.Message, models.Conversation.title)
        .join(models.Conversation, models.Message.conversation_id == models.Conversation.id)
        .filter(
            models.Message.id == message_id,
            models.Conversation.tenant_id == current_user.tenant_id,
            models.Message.sender_role == "assistant",
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Evidence record not found")

    msg, conv_title = row
    user_query = _find_preceding_user_query(db, msg)
    summary = _build_summary(msg, conv_title, user_query)
    meta = msg.metadata_json if isinstance(msg.metadata_json, dict) else {}
    grounding = _extract_grounding(msg)
    sources = meta.get("sources") or []

    return schemas.EvidenceDetail(
        **summary.model_dump(),
        answer=msg.content or "",
        sources=sources if isinstance(sources, list) else [],
        grounding_data=grounding if grounding else None,
        sql_data=meta.get("sql_data") if isinstance(meta.get("sql_data"), dict) else None,
        sql_agent=meta.get("sql_agent") if isinstance(meta.get("sql_agent"), dict) else None,
        engine_trace=meta.get("engine_trace") if isinstance(meta.get("engine_trace"), dict) else None,
    )
