"""Bounded SQLAlchemy engine cache for tenant database connections."""

from collections import OrderedDict
import hashlib
import json
import threading
import time
from typing import Any, Mapping

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

_ENGINE_CACHE_LIMIT = 32
_engine_cache: OrderedDict[str, Engine] = OrderedDict()
_engine_url_fingerprints: dict[str, str] = {}
_engine_created_at: dict[str, float] = {}
_engine_conn_ids: dict[str, int] = {}
_lock = threading.RLock()


def _url_fingerprint(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def _cache_key(url: str, connect_args: Mapping[str, Any] | None = None) -> str:
    """Hash credentials and options so cache keys never retain connection URLs."""
    material = json.dumps(connect_args or {}, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(f"{url}\0{material}".encode("utf-8")).hexdigest()


def get_engine(
    url: str,
    connect_args: Mapping[str, Any] | None = None,
    connection_id: int | None = None,
    ttl_seconds: float = 300.0,
) -> Engine:
    key = _cache_key(url, connect_args)
    now = time.monotonic()
    stale_engine: Engine | None = None
    with _lock:
        if url in _engine_cache:
            engine = _engine_cache[url]
            active_key = url
        else:
            engine = _engine_cache.get(key)
            active_key = key
        if engine is not None:
            created = _engine_created_at.get(active_key, now)
            if ttl_seconds > 0 and (now - created) > ttl_seconds:
                stale_engine = _engine_cache.pop(active_key, None)
                _engine_url_fingerprints.pop(active_key, None)
                _engine_created_at.pop(active_key, None)
                _engine_conn_ids.pop(active_key, None)
                engine = None
            else:
                if active_key in _engine_cache:
                    _engine_cache.move_to_end(active_key)
                if connection_id is not None:
                    _engine_conn_ids[active_key] = connection_id
                return engine

    if stale_engine is not None:
        stale_engine.dispose()

    options: dict[str, Any] = {
        "pool_pre_ping": True,
        "pool_recycle": 1800,
        "connect_args": dict(connect_args or {}),
    }
    if url.startswith("sqlite"):
        from urllib.parse import unquote
        unquoted = unquote(url).lower()
        is_memory = ":memory:" in url or ":memory:" in unquoted or url.rstrip("/") in {
            "sqlite:", "sqlite+pysqlite:"
        }
        if not is_memory:
            options.update({"pool_size": 2, "max_overflow": 3, "pool_timeout": 10})
        options["connect_args"].setdefault("check_same_thread", False)
        options["connect_args"].setdefault("timeout", 10.0)
    else:
        options.update({"pool_size": 2, "max_overflow": 3, "pool_timeout": 10})

    engine = create_engine(url, **options)
    evicted_engine: Engine | None = None
    with _lock:
        _engine_cache[key] = engine
        _engine_url_fingerprints[key] = _url_fingerprint(url)
        _engine_created_at[key] = time.monotonic()
        if connection_id is not None:
            _engine_conn_ids[key] = connection_id
        if len(_engine_cache) > _ENGINE_CACHE_LIMIT:
            evicted_key, evicted_engine = _engine_cache.popitem(last=False)
            _engine_url_fingerprints.pop(evicted_key, None)
            _engine_created_at.pop(evicted_key, None)
            _engine_conn_ids.pop(evicted_key, None)
    if evicted_engine is not None:
        evicted_engine.dispose()
    return engine


def evict_connection_engines(connection_id: int) -> int:
    """Dispose and remove all cached engines associated with connection_id."""
    with _lock:
        keys = [key for key, cid in _engine_conn_ids.items() if cid == connection_id]
        engines = [_engine_cache.pop(key) for key in keys if key in _engine_cache]
        for key in keys:
            _engine_url_fingerprints.pop(key, None)
            _engine_created_at.pop(key, None)
            _engine_conn_ids.pop(key, None)
    for engine in engines:
        engine.dispose()
    return len(engines)


def invalidate_engine(url: str, connect_args: Mapping[str, Any] | None = None) -> bool:
    """Remove and dispose one cached engine after credentials/connection changes."""
    with _lock:
        if connect_args is not None:
            keys = [_cache_key(url, connect_args)]
        else:
            fingerprint = _url_fingerprint(url)
            keys = [key for key, value in _engine_url_fingerprints.items() if value == fingerprint]
        engines = [_engine_cache.pop(key) for key in keys if key in _engine_cache]
        for key in keys:
            _engine_url_fingerprints.pop(key, None)
            _engine_created_at.pop(key, None)
            _engine_conn_ids.pop(key, None)
    for engine in engines:
        engine.dispose()
    return bool(engines)


def clear_engine_cache() -> None:
    """Dispose all cached engines; intended for controlled shutdown and tests."""
    with _lock:
        engines = list(_engine_cache.values())
        _engine_cache.clear()
        _engine_url_fingerprints.clear()
        _engine_created_at.clear()
        _engine_conn_ids.clear()
    for engine in engines:
        engine.dispose()
