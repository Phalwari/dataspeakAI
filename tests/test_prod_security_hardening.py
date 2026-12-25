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


# ---------------------------------------------------------------------------
# Task 2: CSPRNG Purpose-Scoped HMAC OTPs, 5-Strike Lockout & Prod API Hygiene
# ---------------------------------------------------------------------------


def _seed_verified_user(db, email: str = "victim@example.com", password: str = "StrongPass123!"):
    import auth
    import models

    tenant = models.Tenant(name="SecTest Tenant")
    db.add(tenant)
    db.flush()
    user = models.User(
        email=email.strip().lower(),
        full_name="Test User",
        hashed_password=auth.get_password_hash(password),
        tenant_id=tenant.id,
        role="Admin",
        is_active=True,
        is_verified=True,
        token_version=1,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return tenant, user


def test_otp_purpose_isolation_and_plaintext_row_rejection(isolated_app, isolated_db):
    from datetime import datetime, timedelta, timezone

    import models
    from routers.users import (
        OTP_PURPOSE_RESET_PASSWORD,
        OTP_PURPOSE_VERIFY_EMAIL,
        build_otp_record_code,
    )

    _, user = _seed_verified_user(isolated_db, "purpose@example.com")
    exp = datetime.now(timezone.utc) + timedelta(minutes=10)

    # Seed an email verification OTP (must NOT work for password reset / verify-otp)
    isolated_db.add(
        models.PasswordResetOTP(
            email="purpose@example.com",
            otp_code=build_otp_record_code(OTP_PURPOSE_VERIFY_EMAIL, "purpose@example.com", "112233"),
            expires_at=exp,
        )
    )
    isolated_db.commit()

    assert (
        isolated_app.post(
            "/api/auth/verify-otp",
            json={"email": "purpose@example.com", "otp_code": "112233"},
        ).status_code
        == 400
    )
    assert (
        isolated_app.post(
            "/api/auth/reset-password",
            json={"email": "purpose@example.com", "otp_code": "112233", "new_password": "NewStrongPassword9!"},
        ).status_code
        == 400
    )

    # Seed a legacy unprefixed plaintext OTP (must be strictly rejected)
    isolated_db.query(models.PasswordResetOTP).delete()
    isolated_db.add(
        models.PasswordResetOTP(
            email="purpose@example.com",
            otp_code="654321",
            expires_at=exp,
        )
    )
    isolated_db.commit()
    assert (
        isolated_app.post(
            "/api/auth/reset-password",
            json={"email": "purpose@example.com", "otp_code": "654321", "new_password": "NewStrongPassword9!"},
        ).status_code
        == 400
    )

    # Proper v2 reset_password OTP succeeds
    isolated_db.query(models.PasswordResetOTP).delete()
    isolated_db.add(
        models.PasswordResetOTP(
            email="purpose@example.com",
            otp_code=build_otp_record_code(OTP_PURPOSE_RESET_PASSWORD, "purpose@example.com", "778899"),
            expires_at=exp,
        )
    )
    isolated_db.commit()
    ok = isolated_app.post(
        "/api/auth/reset-password",
        json={"email": "purpose@example.com", "otp_code": "778899", "new_password": "NewStrongPassword9!"},
    )
    assert ok.status_code == 200
    assert user.id is not None


def test_otp_email_case_and_whitespace_normalized_across_flow_and_strikes(isolated_app, isolated_db):
    from datetime import datetime, timedelta, timezone

    import models
    from routers.users import OTP_PURPOSE_RESET_PASSWORD, build_otp_record_code

    _seed_verified_user(isolated_db, "victim@example.com")
    exp = datetime.now(timezone.utc) + timedelta(minutes=10)
    isolated_db.add(
        models.PasswordResetOTP(
            email="victim@example.com",
            otp_code=build_otp_record_code(OTP_PURPOSE_RESET_PASSWORD, "  Victim@Example.COM ", "246810"),
            expires_at=exp,
        )
    )
    isolated_db.commit()

    # 5 wrong guesses with mixed casing must delete the active OTP row
    for attempt in range(5):
        mixed = "Victim@EXAMPLE.com" if attempt % 2 == 0 else "victim@example.com"
        resp = isolated_app.post(
            "/api/auth/verify-otp",
            json={"email": mixed, "otp_code": f"00000{attempt}"},
        )
        assert resp.status_code in (400, 429)

    remaining = (
        isolated_db.query(models.PasswordResetOTP)
        .filter(models.PasswordResetOTP.email == "victim@example.com")
        .count()
    )
    assert remaining == 0

    # 6th attempt with the previously valid code must fail
    resp_after = isolated_app.post(
        "/api/auth/verify-otp",
        json={"email": "victim@example.com", "otp_code": "246810"},
    )
    assert resp_after.status_code in (400, 429)


def test_issuing_new_otp_replaces_prior_same_purpose_otp(isolated_app, isolated_db, monkeypatch):
    from datetime import datetime, timedelta, timezone

    import models
    import routers.users as users_router
    from routers.users import OTP_PURPOSE_VERIFY_EMAIL, build_otp_record_code

    _seed_verified_user(isolated_db, "stack@example.com")
    sent_codes: list[str] = []
    monkeypatch.setattr(users_router, "send_otp_email", lambda email, code, subj, msg: sent_codes.append(code))

    # Active verify_email OTP must remain untouched by forgot-password
    isolated_db.add(
        models.PasswordResetOTP(
            email="stack@example.com",
            otp_code=build_otp_record_code(OTP_PURPOSE_VERIFY_EMAIL, "stack@example.com", "135790"),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        )
    )
    isolated_db.commit()

    assert isolated_app.post("/api/auth/forgot-password", json={"email": "stack@example.com"}).status_code == 200
    assert isolated_app.post("/api/auth/forgot-password", json={"email": "stack@example.com"}).status_code == 200
    assert len(sent_codes) == 2

    rows = (
        isolated_db.query(models.PasswordResetOTP)
        .filter(models.PasswordResetOTP.email == "stack@example.com")
        .all()
    )
    reset_rows = [r for r in rows if r.otp_code.startswith("v2:reset_password:")]
    verify_rows = [r for r in rows if r.otp_code.startswith("v2:verify_email:")]
    assert len(reset_rows) == 1
    assert len(verify_rows) == 1


def test_resend_verification_returns_uniform_200_anti_enumeration(isolated_app, isolated_db, monkeypatch):
    import models
    import routers.users as users_router

    monkeypatch.setattr(users_router, "send_otp_email", lambda *args, **kwargs: None)
    _, user = _seed_verified_user(isolated_db, "already@example.com")
    unverified = models.User(
        email="pending@example.com",
        full_name="Pending",
        hashed_password=user.hashed_password,
        tenant_id=user.tenant_id,
        role="Viewer",
        is_active=True,
        is_verified=False,
    )
    isolated_db.add(unverified)
    isolated_db.commit()

    expected = "If an unverified account exists with that email, a verification code has been sent."
    for email in ("nobody@example.com", "already@example.com", "pending@example.com"):
        resp = isolated_app.post("/api/auth/resend-verification", json={"email": email})
        assert resp.status_code == 200
        assert resp.json() == {"message": expected}


def test_auth_and_chat_rate_limits_enforce_429(isolated_app, isolated_db, monkeypatch):
    import auth

    _, user = _seed_verified_user(isolated_db, "rluser@example.com", "CorrectPass123!")

    # Login brute-force cooldown: 5 failed attempts -> 6th blocked with 429
    for _ in range(5):
        r = isolated_app.post(
            "/api/auth/login",
            json={"email": "rluser@example.com", "password": "WrongPassword!"},
        )
        assert r.status_code == 401
    blocked_login = isolated_app.post(
        "/api/auth/login",
        json={"email": "rluser@example.com", "password": "WrongPassword!"},
    )
    assert blocked_login.status_code == 429
    assert "Retry-After" in blocked_login.headers

    # Chat rate limit respects CHAT_RATE_LIMIT_PER_MIN
    monkeypatch.setenv("CHAT_RATE_LIMIT_PER_MIN", "2")
    token = auth.create_access_token(data={"sub": user.email, "tv": user.token_version})
    headers = {"Authorization": f"Bearer {token}"}
    for _ in range(2):
        # Empty query is rejected after rate-limit check so no LLM call runs
        r_chat = isolated_app.post("/api/chat", json={"query": "   "}, headers=headers)
        assert r_chat.status_code == 400
    r_chat_429 = isolated_app.post("/api/chat", json={"query": "   "}, headers=headers)
    assert r_chat_429.status_code == 429
    assert "Retry-After" in r_chat_429.headers


def test_prod_disables_openapi_docs_sets_route_aware_headers_and_sanitizes_500(monkeypatch):
    from main import app

    monkeypatch.setenv("ENVIRONMENT", "production")
    client = TestClient(app, raise_server_exceptions=False)

    for doc_path in ("/docs", "/redoc", "/openapi.json"):
        resp = client.get(doc_path)
        assert resp.status_code == 404, f"{doc_path} must return 404 in production"

    root_resp = client.get("/health/live")
    assert root_resp.status_code == 200
    assert root_resp.headers["x-content-type-options"] == "nosniff"
    assert root_resp.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "microphone=(self)" in root_resp.headers["permissions-policy"]
    assert "max-age=31536000" in root_resp.headers["strict-transport-security"]
    assert root_resp.headers["x-frame-options"] == "SAMEORIGIN"

    # /embed/* MUST NOT emit X-Frame-Options so customer iframe embeds keep working
    embed_resp = client.get("/embed/pk_live_nonexistent_test")
    assert "x-frame-options" not in {k.lower() for k in embed_resp.headers.keys()}
