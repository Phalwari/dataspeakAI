"""Sanitized audit logging, search, export, and retention pruning service (NR-5.2-A)."""

import csv
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session

import models

REDACTED_VALUE = "[REDACTED]"
DEFAULT_RETENTION_DAYS = int(os.getenv("AUDIT_RETENTION_DAYS", "90"))
MIN_RETENTION_DAYS = 7
MAX_RETENTION_DAYS = 3650

_SENSITIVE_KEY_PATTERN = re.compile(
    r"(secret|password|token|authorization|api_key|connection_string|client_secret|"
    r"message_body|content|prompt|private_key|recovery_code|passphrase|credential)",
    re.IGNORECASE,
)

_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_BASIC_PATTERN = re.compile(r"(Basic\s+)[A-Za-z0-9+/=]+", re.IGNORECASE)
_URL_CRED_PATTERN = re.compile(r"(://)([^:@/\s]+):([^@/\s]+)(@)")
_PREFIXED_SECRET_PATTERN = re.compile(
    r"\b(?:scim|dsr|sk_live|sk_test|pk_live|pk_test)_[A-Za-z0-9_-]{8,}\b"
)
_ENVELOPE_SECRET_PATTERN = re.compile(r"\bv1:[A-Za-z0-9_=-]{16,}\b")
_INLINE_KV_PATTERN = re.compile(
    r"(\b(?:secret|password|passwd|token|api_key|client_secret|private_key|authorization)\b\s*[:=]\s*)([^\s,;\"']+)",
    re.IGNORECASE,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_utc_naive(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def sanitize_string(value: str) -> str:
    """Redact credential patterns embedded inside string values."""
    if not value:
        return value
    sanitized = _BEARER_PATTERN.sub(rf"\1{REDACTED_VALUE}", value)
    sanitized = _BASIC_PATTERN.sub(rf"\1{REDACTED_VALUE}", sanitized)
    sanitized = _URL_CRED_PATTERN.sub(rf"\1{REDACTED_VALUE}:{REDACTED_VALUE}\4", sanitized)
    sanitized = _PREFIXED_SECRET_PATTERN.sub(REDACTED_VALUE, sanitized)
    sanitized = _ENVELOPE_SECRET_PATTERN.sub(REDACTED_VALUE, sanitized)
    sanitized = _INLINE_KV_PATTERN.sub(rf"\1{REDACTED_VALUE}", sanitized)
    return sanitized


def sanitize_audit_details(value: Any) -> Any:
    """Recursively redact sensitive keys and credential patterns from audit payloads."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return sanitize_string(value)
    if isinstance(value, dict):
        cleaned: Dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if _SENSITIVE_KEY_PATTERN.search(key_str):
                cleaned[key_str] = REDACTED_VALUE
            else:
                cleaned[key_str] = sanitize_audit_details(v)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [sanitize_audit_details(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    return sanitize_string(str(value))


def record_audit_event(
    db: Session,
    tenant_id: Optional[int],
    actor_user_id: Optional[int],
    actor_email: Optional[str],
    action: str,
    target_type: Optional[str] = None,
    target_id: Optional[str] = None,
    ip_address: Optional[str] = None,
    details: Optional[Any] = None,
    *,
    commit: bool = True,
) -> Optional[models.AuditLog]:
    """Persist a sanitized AuditLog entry for a tenant action."""
    if tenant_id is None:
        return None

    sanitized_details = sanitize_audit_details(details) if details is not None else None
    entry = models.AuditLog(
        tenant_id=tenant_id,
        user_id=actor_user_id,
        actor_email=sanitize_string(actor_email) if actor_email else None,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        ip_address=ip_address,
        details=sanitized_details,
        timestamp=_utc_now(),
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    else:
        db.flush()
    return entry


def _parse_date_bound(raw: Optional[str], *, end_of_day: bool = False) -> Optional[datetime]:
    if not raw:
        return None
    text = raw.strip()
    if not text:
        return None
    # Handle date-only YYYY-MM-DD
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        dt = datetime.strptime(text, "%Y-%m-%d")
        if end_of_day:
            dt = dt.replace(hour=23, minute=59, second=59, microsecond=999999)
        return dt
    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    dt = datetime.fromisoformat(normalized)
    return _to_utc_naive(dt)


def _get_tenant_retention_days(db: Session, tenant_id: int) -> int:
    latest_prune = (
        db.query(models.AuditLog)
        .filter(
            models.AuditLog.tenant_id == tenant_id,
            models.AuditLog.action == "audit.retention_pruned",
        )
        .order_by(models.AuditLog.timestamp.desc(), models.AuditLog.id.desc())
        .first()
    )
    if latest_prune and isinstance(latest_prune.details, dict):
        days = latest_prune.details.get("retention_days")
        if isinstance(days, int) and MIN_RETENTION_DAYS <= days <= MAX_RETENTION_DAYS:
            return days
    return DEFAULT_RETENTION_DAYS


def _build_audit_query(
    db: Session,
    tenant_id: int,
    *,
    action: Optional[str] = None,
    actor_id: Optional[int] = None,
    target_type: Optional[str] = None,
    q: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
):
    query = db.query(models.AuditLog).filter(models.AuditLog.tenant_id == tenant_id)
    if action and action.strip():
        query = query.filter(models.AuditLog.action == action.strip())
    if actor_id is not None:
        query = query.filter(models.AuditLog.user_id == actor_id)
    if target_type and target_type.strip():
        query = query.filter(models.AuditLog.target_type == target_type.strip())

    start_dt = _parse_date_bound(from_date, end_of_day=False)
    if start_dt is not None:
        query = query.filter(models.AuditLog.timestamp >= start_dt)

    end_dt = _parse_date_bound(to_date, end_of_day=True)
    if end_dt is not None:
        query = query.filter(models.AuditLog.timestamp <= end_dt)

    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                models.AuditLog.action.ilike(term),
                models.AuditLog.actor_email.ilike(term),
                models.AuditLog.target_type.ilike(term),
                models.AuditLog.target_id.ilike(term),
                cast(models.AuditLog.details, String).ilike(term),
            )
        )
    return query


def search_audit_logs(
    db: Session,
    tenant_id: int,
    *,
    action: Optional[str] = None,
    actor_id: Optional[int] = None,
    target_type: Optional[str] = None,
    q: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    """Search tenant-scoped audit logs with filtering and pagination."""
    query = _build_audit_query(
        db,
        tenant_id,
        action=action,
        actor_id=actor_id,
        target_type=target_type,
        q=q,
        from_date=from_date,
        to_date=to_date,
    )
    total = query.count()
    items = (
        query.order_by(models.AuditLog.timestamp.desc(), models.AuditLog.id.desc())
        .offset(max(0, offset))
        .limit(min(max(1, limit), 500))
        .all()
    )
    return {
        "items": items,
        "total": total,
        "retention_days": _get_tenant_retention_days(db, tenant_id),
    }


def _csv_safe(val: Optional[str]) -> str:
    if val is None:
        return ""
    s = str(val)
    if s.startswith(("=", "+", "-", "@")):
        return "'" + s
    return s


def export_audit_logs(
    db: Session,
    tenant_id: int,
    *,
    export_format: str = "csv",
    action: Optional[str] = None,
    actor_id: Optional[int] = None,
    target_type: Optional[str] = None,
    q: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
) -> Tuple[str, str, str]:
    """Export sanitized tenant audit logs as CSV or JSON. Returns (content, media_type, filename)."""
    query = _build_audit_query(
        db,
        tenant_id,
        action=action,
        actor_id=actor_id,
        target_type=target_type,
        q=q,
        from_date=from_date,
        to_date=to_date,
    )
    rows: List[models.AuditLog] = (
        query.order_by(models.AuditLog.timestamp.desc(), models.AuditLog.id.desc())
        .limit(10000)
        .all()
    )

    serialized_rows = []
    for row in rows:
        serialized_rows.append(
            {
                "id": row.id,
                "tenant_id": row.tenant_id,
                "user_id": row.user_id,
                "actor_email": sanitize_string(row.actor_email) if row.actor_email else None,
                "action": row.action,
                "target_type": row.target_type,
                "target_id": row.target_id,
                "ip_address": row.ip_address,
                "details": sanitize_audit_details(row.details) if row.details is not None else None,
                "timestamp": row.timestamp.isoformat() if row.timestamp else None,
            }
        )

    fmt = (export_format or "csv").strip().lower()
    if fmt == "json":
        return json.dumps(serialized_rows, indent=2), "application/json", "audit-logs.json"

    output = io.StringIO()
    fieldnames = [
        "id",
        "tenant_id",
        "user_id",
        "actor_email",
        "action",
        "target_type",
        "target_id",
        "ip_address",
        "details",
        "timestamp",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for item in serialized_rows:
        writer.writerow(
            {
                "id": item["id"],
                "tenant_id": item["tenant_id"],
                "user_id": item["user_id"] if item["user_id"] is not None else "",
                "actor_email": _csv_safe(item["actor_email"]),
                "action": _csv_safe(item["action"]),
                "target_type": _csv_safe(item["target_type"]),
                "target_id": _csv_safe(item["target_id"]),
                "ip_address": _csv_safe(item["ip_address"]),
                "details": json.dumps(item["details"]) if item["details"] is not None else "",
                "timestamp": item["timestamp"] or "",
            }
        )
    return output.getvalue(), "text/csv; charset=utf-8", "audit-logs.csv"


def prune_audit_logs(
    db: Session,
    tenant_id: int,
    retention_days: int,
    *,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    """Delete audit logs older than retention_days (7..3650) and record audit.retention_pruned."""
    if retention_days < MIN_RETENTION_DAYS or retention_days > MAX_RETENTION_DAYS:
        raise ValueError(
            f"retention_days must be between {MIN_RETENTION_DAYS} and {MAX_RETENTION_DAYS}"
        )

    now = _utc_now()
    cutoff_aware = now - timedelta(days=retention_days)
    cutoff_naive = _to_utc_naive(cutoff_aware)

    deleted_count = (
        db.query(models.AuditLog)
        .filter(
            models.AuditLog.tenant_id == tenant_id,
            models.AuditLog.timestamp < cutoff_naive,
        )
        .delete(synchronize_session=False)
    )
    db.flush()
    db.expire_all()

    record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="audit.retention_pruned",
        target_type="audit_log",
        target_id=str(tenant_id),
        ip_address=ip_address,
        details={
            "retention_days": retention_days,
            "deleted_count": int(deleted_count),
            "cutoff_at": cutoff_aware.isoformat(),
        },
        commit=True,
    )
    return {
        "deleted_count": int(deleted_count),
        "retention_days": retention_days,
        "cutoff_at": cutoff_aware,
    }
