"""REST API for Governed Action Engine policies, execution, and HITL approvals (SI-3.1-A-T03)."""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user, require_tenant_admin
from services.action_engine import ActionEngineError, GovernedActionEngine, list_all_action_specs
from services.audit_service import record_audit_event
from services.crypto_service import encrypt_secret
from services.oidc_service import validate_fetch_url

router = APIRouter(prefix="/api/actions", tags=["governed-actions"])

_default_engine = GovernedActionEngine()


def get_action_engine() -> GovernedActionEngine:
    return _default_engine


def _raise_http(exc: ActionEngineError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.detail},
    )


def _serialize_policy(row: models.ActionPolicy) -> schemas.ActionPolicyOut:
    return schemas.ActionPolicyOut(
        id=row.id,
        tenant_id=row.tenant_id,
        action_name=row.action_name,
        provider=row.provider,
        mode=row.mode,
        max_auto_amount=row.max_auto_amount,
        min_confidence=row.min_confidence,
        allowed_channels_json=row.allowed_channels_json,
        webhook_url=row.webhook_url,
        enabled=row.enabled,
        has_webhook_secret=bool(row.encrypted_webhook_secret),
        created_by_user_id=row.created_by_user_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _serialize_approval(db: Session, row: models.ActionApprovalRequest) -> schemas.ActionApprovalRequestOut:
    ledger = db.query(models.ActionExecutionLedger).filter_by(id=row.ledger_id).first()
    return schemas.ActionApprovalRequestOut(
        id=row.id,
        tenant_id=row.tenant_id,
        ledger_id=row.ledger_id,
        installation_id=row.installation_id,
        action_name=row.action_name,
        provider=row.provider,
        arguments_json=row.arguments_json or {},
        amount_usd=row.amount_usd,
        confidence_score=row.confidence_score,
        channel=row.channel,
        transcript_excerpt=row.transcript_excerpt,
        conversation_id=row.conversation_id,
        escalation_id=row.escalation_id,
        status=row.status,
        ledger_status=ledger.status if ledger is not None else None,
        approver_id=row.approver_id,
        decision_reason=row.decision_reason,
        expires_at=row.expires_at,
        decided_at=row.decided_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/specs")
def get_action_specs(current_user: models.User = Depends(get_current_user)):
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context required.")
    return {"specs": list_all_action_specs()}


@router.get("/policies", response_model=List[schemas.ActionPolicyOut])
def list_action_policies(
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(models.ActionPolicy)
        .filter(models.ActionPolicy.tenant_id == current_user.tenant_id)
        .order_by(models.ActionPolicy.action_name.asc())
        .all()
    )
    return [_serialize_policy(r) for r in rows]


@router.put("/policies/{action_name}", response_model=schemas.ActionPolicyOut)
def upsert_action_policy(
    action_name: str,
    payload: schemas.ActionPolicyUpdate,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    row = (
        db.query(models.ActionPolicy)
        .filter(
            models.ActionPolicy.tenant_id == current_user.tenant_id,
            models.ActionPolicy.action_name == action_name,
        )
        .first()
    )
    if row is None:
        row = models.ActionPolicy(
            tenant_id=current_user.tenant_id,
            action_name=action_name,
            provider=payload.provider.strip().lower(),
            created_by_user_id=current_user.id,
        )
        db.add(row)

    if payload.webhook_url:
        try:
            validate_fetch_url(payload.webhook_url)
        except Exception as exc:
            raise HTTPException(
                status_code=403,
                detail={"code": "ssrf_blocked", "message": f"Webhook URL blocked by SSRF policy: {exc}"},
            ) from exc

    row.provider = payload.provider.strip().lower()
    row.mode = payload.mode
    row.max_auto_amount = payload.max_auto_amount
    row.min_confidence = payload.min_confidence
    row.allowed_channels_json = payload.allowed_channels_json
    row.webhook_url = payload.webhook_url
    row.enabled = payload.enabled
    if payload.webhook_secret is not None and payload.webhook_secret.strip() != "":
        row.encrypted_webhook_secret = encrypt_secret(payload.webhook_secret.strip())

    record_audit_event(
        db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="action_policy_updated",
        target_type="action_policy",
        target_id=action_name,
        details={"provider": row.provider, "mode": row.mode, "max_auto_amount": row.max_auto_amount, "enabled": row.enabled},
        commit=False,
    )
    db.commit()
    db.refresh(row)
    return _serialize_policy(row)


@router.post("/execute")
def execute_governed_action(
    payload: schemas.ActionExecuteRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
    engine: GovernedActionEngine = Depends(get_action_engine),
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context required.")
    try:
        # Derive tenant_id from verified JWT and hardcode channel="dashboard" server-side
        result = engine.execute(
            db,
            tenant_id=current_user.tenant_id,
            action_name=payload.action_name,
            arguments=payload.arguments,
            idempotency_key=payload.idempotency_key,
            channel="dashboard",
            actor_user_id=current_user.id,
            actor_email=current_user.email,
            installation_id=payload.installation_id,
            confidence_score=payload.confidence_score,
            transcript_excerpt=payload.transcript_excerpt,
            conversation_id=payload.conversation_id,
            escalation_id=payload.escalation_id,
            target=payload.target,
        )
    except ActionEngineError as exc:
        _raise_http(exc)

    status_code = 202 if result.get("status") == "pending_approval" else 200
    return JSONResponse(status_code=status_code, content=result)


@router.get("/approvals", response_model=List[schemas.ActionApprovalRequestOut])
def list_action_approvals(
    status: Optional[str] = Query(default=None),
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    q = db.query(models.ActionApprovalRequest).filter(
        models.ActionApprovalRequest.tenant_id == current_user.tenant_id
    )
    if status:
        q = q.filter(models.ActionApprovalRequest.status == status.strip().lower())
    rows = q.order_by(models.ActionApprovalRequest.id.desc()).all()
    return [_serialize_approval(db, r) for r in rows]


@router.post("/approvals/{approval_id}/approve")
def approve_action_request(
    approval_id: int,
    payload: schemas.ActionApprovalDecisionRequest = schemas.ActionApprovalDecisionRequest(),
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
    engine: GovernedActionEngine = Depends(get_action_engine),
):
    try:
        return engine.approve_request(
            db,
            tenant_id=current_user.tenant_id,
            approval_id=approval_id,
            approver=current_user,
            decision_reason=payload.decision_reason,
        )
    except ActionEngineError as exc:
        _raise_http(exc)


@router.post("/approvals/{approval_id}/reject")
def reject_action_request(
    approval_id: int,
    payload: schemas.ActionApprovalDecisionRequest = schemas.ActionApprovalDecisionRequest(),
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
    engine: GovernedActionEngine = Depends(get_action_engine),
):
    try:
        return engine.reject_request(
            db,
            tenant_id=current_user.tenant_id,
            approval_id=approval_id,
            approver=current_user,
            decision_reason=payload.decision_reason,
        )
    except ActionEngineError as exc:
        _raise_http(exc)


@router.post("/approvals/{approval_id}/retry")
def retry_action_request(
    approval_id: int,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
    engine: GovernedActionEngine = Depends(get_action_engine),
):
    try:
        return engine.retry_failed_request(
            db,
            tenant_id=current_user.tenant_id,
            approval_id=approval_id,
            approver=current_user,
        )
    except ActionEngineError as exc:
        _raise_http(exc)
