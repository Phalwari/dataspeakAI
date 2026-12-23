"""
Thread-safe generation-keyed LRU cache for tenant FAISS + BM25 indexes (CE-2.1-B-T01).

Keys entries strictly by (tenant_id, model_name, active_generation_id) so warm
tenants avoid per-turn disk reloads while generation swaps or deletions invalidate
stale entries immediately with zero cross-tenant bleed.
"""

from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from search.bm25_index import BM25IndexManager


def _env_cache_enabled() -> bool:
    raw = (os.getenv("RAG_INDEX_CACHE_ENABLED", "true") or "true").strip().lower()
    return raw in ("1", "true", "yes", "on")


def _env_max_entries() -> int:
    raw = (os.getenv("RAG_INDEX_CACHE_MAX_TENANTS", "16") or "16").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 16


@dataclass
class CachedTenantIndex:
    vectorstore: Any
    bm25_manager: Optional[BM25IndexManager]
    index_path: str
    generation_id: str
    loaded_at: float


class TenantIndexCache:
    """Thread-safe LRU cache keyed by (tenant_id, model_name, active_generation_id)."""

    def __init__(self, max_entries: Optional[int] = None, enabled: Optional[bool] = None):
        self._max_entries = max_entries
        self._enabled = enabled
        self._lock = threading.RLock()
        self._entries: "OrderedDict[Tuple[int, str, str], CachedTenantIndex]" = OrderedDict()
        self._invalidation_epochs: Dict[int, int] = {}
        self._global_epoch: int = 0
        self._hits = 0
        self._misses = 0

    def is_enabled(self) -> bool:
        return self._enabled if self._enabled is not None else _env_cache_enabled()

    def max_entries(self) -> int:
        return self._max_entries if self._max_entries is not None else _env_max_entries()

    @staticmethod
    def _load_entry(
        tenant_id: int,
        generation_id: str,
        index_path: str,
        embeddings_model: Any,
    ) -> CachedTenantIndex:
        from langchain_community.vectorstores import FAISS

        vectorstore = FAISS.load_local(
            index_path,
            embeddings_model,
            allow_dangerous_deserialization=True,
        )
        from search.bm25_index import has_lexical_index_artifacts

        bm25_dir = index_path if has_lexical_index_artifacts(index_path) else None
        bm25_manager = BM25IndexManager(tenant_id=tenant_id, index_dir=bm25_dir)
        return CachedTenantIndex(
            vectorstore=vectorstore,
            bm25_manager=bm25_manager,
            index_path=index_path,
            generation_id=generation_id,
            loaded_at=time.time(),
        )

    def get_or_load(
        self,
        tenant_id: int,
        model_name: str,
        active_generation_id: str,
        index_path: str,
        embeddings_model: Any,
    ) -> Tuple[CachedTenantIndex, bool]:
        """Return (CachedTenantIndex, cache_hit)."""
        if not self.is_enabled():
            return self._load_entry(tenant_id, active_generation_id, index_path, embeddings_model), False

        tid = int(tenant_id)
        key = (tid, str(model_name or "all-MiniLM-L6-v2"), str(active_generation_id))
        with self._lock:
            start_tenant_epoch = self._invalidation_epochs.get(tid, 0)
            start_global_epoch = self._global_epoch
            existing = self._entries.get(key)
            if existing is not None:
                self._entries.move_to_end(key)
                self._hits += 1
                return existing, True

        # Load outside the global cache lock; reject insertion if invalidated while loading.
        entry = self._load_entry(tenant_id, active_generation_id, index_path, embeddings_model)
        with self._lock:
            if (
                self._invalidation_epochs.get(tid, 0) != start_tenant_epoch
                or self._global_epoch != start_global_epoch
            ):
                self._misses += 1
                return entry, False
            existing = self._entries.get(key)
            if existing is not None:
                self._entries.move_to_end(key)
                self._hits += 1
                return existing, True
            self._misses += 1
            self._entries[key] = entry
            self._entries.move_to_end(key)
            limit = self.max_entries()
            while len(self._entries) > limit:
                self._entries.popitem(last=False)
            return entry, False

    def invalidate_tenant(self, tenant_id: int, model_name: Optional[str] = None) -> int:
        """Evict all cached generations for a tenant (optionally scoped to one model_name)."""
        tid = int(tenant_id)
        with self._lock:
            self._invalidation_epochs[tid] = self._invalidation_epochs.get(tid, 0) + 1
            to_delete = [
                k for k in self._entries
                if k[0] == tid and (model_name is None or k[1] == model_name)
            ]
            for k in to_delete:
                del self._entries[k]
            return len(to_delete)

    def clear(self) -> None:
        with self._lock:
            self._global_epoch += 1
            self._entries.clear()
            self._hits = 0
            self._misses = 0

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "enabled": self.is_enabled(),
                "size": len(self._entries),
                "max_entries": self.max_entries(),
                "hits": self._hits,
                "misses": self._misses,
            }


_global_cache: Optional[TenantIndexCache] = None
_global_cache_lock = threading.Lock()


def get_tenant_index_cache() -> TenantIndexCache:
    global _global_cache
    if _global_cache is None:
        with _global_cache_lock:
            if _global_cache is None:
                _global_cache = TenantIndexCache()
    return _global_cache
