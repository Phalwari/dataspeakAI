"""
Tenant-scoped LLM Privacy & Multi-Provider BYOK Runtime Configuration Service.

Loads, decrypts, and short-TTL caches per-tenant strict_privacy_mode,
byok_fallback_to_system, and ordered TenantLLMProvider entries.
Plaintext keys are never written to Redis or returned by API schemas.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import threading
import time
from typing import Dict, FrozenSet, List, Optional, Tuple
from urllib.parse import urlparse

import models
from database import SessionLocal
from services.connection_factory import DatabaseConnectionFactory, SSRFSecurityViolation
from services.crypto_service import decrypt_secret

logger = logging.getLogger("dataspeak.tenant_llm_config")

_CACHE_TTL_SECONDS = 60.0
_cache_lock = threading.Lock()
_runtime_cache: Dict[int, tuple[float, "TenantLLMRuntimeConfig"]] = {}


@dataclass(frozen=True)
class TenantBYOKProviderConfig:
    id: int
    provider: str
    label: Optional[str]
    api_key: str
    base_url: Optional[str]
    model: Optional[str]
    priority: int
    is_enabled: bool
    user_id: Optional[int] = None  # None = organization key, else that member's personal key
    is_default: bool = False
    status: str = "active"  # active | invalid
    cooldown_until: Optional[datetime] = None
    suffix: Optional[str] = None


@dataclass(frozen=True)
class TenantLLMRuntimeConfig:
    tenant_id: int
    strict_privacy_mode: bool
    byok_fallback_to_system: bool
    providers: tuple[TenantBYOKProviderConfig, ...]
    # "system" (default): platform keys only. "own": organization keys first.
    key_mode: str = "system"
    # Members who chose "use my own keys" for their own requests.
    personal_key_users: FrozenSet[int] = field(default_factory=frozenset)


KEY_SOURCE_ORGANIZATION = "organization"
KEY_SOURCE_PERSONAL = "personal"
KEY_SOURCE_SYSTEM = "system"


@dataclass(frozen=True)
class LLMKeyChain:
    """Ordered BYOK keys to try for one request, and whether system keys may follow."""
    keys: Tuple[Tuple[TenantBYOKProviderConfig, str], ...]
    system_allowed: bool


def naive_utc_now() -> datetime:
    """Current UTC time without tzinfo, matching how DateTime columns are read back."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def as_naive_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _key_is_usable(key: TenantBYOKProviderConfig, now: datetime) -> bool:
    if not key.is_enabled or key.status == "invalid":
        return False
    cooldown = as_naive_utc(key.cooldown_until)
    return not (cooldown and cooldown > now)


def _key_order(key: TenantBYOKProviderConfig) -> tuple:
    return (not key.is_default, key.priority, key.id)


def resolve_key_chain(
    cfg: Optional[TenantLLMRuntimeConfig],
    user_id: Optional[int] = None,
    now: Optional[datetime] = None,
) -> LLMKeyChain:
    """Decide which customer keys power a request.

    - Nothing configured, or organization on "system" and the member not on "own":
      system keys only (today's behaviour).
    - Member on "own": that member's usable personal keys first.
    - Organization on "own": its usable keys next. If it has no enabled key at all,
      system keys are used; otherwise system keys follow only when
      byok_fallback_to_system is on.
    Paused, invalid and cooling-down keys are skipped.
    """
    if cfg is None:
        return LLMKeyChain(keys=(), system_allowed=True)
    now = as_naive_utc(now) or naive_utc_now()
    chain: List[Tuple[TenantBYOKProviderConfig, str]] = []

    if user_id is not None and user_id in cfg.personal_key_users:
        personal = [p for p in cfg.providers if p.user_id == user_id and _key_is_usable(p, now)]
        chain.extend((p, KEY_SOURCE_PERSONAL) for p in sorted(personal, key=_key_order))

    system_allowed = True
    if cfg.key_mode == "own":
        org_enabled = [p for p in cfg.providers if p.user_id is None and p.is_enabled]
        if org_enabled:
            org_usable = [p for p in org_enabled if _key_is_usable(p, now)]
            chain.extend((p, KEY_SOURCE_ORGANIZATION) for p in sorted(org_usable, key=_key_order))
            system_allowed = bool(cfg.byok_fallback_to_system)

    return LLMKeyChain(keys=tuple(chain), system_allowed=system_allowed)


