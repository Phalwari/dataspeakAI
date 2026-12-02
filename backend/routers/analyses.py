"""Saved Analyses & Scheduled Reports router (NR-4.2-A)."""

from datetime import datetime, timedelta, timezone
from typing import List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user


router = APIRouter(prefix="/api/analyses", tags=["analyses"])


def _ensure_tenant(user: models.User) -> int:
    if not user.tenant_id:
        raise HTTPException(status_code=403, detail="User has no associated tenant")
    return user.tenant_id


def _can_view_analysis(user: models.User, analysis: models.SavedAnalysis) -> bool:
    if analysis.tenant_id != user.tenant_id:
        return False
    if analysis.owner_id == user.id or user.role in ("admin", "superadmin"):
        return True
    if analysis.visibility == "shared":
        shared_ids = analysis.shared_with_user_ids_json or []
        return user.id in shared_ids
    return False


def _get_accessible_analysis(
    db: Session, user: models.User, analysis_id: int, *, require_owner: bool = False
) -> models.SavedAnalysis:
    tenant_id = _ensure_tenant(user)
    analysis = (
        db.query(models.SavedAnalysis)
        .filter(
            models.SavedAnalysis.id == analysis_id,
            models.SavedAnalysis.tenant_id == tenant_id,
        )
        .first()
    )
    if not analysis or not _can_view_analysis(user, analysis):
        raise HTTPException(status_code=404, detail="Saved analysis not found")
    if require_owner and analysis.owner_id != user.id and user.role not in ("admin", "superadmin"):
        raise HTTPException(status_code=403, detail="Only the owner or an admin can modify this analysis")
    return analysis


