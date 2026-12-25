"""AI Credentials (BYOK) key vault helpers, key health and usage reporting.

One table backs every customer key: ``tenant_llm_providers``. A row with
``user_id IS NULL`` is an organization key; a row with ``user_id`` set is that
member's personal key. Keys are Fernet-encrypted (``crypto_service``); only a
fingerprint and the last four characters are ever returned or logged.
"""
from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from database import SessionLocal
from services.crypto_service import decrypt_secret, encrypt_secret
from services.tenant_llm_config_service import (
    as_naive_utc,
    invalidate_tenant_llm_config,
    naive_utc_now,
    validate_byok_base_url,
)

logger = logging.getLogger("dataspeak.byok")

# Providers customers can add on the AI Credentials page. Validation code for
# openai/mistral/sambanova/cloudflare/custom stays below so they can be re-enabled
# here once they are supported end to end.
SUPPORTED_PROVIDERS = ("azure", "gemini", "groq", "openrouter", "aws_bedrock", "vllm")
MAX_KEYS_PER_PROVIDER = 10
KEY_MODES_ORG = ("system", "own")
KEY_MODES_USER = ("inherit", "own")
QUOTA_COOLDOWN_SECONDS = 60
AUTH_FAILURE_STATUS = {401}
QUOTA_STATUS = {402, 403, 429}

# Free "is this key valid" endpoints (no tokens spent). Providers not listed here
# are validated with a one-line test generation instead.
_VALIDATION_URLS = {
    "groq": "https://api.groq.com/openai/v1/models",
    "openai": "https://api.openai.com/v1/models",
    "openrouter": "https://openrouter.ai/api/v1/key",
    "mistral": "https://api.mistral.ai/v1/models",
    "sambanova": "https://api.sambanova.ai/v1/models",
}
_GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"


class CredentialError(ValueError):
    """A user-facing validation problem with a credential request."""


def normalize_provider(provider: str) -> str:
    value = (provider or "").strip().lower()
    if value not in SUPPORTED_PROVIDERS:
        raise CredentialError("Unsupported AI provider.")
    return value


def fingerprint_secret(secret: str) -> str:
    return hashlib.sha256(secret.strip().encode("utf-8")).hexdigest()[:24]


def _ensure_key_metadata(row: models.TenantLLMProvider) -> None:
    """Fill fingerprint/suffix for keys saved before they were tracked."""
    if row.suffix and row.fingerprint:
        return
    try:
        raw = decrypt_secret(row.api_key_encrypted) or ""
    except Exception:
        return
    if raw:
        row.suffix = row.suffix or raw[-4:]
        row.fingerprint = row.fingerprint or fingerprint_secret(raw)


def effective_status(row: models.TenantLLMProvider, now: Optional[datetime] = None) -> str:
    now = now or naive_utc_now()
    if not row.is_enabled:
        return "paused"
    if (row.status or "active") == "invalid":
        return "invalid"
    cooldown = as_naive_utc(row.cooldown_until)
    if cooldown and cooldown > now:
        return "cooling_down"
    return "active"