def mask_api_key(key: Optional[str]) -> str:
    if not key:
        return "***"
    return f"...{key[-4:]}" if len(key) >= 4 else "***"


def validate_byok_base_url(url: str) -> str:
    """Validate custom OpenAI-compatible base_url against scheme and SSRF rules."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("Custom provider base_url is required.")

    parsed = urlparse(cleaned)
    allow_private = DatabaseConnectionFactory.allow_private_networks()
    allowed_schemes = {"https", "http"} if allow_private else {"https"}
    if parsed.scheme.lower() not in allowed_schemes:
        raise ValueError("Custom base_url must use https://")
    if not parsed.hostname:
        raise ValueError("Custom base_url must include a valid hostname.")

    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    try:
        DatabaseConnectionFactory.validate_host_ssrf(parsed.hostname, port)
    except SSRFSecurityViolation as exc:
        raise ValueError(str(exc)) from exc
    return cleaned


def invalidate_tenant_llm_config(tenant_id: Optional[int]) -> None:
    if tenant_id is None:
        return
    with _cache_lock:
        _runtime_cache.pop(tenant_id, None)


def clear_tenant_llm_config_cache() -> None:
    with _cache_lock:
        _runtime_cache.clear()


def get_tenant_llm_config(tenant_id: Optional[int]) -> Optional[TenantLLMRuntimeConfig]:
    """Return cached decrypted LLM config for a tenant, or None if unavailable."""
    if tenant_id is None:
        return None

    now = time.monotonic()
    with _cache_lock:
        cached = _runtime_cache.get(tenant_id)
        if cached and cached[0] > now:
            return cached[1]

    db = None
    try:
        db = SessionLocal()
        settings = (
            db.query(models.TenantSettings)
            .filter(models.TenantSettings.tenant_id == tenant_id)
            .first()
        )
        rows = (
            db.query(models.TenantLLMProvider)
            .filter(
                models.TenantLLMProvider.tenant_id == tenant_id,
                models.TenantLLMProvider.is_enabled.is_(True),
            )
            .order_by(models.TenantLLMProvider.priority.asc(), models.TenantLLMProvider.id.asc())
            .all()
        )

        providers: List[TenantBYOKProviderConfig] = []
        for row in rows:
            try:
                raw_key = decrypt_secret(row.api_key_encrypted)
            except Exception:
                logger.warning("Failed to decrypt BYOK key id=%s for tenant_id=%s", row.id, tenant_id)
                continue
            if not raw_key:
                continue
            providers.append(
                TenantBYOKProviderConfig(
                    id=row.id,
                    provider=(row.provider or "").strip().lower(),
                    label=row.label,
                    api_key=raw_key,
                    base_url=row.base_url,
                    model=row.model,
                    priority=row.priority,
                    is_enabled=bool(row.is_enabled),
                    user_id=getattr(row, "user_id", None),
                    is_default=bool(getattr(row, "is_default", False)),
                    status=(getattr(row, "status", None) or "active"),
                    cooldown_until=getattr(row, "cooldown_until", None),
                    suffix=getattr(row, "suffix", None),
                )
            )

        personal_key_users = frozenset(
            uid
            for (uid,) in db.query(models.User.id)
            .filter(models.User.tenant_id == tenant_id, models.User.llm_key_mode == "own")
            .all()
        )

        cfg = TenantLLMRuntimeConfig(
            tenant_id=tenant_id,
            strict_privacy_mode=bool(getattr(settings, "strict_privacy_mode", False)) if settings else False,
            byok_fallback_to_system=bool(getattr(settings, "byok_fallback_to_system", False)) if settings else False,
            providers=tuple(providers),
            key_mode=(getattr(settings, "llm_key_mode", None) or "system") if settings else "system",
            personal_key_users=personal_key_users,
        )
        with _cache_lock:
            _runtime_cache[tenant_id] = (time.monotonic() + _CACHE_TTL_SECONDS, cfg)
        return cfg
    except Exception as exc:
        logger.debug("Unable to load tenant LLM config for tenant_id=%s: %s", tenant_id, exc)
        return None
    finally:
        if db is not None:
            db.close()
