"""Enterprise BYOK credential vault and usage reporting for Groq and Gemini.

Adapted to DataSpeakAI's Integer primary keys, SQLAlchemy models, and Fernet
envelope encryption service.
"""
from __future__ import annotations

import hashlib
import os
import re
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

import httpx
from sqlalchemy import distinct, func
from sqlalchemy.orm import Session

import models
from database import SessionLocal
from services.encryption_service import encryption_service


SUPPORTED_PROVIDERS = {"groq", "gemini"}
MAX_KEYS_PER_PROVIDER = 10


def normalize_provider(provider: str) -> str:
    value = (provider or "").strip().lower()
    if value not in SUPPORTED_PROVIDERS:
        raise ValueError("Only Groq and Gemini BYOK credentials are supported.")
    return value


def fingerprint_secret(secret: str) -> str:
    return hashlib.sha256(secret.strip().encode("utf-8")).hexdigest()[:24]


def mask_credential(row: models.LlmCredential) -> Dict[str, Any]:
    effective_status = row.status
    if row.status == "active" and row.cooldown_until and row.cooldown_until > datetime.utcnow():
        effective_status = "rate_limited"
    return {
        "id": row.id,
        "provider": row.provider,
        "label": row.label,
        "masked_key": f"••••••••{row.suffix}",
        "suffix": row.suffix,
        "fingerprint": row.fingerprint,
        "status": effective_status,
        "priority": row.priority,
        "is_default": bool(row.is_default),
        "last_validated_at": row.last_validated_at.isoformat() if row.last_validated_at else None,
        "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
        "cooldown_until": row.cooldown_until.isoformat() if row.cooldown_until else None,
        "last_error": row.last_error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def validate_provider_key(provider: str, secret: str) -> Dict[str, Any]:
    provider = normalize_provider(provider)
    secret = (secret or "").strip()
    if not secret:
        raise ValueError("API key is required.")

    if provider == "groq":
        response = httpx.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {secret}"},
            timeout=15.0,
        )
        response.raise_for_status()
        models_list = [item.get("id") for item in response.json().get("data", []) if item.get("id")]
    else:
        response = httpx.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": secret},
            timeout=15.0,
        )
        response.raise_for_status()
        models_list = [
            str(item.get("name", "")).removeprefix("models/")
            for item in response.json().get("models", [])
            if "generateContent" in (item.get("supportedGenerationMethods") or [])
        ]
    return {
        "valid": True,
        "provider": provider,
        "available_models": models_list,
        "model_count": len(models_list),
    }


