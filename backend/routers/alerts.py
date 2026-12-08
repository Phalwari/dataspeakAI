"""KPI Alerts & Anomaly Investigation router (NR-5.1-A)."""

from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import TENANT_SUSPENDED_DETAIL, get_current_user
from services.alert_service import evaluate_alert_rule

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


def _get_tenant_rule(db: Session, rule_id: int, tenant_id: int) -> models.AlertRule:
    rule = (
        db.query(models.AlertRule)
        .filter(models.AlertRule.id == rule_id, models.AlertRule.tenant_id == tenant_id)
        .first()
    )
    if not rule:
        raise HTTPException(status_code=404, detail="Alert rule not found")
    return rule


@router.get("/rules", response_model=List[schemas.AlertRuleResponse])
def list_alert_rules(
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    query = db.query(models.AlertRule).filter(models.AlertRule.tenant_id == current_user.tenant_id)
    if status:
        query = query.filter(models.AlertRule.status == status)
    return query.order_by(models.AlertRule.created_at.desc()).all()


@router.post("/rules", response_model=schemas.AlertRuleResponse)
def create_alert_rule(
    payload: schemas.AlertRuleCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if payload.rule_type not in ("threshold", "anomaly"):
        raise HTTPException(status_code=400, detail="rule_type must be 'threshold' or 'anomaly'")
    if payload.rule_type == "threshold" and payload.threshold_value is None:
        raise HTTPException(status_code=400, detail="threshold_value is required for threshold rules")

    rule = models.AlertRule(
        tenant_id=current_user.tenant_id,
        created_by_user_id=current_user.id,
        **payload.model_dump(),
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@router.patch("/rules/{rule_id}", response_model=schemas.AlertRuleResponse)
def update_alert_rule(
    rule_id: int,
    payload: schemas.AlertRuleUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    rule = _get_tenant_rule(db, rule_id, current_user.tenant_id)
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(rule, field, val)
    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/rules/{rule_id}")
def delete_alert_rule(
    rule_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    rule = _get_tenant_rule(db, rule_id, current_user.tenant_id)
    db.delete(rule)
    db.commit()
    return {"status": "deleted", "rule_id": rule_id}


@router.post("/rules/{rule_id}/evaluate")
def evaluate_rule_endpoint(
    rule_id: int,
    payload: schemas.AlertEvaluateRequest,
    preview: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    rule = _get_tenant_rule(db, rule_id, current_user.tenant_id)
    result = evaluate_alert_rule(
        db=db,
        rule=rule,
        series=payload.series,
        observed_value=payload.observed_value,
        segment_breakdown=payload.segment_breakdown,
        source_healthy=payload.source_healthy,
        source_error=payload.source_error,
        preview_only=preview,
    )
    if result.get("skipped_reason") == "tenant_suspended":
        raise HTTPException(status_code=403, detail=dict(TENANT_SUSPENDED_DETAIL))
    run = result["run"]
    event = result["event"]
    return {
        "preview": preview,
        "run": {
            "id": run.id,
            "rule_id": run.rule_id,
            "status": run.status,
            "observed_value": run.observed_value,
            "baseline_value": run.baseline_value,
            "anomaly_score": run.anomaly_score,
            "sample_count": run.sample_count,
            "details_json": run.details_json,
            "error_message": run.error_message,
        },
        "event": (
            {
                "id": event.id,
                "status": event.status,
                "severity": event.severity,
                "title": event.title,
                "summary": event.summary,
                "delivery_status": event.delivery_status,
                "delivered_to_json": event.delivered_to_json,
                "contributors_json": event.contributors_json,
            }
            if event
            else None
        ),
        "contributors": result.get("contributors", []),
    }


@router.get("/rules/{rule_id}/runs", response_model=List[schemas.AlertEvaluationRunResponse])
def list_rule_runs(
    rule_id: int,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    _get_tenant_rule(db, rule_id, current_user.tenant_id)
    return (
        db.query(models.AlertEvaluationRun)
        .filter(
            models.AlertEvaluationRun.rule_id == rule_id,
            models.AlertEvaluationRun.tenant_id == current_user.tenant_id,
        )
        .order_by(models.AlertEvaluationRun.evaluated_at.desc())
        .limit(limit)
        .all()
    )


@router.get("/events", response_model=List[schemas.AlertEventResponse])
def list_alert_events(
    status: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    query = db.query(models.AlertEvent).filter(models.AlertEvent.tenant_id == current_user.tenant_id)
    if status:
        query = query.filter(models.AlertEvent.status == status)
    return query.order_by(models.AlertEvent.created_at.desc()).limit(limit).all()


@router.post("/events/{event_id}/acknowledge", response_model=schemas.AlertEventResponse)
def acknowledge_alert_event(
    event_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    event = (
        db.query(models.AlertEvent)
        .filter(models.AlertEvent.id == event_id, models.AlertEvent.tenant_id == current_user.tenant_id)
        .first()
    )
    if not event:
        raise HTTPException(status_code=404, detail="Alert event not found")
    event.status = "acknowledged"
    event.acknowledged_by_user_id = current_user.id
    event.acknowledged_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    db.refresh(event)
    return event


@router.post("/events/{event_id}/mute", response_model=schemas.AlertEventResponse)
def mute_alert_event(
    event_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    event = (
        db.query(models.AlertEvent)
        .filter(models.AlertEvent.id == event_id, models.AlertEvent.tenant_id == current_user.tenant_id)
        .first()
    )
    if not event:
        raise HTTPException(status_code=404, detail="Alert event not found")
    event.status = "muted"
    rule = db.query(models.AlertRule).filter(models.AlertRule.id == event.rule_id).first()
    if rule:
        rule.status = "muted"
    db.commit()
    db.refresh(event)
    return event


@router.post("/events/{event_id}/feedback", response_model=schemas.AlertFeedbackResponse)
def submit_alert_feedback(
    event_id: int,
    payload: schemas.AlertFeedbackCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    event = (
        db.query(models.AlertEvent)
        .filter(models.AlertEvent.id == event_id, models.AlertEvent.tenant_id == current_user.tenant_id)
        .first()
    )
    if not event:
        raise HTTPException(status_code=404, detail="Alert event not found")
    fb = models.AlertFeedback(
        event_id=event.id,
        rule_id=event.rule_id,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        is_false_positive=payload.is_false_positive,
        comment=payload.comment,
    )
    db.add(fb)
    db.commit()
    db.refresh(fb)
    return fb
