import os
import secrets
import threading
import time
from typing import Any, Dict, Optional, Tuple


class EnforcementUnavailableError(RuntimeError):
    """Raised when fail-closed distributed rate/concurrency enforcement is required and Redis is unavailable."""


def is_fail_closed_enabled() -> bool:
    env = os.getenv("ENVIRONMENT", "").strip().lower()
    flag = os.getenv("ENFORCE_REDIS_FAIL_CLOSED", "").strip().lower()
    return env == "production" or flag == "true"


_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  local retry_after = window
  if oldest and #oldest >= 2 then
    retry_after = math.max(1, math.ceil(tonumber(oldest[2]) + window - now))
  end
  return {0, retry_after}
end
redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, window + 2)
return {1, 0}
"""

_LEASE_ACQUIRE_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local max_streams = tonumber(ARGV[2])
local lease_id = ARGV[3]
local expires_at = tonumber(ARGV[4])
local ttl = tonumber(ARGV[5])
redis.call('ZREMRANGEBYSCORE', key, '-inf', now)
local count = redis.call('ZCARD', key)
if count >= max_streams then
  return 0
end
redis.call('ZADD', key, expires_at, lease_id)
redis.call('EXPIRE', key, ttl + 30)
return 1
"""

_LEASE_RENEW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local lease_id = ARGV[2]
local new_expires_at = tonumber(ARGV[3])
local ttl = tonumber(ARGV[4])
redis.call('ZREMRANGEBYSCORE', key, '-inf', now)
local existing = redis.call('ZSCORE', key, lease_id)
if not existing then
  return 0
