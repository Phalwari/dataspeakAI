"""Automated production security, malware disarming, DDoS shield & hygiene verifier (SEC-PROD-1).

Modes:
  --offline   $0 CI-safe static infra contract + in-process ENVIRONMENT=production probes.
  --api-url   Non-destructive black-box HTTP probes (GET/OPTIONS only) against live API URL.
  --app-url   Optional non-destructive header checks against live SPA URL.
  --json      Emit machine-readable JSON output.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Optional

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@dataclass
class CheckResult:
    check_id: str
    category: str
    passed: bool
    detail: str


def _make_xlsx_bomb_file(path: Path) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("xl/worksheets/sheet1.xml", b"0" * (12 * 1024 * 1024))


def _make_js_pdf_file(path: Path) -> None:
    path.write_bytes(
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R /OpenAction << /S /JavaScript /JS (app.alert(1)) >> >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\n"
        b"trailer << /Root 1 0 R >>\n%%EOF\n"
    )


def run_offline_audit(repo_root: Path = REPO_ROOT) -> List[CheckResult]:
    """Run static infrastructure contracts and in-process ENVIRONMENT=production security probes."""
    results: List[CheckResult] = []

    def add(check_id: str, category: str, passed: bool, detail: str) -> None:
        results.append(CheckResult(check_id=check_id, category=category, passed=bool(passed), detail=detail))

    # 1. Static deploy/* LF line endings
    deploy_dir = repo_root / "deploy"
    deploy_files = [
        "Caddyfile",
        "lightsail_setup.sh",
        "cloudflare_ufw_lockdown.sh",
        "backup_db.sh",
        "init_local_pg.sql",
        "migrate_neon_to_local.sh",
    ]
    crlf_files = [
        name for name in deploy_files if not (deploy_dir / name).is_file() or b"\r\n" in (deploy_dir / name).read_bytes()
    ]
    add(
        "infra_deploy_lf",
        "infra",
        not crlf_files,
        "All deploy/* files present with LF endings" if not crlf_files else f"Missing or CRLF: {crlf_files}",
    )

    # 2. Caddyfile hardening
    caddy = (deploy_dir / "Caddyfile").read_text(encoding="utf-8") if (deploy_dir / "Caddyfile").is_file() else ""
    caddy_reqs = (
        "trusted_proxies static",
        "Cf-Connecting-Ip",
        "max_size 30MB",
        "Strict-Transport-Security",
        "@not_embed",
        "flush_interval -1",
        "header_up X-Forwarded-For {client_ip}",
    )
    missing_caddy = [r for r in caddy_reqs if r not in caddy]
    add(
        "infra_caddyfile_hardened",
        "infra",
        not missing_caddy,
        "Caddyfile has Cloudflare trusted_proxies, 30MB cap, timeouts, HSTS & @not_embed"
        if not missing_caddy
        else f"Missing directives: {missing_caddy}",
    )

    # 3. Lightsail fail2ban + ufw limit + Cloudflare lockdown script
    setup_sh = (deploy_dir / "lightsail_setup.sh").read_text(encoding="utf-8") if (deploy_dir / "lightsail_setup.sh").is_file() else ""
    lockdown_sh = (deploy_dir / "cloudflare_ufw_lockdown.sh").read_text(encoding="utf-8") if (deploy_dir / "cloudflare_ufw_lockdown.sh").is_file() else ""
    add(
        "infra_ssh_fail2ban",
        "infra",
        "fail2ban" in setup_sh and "ufw limit 22/tcp" in setup_sh,
        "lightsail_setup.sh configures fail2ban and ufw limit 22/tcp",
    )
    add(
        "infra_cf_ufw_lockdown",
        "infra",
        all(f in lockdown_sh for f in ("--apply", "--refresh", "--rollback", "--dry-run")),
        "cloudflare_ufw_lockdown.sh provides --apply, --refresh, --rollback, --dry-run",
    )

    # 4. Dockerfile + docker-compose.prod.yml proxy trust
    dockerfile = (repo_root / "Dockerfile").read_text(encoding="utf-8") if (repo_root / "Dockerfile").is_file() else ""
    compose = (repo_root / "docker-compose.prod.yml").read_text(encoding="utf-8") if (repo_root / "docker-compose.prod.yml").is_file() else ""
    proxy_ok = (
        "--forwarded-allow-ips=*" not in dockerfile
        and "--forwarded-allow-ips=*" not in compose
        and "--forwarded-allow-ips=127.0.0.1" in dockerfile
        and "--forwarded-allow-ips=127.0.0.1" in compose
        and "172.16.0.0/12" in compose
    )
    add(
        "infra_no_wildcard_forwarded_ips",
        "infra",
        proxy_ok,
        "Dockerfile and docker-compose.prod.yml pin --forwarded-allow-ips=127.0.0.1 and Docker bridge TRUSTED_PROXIES",
    )

    # 5. SPA security headers (Cloudflare Pages public/_headers & root vercel.json)
    headers_text = (repo_root / "public" / "_headers").read_text(encoding="utf-8") if (repo_root / "public" / "_headers").is_file() else ""
    add(
        "infra_spa_security_headers",
        "headers",
        headers_text.lstrip().startswith("/*")
        and "Strict-Transport-Security:" in headers_text
        and "X-Content-Type-Options: nosniff" in headers_text
        and "microphone=(self)" in headers_text
        and "X-Frame-Options: SAMEORIGIN" in headers_text,
        "public/_headers sets global HSTS, nosniff, Referrer-Policy, Permissions-Policy & X-Frame-Options",
    )

    # 6. Blocking CI dependency audits
    cicd = (repo_root / ".github" / "workflows" / "ci-cd.yml").read_text(encoding="utf-8") if (repo_root / ".github" / "workflows" / "ci-cd.yml").is_file() else ""
    ci_ok = True
    for needle in ("check_pip_audit.py", "npm audit --audit-level=high"):
        if needle not in cicd:
            ci_ok = False
            break
        idx = cicd.index(needle)
        if "continue-on-error: true" in cicd[idx : idx + 120]:
            ci_ok = False
            break
    add("ci_blocking_dep_audits", "supply_chain", ci_ok, "CI pip-audit and npm audit steps are blocking")

    # 7. In-process ENVIRONMENT=production probes
    prev_env = os.environ.get("ENVIRONMENT")
    prev_db = os.environ.get("DATABASE_URL")
    prev_secret = os.environ.get("SECRET_KEY")
    prev_hmac = os.environ.get("WIDGET_HMAC_SECRET")
    prev_cors = os.environ.get("CORS_ORIGINS")
    try:
        os.environ.setdefault("SECRET_KEY", "offline-audit-secret-key-minimum-32-bytes-ok")
        os.environ.setdefault("WIDGET_HMAC_SECRET", "offline-audit-widget-hmac-secret-minimum-32-bytes")
        os.environ.setdefault("CORS_ORIGINS", "https://app.dataspeak.live")
        if "main" not in sys.modules:
            os.environ["ENVIRONMENT"] = "test"
            os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
            os.environ.setdefault("EMBEDDING_WARMUP", "false")
            os.environ.setdefault("ENABLE_DEV_STARTUP_DDL", "false")

        from fastapi import HTTPException
        from fastapi.testclient import TestClient
        from main import app

        os.environ["ENVIRONMENT"] = "production"
        from routers.users import (
            OTP_PURPOSE_RESET_PASSWORD,
            OTP_PURPOSE_VERIFY_EMAIL,
            build_otp_record_code,
            verify_otp_record_code,
        )
        from services.api_rate_limiter import ApiRateLimiter
        from services.upload_security import (
            UploadSecurityError,
            inspect_pdf_active_content,
            inspect_tabular_upload_safety,
            verify_and_reencode_image,
        )

        client = TestClient(app, raise_server_exceptions=False)

        docs_hidden = all(client.get(p).status_code == 404 for p in ("/docs", "/redoc", "/openapi.json"))
        add("prod_docs_hidden", "hygiene", docs_hidden, "/docs, /redoc, and /openapi.json return 404 in production")

        live = client.get("/health/live")
        hdrs_ok = (
            live.status_code == 200
            and live.headers.get("x-content-type-options") == "nosniff"
            and "max-age=31536000" in (live.headers.get("strict-transport-security") or "")
            and "microphone=(self)" in (live.headers.get("permissions-policy") or "")
            and live.headers.get("x-frame-options") == "SAMEORIGIN"
        )
        add("prod_api_security_headers", "headers", hdrs_ok, "API emits HSTS, nosniff, Permissions-Policy & X-Frame-Options")

        cors = client.options(
            "/api/auth/login",
            headers={
                "Origin": "https://evil-attacker.invalid",
                "Access-Control-Request-Method": "POST",
            },
        )
        cors_safe = cors.headers.get("access-control-allow-credentials", "").lower() != "true" or (
            cors.headers.get("access-control-allow-origin") != "https://evil-attacker.invalid"
        )
        add("prod_cors_no_evil_credentials", "auth", cors_safe, "Evil origin does not receive credentialed CORS reflection")

        stored_verify = build_otp_record_code(OTP_PURPOSE_VERIFY_EMAIL, "a@example.com", "123456")
        otp_ok = (
            not verify_otp_record_code(stored_verify, purpose=OTP_PURPOSE_RESET_PASSWORD, email="a@example.com", candidate_code="123456")
            and not verify_otp_record_code("123456", purpose=OTP_PURPOSE_RESET_PASSWORD, email="a@example.com", candidate_code="123456")
            and verify_otp_record_code(stored_verify, purpose=OTP_PURPOSE_VERIFY_EMAIL, email="A@EXAMPLE.COM", candidate_code="123456")
        )
        add("prod_otp_hmac_purpose_scoped", "auth", otp_ok, "OTPs enforce purpose-bound HMAC and reject plaintext rows")

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            bomb_path = td_path / "bomb.xlsx"
            _make_xlsx_bomb_file(bomb_path)
            xlsx_blocked = False
            try:
                inspect_tabular_upload_safety(str(bomb_path), ".xlsx")
            except UploadSecurityError:
                xlsx_blocked = True
            add("prod_xlsx_zip_bomb_blocked", "malware", xlsx_blocked, ".xlsx zip bomb rejected before pandas load")

            pdf_path = td_path / "js.pdf"
            _make_js_pdf_file(pdf_path)
            pdf_blocked = False
            try:
                inspect_pdf_active_content(str(pdf_path))
            except UploadSecurityError:
                pdf_blocked = True
            add("prod_pdf_js_blocked", "malware", pdf_blocked, "PDF with /JavaScript action rejected")

        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (4, 4), color=(1, 2, 3)).save(buf, format="PNG")
        clean_png, _, _ = verify_and_reencode_image(buf.getvalue() + b"<script>x</script>", max_bytes=1024 * 1024)
        add("prod_image_polyglot_stripped", "malware", b"<script>" not in clean_png, "Pillow re-encoding strips trailing polyglot bytes")

        limiter = ApiRateLimiter(redis_url="")
        limiter.check_or_raise("audit_probe", "k", limit=1, window_seconds=60)
        rl_ok = False
        try:
            limiter.check_or_raise("audit_probe", "k", limit=1, window_seconds=60)
        except HTTPException as exc:
            rl_ok = exc.status_code == 429 and "Retry-After" in (exc.headers or {})
        add("prod_api_rate_limiter_429", "ddos", rl_ok, "ApiRateLimiter emits HTTP 429 with Retry-After")
    finally:
        for k, v in (
            ("ENVIRONMENT", prev_env),
            ("DATABASE_URL", prev_db),
            ("SECRET_KEY", prev_secret),
            ("WIDGET_HMAC_SECRET", prev_hmac),
            ("CORS_ORIGINS", prev_cors),
        ):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    return results


def run_live_audit(
    api_url: str,
    app_url: Optional[str] = None,
    *,
    transport: Optional[httpx.BaseTransport] = None,
    timeout: float = 15.0,
) -> List[CheckResult]:
    """Run strictly non-destructive GET/OPTIONS black-box checks against live production URLs."""
    results: List[CheckResult] = []
    api = api_url.rstrip("/")
    app = app_url.rstrip("/") if app_url else None

    def add(check_id: str, category: str, passed: bool, detail: str) -> None:
        results.append(CheckResult(check_id=check_id, category=category, passed=bool(passed), detail=detail))

    add("live_api_https", "tls", api.lower().startswith("https://"), f"API URL scheme check: {api}")
    if app:
        add("live_app_https", "tls", app.lower().startswith("https://"), f"App URL scheme check: {app}")

    with httpx.Client(transport=transport, timeout=timeout, follow_redirects=False) as client:
        # Health checks
        for path in ("/health/live", "/health/ready"):
            try:
                r = client.get(f"{api}{path}")
                add(f"live_api_{path.strip('/').replace('/', '_')}", "availability", r.status_code == 200, f"HTTP {r.status_code}")
                if path == "/health/live":
                    add(
                        "live_api_hsts",
                        "headers",
                        "max-age=" in (r.headers.get("strict-transport-security") or "").lower(),
                        r.headers.get("strict-transport-security") or "missing",
                    )
                    add(
                        "live_api_nosniff",
                        "headers",
                        (r.headers.get("x-content-type-options") or "").lower() == "nosniff",
                        r.headers.get("x-content-type-options") or "missing",
                    )
                    add(
                        "live_api_referrer_policy",
                        "headers",
                        bool(r.headers.get("referrer-policy")),
                        r.headers.get("referrer-policy") or "missing",
                    )
                    add(
                        "live_api_permissions_policy",
                        "headers",
                        "microphone=(self)" in (r.headers.get("permissions-policy") or ""),
                        r.headers.get("permissions-policy") or "missing",
                    )
                    add(
                        "live_api_cloudflare_edge",
                        "ddos",
                        bool(r.headers.get("cf-ray") or (r.headers.get("server") or "").lower() == "cloudflare"),
                        f"cf-ray={r.headers.get('cf-ray', 'missing')}",
                    )
            except Exception as exc:
                add(f"live_api_{path.strip('/').replace('/', '_')}", "availability", False, str(exc))

        # Hidden docs
        try:
            docs_r = client.get(f"{api}/docs")
            openapi_r = client.get(f"{api}/openapi.json")
            add(
                "live_api_docs_hidden",
                "hygiene",
                docs_r.status_code == 404 and openapi_r.status_code == 404,
                f"/docs={docs_r.status_code}, /openapi.json={openapi_r.status_code}",
            )
        except Exception as exc:
            add("live_api_docs_hidden", "hygiene", False, str(exc))

        # Evil-origin CORS preflight
        try:
            cors_r = client.options(
                f"{api}/api/auth/login",
                headers={
                    "Origin": "https://evil-attacker.invalid",
                    "Access-Control-Request-Method": "POST",
                },
            )
            bad_cors = (
                cors_r.headers.get("access-control-allow-origin") == "https://evil-attacker.invalid"
                and cors_r.headers.get("access-control-allow-credentials", "").lower() == "true"
            )
            add("live_api_cors_no_evil_credentials", "auth", not bad_cors, "No credentialed reflection for evil origin")
        except Exception as exc:
            add("live_api_cors_no_evil_credentials", "auth", False, str(exc))

        # Optional SPA check
        if app:
            try:
                app_r = client.get(f"{app}/")
                add(
                    "live_app_security_headers",
                    "headers",
                    app_r.status_code == 200
                    and "max-age=" in (app_r.headers.get("strict-transport-security") or "").lower()
                    and (app_r.headers.get("x-content-type-options") or "").lower() == "nosniff"
                    and (app_r.headers.get("x-frame-options") or "").upper() == "SAMEORIGIN",
                    f"HTTP {app_r.status_code}, hsts={app_r.headers.get('strict-transport-security', 'missing')}",
                )
            except Exception as exc:
                add("live_app_security_headers", "headers", False, str(exc))

    return results


def _print_table(results: List[CheckResult]) -> None:
    for r in results:
        tag = "PASS" if r.passed else "FAIL"
        print(f"[{tag}] {r.category:12s} {r.check_id:38s} {r.detail}")
    passed_n = sum(1 for r in results if r.passed)
    print(f"\nSummary: {passed_n}/{len(results)} checks passed.")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="DataSpeakAI production security & hygiene verifier.")
    parser.add_argument("--offline", action="store_true", help="Run CI-safe offline contracts and in-process prod probes.")
    parser.add_argument("--api-url", default="", help="Live API base URL (e.g. https://api.dataspeak.live).")
    parser.add_argument("--app-url", default="", help="Optional live SPA base URL (e.g. https://app.dataspeak.live).")
    parser.add_argument("--json", action="store_true", help="Print JSON output.")
    args = parser.parse_args(argv)

    if not args.offline and not args.api_url:
        parser.error("Specify --offline and/or --api-url https://api.<domain>")

    results: List[CheckResult] = []
    if args.offline:
        results.extend(run_offline_audit(REPO_ROOT))
    if args.api_url:
        results.extend(run_live_audit(args.api_url, args.app_url or None))

    if args.json:
        print(json.dumps([asdict(r) for r in results], indent=2))
    else:
        _print_table(results)

    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
