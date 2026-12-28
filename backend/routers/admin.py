"""
Platform Superadmin console API (Phase FE-1.1-A).

Every route requires ``get_current_admin_user`` (``User.is_platform_admin``);
tenant ``"Admin"`` users receive 403. Mutations require a non-blank operator
``reason`` and write exactly one ``PlatformAuditLog`` row in the same commit.
Responses carry counts, limits, and spend aggregates only — never tenant chat,
SQL, document content, or key material.

Existing read routes ``GET /api/admin/stats|tenants|system-health`` remain in
``routers/analytics.py``; the paths below do not overlap them.
"""

import csv
import io
import json
import logging
import os
import secrets
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional, Tuple

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

import auth
import models
import schemas
from database import get_db
from dependencies import get_current_user, require_platform_staff, require_platform_superadmin
from services import platform_admin_service as svc
from services.usage_ledger_service import current_billing_period

logger = logging.getLogger(__name__)

_ADMIN_RATE_LOCK = threading.Lock()
_ADMIN_RATE_BUCKETS: Dict[Tuple[int, str], deque] = {}
_ADMIN_READ_LIMIT_PER_MIN = 240
_ADMIN_WRITE_LIMIT_PER_MIN = 60


def _enforce_admin_rate_limit(request: Request, current_user: models.User) -> None:
    """Sliding-window per-operator rate limit for /api/admin/* endpoints."""
    bucket_kind = "read" if request.method in ("GET", "HEAD", "OPTIONS") else "write"
    limit = _ADMIN_READ_LIMIT_PER_MIN if bucket_kind == "read" else _ADMIN_WRITE_LIMIT_PER_MIN
    now = time.monotonic()
    cutoff = now - 60.0
    key = (int(current_user.id), bucket_kind)
    with _ADMIN_RATE_LOCK:
        dq = _ADMIN_RATE_BUCKETS.setdefault(key, deque())
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Admin rate limit exceeded. Please wait a moment and try again.",
                headers={"Retry-After": "60"},
            )
        dq.append(now)


router = APIRouter(prefix="/api/admin", tags=["Platform Admin"])
system_router = APIRouter(prefix="/api/system", tags=["System"])

WRITES_DISABLED_DETAIL = {
    "code": "SUPERADMIN_WRITES_DISABLED",
    "message": "Superadmin write actions are disabled on this deployment.",
}


def require_superadmin_writes(
    request: Request,
    current_user: models.User = Depends(require_platform_superadmin),
) -> models.User:
    _enforce_admin_rate_limit(request, current_user)
    if not svc.superadmin_writes_enabled():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=dict(WRITES_DISABLED_DETAIL))
    return current_user


def require_staff_writes(
    request: Request,
    current_user: models.User = Depends(require_platform_staff),
) -> models.User:
    _enforce_admin_rate_limit(request, current_user)
    if not svc.superadmin_writes_enabled():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=dict(WRITES_DISABLED_DETAIL))
    return current_user


def _get_tenant_or_404(db: Session, tenant_id: int) -> models.Tenant:
    tenant = db.query(models.Tenant).filter(models.Tenant.id == tenant_id).first()
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return tenant


def _commit_or_500(db: Session, action: str) -> None:
    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Superadmin action %s failed to commit", action)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Action failed; no changes were saved")


# ---------------------------------------------------------------------------
# Platform Console Overview (7-card live aggregates)
# ---------------------------------------------------------------------------

