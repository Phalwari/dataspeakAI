"""
Platform Superadmin console aggregates and audit helpers (Phase FE-1).

Privacy boundary: every helper here returns counts, limits, and spend
aggregates only. Nothing in this module may read or return tenant chat
messages, SQL text/rows, document content, or key material.
"""

from __future__ import annotations

import os
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

import models
from services.usage_ledger_service import current_billing_period, get_tenant_plan_limits

TELEMETRY_SERIES_DAYS = 30


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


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


def effective_limits_by_tenant(
    db: Session,
    tenants: Sequence[models.Tenant],
    *,
    subs_by_tenant: Optional[Dict[int, models.Subscription]] = None,
) -> Dict[int, Dict[str, Any]]:
    """Batch-resolve effective plan + override limits for ``tenants`` without per-tenant N+1 queries."""
    if not tenants:
        return {}

    from services import billing_service

    tenant_ids = [t.id for t in tenants]
    subs = subs_by_tenant if subs_by_tenant is not None else latest_subscriptions_by_tenant(db)
    overrides_by_tenant: Dict[int, models.TenantQuotaOverride] = {
        int(o.tenant_id): o
        for o in db.query(models.TenantQuotaOverride)
        .filter(models.TenantQuotaOverride.tenant_id.in_(tenant_ids))
        .all()
    }
    rate_limits_by_tenant: Dict[Tuple[int, str], int] = {}
    for rl in (
        db.query(models.RateLimit)
        .filter(
            models.RateLimit.tenant_id.in_(tenant_ids),
            models.RateLimit.endpoint_group.in_(("monthly_billable_units", "monthly_tokens")),
        )
        .order_by(models.RateLimit.id.desc())
        .all()
    ):
        if rl.tenant_id is not None and rl.max_requests_per_min is not None:
            rate_limits_by_tenant.setdefault(
                (int(rl.tenant_id), str(rl.endpoint_group)),
                max(0, int(rl.max_requests_per_min)),
            )

    result: Dict[int, Dict[str, Any]] = {}
    for t in tenants:
        sub = subs.get(t.id)
        if sub is not None:
            effective_tier = billing_service._effective_tier_for_subscription(sub)
            if sub.stripe_id or sub.stripe_customer_id or (sub.last_event_created or 0) > 0:
                quota_source = "subscription"
            else:
                quota_source = "plan_policy" if getattr(t, "plan", None) else "default"
        else:
            effective_tier = billing_service.normalize_plan_tier(getattr(t, "plan", None))
            quota_source = "plan_policy" if getattr(t, "plan", None) else "default"

        spec = billing_service.PLAN_CATALOG[effective_tier]
        limits: Dict[str, Any] = {
            "plan": spec["display_name"],
            "token_limit": int(spec["monthly_tokens"]),
            "billable_units_limit": int(spec["monthly_billable_units"]),
            "monthly_query_limit": None,
            "monthly_voice_minutes_limit": None,
            "max_databases": None,
            "quota_source": quota_source,
        }
        if (t.id, "monthly_billable_units") in rate_limits_by_tenant:
            limits["billable_units_limit"] = rate_limits_by_tenant[(t.id, "monthly_billable_units")]
            limits["quota_source"] = "plan_policy"
        if (t.id, "monthly_tokens") in rate_limits_by_tenant:
            limits["token_limit"] = rate_limits_by_tenant[(t.id, "monthly_tokens")]
            limits["quota_source"] = "plan_policy"

        override = overrides_by_tenant.get(t.id)
        if override is not None:
            limits["monthly_query_limit"] = override.monthly_query_limit
            limits["monthly_voice_minutes_limit"] = override.monthly_voice_minutes_limit
            limits["max_databases"] = override.max_databases
            limits["quota_source"] = "override"
        result[t.id] = limits

    return result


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


