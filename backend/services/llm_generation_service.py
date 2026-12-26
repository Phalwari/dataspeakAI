"""
Universal LLM direct generation service supporting text-only and multimodal (vision) generation,
unified under the non-blocking async LLMGateway.

Features:
- Multi-key harvesting: comma-separated GEMINI_API_KEY(s), GEMINI_API_KEY_1..15, GROQ_API_KEY(s)
- Automatic rate-limit (429/403) token exhaustion detection & instant failover to next key
- Proactive key cooldown tracker to bypass exhausted keys on subsequent calls
- Non-blocking async generate() and native SSE generate_stream() via httpx.AsyncClient
- Observability datastore integration via LLMMetrics
- Direct Google Gemini REST API -> Groq API failover chain
- Thread-safe Round-Robin key rotation across requests to distribute quota
"""
import os
import json
import hashlib
import httpx
import time
import random
import asyncio
import threading
import logging
import contextvars
import re
import uuid
from dataclasses import dataclass
from typing import List, Optional, Any, Dict, AsyncGenerator, Callable
from dotenv import load_dotenv

from services.llm_metrics import llm_metrics

# Ensure .env is always loaded from backend or root directory
_backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_env_backend = os.path.join(_backend_dir, ".env")
_env_root = os.path.join(os.path.dirname(_backend_dir), ".env")
if os.path.exists(_env_backend):
    load_dotenv(_env_backend)
if os.path.exists(_env_root):
    load_dotenv(_env_root)
load_dotenv()

logger = logging.getLogger("dataspeak.llm_generation")


class LLMFailure(RuntimeError):
    """A safe, categorized LLM failure; provider details stay internal."""

    def __init__(self, category: str, *, retryable: bool = False, status_code: Optional[int] = None):
        if category not in {"Timeout", "Quota", "ProviderError", "InvalidResponse"}:
            raise ValueError("Unsupported LLM failure category")
        self.category = category
        self.retryable = retryable
        # Upstream HTTP status (when known) so BYOK key health can tell a revoked
        # key (401) from a rate limit (402/403/429). Never shown to end users.
        self.status_code = status_code
        super().__init__(category)


def _configured_seconds(name: str, default: float, *, allow_zero: bool = False) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = float(raw)
        if not (value >= 0 if allow_zero else value > 0) or not value < float("inf"):
            raise ValueError
        return value
    except ValueError:
        logger.warning("Invalid LLM setting %s; using default", name)
        return default


def _classify_failure(error: Exception) -> LLMFailure:
    if isinstance(error, LLMFailure):
        return error
    if isinstance(error, json.JSONDecodeError):
        return LLMFailure("InvalidResponse")
    if isinstance(error, (httpx.TimeoutException, TimeoutError, asyncio.TimeoutError)):
        return LLMFailure("Timeout", retryable=True)
    if isinstance(error, httpx.TransportError):
        return LLMFailure("ProviderError", retryable=True)
    return LLMFailure("ProviderError")


def _remaining(deadline: Optional[float], default: float) -> float:
    if deadline is None:
        return default
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise LLMFailure("Timeout", retryable=True)
    return min(default, remaining)


def _provider_text(response: httpx.Response, provider: str) -> str:
    try:
        data = response.json()
        if provider == "gemini":
            value = data["candidates"][0]["content"]["parts"][0]["text"]
        else:
            value = data["choices"][0]["message"]["content"]
        if not isinstance(value, str) or not value.strip():
            raise ValueError
        return value
    except (ValueError, TypeError, KeyError, IndexError):
        raise LLMFailure("InvalidResponse") from None

# ── Key Harvesting & Extraction ───────────────────────────────────────────────

def _extract_keys(val: Optional[str]) -> List[str]:
    """Split comma, semicolon, or newline-separated API keys."""
    if not val:
        return []
    res = []
    cleaned = val.replace(";", ",").replace("\n", ",")
    for part in cleaned.split(","):
        p = part.strip()
        if p and p not in res:
            res.append(p)
    return res


def _get_all_gemini_keys() -> List[str]:
    """
    Harvest Gemini API keys from env vars.

    Caveat: Google AI Studio enforces RPM/RPD limits per GCP project, not per
    API key. Multiple keys created inside the same GCP project share a single
    quota bucket and will 429 together. Set GEMINI_SHARED_PROJECT_KEYS=true
    to fast-fail across sibling Gemini keys on the first 429.
    """
    keys = []
    # Check plural and singular environment variables
    for var in ["GEMINI_API_KEYS", "GOOGLE_API_KEYS", "GEMINI_API_KEY", "GOOGLE_API_KEY"]:
        for k in _extract_keys(os.getenv(var)):
            if k not in keys:
                keys.append(k)
    # Check indexed variables (GEMINI_API_KEY_1..15)
    for i in range(1, 16):
        for var in [f"GEMINI_API_KEY_{i}", f"GOOGLE_API_KEY_{i}"]:
            for k in _extract_keys(os.getenv(var)):
                if k not in keys:
                    keys.append(k)
    return keys


def _get_keys_for_prefixes(prefixes: tuple[str, ...]) -> List[str]:
    """Harvest API keys from <PREFIX>S, <PREFIX>, and <PREFIX>_1..15."""
    keys: List[str] = []
    for prefix in prefixes:
        for var in (f"{prefix}S", prefix):
            for k in _extract_keys(os.getenv(var)):
                if k not in keys:
                    keys.append(k)
    for i in range(1, 16):
        for prefix in prefixes:
            for k in _extract_keys(os.getenv(f"{prefix}_{i}")):
                if k not in keys:
                    keys.append(k)
    return keys


def _get_provider_keys(provider_name: str) -> List[str]:
    if provider_name == "gemini":
        return _get_all_gemini_keys()
    spec = OPENAI_COMPAT_PROVIDERS.get(provider_name)
    if spec is None:
        return []
    return _get_keys_for_prefixes(spec.env_key_prefixes)


def _get_all_groq_keys() -> List[str]:
    return _get_keys_for_prefixes(("GROQ_API_KEY",))


def _get_all_openrouter_keys() -> List[str]:
    return _get_keys_for_prefixes(("OPENROUTER_API_KEY",))


# ── Token Depletion & Quota Cooldown Tracker ─────────────────────────────────

_provider_counters: Dict[str, int] = {}
_counter_lock = threading.Lock()
# Maps key -> timestamp until which it is throttled / exhausted
_key_cooldowns: Dict[str, float] = {}


def _rotate_keys(keys: List[str], provider_type: str) -> List[str]:
    """Rotate keys list so that subsequent requests start from the next key (Round-Robin)."""
    if len(keys) <= 1 or provider_type == "explicit":
        return keys
    with _counter_lock:
        current = _provider_counters.get(provider_type, 0)
        start_idx = current % len(keys)
        _provider_counters[provider_type] = current + 1
    return keys[start_idx:] + keys[:start_idx]


def _get_active_ordered_keys(keys: List[str], provider_type: str) -> List[str]:
    """
    Returns keys prioritized by health status:
    1. Active keys (not on cooldown), rotated round-robin.
    2. Depleted/cooldown keys placed at the very end as an emergency last resort.
    """
    now = time.time()
    active = [k for k in keys if _key_cooldowns.get(k, 0) < now]
    cooling = [k for k in keys if _key_cooldowns.get(k, 0) >= now]

    rotated_active = _rotate_keys(active, provider_type) if active else []
    return rotated_active + cooling


def _mask_key(key: str) -> str:
    return f"...{key[-4:]}" if len(key) >= 4 else "key"


# ── Active Model Configurations ──────────────────────────────────────────────

GEMINI_MODELS = [
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
    "gemini-pro-latest",
]

GEMINI_FAST_MODELS = [
    "gemini-flash-lite-latest",
]


def _byok_gemini_models(model: Optional[str]) -> List[str]:
    """Model order for a customer's own Gemini key.

    The key's chosen model (if any) first, then the fast models, then the rest,
    so one slow or unavailable model moves on to the next instead of ending the
    attempt. A single customer key cannot exhaust the budget the way the system
    key pool can, so it is bounded by ``_byok_model_budget()`` instead.
    """
    ordered = ([model] if model else []) + GEMINI_FAST_MODELS + GEMINI_MODELS
    return list(dict.fromkeys(m for m in ordered if m))


def _byok_model_budget() -> float:
    return _configured_seconds("LLM_BYOK_MODEL_BUDGET_SECONDS", 25.0)

GROQ_MODELS = [
    "llama-3.3-70b-versatile",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "llama-3.1-8b-instant",
]

CLOUDFLARE_MODELS = [
    "@cf/openai/gpt-oss-120b",
    "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    "@cf/meta/llama-3.1-8b-instruct-fast",
]

OPENROUTER_MODELS = [
    "google/gemma-4-31b-it:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "google/gemma-4-26b-a4b-it:free",
    "openrouter/free",
]

SAMBANOVA_MODELS = [
    "gpt-oss-120b",
    "gemma-4-31B-it",
]

MISTRAL_MODELS = [
    "mistral-small-latest",
    "open-mistral-nemo",
]

OPENAI_MODELS = [
    "gpt-4o-mini",
    "gpt-4o",
]


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    base_url_template: str
    env_key_prefixes: tuple[str, ...]
    env_model_var: str
    default_models: tuple[str, ...]
    fast_models: tuple[str, ...]
    trains_on_free_tier: bool
    user_key_attr: Optional[str] = None
    requires_account_id_env: Optional[str] = None
    extra_headers_fn: Optional[Callable[[], Dict[str, str]]] = None


def _openrouter_extra_headers() -> Dict[str, str]:
    # The referer comes from FRONTEND_URL only; with it unset the header is omitted.
    referer = (os.getenv("FRONTEND_URL") or "").split(",")[0].strip()
    headers = {"X-Title": "DataSpeakAI"}
    if referer:
        headers["HTTP-Referer"] = referer
    return headers