def create_credential(
    db: Session,
    *,
    user_id: int,
    provider: str,
    label: str,
    secret: str,
    priority: int = 100,
    make_default: bool = False,
    validate: bool = True,
) -> Tuple[models.LlmCredential, Dict[str, Any]]:
    provider = normalize_provider(provider)
    clean_secret = (secret or "").strip()
    if not clean_secret:
        raise ValueError("API key is required.")
    fingerprint = fingerprint_secret(clean_secret)
    existing = db.query(models.LlmCredential).filter_by(
        user_id=user_id, provider=provider, fingerprint=fingerprint
    ).first()
    if existing:
        raise ValueError("This API key is already saved for this provider.")
    provider_key_count = db.query(func.count(models.LlmCredential.id)).filter_by(
        user_id=user_id, provider=provider
    ).scalar() or 0
    if provider_key_count >= MAX_KEYS_PER_PROVIDER:
        raise ValueError(f"A maximum of {MAX_KEYS_PER_PROVIDER} keys per provider is supported.")

    validation = {"valid": True, "provider": provider, "available_models": [], "model_count": 0}
    if validate:
        validation = validate_provider_key(provider, clean_secret)

    has_provider_key = db.query(models.LlmCredential.id).filter_by(
        user_id=user_id, provider=provider
    ).first() is not None
    if make_default or not has_provider_key:
        db.query(models.LlmCredential).filter_by(user_id=user_id, provider=provider).update(
            {models.LlmCredential.is_default: False}, synchronize_session=False
        )

    now = datetime.utcnow()
    row = models.LlmCredential(
        user_id=user_id,
        provider=provider,
        label=(label or f"{provider.title()} key").strip()[:100],
        encrypted_secret=encryption_service.encrypt(clean_secret),
        fingerprint=fingerprint,
        suffix=clean_secret[-4:],
        status="active",
        priority=max(1, min(int(priority), 1000)),
        is_default=bool(make_default or not has_provider_key),
        last_validated_at=now if validate else None,
        last_error=None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, validation


def decrypt_credential(row: models.LlmCredential) -> str:
    return encryption_service.decrypt(row.encrypted_secret)


def _provider_retry_seconds(rate_limit: Optional[Dict[str, Any]]) -> int:
    """Parse common Groq/provider retry windows, bounded to one day."""
    values = rate_limit or {}
    raw = (
        values.get("retry-after")
        or values.get("x-ratelimit-reset-requests")
        or values.get("x-ratelimit-reset-tokens")
        or ""
    )
    text = str(raw).strip().lower()
    try:
        return max(1, min(int(float(text)), 86400))
    except (TypeError, ValueError):
        pass
    total = 0.0
    for value, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(ms|s|m|h)", text):
        multiplier = {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[unit]
        total += float(value) * multiplier
    return max(1, min(int(total or 60), 86400))


def user_credentials(
    db: Session,
    user_id: int,
    provider: Optional[str] = None,
    include_paused: bool = True,
) -> List[models.LlmCredential]:
    query = db.query(models.LlmCredential).filter(models.LlmCredential.user_id == user_id)
    if provider:
        query = query.filter(models.LlmCredential.provider == normalize_provider(provider))
    if not include_paused:
        query = query.filter(models.LlmCredential.status == "active")
    return query.order_by(
        models.LlmCredential.provider.asc(),
        models.LlmCredential.is_default.desc(),
        models.LlmCredential.priority.asc(),
        models.LlmCredential.created_at.asc(),
    ).all()


def resolve_tenant_billing_user(db: Session, tenant_id: Optional[int]) -> Optional[int]:
    """Resolve the user that should back anonymous (widget) traffic for a tenant.

    Widget visitors are unauthenticated, so tenant-scoped LLM calls are attributed
    to the tenant member who owns an active BYOK credential (preferring a default),
    falling back to the tenant owner and then any admin in the tenant.
    """
    if tenant_id is None:
        return None
    try:
        tid = int(tenant_id)
    except (TypeError, ValueError):
        return None

    credential = (
        db.query(models.LlmCredential)
        .join(models.User, models.User.id == models.LlmCredential.user_id)
        .filter(
            models.User.tenant_id == tid,
            models.LlmCredential.status == "active",
        )
        .order_by(
            models.LlmCredential.is_default.desc(),
            models.LlmCredential.priority.asc(),
            models.LlmCredential.created_at.asc(),
        )
        .first()
    )
    if credential is not None:
        return int(credential.user_id)

    owner = (
        db.query(models.Membership)
        .filter(
            models.Membership.tenant_id == tid,
            models.Membership.is_owner.is_(True),
        )
        .order_by(models.Membership.joined_at.asc())
        .first()
    )
    if owner is not None:
        return int(owner.user_id)

    admin = (
        db.query(models.User)
        .filter(models.User.tenant_id == tid, models.User.role == "Admin")
        .order_by(models.User.id.asc())
        .first()
    )
    return int(admin.id) if admin is not None else None


def _system_keys(provider: str) -> List[str]:
    if provider == "groq":
        names: Iterable[str] = [*(f"GROQ_API_KEY_{i}" for i in range(1, 16)), "GROQ_API_KEYS", "GROQ_API_KEY"]
    else:
        names = [
            *(f"GEMINI_API_KEY_{i}" for i in range(1, 16)),
            *(f"GOOGLE_API_KEY_{i}" for i in range(1, 16)),
            "GEMINI_API_KEYS", "GOOGLE_API_KEYS", "GEMINI_API_KEY", "GOOGLE_API_KEY",
        ]
    keys: List[str] = []
    for name in names:
        for part in re.split(r"[;,\n]+", os.getenv(name) or ""):
            secret = part.strip()
            if secret and secret not in keys:
                keys.append(secret)
    return keys


def routing_credentials(
    user_id: Optional[int],
    provider: str,
    preferred_credential_id: Optional[int] = None,
) -> List[Tuple[Optional[int], str, str]]:
    """Return (credential_id, key_source, plaintext_secret) in routing order."""
    provider = normalize_provider(provider)
    routed: List[Tuple[Optional[int], str, str]] = []
    has_saved_byok = False
    if user_id is not None:
        try:
            parsed_user_id = int(user_id)
            with SessionLocal() as db:
                has_saved_byok = db.query(models.LlmCredential.id).filter_by(
                    user_id=parsed_user_id
                ).first() is not None
                rows = user_credentials(db, parsed_user_id, provider, include_paused=False)
                now = datetime.utcnow()
                rows = [row for row in rows if not row.cooldown_until or row.cooldown_until <= now]
                if preferred_credential_id is not None:
                    rows.sort(key=lambda row: row.id != int(preferred_credential_id))
                for row in rows:
                    try:
                        routed.append((row.id, "byok", decrypt_credential(row)))
                    except Exception:
                        row.status = "invalid"
                        row.last_error = "Credential could not be decrypted"
                db.commit()
        except (ValueError, TypeError):
            pass

    # Once a customer opts into BYOK, never silently consume the platform's
    # managed provider keys behind their back (operators may opt in explicitly).
    if has_saved_byok and os.getenv("AI_ALLOW_SYSTEM_FALLBACK_AFTER_BYOK", "0") != "1":
        return routed

    seen = {secret for _, _, secret in routed}
    for secret in _system_keys(provider):
        if secret not in seen:
            routed.append((None, "system", secret))
            seen.add(secret)
    return routed


def managed_usage_allowance(
    user_id: Optional[int], db_session: Optional[Session] = None
) -> Dict[str, Any]:
    """Return today's platform-managed request allowance for a user.

    BYOK calls never consume this allowance. A request is counted once even when
    the gateway made multiple provider/model attempts under the same request ID.
    """

    def calculate(db: Session) -> Dict[str, Any]:
        used = 0
        limit = 100
        try:
            limit = int(os.getenv("AI_FREE_DAILY_REQUEST_LIMIT", "100"))
        except (TypeError, ValueError):
            limit = 100
        if user_id is not None:
            try:
                start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
                used = db.query(func.count(distinct(models.LlmRequestUsage.request_id))).filter(
                    models.LlmRequestUsage.user_id == int(user_id),
                    models.LlmRequestUsage.key_source == "system",
                    models.LlmRequestUsage.status == "success",
                    models.LlmRequestUsage.created_at >= start,
                ).scalar() or 0
            except Exception:
                used = 0
        allowed = used < limit
        return {
            "allowed": bool(allowed),
            "limit": int(limit),
            "used": int(used),
            "remaining": max(0, int(limit) - int(used)),
            "plan": "system",
        }

    if db_session is not None:
        return calculate(db_session)
    try:
        with SessionLocal() as db:
            return calculate(db)
    except Exception:
        return {"allowed": True, "limit": None, "used": 0, "remaining": None, "plan": "system"}


def record_usage(**values: Any) -> None:
    """Best-effort append-only write. Provider success must not depend on analytics DB health."""
    try:
        with SessionLocal() as db:
            credential_id = values.get("credential_id")
            user_id = values.get("user_id")
            credential = None
            if credential_id:
                credential = db.query(models.LlmCredential).filter_by(id=int(credential_id)).first()
            row = models.LlmRequestUsage(
                request_id=values.get("request_id") or str(uuid.uuid4()),
                user_id=int(user_id) if user_id is not None else None,
                credential_id=int(credential_id) if credential_id else None,
                credential_label=credential.label if credential else None,
                credential_suffix=credential.suffix if credential else None,
                key_source=values.get("key_source") or "system",
                provider=values["provider"],
                feature=values.get("feature") or "unknown",
                requested_model=values.get("requested_model"),
                actual_model=values.get("actual_model"),
                attempt_number=int(values.get("attempt_number") or 1),
                status=values.get("status") or "success",
                http_status=values.get("http_status"),
                error_code=values.get("error_code"),
                error_message=(values.get("error_message") or "")[:1000] or None,
                provider_request_id=values.get("provider_request_id"),
                input_tokens=int(values.get("input_tokens") or 0),
                output_tokens=int(values.get("output_tokens") or 0),
                cached_tokens=int(values.get("cached_tokens") or 0),
                reasoning_tokens=int(values.get("reasoning_tokens") or 0),
                total_tokens=int(values.get("total_tokens") or 0),
                latency_ms=int(values.get("latency_ms") or 0),
                estimated_cost_microusd=int(values.get("estimated_cost_microusd") or 0),
                rate_limit=values.get("rate_limit") or None,
            )
            db.add(row)
            if credential_id and credential:
                credential.last_used_at = datetime.utcnow()
                if row.status == "success":
                    credential.status = "active"
                    credential.cooldown_until = None
                    credential.last_error = None
                elif row.http_status in {401, 403}:
                    credential.status = "invalid"
                    credential.last_error = row.error_message or "Provider rejected this credential"
                elif row.http_status == 429:
                    credential.status = "active"
                    credential.cooldown_until = datetime.utcnow() + timedelta(
                        seconds=_provider_retry_seconds(row.rate_limit)
                    )
                    credential.last_error = row.error_message or "Provider rate limit reached"
            db.commit()
    except Exception:
        # Never log secrets or raw provider payloads here.
        return


def usage_report(
    db: Session,
    *,
    user_id: int,
    days: int = 30,
    credential_id: Optional[int] = None,
    provider: Optional[str] = None,
) -> Dict[str, Any]:
    days = max(1, min(int(days), 365))
    start = (datetime.utcnow() - timedelta(days=days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    query = db.query(models.LlmRequestUsage).filter(
        models.LlmRequestUsage.user_id == user_id,
        models.LlmRequestUsage.created_at >= start,
    )
    if credential_id:
        owned = db.query(models.LlmCredential.id).filter_by(id=credential_id, user_id=user_id).first()
        if not owned:
            raise ValueError("Credential not found.")
        query = query.filter(models.LlmRequestUsage.credential_id == credential_id)
    if provider:
        query = query.filter(models.LlmRequestUsage.provider == normalize_provider(provider))

    rows = query.order_by(models.LlmRequestUsage.created_at.desc()).all()
    totals = {
        "requests": len(rows),
        "successful_requests": sum(1 for row in rows if row.status == "success"),
        "failed_requests": sum(1 for row in rows if row.status != "success"),
        "input_tokens": sum(row.input_tokens or 0 for row in rows),
        "output_tokens": sum(row.output_tokens or 0 for row in rows),
        "cached_tokens": sum(row.cached_tokens or 0 for row in rows),
        "reasoning_tokens": sum(row.reasoning_tokens or 0 for row in rows),
        "total_tokens": sum(row.total_tokens or 0 for row in rows),
        "estimated_cost_microusd": sum(row.estimated_cost_microusd or 0 for row in rows),
        "average_latency_ms": round(sum(row.latency_ms or 0 for row in rows) / len(rows)) if rows else 0,
    }
    totals["success_rate"] = round((totals["successful_requests"] / totals["requests"] * 100), 1) if totals["requests"] else 0

    daily_map: Dict[str, Dict[str, Any]] = {}
    for offset in range(days):
        day = (start + timedelta(days=offset)).date().isoformat()
        daily_map[day] = {"date": day, "requests": 0, "tokens": 0, "errors": 0}
    by_key: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        day = row.created_at.date().isoformat()
        point = daily_map.setdefault(day, {"date": day, "requests": 0, "tokens": 0, "errors": 0})
        point["requests"] += 1
        point["tokens"] += row.total_tokens or 0
        point["errors"] += int(row.status != "success")
        key = (
            f"cred:{row.credential_id}" if row.credential_id
            else f"{row.key_source}:{row.provider}:{row.credential_suffix or 'managed'}"
        )
        bucket = by_key.setdefault(key, {
            "credential_id": row.credential_id,
            "key_source": row.key_source,
            "provider": row.provider,
            "credential_label": row.credential_label,
            "credential_suffix": row.credential_suffix,
            "requests": 0,
            "tokens": 0,
            "errors": 0,
            "latest_rate_limit": None,
        })
        bucket["requests"] += 1
        bucket["tokens"] += row.total_tokens or 0
        bucket["errors"] += int(row.status != "success")
        if bucket["latest_rate_limit"] is None and row.rate_limit:
            bucket["latest_rate_limit"] = row.rate_limit

    credentials = {row.id: row for row in user_credentials(db, user_id)}
    for key, bucket in by_key.items():
        credential = credentials.get(bucket.get("credential_id"))
        if credential:
            bucket["label"] = credential.label
            bucket["masked_key"] = f"••••{credential.suffix}"
        elif bucket["key_source"] == "byok":
            bucket["label"] = bucket.get("credential_label") or "Deleted customer key"
            suffix = bucket.get("credential_suffix")
            bucket["masked_key"] = f"••••{suffix}" if suffix else "Deleted credential"
        else:
            bucket["label"] = f"DataSpeakAI system {bucket['provider'].title()}"
            bucket["masked_key"] = "Managed by DataSpeakAI"
        bucket.pop("credential_label", None)
        bucket.pop("credential_suffix", None)
        rate = bucket.pop("latest_rate_limit", None) or {}
        rate_reported = any(
            rate.get(name) is not None
            for name in (
                "x-ratelimit-limit-requests", "x-ratelimit-remaining-requests",
                "x-ratelimit-limit-tokens", "x-ratelimit-remaining-tokens",
            )
        )
        bucket["provider_quota"] = {
            "reported": rate_reported,
            "scope": "rate_limit_window" if rate_reported else "not_reported",
            "limit_requests": rate.get("x-ratelimit-limit-requests"),
            "remaining_requests": rate.get("x-ratelimit-remaining-requests"),
            "limit_tokens": rate.get("x-ratelimit-limit-tokens"),
            "remaining_tokens": rate.get("x-ratelimit-remaining-tokens"),
            "reset_requests": rate.get("x-ratelimit-reset-requests"),
            "reset_tokens": rate.get("x-ratelimit-reset-tokens"),
            "retry_after": rate.get("retry-after"),
            "account_balance_reported": False,
            "account_balance_remaining": None,
            "note": (
                "Provider rate-limit window reported; account credit balance is not exposed by this API."
                if rate_reported else
                f"{bucket['provider'].title()} does not expose exact remaining account credits in generation responses."
            ),
        }

    events = [{
        "id": str(row.id),
        "request_id": row.request_id,
        "credential_id": row.credential_id,
        "key_source": row.key_source,
        "provider": row.provider,
        "feature": row.feature,
        "requested_model": row.requested_model,
        "actual_model": row.actual_model,
        "status": row.status,
        "http_status": row.http_status,
        "error_code": row.error_code,
        "error_message": row.error_message,
        "input_tokens": row.input_tokens,
        "output_tokens": row.output_tokens,
        "total_tokens": row.total_tokens,
        "latency_ms": row.latency_ms,
        "rate_limit": row.rate_limit,
        "created_at": row.created_at.isoformat(),
    } for row in rows[:100]]

    return {
        "period_days": days,
        "totals": totals,
        "daily": list(daily_map.values()),
        "by_key": sorted(by_key.values(), key=lambda item: item["tokens"], reverse=True),
        "events": events,
        "managed_allowance": managed_usage_allowance(user_id, db),
    }
