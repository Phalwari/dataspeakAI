"""Atomic monthly quota reservations, reconciled usage ledger & resource health telemetry (NR-3.1-B)."""

import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, null, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from services.llm_metrics import llm_metrics
from services.widget_rate_limiter import is_fail_closed_enabled, widget_limiter

PLAN_LIMITS: Dict[str, Dict[str, Any]] = {
    "free": {"plan": "Free", "token_limit": 500_000, "billable_units_limit": 500, "current_cost": "$0"},
    "starter": {"plan": "Starter", "token_limit": 500_000, "billable_units_limit": 500, "current_cost": "$29"},
    "pro": {"plan": "Pro", "token_limit": 2_500_000, "billable_units_limit": 5_000, "current_cost": "$99"},
    "growth": {"plan": "Growth", "token_limit": 2_500_000, "billable_units_limit": 5_000, "current_cost": "$99"},
    "enterprise": {"plan": "Enterprise", "token_limit": 10_000_000, "billable_units_limit": 50_000, "current_cost": "$499"},
}


class QuotaExceededError(RuntimeError):
    """Raised when a tenant's monthly billable quota cannot accommodate a new reservation."""

    def __init__(
        self,
        detail: str,
        *,
        billing_period: str,
        limit: int,
        used: int,
        reserved: int,
        retry_after: int = 86400,
    ):
        super().__init__(detail)
        self.detail = detail
        self.billing_period = billing_period
        self.limit = limit
        self.used = used
        self.reserved = reserved
        self.retry_after = retry_after


_LOCKS_GUARD = threading.Lock()
_TENANT_PERIOD_LOCKS: Dict[Tuple[int, str], threading.RLock] = {}

_METRICS_LOCK = threading.Lock()
_QUOTA_RACES_PREVENTED = 0
_DUPLICATE_CALLBACKS_IGNORED = 0
_EXPIRED_RESERVATIONS_RECONCILED = 0
_TENANT_QUOTA_RACES: Dict[int, int] = {}
_TENANT_EXPIRED_RECONCILED: Dict[int, int] = {}


def _get_reservation_lock(tenant_id: int, billing_period: str) -> threading.RLock:
    key = (int(tenant_id), billing_period)
    with _LOCKS_GUARD:
        lock = _TENANT_PERIOD_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _TENANT_PERIOD_LOCKS[key] = lock
        return lock


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_naive(now: Optional[datetime] = None) -> datetime:
    dt = now or _utc_now()
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def current_billing_period(now: Optional[datetime] = None) -> str:
    dt = now or _utc_now()
    return dt.strftime("%Y-%m")


def _inc_quota_race(tenant_id: int) -> None:
    global _QUOTA_RACES_PREVENTED
    with _METRICS_LOCK:
        _QUOTA_RACES_PREVENTED += 1
        _TENANT_QUOTA_RACES[tenant_id] = _TENANT_QUOTA_RACES.get(tenant_id, 0) + 1


def _inc_duplicate_callback() -> None:
    global _DUPLICATE_CALLBACKS_IGNORED
    with _METRICS_LOCK:
        _DUPLICATE_CALLBACKS_IGNORED += 1


def _inc_expired_reconciled(tenant_id: int, count: int) -> None:
    global _EXPIRED_RESERVATIONS_RECONCILED
    if count <= 0:
        return
    with _METRICS_LOCK:
        _EXPIRED_RESERVATIONS_RECONCILED += count
        _TENANT_EXPIRED_RECONCILED[tenant_id] = _TENANT_EXPIRED_RECONCILED.get(tenant_id, 0) + count


