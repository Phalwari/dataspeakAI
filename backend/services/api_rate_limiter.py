"""Shared Redis-backed API rate limiter with bounded in-memory LRU fallback (SEC-PROD-1).

Unlike anonymous ``WidgetRateLimiter`` (which fails closed with 503 on Redis outage in prod),
``ApiRateLimiter`` degrades gracefully to its thread-safe bounded in-memory sliding-window
limiter so a momentary Redis blip never locks operators or users out of login or chat on
the single-worker Lightsail deployment.
"""

from __future__ import annotations

import collections
import math
import os
import threading
import time
from typing import Any, Deque, Optional

from fastapi import HTTPException


class ApiRateLimiter:
    """Thread-safe sliding-window rate limiter & failure counter with Redis + LRU fallback."""

    MAX_TRACKED_KEYS = 10_000

    def __init__(self, redis_url: Optional[str] = None) -> None:
        self._lock = threading.Lock()
        self._hits: collections.OrderedDict[str, Deque[float]] = collections.OrderedDict()
        self._failures: collections.OrderedDict[str, Deque[float]] = collections.OrderedDict()
        self.redis_client: Any = None

        target_url = redis_url if redis_url is not None else (os.getenv("REDIS_URL") or "").strip()
        if target_url:
            try:
                import redis

                client = redis.from_url(
                    target_url,
                    decode_responses=True,
                    socket_connect_timeout=1.5,
                    socket_timeout=1.5,
                )
                client.ping()
                self.redis_client = client
            except Exception as exc:
                self.redis_client = None
                print(
                    f"[WARNING] [API_RATE_LIMITER] REDIS_URL unreachable ({exc}); "
                    "falling back to bounded in-memory rate limiting."
                )

    @staticmethod
    def _is_enabled() -> bool:
        return os.getenv("API_RATE_LIMIT_ENABLED", "true").strip().lower() not in {
            "0",
            "false",
            "no",
            "off",
        }

    def _evict_if_needed(self, store: collections.OrderedDict[str, Deque[float]], cutoff: float) -> None:
        max_keys = max(1, int(self.MAX_TRACKED_KEYS))
        if len(store) < max_keys:
            return
        stale = [k for k, dq in store.items() if not dq or dq[-1] <= cutoff]
        for k in stale:
            store.pop(k, None)
        while len(store) >= max_keys:
            store.popitem(last=False)

    def _check_memory(self, store_key: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = store.get(store_key) if (store := self._hits) else None
            if dq is None:
                self._evict_if_needed(self._hits, cutoff)
                dq = collections.deque()
                self._hits[store_key] = dq
            else:
                self._hits.move_to_end(store_key)

            while dq and dq[0] <= cutoff:
                dq.popleft()

            if len(dq) >= limit:
                retry_after = max(1, int(math.ceil(window_seconds - (now - dq[0]))))
                return False, retry_after

            dq.append(now)
            return True, 0

    def _check_redis(self, store_key: str, *, limit: int, window_seconds: int) -> Optional[tuple[bool, int]]:
        if self.redis_client is None:
            return None
        redis_key = f"api_rl:{store_key}"
        try:
            pipe = self.redis_client.pipeline()
            pipe.incr(redis_key)
            pipe.expire(redis_key, window_seconds, nx=True)
            pipe.ttl(redis_key)
            count, _, ttl = pipe.execute()
            count_int = int(count)
            ttl_int = int(ttl) if ttl is not None else -1
            if ttl_int < 0:
                self.redis_client.expire(redis_key, window_seconds)
                ttl_int = window_seconds
            if count_int > limit:
                return False, max(1, ttl_int)
            return True, 0
        except Exception:
            return None

    def check_or_raise(
        self,
        bucket: str,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        detail: Optional[str] = None,
    ) -> None:
        if not self._is_enabled():
            return
        safe_limit = max(1, int(limit))
        safe_window = max(1, int(window_seconds))
        store_key = f"{bucket}:{key}"

        redis_result = self._check_redis(store_key, limit=safe_limit, window_seconds=safe_window)
        if redis_result is not None:
            allowed, retry_after = redis_result
        else:
            allowed, retry_after = self._check_memory(store_key, limit=safe_limit, window_seconds=safe_window)

        if not allowed:
            raise HTTPException(
                status_code=429,
                detail=detail or "Too many requests. Please slow down and try again shortly.",
                headers={"Retry-After": str(max(1, retry_after))},
            )

    def record_failure(self, bucket: str, key: str, *, window_seconds: int) -> int:
        safe_window = max(1, int(window_seconds))
        store_key = f"{bucket}:{key}"
        if self.redis_client is not None:
            redis_key = f"api_fail:{store_key}"
            try:
                pipe = self.redis_client.pipeline()
                pipe.incr(redis_key)
                pipe.expire(redis_key, safe_window, nx=True)
                pipe.ttl(redis_key)
                count, _, ttl = pipe.execute()
                if ttl is None or int(ttl) < 0:
                    self.redis_client.expire(redis_key, safe_window)
                return int(count)
            except Exception:
                pass

        now = time.monotonic()
        cutoff = now - safe_window
        with self._lock:
            dq = self._failures.get(store_key)
            if dq is None:
                self._evict_if_needed(self._failures, cutoff)
                dq = collections.deque()
                self._failures[store_key] = dq
            else:
                self._failures.move_to_end(store_key)
            while dq and dq[0] <= cutoff:
                dq.popleft()
            dq.append(now)
            return len(dq)

    def get_failures(self, bucket: str, key: str, *, window_seconds: int = 900) -> int:
        store_key = f"{bucket}:{key}"
        if self.redis_client is not None:
            try:
                val = self.redis_client.get(f"api_fail:{store_key}")
                return int(val) if val is not None else 0
            except Exception:
                pass

        now = time.monotonic()
        cutoff = now - max(1, int(window_seconds))
        with self._lock:
            dq = self._failures.get(store_key)
            if not dq:
                return 0
            while dq and dq[0] <= cutoff:
                dq.popleft()
            return len(dq)

    def clear_failures(self, bucket: str, key: str) -> None:
        store_key = f"{bucket}:{key}"
        if self.redis_client is not None:
            try:
                self.redis_client.delete(f"api_fail:{store_key}")
            except Exception:
                pass
        with self._lock:
            self._failures.pop(store_key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self._failures.clear()
        if self.redis_client is not None:
            try:
                scan_iter = getattr(self.redis_client, "scan_iter", None)
                delete_fn = getattr(self.redis_client, "delete", None)
                if callable(scan_iter) and callable(delete_fn):
                    keys = list(scan_iter(match="api_rl:*")) + list(scan_iter(match="api_fail:*"))
                    if keys:
                        delete_fn(*keys)
            except Exception:
                pass


api_rate_limiter = ApiRateLimiter()


def reset_api_rate_limiter_state() -> None:
    """Clear in-memory (and, if reachable, Redis) API rate limiter state."""
    api_rate_limiter.reset()
