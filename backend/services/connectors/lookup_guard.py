"""3-strike anti-enumeration lockout guard for public order lookups (FE-3)."""
from __future__ import annotations

import os
import threading
import time
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

import models


class LookupGuard:
    """Tracks failed order verification attempts across session, (widget_key, IP), and order_number."""

    def __init__(self, max_attempts: int = 3, lockout_seconds: int = 900) -> None:
        self.max_attempts = max_attempts
        self.lockout_seconds = lockout_seconds
        self._lock = threading.Lock()
        self._counts: Dict[str, tuple[int, float]] = {}
        self._redis_client: Any = None
        redis_url = os.getenv("REDIS_URL", "").strip()
        if redis_url:
            try:
                import redis
                client = redis.from_url(redis_url, decode_responses=True)
                client.ping()
                self._redis_client = client
            except Exception:
                self._redis_client = None

    @staticmethod
    def mask_order_number(order_number: Optional[str]) -> str:
        norm = str(order_number or "").strip().lstrip("#")
        if len(norm) <= 2:
            return "#**"
        return f"#***{norm[-2:]}"

    @staticmethod
    def _keys(
        *,
        tenant_id: int,
        widget_key_id: int,
        client_ip: str,
        session_id: str,
        order_number: Optional[str],
    ) -> List[str]:
        keys = [
            f"lookup_guard:session:{session_id}",
            f"lookup_guard:key_ip:{widget_key_id}:{client_ip}",
        ]
        norm_order = str(order_number or "").strip().lstrip("#")
        if norm_order:
            keys.append(f"lookup_guard:order:{tenant_id}:{norm_order}")
        return keys

    def _get_count(self, key: str) -> int:
        if self._redis_client is not None:
            try:
                val = self._redis_client.get(key)
                return int(val or 0)
            except Exception:
                pass
        with self._lock:
            entry = self._counts.get(key)
            if not entry:
                return 0
            count, expires_at = entry
            if time.time() > expires_at:
                self._counts.pop(key, None)
                return 0
            return count

    def _incr_key(self, key: str) -> int:
        if self._redis_client is not None:
            try:
                pipe = self._redis_client.pipeline()
                pipe.incr(key)
                pipe.expire(key, self.lockout_seconds)
                res = pipe.execute()
                return int(res[0])
            except Exception:
                pass
        with self._lock:
            now = time.time()
            entry = self._counts.get(key)
            if not entry or now > entry[1]:
                new_count = 1
            else:
                new_count = entry[0] + 1
            self._counts[key] = (new_count, now + self.lockout_seconds)
            return new_count

    def _clear_key(self, key: str) -> None:
        if self._redis_client is not None:
            try:
                self._redis_client.delete(key)
                return
            except Exception:
                pass
        with self._lock:
            self._counts.pop(key, None)

    def is_locked(
        self,
        *,
        tenant_id: int,
        widget_key_id: int,
        client_ip: str,
        session_id: str,
        order_number: Optional[str] = None,
    ) -> bool:
        for key in self._keys(
            tenant_id=tenant_id,
            widget_key_id=widget_key_id,
            client_ip=client_ip,
            session_id=session_id,
            order_number=order_number,
        ):
            if self._get_count(key) >= self.max_attempts:
                return True
        return False

    def record_failure(
        self,
        db: Session,
        *,
        tenant_id: int,
        widget_key_id: int,
        client_ip: str,
        session_id: str,
        order_number: Optional[str] = None,
    ) -> bool:
        keys = self._keys(
            tenant_id=tenant_id,
            widget_key_id=widget_key_id,
            client_ip=client_ip,
            session_id=session_id,
            order_number=order_number,
        )
        max_seen = 0
        for key in keys:
            c = self._incr_key(key)
            if c > max_seen:
                max_seen = c

        locked = max_seen >= self.max_attempts
        masked_order = self.mask_order_number(order_number)
        db.add(
            models.AuditLog(
                tenant_id=tenant_id,
                action="connector.lookup_locked" if locked else "connector.lookup_failed",
                ip_address=client_ip,
                details={
                    "widget_key_id": widget_key_id,
                    "order_masked": masked_order,
                    "attempts": max_seen,
                },
            )
        )
        db.commit()
        return locked

    def reset_on_success(
        self,
        *,
        tenant_id: int,
        widget_key_id: int,
        client_ip: str,
        session_id: str,
        order_number: Optional[str] = None,
    ) -> None:
        for key in self._keys(
            tenant_id=tenant_id,
            widget_key_id=widget_key_id,
            client_ip=client_ip,
            session_id=session_id,
            order_number=order_number,
        ):
            self._clear_key(key)


default_lookup_guard = LookupGuard()
