"""Schema & Data-Quality Monitoring Router (NR-5.1-C)."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import dependencies
import models
from database import get_db
from services import monitoring_service

router = APIRouter(prefix="/api/monitoring", tags=["Monitoring"])


def _ensure_tenant(user: models.User) -> int:
    if not user.tenant_id:
        raise HTTPException(status_code=403, detail="User is not associated with a tenant")
    return user.tenant_id


class ScanRequest(BaseModel):
    tables_json: Optional[Dict[str, Any]] = None
    profile_json: Optional[Dict[str, Any]] = None


class RepairRequest(BaseModel):
    new_column_name: str = Field(..., min_length=1, max_length=255)


class QualityRuleCreate(BaseModel):
    connection_id: int
    table_name: str = Field(..., min_length=1, max_length=255)
    column_name: Optional[str] = Field(default=None, max_length=255)
    rule_type: str = Field(..., pattern="^(max_null_rate|max_freshness_hours|min_row_count)$")
    threshold: float


@router.post("/databases/{connection_id}/scan")
def scan_database(
    connection_id: int,
    payload: Optional[ScanRequest] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(dependencies.get_current_user),
):
    tenant_id = _ensure_tenant(current_user)
    conn = (
        db.query(models.DatabaseConnection)
        .filter(
            models.DatabaseConnection.id == connection_id,
            models.DatabaseConnection.tenant_id == tenant_id,
        )
        .first()
    )
    if not conn:
        raise HTTPException(status_code=404, detail="Database connection not found")

    tables_json = payload.tables_json if payload else None
    profile_json = payload.profile_json if payload else None
    if tables_json is None:
        try:
            tables_json, live_profile = monitoring_service.introspect_live_connection(conn)
            if profile_json is None:
                profile_json = live_profile
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Live database introspection failed: {exc}")

    snap = monitoring_service.record_snapshot(
        db, tenant_id, connection_id, tables_json, profile_json or {}
    )
    events = monitoring_service.detect_drift_events(db, tenant_id, connection_id, snap)
    affected = monitoring_service.evaluate_impact(db, tenant_id, connection_id, events)
    return {
        "snapshot": {
            "id": snap.id,
            "version": snap.version,
            "schema_hash": snap.schema_hash,
            "collected_at": snap.collected_at,
        },
        "events_detected": len(events),
        "affected_dependents": len(affected),
    }


@router.get("/databases/{connection_id}/snapshots")
def list_snapshots(
    connection_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(dependencies.get_current_user),
):
    tenant_id = _ensure_tenant(current_user)
    snaps = (
        db.query(models.SourceSchemaSnapshot)
        .filter(
            models.SourceSchemaSnapshot.tenant_id == tenant_id,
            models.SourceSchemaSnapshot.connection_id == connection_id,
        )
        .order_by(models.SourceSchemaSnapshot.version.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": s.id,
            "connection_id": s.connection_id,
            "version": s.version,
            "schema_hash": s.schema_hash,
            "table_count": len(s.tables_json or {}),
            "collected_at": s.collected_at,
        }
        for s in snaps
    ]


@router.get("/events")
def list_events(
    connection_id: Optional[int] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(dependencies.get_current_user),
):
    tenant_id = _ensure_tenant(current_user)
    q = db.query(models.SchemaDriftEvent).filter(models.SchemaDriftEvent.tenant_id == tenant_id)
    if connection_id is not None:
        q = q.filter(models.SchemaDriftEvent.connection_id == connection_id)
    if severity:
        q = q.filter(models.SchemaDriftEvent.severity == severity)
    if status:
        q = q.filter(models.SchemaDriftEvent.status == status)
    events = q.order_by(models.SchemaDriftEvent.created_at.desc()).limit(100).all()
    return [
        {
            "id": e.id,
            "connection_id": e.connection_id,
            "snapshot_id": e.snapshot_id,
            "event_type": e.event_type,
            "severity": e.severity,
            "target_table": e.target_table,
            "target_column": e.target_column,
            "summary": e.summary,
            "measurements_json": e.measurements_json,
            "status": e.status,
            "repair_mapping_json": e.repair_mapping_json,
            "created_at": e.created_at,
        }
        for e in events
    ]


@router.post("/events/{event_id}/acknowledge")
def acknowledge_event(
    event_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(dependencies.get_current_user),
):
    tenant_id = _ensure_tenant(current_user)
    ev = (
        db.query(models.SchemaDriftEvent)
        .filter(models.SchemaDriftEvent.id == event_id, models.SchemaDriftEvent.tenant_id == tenant_id)
        .first()
    )
    if not ev:
        raise HTTPException(status_code=404, detail="Drift event not found")
    ev.status = "acknowledged"
    ev.acknowledged_by_user_id = current_user.id
    ev.acknowledged_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": ev.id, "status": ev.status}


@router.post("/events/{event_id}/repair/preview")
def preview_event_repair(
    event_id: int,
    payload: RepairRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(dependencies.get_current_user),
):
    tenant_id = _ensure_tenant(current_user)
    try:
        return monitoring_service.preview_repair(db, tenant_id, event_id, payload.new_column_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/events/{event_id}/repair")
def apply_event_repair(
    event_id: int,
    payload: RepairRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(dependencies.get_current_user),
):
    tenant_id = _ensure_tenant(current_user)
    try:
        ev = monitoring_service.apply_repair(
            db, tenant_id, event_id, current_user.id, payload.new_column_name
        )
        return {"id": ev.id, "status": ev.status, "repair_mapping_json": ev.repair_mapping_json}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/databases/{connection_id}/revalidate")
def revalidate_connection(
    connection_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(dependencies.get_current_user),
):
    tenant_id = _ensure_tenant(current_user)
    try:
        return monitoring_service.revalidate_dependents(db, tenant_id, connection_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/dependencies")
def list_dependencies(
    connection_id: Optional[int] = Query(default=None),
    health_status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(dependencies.get_current_user),
):
    tenant_id = _ensure_tenant(current_user)
    q = db.query(models.SourceDependency).filter(models.SourceDependency.tenant_id == tenant_id)
    if connection_id is not None:
        q = q.filter(models.SourceDependency.connection_id == connection_id)
    if health_status:
        q = q.filter(models.SourceDependency.health_status == health_status)
    deps = q.order_by(models.SourceDependency.updated_at.desc()).limit(200).all()
    return [
        {
            "id": d.id,
            "connection_id": d.connection_id,
            "dependent_type": d.dependent_type,
            "dependent_id": d.dependent_id,
            "dependent_name": d.dependent_name,
            "table_name": d.table_name,
            "column_name": d.column_name,
            "health_status": d.health_status,
            "status_reason": d.status_reason,
        }
        for d in deps
    ]


@router.post("/rules")
def create_quality_rule(
    payload: QualityRuleCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(dependencies.get_current_user),
):
    tenant_id = _ensure_tenant(current_user)
    rule = models.QualityRule(
        tenant_id=tenant_id,
        connection_id=payload.connection_id,
        table_name=payload.table_name,
        column_name=payload.column_name,
        rule_type=payload.rule_type,
        threshold=payload.threshold,
        created_by_user_id=current_user.id,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return {"id": rule.id, "rule_type": rule.rule_type, "threshold": rule.threshold}


@router.get("/rules")
@router.get("/quality-rules")
def list_quality_rules(
    connection_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(dependencies.get_current_user),
):
    tenant_id = _ensure_tenant(current_user)
    q = db.query(models.QualityRule).filter(models.QualityRule.tenant_id == tenant_id)
    if connection_id is not None:
        q = q.filter(models.QualityRule.connection_id == connection_id)
    rules = q.all()
    return [
        {
            "id": r.id,
            "connection_id": r.connection_id,
            "table_name": r.table_name,
            "column_name": r.column_name,
            "rule_type": r.rule_type,
            "threshold": r.threshold,
            "is_enabled": r.is_enabled,
        }
        for r in rules
    ]
