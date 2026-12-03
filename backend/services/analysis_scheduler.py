"""Celery tasks and execution helpers for Scheduled Analyses (NR-4.2-A)."""

from datetime import datetime, timedelta, timezone
import logging
from typing import Optional

from sqlalchemy.orm import Session

from celery_app import celery_app
from database import SessionLocal
import models
from services import billing_service
from services.billing_service import BudgetExceededError
from services.email_service import send_email

logger = logging.getLogger(__name__)


def execute_scheduled_run(
    db: Session,
    schedule_id: int,
    run_key: str,
) -> Optional[models.AnalysisRun]:
    """Execute a scheduled analysis idempotently on run_key."""
    existing = (
        db.query(models.AnalysisRun)
        .filter(models.AnalysisRun.run_key == run_key)
        .first()
    )
    if existing:
        return existing

    schedule = (
        db.query(models.AnalysisSchedule)
        .filter(models.AnalysisSchedule.id == schedule_id)
        .first()
    )
    if not schedule or schedule.is_paused:
        return None

    analysis = (
        db.query(models.SavedAnalysis)
        .filter(
            models.SavedAnalysis.id == schedule.analysis_id,
            models.SavedAnalysis.tenant_id == schedule.tenant_id,
        )
        .first()
    )
    if not analysis or analysis.is_archived:
        schedule.is_paused = True
        schedule.pause_reason = "Analysis missing or archived"
        db.commit()
        return None

    # Validate source_id if it references a database connection
    if analysis.analysis_type in ("query_template", "metric_recipe") and analysis.source_id:
        conn = (
            db.query(models.DatabaseConnection)
            .filter(
                models.DatabaseConnection.id == analysis.source_id,
                models.DatabaseConnection.tenant_id == analysis.tenant_id,
            )
            .first()
        )
        if not conn:
            now = datetime.now(timezone.utc)
            run = models.AnalysisRun(
                analysis_id=analysis.id,
                schedule_id=schedule.id,
                tenant_id=analysis.tenant_id,
                run_key=run_key,
                status="failed",
                failure_reason=f"Source connection {analysis.source_id} not found",
                started_at=now,
                completed_at=now,
                expires_at=now + timedelta(days=schedule.retention_days),
            )
            db.add(run)
            schedule.is_paused = True
            schedule.pause_reason = f"Invalid source connection {analysis.source_id}"
            db.commit()
            db.refresh(run)
            return run

    now = datetime.now(timezone.utc)

    # Evaluate tenant measured-spend budget before running scheduled analysis (NR-5.2-B)
    try:
        budget_eval = billing_service.evaluate_tenant_budget(db, analysis.tenant_id)
    except BudgetExceededError as b_err:
        run = models.AnalysisRun(
            analysis_id=analysis.id,
            schedule_id=schedule.id,
            tenant_id=analysis.tenant_id,
            run_key=run_key,
            status="failed",
            failure_reason=f"budget_exceeded: {b_err.detail}",
            started_at=now,
            completed_at=now,
            expires_at=now + timedelta(days=schedule.retention_days),
        )
        db.add(run)
        schedule.is_paused = True
        schedule.pause_reason = f"budget_exceeded: {b_err.detail}"
        db.commit()
        db.refresh(run)
        return run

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
    if budget_eval.get("decision") == "downgrade":
        snapshot["budget_decision"] = "downgrade"
        snapshot["downgraded_provider"] = budget_eval.get("downgrade_provider")
        snapshot["downgraded_model"] = budget_eval.get("downgrade_model")
    run = models.AnalysisRun(
        analysis_id=analysis.id,
        schedule_id=schedule.id,
        tenant_id=analysis.tenant_id,
        run_key=run_key,
        status="completed",
        snapshot_json=snapshot,
        started_at=now,
        completed_at=now,
        expires_at=now + timedelta(days=schedule.retention_days),
    )
    db.add(run)
    schedule.last_run_at = now.replace(tzinfo=None)
    db.commit()
    db.refresh(run)

    # Deliver only to verified, active tenant recipients
    recipients = schedule.recipients_json or []
    if recipients:
        verified_users = (
            db.query(models.User)
            .filter(
                models.User.tenant_id == analysis.tenant_id,
                models.User.is_active == True,  # noqa: E712
                models.User.is_verified == True,  # noqa: E712
                models.User.email.in_(recipients),
            )
            .all()
        )
        for user in verified_users:
            send_email(
                to=user.email,
                subject=f"Scheduled Report: {analysis.title}",
                text_body=(
                    f"Your scheduled analysis '{analysis.title}' (v{analysis.version}) completed at {now.isoformat()}.\n"
                    f"Sign in to DataSpeakAI to view the authenticated report snapshot."
                ),
            )

    return run


def purge_expired_runs(db: Session, now: Optional[datetime] = None) -> int:
    """Delete expired analysis runs according to retention policy."""
    cutoff = (now or datetime.now(timezone.utc)).replace(tzinfo=None)
    deleted = (
        db.query(models.AnalysisRun)
        .filter(models.AnalysisRun.expires_at != None, models.AnalysisRun.expires_at <= cutoff)  # noqa: E711
        .delete(synchronize_session=False)
    )
    db.commit()
    return deleted


@celery_app.task(bind=True, max_retries=3, default_retry_delay=60)
def run_scheduled_analysis(self, schedule_id: int, run_key: str):
    db = SessionLocal()
    try:
        run = execute_scheduled_run(db, schedule_id, run_key)
        return {"run_id": run.id if run else None, "status": run.status if run else "skipped"}
    except Exception as exc:
        logger.exception("Scheduled analysis failed")
        raise self.retry(exc=exc)
    finally:
        db.close()


@celery_app.task
def cleanup_expired_analysis_runs():
    db = SessionLocal()
    try:
        deleted = purge_expired_runs(db)
        return {"deleted": deleted}
    finally:
        db.close()
