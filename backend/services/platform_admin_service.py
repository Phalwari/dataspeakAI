"""
Platform Superadmin console aggregates and audit helpers (Phase FE-1).

Privacy boundary: every helper here returns counts, limits, and spend
aggregates only. Nothing in this module may read or return tenant chat
messages, SQL text/rows, document content, or key material.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from services.usage_ledger_service import current_billing_period, get_tenant_plan_limits

TELEMETRY_SERIES_DAYS = 30


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _month_start(now: datetime) -> datetime:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def superadmin_writes_enabled() -> bool:
    """Runtime kill-switch for mutations (pathway §12.2). Default: enabled."""
    return os.getenv("SUPERADMIN_WRITE_ACTIONS_ENABLED", "true").strip().lower() in ("true", "1", "yes")


def effective_limits(db: Session, tenant_id: int) -> Dict[str, Any]:
    """Plan limits overlaid with any platform-operator ``TenantQuotaOverride``."""
    policy = get_tenant_plan_limits(db, tenant_id)
    override = (
        db.query(models.TenantQuotaOverride)
        .filter(models.TenantQuotaOverride.tenant_id == tenant_id)
        .first()
    )
    limits: Dict[str, Any] = {
        "plan": policy["plan"],
        "token_limit": policy["token_limit"],
        "billable_units_limit": policy["billable_units_limit"],
        "monthly_query_limit": None,
        "monthly_voice_minutes_limit": None,
        "max_databases": None,
        "quota_source": policy.get("quota_source", "default"),
    }
    if override is not None:
        limits["monthly_query_limit"] = override.monthly_query_limit
        limits["monthly_voice_minutes_limit"] = override.monthly_voice_minutes_limit
        limits["max_databases"] = override.max_databases
        limits["quota_source"] = "override"
    return limits


def period_usage_by_tenant(
    db: Session,
    tenant_ids: Optional[Iterable[int]] = None,
    billing_period: Optional[str] = None,
) -> Dict[int, Dict[str, float]]:
    """One grouped aggregate over the usage ledger for the current billing period."""
    period = billing_period or current_billing_period()
    q = (
        db.query(
            models.UsageLedgerEntry.tenant_id,
            func.coalesce(func.sum(models.UsageLedgerEntry.provider_total_tokens), 0),
            func.coalesce(func.sum(models.UsageLedgerEntry.billable_units), 0),
            func.coalesce(func.sum(models.UsageLedgerEntry.operational_cost_usd), 0.0),
        )
        .filter(models.UsageLedgerEntry.billing_period == period)
    )
    if tenant_ids is not None:
        q = q.filter(models.UsageLedgerEntry.tenant_id.in_(list(tenant_ids)))
    rows = q.group_by(models.UsageLedgerEntry.tenant_id).all()
    return {
        int(tid): {"tokens": int(tokens or 0), "billable_units": int(units or 0), "cost_usd": round(float(cost or 0.0), 6)}
        for tid, tokens, units, cost in rows
    }


def _grouped_count(db: Session, column, *filters) -> Dict[int, int]:
    q = db.query(column, func.count()).filter(column.isnot(None))
    for f in filters:
        q = q.filter(f)
    return {int(tid): int(n) for tid, n in q.group_by(column).all()}


def tenant_resource_counts(db: Session) -> Dict[str, Dict[int, int]]:
    """Per-tenant counts in a fixed number of grouped queries (no N+1)."""
    month_start = _month_start(_utc_now_naive())
    return {
        "users": _grouped_count(db, models.User.tenant_id),
        "databases": _grouped_count(db, models.DatabaseConnection.tenant_id),
        "queries": _grouped_count(db, models.QueryLog.tenant_id),
        "period_queries": _grouped_count(db, models.QueryLog.tenant_id, models.QueryLog.created_at >= month_start),
        "documents": _grouped_count(db, models.Document.tenant_id, models.Document.is_deleted.is_(False)),
        "active_api_keys": _grouped_count(db, models.ApiKey.tenant_id, models.ApiKey.status == "active"),
        "enabled_widget_keys": _grouped_count(db, models.WidgetKey.tenant_id, models.WidgetKey.enabled.is_(True)),
    }


def usage_percent(limits: Dict[str, Any], period_queries: int, period_units: int) -> int:
    """Usage against the operator query override when set, else against plan billable units."""
    if limits.get("monthly_query_limit") is not None:
        used, cap = period_queries, limits["monthly_query_limit"]
    else:
        used, cap = period_units, limits.get("billable_units_limit") or 0
    if cap <= 0:
        return 100 if used > 0 else 0
    return min(100, max(0, int(used * 100 / cap)))


def tenant_detail(db: Session, tenant: models.Tenant) -> Dict[str, Any]:
    counts = tenant_resource_counts(db)
    usage = period_usage_by_tenant(db, [tenant.id]).get(tenant.id, {"tokens": 0, "billable_units": 0, "cost_usd": 0.0})
    limits = effective_limits(db, tenant.id)
    period_queries = counts["period_queries"].get(tenant.id, 0)
    return {
        "id": tenant.id,
        "company": tenant.name,
        "status": tenant.status or "active",
        "suspended_at": tenant.suspended_at,
        "suspended_reason": tenant.suspended_reason,
        "created_at": tenant.created_at,
        "billing_period": current_billing_period(),
        "limits": limits,
        "period_usage": {
            "tokens": usage["tokens"],
            "billable_units": usage["billable_units"],
            "cost_usd": usage["cost_usd"],
            "queries": period_queries,
        },
        "usage_percent": usage_percent(limits, period_queries, usage["billable_units"]),
        "counts": {
            "users": counts["users"].get(tenant.id, 0),
            "databases": counts["databases"].get(tenant.id, 0),
            "documents": counts["documents"].get(tenant.id, 0),
            "active_api_keys": counts["active_api_keys"].get(tenant.id, 0),
            "enabled_widget_keys": counts["enabled_widget_keys"].get(tenant.id, 0),
            "total_queries": counts["queries"].get(tenant.id, 0),
        },
    }


def daily_usage_series(db: Session, days: int = TELEMETRY_SERIES_DAYS, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Zero-filled per-day platform tokens and operational cost for the last ``days`` days (UTC)."""
    today = (now or _utc_now_naive()).date()
    start_day = today - timedelta(days=days - 1)
    start = datetime(start_day.year, start_day.month, start_day.day)
    day_col = func.date(models.UsageLedgerEntry.created_at)
    rows = (
        db.query(
            day_col,
            func.coalesce(func.sum(models.UsageLedgerEntry.provider_total_tokens), 0),
            func.coalesce(func.sum(models.UsageLedgerEntry.operational_cost_usd), 0.0),
        )
        .filter(models.UsageLedgerEntry.created_at >= start)
        .group_by(day_col)
        .all()
    )
    by_day = {str(d)[:10]: (int(tokens or 0), float(cost or 0.0)) for d, tokens, cost in rows if d is not None}
    series = []
    for offset in range(days):
        key = (start_day + timedelta(days=offset)).isoformat()
        tokens, cost = by_day.get(key, (0, 0.0))
        series.append({"date": key, "tokens": tokens, "cost_usd": round(cost, 6)})
    return series


