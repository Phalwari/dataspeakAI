import os
import sys
import uuid
import pytest

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from services.widget_rate_limiter import WidgetRateLimiter


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_DATABASE_TESTS") != "1",
    reason="Live Redis integration: set RUN_LIVE_DATABASE_TESTS=1",
)
def test_redis_live_connectivity_and_rate_limiter():
    """Verify WidgetRateLimiter connects to live Redis and enforces rate limits and stream leases."""
    limiter = WidgetRateLimiter()
    assert limiter.is_redis_healthy() is True

    key = f"pk_live_ci_{uuid.uuid4().hex[:12]}"
    allowed1, _ = limiter.check_rate_limits(
        public_key=key,
        client_ip="127.0.0.1",
        session_id="sess-ci-1",
        key_limit=2,
        ip_limit=10,
        session_limit=10,
    )
    allowed2, _ = limiter.check_rate_limits(
        public_key=key,
        client_ip="127.0.0.1",
        session_id="sess-ci-1",
        key_limit=2,
        ip_limit=10,
        session_limit=10,
    )
    allowed3, retry_after = limiter.check_rate_limits(
        public_key=key,
        client_ip="127.0.0.1",
        session_id="sess-ci-1",
        key_limit=2,
        ip_limit=10,
        session_limit=10,
    )
    assert allowed1 is True
    assert allowed2 is True
    assert allowed3 is False
    assert retry_after >= 1

    lease_id = limiter.acquire_stream_lease(key, max_concurrent=1, ttl_seconds=30)
    assert lease_id is not None
    assert limiter.acquire_stream_lease(key, max_concurrent=1, ttl_seconds=30) is None
    assert limiter.renew_stream_lease(key, lease_id, ttl_seconds=30) is True
    assert limiter.release_stream_lease(key, lease_id) is True
