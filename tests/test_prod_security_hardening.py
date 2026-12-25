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


# ---------------------------------------------------------------------------
# Task 3: Zero-RAM Malware Disarming, Bomb/Active-Content Guards & Safe CSV/Image
# ---------------------------------------------------------------------------


def _make_xlsx_bytes(extra_entries: dict[str, bytes] | None = None) -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>',
        )
        zf.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"/>')
        zf.writestr(
            "xl/sharedStrings.xml",
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>hello</t></si></sst>',
        )
        for name, data in (extra_entries or {}).items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_dataset_upload_enforces_streaming_size_cap_and_rejects_xlsx_zip_macro_xxe_bombs(
    isolated_app, isolated_db, monkeypatch
):
    import auth

    _, user = _seed_verified_user(isolated_db, "ds_sec@example.com")
    token = auth.create_access_token(data={"sub": user.email, "tv": user.token_version})
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Streaming byte cap -> 413
    monkeypatch.setenv("MAX_DATASET_BYTES", "128")
    big_csv = b"a,b\n" + (b"1,2\n" * 100)
    r_big = isolated_app.post(
        "/api/files/upload-dataset",
        files={"file": ("big.csv", big_csv, "text/csv")},
        headers=headers,
    )
    assert r_big.status_code == 413
    monkeypatch.delenv("MAX_DATASET_BYTES", raising=False)

    # 2. XLSX zip bomb (>200:1 compression ratio on XML entry > 10MB uncompressed)
    bomb_bytes = _make_xlsx_bytes({"xl/worksheets/sheet1.xml": b"0" * (12 * 1024 * 1024)})
    r_bomb = isolated_app.post(
        "/api/files/upload-dataset",
        files={"file": ("bomb.xlsx", bomb_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=headers,
    )
    assert r_bomb.status_code == 400
    assert "ratio" in r_bomb.json()["detail"].lower() or "bomb" in r_bomb.json()["detail"].lower()

    # 3. XLSX macro rejection (vbaProject.bin)
    macro_bytes = _make_xlsx_bytes({"xl/vbaProject.bin": b"fake-vba-macro"})
    r_macro = isolated_app.post(
        "/api/files/upload-dataset",
        files={"file": ("macro.xlsx", macro_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=headers,
    )
    assert r_macro.status_code == 400
    assert "macro" in r_macro.json()["detail"].lower()

    # 4. XLSX XXE entity declaration rejection
    xxe_bytes = _make_xlsx_bytes(
        {"xl/workbook.xml": b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><workbook/>'}
    )
    r_xxe = isolated_app.post(
        "/api/files/upload-dataset",
        files={"file": ("xxe.xlsx", xxe_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=headers,
    )
    assert r_xxe.status_code == 400
    assert "entity" in r_xxe.json()["detail"].lower() or "doctype" in r_xxe.json()["detail"].lower()

    # 5. HTML masquerading as legacy .xls
    r_xls = isolated_app.post(
        "/api/files/upload-dataset",
        files={"file": ("fake.xls", b"<html><table><tr><td>1</td></tr></table></html>", "application/vnd.ms-excel")},
        headers=headers,
    )
    assert r_xls.status_code == 400


def test_large_shared_strings_xlsx_accepted_and_negative_numbers_preserved_on_csv_download(
    isolated_app, isolated_db, tmp_path
):
    import auth
    import services.upload_security as upload_security

    # Large benign sharedStrings.xml (not a bomb, valid XML) must pass inspection
    rng_text = " ".join(f"item{i}" for i in range(5000)).encode("utf-8")
    clean_xlsx = _make_xlsx_bytes({"xl/sharedStrings.xml": b"<sst>" + rng_text + b"</sst>"})
    xlsx_path = tmp_path / "clean.xlsx"
    xlsx_path.write_bytes(clean_xlsx)
    upload_security.inspect_tabular_upload_safety(str(xlsx_path), ".xlsx")

    # Neutralize dangerous formula prefixes while keeping valid signed numeric/currency/pct literals
    assert upload_security.neutralize_csv_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert upload_security.neutralize_csv_cell("+SUM(A1:A2)") == "'+SUM(A1:A2)"
    assert upload_security.neutralize_csv_cell("-2+3") == "'-2+3"
    assert upload_security.neutralize_csv_cell("@SUM(1,2)") == "'@SUM(1,2)"
    assert upload_security.neutralize_csv_cell("-42.5") == "-42.5"
    assert upload_security.neutralize_csv_cell("-$1,200.00") == "-$1,200.00"
    assert upload_security.neutralize_csv_cell("+12.5%") == "+12.5%"

    # End-to-end upload -> raw analytics data unquoted -> CSV download neutralized
    _, user = _seed_verified_user(isolated_db, "csv_safe@example.com")
    token = auth.create_access_token(data={"sub": user.email, "tv": user.token_version})
    headers = {"Authorization": f"Bearer {token}"}
    csv_body = (
        "note,amount,delta,raw_pct\n"
        "=1+1,-42.5,-$1,200.00,+12.5%\n"
        "\"@SUM(1,2)\",10.0,5.0,0.0%\n"
    ).replace("-$1,200.00", "\"-$1,200.00\"").encode("utf-8")
    up = isolated_app.post(
        "/api/files/upload-dataset",
        files={"file": ("ledger.csv", csv_body, "text/csv")},
        headers=headers,
    )
    assert up.status_code == 200
    ds_id = up.json()["id"]

    # Download neutralizes formulas & preserves signed numeric values
    dl = isolated_app.get(f"/api/files/datasets/{ds_id}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.headers.get("x-content-type-options") == "nosniff"
    text = dl.content.decode("utf-8")
    assert "'=1+1" in text
    assert "'@SUM(1,2)" in text
    assert "-42.5" in text
    assert "-$1,200.00" in text
    assert "+12.5%" in text


def test_dataframe_row_and_col_caps_prevent_oom(tmp_path, monkeypatch):
    from services.tabular_reader import TabularReadError, read_tabular_file

    csv_file = tmp_path / "wide.csv"
    csv_file.write_text("c1,c2,c3,c4\n1,2,3,4\n5,6,7,8\n9,10,11,12\n", encoding="utf-8")

    monkeypatch.setenv("MAX_DATASET_COLS", "3")
    with pytest.raises(TabularReadError, match="column"):
        read_tabular_file(str(csv_file), "csv")

    monkeypatch.delenv("MAX_DATASET_COLS", raising=False)
    monkeypatch.setenv("MAX_DATASET_ROWS", "2")
    with pytest.raises(TabularReadError, match="row"):
        read_tabular_file(str(csv_file), "csv")


def test_pdf_with_javascript_or_launch_action_rejected_on_upload(isolated_app, isolated_db, monkeypatch):
    import auth

    _, user = _seed_verified_user(isolated_db, "pdf_sec@example.com")
    token = auth.create_access_token(data={"sub": user.email, "tv": user.token_version})
    headers = {"Authorization": f"Bearer {token}"}

    js_pdf = (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R /OpenAction << /S /JavaScript /JS (app.alert(1)) >> >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\n"
        b"trailer << /Root 1 0 R >>\n%%EOF\n"
    )
    resp_js = isolated_app.post(
        "/api/documents/upload",
        files={"file": ("evil.pdf", js_pdf, "application/pdf")},
        headers=headers,
    )
    assert resp_js.status_code == 400
    assert "active content" in resp_js.json()["detail"].lower() or "javascript" in resp_js.json()["detail"].lower()

    launch_pdf = (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R /OpenAction << /S /Launch /F (cmd.exe) >> >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\n"
        b"trailer << /Root 1 0 R >>\n%%EOF\n"
    )
    resp_launch = isolated_app.post(
        "/api/documents/upload",
        files={"file": ("launch.pdf", launch_pdf, "application/pdf")},
        headers=headers,
    )
    assert resp_launch.status_code == 400


def test_pdf_with_javascript_word_in_body_text_still_accepted(tmp_path):
    import fitz
    from services.upload_security import inspect_pdf_active_content

    pdf_path = tmp_path / "resume.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Experience: 5 years building JavaScript and TypeScript apps.")
    doc.save(str(pdf_path))
    doc.close()

    # Must NOT false-positive on normal prose mentioning "JavaScript"
    inspect_pdf_active_content(str(pdf_path))


def test_exif_rotated_jpeg_and_gif_avatar_reencode_cleanly_and_strip_polyglot_payload(isolated_app, isolated_db):
    import io
    from PIL import Image
    import auth

    _, user = _seed_verified_user(isolated_db, "avatar_sec@example.com")
    token = auth.create_access_token(data={"sub": user.email, "tv": user.token_version})
    headers = {"Authorization": f"Bearer {token}"}

    # 1. SVG strictly rejected
    r_svg = isolated_app.post(
        "/api/auth/upload-avatar",
        files={"file": ("xss.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "image/svg+xml")},
        headers=headers,
    )
    assert r_svg.status_code == 400

    # 2. PNG polyglot with trailing script payload must have trailing bytes stripped
    png_buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=(10, 20, 30)).save(png_buf, format="PNG")
    polyglot = png_buf.getvalue() + b"<script>alert('pwned')</script>"
    r_png = isolated_app.post(
        "/api/auth/upload-avatar",
        files={"file": ("poly.png", polyglot, "image/png")},
        headers=headers,
    )
    assert r_png.status_code == 200
    avatar_url = r_png.json()["avatar_url"]
    fetched = isolated_app.get(avatar_url)
    assert fetched.status_code == 200
    assert b"<script>" not in fetched.content
    assert fetched.headers.get("x-content-type-options") == "nosniff"
    assert "sandbox" in (fetched.headers.get("content-security-policy") or "")
    assert Image.open(io.BytesIO(fetched.content)).size == (8, 8)

    # 3. EXIF-rotated JPEG (Orientation=6 -> 90 deg CW: 10x4 becomes 4x10)
    jpg_buf = io.BytesIO()
    im = Image.new("RGB", (10, 4), color=(200, 100, 50))
    exif = im.getexif()
    exif[274] = 6  # Orientation = Rotate 90 CW
    im.save(jpg_buf, format="JPEG", exif=exif.tobytes())
    r_jpg = isolated_app.post(
        "/api/auth/upload-avatar",
        files={"file": ("phone.jpg", jpg_buf.getvalue(), "image/jpeg")},
        headers=headers,
    )
    assert r_jpg.status_code == 200
    fetched_jpg = isolated_app.get(r_jpg.json()["avatar_url"])
    assert fetched_jpg.status_code == 200
    assert Image.open(io.BytesIO(fetched_jpg.content)).size == (4, 10)

    # 4. GIF re-encodes cleanly
    gif_buf = io.BytesIO()
    Image.new("RGB", (6, 6), color=(0, 128, 255)).save(gif_buf, format="GIF")
    r_gif = isolated_app.post(
        "/api/auth/upload-avatar",
        files={"file": ("pic.gif", gif_buf.getvalue(), "image/gif")},
        headers=headers,
    )
    assert r_gif.status_code == 200
    fetched_gif = isolated_app.get(r_gif.json()["avatar_url"])
    assert fetched_gif.status_code == 200
    assert fetched_gif.content[:6] in (b"GIF87a", b"GIF89a")


# ---------------------------------------------------------------------------
# Task 4: Edge, Caddy, Lightsail Firewall, Docker Proxy & CI Supply-Chain
# ---------------------------------------------------------------------------


def test_deploy_caddyfile_cloudflare_ufw_and_lightsail_security_contracts():
    deploy_dir = REPO_ROOT / "deploy"
    for name in (
        "Caddyfile",
        "lightsail_setup.sh",
        "cloudflare_ufw_lockdown.sh",
        "backup_db.sh",
        "init_local_pg.sql",
        "migrate_neon_to_local.sh",
    ):
        path = deploy_dir / name
        assert path.is_file(), f"Missing deploy file: {path}"
        assert b"\r\n" not in path.read_bytes(), f"{name} must use strict LF line endings"

    caddy = (deploy_dir / "Caddyfile").read_text(encoding="utf-8")
    for token in (
        "trusted_proxies static",
        "Cf-Connecting-Ip",
        "max_size 30MB",
        "read_body 120s",
        "Strict-Transport-Security",
        "@not_embed",
        "not path /embed /embed/* /api/widget/embed/*",
        "flush_interval -1",
        "header_up X-Forwarded-For {client_ip}",
    ):
        assert token in caddy, f"Caddyfile missing required directive: {token}"
    assert "write 120s" not in caddy, "Caddyfile must not set write 120s which cuts quiet SSE/Voice WebSockets"

    setup_sh = (deploy_dir / "lightsail_setup.sh").read_text(encoding="utf-8")
    assert "fail2ban" in setup_sh
    assert "ufw limit 22/tcp" in setup_sh

    lockdown_sh = (deploy_dir / "cloudflare_ufw_lockdown.sh").read_text(encoding="utf-8")
    for flag in ("--apply", "--refresh", "--rollback", "--dry-run"):
        assert flag in lockdown_sh, f"cloudflare_ufw_lockdown.sh missing {flag}"


def test_dockerfile_and_compose_prod_eliminate_wildcard_forwarded_ips():
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    compose = (REPO_ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")

    assert "--forwarded-allow-ips=*" not in dockerfile
    assert "--forwarded-allow-ips=*" not in compose
    assert "--forwarded-allow-ips=127.0.0.1" in dockerfile
    assert "--forwarded-allow-ips=127.0.0.1" in compose
    assert "172.16.0.0/12" in compose


def test_public_headers_and_vercel_json_enforce_security_headers():
    import json

    headers_text = (REPO_ROOT / "public" / "_headers").read_text(encoding="utf-8")
    assert headers_text.lstrip().startswith("/*")
    for expected in (
        "Strict-Transport-Security:",
        "X-Content-Type-Options: nosniff",
        "Referrer-Policy: strict-origin-when-cross-origin",
        "microphone=(self)",
        "X-Frame-Options: SAMEORIGIN",
    ):
        assert expected in headers_text, f"public/_headers missing {expected}"

    vercel_cfg = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert vercel_cfg["git"]["deploymentEnabled"] is False
    header_map = {h["key"]: h["value"] for h in vercel_cfg["headers"][0]["headers"]}
    assert "Strict-Transport-Security" in header_map
    assert header_map.get("X-Content-Type-Options") == "nosniff"
    assert header_map.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "microphone=(self)" in header_map.get("Permissions-Policy", "")
    assert header_map.get("X-Frame-Options") == "SAMEORIGIN"


def test_check_pip_audit_blocks_fixable_vulns_and_logs_zero_fix_advisories():
    from scripts.check_pip_audit import evaluate_pip_audit_report

    sample_fixable = {
        "dependencies": [
            {
                "name": "example-pkg",
                "version": "1.0.0",
                "vulns": [{"id": "GHSA-1111", "fix_versions": ["1.0.1"], "description": "fixable vuln"}],
            }
        ]
    }
    failures, unfixed = evaluate_pip_audit_report(sample_fixable)
    assert len(failures) == 1
    assert "GHSA-1111" in failures[0]
    assert unfixed == []

    sample_unfixed = {
        "dependencies": [
            {
                "name": "pillow",
                "version": "13.0.0",
                "vulns": [{"id": "GHSA-rr9w-vmjp-9cg9", "fix_versions": [], "description": "no fix yet"}],
            }
        ]
    }
    failures2, unfixed2 = evaluate_pip_audit_report(sample_unfixed)
    assert failures2 == []
    assert len(unfixed2) == 1
    assert "GHSA-rr9w-vmjp-9cg9" in unfixed2[0]

    cicd = (REPO_ROOT / ".github" / "workflows" / "ci-cd.yml").read_text(encoding="utf-8")
    assert "check_pip_audit.py" in cicd
    # Neither pip-audit nor npm audit step may use continue-on-error: true
    for needle in ("check_pip_audit.py", "npm audit --audit-level=high"):
        idx = cicd.index(needle)
        snippet = cicd[idx : idx + 120]
        assert "continue-on-error: true" not in snippet, f"{needle} must be blocking in CI"


# ---------------------------------------------------------------------------
# Task 5: Automated Prod Security & Hygiene Verifier (run_prod_security_audit.py)
# ---------------------------------------------------------------------------


def test_run_offline_prod_security_audit_passes_all_checks():
    from scripts.run_prod_security_audit import run_offline_audit

    results = run_offline_audit(REPO_ROOT)
    assert len(results) >= 12
    failed = [r for r in results if not r.passed]
    assert not failed, f"Offline security audit failed: {[(f.check_id, f.detail) for f in failed]}"


def test_live_audit_mode_is_strictly_non_destructive_and_detects_misconfigurations():
    import httpx
    from scripts.run_prod_security_audit import main as audit_main, run_live_audit

    seen_methods: list[tuple[str, str]] = []

    def _compliant_handler(request: httpx.Request) -> httpx.Response:
        seen_methods.append((request.method, str(request.url)))
        path = request.url.path
        headers = {
            "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Permissions-Policy": "camera=(), geolocation=(), payment=(), usb=(), microphone=(self)",
            "X-Frame-Options": "SAMEORIGIN",
            "CF-Ray": "8f1234567890-SIN",
        }
        if path in {"/docs", "/redoc", "/openapi.json"}:
            return httpx.Response(404, json={"detail": "Not Found"}, headers=headers)
        if path == "/health/live":
            return httpx.Response(200, json={"status": "alive"}, headers=headers)
        if path == "/health/ready":
            return httpx.Response(200, json={"status": "ready"}, headers=headers)
        if request.method == "OPTIONS":
            return httpx.Response(200, text="OK", headers=headers)
        return httpx.Response(200, text="<html>ok</html>", headers=headers)

    ok_results = run_live_audit(
        "https://api.dataspeak.live",
        "https://app.dataspeak.live",
        transport=httpx.MockTransport(_compliant_handler),
    )
    assert all(r.passed for r in ok_results), f"Expected compliant pass: {ok_results}"
    assert seen_methods
    assert all(method in {"GET", "OPTIONS", "HEAD"} for method, _ in seen_methods)

    def _bad_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/docs":
            return httpx.Response(200, text="Swagger UI")
        if request.method == "OPTIONS":
            return httpx.Response(
                200,
                headers={
                    "Access-Control-Allow-Origin": "https://evil-attacker.invalid",
                    "Access-Control-Allow-Credentials": "true",
                },
            )
        if path in {"/health/live", "/health/ready"}:
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(200, text="ok")

    bad_results = run_live_audit(
        "https://api.dataspeak.live",
        "https://app.dataspeak.live",
        transport=httpx.MockTransport(_bad_handler),
    )
    bad_ids = {r.check_id for r in bad_results if not r.passed}
    assert "live_api_docs_hidden" in bad_ids
    assert "live_api_hsts" in bad_ids
    assert "live_api_cors_no_evil_credentials" in bad_ids

    # HTTP (non-HTTPS) api URL fails TLS check and returns exit code 1 via CLI
    assert audit_main(["--api-url", "http://insecure.example.com"]) == 1


# ---------------------------------------------------------------------------
# Final Whole-Branch Security Review Regression Tests (7 Important Findings)
# ---------------------------------------------------------------------------


def test_multi_mb_repetitive_shared_strings_xlsx_accepted_while_huge_bomb_rejected(tmp_path):
    from services.upload_security import UploadSecurityError, inspect_tabular_upload_safety

    # Realistic 2.6+ MB repetitive xl/sharedStrings.xml (40k CRM entries cycling 500 SKUs)
    entries = "".join(f"<si><t>SKU-{i % 500:04d}-ENTERPRISE-ITEM</t></si>" for i in range(40_000))
    xml_bytes = f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">{entries}</sst>'.encode("utf-8")
    assert len(xml_bytes) > 1_500_000
    benign_path = tmp_path / "crm_shared_strings.xlsx"
    benign_path.write_bytes(_make_xlsx_bytes({"xl/sharedStrings.xml": xml_bytes}))
    inspect_tabular_upload_safety(str(benign_path), ".xlsx")

    # 15 MB all-zeros entry (>250:1 compression ratio) MUST still be rejected
    bomb_path = tmp_path / "huge_bomb.xlsx"
    bomb_path.write_bytes(_make_xlsx_bytes({"xl/worksheets/sheet1.xml": b"0" * (15 * 1024 * 1024)}))
    with pytest.raises(UploadSecurityError, match="(?i)ratio|bomb"):
        inspect_tabular_upload_safety(str(bomb_path), ".xlsx")


def test_pdf_hex_escaped_javascript_blocked_and_uri_js_path_accepted(tmp_path):
    from services.upload_security import UploadSecurityError, inspect_pdf_active_content

    hex_js = tmp_path / "hex_js.pdf"
    hex_js.write_bytes(
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R /OpenAction << /S /J#61vaScript /J#53 (app.alert(1)) >> >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\n"
        b"trailer << /Root 1 0 R >>\n%%EOF\n"
    )
    with pytest.raises(UploadSecurityError, match="(?i)active content|javascript|js"):
        inspect_pdf_active_content(str(hex_js))

    uri_js = tmp_path / "uri_docs.pdf"
    uri_js.write_bytes(
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R /OpenAction << /Type /Action /S /URI /URI (https://developer.mozilla.org/docs/Web/JS/Reference) >> >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\n"
        b"trailer << /Root 1 0 R >>\n%%EOF\n"
    )
    inspect_pdf_active_content(str(uri_js))


def test_mcp_and_voice_resolve_https_behind_trusted_docker_bridge_proxy(monkeypatch):
    from starlette.datastructures import URL

    from routers import mcp_server, voice

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("TRUSTED_PROXIES", "127.0.0.1,::1,172.16.0.0/12")
    monkeypatch.delenv("PUBLIC_API_BASE_URL", raising=False)
    monkeypatch.delenv("PUBLIC_API_URL", raising=False)

    req = SimpleNamespace(
        client=Address("172.18.0.1", 54321),
        headers=Headers({"x-forwarded-proto": "https", "host": "api.dataspeak.live"}),
        base_url=URL("http://api.dataspeak.live/"),
        url=URL("http://api.dataspeak.live/.well-known/oauth-protected-resource"),
    )
    assert mcp_server.oauth_protected_resource_metadata(req)["resource"] == "https://api.dataspeak.live/api/mcp"
    assert voice._public_base_url(req) == "https://api.dataspeak.live"


def test_api_rate_limiter_redis_pipeline_sets_atomic_expire_nx():
    from services.api_rate_limiter import ApiRateLimiter

    calls: list[tuple] = []

    class _RecordingPipe:
        def incr(self, key):
            calls.append(("incr", key))
            return self

        def expire(self, key, seconds, nx=False):
            calls.append(("expire", key, seconds, nx))
            return self

        def ttl(self, key):
            calls.append(("ttl", key))
            return self

        def execute(self):
            return (1, True, 60)

    class _RecordingRedis:
        def pipeline(self):
            return _RecordingPipe()

        def expire(self, *args, **kwargs):
            raise AssertionError("expire() must be called atomically inside pipeline, not as a separate round trip")

    limiter = ApiRateLimiter(redis_url="")
    limiter.redis_client = _RecordingRedis()

    limiter.check_or_raise("atomic_rl", "ip1", limit=5, window_seconds=60)
    assert ("expire", "api_rl:atomic_rl:ip1", 60, True) in calls

    calls.clear()
    limiter.record_failure("atomic_fail", "email1", window_seconds=600)
    assert ("expire", "api_fail:atomic_fail:email1", 600, True) in calls


def test_csv_download_neutralizes_semicolon_leading_space_tab_formulas_and_strips_filename_quotes(
    isolated_app, isolated_db
):
    import auth
    from services.upload_security import neutralize_csv_cell, sanitize_upload_filename

    assert neutralize_csv_cell(" =1+1") == "' =1+1"
    assert neutralize_csv_cell("\t-42.5") == "'\t-42.5"
    assert neutralize_csv_cell("-42.5") == "-42.5"
    cleaned_name = sanitize_upload_filename('bad";evil=1.csv', "d.csv")
    assert '"' not in cleaned_name
    assert ";" not in cleaned_name

    _, user = _seed_verified_user(isolated_db, "semi_csv@example.com")
    token = auth.create_access_token(data={"sub": user.email, "tv": user.token_version})
    headers = {"Authorization": f"Bearer {token}"}
    body = b"col1;col2\nsafe;=SUM(A1:A2)\nrow2; =1+1\n"
    up = isolated_app.post(
        "/api/files/upload-dataset",
        files={"file": ("euro.csv", body, "text/csv")},
        headers=headers,
    )
    assert up.status_code == 200
    dl = isolated_app.get(f"/api/files/datasets/{up.json()['id']}/download", headers=headers)
    assert dl.status_code == 200
    text = dl.content.decode("utf-8")
    assert ";'=SUM(A1:A2)" in text
    assert ";' =1+1" in text


def test_rgba_webp_animated_gif_and_decompression_bomb_pixel_cap():
    import io
    from PIL import Image
    import services.upload_security as us

    assert hasattr(us, "_PIL_PIXEL_LOCK")

    # RGBA PNG preserves RGBA
    png_buf = io.BytesIO()
    Image.new("RGBA", (8, 8), color=(10, 20, 30, 128)).save(png_buf, format="PNG")
    out_png, ext_png, _ = us.verify_and_reencode_image(png_buf.getvalue(), max_bytes=1024 * 1024)
    assert ext_png == "png"
    assert Image.open(io.BytesIO(out_png)).mode == "RGBA"

    # RGBA WebP preserves RGBA
    webp_buf = io.BytesIO()
    Image.new("RGBA", (8, 8), color=(10, 20, 30, 128)).save(webp_buf, format="WEBP")
    out_webp, ext_webp, _ = us.verify_and_reencode_image(webp_buf.getvalue(), max_bytes=1024 * 1024)
    assert ext_webp == "webp"
    assert Image.open(io.BytesIO(out_webp)).mode == "RGBA"

    # 2-frame animated GIF flattens cleanly to single frame
    gif_buf = io.BytesIO()
    f1 = Image.new("RGB", (6, 6), color=(255, 0, 0))
    f2 = Image.new("RGB", (6, 6), color=(0, 0, 255))
    f1.save(gif_buf, format="GIF", save_all=True, append_images=[f2], duration=100, loop=0)
    out_gif, ext_gif, _ = us.verify_and_reencode_image(gif_buf.getvalue(), max_bytes=1024 * 1024)
    assert ext_gif == "gif"
    assert getattr(Image.open(io.BytesIO(out_gif)), "n_frames", 1) == 1

    # Decompression bomb pixel cap
    big_buf = io.BytesIO()
    Image.new("RGB", (20, 20), color=(0, 0, 0)).save(big_buf, format="PNG")
    with pytest.raises(us.UploadSecurityError, match="(?i)pixel|dimension"):
        us.verify_and_reencode_image(big_buf.getvalue(), max_bytes=1024 * 1024, max_pixels=100)
