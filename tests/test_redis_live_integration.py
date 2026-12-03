import os
import subprocess
import sys
import uuid
import pytest


def test_conftest_preserves_live_env_when_enabled():
    """Verify tests/conftest.py preserves ALLOW_PRIVATE_DB_HOSTS and REDIS_URL when RUN_LIVE_DATABASE_TESTS=1."""
    env_live = os.environ.copy()
    env_live["RUN_LIVE_DATABASE_TESTS"] = "1"
    env_live["ALLOW_PRIVATE_DB_HOSTS"] = "true"
    env_live["REDIS_URL"] = "redis://localhost:6379/0"
    res = subprocess.run(
        [sys.executable, "-c", "import os, sys; sys.path.insert(0, 'tests'); import conftest; assert os.environ['ALLOW_PRIVATE_DB_HOSTS'] == 'true'; assert os.environ['REDIS_URL'] == 'redis://localhost:6379/0'"],
        env=env_live,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr

    env_default = os.environ.copy()
    env_default["RUN_LIVE_DATABASE_TESTS"] = "0"
    env_default["ALLOW_PRIVATE_DB_HOSTS"] = "true"
    env_default["REDIS_URL"] = "redis://localhost:6379/0"
    res_def = subprocess.run(
        [sys.executable, "-c", "import os, sys; sys.path.insert(0, 'tests'); import conftest; assert os.environ['ALLOW_PRIVATE_DB_HOSTS'] == 'false'; assert os.environ['REDIS_URL'] == ''"],
        env=env_default,
        capture_output=True,
        text=True,
    )
    assert res_def.returncode == 0, res_def.stderr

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