def get_tenant_plan_limits(db: Session, tenant_id: int) -> Dict[str, Any]:
    """Resolve tenant token and billable-unit monthly limits from billing_service entitlements + RateLimit overrides."""
    from services import billing_service

    entitlements = billing_service.get_effective_entitlements(db, tenant_id)
    quota_source = entitlements.get("quota_source", "default")
    policy: Dict[str, Any] = {
        "plan": entitlements["display_name"],
        "token_limit": int(entitlements["monthly_tokens"]),
        "billable_units_limit": int(entitlements["monthly_billable_units"]),
        "current_cost": f"${int(entitlements['unit_amount_minor']) // 100}",
    }

    # Optional tenant RateLimit override for monthly_billable_units / monthly_tokens
    custom_units = (
        db.query(models.RateLimit)
        .filter(
            models.RateLimit.tenant_id == tenant_id,
            models.RateLimit.endpoint_group == "monthly_billable_units",
        )
        .order_by(models.RateLimit.id.desc())
        .first()
    )
    if custom_units and custom_units.max_requests_per_min is not None:
        policy["billable_units_limit"] = max(0, int(custom_units.max_requests_per_min))
        quota_source = "plan_policy"

    custom_tokens = (
        db.query(models.RateLimit)
        .filter(
            models.RateLimit.tenant_id == tenant_id,
            models.RateLimit.endpoint_group == "monthly_tokens",
        )
        .order_by(models.RateLimit.id.desc())
        .first()
    )
    if custom_tokens and custom_tokens.max_requests_per_min is not None:
        policy["token_limit"] = max(0, int(custom_tokens.max_requests_per_min))
        quota_source = "plan_policy"

    policy["quota_source"] = quota_source
    return policy


# ---------------------------------------------------------------------------
# Platform-operator quota overrides (FE-1 follow-up)
#
# A ``TenantQuotaOverride`` is set by a platform superadmin for one tenant.
# Only explicit override values are enforced here; plan-level limits keep their
# existing semantics. "Queries" are ``QueryLog`` rows in the current UTC
# calendar month — the same count the superadmin console reports.
# ---------------------------------------------------------------------------


class DatabaseLimitExceededError(RuntimeError):
    """Raised when adding a database connection would exceed an operator ``max_databases`` override."""

    def __init__(self, detail: str, *, limit: int, used: int):
        super().__init__(detail)
        self.detail = detail
        self.limit = limit
        self.used = used


def get_quota_override(db: Session, tenant_id: int) -> Optional["models.TenantQuotaOverride"]:
    return (
        db.query(models.TenantQuotaOverride)
        .filter(models.TenantQuotaOverride.tenant_id == tenant_id)
        .first()
    )


def _period_bounds(now: Optional[datetime] = None) -> Tuple[datetime, datetime]:
    current = _utc_now_naive(now)
    start = current.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    nxt = (start + timedelta(days=32)).replace(day=1)
    return start, nxt


def count_period_queries(db: Session, tenant_id: int, now: Optional[datetime] = None) -> int:
    start, end = _period_bounds(now)
    return int(
        db.query(func.count(models.QueryLog.id))
        .filter(
            models.QueryLog.tenant_id == tenant_id,
            models.QueryLog.created_at >= start,
            models.QueryLog.created_at < end,
        )
        .scalar()
        or 0
    )


def enforce_query_override(db: Session, tenant_id: int, now: Optional[datetime] = None) -> None:
    """Raise ``QuotaExceededError`` when the tenant reached its operator monthly query limit."""
    override = get_quota_override(db, tenant_id)
    if override is None or override.monthly_query_limit is None:
        return
    limit = int(override.monthly_query_limit)
    used = count_period_queries(db, tenant_id, now)
    if used >= limit:
        start, end = _period_bounds(now)
        retry_after = max(1, int((end - _utc_now_naive(now)).total_seconds()))
        widget_limiter.record_quota_exceeded_429(tenant_id)
        raise QuotaExceededError(
            f"Monthly query limit reached for period {start.strftime('%Y-%m')} ({used}/{limit} queries)",
            billing_period=start.strftime("%Y-%m"),
            limit=limit,
            used=used,
            reserved=0,
            retry_after=retry_after,
        )


def enforce_database_override(db: Session, tenant_id: int) -> None:
    """Raise ``DatabaseLimitExceededError`` when one more connection would exceed ``max_databases``."""
    override = get_quota_override(db, tenant_id)
    if override is None or override.max_databases is None:
        return
    limit = int(override.max_databases)
    used = int(
        db.query(func.count(models.DatabaseConnection.id))
        .filter(models.DatabaseConnection.tenant_id == tenant_id)
        .scalar()
        or 0
    )
    if used >= limit:
        raise DatabaseLimitExceededError(
            f"Database connection limit reached ({used}/{limit}). Contact your platform administrator to raise it.",
            limit=limit,
            used=used,
        )


