"""Governed Cross-Table Joins Router (NR-5.1-B)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend import models
from backend.database import get_db
from backend.dependencies import get_current_user
from backend.services.join_service import (
    JoinAmbiguityError,
    JoinGovernanceError,
    resolve_join_paths,
    sync_joins_from_catalog,
    validate_join_path,
)

router = APIRouter(prefix="/api/joins", tags=["Governed Joins"])


class JoinCreateRequest(BaseModel):
    connection_id: int
    source_table: str = Field(..., min_length=1, max_length=255)
    source_columns: list[str] = Field(..., min_length=1)
    target_table: str = Field(..., min_length=1, max_length=255)
    target_columns: list[str] = Field(..., min_length=1)
    cardinality: Literal["many_to_one", "one_to_many", "one_to_one", "many_to_many"] = "many_to_one"
    direction: Literal["left", "inner"] = "left"


class JoinReviewRequest(BaseModel):
    status: Literal["approved", "rejected"]
    cardinality: Optional[Literal["many_to_one", "one_to_many", "one_to_one", "many_to_many"]] = None


class ResolvePathRequest(BaseModel):
    connection_id: int
    source_table: str
    target_table: str
    join_path_ids: Optional[list[int]] = None


@router.get("")
def list_joins(
    connection_id: Optional[int] = Query(None),
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    q = db.query(models.ApprovedJoin).filter(
        models.ApprovedJoin.tenant_id == current_user.tenant_id
    )
    if connection_id is not None:
        q = q.filter(models.ApprovedJoin.connection_id == connection_id)
    if status is not None:
        q = q.filter(models.ApprovedJoin.status == status)
    rows = q.order_by(models.ApprovedJoin.id.asc()).all()
    return [
        {
            "id": r.id,
            "connection_id": r.connection_id,
            "source_table": r.source_table,
            "source_columns": r.source_columns,
            "target_table": r.target_table,
            "target_columns": r.target_columns,
            "cardinality": r.cardinality,
            "direction": r.direction,
            "source_kind": r.source_kind,
            "status": r.status,
            "version": r.version,
        }
        for r in rows
    ]


@router.post("/sync/{connection_id}")
def sync_connection_joins(
    connection_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    conn = (
        db.query(models.DatabaseConnection)
        .filter(
            models.DatabaseConnection.id == connection_id,
            models.DatabaseConnection.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not conn:
        raise HTTPException(status_code=404, detail="Database connection not found.")
    created = sync_joins_from_catalog(db, connection_id, current_user.tenant_id)
    return {"synced_count": len(created), "join_ids": [j.id for j in created]}


@router.post("", status_code=201)
def create_join(
    payload: JoinCreateRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if len(payload.source_columns) != len(payload.target_columns):
        raise HTTPException(status_code=400, detail="source_columns and target_columns must have equal length.")
    conn = (
        db.query(models.DatabaseConnection)
        .filter(
            models.DatabaseConnection.id == payload.connection_id,
            models.DatabaseConnection.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not conn:
        raise HTTPException(status_code=404, detail="Database connection not found.")

    join = models.ApprovedJoin(
        tenant_id=current_user.tenant_id,
        connection_id=payload.connection_id,
        source_table=payload.source_table,
        source_columns=payload.source_columns,
        target_table=payload.target_table,
        target_columns=payload.target_columns,
        cardinality=payload.cardinality,
        direction=payload.direction,
        source_kind="manual",
        status="approved",
        version=1,
        reviewed_by_user_id=current_user.id,
        reviewed_at=datetime.now(timezone.utc),
    )
    db.add(join)
    db.commit()
    db.refresh(join)
    return {"id": join.id, "status": join.status, "version": join.version}


@router.post("/{join_id}/review")
def review_join(
    join_id: int,
    payload: JoinReviewRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    join = (
        db.query(models.ApprovedJoin)
        .filter(
            models.ApprovedJoin.id == join_id,
            models.ApprovedJoin.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not join:
        raise HTTPException(status_code=404, detail="Join not found.")

    join.status = payload.status
    if payload.cardinality is not None:
        join.cardinality = payload.cardinality
    join.version = (join.version or 1) + 1
    join.reviewed_by_user_id = current_user.id
    join.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(join)
    return {"id": join.id, "status": join.status, "version": join.version, "cardinality": join.cardinality}


@router.post("/resolve-path")
def resolve_path(
    payload: ResolvePathRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    try:
        plan = validate_join_path(
            db=db,
            connection_id=payload.connection_id,
            tenant_id=current_user.tenant_id,
            source_table=payload.source_table,
            target_table=payload.target_table,
            join_path_ids=payload.join_path_ids,
        )
        return {
            "status": "resolved",
            "requires_pre_aggregation": plan.requires_pre_aggregation,
            "steps": [
                {
                    "join_id": s.join_id,
                    "version": s.version,
                    "left_table": s.left_table,
                    "left_columns": s.left_columns,
                    "right_table": s.right_table,
                    "right_columns": s.right_columns,
                    "cardinality": s.cardinality,
                }
                for s in plan.steps
            ],
        }
    except JoinAmbiguityError as exc:
        return {
            "status": "clarification_required",
            "detail": str(exc),
            "candidate_paths": exc.candidate_paths,
        }
    except JoinGovernanceError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