OPENAI_COMPAT_PROVIDERS: Dict[str, ProviderSpec] = {
    "groq": ProviderSpec(
        name="groq",
        base_url_template="https://api.groq.com/openai/v1/chat/completions",
        env_key_prefixes=("GROQ_API_KEY",),
        env_model_var="GROQ_MODEL",
        default_models=tuple(GROQ_MODELS),
        fast_models=("llama-3.1-8b-instant", "openai/gpt-oss-20b"),
        trains_on_free_tier=False,
        user_key_attr="groq_api_key",
    ),
    "cloudflare": ProviderSpec(
        name="cloudflare",
        base_url_template="https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/chat/completions",
        env_key_prefixes=("CLOUDFLARE_AI_API_TOKEN", "CF_API_TOKEN"),
        env_model_var="CLOUDFLARE_AI_MODEL",
        default_models=tuple(CLOUDFLARE_MODELS),
        fast_models=("@cf/meta/llama-3.1-8b-instruct-fast",),
        trains_on_free_tier=False,
        requires_account_id_env="CLOUDFLARE_ACCOUNT_ID",
    ),
    "openrouter": ProviderSpec(
        name="openrouter",
        base_url_template="https://openrouter.ai/api/v1/chat/completions",
        env_key_prefixes=("OPENROUTER_API_KEY",),
        env_model_var="OPENROUTER_MODEL",
        default_models=tuple(OPENROUTER_MODELS),
        fast_models=("google/gemma-4-26b-a4b-it:free", "openrouter/free"),
        trains_on_free_tier=True,
        user_key_attr="openrouter_api_key",
        extra_headers_fn=_openrouter_extra_headers,
    ),
    "sambanova": ProviderSpec(
        name="sambanova",
        base_url_template="https://api.sambanova.ai/v1/chat/completions",
        env_key_prefixes=("SAMBANOVA_API_KEY",),
        env_model_var="SAMBANOVA_MODEL",
        default_models=tuple(SAMBANOVA_MODELS),
        fast_models=("gemma-4-31B-it", "gpt-oss-120b"),
        trains_on_free_tier=False,
    ),
    "mistral": ProviderSpec(
        name="mistral",
        base_url_template="https://api.mistral.ai/v1/chat/completions",
        env_key_prefixes=("MISTRAL_API_KEY",),
        env_model_var="MISTRAL_MODEL",
        default_models=tuple(MISTRAL_MODELS),
        fast_models=("open-mistral-nemo", "mistral-small-latest"),
        trains_on_free_tier=True,
    ),
    # BYOK-only OpenAI-compatible specs (excluded from DEFAULT_PROVIDER_ORDER)
    "azure": ProviderSpec(
        name="azure",
        base_url_template="",
        env_key_prefixes=("AZURE_OPENAI_API_KEY",),
        env_model_var="AZURE_OPENAI_DEPLOYMENT",
        default_models=("gpt-4o", "gpt-4.1"),
        fast_models=("gpt-4o-mini", "gpt-4.1-mini"),
        trains_on_free_tier=False,
    ),
    "openai": ProviderSpec(
        name="openai",
        base_url_template="https://api.openai.com/v1/chat/completions",
        env_key_prefixes=("OPENAI_API_KEY",),
        env_model_var="OPENAI_MODEL",
        default_models=tuple(OPENAI_MODELS),
        fast_models=("gpt-4o-mini",),
        trains_on_free_tier=False,
    ),
    "custom": ProviderSpec(
        name="custom",
        base_url_template="",
        env_key_prefixes=(),
        env_model_var="CUSTOM_LLM_MODEL",
        default_models=("gpt-4o-mini",),
        fast_models=("gpt-4o-mini",),
        trains_on_free_tier=False,
    ),
}

DEFAULT_PROVIDER_ORDER = ("azure", "gemini", "groq", "cloudflare", "openrouter", "sambanova", "mistral")
DEFAULT_FAST_PROVIDER_ORDER = ("azure", "groq", "cloudflare", "gemini", "sambanova", "openrouter", "mistral")
VISION_PROVIDERS = ("azure", "gemini", "groq", "openrouter")
TRAINING_FREE_TIER_PROVIDERS = frozenset(
    {"gemini"} | {name for name, spec in OPENAI_COMPAT_PROVIDERS.items() if spec.trains_on_free_tier}
)


def _is_strict_privacy_enabled(
    strict_privacy: Optional[bool] = None,
    tenant_strict: Optional[bool] = None,
) -> bool:
    if strict_privacy is not None:
        return bool(strict_privacy)
    if tenant_strict is not None:
        return bool(tenant_strict)
    return _is_truthy_env("LLM_STRICT_PRIVACY_MODE", False)

PURPOSE_TIER_MAP: Dict[str, str] = {
    "conversation_title": "fast_lightweight",
    "conversation_summary": "fast_lightweight",
    "intent_classification": "fast_lightweight",
    "intent_routing": "fast_lightweight",
    "rag_query_rewrite": "fast_lightweight",
    "context_resolution": "fast_lightweight",
    "nl_to_sql": "reasoning_heavy",
    "mongo_query": "reasoning_heavy",
    "sql_synthesis": "fast_lightweight",
    "sql_summary": "fast_lightweight",
    "rag_synthesis": "reasoning_heavy",
    "rag_chat": "reasoning_heavy",
    "hybrid_chat": "reasoning_heavy",
    "hybrid_react": "reasoning_heavy",
    "document_search": "reasoning_heavy",
    "ai_insights": "reasoning_heavy",
    "chat": "reasoning_heavy",
    "general": "reasoning_heavy",
    "ocr": "multimodal",
    "vision": "multimodal",
}


def _resolve_tier(purpose: Optional[str]) -> str:
    norm = (purpose or "general").strip().lower()
    if norm == "widget_chat":
        widget_tier = (os.getenv("LLM_WIDGET_TIER") or "fast_lightweight").strip().lower()
        return widget_tier if widget_tier in {"fast_lightweight", "reasoning_heavy"} else "fast_lightweight"
    return PURPOSE_TIER_MAP.get(norm, "reasoning_heavy")

QUOTA_STATUS_CODES = {402, 403, 429}
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def _is_truthy_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_provider_list(raw: str, allowed: tuple[str, ...] = DEFAULT_PROVIDER_ORDER) -> List[str]:
    configured: List[str] = []
    for part in raw.replace(";", ",").split(","):
        p = part.strip().lower()
        if p in allowed and p not in configured:
            configured.append(p)
    return configured


def _resolve_provider_order(
    provider: Optional[str] = "auto",
    *,
    purpose: Optional[str] = None,
    strict_privacy: bool = False,
) -> List[str]:
    """
    Resolve provider execution order from LLM_PROVIDER_ORDER (or LLM_FAST_PROVIDER_ORDER
    for fast_lightweight purposes).
    If strict_privacy=True, exclude unpaid providers that train on API inputs (fail closed).
    """
    tier = _resolve_tier(purpose) if purpose else "reasoning_heavy"
    prov = (provider or "auto").strip().lower()

    if tier == "fast_lightweight" and prov in ("", "auto"):
        configured = _parse_provider_list(os.getenv("LLM_FAST_PROVIDER_ORDER", ""))
        default_order = DEFAULT_FAST_PROVIDER_ORDER
    else:
        configured = _parse_provider_list(os.getenv("LLM_PROVIDER_ORDER", ""))
        default_order = DEFAULT_PROVIDER_ORDER

    if not configured:
        configured = list(default_order)
    else:
        for p in default_order:
            if p not in configured:
                configured.append(p)

    if prov in DEFAULT_PROVIDER_ORDER:
        ordered = [prov] + [p for p in configured if p != prov]
    else:
        ordered = configured

    if strict_privacy:
        ordered = [p for p in ordered if p not in TRAINING_FREE_TIER_PROVIDERS]
    return ordered


def _resolve_vision_provider_order(
    provider_order: Optional[List[str]] = None,
    *,
    strict_privacy: bool = False,
) -> List[str]:
    """Resolve vision provider execution order from explicit list, VISION_PROVIDER_ORDER, or LLM_PROVIDER_ORDER."""
    if provider_order is not None:
        explicit: List[str] = []
        for item in provider_order:
            p = (item or "").strip().lower()
            if p in VISION_PROVIDERS and p not in explicit:
                explicit.append(p)
        return [p for p in explicit if not (strict_privacy and p in TRAINING_FREE_TIER_PROVIDERS)]

    configured = _parse_provider_list(os.getenv("VISION_PROVIDER_ORDER", ""), allowed=VISION_PROVIDERS)
    if configured:
        for p in VISION_PROVIDERS:
            if p not in configured:
                configured.append(p)
        return [p for p in configured if not (strict_privacy and p in TRAINING_FREE_TIER_PROVIDERS)]

    return [
        p
        for p in _resolve_provider_order("auto", strict_privacy=strict_privacy)
        if p in VISION_PROVIDERS
    ]


def _build_azure_chat_url(
    endpoint: str,
    deployment: str,
    api_version: str = "2024-10-21",
) -> tuple[str, bool]:
    """Build Azure OpenAI or Azure AI Foundry chat completions URL.

    Returns ``(url, send_model_in_body)``.
    """
    base = (endpoint or "").strip().rstrip("/")
    if not base:
        raise ValueError("Missing required AZURE_OPENAI_ENDPOINT for azure")
    ver = (api_version or os.getenv("AZURE_OPENAI_API_VERSION") or "2024-10-21").strip()
    lower = base.lower()
    if "/chat/completions" in lower:
        sep = "&" if "?" in base else "?"
        url = base if "api-version=" in lower else f"{base}{sep}api-version={ver}"
        return url, ("/openai/deployments/" not in lower)
    if ".services.ai.azure.com" in lower:
        if lower.endswith("/models"):
            return f"{base}/chat/completions?api-version={ver}", True
        return f"{base}/models/chat/completions?api-version={ver}", True
    return f"{base}/openai/deployments/{deployment}/chat/completions?api-version={ver}", False


def _openai_provider_config(
    provider_name: str,
    key: str,
    base_url_override: Optional[str] = None,
    model: Optional[str] = None,
) -> tuple[str, Dict[str, str]]:
    """Build endpoint URL and auth headers for OpenAI-compatible providers."""
    if provider_name == "azure":
        endpoint = (base_url_override or os.getenv("AZURE_OPENAI_ENDPOINT") or "").strip()
        deployment = (model or os.getenv("AZURE_OPENAI_DEPLOYMENT") or "gpt-4o-mini").strip()
        api_version = (os.getenv("AZURE_OPENAI_API_VERSION") or "2024-10-21").strip()
        url, _ = _build_azure_chat_url(endpoint, deployment, api_version)
        return url, {
            "api-key": key,
            "Content-Type": "application/json",
        }

    spec = OPENAI_COMPAT_PROVIDERS.get(provider_name)
    if base_url_override:
        url = base_url_override
    elif spec is not None:
        if spec.requires_account_id_env:
            account_id = (os.getenv(spec.requires_account_id_env) or "").strip()
            if not account_id:
                raise ValueError(f"Missing required {spec.requires_account_id_env} for {provider_name}")
            url = spec.base_url_template.format(account_id=account_id)
        else:
            url = spec.base_url_template
    else:
        url = "https://api.groq.com/openai/v1/chat/completions"

    headers: Dict[str, str] = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if spec is not None and spec.extra_headers_fn is not None:
        headers.update(spec.extra_headers_fn())
    return url, headers