def check_voice_minutes_quota(db: Session, tenant_id: int, now: Optional[datetime] = None) -> None:
    """Raise ``QuotaExceededError`` when a tenant with ``monthly_voice_minutes_limit`` hits its voice cap."""
    override = get_quota_override(db, tenant_id)
    if override is None or override.monthly_voice_minutes_limit is None:
        return
    limit = int(override.monthly_voice_minutes_limit)
    period = current_billing_period(now)
    used = int(
        db.query(func.coalesce(func.sum(models.UsageLedgerEntry.billable_units), 0))
        .filter(
            models.UsageLedgerEntry.tenant_id == tenant_id,
            models.UsageLedgerEntry.billing_period == period,
            models.UsageLedgerEntry.feature == "voice_call",
        )
        .scalar()
        or 0
    )
    if used >= limit:
        _, end = _period_bounds(now)
        retry_after = max(1, int((end - _utc_now_naive(now)).total_seconds()))
        widget_limiter.record_quota_exceeded_429(tenant_id)
        raise QuotaExceededError(
            f"Monthly voice minutes limit reached for period {period} ({used}/{limit} minutes)",
            billing_period=period,
            limit=limit,
            used=used,
            reserved=0,
            retry_after=retry_after,
        )


def _acquire_db_tenant_lock(db: Session, tenant_id: int) -> None:
    bind = db.get_bind()
    dialect = bind.dialect.name if bind is not None else ""
    if dialect == "postgresql":
        db.execute(text("SELECT id FROM tenants WHERE id = :tid FOR UPDATE"), {"tid": tenant_id})
    elif dialect == "sqlite":
        if not db.in_transaction():
            db.execute(text("BEGIN IMMEDIATE"))


def reserve_monthly_quota(
    db: Session,
    tenant_id: int,
    request_id: str,
    *,
    units: int = 1,
    feature: str = "query",
    user_id: Optional[int] = None,
    ttl_seconds: int = 300,
    billing_period: Optional[str] = None,
    now: Optional[datetime] = None,
) -> models.UsageReservation:
    """
    Atomically reserve monthly billable units before executing work.
    Idempotent on request_id; raises QuotaExceededError if capacity is exhausted.
    """
    if units <= 0:
        raise ValueError("Reservation units must be positive")

    now_naive = _utc_now_naive(now)
    period = billing_period or current_billing_period(now)
    lock = _get_reservation_lock(tenant_id, period)

    with lock:
        _acquire_db_tenant_lock(db, tenant_id)

        existing = (
            db.query(models.UsageReservation)
            .filter(models.UsageReservation.request_id == request_id)
            .first()
        )
        if existing:
            if existing.tenant_id != tenant_id:
                raise ValueError("Reservation request_id belongs to another tenant")
            return existing

        # Auto-expire stale reservations for this tenant & period
        expired_count = (
            db.query(models.UsageReservation)
            .filter(
                models.UsageReservation.tenant_id == tenant_id,
                models.UsageReservation.billing_period == period,
                models.UsageReservation.status == "reserved",
                models.UsageReservation.expires_at <= now_naive,
            )
            .update({"status": "expired", "settled_at": now_naive}, synchronize_session=False)
        )
        if expired_count:
            _inc_expired_reconciled(tenant_id, int(expired_count))

        settled_units = int(
            db.query(func.coalesce(func.sum(models.UsageLedgerEntry.billable_units), 0))
            .filter(
                models.UsageLedgerEntry.tenant_id == tenant_id,
                models.UsageLedgerEntry.billing_period == period,
            )
            .scalar()
            or 0
        )
        active_reserved = int(
            db.query(func.coalesce(func.sum(models.UsageReservation.reserved_units), 0))
            .filter(
                models.UsageReservation.tenant_id == tenant_id,
                models.UsageReservation.billing_period == period,
                models.UsageReservation.status == "reserved",
                models.UsageReservation.expires_at > now_naive,
            )
            .scalar()
            or 0
        )

        limits = get_tenant_plan_limits(db, tenant_id)
        monthly_limit = int(limits["billable_units_limit"])

        if settled_units + active_reserved + units > monthly_limit:
            _inc_quota_race(tenant_id)
            widget_limiter.record_quota_exceeded_429(tenant_id)
            db.rollback()
            raise QuotaExceededError(
                f"Monthly quota exceeded for period {period} ({settled_units + active_reserved}/{monthly_limit} units used/reserved)",
                billing_period=period,
                limit=monthly_limit,
                used=settled_units,
                reserved=active_reserved,
            )

        reservation = models.UsageReservation(
            request_id=request_id,
            tenant_id=tenant_id,
            user_id=user_id,
            feature=feature,
            billing_period=period,
            reserved_units=units,
            status="reserved",
            expires_at=now_naive + timedelta(seconds=max(1, int(ttl_seconds))),
            created_at=now_naive,
        )
        db.add(reservation)
        try:
            db.commit()
            db.refresh(reservation)
            return reservation
        except IntegrityError:
            db.rollback()
            existing_after = (
                db.query(models.UsageReservation)
                .filter(models.UsageReservation.request_id == request_id)
                .first()
            )
            if existing_after:
                return existing_after
            raise


