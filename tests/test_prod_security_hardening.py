"""Comprehensive production security, malware disarming, and hygiene tests (SEC-PROD-1)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.datastructures import Address, Headers

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _mock_request(host: str, headers_dict: dict[str, str] | None = None):
    return SimpleNamespace(
        client=Address(host, 12345) if host is not None else None,
        headers=Headers(headers_dict or {}),
    )


# ---------------------------------------------------------------------------
# Task 1: Verified Two-Hop Client IP Extraction & Shared ApiRateLimiter
# ---------------------------------------------------------------------------


def test_extract_client_ip_handles_ipv6_and_ipv4_with_port(monkeypatch):
    from services.client_ip import extract_client_ip

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("TRUSTED_PROXIES", "127.0.0.1,::1,172.16.0.0/12")

    # IPv6 visitor forwarded by Docker bridge gateway 172.18.0.1
    req_v6 = _mock_request("172.18.0.1", {"x-forwarded-for": "2606:4700::1234"})
    assert extract_client_ip(req_v6) == "2606:4700::1234"

    # IPv4:port entry forwarded by trusted Docker bridge gateway
    req_port = _mock_request("172.18.0.1", {"x-forwarded-for": "203.0.113.9:54321"})
    assert extract_client_ip(req_port) == "203.0.113.9"

    # X-Real-IP fallback when X-Forwarded-For is absent from trusted proxy
    req_real = _mock_request("172.18.0.1", {"x-real-ip": "198.51.100.44"})
    assert extract_client_ip(req_real) == "198.51.100.44"

    # Untrusted peer cannot spoof X-Forwarded-For or X-Real-IP
    req_spoof = _mock_request(
        "198.51.100.77",
        {"x-forwarded-for": "1.2.3.4", "x-real-ip": "5.6.7.8"},
    )
    assert extract_client_ip(req_spoof) == "198.51.100.77"

    # "testclient" literal must NEVER be trusted when ENVIRONMENT=production
    monkeypatch.setenv("TRUSTED_PROXIES", "testclient,127.0.0.1")
    req_tc_prod = _mock_request("testclient", {"x-forwarded-for": "203.0.113.55"})
    assert extract_client_ip(req_tc_prod) == "testclient"

    # "testclient" literal IS honored when explicitly configured outside production
    monkeypatch.setenv("ENVIRONMENT", "test")
    assert extract_client_ip(req_tc_prod) == "203.0.113.55"


def test_public_tools_ignores_spoofed_xff_when_peer_untrusted(monkeypatch):
    from main import app
    from routers.public_tools import RATE_LIMIT_MAX_REQUESTS, reset_public_tool_rate_limits

    monkeypatch.delenv("TRUSTED_PROXIES", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "production")
    reset_public_tool_rate_limits()

    client = TestClient(app)
    payload = {"sql": "SELECT id FROM users LIMIT 5", "dialect": "postgres"}

    for idx in range(RATE_LIMIT_MAX_REQUESTS):
        resp = client.post(
            "/api/public/tools/sql-safety-check",
            json=payload,
            headers={"X-Forwarded-For": f"203.0.113.{idx + 1}"},
        )
        assert resp.status_code == 200, f"Unexpected status on request {idx + 1}: {resp.status_code}"

    # Rotating X-Forwarded-For from an untrusted peer must still hit 429
    blocked = client.post(
        "/api/public/tools/sql-safety-check",
        json=payload,
        headers={"X-Forwarded-For": "198.51.100.250"},
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_api_rate_limiter_enforces_429_retry_after_and_redis_fallback(monkeypatch):
    from services.api_rate_limiter import ApiRateLimiter

    limiter = ApiRateLimiter()
    limiter.reset()
    limiter.check_or_raise("auth_login", "198.51.100.1", limit=2, window_seconds=60)
    limiter.check_or_raise("auth_login", "198.51.100.1", limit=2, window_seconds=60)

    with pytest.raises(HTTPException) as exc_info:
        limiter.check_or_raise("auth_login", "198.51.100.1", limit=2, window_seconds=60)
    assert exc_info.value.status_code == 429
    assert int(exc_info.value.headers["Retry-After"]) >= 1

    # Failure counter helpers
    assert limiter.record_failure("otp_fail", "reset_password:a@b.com", window_seconds=600) == 1
    assert limiter.record_failure("otp_fail", "reset_password:a@b.com", window_seconds=600) == 2
    assert limiter.get_failures("otp_fail", "reset_password:a@b.com") == 2
    limiter.clear_failures("otp_fail", "reset_password:a@b.com")
    assert limiter.get_failures("otp_fail", "reset_password:a@b.com") == 0

    # Simulate Redis outage: must degrade gracefully to in-memory limiter (never 503)
    class _BrokenRedis:
        def pipeline(self):
            raise ConnectionError("redis down")

        def incr(self, *args, **kwargs):
            raise ConnectionError("redis down")

        def get(self, *args, **kwargs):
            raise ConnectionError("redis down")

        def delete(self, *args, **kwargs):
            raise ConnectionError("redis down")

    limiter.redis_client = _BrokenRedis()
    limiter.reset()
    limiter.check_or_raise("fallback_bucket", "user:1", limit=1, window_seconds=60)
    with pytest.raises(HTTPException) as exc_fb:
        limiter.check_or_raise("fallback_bucket", "user:1", limit=1, window_seconds=60)
    assert exc_fb.value.status_code == 429

    # Bounded LRU eviction check
    limiter.MAX_TRACKED_KEYS = 3
    limiter.reset()
    for i in range(6):
        limiter.check_or_raise("lru", f"ip:{i}", limit=5, window_seconds=60)
    assert len(limiter._hits) <= 3

    # Kill-switch disables throttling cleanly
    monkeypatch.setenv("API_RATE_LIMIT_ENABLED", "false")
    limiter.check_or_raise("fallback_bucket", "user:1", limit=1, window_seconds=60)