end
redis.call('ZADD', key, new_expires_at, lease_id)
redis.call('EXPIRE', key, ttl + 30)
return 1
"""


class InMemoryTokenBucket:
    def __init__(self, capacity: int, fill_rate_per_sec: float):
        self.capacity = capacity
        self.tokens = float(capacity)
        self.fill_rate = fill_rate_per_sec
        self.last_updated = time.time()
        self.last_accessed = self.last_updated
        self.lock = threading.Lock()

    def consume(self, tokens: int = 1) -> Tuple[bool, int]:
        with self.lock:
            now = time.time()
            self.last_accessed = now
            elapsed = now - self.last_updated
            self.last_updated = now
            self.tokens = min(float(self.capacity), self.tokens + elapsed * self.fill_rate)

            if self.tokens >= tokens:
                self.tokens -= tokens
                return True, 0
            needed = tokens - self.tokens
            retry_after = int(needed / self.fill_rate) + 1
            return False, max(1, retry_after)


class WidgetRateLimiter:
    """
    Tiered Rate Limiter & Concurrent Stream Lease Tracker for Widget Endpoints.
    Enforces:
    1. Key-level rate limit (default 60 req/min)
    2. IP-level rate limit (default 30 req/min)
    3. Session-level rate limit (default 20 req/min)
    4. Max concurrent streaming connections per widget key via bounded unique leases (default 5)

    Supports distributed Redis backend (via REDIS_URL) with atomic Lua scripts and
    production fail-closed behavior (HTTP 503 when Redis is unavailable).
    """

    MAX_LEASE_TTL_SECONDS = 300

    def __init__(self):
        self._lock = threading.Lock()
        self._metrics_lock = threading.Lock()

        self._key_buckets: Dict[str, InMemoryTokenBucket] = {}
        self._ip_buckets: Dict[str, InMemoryTokenBucket] = {}
        self._session_buckets: Dict[str, InMemoryTokenBucket] = {}
        self._last_prune_time = time.time()

        # Concurrent active streams (legacy int map + unique lease map)
        self._active_streams: Dict[str, int] = {}
        self._stream_leases: Dict[str, Dict[str, float]] = {}
        self._last_cleanup = time.time()

        # Operational rejection/health counters
        self._rate_limited_429 = 0
        self._enforcement_unavailable_503 = 0
        self._quota_exceeded_429 = 0
        self._tenant_counters: Dict[int, Dict[str, int]] = {}

        self.redis_client: Any = None
        redis_url = os.getenv("REDIS_URL")
        if redis_url:
            try:
                import redis
                client = redis.from_url(redis_url, decode_responses=True)
                client.ping()
                self.redis_client = client
                print("[WIDGET_RATE_LIMITER] Connected to distributed Redis backend.")
            except Exception as e:
                self.redis_client = None
                print(
                    f"[WARNING] [WIDGET_RATE_LIMITER] REDIS_URL is configured but Redis is unreachable ({e}). "
                    "Falling back to in-memory rate limiting."
                )
        else:
            print(
                "[WARNING] [WIDGET_RATE_LIMITER] REDIS_URL is unset. Falling back to in-memory rate limiting."
            )

    @property
    def key_limit(self) -> int:
        try:
            return int(os.getenv("WIDGET_RATE_LIMIT_KEY_PER_MIN", "60"))
        except (ValueError, TypeError):
            return 60

    @property
    def ip_limit(self) -> int:
        try:
            return int(os.getenv("WIDGET_RATE_LIMIT_IP_PER_MIN", "30"))
        except (ValueError, TypeError):
            return 30

    @property
    def session_limit(self) -> int:
        try:
            return int(os.getenv("WIDGET_RATE_LIMIT_SESSION_PER_MIN", "20"))
        except (ValueError, TypeError):
            return 20

    @property
    def max_concurrent_streams(self) -> int:
        try:
            return int(os.getenv("WIDGET_MAX_CONCURRENT_STREAMS", "5"))
        except (ValueError, TypeError):
            return 5

    def _inc_counter(self, field: str, tenant_id: Optional[int] = None) -> None:
        with self._metrics_lock:
            if field == "rate_limited_429":
                self._rate_limited_429 += 1
            elif field == "enforcement_unavailable_503":
                self._enforcement_unavailable_503 += 1
            elif field == "quota_exceeded_429":
                self._quota_exceeded_429 += 1
            if tenant_id is not None:
                bucket = self._tenant_counters.setdefault(
                    int(tenant_id),
                    {"rate_limited_429": 0, "enforcement_unavailable_503": 0, "quota_exceeded_429": 0},
                )
                bucket[field] = bucket.get(field, 0) + 1

    def record_rate_limit_429(self, tenant_id: Optional[int] = None) -> None:
        self._inc_counter("rate_limited_429", tenant_id)

    def record_enforcement_unavailable_503(self, tenant_id: Optional[int] = None) -> None:
        self._inc_counter("enforcement_unavailable_503", tenant_id)

    def record_quota_exceeded_429(self, tenant_id: Optional[int] = None) -> None:
        self._inc_counter("quota_exceeded_429", tenant_id)

    def get_metrics(self, tenant_id: Optional[int] = None) -> Dict[str, int]:
        with self._metrics_lock:
            if tenant_id is not None:
                bucket = self._tenant_counters.get(int(tenant_id), {})
                return {
                    "rate_limited_429": bucket.get("rate_limited_429", 0),
                    "enforcement_unavailable_503": bucket.get("enforcement_unavailable_503", 0),
                    "quota_exceeded_429": bucket.get("quota_exceeded_429", 0),
                }
            return {
                "rate_limited_429": self._rate_limited_429,
                "enforcement_unavailable_503": self._enforcement_unavailable_503,
                "quota_exceeded_429": self._quota_exceeded_429,
            }

    def is_redis_healthy(self) -> bool:
        if self.redis_client is None:
            return False
        try:
            return bool(self.redis_client.ping())
        except Exception:
            return False

    def cleanup_idle_buckets(self, ttl_seconds: int = 600) -> int:
        now = time.time()
        evicted = 0
        with self._lock:
            for registry in (self._ip_buckets, self._session_buckets, self._key_buckets):
                to_delete = [
                    k for k, b in list(registry.items())
                    if (now - getattr(b, "last_updated", now)) > ttl_seconds
                ]
                for k in to_delete:
                    del registry[k]
                    evicted += 1
            self._last_cleanup = now
        return evicted

    def _get_or_create_bucket(
        self,
        registry: Dict[str, InMemoryTokenBucket],
        identifier: str,
        capacity: int,
        fill_rate: float,
    ) -> InMemoryTokenBucket:
        with self._lock:
            if identifier not in registry:
                registry[identifier] = InMemoryTokenBucket(capacity, fill_rate)
            return registry[identifier]

    def _prune_inactive_buckets(self, max_idle_seconds: int = 600, max_entries: int = 5000) -> None:
        now = time.time()
        with self._lock:
            for registry in (self._ip_buckets, self._session_buckets):
                expired_keys = [
                    k for k, b in registry.items()
                    if (now - getattr(b, "last_accessed", b.last_updated)) > max_idle_seconds
                ]
                for k in expired_keys:
                    del registry[k]

                if len(registry) > max_entries:
                    sorted_by_accessed = sorted(
                        registry.items(),
                        key=lambda item: getattr(item[1], "last_accessed", item[1].last_updated),
                    )
                    excess = len(registry) - max_entries
                    for k, _ in sorted_by_accessed[:excess]:
                        del registry[k]

    def _check_redis_limit(
        self,
        bucket_key: str,
        limit: int,
        window_sec: int = 60,
        *,
        tenant_id: Optional[int] = None,
    ) -> Tuple[bool, int]:
        now = time.time()
        member = f"{now}:{time.time_ns()}:{secrets.token_hex(4)}"

        # 1. Atomic Lua evaluation when supported
        eval_fn = getattr(self.redis_client, "eval", None)
        if callable(eval_fn):
            try:
                res = eval_fn(_SLIDING_WINDOW_LUA, 1, bucket_key, now, window_sec, limit, member)
                if isinstance(res, (list, tuple)) and len(res) >= 2 and isinstance(res[0], (int, bool)):
                    allowed = bool(int(res[0]))
                    retry_after = int(res[1]) if not allowed else 0
                    return allowed, retry_after
            except Exception as exc:
                if is_fail_closed_enabled():
                    self.record_enforcement_unavailable_503(tenant_id)
                    raise EnforcementUnavailableError(f"Redis rate-limit check failed: {exc}") from exc
                return True, 0

        # 2. Pipeline fallback for simple Redis test doubles without Lua eval
        try:
            pipe = self.redis_client.pipeline()
            pipe.zremrangebyscore(bucket_key, 0, now - window_sec)
            pipe.zcard(bucket_key)
            pipe.zadd(bucket_key, {member: now})
            pipe.expire(bucket_key, window_sec + 2)
            results = pipe.execute()
            count = results[1]
            if count >= limit:
                return False, max(1, int(window_sec - (now % window_sec)))
            return True, 0
        except Exception as exc:
            if is_fail_closed_enabled():
                self.record_enforcement_unavailable_503(tenant_id)
                raise EnforcementUnavailableError(f"Redis rate-limit pipeline failed: {exc}") from exc
            return True, 0

    def check_rate_limits(
        self,
        public_key: str,
        client_ip: str,
        session_id: str,
        key_limit: Optional[int] = None,
        ip_limit: Optional[int] = None,
        session_limit: Optional[int] = None,
        tenant_id: Optional[int] = None,
    ) -> Tuple[bool, int]:
        k_limit = key_limit if key_limit is not None else self.key_limit
        i_limit = ip_limit if ip_limit is not None else self.ip_limit
        s_limit = session_limit if session_limit is not None else self.session_limit

        if time.time() - self._last_cleanup > 60:
            self.cleanup_idle_buckets(ttl_seconds=600)

        if self.redis_client is None:
            if is_fail_closed_enabled():
                self.record_enforcement_unavailable_503(tenant_id)
                raise EnforcementUnavailableError("Distributed rate-limiter backend is unavailable")

            key_bucket = self._get_or_create_bucket(
                self._key_buckets, public_key, capacity=k_limit, fill_rate=k_limit / 60.0
            )
            ok, retry = key_bucket.consume(1)
            if not ok:
                self.record_rate_limit_429(tenant_id)
                return False, retry

            ip_bucket = self._get_or_create_bucket(
                self._ip_buckets, client_ip, capacity=i_limit, fill_rate=i_limit / 60.0
            )
            ok, retry = ip_bucket.consume(1)
            if not ok:
                self.record_rate_limit_429(tenant_id)
                return False, retry

            session_bucket = self._get_or_create_bucket(
                self._session_buckets, session_id, capacity=s_limit, fill_rate=s_limit / 60.0
            )
            ok, retry = session_bucket.consume(1)
            if not ok:
                self.record_rate_limit_429(tenant_id)
                return False, retry

            return True, 0

        ok, retry = self._check_redis_limit(f"widget_rl:key:{public_key}", k_limit, 60, tenant_id=tenant_id)
        if not ok:
            self.record_rate_limit_429(tenant_id)
            return False, retry
        ok, retry = self._check_redis_limit(f"widget_rl:ip:{client_ip}", i_limit, 60, tenant_id=tenant_id)
        if not ok:
            self.record_rate_limit_429(tenant_id)
            return False, retry
        ok, retry = self._check_redis_limit(f"widget_rl:sess:{session_id}", s_limit, 60, tenant_id=tenant_id)
        if not ok:
            self.record_rate_limit_429(tenant_id)
            return False, retry
        return True, 0

    def check_session_handshake_rate_limits(
        self,
        public_key: str,
        client_ip: str,
        key_limit: Optional[int] = None,
        ip_limit: Optional[int] = None,
        tenant_id: Optional[int] = None,
    ) -> Tuple[bool, int]:
        k_limit = key_limit or self.key_limit
        i_limit = ip_limit or self.ip_limit

        self._prune_inactive_buckets()

        if self.redis_client is None:
            if is_fail_closed_enabled():
                self.record_enforcement_unavailable_503(tenant_id)
                raise EnforcementUnavailableError("Distributed rate-limiter backend is unavailable")

            key_bucket = self._get_or_create_bucket(
                self._key_buckets, f"hs_key_{public_key}", capacity=k_limit, fill_rate=k_limit / 60.0
            )
            ok, retry = key_bucket.consume(1)
            if not ok:
                self.record_rate_limit_429(tenant_id)
                return False, retry

            ip_bucket = self._get_or_create_bucket(
                self._ip_buckets, f"hs_ip_{client_ip}", capacity=i_limit, fill_rate=i_limit / 60.0
            )
            ok, retry = ip_bucket.consume(1)
            if not ok:
                self.record_rate_limit_429(tenant_id)
                return False, retry

            return True, 0

        ok, retry = self._check_redis_limit(f"widget_rl:handshake:key:{public_key}", k_limit, 60, tenant_id=tenant_id)
        if not ok:
            self.record_rate_limit_429(tenant_id)
            return False, retry
        ok, retry = self._check_redis_limit(f"widget_rl:handshake:ip:{client_ip}", i_limit, 60, tenant_id=tenant_id)
        if not ok:
            self.record_rate_limit_429(tenant_id)
            return False, retry
        return True, 0

    # ------------------------------------------------------------------
    # Lease-isolated Concurrent Stream Slots (NR-3.1-B)
    # ------------------------------------------------------------------

    def _prune_expired_inmem_leases(self, public_key: str, now: float) -> Dict[str, float]:
        leases = self._stream_leases.setdefault(public_key, {})
        expired = [lid for lid, exp in leases.items() if exp <= now]
        for lid in expired:
            del leases[lid]
        self._active_streams[public_key] = len(leases)
        return leases

    def acquire_stream_lease(
        self,
        public_key: str,
        max_concurrent: Optional[int] = None,
        ttl_seconds: int = 120,
        *,
        tenant_id: Optional[int] = None,
    ) -> Optional[str]:
        """Acquire a unique bounded-TTL streaming lease; returns lease_id or None if at capacity."""
        max_streams = max_concurrent if max_concurrent is not None else self.max_concurrent_streams
        ttl = min(max(5, int(ttl_seconds)), self.MAX_LEASE_TTL_SECONDS)
        now = time.time()
        lease_id = secrets.token_hex(12)
        expires_at = now + ttl

        if self.redis_client is not None:
            eval_fn = getattr(self.redis_client, "eval", None)
            if callable(eval_fn):
                try:
                    res = eval_fn(
                        _LEASE_ACQUIRE_LUA,
                        1,
                        f"widget_stream_leases:{public_key}",
                        now,
                        max_streams,
                        lease_id,
                        expires_at,
                        ttl,
                    )
                    if isinstance(res, int):
                        if res == 1:
                            return lease_id
                        self.record_rate_limit_429(tenant_id)
                        return None
                except Exception as exc:
                    if is_fail_closed_enabled():
                        self.record_enforcement_unavailable_503(tenant_id)
                        raise EnforcementUnavailableError(f"Redis stream lease acquire failed: {exc}") from exc
        elif is_fail_closed_enabled():
            self.record_enforcement_unavailable_503(tenant_id)
            raise EnforcementUnavailableError("Distributed stream lease backend is unavailable")

        with self._lock:
            leases = self._prune_expired_inmem_leases(public_key, now)
            if len(leases) >= max_streams:
                self.record_rate_limit_429(tenant_id)
                return None
            leases[lease_id] = expires_at
            self._active_streams[public_key] = len(leases)
            return lease_id

    def renew_stream_lease(
        self,
        public_key: str,
        lease_id: str,
        ttl_seconds: int = 120,
        *,
        tenant_id: Optional[int] = None,
    ) -> bool:
        """Renew an existing non-expired streaming lease with bounded TTL."""
        if not lease_id:
            return False
        ttl = min(max(5, int(ttl_seconds)), self.MAX_LEASE_TTL_SECONDS)
        now = time.time()
        new_expires_at = now + ttl

        if self.redis_client is not None:
            eval_fn = getattr(self.redis_client, "eval", None)
            if callable(eval_fn):
                try:
                    res = eval_fn(
                        _LEASE_RENEW_LUA,
                        1,
                        f"widget_stream_leases:{public_key}",
                        now,
                        lease_id,
                        new_expires_at,
                        ttl,
                    )
                    if isinstance(res, int):
                        return res == 1
                except Exception as exc:
                    if is_fail_closed_enabled():
                        self.record_enforcement_unavailable_503(tenant_id)
                        raise EnforcementUnavailableError(f"Redis stream lease renew failed: {exc}") from exc

        with self._lock:
            leases = self._prune_expired_inmem_leases(public_key, now)
            if lease_id not in leases:
                return False
            leases[lease_id] = new_expires_at
            return True

    def release_stream_lease(self, public_key: str, lease_id: Optional[str]) -> bool:
        """Release ONLY the specified lease_id; a caller cannot release another request's lease."""
        if not lease_id:
            return False

        if self.redis_client is not None:
            zrem_fn = getattr(self.redis_client, "zrem", None)
            if callable(zrem_fn):
                try:
                    removed = zrem_fn(f"widget_stream_leases:{public_key}", lease_id)
                    if isinstance(removed, int):
                        return removed > 0
                except Exception:
                    pass

        now = time.time()
        with self._lock:
            leases = self._prune_expired_inmem_leases(public_key, now)
            removed = leases.pop(lease_id, None) is not None
            self._active_streams[public_key] = len(leases)
            return removed

    def active_stream_lease_count(self) -> int:
        now = time.time()
        with self._lock:
            total = 0
            for key in list(self._stream_leases.keys()):
                leases = self._prune_expired_inmem_leases(key, now)
                total += len(leases)
            return total

    # ------------------------------------------------------------------
    # Backward-compatible legacy stream slot wrappers
    # ------------------------------------------------------------------

    def acquire_stream(self, public_key: str, max_concurrent: Optional[int] = None) -> bool:
        """
        Attempts to acquire a concurrent streaming slot for the widget key.
        Returns True if acquired, False if limit exceeded.
        """
        max_streams = max_concurrent if max_concurrent is not None else self.max_concurrent_streams

        if self.redis_client:
            try:
                cur = self.redis_client.incr(f"widget_streams:{public_key}")
                # SEC-06: set 120s TTL with refresh so crashed worker cannot leak slots
                self.redis_client.expire(f"widget_streams:{public_key}", 120)
                if cur > max_streams:
                    self.redis_client.decr(f"widget_streams:{public_key}")
                    return False
                return True
            except Exception:
                pass

        with self._lock:
            current = self._active_streams.get(public_key, 0)
            if current >= max_streams:
                return False
            self._active_streams[public_key] = current + 1
            return True

    def release_stream(self, public_key: str) -> None:
        """
        Releases an active streaming slot for the widget key.
        """
        if self.redis_client:
            try:
                cur = self.redis_client.decr(f"widget_streams:{public_key}")
                if cur <= 0:
                    self.redis_client.delete(f"widget_streams:{public_key}")
                else:
                    self.redis_client.expire(f"widget_streams:{public_key}", 120)
                return
            except Exception:
                pass

        with self._lock:
            current = self._active_streams.get(public_key, 0)
            if current > 0:
                self._active_streams[public_key] = current - 1


# Global singleton instance
widget_limiter = WidgetRateLimiter()
