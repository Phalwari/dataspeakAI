"""
Lightweight Tenant-Isolated Redis Response Cache for LLM Calls.

Caches:
1. Normalized public widget FAQ answers (keyed by tenant_id + doc_epoch + widget_key_id + query hash).
2. Deterministic intent-routing decisions (keyed by tenant_id + schema_fingerprint + query hash).

Degrades safely to a no-op if REDIS_URL is unset, LLM_CACHE_ENABLED=false, or Redis is unreachable.
"""
import hashlib
import json
import logging
import os
import re
from typing import Any, Dict, Optional

logger = logging.getLogger("dataspeak.llm_cache")


def _is_cache_enabled() -> bool:
    raw = os.getenv("LLM_CACHE_ENABLED", "true").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _ttl_from_env(name: str, default: int) -> int:
    try:
        val = int(os.getenv(name, str(default)))
        return val if val > 0 else default
    except (TypeError, ValueError):
        return default


def normalize_query(query: str) -> str:
    """Normalize whitespace, case, and punctuation for deterministic cache keys."""
    cleaned = re.sub(r"[^\w\s]", " ", (query or "").strip().lower())
    return re.sub(r"\s+", " ", cleaned).strip()


class LLMCacheService:
    def __init__(self, redis_client: Optional[Any] = None):
        self._injected_client = redis_client
        self._client: Optional[Any] = None
        self._client_url: Optional[str] = None

    def _get_client(self) -> Optional[Any]:
        if self._injected_client is not None:
            return self._injected_client if _is_cache_enabled() else None

        if not _is_cache_enabled():
            return None

        redis_url = (os.getenv("REDIS_URL") or "").strip()
        if not redis_url:
            return None

        if self._client is not None and self._client_url == redis_url:
            return self._client

        try:
            import redis

            self._client = redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
            )
            self._client_url = redis_url
            return self._client
        except Exception as exc:
            logger.debug("Redis unavailable for LLMCacheService; operating as no-op: %s", exc)
            return None

    def _epoch_key(self, tenant_id: int) -> str:
        return f"llm_cache:v1:t:{tenant_id}:doc_epoch"

    def get_doc_epoch(self, tenant_id: int) -> int:
        client = self._get_client()
        if client is None:
            return 0
        try:
            raw = client.get(self._epoch_key(tenant_id))
            return int(raw) if raw is not None else 0
        except Exception as exc:
            logger.debug("Redis get_doc_epoch fallback: %s", exc)
            return 0

    def bump_tenant_doc_epoch(self, tenant_id: int) -> None:
        client = self._get_client()
        if client is None:
            return
        try:
            client.incr(self._epoch_key(tenant_id))
        except Exception as exc:
            logger.debug("Redis bump_tenant_doc_epoch no-op: %s", exc)

    def _widget_faq_key(self, tenant_id: int, widget_key_id: int, epoch: int, normalized: str) -> str:
        digest = hashlib.sha256(f"{widget_key_id}|{normalized}".encode("utf-8")).hexdigest()
        return f"llm_cache:v1:t:{tenant_id}:e:{epoch}:widget:{digest}"

    def get_widget_faq(
        self,
        tenant_id: Optional[int],
        widget_key_id: Optional[int],
        query: str,
    ) -> Optional[Dict[str, Any]]:
        if tenant_id is None or widget_key_id is None or not query or len(query) > 500:
            return None
        client = self._get_client()
        if client is None:
            return None
        normalized = normalize_query(query)
        if not normalized:
            return None
        try:
            epoch = self.get_doc_epoch(tenant_id)
            raw = client.get(self._widget_faq_key(tenant_id, widget_key_id, epoch, normalized))
            if not raw:
                return None
            parsed = json.loads(raw)
            if not (isinstance(parsed, dict) and parsed.get("answer")):
                return None
            result = dict(parsed)
            if "sources" in result and not isinstance(result.get("sources"), list):
                result["sources"] = []
            if result.get("grounding") is not None and not isinstance(result.get("grounding"), dict):
                result["grounding"] = None
            return result
        except Exception as exc:
            logger.debug("Redis get_widget_faq miss/no-op: %s", exc)
            return None

    def set_widget_faq(
        self,
        tenant_id: Optional[int],
        widget_key_id: Optional[int],
        query: str,
        payload: Dict[str, Any],
        ttl: Optional[int] = None,
    ) -> None:
        if tenant_id is None or widget_key_id is None or not query or len(query) > 500:
            return
        if not isinstance(payload, dict) or not payload.get("answer"):
            return
        client = self._get_client()
        if client is None:
            return
        normalized = normalize_query(query)
        if not normalized:
            return
        normalized_payload: Dict[str, Any] = dict(payload)
        if "sources" in normalized_payload:
            raw_sources = normalized_payload.get("sources")
            if isinstance(raw_sources, list):
                normalized_payload["sources"] = [
                    s.model_dump() if hasattr(s, "model_dump") else s
                    for s in raw_sources
                ]
            else:
                normalized_payload["sources"] = []
        raw_grounding = normalized_payload.get("grounding")
        if raw_grounding is not None and not isinstance(raw_grounding, dict):
            normalized_payload["grounding"] = None
        ttl_sec = ttl or _ttl_from_env("LLM_WIDGET_CACHE_TTL_SECONDS", 3600)
        try:
            epoch = self.get_doc_epoch(tenant_id)
            key = self._widget_faq_key(tenant_id, widget_key_id, epoch, normalized)
            client.setex(key, ttl_sec, json.dumps(normalized_payload))
        except Exception as exc:
            logger.debug("Redis set_widget_faq no-op: %s", exc)

    def _route_key(self, tenant_id: int, schema_fingerprint: str, normalized: str) -> str:
        digest = hashlib.sha256(f"{schema_fingerprint}|{normalized}".encode("utf-8")).hexdigest()
        return f"llm_cache:v1:t:{tenant_id}:route:{digest}"

    def get_route_decision(
        self,
        tenant_id: Optional[int],
        schema_fingerprint: str,
        query: str,
    ) -> Optional[str]:
        if tenant_id is None or not query or len(query) > 500:
            return None
        client = self._get_client()
        if client is None:
            return None
        normalized = normalize_query(query)
        if not normalized:
            return None
        try:
            raw = client.get(self._route_key(tenant_id, schema_fingerprint, normalized))
            return raw if isinstance(raw, str) and raw else None
        except Exception as exc:
            logger.debug("Redis get_route_decision miss/no-op: %s", exc)
            return None

    def set_route_decision(
        self,
        tenant_id: Optional[int],
        schema_fingerprint: str,
        query: str,
        decision: str,
        ttl: Optional[int] = None,
    ) -> None:
        if tenant_id is None or not query or len(query) > 500 or not decision:
            return
        client = self._get_client()
        if client is None:
            return
        normalized = normalize_query(query)
        if not normalized:
            return
        ttl_sec = ttl or _ttl_from_env("LLM_ROUTER_CACHE_TTL_SECONDS", 1800)
        try:
            key = self._route_key(tenant_id, schema_fingerprint, normalized)
            client.setex(key, ttl_sec, decision)
        except Exception as exc:
            logger.debug("Redis set_route_decision no-op: %s", exc)


llm_cache = LLMCacheService()