# ── Unified Non-Blocking Async LLMGateway ────────────────────────────────────

# ── AI Credentials (BYOK) routing & usage ─────────────────────────────────────

async def _resolve_ai_credentials(tenant_id: Optional[int], user: Optional[Any], api_key: Optional[str]):
    """Resolve (tenant_id, user_id, tenant_cfg, key_chain) for one generation.

    An explicit ``api_key`` bypasses AI Credentials entirely. Otherwise the
    organization/member come from the arguments or the request's LLM scope.
    """
    from services.tenant_llm_config_service import LLMKeyChain, get_tenant_llm_config, resolve_key_chain
    from services.llm_scope import get_llm_scope

    if api_key is not None:
        return tenant_id, None, None, LLMKeyChain(keys=(), system_allowed=True)
    scope = get_llm_scope()
    user_id: Optional[int] = None
    if tenant_id is None and scope is not None:
        tenant_id = scope.tenant_id
    if scope is not None and scope.tenant_id == tenant_id:
        user_id = scope.user_id
    if user_id is None and user is not None and getattr(user, "tenant_id", None) == tenant_id:
        raw_id = getattr(user, "id", None)
        user_id = raw_id if isinstance(raw_id, int) else None
    if tenant_id is None:
        return None, None, None, LLMKeyChain(keys=(), system_allowed=True)
    tenant_cfg = await asyncio.to_thread(get_tenant_llm_config, tenant_id)
    return tenant_id, user_id, tenant_cfg, resolve_key_chain(tenant_cfg, user_id)


