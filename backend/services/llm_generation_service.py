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
import httpx
import time
import random
import asyncio
import threading
import logging
from typing import List, Optional, Any, Dict, AsyncGenerator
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

    def __init__(self, category: str, *, retryable: bool = False):
        if category not in {"Timeout", "Quota", "ProviderError", "InvalidResponse"}:
            raise ValueError("Unsupported LLM failure category")
        self.category = category
        self.retryable = retryable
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


def _get_all_groq_keys() -> List[str]:
    keys = []
    for var in ["GROQ_API_KEYS", "GROQ_API_KEY"]:
        for k in _extract_keys(os.getenv(var)):
            if k not in keys:
                keys.append(k)
    for i in range(1, 16):
        for k in _extract_keys(os.getenv(f"GROQ_API_KEY_{i}")):
            if k not in keys:
                keys.append(k)
    return keys


def _get_all_openrouter_keys() -> List[str]:
    keys = []
    for var in ["OPENROUTER_API_KEYS", "OPENROUTER_API_KEY"]:
        for k in _extract_keys(os.getenv(var)):
            if k not in keys:
                keys.append(k)
    for i in range(1, 16):
        for k in _extract_keys(os.getenv(f"OPENROUTER_API_KEY_{i}")):
            if k not in keys:
                keys.append(k)
    return keys


# ── Token Depletion & Quota Cooldown Tracker ─────────────────────────────────

_gemini_counter = 0
_groq_counter = 0
_openrouter_counter = 0
_counter_lock = threading.Lock()
# Maps key -> timestamp until which it is throttled / exhausted
_key_cooldowns: Dict[str, float] = {}


def _rotate_keys(keys: List[str], provider_type: str) -> List[str]:
    """Rotate keys list so that subsequent requests start from the next key (Round-Robin)."""
    global _gemini_counter, _groq_counter, _openrouter_counter
    if len(keys) <= 1 or provider_type == "explicit":
        return keys
    with _counter_lock:
        if provider_type == "gemini":
            start_idx = _gemini_counter % len(keys)
            _gemini_counter += 1
        elif provider_type == "openrouter":
            start_idx = _openrouter_counter % len(keys)
            _openrouter_counter += 1
        else:
            start_idx = _groq_counter % len(keys)
            _groq_counter += 1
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
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-flash-lite-latest",
]

GROQ_MODELS = [
    "openai/gpt-oss-120b",
    "llama-3.3-70b-versatile",
    "openai/gpt-oss-20b",
    "llama-3.1-8b-instant",
]

OPENROUTER_MODELS = [
    "google/gemma-4-31b-it:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "google/gemma-4-26b-a4b-it:free",
    "openrouter/free",
]

DEFAULT_PROVIDER_ORDER = ("gemini", "groq", "openrouter")

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def _parse_provider_list(raw: str) -> List[str]:
    configured: List[str] = []
    for part in raw.replace(";", ",").split(","):
        p = part.strip().lower()
        if p in DEFAULT_PROVIDER_ORDER and p not in configured:
            configured.append(p)
    return configured


def _resolve_provider_order(provider: Optional[str] = "auto") -> List[str]:
    """
    Resolve provider execution order from LLM_PROVIDER_ORDER env var (default: gemini,groq,openrouter).
    If an explicit provider is requested, prioritize it first while preserving the remaining fallback order.
    """
    configured = _parse_provider_list(os.getenv("LLM_PROVIDER_ORDER", ""))
    if not configured:
        configured = list(DEFAULT_PROVIDER_ORDER)
    else:
        for p in DEFAULT_PROVIDER_ORDER:
            if p not in configured:
                configured.append(p)

    prov = (provider or "auto").strip().lower()
    if prov in DEFAULT_PROVIDER_ORDER:
        return [prov] + [p for p in configured if p != prov]
    return configured


def _resolve_vision_provider_order(provider_order: Optional[List[str]] = None) -> List[str]:
    """Resolve vision provider execution order from explicit list, VISION_PROVIDER_ORDER, or LLM_PROVIDER_ORDER."""
    if provider_order is not None:
        explicit: List[str] = []
        for item in provider_order:
            p = (item or "").strip().lower()
            if p in DEFAULT_PROVIDER_ORDER and p not in explicit:
                explicit.append(p)
        return explicit

    configured = _parse_provider_list(os.getenv("VISION_PROVIDER_ORDER", ""))
    if configured:
        for p in DEFAULT_PROVIDER_ORDER:
            if p not in configured:
                configured.append(p)
        return configured

    return _resolve_provider_order("auto")