def _validate_timezone(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        raise HTTPException(status_code=422, detail=f"Invalid IANA timezone: {tz_name}")


def _compute_next_runs(tz_name: str, recurrence: str, count: int = 5) -> List[datetime]:
    tz = _validate_timezone(tz_name)
    now_local = datetime.now(tz)
    step_days = {"daily": 1, "weekly": 7, "monthly": 30, "cron": 1}.get(recurrence, 7)
    runs: List[datetime] = []
    current = now_local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    for i in range(count):
        run_local = current + timedelta(days=step_days * i)
        runs.append(run_local.astimezone(timezone.utc))
    return runs


def _validate_verified_recipients(db: Session, tenant_id: int, emails: List[str]) -> List[str]:
    cleaned = sorted({e.strip().lower() for e in emails if e and e.strip()})
    if not cleaned:
        return []
    verified_users = (
        db.query(models.User)
        .filter(
            models.User.tenant_id == tenant_id,
            models.User.is_active == True,  # noqa: E712
            models.User.is_verified == True,  # noqa: E712
            models.User.email.in_(cleaned),
        )
        .all()
    )
    verified_emails = {u.email.lower() for u in verified_users}
    invalid = [e for e in cleaned if e not in verified_emails]
    if invalid:
        raise HTTPException(
            status_code=422,
            detail=f"Recipients must be active, verified users in this tenant: {', '.join(invalid)}",
        )
    return cleaned


@router.get("", response_model=List[schemas.SavedAnalysisOut])
def list_saved_analyses(
    scope: str = Query("mine", pattern="^(mine|shared|archived|all)$"),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    items = (
        db.query(models.SavedAnalysis)
        .filter(models.SavedAnalysis.tenant_id == tenant_id)
        .order_by(models.SavedAnalysis.updated_at.desc())
        .all()
    )
    visible = [a for a in items if _can_view_analysis(current_user, a)]
    if scope == "mine":
        return [a for a in visible if a.owner_id == current_user.id and not a.is_archived]
    if scope == "shared":
        return [a for a in visible if a.visibility == "shared" and a.owner_id != current_user.id and not a.is_archived]
    if scope == "archived":
        return [a for a in visible if a.is_archived]
    return visible


@router.post("", response_model=schemas.SavedAnalysisOut, status_code=status.HTTP_201_CREATED)
def create_saved_analysis(
    payload: schemas.SavedAnalysisCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    analysis = models.SavedAnalysis(
        tenant_id=tenant_id,
        owner_id=current_user.id,
        title=payload.title.strip(),
        description=payload.description,
        analysis_type=payload.analysis_type,
        source_id=payload.source_id,
        parameters_json=payload.parameters_json or {},
        version=1,
        visibility=payload.visibility,
        shared_with_user_ids_json=payload.shared_with_user_ids_json or [],
        is_archived=False,
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    return analysis


@router.get("/{analysis_id}", response_model=schemas.SavedAnalysisOut)
def get_saved_analysis(
    analysis_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_accessible_analysis(db, current_user, analysis_id)


@router.put("/{analysis_id}", response_model=schemas.SavedAnalysisOut)
def update_saved_analysis(
    analysis_id: int,
    payload: schemas.SavedAnalysisUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    analysis = _get_accessible_analysis(db, current_user, analysis_id, require_owner=True)
    update_data = payload.model_dump(exclude_unset=True)
    definition_changed = any(
        k in update_data for k in ("title", "description", "analysis_type", "source_id", "parameters_json")
    )
    for field, value in update_data.items():
        setattr(analysis, field, value)
    if definition_changed:
        analysis.version += 1
    db.commit()
    db.refresh(analysis)
    return analysis


@router.post("/{analysis_id}/archive", response_model=schemas.SavedAnalysisOut)
def toggle_archive_saved_analysis(
    analysis_id: int,
    archived: bool = Query(True),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    analysis = _get_accessible_analysis(db, current_user, analysis_id, require_owner=True)
    analysis.is_archived = archived
    db.commit()
    db.refresh(analysis)
    return analysis


@router.post("/{analysis_id}/rerun", response_model=schemas.AnalysisRunOut)
def rerun_saved_analysis(
    analysis_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    analysis = _get_accessible_analysis(db, current_user, analysis_id)
    now = datetime.now(timezone.utc)
    snapshot = {
        "analysis_id": analysis.id,
        "analysis_version": analysis.version,
        "analysis_type": analysis.analysis_type,
        "source_id": analysis.source_id,
        "filters": analysis.parameters_json or {},
        "generated_at": now.isoformat(),
        "completeness": "complete",
        "evidence_links": [f"/dashboard/evidence?source_id={analysis.source_id}"] if analysis.source_id else [],
    }
    run = models.AnalysisRun(
        analysis_id=analysis.id,
        schedule_id=None,
        tenant_id=analysis.tenant_id,
        run_key=f"manual-{analysis.id}-{uuid.uuid4().hex}",
        status="completed",
        snapshot_json=snapshot,
        started_at=now,
        completed_at=now,
        expires_at=now + timedelta(days=90),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


@router.get("/{analysis_id}/runs", response_model=List[schemas.AnalysisRunOut])
def list_analysis_runs(
    analysis_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    analysis = _get_accessible_analysis(db, current_user, analysis_id)
    return (
        db.query(models.AnalysisRun)
        .filter(
            models.AnalysisRun.analysis_id == analysis.id,
            models.AnalysisRun.tenant_id == analysis.tenant_id,
        )
        .order_by(models.AnalysisRun.created_at.desc())
        .limit(50)
        .all()
    )


@router.get("/runs/{run_id}/snapshot")
def get_run_snapshot(
    run_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    run = (
        db.query(models.AnalysisRun)
        .filter(models.AnalysisRun.id == run_id, models.AnalysisRun.tenant_id == tenant_id)
        .first()
    )
    if not run:
        raise HTTPException(status_code=404, detail="Analysis run not found")
    _get_accessible_analysis(db, current_user, run.analysis_id)
    return {"run_id": run.id, "status": run.status, "snapshot": run.snapshot_json or {}}


@router.post("/runs/{run_id}/cancel", response_model=schemas.AnalysisRunOut)
def cancel_analysis_run(
    run_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    run = (
        db.query(models.AnalysisRun)
        .filter(models.AnalysisRun.id == run_id, models.AnalysisRun.tenant_id == tenant_id)
        .first()
    )
    if not run:
        raise HTTPException(status_code=404, detail="Analysis run not found")
    _get_accessible_analysis(db, current_user, run.analysis_id, require_owner=True)
    if run.status not in ("pending", "running"):
        raise HTTPException(status_code=400, detail=f"Cannot cancel run in status '{run.status}'")
    run.status = "cancelled"
    run.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(run)
    return run


@router.get("/{analysis_id}/schedule", response_model=Optional[schemas.AnalysisScheduleOut])
def get_analysis_schedule(
    analysis_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    analysis = _get_accessible_analysis(db, current_user, analysis_id)
    return (
        db.query(models.AnalysisSchedule)
        .filter(models.AnalysisSchedule.analysis_id == analysis.id)
        .first()
    )


@router.put("/{analysis_id}/schedule", response_model=schemas.AnalysisScheduleOut)
def upsert_analysis_schedule(
    analysis_id: int,
    payload: schemas.AnalysisScheduleUpsert,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    analysis = _get_accessible_analysis(db, current_user, analysis_id, require_owner=True)
    next_runs = _compute_next_runs(payload.timezone, payload.recurrence, count=1)
    recipients = _validate_verified_recipients(db, analysis.tenant_id, payload.recipients_json)

    schedule = (
        db.query(models.AnalysisSchedule)
        .filter(models.AnalysisSchedule.analysis_id == analysis.id)
        .first()
    )
    if not schedule:
        schedule = models.AnalysisSchedule(
            analysis_id=analysis.id,
            tenant_id=analysis.tenant_id,
            owner_id=current_user.id,
        )
        db.add(schedule)

    schedule.timezone = payload.timezone
    schedule.recurrence = payload.recurrence
    schedule.cron_expression = payload.cron_expression
    schedule.recipients_json = recipients
    schedule.is_paused = payload.is_paused
    schedule.pause_reason = None if not payload.is_paused else schedule.pause_reason
    schedule.retention_days = payload.retention_days
    schedule.next_run_at = next_runs[0].replace(tzinfo=None)
    db.commit()
    db.refresh(schedule)
    return schedule


@router.get("/{analysis_id}/schedule/preview", response_model=schemas.SchedulePreviewOut)
def preview_analysis_schedule(
    analysis_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    analysis = _get_accessible_analysis(db, current_user, analysis_id)
    schedule = (
        db.query(models.AnalysisSchedule)
        .filter(models.AnalysisSchedule.analysis_id == analysis.id)
        .first()
    )
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return schemas.SchedulePreviewOut(
        timezone=schedule.timezone,
        recurrence=schedule.recurrence,
        next_runs=_compute_next_runs(schedule.timezone, schedule.recurrence, count=5),
    )


@router.post("/{analysis_id}/schedule/pause", response_model=schemas.AnalysisScheduleOut)
def pause_analysis_schedule(
    analysis_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    analysis = _get_accessible_analysis(db, current_user, analysis_id, require_owner=True)
    schedule = db.query(models.AnalysisSchedule).filter(models.AnalysisSchedule.analysis_id == analysis.id).first()
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    schedule.is_paused = True
    schedule.pause_reason = "Paused by user"
    db.commit()
    db.refresh(schedule)
    return schedule


@router.post("/{analysis_id}/schedule/resume", response_model=schemas.AnalysisScheduleOut)
def resume_analysis_schedule(
    analysis_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    analysis = _get_accessible_analysis(db, current_user, analysis_id, require_owner=True)
    schedule = db.query(models.AnalysisSchedule).filter(models.AnalysisSchedule.analysis_id == analysis.id).first()
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    schedule.is_paused = False
    schedule.pause_reason = None
    db.commit()
    db.refresh(schedule)
    return schedule
