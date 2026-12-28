"""Cookie-free first-party marketing telemetry & attribution helpers (GR-1.1-A-T02)."""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from sqlalchemy.orm import Session

import auth
import models

_SELF_HOSTS = {
    "dataspeak.live",
    "app.dataspeak.live",
    "localhost",
    "127.0.0.1",
    "::1",
}


def _clean_text(value: Optional[str], max_len: int) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    if not cleaned:
        return None
    return cleaned[:max_len]


def compute_visitor_day_hash(
    client_ip: str,
    user_agent: str,
    now: Optional[datetime] = None,
) -> str:
    """Compute a daily-salted 32-char HMAC-SHA256 visitor hash without storing raw IP/UA."""
    ts = now or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    else:
        ts = ts.astimezone(timezone.utc)
    day_key = ts.strftime("%Y-%m-%d")
    secret = str(getattr(auth, "SECRET_KEY", "") or "").encode("utf-8")
    payload = f"telemetry:{day_key}:{(client_ip or '').strip()}:{(user_agent or '')[:160]}".encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()[:32]


def sanitize_referrer_host(raw_referrer: Optional[str]) -> Optional[str]:
    """Extract lowercase external hostname without www./port/path/query; return None for self-hosts."""
    if not raw_referrer:
        return None
    raw = str(raw_referrer).strip()
    if not raw:
        return None
    candidate = raw if "://" in raw else f"https://{raw}"
    try:
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").strip().lower()
    except ValueError:
        return None
    if not host:
        return None
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return None
    if host in _SELF_HOSTS or host.endswith(".dataspeak.live"):
        return None
    return host[:255]


def normalize_telemetry_path(raw_path: Optional[str]) -> str:
    """Normalize a page path to a leading-slash pathname with query/fragment stripped."""
    if not raw_path:
        return "/"
    path = str(raw_path).strip().split("?", 1)[0].split("#", 1)[0].strip()
    if not path:
        return "/"
    if not path.startswith("/"):
        path = f"/{path}"
    return path[:255]


def sanitize_metadata(metadata: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Bound metadata to max 8 keys and scalar values truncated to 120 chars."""
    if not isinstance(metadata, dict) or not metadata:
        return None
    cleaned: Dict[str, Any] = {}
    for key, val in metadata.items():
        if len(cleaned) >= 8:
            break
        k = _clean_text(str(key), 64)
        if not k:
            continue
        if isinstance(val, (bool, int, float)):
            cleaned[k] = val
        elif val is None:
            continue
        else:
            s = _clean_text(str(val), 120)
            if s is not None:
                cleaned[k] = s
    return cleaned or None


def record_marketing_event(
    db: Session,
    *,
    event_type: str,
    path: str,
    visitor_day_hash: str,
    utm_source: Optional[str] = None,
    utm_medium: Optional[str] = None,
    utm_campaign: Optional[str] = None,
    utm_content: Optional[str] = None,
    utm_term: Optional[str] = None,
    referrer_host: Optional[str] = None,
    tenant_id: Optional[int] = None,
    metadata: Optional[Dict[str, Any]] = None,
    commit: bool = True,
) -> models.MarketingTelemetryEvent:
    """Insert a sanitized first-party telemetry event row."""
    row = models.MarketingTelemetryEvent(
        event_type=_clean_text(event_type, 32) or "pageview",
        path=normalize_telemetry_path(path),
        utm_source=_clean_text(utm_source, 120),
        utm_medium=_clean_text(utm_medium, 120),
        utm_campaign=_clean_text(utm_campaign, 160),
        utm_content=_clean_text(utm_content, 160),
        utm_term=_clean_text(utm_term, 160),
        referrer_host=sanitize_referrer_host(referrer_host),
        visitor_day_hash=_clean_text(visitor_day_hash, 64) or "",
        tenant_id=tenant_id,
        metadata_json=sanitize_metadata(metadata),
        created_at=datetime.now(timezone.utc),
    )
    db.add(row)
    if commit:
        db.commit()
        db.refresh(row)
    return row


def prune_old_marketing_telemetry(db: Session, retention_days: int = 90) -> int:
    """Delete telemetry rows older than ``retention_days`` and return deleted count."""
    days = max(1, int(retention_days))
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    deleted = (
        db.query(models.MarketingTelemetryEvent)
        .filter(models.MarketingTelemetryEvent.created_at < cutoff)
        .delete(synchronize_session=False)
    )
    db.commit()
    return int(deleted or 0)