def settle_usage_reservation(
    db: Session,
    request_id: str,
    *,
    tenant_id: Optional[int] = None,
    user_id: Optional[int] = None,
    feature: str = "query",
    provider: Optional[str] = None,
    model_name: Optional[str] = None,
    input_tokens: Optional[int] = None,
    output_tokens: Optional[int] = None,
    total_tokens: Optional[int] = None,
    is_estimated: bool = False,
    billable_units: int = 1,
    outcome: str = "completed",
    attempt_number: int = 1,
    operational_cost_usd: float = 0.0,
    metadata: Optional[Dict[str, Any]] = None,
    billing_period: Optional[str] = None,
    now: Optional[datetime] = None,
) -> models.UsageLedgerEntry:
    """
    Idempotently settle a usage reservation and record consumption in UsageLedgerEntry.
    Duplicate (request_id, attempt_number) callbacks return the existing entry without double-counting.
    Cancelled/failed/retry outcomes strictly record billable_units=0.
    """
    now_naive = _utc_now_naive(now)

    existing_entry = (
        db.query(models.UsageLedgerEntry)
        .filter(
            models.UsageLedgerEntry.request_id == request_id,
            models.UsageLedgerEntry.attempt_number == attempt_number,
        )
        .first()
    )
    if existing_entry:
        _inc_duplicate_callback()
        return existing_entry

    reservation = (
        db.query(models.UsageReservation)
        .filter(models.UsageReservation.request_id == request_id)
        .first()
    )
    eff_tenant_id = reservation.tenant_id if reservation else tenant_id
    if eff_tenant_id is None:
        raise ValueError("tenant_id is required when no matching reservation exists")

    eff_period = reservation.billing_period if reservation else (billing_period or current_billing_period(now))
    eff_feature = reservation.feature if reservation else feature
    eff_user_id = reservation.user_id if (reservation and user_id is None) else user_id

    eff_total = total_tokens
    if eff_total is None and (input_tokens is not None or output_tokens is not None):
        eff_total = int(input_tokens or 0) + int(output_tokens or 0)

    eff_billable = 0 if outcome in ("cancelled", "failed", "retry") else max(0, int(billable_units))

    entry = models.UsageLedgerEntry(
        request_id=request_id,
        attempt_number=attempt_number,
        tenant_id=eff_tenant_id,
        user_id=eff_user_id,
        feature=eff_feature,
        billing_period=eff_period,
        provider=provider,
        model_name=model_name,
        provider_input_tokens=input_tokens,
        provider_output_tokens=output_tokens,
        provider_total_tokens=eff_total,
        is_estimated=bool(is_estimated),
        billable_units=eff_billable,
        operational_cost_usd=float(operational_cost_usd or 0.0),
        outcome=outcome,
        metadata_json=metadata,
        created_at=now_naive,
    )
    db.add(entry)

    if reservation:
        if outcome == "completed" and reservation.status in ("reserved", "expired"):
            reservation.status = "settled"
            reservation.settled_at = now_naive
        elif outcome in ("cancelled", "failed") and reservation.status == "reserved":
            reservation.status = "released"
            reservation.settled_at = now_naive

    try:
        db.commit()
        db.refresh(entry)
        return entry
    except IntegrityError:
        db.rollback()
        _inc_duplicate_callback()
        existing_after = (
            db.query(models.UsageLedgerEntry)
            .filter(
                models.UsageLedgerEntry.request_id == request_id,
                models.UsageLedgerEntry.attempt_number == attempt_number,
            )
            .first()
        )
        if existing_after:
            return existing_after
        raise