def period_voice_minutes_by_tenant(
    db: Session,
    tenant_ids: Optional[Iterable[int]] = None,
    billing_period: Optional[str] = None,
) -> Dict[int, int]:
    """Sum voice_call billable units (minutes) per tenant for the billing period.

    Matches ``usage_ledger_service.check_voice_minutes_quota`` so console figures
    always agree with runtime enforcement.
    """
    period = billing_period or current_billing_period()
    q = (
        db.query(
            models.UsageLedgerEntry.tenant_id,
            func.coalesce(func.sum(models.UsageLedgerEntry.billable_units), 0),
        )
        .filter(
            models.UsageLedgerEntry.billing_period == period,
            models.UsageLedgerEntry.feature == "voice_call",
        )
    )
    if tenant_ids is not None:
        ids = list(tenant_ids)
        if not ids:
            return {}
        q = q.filter(models.UsageLedgerEntry.tenant_id.in_(ids))
    return {int(tid): int(minutes or 0) for tid, minutes in q.group_by(models.UsageLedgerEntry.tenant_id).all()}


def compute_quota_remaining(
    limits: Dict[str, Any],
    period_usage: Dict[str, Any],
    databases_count: int,
) -> Dict[str, Optional[int]]:
    """Compute live remaining quota figures from effective limits and current usage."""
    query_limit = limits.get("monthly_query_limit")
    db_limit = limits.get("max_databases")
    voice_limit = limits.get("monthly_voice_minutes_limit")
    billable_limit = int(limits.get("billable_units_limit") or 0)
    token_limit = int(limits.get("token_limit") or 0)

    return {
        "queries_remaining": max(0, int(query_limit) - int(period_usage.get("queries") or 0)) if query_limit is not None else None,
        "billable_units_remaining": max(0, billable_limit - int(period_usage.get("billable_units") or 0)),
        "tokens_remaining": max(0, token_limit - int(period_usage.get("tokens") or 0)),
        "databases_remaining": max(0, int(db_limit) - int(databases_count or 0)) if db_limit is not None else None,
        "voice_minutes_remaining": max(0, int(voice_limit) - int(period_usage.get("voice_minutes") or 0)) if voice_limit is not None else None,
    }


def tenant_detail(db: Session, tenant: models.Tenant) -> Dict[str, Any]:
    counts = tenant_resource_counts(db)
    usage = period_usage_by_tenant(db, [tenant.id]).get(tenant.id, {"tokens": 0, "billable_units": 0, "cost_usd": 0.0})
    voice_minutes = period_voice_minutes_by_tenant(db, [tenant.id]).get(tenant.id, 0)
    limits = effective_limits(db, tenant.id)
    period_queries = counts["period_queries"].get(tenant.id, 0)
    databases_count = counts["databases"].get(tenant.id, 0)
    period_usage_payload = {
        "tokens": usage["tokens"],
        "billable_units": usage["billable_units"],
        "cost_usd": usage["cost_usd"],
        "queries": period_queries,
        "voice_minutes": voice_minutes,
    }
    return {
        "id": tenant.id,
        "company": tenant.name,
        "status": tenant.status or "active",
        "suspended_at": tenant.suspended_at,
        "suspended_reason": tenant.suspended_reason,
        "created_at": tenant.created_at,
        "billing_period": current_billing_period(),
        "limits": limits,
        "period_usage": period_usage_payload,
        "quota_remaining": compute_quota_remaining(limits, period_usage_payload, databases_count),
        "usage_percent": usage_percent(limits, period_queries, usage["billable_units"]),
        "counts": {
            "users": counts["users"].get(tenant.id, 0),
            "databases": databases_count,
            "documents": counts["documents"].get(tenant.id, 0),
            "active_api_keys": counts["active_api_keys"].get(tenant.id, 0),
            "enabled_widget_keys": counts["enabled_widget_keys"].get(tenant.id, 0),
            "total_queries": counts["queries"].get(tenant.id, 0),
        },
        "acquisition_source": getattr(tenant, "acquisition_source", None),
        "acquisition_medium": getattr(tenant, "acquisition_medium", None),
        "acquisition_campaign": getattr(tenant, "acquisition_campaign", None),
        "acquisition_referrer": getattr(tenant, "acquisition_referrer", None),
        "acquisition_landing_path": getattr(tenant, "acquisition_landing_path", None),
    }