def llm_gateway_snapshot(summary: Dict[str, Any]) -> Dict[str, Any]:
    """Project ``llm_metrics.get_summary()`` onto the admin payload (drops per-tenant usage)."""
    total = int(summary.get("total_requests") or 0)
    errors_by_status = {str(k): int(v) for k, v in (summary.get("errors_by_status") or {}).items()}
    error_count = sum(errors_by_status.values())
    keys = summary.get("keys") or {}
    key_details = []
    for masked_key, stat in sorted((keys.get("details") or {}).items()):
        key_details.append({
            "masked_key": str(masked_key),
            "provider": stat.get("provider"),
            "success": int(stat.get("success") or 0),
            "rate_limited": int(stat.get("rate_limited") or 0),
            "failures": int(stat.get("failures") or 0),
            "in_cooldown": bool(stat.get("in_cooldown")),
            "cooldown_remaining_sec": int(stat.get("cooldown_remaining_sec") or 0),
        })
    return {
        "total_requests": total,
        "total_tokens": dict(summary.get("total_tokens") or {}),
        "latency_ms": dict(summary.get("latency_ms") or {}),
        "ttft_ms": dict(summary.get("ttft_ms") or {}),
        "error_count": error_count,
        "error_rate": round(error_count / total, 4) if total else 0.0,
        "errors_by_status": errors_by_status,
        "requests_by_tier": {str(k): int(v) for k, v in (summary.get("requests_by_tier") or {}).items()},
        "requests_by_provider": {str(k): int(v) for k, v in (summary.get("requests_by_provider") or {}).items()},
        "keys": {
            "total_tracked": int(keys.get("total_tracked") or 0),
            "active": int(keys.get("active") or 0),
            "in_cooldown": int(keys.get("in_cooldown") or 0),
            "details": key_details,
        },
    }


def record_audit(
    db: Session,
    actor: models.User,
    action: str,
    target_tenant_id: Optional[int],
    reason: str,
    target_resource: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> models.PlatformAuditLog:
    """Stage one operator audit row; the caller commits it with the mutation."""
    entry = models.PlatformAuditLog(
        actor_user_id=actor.id,
        actor_email=actor.email,
        action=action,
        target_tenant_id=target_tenant_id,
        target_resource=target_resource,
        reason=reason,
        metadata_json=metadata or {},
    )
    db.add(entry)
    return entry