def _openai_provider_config(provider_name: str, key: str) -> tuple[str, Dict[str, str]]:
    """Build endpoint URL and auth headers for OpenAI-compatible providers (Groq / OpenRouter)."""
    if provider_name == "openrouter":
        referer = os.getenv("FRONTEND_URL") or "https://dataspeak-ai.vercel.app"
        return (
            "https://openrouter.ai/api/v1/chat/completions",
            {
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "HTTP-Referer": referer,
                "X-Title": "DataSpeakAI",
            },
        )
    return (
        "https://api.groq.com/openai/v1/chat/completions",
        {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
    )


# ── Unified Non-Blocking Async LLMGateway ────────────────────────────────────

class LLMGateway:
    """
    Unified Non-Blocking Async LLM Gateway with Multi-Key Harvesting,
    Round-Robin Quota Rotation, Instant 429/403 Failover, and Native SSE Streaming.
    """

    def __init__(self, request_timeout: Optional[float] = None):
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
        user: Optional[Any] = None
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

        env_model = os.getenv("GEMINI_MODEL")
        base_models = list(GEMINI_MODELS)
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
        user: Optional[Any] = None
    ) -> tuple[List[str], List[str]]:
        explicit_keys = []
        if api_key:
            explicit_keys.extend(_extract_keys(api_key))
        if user and getattr(user, "groq_api_key", None):
            explicit_keys.extend(_extract_keys(user.groq_api_key))

        if explicit_keys:
            ordered_keys = _get_active_ordered_keys(list(dict.fromkeys(explicit_keys)), "explicit")
        else:
            harvested = list(dict.fromkeys(_get_all_groq_keys()))
            ordered_keys = _get_active_ordered_keys(harvested, "groq")

        env_model = os.getenv("GROQ_MODEL")
        base_models = list(GROQ_MODELS)
        if env_model and env_model not in base_models:
            base_models = [env_model] + base_models
        elif env_model:
            base_models = [env_model] + [m for m in base_models if m != env_model]

        models_to_try = [model] + [m for m in base_models if m != model] if model else base_models
        return ordered_keys, models_to_try

    def _get_openrouter_candidates(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        user: Optional[Any] = None
    ) -> tuple[List[str], List[str]]:
        explicit_keys = []
        if api_key:
            explicit_keys.extend(_extract_keys(api_key))
        if user and getattr(user, "openrouter_api_key", None):
            explicit_keys.extend(_extract_keys(user.openrouter_api_key))

        if explicit_keys:
            ordered_keys = _get_active_ordered_keys(list(dict.fromkeys(explicit_keys)), "explicit")
        else:
            harvested = list(dict.fromkeys(_get_all_openrouter_keys()))
            ordered_keys = _get_active_ordered_keys(harvested, "openrouter")

        env_model = os.getenv("OPENROUTER_MODEL")
        base_models = list(OPENROUTER_MODELS)
        if env_model and env_model not in base_models:
            base_models = [env_model] + base_models
        elif env_model:
            base_models = [env_model] + [m for m in base_models if m != env_model]

        models_to_try = [model] + [m for m in base_models if m != model] if model else base_models
        return ordered_keys, models_to_try

    def _openai_provider_config(self, provider_name: str, key: str) -> tuple[str, Dict[str, str]]:
        return _openai_provider_config(provider_name, key)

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
    ) -> tuple[Optional[str], Optional[LLMFailure]]:
        last_err: Optional[LLMFailure] = None
        gemini_keys, gemini_models = self._get_gemini_candidates(model, api_key, user)
        if not gemini_keys:
            return None, None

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

                            comp_tokens_est = max(1, len(text_out) // 4)
                            llm_metrics.record_request(
                                provider="gemini",
                                model=m,
                                tenant_id=tenant_id,
                                purpose=purpose,
                                prompt_tokens=prompt_tokens_est,
                                completion_tokens=comp_tokens_est,
                                latency_ms=latency_ms,
                                status_code=200,
                                masked_key=masked
                            )
                            return text_out, None

                        elif resp.status_code in {429, 403}:
                            _key_cooldowns[key] = time.time() + 60.0
                            llm_metrics.record_key_cooldown(masked, "gemini", 60.0)
                            llm_metrics.record_request(
                                provider="gemini",
                                model=m,
                                tenant_id=tenant_id,
                                purpose=purpose,
                                status_code=resp.status_code,
                                error="Quota / Rate limit exhausted",
                                masked_key=masked
                            )
                            logger.warning("provider=gemini category=Quota duration_ms=%d", int(latency_ms))
                            last_err = LLMFailure("Quota")
                            break  # Break model loop to switch key immediately

                        elif resp.status_code in RETRYABLE_STATUS_CODES or resp.status_code == 404:
                            llm_metrics.record_request(
                                provider="gemini",
                                model=m,
                                tenant_id=tenant_id,
                                purpose=purpose,
                                status_code=resp.status_code,
                                error=f"Server status {resp.status_code}",
                                masked_key=masked
                            )
                            last_err = LLMFailure("ProviderError", retryable=resp.status_code >= 500)
                            logger.warning("provider=gemini category=%s duration_ms=%d", last_err.category, int(latency_ms))
                            continue

                        else:
                            last_err = LLMFailure("ProviderError")
                            break

                    except Exception as ex:
                        last_err = _classify_failure(ex)
                        logger.warning("provider=gemini category=%s duration_ms=%d", last_err.category, int((time.time() - start_time) * 1000))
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
    ) -> tuple[Optional[str], Optional[LLMFailure]]:
        last_err: Optional[LLMFailure] = None
        if provider_name == "openrouter":
            keys, models = self._get_openrouter_candidates(model, api_key, user)
        else:
            keys, models = self._get_groq_candidates(model, api_key, user)

        if not keys:
            return None, None

        has_active = any(_key_cooldowns.get(k, 0) <= time.time() for k in keys)
        provider_timed_out = False
        async with httpx.AsyncClient(timeout=self.request_timeout) as client:
            for key in keys:
                if provider_timed_out:
                    break
                masked = _mask_key(key)
                now = time.time()
                if has_active and _key_cooldowns.get(key, 0) > now:
                    continue

                url, headers = self._openai_provider_config(provider_name, key)
                for m in models:
                    request_timeout = _remaining(deadline, self.request_timeout)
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

                            comp_tokens_est = max(1, len(text_out) // 4)
                            llm_metrics.record_request(
                                provider=provider_name,
                                model=m,
                                tenant_id=tenant_id,
                                purpose=purpose,
                                prompt_tokens=prompt_tokens_est,
                                completion_tokens=comp_tokens_est,
                                latency_ms=latency_ms,
                                status_code=200,
                                masked_key=masked
                            )
                            return text_out, None

                        elif resp.status_code in {429, 403}:
                            _key_cooldowns[key] = time.time() + 60.0
                            llm_metrics.record_key_cooldown(masked, provider_name, 60.0)
                            llm_metrics.record_request(
                                provider=provider_name,
                                model=m,
                                tenant_id=tenant_id,
                                purpose=purpose,
                                status_code=resp.status_code,
                                error=f"{provider_name} Rate limit exhausted",
                                masked_key=masked
                            )
                            logger.warning("provider=%s category=Quota duration_ms=%d", provider_name, int(latency_ms))
                            last_err = LLMFailure("Quota")
                            break

                        elif resp.status_code in RETRYABLE_STATUS_CODES or resp.status_code == 404:
                            last_err = LLMFailure("ProviderError", retryable=True)
                            continue

                        else:
                            last_err = LLMFailure("ProviderError")
                            break

                    except Exception as ex:
                        last_err = _classify_failure(ex)
                        logger.warning("provider=%s category=%s duration_ms=%d", provider_name, last_err.category, int((time.time() - start_time) * 1000))
                        if last_err.category == "Timeout":
                            _key_cooldowns[key] = time.time() + 60.0
                            llm_metrics.record_key_cooldown(masked, provider_name, 60.0)
                            provider_timed_out = True
                            break
                        if last_err.category == "InvalidResponse":
                            break
                        continue
        return None, last_err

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
    ) -> str:
        """
        Non-blocking async text generation with multi-key rotation and configurable provider failover.
        """
        start_time = time.time()
        prompt_tokens_est = max(1, len(prompt) // 4)
        last_err: Optional[LLMFailure] = None

        prov = (provider or "auto").strip().lower()
        provider_order = _resolve_provider_order(prov)

        for current_provider in provider_order:
            effective_key = api_key if prov in (current_provider, "auto") else None
            if current_provider == "gemini":
                text_out, err = await self._generate_gemini(
                    prompt, model, temperature, effective_key, user,
                    tenant_id, purpose, deadline, start_time, prompt_tokens_est,
                )
            else:
                text_out, err = await self._generate_openai_compat(
                    current_provider, prompt, model, temperature, effective_key, user,
                    tenant_id, purpose, deadline, start_time, prompt_tokens_est,
                )
            if text_out is not None:
                return text_out
            if err is not None:
                last_err = err

        # ── Ollama Local Fallback (if running) ────────────────────────────────
        try:
            return generate_with_ollama(
                prompt, model or os.getenv("OLLAMA_MODEL", "llama3"), temperature,
                timeout=_remaining(deadline, self.request_timeout),
            )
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
        purpose: str = "chat"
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
        provider_order = _resolve_provider_order(prov)

        for current_provider in provider_order:
            if time.monotonic() >= stream_deadline:
                break
            effective_key = api_key if prov in (current_provider, "auto") else None

            if current_provider == "gemini":
                gemini_keys, gemini_models = self._get_gemini_candidates(model, effective_key, user)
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
                            remaining = stream_deadline - time.monotonic()
                            if remaining <= 0:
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
                                        return

                                    elif resp.status_code in {429, 403}:
                                        _key_cooldowns[key] = time.time() + 60.0
                                        llm_metrics.record_key_cooldown(masked, "gemini", 60.0)
                                        logger.warning("provider=gemini category=Quota duration_ms=%d", int((time.time() - start_time) * 1000))
                                        last_err = RuntimeError(f"Gemini key {masked} throttled ({resp.status_code})")
                                        break

                                    else:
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
                                if failure.category == "Timeout":
                                    _key_cooldowns[key] = time.time() + 60.0
                                    llm_metrics.record_key_cooldown(masked, "gemini", 60.0)
                                    provider_timed_out = True
                                    break
                                if failure.category == "InvalidResponse":
                                    break
                                continue

            else:
                if current_provider == "openrouter":
                    compat_keys, compat_models = self._get_openrouter_candidates(model, effective_key, user)
                else:
                    compat_keys, compat_models = self._get_groq_candidates(model, effective_key, user)

                if compat_keys:
                    has_active = any(_key_cooldowns.get(k, 0) <= time.time() for k in compat_keys)
                    provider_timed_out = False
                    async with httpx.AsyncClient(timeout=self.request_timeout) as client:
                        for key in compat_keys:
                            if provider_timed_out or time.monotonic() >= stream_deadline:
                                break
                            masked = _mask_key(key)
                            now = time.time()
                            if has_active and _key_cooldowns.get(key, 0) > now:
                                continue

                            url, headers = self._openai_provider_config(current_provider, key)
                            for m in compat_models:
                                remaining = stream_deadline - time.monotonic()
                                if remaining <= 0:
                                    break
                                payload = {
                                    "model": m,
                                    "messages": [{"role": "user", "content": prompt}],
                                    "temperature": temperature,
                                    "stream": True,
                                }
                                try:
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
                                            llm_metrics.record_request(
                                                provider=current_provider,
                                                model=m,
                                                tenant_id=tenant_id,
                                                purpose=purpose,
                                                prompt_tokens=prompt_tokens_est,
                                                completion_tokens=max(1, len(full_text) // 4),
                                                latency_ms=total_latency,
                                                status_code=200,
                                                masked_key=masked
                                            )
                                            return

                                        elif resp.status_code in {429, 403}:
                                            _key_cooldowns[key] = time.time() + 60.0
                                            llm_metrics.record_key_cooldown(masked, current_provider, 60.0)
                                            logger.warning("provider=%s category=Quota duration_ms=%d", current_provider, int((time.time() - start_time) * 1000))
                                            last_err = RuntimeError(f"{current_provider} key {masked} throttled ({resp.status_code})")
                                            break

                                        else:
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
                future = pool.submit(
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
    """Local Ollama endpoint fallback."""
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
    """Return True if any Gemini, Groq, or OpenRouter API key is configured for vision."""
    return bool(
        _extract_keys(gemini_api_key)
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
    """Send multimodal text + Base64 PNG images to Groq or OpenRouter with multi-key failover."""
    keys: List[str] = []
    if provider_name == "openrouter":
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
        url, headers = _openai_provider_config(provider_name, key)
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


def generate_multimodal_vision(
    prompt: str,
    image_b64_list: List[str],
    *,
    api_key: Optional[str] = None,
    user: Optional[Any] = None,
    timeout: Optional[float] = None,
    provider_order: Optional[List[str]] = None,
) -> str:
    """
    Generate multimodal vision output with multi-provider failover (gemini -> groq -> openrouter).
    Delegates Gemini execution to generate_multimodal_with_gemini to preserve monkeypatch contracts.
    """
    order = _resolve_vision_provider_order(provider_order)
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
            elif prov in {"groq", "openrouter"}:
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
            safe_provider = provider if provider in {"auto", "gemini", "groq", "ollama"} else "unknown"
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