def mask_credential(row: models.TenantLLMProvider) -> Dict[str, Any]:
    _ensure_key_metadata(row)
    return {
        "id": row.id,
        "scope": "personal" if row.user_id else "organization",
        "provider": row.provider,
        "label": row.label,
        "masked_key": f"••••{row.suffix}" if row.suffix else "••••",
        "base_url": row.base_url,
        "model": row.model,
        "status": effective_status(row),
        "priority": row.priority,
        "is_default": bool(row.is_default),
        "last_validated_at": row.last_validated_at.isoformat() if row.last_validated_at else None,
        "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
        "cooldown_until": row.cooldown_until.isoformat() if row.cooldown_until else None,
        "last_error": row.last_error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


_BEDROCK_REGION_RE = __import__("re").compile(r"^[a-z]{2}(-[a-z]+)+-\d$")


def _resolve_bedrock_endpoint(base_url: Optional[str]) -> str:
    raw = (base_url or "us-east-1").strip()
    if _BEDROCK_REGION_RE.match(raw):
        return f"https://bedrock-runtime.{raw}.amazonaws.com"
    try:
        validated = validate_byok_base_url(raw)
    except ValueError as exc:
        raise CredentialError(str(exc)) from exc
    if not validated.lower().startswith("https://"):
        raise CredentialError("AWS Bedrock endpoint URL must use https://.")
    return validated


def validate_provider_inputs(
    provider: str,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
) -> Optional[str]:
    """Validate and normalize provider-specific base_url/model requirements before any outbound call."""
    provider = (provider or "").strip().lower()
    if provider == "aws_bedrock":
        if not (model or "").strip():
            raise CredentialError("AWS Bedrock model ID is required (e.g. anthropic.claude-3-5-sonnet-20241022-v2:0).")
        return _resolve_bedrock_endpoint(base_url)
    validated_base_url = None
    if provider in {"custom", "azure", "vllm"} or (base_url and base_url.strip()):
        try:
            validated_base_url = validate_byok_base_url(base_url or "")
        except ValueError as exc:
            raise CredentialError(str(exc)) from exc
    if provider == "azure":
        from urllib.parse import urlparse
        host = (urlparse(validated_base_url or "").hostname or "").lower()
        if not (
            host.endswith(".openai.azure.com")
            or host.endswith(".cognitiveservices.azure.com")
            or host.endswith(".services.ai.azure.com")
        ):
            raise CredentialError(
                "Azure endpoint must be an *.openai.azure.com, *.cognitiveservices.azure.com, or *.services.ai.azure.com URL."
            )
        if not (model or "").strip():
            raise CredentialError("Azure deployment name (model) is required.")
    return validated_base_url


def _parse_bedrock_credentials(secret: str) -> tuple[str, str, Optional[str]]:
    import json
    raw = (secret or "").strip()
    if raw.startswith("{"):
        data = json.loads(raw)
        ak = str(data.get("access_key_id") or "").strip()
        sk = str(data.get("secret_access_key") or "").strip()
        st = str(data.get("session_token") or "").strip() or None
    elif ":" in raw:
        parts = raw.split(":", 2)
        ak = parts[0].strip()
        sk = parts[1].strip()
        st = parts[2].strip() if len(parts) > 2 and parts[2].strip() else None
    else:
        raise CredentialError(
            "AWS Bedrock credentials must be 'access_key_id:secret_access_key' or JSON with access_key_id and secret_access_key."
        )
    if not ak or not sk:
        raise CredentialError("Both AWS access_key_id and secret_access_key are required.")
    return ak, sk, st


def validate_provider_key(provider: str, secret: str, base_url: Optional[str] = None, model: Optional[str] = None) -> Dict[str, Any]:
    """Check a key against the provider. Raises httpx.HTTPStatusError on rejection."""
    provider = normalize_provider(provider)
    secret = (secret or "").strip()
    if not secret:
        raise CredentialError("API key is required.")
    validated_base_url = validate_provider_inputs(provider, base_url=base_url, model=model)
    base_url = validated_base_url if validated_base_url is not None else base_url

    if provider == "aws_bedrock":
        # Offline credential shape + endpoint validation (no live AWS STS call in CI)
        _parse_bedrock_credentials(secret)
        return {"valid": True, "provider": provider, "model_count": 1, "endpoint": base_url}

    if provider == "vllm":
        models_url = f"{(base_url or '').rstrip('/')}/models"
        response = httpx.get(models_url, headers={"Authorization": f"Bearer {secret}"}, timeout=15.0)
        response.raise_for_status()
        data = response.json() if response.content else {}
        count = len(data.get("data", [])) if isinstance(data.get("data"), list) else 0
        return {"valid": True, "provider": provider, "model_count": count}

    if provider == "gemini":
        response = httpx.get(_GEMINI_MODELS_URL, headers={"x-goog-api-key": secret}, timeout=15.0)
        response.raise_for_status()
        names = [str(m.get("name", "")).removeprefix("models/") for m in response.json().get("models", [])]
        return {"valid": True, "provider": provider, "model_count": len([n for n in names if n])}

    url = _VALIDATION_URLS.get(provider)
    if url:
        response = httpx.get(url, headers={"Authorization": f"Bearer {secret}"}, timeout=15.0)
        response.raise_for_status()
        data = response.json() if response.content else {}
        count = len(data.get("data", [])) if isinstance(data.get("data"), list) else 0
        return {"valid": True, "provider": provider, "model_count": count}

    # cloudflare / custom: one tiny generation through the gateway's BYOK path.
    import asyncio
    from services.llm_generation_service import LLMFailure, llm_gateway

    try:
        asyncio.run(
            llm_gateway.generate_with_byok_provider(
                provider=provider,
                api_key=secret,
                model=model,
                base_url=base_url,
                prompt="Reply with OK.",
                temperature=0.0,
                purpose="byok_test",
            )
        )
    except LLMFailure as exc:
        status = exc.status_code or (429 if exc.category == "Quota" else 400)
        request = httpx.Request("POST", "https://byok.invalid/validate")
        raise httpx.HTTPStatusError("validation failed", request=request, response=httpx.Response(status, request=request)) from None
    return {"valid": True, "provider": provider, "model_count": 0}


def _owner_filter(query, tenant_id: int, user_id: Optional[int]):
    query = query.filter(models.TenantLLMProvider.tenant_id == tenant_id)
    if user_id is None:
        return query.filter(models.TenantLLMProvider.user_id.is_(None))
    return query.filter(models.TenantLLMProvider.user_id == user_id)


def list_credentials(db: Session, tenant_id: int, user_id: Optional[int]) -> List[models.TenantLLMProvider]:
    """Organization keys (user_id=None) or one member's personal keys."""
    return (
        _owner_filter(db.query(models.TenantLLMProvider), tenant_id, user_id)
        .order_by(
            models.TenantLLMProvider.provider.asc(),
            models.TenantLLMProvider.is_default.desc(),
            models.TenantLLMProvider.priority.asc(),
            models.TenantLLMProvider.id.asc(),
        )
        .all()
    )


def get_credential(db: Session, tenant_id: int, user_id: Optional[int], credential_id: int) -> Optional[models.TenantLLMProvider]:
    return (
        _owner_filter(db.query(models.TenantLLMProvider), tenant_id, user_id)
        .filter(models.TenantLLMProvider.id == credential_id)
        .first()
    )


def create_credential(
    db: Session,
    *,
    tenant_id: int,
    user_id: Optional[int],
    provider: str,
    label: Optional[str],
    secret: str,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    priority: int = 1,
    make_default: bool = False,
    validate: bool = True,
) -> models.TenantLLMProvider:
    provider = normalize_provider(provider)
    clean = (secret or "").strip()
    if not clean:
        raise CredentialError("API key is required.")

    validated_base_url = validate_provider_inputs(provider, base_url=base_url, model=model)

    owned = _owner_filter(db.query(models.TenantLLMProvider), tenant_id, user_id).filter(
        models.TenantLLMProvider.provider == provider
    )
    fingerprint = fingerprint_secret(clean)
    for row in owned.all():
        _ensure_key_metadata(row)
        if row.fingerprint == fingerprint:
            raise CredentialError("This API key is already saved.")
    count = owned.with_entities(func.count(models.TenantLLMProvider.id)).scalar() or 0
    if count >= MAX_KEYS_PER_PROVIDER:
        raise CredentialError(f"A maximum of {MAX_KEYS_PER_PROVIDER} keys per provider is supported.")

    if validate:
        validate_provider_key(provider, clean, base_url=validated_base_url, model=model)

    is_default = bool(make_default or count == 0)
    if is_default:
        owned.update({models.TenantLLMProvider.is_default: False}, synchronize_session=False)

    now = naive_utc_now()
    row = models.TenantLLMProvider(
        tenant_id=tenant_id,
        user_id=user_id,
        provider=provider,
        label=((label or "").strip() or f"{provider.title()} key")[:100],
        api_key_encrypted=encrypt_secret(clean),
        base_url=validated_base_url,
        model=(model or "").strip() or None,
        priority=max(1, min(int(priority or 1), 100)),
        is_enabled=True,
        status="active",
        is_default=is_default,
        fingerprint=fingerprint,
        suffix=clean[-4:],
        last_validated_at=now if validate else None,
    )
    db.add(row)
    db.flush()
    return row


def set_default(db: Session, row: models.TenantLLMProvider) -> None:
    _owner_filter(db.query(models.TenantLLMProvider), row.tenant_id, row.user_id).filter(
        models.TenantLLMProvider.provider == row.provider
    ).update({models.TenantLLMProvider.is_default: False}, synchronize_session=False)
    row.is_default = True


def promote_replacement_default(db: Session, tenant_id: int, user_id: Optional[int], provider: str) -> None:
    replacement = (
        _owner_filter(db.query(models.TenantLLMProvider), tenant_id, user_id)
        .filter(models.TenantLLMProvider.provider == provider, models.TenantLLMProvider.is_enabled.is_(True))
        .order_by(models.TenantLLMProvider.priority.asc(), models.TenantLLMProvider.id.asc())
        .first()
    )
    if replacement:
        replacement.is_default = True


def record_usage(
    *,
    tenant_id: Optional[int],
    user_id: Optional[int],
    key_source: str,
    provider: str,
    status: str,
    feature: str = "general",
    request_id: Optional[str] = None,
    credential_id: Optional[int] = None,
    requested_model: Optional[str] = None,
    http_status: Optional[int] = None,
    error_code: Optional[str] = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    latency_ms: int = 0,
) -> None:
    """Best-effort usage row + key health update. Never raises; never stores prompts or keys."""
    try:
        with SessionLocal() as db:
            credential = None
            if credential_id:
                credential = db.query(models.TenantLLMProvider).filter_by(id=int(credential_id)).first()
            db.add(
                models.LlmRequestUsage(
                    request_id=(request_id or uuid.uuid4().hex)[:64],
                    tenant_id=tenant_id,
                    user_id=user_id,
                    credential_id=credential.id if credential else None,
                    credential_label=credential.label if credential else None,
                    credential_suffix=credential.suffix if credential else None,
                    key_source=key_source,
                    provider=(provider or "unknown")[:50],
                    feature=(feature or "general")[:100],
                    requested_model=(requested_model or None) and requested_model[:150],
                    status=status,
                    http_status=http_status,
                    error_code=(error_code or None) and error_code[:50],
                    input_tokens=max(0, int(input_tokens or 0)),
                    output_tokens=max(0, int(output_tokens or 0)),
                    total_tokens=max(0, int(input_tokens or 0) + int(output_tokens or 0)),
                    latency_ms=max(0, int(latency_ms or 0)),
                )
            )
            health_changed = False
            if credential is not None:
                now = naive_utc_now()
                credential.last_used_at = now
                if status == "success":
                    if credential.cooldown_until or credential.last_error:
                        health_changed = True
                    credential.cooldown_until = None
                    credential.last_error = None
                elif http_status in AUTH_FAILURE_STATUS:
                    credential.status = "invalid"
                    credential.last_error = "The provider rejected this key."
                    health_changed = True
                elif http_status in QUOTA_STATUS or error_code == "Quota":
                    credential.cooldown_until = now + timedelta(seconds=QUOTA_COOLDOWN_SECONDS)
                    credential.last_error = "Provider rate limit or quota reached."
                    health_changed = True
            db.commit()
            if health_changed:
                invalidate_tenant_llm_config(credential.tenant_id)
    except Exception as exc:  # analytics must never break generation
        logger.debug("BYOK usage write skipped: %s", type(exc).__name__)


def usage_report(
    db: Session,
    *,
    tenant_id: int,
    user_id: Optional[int] = None,
    days: int = 30,
) -> Dict[str, Any]:
    """Usage for the organization (user_id=None) or for one member's own requests."""
    days = max(1, min(int(days), 365))
    start = (naive_utc_now() - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    query = db.query(models.LlmRequestUsage).filter(
        models.LlmRequestUsage.tenant_id == tenant_id,
        models.LlmRequestUsage.created_at >= start,
    )
    if user_id is not None:
        query = query.filter(models.LlmRequestUsage.user_id == user_id)
    rows = query.order_by(models.LlmRequestUsage.created_at.desc()).all()

    totals = {
        "requests": len(rows),
        "successful_requests": sum(1 for r in rows if r.status == "success"),
        "failed_requests": sum(1 for r in rows if r.status != "success"),
        "total_tokens": sum(r.total_tokens or 0 for r in rows),
        "average_latency_ms": round(sum(r.latency_ms or 0 for r in rows) / len(rows)) if rows else 0,
    }
    totals["success_rate"] = (
        round(totals["successful_requests"] / totals["requests"] * 100, 1) if totals["requests"] else 0
    )
    by_source: Dict[str, int] = {"system": 0, "organization": 0, "personal": 0}
    daily_map: Dict[str, Dict[str, Any]] = {}
    for offset in range(days):
        day = (start + timedelta(days=offset)).date().isoformat()
        daily_map[day] = {"date": day, "requests": 0, "tokens": 0, "errors": 0, "own_key_requests": 0}
    by_key: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        by_source[r.key_source] = by_source.get(r.key_source, 0) + 1
        point = daily_map.setdefault(
            r.created_at.date().isoformat(),
            {"date": r.created_at.date().isoformat(), "requests": 0, "tokens": 0, "errors": 0, "own_key_requests": 0},
        )
        point["requests"] += 1
        point["tokens"] += r.total_tokens or 0
        point["errors"] += int(r.status != "success")
        point["own_key_requests"] += int(r.key_source != "system")
        bucket_key = f"cred:{r.credential_id}" if r.credential_id else f"{r.key_source}:{r.provider}:{r.credential_suffix or ''}"
        bucket = by_key.setdefault(
            bucket_key,
            {
                "credential_id": r.credential_id,
                "key_source": r.key_source,
                "provider": r.provider,
                "label": r.credential_label
                or ("DataSpeakAI system key" if r.key_source == "system" else "Deleted key"),
                "masked_key": f"••••{r.credential_suffix}" if r.credential_suffix else (
                    "Managed by DataSpeakAI" if r.key_source == "system" else "—"
                ),
                "requests": 0,
                "tokens": 0,
                "errors": 0,
            },
        )
        bucket["requests"] += 1
        bucket["tokens"] += r.total_tokens or 0
        bucket["errors"] += int(r.status != "success")

    events = [
        {
            "id": r.id,
            "key_source": r.key_source,
            "provider": r.provider,
            "feature": r.feature,
            "status": r.status,
            "http_status": r.http_status,
            "error_code": r.error_code,
            "total_tokens": r.total_tokens,
            "latency_ms": r.latency_ms,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows[:100]
    ]
    return {
        "period_days": days,
        "totals": totals,
        "by_source": by_source,
        "daily": list(daily_map.values()),
        "by_key": sorted(by_key.values(), key=lambda b: b["requests"], reverse=True),
        "events": events,
    }