def get_acquisition_telemetry(
    db: Session,
    days: int = 14,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Aggregate first-party marketing telemetry and tenant signups for the last ``days`` UTC days."""
    window_days = max(1, min(90, int(days)))
    today = (now or _utc_now_naive()).date()
    start_day = today - timedelta(days=window_days - 1)
    start_dt = datetime(start_day.year, start_day.month, start_day.day)

    M = models.MarketingTelemetryEvent
    events = (
        db.query(
            M.event_type,
            M.path,
            M.utm_source,
            M.utm_medium,
            M.utm_campaign,
            M.referrer_host,
            M.visitor_day_hash,
            M.tenant_id,
            M.created_at,
        )
        .filter(M.created_at >= start_dt)
        .order_by(M.created_at.desc())
        .limit(50_000)
        .all()
    )

    unique_visitors_set: set[str] = set()
    pageviews = 0
    tool_runs = 0
    cta_clicks = 0
    signups = 0

    daily_map: Dict[str, Dict[str, Any]] = {}
    for offset in range(window_days):
        day_str = (start_day + timedelta(days=offset)).isoformat()
        daily_map[day_str] = {"visitors": set(), "pageviews": 0, "signups": 0}

    source_map: Dict[str, Dict[str, Any]] = {}
    path_map: Dict[str, Dict[str, Any]] = {}
    signup_events: List[models.MarketingTelemetryEvent] = []

    for ev in events:
        ev_type = (ev.event_type or "").strip()
        vhash = ev.visitor_day_hash or ""
        if ev.created_at is not None:
            day_str = ev.created_at.date().isoformat()
        else:
            day_str = today.isoformat()
        bucket = daily_map.setdefault(day_str, {"visitors": set(), "pageviews": 0, "signups": 0})

        if vhash:
            unique_visitors_set.add(vhash)
            bucket["visitors"].add(vhash)

        source_key = (ev.utm_source or "").strip().lower() or (ev.referrer_host or "").strip().lower() or "direct"
        src = source_map.setdefault(source_key, {"visitors": set(), "pageviews": 0, "signups": 0})
        if vhash:
            src["visitors"].add(vhash)

        if ev_type == "pageview":
            pageviews += 1
            bucket["pageviews"] += 1
            src["pageviews"] += 1
            p_entry = path_map.setdefault(ev.path or "/", {"visitors": set(), "pageviews": 0})
            p_entry["pageviews"] += 1
            if vhash:
                p_entry["visitors"].add(vhash)
        elif ev_type == "tool_run":
            tool_runs += 1
        elif ev_type == "cta_click":
            cta_clicks += 1
        elif ev_type == "signup_completed":
            signups += 1
            bucket["signups"] += 1
            src["signups"] += 1
            signup_events.append(ev)

    unique_visitors = len(unique_visitors_set)
    conversion_rate = round((signups / unique_visitors) * 100.0, 1) if unique_visitors > 0 else 0.0

    daily_series = [
        {
            "date": day_key,
            "unique_visitors": len(data["visitors"]),
            "pageviews": data["pageviews"],
            "signups": data["signups"],
        }
        for day_key, data in sorted(daily_map.items())
    ]

    top_sources = sorted(
        [
            {
                "source": source_key,
                "visitors": len(data["visitors"]),
                "pageviews": data["pageviews"],
                "signups": data["signups"],
            }
            for source_key, data in source_map.items()
        ],
        key=lambda row: (-row["signups"], -row["visitors"], -row["pageviews"], row["source"]),
    )[:10]

    top_paths = sorted(
        [
            {
                "path": path_key,
                "visitors": len(data["visitors"]),
                "pageviews": data["pageviews"],
            }
            for path_key, data in path_map.items()
        ],
        key=lambda row: (-row["visitors"], -row["pageviews"], row["path"]),
    )[:10]

    tenant_ids = [ev.tenant_id for ev in signup_events if ev.tenant_id is not None]
    tenants_by_id: Dict[int, models.Tenant] = {}
    if tenant_ids:
        for t in db.query(models.Tenant).filter(models.Tenant.id.in_(tenant_ids)).all():
            tenants_by_id[t.id] = t

    recent_signups: List[Dict[str, Any]] = []
    for ev in signup_events[:10]:
        if ev.tenant_id is None:
            continue
        tenant = tenants_by_id.get(ev.tenant_id)
        recent_signups.append(
            {
                "tenant_id": ev.tenant_id,
                "tenant_name": tenant.name if tenant else f"Tenant #{ev.tenant_id}",
                "created_at": ev.created_at,
                "source": (tenant.acquisition_source if tenant else ev.utm_source),
                "medium": (tenant.acquisition_medium if tenant else ev.utm_medium),
                "campaign": (tenant.acquisition_campaign if tenant else ev.utm_campaign),
                "referrer": (tenant.acquisition_referrer if tenant else ev.referrer_host),
                "landing_path": (tenant.acquisition_landing_path if tenant else None),
            }
        )

    return {
        "days": window_days,
        "totals": {
            "unique_visitors": unique_visitors,
            "pageviews": pageviews,
            "tool_runs": tool_runs,
            "cta_clicks": cta_clicks,
            "signups": signups,
            "visitor_to_signup_rate_pct": conversion_rate,
        },
        "daily_series": daily_series,
        "top_sources": top_sources,
        "top_paths": top_paths,
        "recent_signups": recent_signups,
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


def latest_subscriptions_by_tenant(db: Session) -> Dict[int, models.Subscription]:
    """Return the latest Subscription row per tenant_id in one query (no N+1)."""
    latest: Dict[int, models.Subscription] = {}
    rows = (
        db.query(models.Subscription)
        .order_by(models.Subscription.id.desc())
        .all()
    )
    for sub in rows:
        if sub.tenant_id not in latest:
            latest[int(sub.tenant_id)] = sub
    return latest


def capability_counts_by_tenant(db: Session) -> Dict[str, Dict[int, int]]:
    """Grouped counts of enabled widgets, voice configs, and active connectors per tenant."""
    return {
        "widgets": _grouped_count(db, models.WidgetKey.tenant_id, models.WidgetKey.enabled.is_(True)),
        "voice_configs": _grouped_count(db, models.VoiceConfig.tenant_id, models.VoiceConfig.enabled.is_(True)),
        "connectors": _grouped_count(
            db,
            models.ConnectorInstallation.tenant_id,
            models.ConnectorInstallation.status == "active",
        ),
    }


def failed_connector_syncs_count(db: Session) -> int:
    """Count active ConnectorInstallations whose latest ConnectorSyncRun has status == 'failed'."""
    active_ids = [
        int(row[0])
        for row in db.query(models.ConnectorInstallation.id)
        .filter(models.ConnectorInstallation.status == "active")
        .all()
    ]
    if not active_ids:
        return 0
    latest_status: Dict[int, str] = {}
    runs = (
        db.query(models.ConnectorSyncRun.installation_id, models.ConnectorSyncRun.status)
        .filter(models.ConnectorSyncRun.installation_id.in_(active_ids))
        .order_by(models.ConnectorSyncRun.started_at.desc(), models.ConnectorSyncRun.id.desc())
        .all()
    )
    for inst_id, run_status in runs:
        latest_status.setdefault(int(inst_id), run_status)
    return sum(1 for st in latest_status.values() if st == "failed")


def is_billing_attention_30d(
    tenant_status: str,
    sub: Optional[models.Subscription],
    now: datetime,
) -> bool:
    """True for active tenants whose subscription is past_due, cancelling, or ending/trialing within 30d."""
    if tenant_status != "active" or sub is None:
        return False
    if sub.status in ("past_due", "unpaid") or bool(sub.cancel_at_period_end):
        return True
    if sub.current_period_end is None:
        return False
    now_utc = _as_utc(now)
    period_end_utc = _as_utc(sub.current_period_end)
    horizon_utc = now_utc + timedelta(days=30)
    if sub.status == "trialing":
        return period_end_utc <= horizon_utc
    return now_utc <= period_end_utc <= horizon_utc


def platform_overview(db: Session, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Return the 7-card platform console overview aggregates (privacy-safe counts only)."""
    from services.llm_metrics import llm_metrics

    ref_now = _as_utc(now) if now is not None else datetime.now(timezone.utc)
    month_start_utc = _as_utc(_month_start(ref_now.replace(tzinfo=None)))

    tenants = db.query(models.Tenant).all()
    tenant_ids = [t.id for t in tenants]
    subs_by_tenant = latest_subscriptions_by_tenant(db)
    counts = tenant_resource_counts(db)
    caps = capability_counts_by_tenant(db)
    period_usage = period_usage_by_tenant(db, tenant_ids) if tenant_ids else {}
    limits_by_tenant = effective_limits_by_tenant(db, tenants, subs_by_tenant=subs_by_tenant)

    active_count = 0
    trialing_count = 0
    suspended_count = 0
    new_this_month_count = 0
    billing_attention_count = 0
    near_quota_count = 0
    cancelled_count = 0
    suspended_or_cancelled_count = 0

    for t in tenants:
        t_status = getattr(t, "status", None) or "active"
        sub = subs_by_tenant.get(t.id)

        if t_status == "suspended":
            suspended_count += 1
        elif sub is not None and sub.status == "trialing":
            trialing_count += 1
        elif t_status == "active":
            active_count += 1

        if t.created_at is not None and _as_utc(t.created_at) >= month_start_utc:
            new_this_month_count += 1

        if is_billing_attention_30d(t_status, sub, ref_now):
            billing_attention_count += 1

        limits = limits_by_tenant[t.id]
        usage = period_usage.get(t.id, {"tokens": 0, "billable_units": 0, "cost_usd": 0.0})
        period_queries = counts["period_queries"].get(t.id, 0)
        if t_status == "active" and usage_percent(limits, period_queries, usage["billable_units"]) >= 90:
            near_quota_count += 1

        is_cancelled = sub is not None and sub.status in ("canceled", "cancelled")
        if is_cancelled:
            cancelled_count += 1
        if t_status == "suspended" or is_cancelled:
            suspended_or_cancelled_count += 1

    databases_total = sum(counts["databases"].values())
    widgets_total = sum(caps["widgets"].values())
    voice_total = sum(caps["voice_configs"].values())
    connectors_total = sum(caps["connectors"].values())

    metrics_summary = llm_metrics.get_summary()
    keys_in_cooldown = int((metrics_summary.get("keys") or {}).get("in_cooldown") or 0)
    failed_syncs = failed_connector_syncs_count(db)

    return {
        "tenants": {
            "total": len(tenants),
            "active": active_count,
            "trialing": trialing_count,
            "suspended": suspended_count,
        },
        "capabilities": {
            "total_enabled": databases_total + widgets_total + voice_total + connectors_total,
            "databases": databases_total,
            "widgets": widgets_total,
            "voice_configs": voice_total,
            "connectors": connectors_total,
        },
        "new_this_month": {"count": new_this_month_count},
        "billing_attention_30d": {"count": billing_attention_count},
        "near_quota_limit": {"count": near_quota_count},
        "operational_alerts": {
            "total": keys_in_cooldown + failed_syncs,
            "llm_keys_in_cooldown": keys_in_cooldown,
            "failed_connector_syncs": failed_syncs,
        },
        "suspended_or_cancelled": {
            "total": suspended_or_cancelled_count,
            "suspended": suspended_count,
            "cancelled": cancelled_count,
        },
    }


def _platform_staff_filter():
    return or_(
        models.User.platform_role.in_(("superadmin", "support")),
        and_(models.User.platform_role.is_(None), models.User.is_platform_admin.is_(True)),
    )


def count_active_superadmins(db: Session) -> int:
    """Return the number of active platform superadmin accounts."""
    return (
        db.query(models.User)
        .filter(
            models.User.is_active.isnot(False),
            or_(
                models.User.platform_role == "superadmin",
                and_(models.User.platform_role.is_(None), models.User.is_platform_admin.is_(True)),
            ),
        )
        .count()
    )


def list_platform_team(db: Session) -> List[models.User]:
    """List all platform staff accounts (superadmin and support, active or deactivated)."""
    return (
        db.query(models.User)
        .filter(_platform_staff_filter())
        .order_by(models.User.created_at.asc(), models.User.id.asc())
        .all()
    )


def tenant_users(db: Session, tenant_id: int) -> List[Dict[str, Any]]:
    """List non-sensitive user account metadata for a tenant."""
    rows = (
        db.query(models.User)
        .filter(models.User.tenant_id == tenant_id)
        .order_by(models.User.created_at.asc(), models.User.id.asc())
        .all()
    )
    return [
        {
            "id": u.id,
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "is_active": bool(u.is_active if u.is_active is not None else True),
            "is_verified": bool(u.is_verified if u.is_verified is not None else False),
            "created_at": u.created_at,
        }
        for u in rows
    ]


def tenant_billing(db: Session, tenant: models.Tenant) -> Dict[str, Any]:
    """Return live subscription and current-period spend metadata for a tenant."""
    from services import billing_service

    sub = (
        db.query(models.Subscription)
        .filter(models.Subscription.tenant_id == tenant.id)
        .order_by(models.Subscription.id.desc())
        .first()
    )
    effective_tier = (
        billing_service._effective_tier_for_subscription(sub)
        if sub is not None
        else billing_service.normalize_plan_tier(getattr(tenant, "plan", None))
    )
    spec = billing_service.PLAN_CATALOG[effective_tier]
    limits = effective_limits(db, tenant.id)
    usage = period_usage_by_tenant(db, [tenant.id]).get(tenant.id, {"tokens": 0, "billable_units": 0, "cost_usd": 0.0})
    return {
        "tenant_id": tenant.id,
        "plan_tier": effective_tier,
        "plan_display_name": spec["display_name"],
        "subscription_status": sub.status if sub is not None else None,
        "current_period_end": sub.current_period_end if sub is not None else None,
        "grace_period_ends_at": sub.grace_period_ends_at if sub is not None else None,
        "cancel_at_period_end": bool(sub.cancel_at_period_end) if sub is not None else False,
        "checkout_mode": sub.checkout_mode if sub is not None else None,
        "quota_source": limits["quota_source"],
        "billing_period": current_billing_period(),
        "period_cost_usd": usage["cost_usd"],
        "period_tokens": usage["tokens"],
        "period_billable_units": usage["billable_units"],
    }


def tenant_diagnostics(db: Session, tenant_id: int) -> Dict[str, Any]:
    """Read-only operational diagnostics (counts & connector errors only; no chat/SQL text)."""
    cutoff = _utc_now_naive() - timedelta(days=7)

    failed_connector_syncs_7d = (
        db.query(func.count(models.ConnectorSyncRun.id))
        .filter(
            models.ConnectorSyncRun.tenant_id == tenant_id,
            models.ConnectorSyncRun.status == "failed",
            models.ConnectorSyncRun.started_at >= cutoff,
        )
        .scalar()
        or 0
    )

    recent_failure_rows = (
        db.query(models.ConnectorSyncRun, models.ConnectorInstallation.provider)
        .outerjoin(
            models.ConnectorInstallation,
            models.ConnectorInstallation.id == models.ConnectorSyncRun.installation_id,
        )
        .filter(
            models.ConnectorSyncRun.tenant_id == tenant_id,
            models.ConnectorSyncRun.status == "failed",
        )
        .order_by(models.ConnectorSyncRun.started_at.desc(), models.ConnectorSyncRun.id.desc())
        .limit(10)
        .all()
    )
    recent_connector_failures = [
        {
            "sync_run_id": run.id,
            "installation_id": run.installation_id,
            "provider": provider or "unknown",
            "status": run.status,
            "error_summary": (str(run.error_detail)[:240] if run.error_detail else None),
            "started_at": run.started_at,
        }
        for run, provider in recent_failure_rows
    ]

    failed_queries_7d = (
        db.query(func.count(models.QueryLog.id))
        .filter(
            models.QueryLog.tenant_id == tenant_id,
            models.QueryLog.status != "success",
            models.QueryLog.created_at >= cutoff,
        )
        .scalar()
        or 0
    )

    open_voice_escalations = (
        db.query(func.count(models.SupportEscalation.id))
        .filter(
            models.SupportEscalation.tenant_id == tenant_id,
            models.SupportEscalation.status.in_(("open", "in_progress")),
        )
        .scalar()
        or 0
    )

    active_databases = (
        db.query(func.count(models.DatabaseConnection.id))
        .filter(models.DatabaseConnection.tenant_id == tenant_id)
        .scalar()
        or 0
    )

    total_documents = (
        db.query(func.count(models.Document.id))
        .filter(
            models.Document.tenant_id == tenant_id,
            models.Document.is_deleted.is_(False),
        )
        .scalar()
        or 0
    )

    return {
        "failed_connector_syncs_7d": int(failed_connector_syncs_7d),
        "recent_connector_failures": recent_connector_failures,
        "failed_queries_7d": int(failed_queries_7d),
        "open_voice_escalations": int(open_voice_escalations),
        "active_databases": int(active_databases),
        "total_documents": int(total_documents),
    }


def live_system_health(db: Session) -> Dict[str, Any]:
    """Run real dependency probes (database, Redis if configured, LLM gateway)."""
    from sqlalchemy import text as sa_text
    from services.llm_metrics import llm_metrics

    # Database probe
    db_status = "ok"
    db_latency_ms: Optional[float] = None
    db_error: Optional[str] = None
    t0 = time.perf_counter()
    try:
        db.execute(sa_text("SELECT 1"))
        db_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    except Exception as exc:
        db_status = "error"
        db_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        db_error = str(exc)[:180]

    # Redis probe (real ping when REDIS_URL is configured)
    redis_url = (os.getenv("REDIS_URL") or "").strip()
    redis_status = "not_configured"
    redis_latency_ms: Optional[float] = None
    redis_error: Optional[str] = None
    if redis_url:
        rt0 = time.perf_counter()
        try:
            import redis as redis_lib

            client = redis_lib.Redis.from_url(redis_url, socket_connect_timeout=1.5, socket_timeout=1.5)
            client.ping()
            redis_status = "ok"
            redis_latency_ms = round((time.perf_counter() - rt0) * 1000.0, 2)
        except Exception as exc:
            redis_status = "error"
            redis_latency_ms = round((time.perf_counter() - rt0) * 1000.0, 2)
            redis_error = str(exc)[:180]

    # LLM gateway probe
    gw = llm_gateway_snapshot(llm_metrics.get_summary())
    in_cooldown = int(gw["keys"]["in_cooldown"])
    total_requests = int(gw["total_requests"])
    error_rate = float(gw["error_rate"])
    if in_cooldown > 0 or (total_requests >= 5 and error_rate >= 0.25):
        llm_status = "degraded"
    else:
        llm_status = "ok"

    if db_status == "error":
        overall_status = "unhealthy"
    elif redis_status == "error" or llm_status == "degraded":
        overall_status = "degraded"
    else:
        overall_status = "healthy"

    return {
        "status": overall_status,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "dependencies": {
            "database": {
                "status": db_status,
                "latency_ms": db_latency_ms,
                "error": db_error,
            },
            "redis": {
                "status": redis_status,
                "latency_ms": redis_latency_ms,
                "error": redis_error,
            },
            "llm_gateway": {
                "status": llm_status,
                "total_requests": total_requests,
                "error_rate": error_rate,
                "keys_in_cooldown": in_cooldown,
            },
        },
    }