@router.get("/overview", response_model=schemas.PlatformOverviewResponse)
def get_admin_overview(
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    return svc.platform_overview(db)


# ---------------------------------------------------------------------------
# FE-1.1-A-T01 — Tenant detail telemetry
# ---------------------------------------------------------------------------

@router.get("/tenants/{tenant_id}", response_model=schemas.AdminTenantDetail)
def get_admin_tenant_detail(
    tenant_id: int,
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    return svc.tenant_detail(db, _get_tenant_or_404(db, tenant_id))


# ---------------------------------------------------------------------------
# FE-1.1-A-T02 — LLM Gateway & cost telemetry
# ---------------------------------------------------------------------------

@router.get("/llm-telemetry", response_model=schemas.LlmTelemetryResponse)
def get_llm_telemetry(
    days: int = Query(30, ge=7, le=30),
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    from services.llm_metrics import llm_metrics

    period_totals = svc.period_usage_by_tenant(db).values()
    return {
        "gateway": svc.llm_gateway_snapshot(llm_metrics.get_summary()),
        "daily_usage": svc.daily_usage_series(db, days=days),
        "period_cost_usd": round(sum(u["cost_usd"] for u in period_totals), 6),
        "period_tokens": sum(u["tokens"] for u in period_totals),
        "billing_period": current_billing_period(),
    }


@router.get("/acquisition-telemetry", response_model=schemas.AcquisitionTelemetryResponse)
def get_acquisition_telemetry(
    days: int = Query(14, ge=7, le=30),
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    return svc.get_acquisition_telemetry(db, days=days)


# ---------------------------------------------------------------------------
# FE-1.1-A-T03 — Audited write controls
# ---------------------------------------------------------------------------

@router.post("/tenants/{tenant_id}/suspend", response_model=schemas.AdminTenantStatusResult)
def suspend_tenant(
    tenant_id: int,
    body: schemas.AdminActionRequest,
    current_user: models.User = Depends(require_superadmin_writes),
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_or_404(db, tenant_id)
    if current_user.tenant_id is not None and current_user.tenant_id == tenant.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Refusing to suspend the tenant that owns the acting platform admin")

    previous = tenant.status or "active"
    changed = previous != "suspended"
    if changed:
        tenant.status = "suspended"
        tenant.suspended_at = datetime.now(timezone.utc).replace(tzinfo=None)
    tenant.suspended_reason = body.reason
    audit = svc.record_audit(
        db, current_user, "tenant.suspend", tenant.id, body.reason,
        target_resource=f"tenant:{tenant.id}", metadata={"previous_status": previous, "changed": changed},
    )
    _commit_or_500(db, "tenant.suspend")
    return {"tenant_id": tenant.id, "status": tenant.status, "changed": changed, "suspended_at": tenant.suspended_at, "audit_log_id": audit.id}


@router.post("/tenants/{tenant_id}/reactivate", response_model=schemas.AdminTenantStatusResult)
def reactivate_tenant(
    tenant_id: int,
    body: schemas.AdminActionRequest,
    current_user: models.User = Depends(require_superadmin_writes),
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_or_404(db, tenant_id)
    previous = tenant.status or "active"
    changed = previous != "active"
    tenant.status = "active"
    tenant.suspended_at = None
    tenant.suspended_reason = None
    audit = svc.record_audit(
        db, current_user, "tenant.reactivate", tenant.id, body.reason,
        target_resource=f"tenant:{tenant.id}", metadata={"previous_status": previous, "changed": changed},
    )
    _commit_or_500(db, "tenant.reactivate")
    return {"tenant_id": tenant.id, "status": "active", "changed": changed, "suspended_at": None, "audit_log_id": audit.id}


@router.put("/tenants/{tenant_id}/quota-override", response_model=schemas.AdminQuotaOverrideResult)
def upsert_quota_override(
    tenant_id: int,
    body: schemas.TenantQuotaOverrideUpsert,
    current_user: models.User = Depends(require_superadmin_writes),
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_or_404(db, tenant_id)
    override = db.query(models.TenantQuotaOverride).filter(models.TenantQuotaOverride.tenant_id == tenant.id).first()
    fields = ("monthly_query_limit", "monthly_voice_minutes_limit", "max_databases")
    previous = {f: getattr(override, f) for f in fields} if override else None
    if override is None:
        override = models.TenantQuotaOverride(tenant_id=tenant.id, reason=body.reason)
        db.add(override)
    for f in fields:
        setattr(override, f, getattr(body, f))
    override.reason = body.reason
    override.updated_by_user_id = current_user.id
    audit = svc.record_audit(
        db, current_user, "tenant.quota_override", tenant.id, body.reason,
        target_resource=f"tenant:{tenant.id}:quota_override",
        metadata={"previous": previous, "new": {f: getattr(body, f) for f in fields}},
    )
    _commit_or_500(db, "tenant.quota_override")
    db.refresh(override)
    return {"override": override, "audit_log_id": audit.id}


@router.post("/tenants/{tenant_id}/revoke-keys", response_model=schemas.AdminRevokeKeysResult)
def revoke_tenant_keys(
    tenant_id: int,
    body: schemas.AdminActionRequest,
    current_user: models.User = Depends(require_superadmin_writes),
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_or_404(db, tenant_id)
    api_revoked = (
        db.query(models.ApiKey)
        .filter(models.ApiKey.tenant_id == tenant.id, models.ApiKey.status != "revoked")
        .update({models.ApiKey.status: "revoked"}, synchronize_session=False)
    )
    widgets_disabled = (
        db.query(models.WidgetKey)
        .filter(models.WidgetKey.tenant_id == tenant.id, models.WidgetKey.enabled.is_(True))
        .update({models.WidgetKey.enabled: False}, synchronize_session=False)
    )
    audit = svc.record_audit(
        db, current_user, "tenant.revoke_keys", tenant.id, body.reason,
        target_resource=f"tenant:{tenant.id}:keys",
        metadata={"api_keys_revoked": api_revoked, "widget_keys_disabled": widgets_disabled},
    )
    _commit_or_500(db, "tenant.revoke_keys")
    return {"tenant_id": tenant.id, "api_keys_revoked": api_revoked, "widget_keys_disabled": widgets_disabled, "audit_log_id": audit.id}


@router.post("/tenants/{tenant_id}/rebuild-index", response_model=schemas.AdminRebuildIndexResult)
def rebuild_tenant_index(
    tenant_id: int,
    body: schemas.AdminActionRequest,
    background_tasks: BackgroundTasks,
    current_user: models.User = Depends(require_staff_writes),
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_or_404(db, tenant_id)
    # Skip documents already being processed so duplicate jobs are never enqueued.
    docs = (
        db.query(models.Document)
        .filter(
            models.Document.tenant_id == tenant.id,
            models.Document.is_deleted.is_(False),
            models.Document.status != "Processing",
        )
        .all()
    )
    for doc in docs:
        doc.status = "Processing"
        doc.progress = 0.05
        doc.error_message = None
    use_celery = bool(os.getenv("CELERY_BROKER_URL"))
    dispatch = "none" if not docs else ("celery" if use_celery else "background")
    audit = svc.record_audit(
        db, current_user, "tenant.rebuild_index", tenant.id, body.reason,
        target_resource=f"tenant:{tenant.id}:index",
        metadata={"documents_queued": len(docs), "dispatch": dispatch},
    )
    _commit_or_500(db, "tenant.rebuild_index")

    # Enqueue only after the commit so workers observe the Processing state.
    from routers.documents import reembed_stored_chunks

    for doc in docs:
        if use_celery:
            try:
                from ingestion.task_queue import reindex_document_task
                doc.celery_task_id = reindex_document_task.delay(doc.id, tenant.id).id
                continue
            except Exception:
                logger.exception("Celery enqueue failed for document %s; falling back to background task", doc.id)
        background_tasks.add_task(reembed_stored_chunks, doc.id, tenant.id)
    if use_celery and docs:
        db.commit()

    try:
        from services.llm_cache_service import llm_cache
        llm_cache.bump_tenant_doc_epoch(tenant.id)
    except Exception:
        logger.debug("doc_epoch bump skipped for tenant %s", tenant.id)

    return {"tenant_id": tenant.id, "documents_queued": len(docs), "dispatch": dispatch, "audit_log_id": audit.id}


# ---------------------------------------------------------------------------
# FE-1.1-A-T04 — Audit log
# ---------------------------------------------------------------------------

def _build_audit_query(
    db: Session,
    action: Optional[str] = None,
    target_tenant_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    from_date: Optional[datetime] = None,
    to_date: Optional[datetime] = None,
):
    q = db.query(models.PlatformAuditLog)
    if action:
        q = q.filter(models.PlatformAuditLog.action == action)
    if target_tenant_id is not None:
        q = q.filter(models.PlatformAuditLog.target_tenant_id == target_tenant_id)
    if actor_email and actor_email.strip():
        pattern = f"%{actor_email.strip().lower()}%"
        q = q.filter(func.lower(models.PlatformAuditLog.actor_email).like(pattern))
    if from_date is not None:
        dt_from = from_date.astimezone(timezone.utc).replace(tzinfo=None) if from_date.tzinfo else from_date
        q = q.filter(models.PlatformAuditLog.created_at >= dt_from)
    if to_date is not None:
        dt_to = to_date.astimezone(timezone.utc).replace(tzinfo=None) if to_date.tzinfo else to_date
        q = q.filter(models.PlatformAuditLog.created_at <= dt_to)
    return q


@router.get("/audit-logs", response_model=schemas.AdminAuditLogPage)
def list_audit_logs(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    action: Optional[schemas.PlatformAdminAction] = None,
    target_tenant_id: Optional[int] = Query(None, ge=1),
    actor_email: Optional[str] = Query(None, max_length=255),
    from_date: Optional[datetime] = None,
    to_date: Optional[datetime] = None,
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    q = _build_audit_query(
        db,
        action=action,
        target_tenant_id=target_tenant_id,
        actor_email=actor_email,
        from_date=from_date,
        to_date=to_date,
    )
    total = q.count()
    items = (
        q.order_by(models.PlatformAuditLog.created_at.desc(), models.PlatformAuditLog.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/audit-logs/export")
def export_audit_logs(
    format: Literal["csv", "json"] = Query("csv"),
    action: Optional[schemas.PlatformAdminAction] = None,
    target_tenant_id: Optional[int] = Query(None, ge=1),
    actor_email: Optional[str] = Query(None, max_length=255),
    from_date: Optional[datetime] = None,
    to_date: Optional[datetime] = None,
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    q = _build_audit_query(
        db,
        action=action,
        target_tenant_id=target_tenant_id,
        actor_email=actor_email,
        from_date=from_date,
        to_date=to_date,
    )
    rows = (
        q.order_by(models.PlatformAuditLog.created_at.desc(), models.PlatformAuditLog.id.desc())
        .limit(5000)
        .all()
    )
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if format == "json":
        payload = [
            {
                "id": r.id,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "actor_user_id": r.actor_user_id,
                "actor_email": r.actor_email,
                "action": r.action,
                "target_tenant_id": r.target_tenant_id,
                "target_resource": r.target_resource,
                "reason": r.reason,
                "metadata_json": r.metadata_json or {},
            }
            for r in rows
        ]
        return StreamingResponse(
            iter([json.dumps(payload, indent=2)]),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="platform-audit-{ts}.json"'},
        )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "created_at", "actor_user_id", "actor_email", "action", "target_tenant_id", "target_resource", "reason", "metadata_json"])
    for r in rows:
        writer.writerow([
            r.id,
            r.created_at.isoformat() if r.created_at else "",
            r.actor_user_id or "",
            r.actor_email or "",
            r.action,
            r.target_tenant_id if r.target_tenant_id is not None else "",
            r.target_resource or "",
            r.reason,
            json.dumps(r.metadata_json or {}, sort_keys=True),
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="platform-audit-{ts}.csv"'},
    )


# ---------------------------------------------------------------------------
# Tenant Operations: Users, Billing & Plan, Diagnostics
# ---------------------------------------------------------------------------

@router.get("/tenants/{tenant_id}/users", response_model=List[schemas.AdminTenantUserItem])
def get_admin_tenant_users(
    tenant_id: int,
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    _get_tenant_or_404(db, tenant_id)
    return svc.tenant_users(db, tenant_id)


@router.post(
    "/tenants/{tenant_id}/users/{user_id}/revoke-sessions",
    response_model=schemas.AdminSessionRevokeResult,
)
def revoke_tenant_user_sessions(
    tenant_id: int,
    user_id: int,
    body: schemas.AdminActionRequest,
    current_user: models.User = Depends(require_superadmin_writes),
    db: Session = Depends(get_db),
):
    _get_tenant_or_404(db, tenant_id)
    target = (
        db.query(models.User)
        .filter(models.User.id == user_id, models.User.tenant_id == tenant_id)
        .first()
    )
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant user not found")

    target.token_version = (getattr(target, "token_version", None) or 1) + 1
    audit = svc.record_audit(
        db,
        current_user,
        "tenant.user_revoke_sessions",
        target_tenant_id=tenant_id,
        reason=body.reason,
        target_resource=f"user:{target.id}",
        metadata={"email": target.email, "new_token_version": target.token_version},
    )
    _commit_or_500(db, "tenant.user_revoke_sessions")
    return {
        "user_id": target.id,
        "tenant_id": tenant_id,
        "token_version": int(target.token_version),
        "audit_log_id": audit.id,
    }


@router.get("/tenants/{tenant_id}/billing", response_model=schemas.AdminTenantBillingResponse)
def get_admin_tenant_billing(
    tenant_id: int,
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    return svc.tenant_billing(db, _get_tenant_or_404(db, tenant_id))


@router.patch("/tenants/{tenant_id}/plan", response_model=schemas.AdminTenantBillingResponse)
def update_admin_tenant_plan(
    tenant_id: int,
    body: schemas.AdminTenantPlanUpdateRequest,
    current_user: models.User = Depends(require_superadmin_writes),
    db: Session = Depends(get_db),
):
    from services import billing_service

    tenant = _get_tenant_or_404(db, tenant_id)
    sub = billing_service.get_or_init_subscription(db, tenant.id)
    prev_plan = getattr(tenant, "plan", None)
    prev_tier = sub.plan_tier
    prev_period_end = sub.current_period_end.isoformat() if sub.current_period_end else None

    if body.plan_tier is not None:
        spec = billing_service.PLAN_CATALOG[body.plan_tier]
        tenant.plan = spec["display_name"]
        sub.plan_tier = body.plan_tier
        if sub.status in ("canceled", "cancelled", "past_due", "unpaid"):
            sub.status = "active"

    if body.extend_trial_days is not None:
        now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
        base_dt = sub.current_period_end if (sub.current_period_end and sub.current_period_end > now_naive) else now_naive
        sub.current_period_end = base_dt + timedelta(days=int(body.extend_trial_days))
        if not sub.status or sub.status in ("canceled", "cancelled"):
            sub.status = "trialing"

    svc.record_audit(
        db,
        current_user,
        "tenant.plan_update",
        target_tenant_id=tenant.id,
        reason=body.reason,
        target_resource=f"tenant:{tenant.id}:plan",
        metadata={
            "previous_plan": prev_plan,
            "new_plan": tenant.plan,
            "previous_tier": prev_tier,
            "new_tier": sub.plan_tier,
            "previous_period_end": prev_period_end,
            "new_period_end": sub.current_period_end.isoformat() if sub.current_period_end else None,
            "extend_trial_days": body.extend_trial_days,
        },
    )
    _commit_or_500(db, "tenant.plan_update")
    db.refresh(tenant)
    return svc.tenant_billing(db, tenant)


@router.get("/tenants/{tenant_id}/diagnostics", response_model=schemas.AdminTenantDiagnosticsResponse)
def get_admin_tenant_diagnostics(
    tenant_id: int,
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    _get_tenant_or_404(db, tenant_id)
    return svc.tenant_diagnostics(db, tenant_id)


# ---------------------------------------------------------------------------
# Platform Announcements & Maintenance Banners
# ---------------------------------------------------------------------------

@router.get("/announcements", response_model=List[schemas.PlatformAnnouncementResponse])
def list_platform_announcements(
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    return (
        db.query(models.PlatformAnnouncement)
        .order_by(models.PlatformAnnouncement.created_at.desc(), models.PlatformAnnouncement.id.desc())
        .all()
    )


@router.post(
    "/announcements",
    status_code=status.HTTP_201_CREATED,
    response_model=schemas.PlatformAnnouncementResponse,
)
def create_platform_announcement(
    body: schemas.PlatformAnnouncementCreate,
    current_user: models.User = Depends(require_superadmin_writes),
    db: Session = Depends(get_db),
):
    item = models.PlatformAnnouncement(
        title=body.title,
        message=body.message,
        severity=body.severity,
        is_active=body.is_active,
        starts_at=body.starts_at.astimezone(timezone.utc).replace(tzinfo=None) if (body.starts_at and body.starts_at.tzinfo) else body.starts_at,
        ends_at=body.ends_at.astimezone(timezone.utc).replace(tzinfo=None) if (body.ends_at and body.ends_at.tzinfo) else body.ends_at,
        created_by_user_id=current_user.id,
    )
    db.add(item)
    db.flush()
    svc.record_audit(
        db,
        current_user,
        "platform.announcement_create",
        target_tenant_id=None,
        reason=body.reason,
        target_resource=f"announcement:{item.id}",
        metadata={"title": item.title, "severity": item.severity, "is_active": item.is_active},
    )
    _commit_or_500(db, "platform.announcement_create")
    db.refresh(item)
    return item


@router.patch("/announcements/{announcement_id}", response_model=schemas.PlatformAnnouncementResponse)
def update_platform_announcement(
    announcement_id: int,
    body: schemas.PlatformAnnouncementUpdate,
    current_user: models.User = Depends(require_superadmin_writes),
    db: Session = Depends(get_db),
):
    item = (
        db.query(models.PlatformAnnouncement)
        .filter(models.PlatformAnnouncement.id == announcement_id)
        .first()
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")

    if body.title is not None:
        item.title = body.title.strip()
    if body.message is not None:
        item.message = body.message.strip()
    if body.severity is not None:
        item.severity = body.severity
    if body.is_active is not None:
        item.is_active = body.is_active
    if body.starts_at is not None:
        item.starts_at = body.starts_at.astimezone(timezone.utc).replace(tzinfo=None) if body.starts_at.tzinfo else body.starts_at
    if body.ends_at is not None:
        item.ends_at = body.ends_at.astimezone(timezone.utc).replace(tzinfo=None) if body.ends_at.tzinfo else body.ends_at

    svc.record_audit(
        db,
        current_user,
        "platform.announcement_update",
        target_tenant_id=None,
        reason=body.reason,
        target_resource=f"announcement:{item.id}",
        metadata={"title": item.title, "severity": item.severity, "is_active": item.is_active},
    )
    _commit_or_500(db, "platform.announcement_update")
    db.refresh(item)
    return item


@system_router.get("/announcements/active", response_model=List[schemas.PlatformAnnouncementResponse])
def get_active_platform_announcements(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
    items = (
        db.query(models.PlatformAnnouncement)
        .filter(models.PlatformAnnouncement.is_active.is_(True))
        .order_by(models.PlatformAnnouncement.created_at.desc(), models.PlatformAnnouncement.id.desc())
        .all()
    )
    active = []
    for item in items:
        if item.starts_at is not None and item.starts_at > now_naive:
            continue
        if item.ends_at is not None and item.ends_at < now_naive:
            continue
        active.append(item)
    return active


# ---------------------------------------------------------------------------
# Platform Team Management (/api/admin/team)
# ---------------------------------------------------------------------------

def _get_platform_member_or_404(db: Session, user_id: int) -> models.User:
    target = db.query(models.User).filter(models.User.id == user_id).first()
    if target is None or auth.get_platform_role(target) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Platform team member not found",
        )
    return target


@router.get("/team", response_model=List[schemas.PlatformTeamMemberOut])
def list_platform_team_members(
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    return svc.list_platform_team(db)


@router.post(
    "/team",
    status_code=status.HTTP_201_CREATED,
    response_model=schemas.PlatformTeamCreateResponse,
)
def create_platform_team_member(
    body: schemas.PlatformTeamCreateRequest,
    current_user: models.User = Depends(require_superadmin_writes),
    db: Session = Depends(get_db),
):
    normalized_email = body.email.strip().lower()
    existing = (
        db.query(models.User)
        .filter(func.lower(models.User.email) == normalized_email)
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user with this email already exists",
        )

    raw_password = body.password if body.password is not None else secrets.token_urlsafe(12)
    is_superadmin = body.platform_role == "superadmin"
    role_label = "Platform Superadmin" if is_superadmin else "Platform Support"

    new_user = models.User(
        email=normalized_email,
        full_name=body.full_name,
        hashed_password=auth.get_password_hash(raw_password),
        tenant_id=None,
        platform_role=body.platform_role,
        is_platform_admin=is_superadmin,
        role=role_label,
        is_active=True,
        is_verified=True,
    )
    db.add(new_user)
    db.flush()

    svc.record_audit(
        db,
        current_user,
        "team.member_created",
        target_tenant_id=None,
        reason=body.reason,
        target_resource=f"user:{new_user.id}",
        metadata={"platform_role": body.platform_role, "email": new_user.email},
    )
    _commit_or_500(db, "team.member_created")
    db.refresh(new_user)

    email_sent = False
    try:
        from services import email_service

        email_sent = bool(
            email_service.send_email(
                to=new_user.email,
                subject="Your DataSpeakAI Platform Team Account",
                text_body=(
                    f"Hello {new_user.full_name or new_user.email},\n\n"
                    f"Your DataSpeakAI {role_label} account ({new_user.email}) has been provisioned.\n"
                    "Please obtain your temporary password directly from your platform superadmin "
                    "and change it after signing in.\n"
                ),
            )
        )
    except Exception:
        logger.exception("Best-effort welcome email failed for platform user %s", new_user.id)

    return {
        "member": new_user,
        "temporary_password": raw_password if not body.password else None,
        "email_sent": email_sent,
    }


@router.patch("/team/{user_id}", response_model=schemas.PlatformTeamMemberOut)
def update_platform_team_member(
    user_id: int,
    body: schemas.PlatformTeamUpdateRequest,
    current_user: models.User = Depends(require_superadmin_writes),
    db: Session = Depends(get_db),
):
    target = _get_platform_member_or_404(db, user_id)

    if target.id == current_user.id and body.is_active is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot deactivate your own platform account",
        )

    old_role = auth.get_platform_role(target)
    old_active = auth.is_user_active(target)
    new_role = body.platform_role if body.platform_role is not None else old_role
    new_active = body.is_active if body.is_active is not None else old_active

    if old_role == "superadmin" and old_active and (new_role != "superadmin" or not new_active):
        if svc.count_active_superadmins(db) <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot demote or deactivate the last active platform superadmin",
            )

    role_changed = body.platform_role is not None and body.platform_role != old_role
    active_changed = body.is_active is not None and body.is_active != old_active

    if body.platform_role is not None:
        is_superadmin = body.platform_role == "superadmin"
        target.platform_role = body.platform_role
        target.is_platform_admin = is_superadmin
        target.role = "Platform Superadmin" if is_superadmin else "Platform Support"

    if body.is_active is not None:
        target.is_active = body.is_active

    if body.full_name is not None:
        target.full_name = body.full_name

    if role_changed or active_changed:
        target.token_version = (getattr(target, "token_version", None) or 1) + 1

    if active_changed and new_active is False:
        audit_action = "team.deactivated"
    elif active_changed and new_active is True:
        audit_action = "team.reactivated"
    else:
        audit_action = "team.role_updated"

    svc.record_audit(
        db,
        current_user,
        audit_action,
        target_tenant_id=None,
        reason=body.reason,
        target_resource=f"user:{target.id}",
        metadata={
            "previous_role": old_role,
            "new_role": new_role,
            "previous_active": old_active,
            "new_active": new_active,
            "role_changed": role_changed,
            "active_changed": active_changed,
        },
    )
    _commit_or_500(db, audit_action)
    db.refresh(target)
    return target


@router.post("/team/{user_id}/reset-password", response_model=schemas.PlatformTeamResetPasswordResponse)
def reset_platform_team_member_password(
    user_id: int,
    body: schemas.PlatformTeamResetPasswordRequest,
    current_user: models.User = Depends(require_superadmin_writes),
    db: Session = Depends(get_db),
):
    target = _get_platform_member_or_404(db, user_id)

    raw_pw = body.password if body.password is not None else secrets.token_urlsafe(12)
    target.hashed_password = auth.get_password_hash(raw_pw)
    target.token_version = (getattr(target, "token_version", None) or 1) + 1

    svc.record_audit(
        db,
        current_user,
        "team.password_reset",
        target_tenant_id=None,
        reason=body.reason,
        target_resource=f"user:{target.id}",
        metadata={"email": target.email},
    )
    _commit_or_500(db, "team.password_reset")
    return {"temporary_password": raw_pw}


@router.post("/team/{user_id}/revoke-sessions", response_model=schemas.AdminSessionRevokeResult)
def revoke_platform_team_member_sessions(
    user_id: int,
    body: schemas.AdminActionRequest,
    current_user: models.User = Depends(require_superadmin_writes),
    db: Session = Depends(get_db),
):
    target = _get_platform_member_or_404(db, user_id)
    target.token_version = (getattr(target, "token_version", None) or 1) + 1

    audit = svc.record_audit(
        db,
        current_user,
        "team.revoke_sessions",
        target_tenant_id=None,
        reason=body.reason,
        target_resource=f"user:{target.id}",
        metadata={"email": target.email, "new_token_version": target.token_version},
    )
    _commit_or_500(db, "team.revoke_sessions")
    return {
        "user_id": target.id,
        "tenant_id": None,
        "token_version": int(target.token_version),
        "audit_log_id": audit.id,
    }