def record_attempt_consumption(
    db: Session,
    request_id: str,
    *,
    attempt_number: int,
    tenant_id: Optional[int] = None,
    user_id: Optional[int] = None,
    feature: str = "query",
    provider: Optional[str] = None,
    model_name: Optional[str] = None,
    input_tokens: Optional[int] = None,
    output_tokens: Optional[int] = None,
    total_tokens: Optional[int] = None,
    is_estimated: bool = False,
    outcome: str = "retry",
    operational_cost_usd: float = 0.0,
    metadata: Optional[Dict[str, Any]] = None,
    billing_period: Optional[str] = None,
) -> models.UsageLedgerEntry:
    """Record operational token/cost consumption for retry or cancelled attempts (0 customer billable units)."""
    return settle_usage_reservation(
        db,
        request_id,
        tenant_id=tenant_id,
        user_id=user_id,
        feature=feature,
        provider=provider,
        model_name=model_name,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        is_estimated=is_estimated,
        billable_units=0,
        outcome=outcome,
        attempt_number=attempt_number,
        operational_cost_usd=operational_cost_usd,
        metadata=metadata,
        billing_period=billing_period,
    )


def reconcile_abandoned_reservations(
    db: Session,
    *,
    tenant_id: Optional[int] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Expire stale reserved rows past expires_at so abandoned capacity is released cleanly."""
    now_dt = now or _utc_now()
    now_naive = _utc_now_naive(now_dt)

    query = db.query(models.UsageReservation).filter(
        models.UsageReservation.status == "reserved",
        models.UsageReservation.expires_at <= now_naive,
    )
    if tenant_id is not None:
        query = query.filter(models.UsageReservation.tenant_id == tenant_id)

    stale_rows = query.all()
    released = 0
    for row in stale_rows:
        row.status = "expired"
        row.settled_at = now_naive
        released += 1
        _inc_expired_reconciled(row.tenant_id, 1)

    if released:
        db.commit()

    with _METRICS_LOCK:
        dup_ignored = _DUPLICATE_CALLBACKS_IGNORED

    return {
        "expired_reservations_released": released,
        "duplicate_callbacks_ignored": dup_ignored,
        "reconciled_at": now_dt.isoformat(),
    }


def get_usage_summary(
    db: Session,
    tenant_id: int,
    *,
    billing_period: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    now_naive = _utc_now_naive(now)
    period = billing_period or current_billing_period(now)

    entries: List[models.UsageLedgerEntry] = (
        db.query(models.UsageLedgerEntry)
        .filter(
            models.UsageLedgerEntry.tenant_id == tenant_id,
            models.UsageLedgerEntry.billing_period == period,
        )
        .all()
    )

    measured_tokens = 0
    estimated_tokens = 0
    billable_units = 0
    operational_cost_usd = 0.0
    cancelled_attempts = 0
    retry_attempts = 0

    for e in entries:
        toks = int(e.provider_total_tokens or ((e.provider_input_tokens or 0) + (e.provider_output_tokens or 0)))
        if e.is_estimated:
            estimated_tokens += toks
        else:
            measured_tokens += toks
        billable_units += int(e.billable_units or 0)
        operational_cost_usd += float(e.operational_cost_usd or 0.0)
        if e.outcome == "cancelled":
            cancelled_attempts += 1
        elif e.outcome == "retry":
            retry_attempts += 1

    active_reservations = int(
        db.query(func.coalesce(func.sum(models.UsageReservation.reserved_units), 0))
        .filter(
            models.UsageReservation.tenant_id == tenant_id,
            models.UsageReservation.billing_period == period,
            models.UsageReservation.status == "reserved",
            models.UsageReservation.expires_at > now_naive,
        )
        .scalar()
        or 0
    )

    return {
        "billing_period": period,
        "measured_tokens": measured_tokens,
        "estimated_tokens": estimated_tokens,
        "billable_units": billable_units,
        "operational_cost_usd": round(operational_cost_usd, 6),
        "active_reservations": active_reservations,
        "cancelled_attempts": cancelled_attempts,
        "retry_attempts": retry_attempts,
    }


def get_usage_ledger(
    db: Session,
    tenant_id: int,
    *,
    billing_period: Optional[str] = None,
    status_filter: Optional[str] = None,
    user_id: Optional[int] = None,
    limit: int = 50,
    offset: int = 0,
    include_tenant_level: bool = False,
) -> Dict[str, Any]:
    """List ledger entries for a period.

    ``user_id`` scopes the items to one member. With ``include_tenant_level`` the
    member also sees organization-level entries that have no member (widget
    visitors, schedules), which the tenant-wide summary already counts.
    """
    period = billing_period or current_billing_period()
    query = db.query(models.UsageLedgerEntry).filter(
        models.UsageLedgerEntry.tenant_id == tenant_id,
        models.UsageLedgerEntry.billing_period == period,
    )
    if status_filter and status_filter.strip():
        query = query.filter(models.UsageLedgerEntry.outcome == status_filter.strip().lower())
    if user_id is not None:
        if include_tenant_level:
            query = query.filter(
                (models.UsageLedgerEntry.user_id == user_id)
                | (models.UsageLedgerEntry.user_id.is_(None))
            )
        else:
            query = query.filter(models.UsageLedgerEntry.user_id == user_id)

    total = query.count()
    items = (
        query.order_by(models.UsageLedgerEntry.created_at.desc(), models.UsageLedgerEntry.id.desc())
        .offset(max(0, offset))
        .limit(min(max(1, limit), 200))
        .all()
    )
    summary = get_usage_summary(db, tenant_id, billing_period=period)
    return {
        "billing_period": period,
        "items": items,
        "total": total,
        "summary": {
            "measured_tokens": summary["measured_tokens"],
            "estimated_tokens": summary["estimated_tokens"],
            "billable_units": summary["billable_units"],
            "operational_cost_usd": summary["operational_cost_usd"],
            "active_reservations": summary["active_reservations"],
            "cancelled_attempts": summary["cancelled_attempts"],
            "retry_attempts": summary["retry_attempts"],
        },
    }


def measure_request_tokens(
    db: Session,
    *,
    tenant_id: int,
    user_id: Optional[int],
    started_at: datetime,
    request_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Sum provider-reported tokens (``LlmRequestUsage``) for one served request.

    Rows tagged with ``request_id`` are used when present; otherwise the request's
    successful LLM calls are the organization/member rows written since it started.
    Returns ``None`` when no measured row exists (caller falls back to an estimate).
    """
    if not hasattr(models, "LlmRequestUsage"):
        return None
    usage = models.LlmRequestUsage
    rows: List[Any] = []
    if request_id:
        rows = db.query(usage).filter(usage.request_id == request_id, usage.tenant_id == tenant_id).all()
    if not rows:
        query = db.query(usage).filter(
            usage.tenant_id == tenant_id,
            usage.created_at >= _utc_now_naive(started_at),
            usage.status == "success",
        )
        if user_id is not None:
            query = query.filter(usage.user_id == user_id)
        rows = query.all()
    if not rows:
        return None
    input_tokens = sum(int(r.input_tokens or 0) for r in rows)
    output_tokens = sum(int(r.output_tokens or 0) for r in rows)
    total_tokens = sum(int(r.total_tokens or 0) or int(r.input_tokens or 0) + int(r.output_tokens or 0) for r in rows)
    if total_tokens <= 0:
        return None
    last = rows[-1]
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "provider": getattr(last, "provider", None),
        "model_name": getattr(last, "requested_model", None),
        "calls": len(rows),
    }