async def _record_ai_usage(
    *, tenant_id, user_id, key_source, provider, credential_id, request_id, purpose, model,
    started, prompt_tokens, text_out, err, output_tokens: Optional[int] = None,
) -> None:
    if tenant_id is None:
        return
    from services.byok_service import record_usage

    status_code = getattr(err, "status_code", None) if err is not None else None
    resolved_output_tokens = (
        int(output_tokens)
        if output_tokens is not None
        else (max(1, len(text_out) // 4) if text_out else 0)
    )
    await asyncio.to_thread(
        record_usage,
        tenant_id=tenant_id,
        user_id=user_id,
        key_source=key_source,
        provider=provider,
        status="success" if text_out is not None else "failed",
        feature=purpose,
        request_id=request_id,
        credential_id=credential_id,
        requested_model=model,
        http_status=status_code,
        error_code=getattr(err, "category", None) if err is not None else None,
        input_tokens=prompt_tokens,
        output_tokens=resolved_output_tokens,
        latency_ms=int((time.time() - started) * 1000),
    )


_STATUS_IN_MESSAGE = re.compile(r"\(([1-5]\d\d)\)|returned ([1-5]\d\d)")


async def _record_stream_usage(
    key_meta, cand_index, provider, tenant_id, user_id, purpose, model, started,
    prompt_tokens, full_text, err, output_tokens: Optional[int] = None,
) -> None:
    """Record one streamed candidate. ``err=None`` means it completed successfully."""
    if tenant_id is None:
        return
    credential_id, key_source = key_meta.get(cand_index, (None, "system"))
    failure: Optional[LLMFailure] = None
    if err is not None:
        status_code = getattr(err, "status_code", None)
        if status_code is None:
            # Stream errors are plain RuntimeErrors like "... throttled (429)".
            match = _STATUS_IN_MESSAGE.search(str(err))
            status_code = int(match.group(1) or match.group(2)) if match else None
        category = "Quota" if status_code in QUOTA_STATUS_CODES else _classify_failure(err).category
        failure = LLMFailure(category, status_code=status_code)
    await _record_ai_usage(
        tenant_id=tenant_id, user_id=user_id, key_source=key_source, provider=provider,
        credential_id=credential_id, request_id=f"stream-{uuid.uuid4().hex}", purpose=purpose,
        model=model, started=started, prompt_tokens=prompt_tokens,
        text_out=None if failure is not None else (full_text or ""),
        err=failure,
        output_tokens=output_tokens,
    )


class LLMGateway:
    """
    Unified Non-Blocking Async LLM Gateway with Multi-Key Harvesting,
    Round-Robin Quota Rotation, Instant 429/403 Failover, and Native SSE Streaming.
    """

    def __init__(self, request_timeout: Optional[float] = None):
        self.last_provider: Optional[str] = None
        if request_timeout is not None:
            self.request_timeout = float(request_timeout)
        else:
            try:
                self.request_timeout = float(os.getenv("LLM_REQUEST_TIMEOUT", "10.0"))
            except (TypeError, ValueError):
                self.request_timeout = 10.0

    def _get_gemini_candidates(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        user: Optional[Any] = None,
        *,
        tier: str = "reasoning_heavy",
    ) -> tuple[List[str], List[str]]:
        explicit_keys = []
        if api_key:
            explicit_keys.extend(_extract_keys(api_key))
        if user and getattr(user, "gemini_api_key", None):
            explicit_keys.extend(_extract_keys(user.gemini_api_key))

        if explicit_keys:
            ordered_keys = _get_active_ordered_keys(list(dict.fromkeys(explicit_keys)), "explicit")
        else:
            harvested = list(dict.fromkeys(_get_all_gemini_keys()))
            ordered_keys = _get_active_ordered_keys(harvested, "gemini")

        if tier == "fast_lightweight":
            env_model = os.getenv("GEMINI_FAST_MODEL") or os.getenv("GEMINI_MODEL")
            base_models = list(GEMINI_FAST_MODELS)
        else:
            env_model = os.getenv("GEMINI_MODEL")
            base_models = list(GEMINI_MODELS)

        if env_model and env_model not in base_models:
            base_models = [env_model] + base_models
        elif env_model:
            base_models = [env_model] + [m for m in base_models if m != env_model]

        models_to_try = [model] + [m for m in base_models if m != model] if model else base_models
        return ordered_keys, models_to_try

    def _get_openai_compat_candidates(
        self,
        provider_name: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        user: Optional[Any] = None,
        *,
        tier: str = "reasoning_heavy",
    ) -> tuple[List[str], List[str]]:
        spec = OPENAI_COMPAT_PROVIDERS.get(provider_name)
        if spec is None:
            return [], []

        if provider_name == "azure" and not api_key and not (os.getenv("AZURE_OPENAI_ENDPOINT") or "").strip():
            logger.debug("Skipping provider=azure because AZURE_OPENAI_ENDPOINT is unset")
            return [], []

        if spec.requires_account_id_env and not (os.getenv(spec.requires_account_id_env) or "").strip():
            logger.debug("Skipping provider=%s because %s is unset", provider_name, spec.requires_account_id_env)
            return [], []

        explicit_keys: List[str] = []
        if api_key:
            explicit_keys.extend(_extract_keys(api_key))
        if user and spec.user_key_attr and getattr(user, spec.user_key_attr, None):
            explicit_keys.extend(_extract_keys(getattr(user, spec.user_key_attr)))

        if explicit_keys:
            ordered_keys = _get_active_ordered_keys(list(dict.fromkeys(explicit_keys)), "explicit")
        else:
            harvested = list(dict.fromkeys(_get_provider_keys(provider_name)))
            ordered_keys = _get_active_ordered_keys(harvested, provider_name)

        if tier == "fast_lightweight":
            if provider_name == "azure":
                env_model = os.getenv("AZURE_OPENAI_FAST_DEPLOYMENT") or os.getenv(spec.env_model_var)
            else:
                env_model = os.getenv(f"{provider_name.upper()}_FAST_MODEL") or os.getenv(spec.env_model_var)
            base_models = list(spec.fast_models)
        else:
            env_model = os.getenv(spec.env_model_var)
            base_models = list(spec.default_models)

        if env_model and env_model not in base_models:
            base_models = [env_model] + base_models
        elif env_model:
            base_models = [env_model] + [m for m in base_models if m != env_model]

        models_to_try = [model] + [m for m in base_models if m != model] if model else base_models
        return ordered_keys, models_to_try

    def _get_groq_candidates(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        user: Optional[Any] = None,
        *,
        tier: str = "reasoning_heavy",
    ) -> tuple[List[str], List[str]]:
        return self._get_openai_compat_candidates("groq", model, api_key, user, tier=tier)

    def _get_openrouter_candidates(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        user: Optional[Any] = None,
        *,
        tier: str = "reasoning_heavy",
    ) -> tuple[List[str], List[str]]:
        return self._get_openai_compat_candidates("openrouter", model, api_key, user, tier=tier)

    def _openai_provider_config(
        self,
        provider_name: str,
        key: str,
        base_url_override: Optional[str] = None,
        model: Optional[str] = None,
    ) -> tuple[str, Dict[str, str]]:
        return _openai_provider_config(provider_name, key, base_url_override=base_url_override, model=model)

    def _resolve_candidates(
        self,
        provider_name: str,
        model: Optional[str],
        api_key: Optional[str],
        user: Optional[Any],
        tier: str,
    ) -> tuple[List[str], List[str]]:
        if provider_name == "gemini":
            fn = self._get_gemini_candidates
        elif provider_name == "groq":
            fn = self._get_groq_candidates
        elif provider_name == "openrouter":
            fn = self._get_openrouter_candidates
        else:
            return self._get_openai_compat_candidates(provider_name, model, api_key, user, tier=tier)

        if tier != "reasoning_heavy":
            try:
                return fn(model, api_key, user, tier=tier)
            except TypeError:
                return fn(model, api_key, user)
        return fn(model, api_key, user)

    async def _generate_gemini(
        self,
        prompt: str,
        model: Optional[str],
        temperature: float,
        api_key: Optional[str],
        user: Optional[Any],
        tenant_id: Optional[int],
        purpose: str,
        deadline: Optional[float],
        start_time: float,
        prompt_tokens_est: int,
        *,
        byok: bool = False,
        usage_out: Optional[Dict[str, int]] = None,
    ) -> tuple[Optional[str], Optional[LLMFailure]]:
        last_err: Optional[LLMFailure] = None
        tier = _resolve_tier(purpose)
        gemini_keys, gemini_models = self._resolve_candidates("gemini", model, api_key, user, tier)
        if not gemini_keys:
            return None, None
        # A customer's own key: fast models first, and a slow/unavailable model
        # moves on to the next one within a bounded budget.
        byok_budget_end = time.monotonic() + _byok_model_budget() if byok else None
        if byok:
            gemini_models = _byok_gemini_models(model)

        has_active_gemini = any(_key_cooldowns.get(k, 0) <= time.time() for k in gemini_keys)
        provider_timed_out = False
        async with httpx.AsyncClient(timeout=self.request_timeout) as client:
            for key in gemini_keys:
                if provider_timed_out:
                    break
                masked = _mask_key(key)
                now = time.time()
                if has_active_gemini and _key_cooldowns.get(key, 0) > now:
                    continue

                for m in gemini_models:
                    request_timeout = _remaining(deadline, self.request_timeout)
                    if byok_budget_end is not None:
                        budget_left = byok_budget_end - time.monotonic()
                        if budget_left <= 1.0:
                            break
                        request_timeout = min(request_timeout, budget_left)
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={key}"
                    payload = {
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": temperature},
                    }
                    try:
                        resp = await client.post(url, json=payload, timeout=request_timeout)
                        latency_ms = (time.time() - start_time) * 1000

                        if resp.status_code == 200:
                            _key_cooldowns.pop(key, None)
                            text_out = _provider_text(resp, "gemini")

                            try:
                                resp_json = resp.json()
                                usage_meta = resp_json.get("usageMetadata") if isinstance(resp_json, dict) else None
                            except Exception:
                                usage_meta = None
                            real_prompt = (
                                int(usage_meta.get("promptTokenCount") or prompt_tokens_est)
                                if isinstance(usage_meta, dict)
                                else prompt_tokens_est
                            )
                            comp_tokens_est = (
                                int(usage_meta.get("candidatesTokenCount") or max(1, len(text_out) // 4))
                                if isinstance(usage_meta, dict)
                                else max(1, len(text_out) // 4)
                            )
                            if usage_out is not None:
                                usage_out["prompt_tokens"] = real_prompt
                                usage_out["completion_tokens"] = comp_tokens_est
                            llm_metrics.record_request(
                                provider="gemini",
                                model=m,
                                tenant_id=tenant_id,
                                purpose=purpose,
                                prompt_tokens=real_prompt,
                                completion_tokens=comp_tokens_est,
                                latency_ms=latency_ms,
                                status_code=200,
                                masked_key=masked,
                                tier=tier,
                            )
                            return text_out, None

                        elif byok and resp.status_code == 429:
                            # Gemini quotas are per model: try the next model on the same key.
                            last_err = LLMFailure("Quota", status_code=429)
                            logger.warning("provider=byok:gemini model=%s category=Quota", m)
                            continue

                        elif resp.status_code in QUOTA_STATUS_CODES:
                            cooldown_until = time.time() + 60.0
                            _key_cooldowns[key] = cooldown_until
                            llm_metrics.record_key_cooldown(masked, "gemini", 60.0)
                            llm_metrics.record_request(
                                provider="gemini",
                                model=m,
                                tenant_id=tenant_id,
                                purpose=purpose,
                                status_code=resp.status_code,
                                error="Quota / Rate limit exhausted",
                                masked_key=masked,
                                tier=tier,
                            )
                            logger.warning("provider=gemini category=Quota duration_ms=%d", int(latency_ms))
                            last_err = LLMFailure("Quota", status_code=resp.status_code)
                            if resp.status_code == 429 and _is_truthy_env("GEMINI_SHARED_PROJECT_KEYS", False):
                                for sibling_key in gemini_keys:
                                    _key_cooldowns[sibling_key] = cooldown_until
                                provider_timed_out = True
                            break  # Break model loop to switch key (or fail over if shared-project)

                        elif resp.status_code in RETRYABLE_STATUS_CODES or resp.status_code == 404:
                            llm_metrics.record_request(
                                provider="gemini",
                                model=m,
                                tenant_id=tenant_id,
                                purpose=purpose,
                                status_code=resp.status_code,
                                error=f"Server status {resp.status_code}",
                                masked_key=masked,
                                tier=tier,
                            )
                            last_err = LLMFailure("ProviderError", retryable=resp.status_code >= 500, status_code=resp.status_code)
                            logger.warning("provider=gemini category=%s duration_ms=%d", last_err.category, int(latency_ms))
                            continue

                        else:
                            last_err = LLMFailure("ProviderError", status_code=resp.status_code)
                            break

                    except Exception as ex:
                        last_err = _classify_failure(ex)
                        logger.warning("provider=gemini category=%s duration_ms=%d", last_err.category, int((time.time() - start_time) * 1000))
                        if last_err.category == "Timeout" and byok:
                            # A slow model is not the key's fault: no cooldown, try the next model.
                            continue
                        if last_err.category == "Timeout":
                            _key_cooldowns[key] = time.time() + 60.0
                            llm_metrics.record_key_cooldown(masked, "gemini", 60.0)
                            provider_timed_out = True
                            break
                        if last_err.category == "InvalidResponse":
                            break
                        continue
        return None, last_err

    async def _generate_openai_compat(
        self,
        provider_name: str,
        prompt: str,
        model: Optional[str],
        temperature: float,
        api_key: Optional[str],
        user: Optional[Any],
        tenant_id: Optional[int],
        purpose: str,
        deadline: Optional[float],
        start_time: float,
        prompt_tokens_est: int,
        base_url_override: Optional[str] = None,
        metrics_provider: Optional[str] = None,
        follow_redirects: bool = True,
        usage_out: Optional[Dict[str, int]] = None,
    ) -> tuple[Optional[str], Optional[LLMFailure]]:
        last_err: Optional[LLMFailure] = None
        tier = _resolve_tier(purpose)
        keys, models = self._resolve_candidates(provider_name, model, api_key, user, tier)
        metric_prov = metrics_provider or provider_name

        if not keys:
            return None, None

        has_active = any(_key_cooldowns.get(k, 0) <= time.time() for k in keys)
        provider_timed_out = False
        async with httpx.AsyncClient(timeout=self.request_timeout, follow_redirects=follow_redirects) as client:
            for key in keys:
                if provider_timed_out:
                    break
                masked = _mask_key(key)
                now = time.time()
                if has_active and _key_cooldowns.get(key, 0) > now:
                    continue

                try:
                    url, headers = self._openai_provider_config(
                        provider_name, key, base_url_override=base_url_override
                    )
                except ValueError as cfg_err:
                    logger.warning("provider=%s config_error=%s", metric_prov, cfg_err)
                    return None, None
                if not url:
                    return None, None

                for m in models:
                    request_timeout = _remaining(deadline, self.request_timeout)
                    if provider_name == "azure":
                        try:
                            url, send_model = _build_azure_chat_url(
                                base_url_override or os.getenv("AZURE_OPENAI_ENDPOINT") or "",
                                m,
                                os.getenv("AZURE_OPENAI_API_VERSION") or "2024-10-21",
                            )
                            headers = {"api-key": key, "Content-Type": "application/json"}
                        except ValueError as cfg_err:
                            logger.warning("provider=%s config_error=%s", metric_prov, cfg_err)
                            return None, None
                        payload: Dict[str, Any] = {
                            "messages": [{"role": "user", "content": prompt}],
                            "temperature": temperature,
                        }
                        if send_model:
                            payload["model"] = m
                    else:
                        payload = {
                            "model": m,
                            "messages": [{"role": "user", "content": prompt}],
                            "temperature": temperature,
                        }
                    try:
                        resp = await client.post(url, json=payload, headers=headers, timeout=request_timeout)
                        latency_ms = (time.time() - start_time) * 1000

                        if resp.status_code == 200:
                            _key_cooldowns.pop(key, None)
                            text_out = _provider_text(resp, provider_name)
                            try:
                                resp_json = resp.json()
                                usage_obj = resp_json.get("usage") if isinstance(resp_json, dict) else None
                            except Exception:
                                usage_obj = None
                            real_prompt = int(usage_obj.get("prompt_tokens") or prompt_tokens_est) if isinstance(usage_obj, dict) else prompt_tokens_est
                            comp_tokens_est = int(usage_obj.get("completion_tokens") or max(1, len(text_out) // 4)) if isinstance(usage_obj, dict) else max(1, len(text_out) // 4)
                            if usage_out is not None:
                                usage_out["prompt_tokens"] = real_prompt
                                usage_out["completion_tokens"] = comp_tokens_est
                            llm_metrics.record_request(
                                provider=metric_prov,
                                model=m,
                                tenant_id=tenant_id,
                                purpose=purpose,
                                prompt_tokens=real_prompt,
                                completion_tokens=comp_tokens_est,
                                latency_ms=latency_ms,
                                status_code=200,
                                masked_key=masked,
                                tier=tier,
                            )
                            return text_out, None

                        elif resp.status_code in QUOTA_STATUS_CODES:
                            _key_cooldowns[key] = time.time() + 60.0
                            llm_metrics.record_key_cooldown(masked, metric_prov, 60.0)
                            llm_metrics.record_request(
                                provider=metric_prov,
                                model=m,
                                tenant_id=tenant_id,
                                purpose=purpose,
                                status_code=resp.status_code,
                                error=f"{metric_prov} Rate limit / quota exhausted",
                                masked_key=masked,
                                tier=tier,
                            )
                            logger.warning("provider=%s category=Quota duration_ms=%d", metric_prov, int(latency_ms))
                            last_err = LLMFailure("Quota", status_code=resp.status_code)
                            break

                        elif resp.status_code in RETRYABLE_STATUS_CODES or resp.status_code == 404:
                            llm_metrics.record_request(
                                provider=metric_prov,
                                model=m,
                                tenant_id=tenant_id,
                                purpose=purpose,
                                status_code=resp.status_code,
                                error=f"Server status {resp.status_code}",
                                masked_key=masked
                            )
                            last_err = LLMFailure("ProviderError", retryable=resp.status_code >= 500, status_code=resp.status_code)
                            logger.warning("provider=%s category=%s status=%d duration_ms=%d", metric_prov, last_err.category, resp.status_code, int(latency_ms))
                            continue

                        else:
                            llm_metrics.record_request(
                                provider=metric_prov,
                                model=m,
                                tenant_id=tenant_id,
                                purpose=purpose,
                                status_code=resp.status_code,
                                error=f"HTTP {resp.status_code}",
                                masked_key=masked
                            )
                            last_err = LLMFailure("ProviderError", status_code=resp.status_code)
                            break

                    except Exception as ex:
                        last_err = _classify_failure(ex)
                        logger.warning("provider=%s category=%s duration_ms=%d", metric_prov, last_err.category, int((time.time() - start_time) * 1000))
                        if last_err.category == "Timeout":
                            _key_cooldowns[key] = time.time() + 60.0
                            llm_metrics.record_key_cooldown(masked, metric_prov, 60.0)
                            provider_timed_out = True
                            break
                        if last_err.category == "InvalidResponse":
                            break
                        continue
        return None, last_err

    async def generate_with_byok_provider(
        self,
        *,
        provider: str,
        api_key: str,
        prompt: str,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        temperature: float = 0.2,
        tenant_id: Optional[int] = None,
        purpose: str = "general",
        deadline: Optional[float] = None,
    ) -> str:
        """Execute a single BYOK provider request (used for runtime BYOK and /test probe)."""
        start_time = time.time()
        self.last_provider = None
        if deadline is None:
            deadline = time.monotonic() + _configured_seconds("LLM_GENERATE_DEADLINE_SECONDS", 15.0)
        prompt_tokens_est = max(1, len(prompt) // 4)
        prov = (provider or "").strip().lower()
        if prov == "gemini":
            text_out, err = await self._generate_gemini(
                prompt, model, temperature, api_key, None,
                tenant_id, purpose, deadline, start_time, prompt_tokens_est,
                byok=True,
            )
        elif prov == "aws_bedrock":
            text_out = await _call_aws_bedrock(
                prompt=prompt,
                api_key=api_key,
                model=model or "anthropic.claude-3-5-sonnet-20241022-v2:0",
                base_url=base_url,
                temperature=temperature,
            )
            err = None
        elif prov == "vllm":
            text_out = await _call_vllm(
                prompt=prompt,
                api_key=api_key,
                model=model or "default",
                base_url=base_url or "",
                temperature=temperature,
            )
            err = None
        else:
            text_out, err = await self._generate_openai_compat(
                prov, prompt, model, temperature, api_key, None,
                tenant_id, purpose, deadline, start_time, prompt_tokens_est,
                base_url_override=base_url,
                metrics_provider=f"byok:{prov}",
                follow_redirects=(prov != "custom"),
            )
        if text_out is not None:
            self.last_provider = prov
            return text_out
        raise err or LLMFailure("ProviderError")

    async def generate(
        self,
        prompt: str,
        provider: str = "auto",
        model: Optional[str] = None,
        temperature: float = 0.2,
        api_key: Optional[str] = None,
        user: Optional[Any] = None,
        tenant_id: Optional[int] = None,
        purpose: str = "general",
        deadline: Optional[float] = None,
        strict_privacy: Optional[bool] = None,
    ) -> str:
        """
        Non-blocking async text generation with multi-key rotation, tenant BYOK priority,
        and configurable provider failover.
        """
        start_time = time.time()
        self.last_provider = None
        if deadline is None:
            deadline = time.monotonic() + _configured_seconds("LLM_GENERATE_DEADLINE_SECONDS", 15.0)
        prompt_tokens_est = max(1, len(prompt) // 4)
        last_err: Optional[LLMFailure] = None

        prov = (provider or "auto").strip().lower()

        tenant_id, scope_user_id, tenant_cfg, chain = await _resolve_ai_credentials(tenant_id, user, api_key)
        request_id = uuid.uuid4().hex

        for byok, key_source in chain.keys:
            if prov not in ("", "auto") and byok.provider != prov:
                continue
            attempt_started = time.time()
            byok_usage: Dict[str, int] = {}
            if byok.provider == "gemini":
                text_out, err = await self._generate_gemini(
                    prompt, model or byok.model, temperature, byok.api_key, user,
                    tenant_id, purpose, deadline, start_time, prompt_tokens_est,
                    byok=True,
                    usage_out=byok_usage,
                )
            elif byok.provider in ("aws_bedrock", "vllm"):
                try:
                    if byok.provider == "aws_bedrock":
                        text_out = await _call_aws_bedrock(
                            prompt=prompt,
                            api_key=byok.api_key,
                            model=model or byok.model or "anthropic.claude-3-5-sonnet-20241022-v2:0",
                            base_url=byok.base_url,
                            temperature=temperature,
                        )
                    else:
                        text_out = await _call_vllm(
                            prompt=prompt,
                            api_key=byok.api_key,
                            model=model or byok.model or "default",
                            base_url=byok.base_url or "",
                            temperature=temperature,
                        )
                    err = None
                except Exception as exc:
                    text_out = None
                    err = _classify_failure(exc)
            else:
                text_out, err = await self._generate_openai_compat(
                    byok.provider, prompt, model or byok.model, temperature, byok.api_key, user,
                    tenant_id, purpose, deadline, start_time, prompt_tokens_est,
                    base_url_override=byok.base_url,
                    metrics_provider=f"byok:{byok.provider}",
                    follow_redirects=(byok.provider != "custom"),
                    usage_out=byok_usage,
                )
            await _record_ai_usage(
                tenant_id=tenant_id, user_id=scope_user_id, key_source=key_source,
                provider=byok.provider, credential_id=byok.id, request_id=request_id,
                purpose=purpose, model=model or byok.model, started=attempt_started,
                prompt_tokens=byok_usage.get("prompt_tokens", prompt_tokens_est),
                text_out=text_out,
                err=err,
                output_tokens=byok_usage.get("completion_tokens"),
            )
            if text_out is not None:
                self.last_provider = byok.provider
                return text_out
            if err is not None:
                last_err = err
        if not chain.system_allowed:
            raise last_err or LLMFailure("ProviderError")

        effective_strict_privacy = _is_strict_privacy_enabled(
            strict_privacy,
            tenant_cfg.strict_privacy_mode if tenant_cfg else None,
        )
        provider_order = _resolve_provider_order(
            prov, purpose=purpose, strict_privacy=effective_strict_privacy
        )

        for current_provider in provider_order:
            effective_key = api_key if prov in (current_provider, "auto") else None
            sys_usage: Dict[str, int] = {}
            if current_provider == "gemini":
                text_out, err = await self._generate_gemini(
                    prompt, model, temperature, effective_key, user,
                    tenant_id, purpose, deadline, start_time, prompt_tokens_est,
                    usage_out=sys_usage,
                )
            else:
                text_out, err = await self._generate_openai_compat(
                    current_provider, prompt, model, temperature, effective_key, user,
                    tenant_id, purpose, deadline, start_time, prompt_tokens_est,
                    usage_out=sys_usage,
                )
            if text_out is not None:
                if tenant_id is not None and api_key is None:
                    await _record_ai_usage(
                        tenant_id=tenant_id, user_id=scope_user_id, key_source="system",
                        provider=current_provider, credential_id=None, request_id=request_id,
                        purpose=purpose, model=model, started=start_time,
                        prompt_tokens=sys_usage.get("prompt_tokens", prompt_tokens_est),
                        text_out=text_out,
                        err=None,
                        output_tokens=sys_usage.get("completion_tokens"),
                    )
                self.last_provider = current_provider
                return text_out
            if err is not None:
                last_err = err

        # ── Ollama Local Fallback (if running) ────────────────────────────────
        try:
            ollama_out = generate_with_ollama(
                prompt, model or os.getenv("OLLAMA_MODEL", "llama3"), temperature,
                timeout=_remaining(deadline, self.request_timeout),
            )
            self.last_provider = "ollama"
            return ollama_out
        except Exception as ex:
            if last_err is None:
                last_err = _classify_failure(ex)

        logger.warning("provider=auto category=%s duration_ms=%d", (last_err or LLMFailure("ProviderError")).category, int((time.time() - start_time) * 1000))
        raise last_err or LLMFailure("ProviderError")

    async def generate_stream(
        self,
        prompt: str,
        provider: str = "auto",
        model: Optional[str] = None,
        temperature: float = 0.2,
        api_key: Optional[str] = None,
        user: Optional[Any] = None,
        tenant_id: Optional[int] = None,
        purpose: str = "chat",
        strict_privacy: Optional[bool] = None,
    ) -> AsyncGenerator[str, None]:
        """
        True token-level Server-Sent Events (SSE) streaming generator.
        Consumes provider HTTP streaming lines and yields text token chunks in real-time.
        """
        start_time = time.time()
        ttft_recorded = False
        prompt_tokens_est = max(1, len(prompt) // 4)
        total_text_yielded = []
        last_err: Optional[Exception] = None
        # Bound the complete provider failover chain. Without an overall
        # deadline, several keys multiplied by several models can leave the
        # browser spinner running long after the deterministic fallback is
        # already available to the caller.
        stream_deadline = time.monotonic() + _configured_seconds(
            "LLM_STREAM_TOTAL_TIMEOUT_SECONDS", 35.0
        )

        prov = (provider or "auto").strip().lower()
        tier = _resolve_tier(purpose)

        tenant_id, scope_user_id, tenant_cfg, chain = await _resolve_ai_credentials(tenant_id, user, api_key)

        effective_strict_privacy = _is_strict_privacy_enabled(
            strict_privacy,
            tenant_cfg.strict_privacy_mode if tenant_cfg else None,
        )

        # AI Credentials chain first (personal, then organization keys), then the system pool
        stream_candidates: List[tuple[str, Optional[str], Optional[str], Optional[str], bool]] = []
        stream_key_meta: Dict[int, tuple[int, str]] = {}
        for byok, key_source in chain.keys:
            if prov not in ("", "auto") and byok.provider != prov:
                continue
            stream_key_meta[len(stream_candidates)] = (byok.id, key_source)
            stream_candidates.append(
                (byok.provider, byok.api_key, byok.model or model, byok.base_url, True)
            )

        if chain.system_allowed:
            for sys_prov in _resolve_provider_order(
                prov, purpose=purpose, strict_privacy=effective_strict_privacy
            ):
                eff = api_key if prov in (sys_prov, "auto") else None
                stream_candidates.append((sys_prov, eff, model, None, False))

        for cand_index, (current_provider, effective_key, active_model, base_url_override, is_byok) in enumerate(stream_candidates):
            if time.monotonic() >= stream_deadline:
                break
            metric_prov = f"byok:{current_provider}" if is_byok else current_provider

            if current_provider in ("aws_bedrock", "vllm"):
                try:
                    if current_provider == "aws_bedrock":
                        single_text = await _call_aws_bedrock(
                            prompt=prompt,
                            api_key=effective_key or "",
                            model=active_model or "anthropic.claude-3-5-sonnet-20241022-v2:0",
                            base_url=base_url_override,
                            temperature=temperature,
                        )
                    else:
                        single_text = await _call_vllm(
                            prompt=prompt,
                            api_key=effective_key or "",
                            model=active_model or "default",
                            base_url=base_url_override or "",
                            temperature=temperature,
                        )
                    if single_text:
                        self.last_provider = current_provider
                        yield single_text
                        return
                except Exception as exc:
                    logger.warning("[LLM Stream] %s attempt failed: %s", current_provider, exc)
                    continue
                continue

            if current_provider == "gemini":
                gemini_keys, gemini_models = self._resolve_candidates("gemini", active_model, effective_key, user, tier)
                gemini_deadline = stream_deadline
                if is_byok:
                    # Customer key: fast models first, next model on slow/unavailable, bounded budget.
                    gemini_models = _byok_gemini_models(active_model)
                    gemini_deadline = min(stream_deadline, time.monotonic() + _byok_model_budget())
                has_active_gemini = any(_key_cooldowns.get(k, 0) <= time.time() for k in gemini_keys)
                provider_timed_out = False
                async with httpx.AsyncClient(timeout=self.request_timeout) as client:
                    for key in gemini_keys:
                        if provider_timed_out or time.monotonic() >= stream_deadline:
                            break
                        masked = _mask_key(key)
                        now = time.time()
                        if has_active_gemini and _key_cooldowns.get(key, 0) > now:
                            continue

                        for m in gemini_models:
                            remaining = gemini_deadline - time.monotonic()
                            if remaining <= (1.0 if is_byok else 0):
                                break
                            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:streamGenerateContent?alt=sse&key={key}"
                            payload = {
                                "contents": [{"parts": [{"text": prompt}]}],
                                "generationConfig": {"temperature": temperature},
                            }
                            try:
                                async with client.stream(
                                    "POST", url, json=payload,
                                    timeout=min(self.request_timeout, max(1.0, remaining))
                                ) as resp:
                                    if resp.status_code == 200:
                                        _key_cooldowns.pop(key, None)
                                        async for line in resp.aiter_lines():
                                            if not line or not line.startswith("data:"):
                                                continue
                                            raw_json = line[len("data:"):].strip()
                                            if not raw_json or raw_json == "[DONE]":
                                                continue

                                            try:
                                                chunk_data = json.loads(raw_json)
                                                cands = chunk_data.get("candidates", [])
                                                if cands and "content" in cands[0]:
                                                    parts = cands[0]["content"].get("parts", [])
                                                    if parts and "text" in parts[0]:
                                                        token = parts[0]["text"]
                                                        if token:
                                                            if not ttft_recorded:
                                                                ttft_ms = (time.time() - start_time) * 1000
                                                                llm_metrics.record_request(
                                                                    provider="gemini",
                                                                    model=m,
                                                                    tenant_id=tenant_id,
                                                                    purpose=purpose,
                                                                    prompt_tokens=prompt_tokens_est,
                                                                    latency_ms=ttft_ms,
                                                                    ttft_ms=ttft_ms,
                                                                    masked_key=masked
                                                                )
                                                                ttft_recorded = True
                                                            total_text_yielded.append(token)
                                                            yield token
                                            except json.JSONDecodeError:
                                                continue

                                        # Stream completed successfully
                                        total_latency = (time.time() - start_time) * 1000
                                        full_text = "".join(total_text_yielded)
                                        llm_metrics.record_request(
                                            provider="gemini",
                                            model=m,
                                            tenant_id=tenant_id,
                                            purpose=purpose,
                                            prompt_tokens=prompt_tokens_est,
                                            completion_tokens=max(1, len(full_text) // 4),
                                            latency_ms=total_latency,
                                            status_code=200,
                                            masked_key=masked
                                        )
                                        await _record_stream_usage(
                                            stream_key_meta, cand_index, current_provider, tenant_id, scope_user_id,
                                            purpose, active_model, start_time, prompt_tokens_est, "".join(total_text_yielded), None,
                                        )
                                        return

                                    elif is_byok and resp.status_code == 429 and not total_text_yielded:
                                        # Gemini quotas are per model: try the next model on the same key.
                                        logger.warning("provider=byok:gemini model=%s category=Quota", m)
                                        last_err = RuntimeError(f"Gemini stream returned {resp.status_code}")
                                        continue

                                    elif resp.status_code in QUOTA_STATUS_CODES:
                                        cooldown_until = time.time() + 60.0
                                        _key_cooldowns[key] = cooldown_until
                                        llm_metrics.record_key_cooldown(masked, "gemini", 60.0)
                                        llm_metrics.record_request(
                                            provider="gemini",
                                            model=m,
                                            tenant_id=tenant_id,
                                            purpose=purpose,
                                            status_code=resp.status_code,
                                            error="Quota / Rate limit exhausted",
                                            masked_key=masked,
                                        )
                                        logger.warning("provider=gemini category=Quota duration_ms=%d", int((time.time() - start_time) * 1000))
                                        last_err = RuntimeError(f"Gemini key {masked} throttled ({resp.status_code})")
                                        if resp.status_code == 429 and _is_truthy_env("GEMINI_SHARED_PROJECT_KEYS", False):
                                            for sibling_key in gemini_keys:
                                                _key_cooldowns[sibling_key] = cooldown_until
                                            provider_timed_out = True
                                        break

                                    else:
                                        llm_metrics.record_request(
                                            provider="gemini",
                                            model=m,
                                            tenant_id=tenant_id,
                                            purpose=purpose,
                                            status_code=resp.status_code,
                                            error=f"Server status {resp.status_code}",
                                            masked_key=masked,
                                        )
                                        logger.warning(
                                            "provider=gemini stream_status=%d model=%s key=%s",
                                            resp.status_code, m, masked
                                        )
                                        last_err = RuntimeError(f"Gemini stream returned {resp.status_code}")
                                        continue

                            except Exception as ex:
                                last_err = ex
                                failure = _classify_failure(ex)
                                logger.warning("provider=gemini category=%s duration_ms=%d", failure.category, int((time.time() - start_time) * 1000))
                                if failure.category == "Timeout" and is_byok and not total_text_yielded:
                                    # A slow model is not the key's fault: no cooldown, try the next
                                    # model. Only before any token was sent, so text is never repeated.
                                    continue
                                if failure.category == "Timeout":
                                    _key_cooldowns[key] = time.time() + 60.0
                                    llm_metrics.record_key_cooldown(masked, "gemini", 60.0)
                                    provider_timed_out = True
                                    break
                                if failure.category == "InvalidResponse":
                                    break
                                continue

            else:
                compat_keys, compat_models = self._resolve_candidates(
                    current_provider, active_model, effective_key, user, tier
                )

                if compat_keys:
                    has_active = any(_key_cooldowns.get(k, 0) <= time.time() for k in compat_keys)
                    provider_timed_out = False
                    async with httpx.AsyncClient(
                        timeout=self.request_timeout,
                        follow_redirects=(current_provider != "custom"),
                    ) as client:
                        for key in compat_keys:
                            if provider_timed_out or time.monotonic() >= stream_deadline:
                                break
                            masked = _mask_key(key)
                            now = time.time()
                            if has_active and _key_cooldowns.get(key, 0) > now:
                                continue

                            try:
                                url, headers = self._openai_provider_config(
                                    current_provider, key, base_url_override=base_url_override
                                )
                            except ValueError as cfg_err:
                                logger.warning("provider=%s config_error=%s", metric_prov, cfg_err)
                                break
                            if not url:
                                break
                            for m in compat_models:
                                remaining = stream_deadline - time.monotonic()
                                if remaining <= 0:
                                    break
                                if current_provider == "azure":
                                    try:
                                        url, send_model = _build_azure_chat_url(
                                            base_url_override or os.getenv("AZURE_OPENAI_ENDPOINT") or "",
                                            m,
                                            os.getenv("AZURE_OPENAI_API_VERSION") or "2024-10-21",
                                        )
                                        headers = {"api-key": key, "Content-Type": "application/json"}
                                    except ValueError as cfg_err:
                                        logger.warning("provider=%s config_error=%s", metric_prov, cfg_err)
                                        break
                                    payload = {
                                        "messages": [{"role": "user", "content": prompt}],
                                        "temperature": temperature,
                                        "stream": True,
                                        "stream_options": {"include_usage": True},
                                    }
                                    if send_model:
                                        payload["model"] = m
                                else:
                                    payload = {
                                        "model": m,
                                        "messages": [{"role": "user", "content": prompt}],
                                        "temperature": temperature,
                                        "stream": True,
                                        "stream_options": {"include_usage": True},
                                    }
                                try:
                                    stream_usage: Dict[str, int] = {}
                                    async with client.stream(
                                        "POST", url, json=payload, headers=headers,
                                        timeout=min(self.request_timeout, max(1.0, remaining))
                                    ) as resp:
                                        if resp.status_code == 200:
                                            _key_cooldowns.pop(key, None)
                                            async for line in resp.aiter_lines():
                                                if not line or not line.startswith("data:"):
                                                    continue
                                                raw_json = line[len("data:"):].strip()
                                                if not raw_json or raw_json == "[DONE]":
                                                    continue

                                                try:
                                                    chunk_data = json.loads(raw_json)
                                                    usage_chunk = chunk_data.get("usage")
                                                    if isinstance(usage_chunk, dict):
                                                        if usage_chunk.get("prompt_tokens") is not None:
                                                            stream_usage["prompt_tokens"] = int(usage_chunk["prompt_tokens"])
                                                        if usage_chunk.get("completion_tokens") is not None:
                                                            stream_usage["completion_tokens"] = int(usage_chunk["completion_tokens"])
                                                    choices = chunk_data.get("choices", [])
                                                    if choices and "delta" in choices[0]:
                                                        token = choices[0]["delta"].get("content", "")
                                                        if token:
                                                            if not ttft_recorded:
                                                                ttft_ms = (time.time() - start_time) * 1000
                                                                llm_metrics.record_request(
                                                                    provider=current_provider,
                                                                    model=m,
                                                                    tenant_id=tenant_id,
                                                                    purpose=purpose,
                                                                    prompt_tokens=prompt_tokens_est,
                                                                    latency_ms=ttft_ms,
                                                                    ttft_ms=ttft_ms,
                                                                    masked_key=masked
                                                                )
                                                                ttft_recorded = True
                                                            total_text_yielded.append(token)
                                                            yield token
                                                except json.JSONDecodeError:
                                                    continue

                                            # Stream completed successfully
                                            total_latency = (time.time() - start_time) * 1000
                                            full_text = "".join(total_text_yielded)
                                            real_stream_prompt = stream_usage.get("prompt_tokens", prompt_tokens_est)
                                            real_stream_comp = stream_usage.get("completion_tokens", max(1, len(full_text) // 4))
                                            llm_metrics.record_request(
                                                provider=current_provider,
                                                model=m,
                                                tenant_id=tenant_id,
                                                purpose=purpose,
                                                prompt_tokens=real_stream_prompt,
                                                completion_tokens=real_stream_comp,
                                                latency_ms=total_latency,
                                                status_code=200,
                                                masked_key=masked
                                            )
                                            await _record_stream_usage(
                                                stream_key_meta, cand_index, current_provider, tenant_id, scope_user_id,
                                                purpose, active_model, start_time, real_stream_prompt, full_text, None,
                                                output_tokens=stream_usage.get("completion_tokens"),
                                            )
                                            return

                                        elif resp.status_code in QUOTA_STATUS_CODES:
                                            _key_cooldowns[key] = time.time() + 60.0
                                            llm_metrics.record_key_cooldown(masked, current_provider, 60.0)
                                            llm_metrics.record_request(
                                                provider=current_provider,
                                                model=m,
                                                tenant_id=tenant_id,
                                                purpose=purpose,
                                                status_code=resp.status_code,
                                                error=f"{current_provider} Rate limit / quota exhausted",
                                                masked_key=masked,
                                            )
                                            logger.warning("provider=%s category=Quota duration_ms=%d", current_provider, int((time.time() - start_time) * 1000))
                                            last_err = RuntimeError(f"{current_provider} key {masked} throttled ({resp.status_code})")
                                            break

                                        else:
                                            llm_metrics.record_request(
                                                provider=current_provider,
                                                model=m,
                                                tenant_id=tenant_id,
                                                purpose=purpose,
                                                status_code=resp.status_code,
                                                error=f"Server status {resp.status_code}",
                                                masked_key=masked,
                                            )
                                            logger.warning(
                                                "provider=%s stream_status=%d model=%s key=%s",
                                                current_provider, resp.status_code, m, masked
                                            )
                                            last_err = RuntimeError(f"{current_provider} stream returned {resp.status_code}")
                                            continue

                                except Exception as ex:
                                    last_err = ex
                                    failure = _classify_failure(ex)
                                    logger.warning("provider=%s category=%s duration_ms=%d", current_provider, failure.category, int((time.time() - start_time) * 1000))
                                    if failure.category == "Timeout":
                                        _key_cooldowns[key] = time.time() + 60.0
                                        llm_metrics.record_key_cooldown(masked, current_provider, 60.0)
                                        provider_timed_out = True
                                        break
                                    if failure.category == "InvalidResponse":
                                        break
                                    continue
            if is_byok:
                await _record_stream_usage(
                    stream_key_meta, cand_index, current_provider, tenant_id, scope_user_id,
                    purpose, active_model, start_time, prompt_tokens_est, "", last_err,
                )

        failure = _classify_failure(last_err) if last_err else LLMFailure("ProviderError")
        logger.error("provider=auto category=%s duration_ms=%d", failure.category, int((time.time() - start_time) * 1000))
        raise failure

    def generate_sync(
        self,
        prompt: str,
        provider: str = "auto",
        model: Optional[str] = None,
        temperature: float = 0.2,
        api_key: Optional[str] = None,
        user: Optional[Any] = None,
        tenant_id: Optional[int] = None,
        purpose: str = "general",
        deadline: Optional[float] = None,
        strict_privacy: Optional[bool] = None,
    ) -> str:
        """
        Synchronous bridge for existing synchronous services.
        Uses a separate background thread event loop if a loop is already running.
        """
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop and loop.is_running():
            import concurrent.futures
            pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            try:
                # Carry the request's LLM scope (organization/member) into the helper thread.
                ctx = contextvars.copy_context()
                future = pool.submit(
                    ctx.run,
                    asyncio.run,
                    self.generate(
                        prompt=prompt,
                        provider=provider,
                        model=model,
                        temperature=temperature,
                        api_key=api_key,
                        user=user,
                        tenant_id=tenant_id,
                        purpose=purpose,
                        deadline=deadline,
                        strict_privacy=strict_privacy,
                    )
                )
                return future.result(timeout=_remaining(deadline, self.request_timeout))
            finally:
                pool.shutdown(wait=False, cancel_futures=True)
        else:
            return asyncio.run(
                self.generate(
                    prompt=prompt,
                    provider=provider,
                    model=model,
                    temperature=temperature,
                    api_key=api_key,
                    user=user,
                    tenant_id=tenant_id,
                    purpose=purpose,
                    deadline=deadline,
                    strict_privacy=strict_privacy,
                )
            )


# Singleton LLMGateway instance
llm_gateway = LLMGateway()


# ── Backward Compatibility Bridge Exports ────────────────────────────────────

def generate_with_gemini(
    prompt: str,
    model: Optional[str] = None,
    temperature: float = 0.2,
    api_key: Optional[str] = None,
    user: Optional[Any] = None,
) -> str:
    """Synchronous Gemini generation bridge through LLMGateway."""
    return llm_gateway.generate_sync(
        prompt=prompt,
        provider="gemini",
        model=model,
        temperature=temperature,
        api_key=api_key,
        user=user
    )


def generate_with_groq(
    prompt: str,
    model: Optional[str] = None,
    temperature: float = 0.2,
    api_key: Optional[str] = None,
    user: Optional[Any] = None,
) -> str:
    """Synchronous Groq generation bridge through LLMGateway."""
    return llm_gateway.generate_sync(
        prompt=prompt,
        provider="groq",
        model=model,
        temperature=temperature,
        api_key=api_key,
        user=user
    )


def generate_with_ollama(
    prompt: str,
    model: str = "llama3",
    temperature: float = 0.2,
    timeout: float = 60.0,
) -> str:
    """Local Ollama endpoint fallback (strictly gated behind OLLAMA_ENABLED=true)."""
    if not _is_truthy_env("OLLAMA_ENABLED", False):
        raise LLMFailure("ProviderError")
    ollama_host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    url = f"{ollama_host}/api/generate"
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": temperature},
    }
    response = httpx.post(url, json=payload, timeout=timeout)
    response.raise_for_status()
    return response.json().get("response", "")


def generate_multimodal_with_gemini(
    prompt: str,
    image_b64_list: Optional[List[str]] = None,
    model: Optional[str] = None,
    temperature: float = 0.2,
    api_key: Optional[str] = None,
    user: Optional[Any] = None,
    deadline: Optional[float] = None,
) -> str:
    """Send text + Base64 PNG images to Gemini with multi-key failover."""
    active_model = model or os.getenv("GEMINI_MODEL", "gemini-flash-latest")
    keys = []
    if api_key:
        keys.extend(_extract_keys(api_key))
    if user and getattr(user, "gemini_api_key", None):
        keys.extend(_extract_keys(user.gemini_api_key))
    keys.extend(_get_all_gemini_keys())
    keys = list(dict.fromkeys(k for k in keys if k))

    if not keys:
        raise RuntimeError("No Gemini API keys available for multimodal generation")

    ordered_keys = _get_active_ordered_keys(keys, "gemini")

    parts = [{"text": prompt}]
    for b64 in (image_b64_list or []):
        parts.append({
            "inline_data": {
                "mime_type": "image/png",
                "data": b64,
            }
        })

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {"temperature": temperature},
    }

    last_err = None
    for key in ordered_keys:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{active_model}:generateContent?key={key}"
        )
        try:
            resp = httpx.post(url, json=payload, timeout=_remaining(deadline, 120.0))
            if resp.status_code == 200:
                _key_cooldowns.pop(key, None)
                data = resp.json()
                candidates = data.get("candidates", [])
                if candidates and "content" in candidates[0]:
                    p = candidates[0]["content"].get("parts", [])
                    if p:
                        return p[0].get("text", "")
                return ""
            elif resp.status_code in {429, 403}:
                _key_cooldowns[key] = time.time() + 60.0
                last_err = RuntimeError(f"Gemini multimodal rate-limited ({resp.status_code})")
                continue
            elif resp.status_code in RETRYABLE_STATUS_CODES:
                last_err = RuntimeError(f"Gemini multimodal {resp.status_code}")
                continue
            else:
                resp.raise_for_status()
        except Exception as e:
            last_err = e
            failure = _classify_failure(e)
            if failure.category == "timeout" or isinstance(e, httpx.TimeoutException):
                _key_cooldowns[key] = time.time() + 60.0
            logger.warning("provider=gemini category=%s duration_ms=0", failure.category)
            continue

    raise last_err or RuntimeError("All Gemini keys failed for multimodal")


def has_any_vision_key(gemini_api_key: Optional[str] = None) -> bool:
    """Return True if any Azure, Gemini, Groq, or OpenRouter API key is configured for vision."""
    has_azure = bool(
        (os.getenv("AZURE_OPENAI_ENDPOINT") or "").strip()
        and _get_keys_for_prefixes(("AZURE_OPENAI_API_KEY",))
    )
    return bool(
        has_azure
        or _extract_keys(gemini_api_key)
        or _get_all_gemini_keys()
        or _get_all_groq_keys()
        or _get_all_openrouter_keys()
    )


def _generate_multimodal_openai_compat(
    provider_name: str,
    prompt: str,
    image_b64_list: List[str],
    *,
    user: Optional[Any] = None,
    deadline: Optional[float] = None,
    req_timeout: float = 15.0,
) -> str:
    """Send multimodal text + Base64 PNG images to Azure, Groq, or OpenRouter with multi-key failover."""
    keys: List[str] = []
    if provider_name == "azure":
        keys.extend(_get_keys_for_prefixes(("AZURE_OPENAI_API_KEY",)))
        vision_model = (
            os.getenv("AZURE_OPENAI_VISION_DEPLOYMENT")
            or os.getenv("AZURE_OPENAI_DEPLOYMENT")
            or "gpt-4o"
        )
    elif provider_name == "openrouter":
        if user and getattr(user, "openrouter_api_key", None):
            keys.extend(_extract_keys(user.openrouter_api_key))
        keys.extend(_get_all_openrouter_keys())
        vision_model = os.getenv("OPENROUTER_VISION_MODEL") or "google/gemini-2.0-flash-exp:free"
    else:
        if user and getattr(user, "groq_api_key", None):
            keys.extend(_extract_keys(user.groq_api_key))
        keys.extend(_get_all_groq_keys())
        vision_model = os.getenv("GROQ_VISION_MODEL") or "meta-llama/llama-4-scout-17b-16e-instruct"

    keys = list(dict.fromkeys(k for k in keys if k))
    if not keys:
        raise RuntimeError(f"No {provider_name} API keys available for multimodal vision")

    ordered_keys = _get_active_ordered_keys(keys, provider_name)
    content_parts: List[Dict[str, Any]] = [{"type": "text", "text": prompt}]
    for b64 in (image_b64_list or []):
        content_parts.append({
            "type": "image_url",
            "image_url": {"url": f"data:image/png;base64,{b64}"},
        })

    payload = {
        "model": vision_model,
        "messages": [{"role": "user", "content": content_parts}],
        "temperature": 0.2,
    }

    last_err: Optional[Exception] = None
    for key in ordered_keys:
        url, headers = _openai_provider_config(provider_name, key, model=vision_model)
        try:
            resp = httpx.post(
                url,
                json=payload,
                headers=headers,
                timeout=_remaining(deadline, req_timeout),
            )
            if resp.status_code == 200:
                _key_cooldowns.pop(key, None)
                return _provider_text(resp, provider_name)
            elif resp.status_code in {429, 403}:
                _key_cooldowns[key] = time.time() + 60.0
                last_err = RuntimeError(f"{provider_name} vision rate-limited ({resp.status_code})")
                continue
            elif resp.status_code in RETRYABLE_STATUS_CODES:
                last_err = RuntimeError(f"{provider_name} vision {resp.status_code}")
                continue
            else:
                if hasattr(resp, "raise_for_status"):
                    resp.raise_for_status()
                raise RuntimeError(f"{provider_name} vision HTTP {resp.status_code}")
        except Exception as exc:
            last_err = exc
            failure = _classify_failure(exc)
            if failure.category == "timeout" or isinstance(exc, httpx.TimeoutException):
                _key_cooldowns[key] = time.time() + 60.0
            logger.warning(
                "provider=%s category=%s duration_ms=0",
                provider_name,
                failure.category,
            )
            continue

    raise last_err or RuntimeError(f"All {provider_name} keys failed for multimodal vision")


# ---------------------------------------------------------------------------
# SI-6.2-A-T02: Pure-Python AWS SigV4 Bedrock Converse & Authenticated vLLM
# ---------------------------------------------------------------------------

def _sigv4_hmac(key: bytes, msg: str) -> bytes:
    import hmac as _hmac
    return _hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def build_sigv4_headers(
    *,
    method: str,
    url: str,
    body: bytes,
    access_key_id: str,
    secret_access_key: str,
    region: str = "us-east-1",
    service: str = "bedrock",
    session_token: Optional[str] = None,
    amz_date: Optional[str] = None,
) -> Dict[str, str]:
    """Compute AWS Signature Version 4 headers using Python stdlib only (no boto3)."""
    from datetime import datetime as _dt, timezone as _tz
    from urllib.parse import quote as _quote, urlsplit as _urlsplit

    now_dt = _dt.now(_tz.utc)
    if not amz_date:
        amz_date = now_dt.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = amz_date[:8]

    parsed = _urlsplit(url)
    host = parsed.netloc
    raw_path = parsed.path or "/"
    canonical_uri = "/".join(_quote(seg, safe="-_.~") for seg in raw_path.split("/"))
    if not canonical_uri.startswith("/"):
        canonical_uri = "/" + canonical_uri
    canonical_querystring = parsed.query or ""
    payload_hash = hashlib.sha256(body).hexdigest()

    headers_map: Dict[str, str] = {
        "content-type": "application/json",
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if session_token:
        headers_map["x-amz-security-token"] = session_token

    signed_header_keys = sorted(headers_map.keys())
    canonical_headers = "".join(f"{k}:{headers_map[k]}\n" for k in signed_header_keys)
    signed_headers = ";".join(signed_header_keys)

    canonical_request = "\n".join(
        [
            method.upper(),
            canonical_uri,
            canonical_querystring,
            canonical_headers,
            signed_headers,
            payload_hash,
        ]
    )
    credential_scope = f"{date_stamp}/{region}/{service}/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )

    k_date = _sigv4_hmac(f"AWS4{secret_access_key}".encode("utf-8"), date_stamp)
    k_region = _sigv4_hmac(k_date, region)
    k_service = _sigv4_hmac(k_region, service)
    k_signing = _sigv4_hmac(k_service, "aws4_request")
    signature = __import__("hmac").new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    authorization = (
        f"AWS4-HMAC-SHA256 Credential={access_key_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    out = {
        "Content-Type": "application/json",
        "Host": host,
        "X-Amz-Date": amz_date,
        "X-Amz-Content-Sha256": payload_hash,
        "Authorization": authorization,
    }
    if session_token:
        out["X-Amz-Security-Token"] = session_token
    return out


async def _call_aws_bedrock(
    *,
    prompt: str,
    api_key: str,
    model: str,
    base_url: Optional[str] = None,
    temperature: float = 0.2,
    timeout_seconds: float = 30.0,
) -> str:
    """Invoke AWS Bedrock Converse API using stdlib SigV4 signing over httpx."""
    import re as _re
    from services.byok_service import _parse_bedrock_credentials, _resolve_bedrock_endpoint

    ak, sk, st = _parse_bedrock_credentials(api_key)
    raw_region = (base_url or "us-east-1").strip()
    if _re.match(r"^[a-z]{2}(-[a-z]+)+-\d$", raw_region):
        region = raw_region
    else:
        m = _re.search(r"bedrock-runtime\.([a-z]{2}(?:-[a-z]+)+-\d)\.", raw_region)
        region = m.group(1) if m else "us-east-1"
    endpoint = _resolve_bedrock_endpoint(base_url).rstrip("/")
    url = f"{endpoint}/model/{model}/converse"
    payload = {
        "messages": [{"role": "user", "content": [{"text": prompt}]}],
        "inferenceConfig": {"temperature": float(temperature)},
    }
    body = json.dumps(payload).encode("utf-8")
    headers = build_sigv4_headers(
        method="POST",
        url=url,
        body=body,
        access_key_id=ak,
        secret_access_key=sk,
        region=region,
        service="bedrock",
        session_token=st,
    )
    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        resp = await client.post(url, content=body, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    content = (((data.get("output") or {}).get("message") or {}).get("content")) or []
    texts = [str(part.get("text") or "") for part in content if isinstance(part, dict)]
    return "".join(texts).strip()


async def _call_vllm(
    *,
    prompt: str,
    api_key: str,
    model: str,
    base_url: str,
    temperature: float = 0.2,
    timeout_seconds: float = 30.0,
) -> str:
    """Invoke an authenticated self-hosted vLLM OpenAI-compatible endpoint over httpx."""
    from services.tenant_llm_config_service import validate_byok_base_url

    validated = validate_byok_base_url(base_url).rstrip("/")
    url = f"{validated}/chat/completions"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": float(temperature),
        "stream": False,
    }
    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        resp = await client.post(
            url,
            json=payload,
            headers={"Authorization": f"Bearer {api_key.strip()}"},
        )
        resp.raise_for_status()
        data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        return ""
    msg = choices[0].get("message") or {}
    return str(msg.get("content") or "").strip()


def generate_multimodal_vision(
    prompt: str,
    image_b64_list: List[str],
    *,
    api_key: Optional[str] = None,
    user: Optional[Any] = None,
    timeout: Optional[float] = None,
    provider_order: Optional[List[str]] = None,
    strict_privacy: Optional[bool] = None,
) -> str:
    """
    Generate multimodal vision output with multi-provider failover (gemini -> groq -> openrouter).
    Delegates Gemini execution to generate_multimodal_with_gemini to preserve monkeypatch contracts.
    """
    effective_strict = _is_strict_privacy_enabled(strict_privacy)
    order = _resolve_vision_provider_order(provider_order, strict_privacy=effective_strict)
    if not order:
        raise RuntimeError("No valid vision providers configured")

    req_timeout = (
        float(timeout)
        if timeout is not None
        else _configured_seconds("VISION_REQUEST_TIMEOUT", 15.0)
    )
    total_deadline = time.monotonic() + (req_timeout * len(order))
    last_err: Optional[Exception] = None

    for prov in order:
        remaining_total = total_deadline - time.monotonic()
        if remaining_total <= 0:
            last_err = LLMFailure("Timeout", retryable=True)
            break
        provider_deadline = time.monotonic() + min(req_timeout, remaining_total)
        started = time.monotonic()
        try:
            if prov == "gemini":
                out = generate_multimodal_with_gemini(
                    prompt,
                    image_b64_list=image_b64_list,
                    model=os.getenv("GEMINI_VISION_MODEL") or os.getenv("GEMINI_MODEL"),
                    api_key=api_key,
                    user=user,
                    deadline=provider_deadline,
                )
            elif prov in {"azure", "groq", "openrouter"}:
                out = _generate_multimodal_openai_compat(
                    prov,
                    prompt,
                    image_b64_list,
                    user=user,
                    deadline=provider_deadline,
                    req_timeout=req_timeout,
                )
            else:
                continue

            if isinstance(out, str) and out.strip():
                return out
            last_err = LLMFailure("InvalidResponse")
        except Exception as exc:
            last_err = exc
            logger.warning(
                "provider=%s category=%s duration_ms=%d",
                prov,
                _classify_failure(exc).category,
                int((time.monotonic() - started) * 1000),
            )
            continue

    if isinstance(last_err, RuntimeError):
        raise last_err
    if last_err is not None:
        raise RuntimeError(f"All vision providers failed: {last_err}") from last_err
    raise RuntimeError("No vision API keys available across configured providers")


def generate(
    prompt: str,
    provider: str = "auto",
    model: Optional[str] = None,
    temperature: float = 0.2,
    image_b64_list: Optional[List[str]] = None,
    api_key: Optional[str] = None,
    user: Optional[Any] = None,
    raise_on_failure: bool = False,
    deadline: Optional[float] = None,
) -> str:
    """
    Main synchronous generation facade.
    Dispatches multimodal requests or text requests through LLMGateway.
    """
    if deadline is None:
        deadline = time.monotonic() + _configured_seconds("LLM_HTTP_TIMEOUT_SECONDS", 20.0)
    backoff = _configured_seconds("LLM_RETRY_BACKOFF_SECONDS", 1.0, allow_zero=True)
    if image_b64_list:
        try:
            return generate_multimodal_with_gemini(
                prompt,
                image_b64_list=image_b64_list,
                model=model,
                temperature=temperature,
                api_key=api_key,
                user=user,
                deadline=deadline,
            )
        except Exception as error:
            logger.warning("provider=gemini category=%s duration_ms=0", _classify_failure(error).category)

    for attempt in range(2):
        started = time.monotonic()
        try:
            _remaining(deadline, 20.0)
            return llm_gateway.generate_sync(
                prompt=prompt, provider=provider, model=model,
                temperature=temperature, api_key=api_key, user=user,
                deadline=deadline,
            )
        except Exception as error:
            failure = _classify_failure(error)
            safe_provider = provider if provider in (set(DEFAULT_PROVIDER_ORDER) | {"auto", "ollama"}) else "unknown"
            logger.warning(
                "provider=%s category=%s duration_ms=%d",
                safe_provider, failure.category, int((time.monotonic() - started) * 1000),
            )
            if attempt == 0 and failure.retryable:
                remaining = deadline - time.monotonic()
                if remaining > backoff:
                    time.sleep(backoff)
                    continue
            if raise_on_failure:
                raise failure from None
            return "Sorry, all AI providers are currently unavailable. Please try again in a moment."
