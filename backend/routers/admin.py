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

import logging
import os
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import require_platform_staff, require_platform_superadmin
from services import platform_admin_service as svc
from services.usage_ledger_service import current_billing_period

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["Platform Admin"])

WRITES_DISABLED_DETAIL = {
    "code": "SUPERADMIN_WRITES_DISABLED",
    "message": "Superadmin write actions are disabled on this deployment.",
}


def require_superadmin_writes(current_user: models.User = Depends(require_platform_superadmin)) -> models.User:
    if not svc.superadmin_writes_enabled():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=dict(WRITES_DISABLED_DETAIL))
    return current_user


def require_staff_writes(current_user: models.User = Depends(require_platform_staff)) -> models.User:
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
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    from services.llm_metrics import llm_metrics

    period_totals = svc.period_usage_by_tenant(db).values()
    return {
        "gateway": svc.llm_gateway_snapshot(llm_metrics.get_summary()),
        "daily_usage": svc.daily_usage_series(db),
        "period_cost_usd": round(sum(u["cost_usd"] for u in period_totals), 6),
        "period_tokens": sum(u["tokens"] for u in period_totals),
        "billing_period": current_billing_period(),
    }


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

@router.get("/audit-logs", response_model=schemas.AdminAuditLogPage)
def list_audit_logs(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    action: Optional[schemas.PlatformAdminAction] = None,
    target_tenant_id: Optional[int] = Query(None, ge=1),
    current_user: models.User = Depends(require_platform_staff),
    db: Session = Depends(get_db),
):
    q = db.query(models.PlatformAuditLog)
    if action:
        q = q.filter(models.PlatformAuditLog.action == action)
    if target_tenant_id is not None:
        q = q.filter(models.PlatformAuditLog.target_tenant_id == target_tenant_id)
    total = q.count()
    items = (
        q.order_by(models.PlatformAuditLog.created_at.desc(), models.PlatformAuditLog.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}
