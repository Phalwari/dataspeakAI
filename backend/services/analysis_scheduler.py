"""Celery tasks and execution helpers for Scheduled Analyses (NR-4.2-A)."""

from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Callable, Dict, Optional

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

    # FE-0.1-A-T03: Suspended tenants execute zero scheduled analyses (no SQL, LLM, or email).
    from dependencies import is_tenant_suspended
    if is_tenant_suspended(db, schedule.tenant_id):
        logger.info(
            "Skipping scheduled analysis for suspended tenant (schedule_id=%s, tenant_id=%s)",
            schedule.id, schedule.tenant_id,
        )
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


# ---------------------------------------------------------------------------
# FE-0.1-B-T01: Celery Beat dispatcher for due AnalysisSchedule rows
# ---------------------------------------------------------------------------

SCHEDULE_STEP_DAYS = {"daily": 1, "weekly": 7, "monthly": 30, "cron": 1}
DISPATCH_BATCH_SIZE = 200


def _advance_next_run(next_run_at: datetime, recurrence: str, now: datetime) -> datetime:
    """Advance a schedule slot past ``now`` using the same step semantics as the schedule API."""
    step = timedelta(days=SCHEDULE_STEP_DAYS.get(recurrence, 7))
    nxt = next_run_at
    while nxt <= now:
        nxt += step
    return nxt


def _schedule_run_key(schedule: models.AnalysisSchedule) -> str:
    return f"schedule:{schedule.id}:{schedule.next_run_at.strftime('%Y%m%dT%H%M')}"


def _enqueue_scheduled_run(schedule_id: int, run_key: str) -> None:
    run_scheduled_analysis.delay(schedule_id, run_key)


def dispatch_due_schedules(
    db: Session,
    now: Optional[datetime] = None,
    enqueue: Optional[Callable[[int, str], Any]] = None,
) -> Dict[str, int]:
    """
    Enqueue every due, unpaused schedule belonging to a non-suspended tenant.

    Idempotent per slot: the run_key encodes the slot time and
    ``execute_scheduled_run`` deduplicates on it. A slot is only advanced
    after a successful enqueue, so broker outages retry on the next tick.
    """
    enqueue = enqueue or _enqueue_scheduled_run
    now = now or datetime.now(timezone.utc)
    # Schedule slots are stored as naive UTC; treat a naive ``now`` as UTC too.
    now_naive = now.astimezone(timezone.utc).replace(tzinfo=None) if now.tzinfo else now
    due = (
        db.query(models.AnalysisSchedule)
        .join(models.Tenant, models.Tenant.id == models.AnalysisSchedule.tenant_id)
        .filter(
            models.AnalysisSchedule.is_paused == False,  # noqa: E712
            models.AnalysisSchedule.next_run_at != None,  # noqa: E711
            models.AnalysisSchedule.next_run_at <= now_naive,
            models.Tenant.status != "suspended",
        )
        .order_by(models.AnalysisSchedule.next_run_at.asc())
        .limit(DISPATCH_BATCH_SIZE)
        .all()
    )
    dispatched = 0
    failed = 0
    for schedule in due:
        run_key = _schedule_run_key(schedule)
        try:
            enqueue(schedule.id, run_key)
        except Exception:
            failed += 1
            logger.exception("Failed to enqueue scheduled analysis (schedule_id=%s)", schedule.id)
            continue
        schedule.next_run_at = _advance_next_run(schedule.next_run_at, schedule.recurrence, now_naive)
        db.commit()
        dispatched += 1
    return {"due": len(due), "dispatched": dispatched, "failed": failed}


@celery_app.task
def dispatch_due_analysis_schedules():
    db = SessionLocal()
    try:
        return dispatch_due_schedules(db)
    finally:
        db.close()