def record_chat_request(
    db: Session,
    *,
    tenant_id: int,
    user_id: Optional[int],
    natural_query: str,
    started_at: datetime,
    route_type: str = "rag",
    source: str = "chat",
    feature: str = "chat",
    request_id: Optional[str] = None,
    database_id: Optional[int] = None,
    generated_sql: Optional[str] = None,
    status: str = "success",
    execution_time_ms: Optional[float] = None,
    rows_returned: Optional[int] = None,
    error_message: Optional[str] = None,
    estimated_input_tokens: int = 0,
    estimated_output_tokens: int = 0,
    billable_units: int = 1,
) -> Optional[models.QueryLog]:
    """Record one answered chat question: one ``QueryLog`` row and one settled ledger entry.

    The QueryLog is what the overview, Logs page and the operator query quota count;
    the ledger entry is what Usage and Billing read. Tokens are measured from
    ``LlmRequestUsage`` when available, otherwise estimated (and flagged as such).
    Best-effort: never raises into the answer path.
    """
    import logging
    import uuid

    log = logging.getLogger("dataspeak.usage")
    now = _utc_now()
    measured = None
    try:
        measured = measure_request_tokens(
            db, tenant_id=tenant_id, user_id=user_id, started_at=started_at, request_id=request_id
        )
    except Exception as exc:  # pragma: no cover - defensive
        log.warning("chat token measurement failed: %s", type(exc).__name__)
        db.rollback()

    if measured:
        input_tokens = measured["input_tokens"]
        output_tokens = measured["output_tokens"]
        total_tokens = measured["total_tokens"]
        is_estimated = False
    else:
        input_tokens = max(0, int(estimated_input_tokens or 0))
        output_tokens = max(0, int(estimated_output_tokens or 0))
        total_tokens = input_tokens + output_tokens
        is_estimated = True

    if execution_time_ms is None:
        execution_time_ms = round((now - started_at.replace(tzinfo=started_at.tzinfo or timezone.utc)).total_seconds() * 1000, 2)

    entry: Optional[models.QueryLog] = None
    try:
        entry = models.QueryLog(
            tenant_id=tenant_id,
            user_id=user_id,
            database_id=database_id,
            natural_query=natural_query,
            generated_sql=generated_sql,
            status=status or "success",
            execution_time_ms=execution_time_ms,
            # Explicit NULL: the column default (0) would claim document answers returned rows.
            rows_returned=rows_returned if rows_returned is not None else null(),
            tokens_used=total_tokens,
            error_message=error_message,
            source=source,
        )
        db.add(entry)
        db.commit()
    except Exception as exc:
        log.warning("chat query log write failed: %s", type(exc).__name__)
        db.rollback()
        entry = None

    try:
        settle_usage_reservation(
            db,
            request_id or f"chat-{uuid.uuid4().hex}",
            tenant_id=tenant_id,
            user_id=user_id,
            feature=feature,
            provider=(measured or {}).get("provider") or "llm_gateway",
            model_name=(measured or {}).get("model_name"),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            is_estimated=is_estimated,
            billable_units=billable_units if status != "failed" else 0,
            outcome="completed" if status != "failed" else "failed",
            metadata={"route": route_type, "source": source, "llm_calls": (measured or {}).get("calls", 0)},
        )
    except Exception as exc:
        log.warning("chat usage ledger write failed: %s", type(exc).__name__)
        db.rollback()
    return entry


def get_resource_health_snapshot(db: Session, tenant_id: Optional[int] = None) -> Dict[str, Any]:
    limiter_metrics = widget_limiter.get_metrics(tenant_id)
    with _METRICS_LOCK:
        if tenant_id is not None:
            races = _TENANT_QUOTA_RACES.get(int(tenant_id), 0)
            expired_reconciled = _TENANT_EXPIRED_RECONCILED.get(int(tenant_id), 0)
        else:
            races = _QUOTA_RACES_PREVENTED
            expired_reconciled = _EXPIRED_RESERVATIONS_RECONCILED

    llm_summary = llm_metrics.get_summary()
    provider_errors = sum(int(v) for v in (llm_summary.get("errors_by_status") or {}).values())

    return {
        "redis_healthy": widget_limiter.is_redis_healthy(),
        "fail_closed_active": is_fail_closed_enabled(),
        "rejection_counts": limiter_metrics,
        "quota_races_prevented": races,
        "active_stream_leases": widget_limiter.active_stream_lease_count(),
        "expired_reservations_reconciled": expired_reconciled,
        "provider_errors": provider_errors,
    }
