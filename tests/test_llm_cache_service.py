import os
import sys

import pytest

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from services.llm_cache_service import LLMCacheService, normalize_query  # noqa: E402


class _FakeRedis:
    def __init__(self):
        self.store = {}
        self.ttls = {}

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.store[key] = value
        self.ttls[key] = ttl

    def incr(self, key):
        val = int(self.store.get(key, 0)) + 1
        self.store[key] = str(val)
        return val


class _FailingRedis:
    def get(self, _key):
        raise ConnectionError("redis down")

    def setex(self, _key, _ttl, _value):
        raise ConnectionError("redis down")

    def incr(self, _key):
        raise ConnectionError("redis down")


def test_normalize_query():
    assert normalize_query("  What is your REFUND policy?! ") == "what is your refund policy"


def test_widget_faq_cache_hit_tenant_isolation_and_epoch_invalidation(monkeypatch):
    monkeypatch.setenv("LLM_CACHE_ENABLED", "true")
    fake = _FakeRedis()
    cache = LLMCacheService(redis_client=fake)

    cache.set_widget_faq(10, 101, "What is your refund policy?", {"answer": "30 days full refund."})

    # Normalized variant hits
    hit = cache.get_widget_faq(10, 101, "  what is your refund policy  ")
    assert hit == {"answer": "30 days full refund."}

    # Cross-tenant and cross-widget-key isolation
    assert cache.get_widget_faq(20, 101, "What is your refund policy?") is None
    assert cache.get_widget_faq(10, 102, "What is your refund policy?") is None

    # Bump epoch for tenant 10 -> invalidates tenant 10 only
    cache.set_widget_faq(20, 201, "Pricing?", {"answer": "$0 free tier."})
    cache.bump_tenant_doc_epoch(10)
    assert cache.get_widget_faq(10, 101, "What is your refund policy?") is None
    assert cache.get_widget_faq(20, 201, "Pricing?") == {"answer": "$0 free tier."}


def test_route_decision_cache_hit_and_schema_fingerprint(monkeypatch):
    monkeypatch.setenv("LLM_CACHE_ENABLED", "true")
    fake = _FakeRedis()
    cache = LLMCacheService(redis_client=fake)

    cache.set_route_decision(5, "dbs:1:12", "How many orders yesterday?", "SQL")
    assert cache.get_route_decision(5, "dbs:1:12", "how many orders yesterday") == "SQL"
    assert cache.get_route_decision(5, "dbs:2:12,13", "how many orders yesterday") is None
    assert cache.get_route_decision(6, "dbs:1:12", "how many orders yesterday") is None


def test_cache_degrades_to_noop_when_redis_down_or_unset(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    unset_cache = LLMCacheService()
    unset_cache.set_widget_faq(1, 1, "hello", {"answer": "world"})
    assert unset_cache.get_widget_faq(1, 1, "hello") is None

    down_cache = LLMCacheService(redis_client=_FailingRedis())
    down_cache.set_widget_faq(1, 1, "hello", {"answer": "world"})
    down_cache.bump_tenant_doc_epoch(1)
    assert down_cache.get_widget_faq(1, 1, "hello") is None
    assert down_cache.get_route_decision(1, "dbs:0:", "hello") is None
