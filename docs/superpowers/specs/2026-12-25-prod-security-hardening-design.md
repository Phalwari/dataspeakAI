# Production Security, Malware Disarming, DDoS Edge Shield & Crash Resilience Design (`SEC-PROD-1`)

**Date:** 2026-12-25  
**Phase / Track:** `SEC-PROD-1` (Market-Readiness Production Hardening & Live Hygiene Verification)  
**Baseline:** `01196ae` (`origin/main`, PR #135; Alembic head `036_workplace_messaging_channels` — zero new DB migration)  
**Status:** Approved

---

## Intent & Why

DataSpeakAI is moving onto a public custom domain (`dataspeak.live` / custom domain) to onboard real external users. Production currently runs:
- **Frontend SPA & Marketing Pages:** Deployed to **Cloudflare Pages** (`public/_headers`, `.github/workflows/ci-cd.yml` `deploy-frontend`), with legacy deindexed `vercel.json` preserved (`git.deploymentEnabled: false`).
- **Backend Compute & Co-Located Data Plane:** A single **4 GB AWS Lightsail Ubuntu 24.04 VM** running host `systemd` Caddy (`deploy/Caddyfile`) in front of `docker-compose.prod.yml` (`postgres` `512m` + `redis` `300m` + `api` `1536m` + `worker` `1100m` = `3,448 MB` reserved out of `4,096 MB`, plus a 2 GB swapfile), backed by Cloudflare R2 (`STORAGE_BACKEND=s3`).

Because ~3.45 GB RAM is already committed, running a local signature-based antivirus daemon such as ClamAV (`clamd` uses ~1.2 GB resident RAM) would trigger Linux OOM kills and crash the server. To make the platform market-ready against intrusion, malware, DDoS floods, and crashes at **$0 extra monthly cost**, we must:
1. Absorb volumetric L3/L4/L7 floods upstream at **Cloudflare Free** and drop direct-to-IP traffic at the Lightsail firewall.
2. Eliminate authentication, 6-digit OTP brute-force, cross-purpose OTP reuse, and `X-Forwarded-For` IP-spoofing vectors.
3. Disarm and reject oversized, malformed, active-content, polyglot, or decompression-bomb file uploads deterministically in near-zero RAM across all four upload endpoints.
4. Enforce browser security headers, blocking CI dependency audits, and an automated black-box production security & hygiene verifier (`run_prod_security_audit.py`).

---

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - **DDoS & Edge Shield:** Put `api.<domain>` behind Cloudflare Free (Orange Cloud), provide an operator-controlled `deploy/cloudflare_ufw_lockdown.sh` (`--apply` / `--rollback`) restricting Lightsail UFW `80/443` exclusively to official Cloudflare IPv4/IPv6 CIDRs, add SSH `fail2ban` + `ufw limit 22/tcp` in `deploy/lightsail_setup.sh`, add Caddy `30MB` body cap + connection/proxy timeouts + verified `{client_ip}` forwarding, remove Uvicorn `--forwarded-allow-ips=*`, and enforce a shared `ApiRateLimiter` across auth, OTP, chat, and upload routes.
  - **Anti-Intrusion & Auth Hardening:** Cryptographic OTP generation (`secrets.randbelow`), purpose-bound HMAC-SHA256 OTP digests (`v2:{purpose}:{hmac_hex}`) in `PasswordResetOTP.otp_code` (preventing cross-purpose email-verify vs. password-reset reuse and plaintext DB exposure with zero schema migration), 5-strike OTP invalidation, uniform anti-enumeration responses on `/resend-verification` & `/forgot-password`, sanitized 500 error responses in production, and disabling `/docs`, `/redoc`, and `/openapi.json` when `ENVIRONMENT=production`.
  - **Zero-RAM Malware & Crash Disarming:** Chunked streaming byte caps (`64 KB` chunks, aborting immediately above `max_bytes` with `HTTP 413`) across all 4 upload endpoints (`documents.py` 25 MB, `files.py` 25 MB CSV/XLSX & 15 MB XLS, `users.py` 5 MB avatar, `chatbot_config.py` 1 MB widget asset); `.xlsx` zip-bomb & XML/macro inspection before pandas loads memory; DataFrame row/column caps (`<= 200,000` rows, `<= 250` columns); CSV formula-injection neutralization on dataset CSV downloads; PDF active-content rejection (`/JavaScript`, `/JS`, `/Launch`, `/RichMedia`, `/EmbeddedFiles`); Pillow `Image.verify()` + `MAX_IMAGE_PIXELS` decompression-bomb cap + Pillow re-encoding (stripping EXIF and trailing polyglot payloads) + `storage_service` persistence + `nosniff`/sandbox CSP headers on avatars and widget assets.
  - **Headers, Supply Chain & Live Verification:** Route-aware security headers on Cloudflare Pages (`public/_headers`), `vercel.json`, Caddy (`deploy/Caddyfile`), and FastAPI (`SecurityHeadersMiddleware`); blocking `pip-audit` and `npm audit --audit-level=high` in `.github/workflows/ci-cd.yml`; standalone `backend/scripts/run_prod_security_audit.py` (`--offline` CI gate + live `--api-url` / `--app-url` black-box verifier) + operator cutover runbook `docs/setup/PROD_SECURITY_HARDENING_RUNBOOK.md`.

- **Non-Goals:**
  - Running a local ClamAV (`clamd`) container or upgrading the 4 GB Lightsail VM.
  - Introducing an Alembic migration `037` (Alembic linear head remains `036_workplace_messaging_channels`).
  - Modifying `demo-sites/{cloudpulse,medvista,northstar}/vercel.json`.

- **Anti-Goals:**
  - Never trust raw client-supplied `X-Forwarded-For` from untrusted TCP peers.
  - Never buffer an entire `UploadFile` in RAM via unbounded `await file.read()` or unbounded `shutil.copyfileobj` before checking byte limits.
  - Never break `/embed/{public_key}` customer iframes (`frame-ancestors` CSP), Web Voice Support (`microphone=(self)`), WebSocket/Twilio streams (`flush_interval -1`), or `$0` offline benchmark runners (`pillar1_sql.py`, `pillar2_rag.py`).

---

## Constraints

- **Memory ceiling:** The 4 GB Lightsail VM allocates `3,448 MB` across `postgres`, `redis`, `api` (`1536m`), and `worker` (`1100m`). All in-process security checks must operate on bounded streams/headers with `< 32 MB` transient peak overhead and `0 MB` extra background daemons.
- **Line endings & deploy contracts:** All files under `deploy/` (`Caddyfile`, `lightsail_setup.sh`, `cloudflare_ufw_lockdown.sh`, `backup_db.sh`, `init_local_pg.sql`, `migrate_neon_to_local.sh`) MUST use strict LF (`\n`) line endings, and `docker-compose.prod.yml` / `vercel.json` / `public/_headers` MUST remain green against `tests/test_cloud_deployment_configs.py` and `tests/test_seo_contracts.py`.

---

## Approaches Considered

- **Chosen — Approach 1: Cloudflare Free Edge Shield + Zero-RAM App/Upload Hardening + Live Prod Audit Gate ($0 extra cost, stays on 4 GB Lightsail VM).** Absorbs volumetric DDoS and bot floods at Cloudflare, drops direct-to-IP bypass traffic via UFW Cloudflare CIDR allowlisting, hardens auth/OTP/rate-limiting in FastAPI + Redis, disarms file bombs/active-content/polyglots deterministically in near-zero RAM, enforces CI dependency audits, and verifies live prod posture via `run_prod_security_audit.py`.
- **Rejected — Approach 2: Direct-to-Lightsail Host & App Hardening (No Cloudflare Proxy).** Avoids Cloudflare DNS proxying, but leaves the 4 GB VM's network interface directly exposed to volumetric L4/L7 botnet saturation.
- **Rejected — Approach 3: Cloudflare Edge + Async ClamAV / External AV Quarantine Pipeline.** Adds full signature-based AV scanning via an R2 quarantine prefix, but requires either doubling Lightsail RAM to 8 GB (~$40/mo) for `clamd` or paying for an external AV API and adding quarantine latency to interactive CSV Analytics uploads.

---

## Detailed Design

### 1. Edge, Proxy Trust Chain, Host Firewall & Browser Security Headers

1. **Two-Hop Verified Client IP Chain (`Cloudflare -> Host Caddy -> Docker Bridge -> Uvicorn`):**
   - **`deploy/Caddyfile` (strict LF `\n`):**
     - Global options block configures `servers` with `trusted_proxies static` listing official Cloudflare IPv4/IPv6 CIDRs plus loopback (`127.0.0.1/8`, `::1/128`), `client_ip_headers Cf-Connecting-Ip X-Forwarded-For`, and slowloris/socket timeouts (`read_header 10s`, `read_body 30s`, `write 120s`, `idle 120s`).
     - Site block `{$CADDY_DOMAIN}` enforces `request_body { max_size 30MB }` (rejecting oversized floods in Go with `413` before hitting Python), preserves `reverse_proxy 127.0.0.1:8000` with `flush_interval -1`, and sets `header_up X-Forwarded-For {client_ip}` + `header_up X-Real-IP {client_ip}` + `transport http { dial_timeout 5s; response_header_timeout 90s }`. Because Caddy computes `{client_ip}` using `trusted_proxies`, spoofed client `X-Forwarded-For` values are stripped at the edge.
   - **`Dockerfile` & `docker-compose.prod.yml`:**
     - Replace `--forwarded-allow-ips=*` with `--forwarded-allow-ips=127.0.0.1` so Uvicorn never overwrites `request.client.host` (the Docker Compose bridge gateway IP, e.g. `172.18.0.1`) with an attacker-controlled left-most `X-Forwarded-For` entry.
     - Default `TRUSTED_PROXIES: ${TRUSTED_PROXIES:-127.0.0.1,::1,172.16.0.0/12}` in `docker-compose.prod.yml` `services.api.environment` (safe because container port `8000` is bound strictly to host loopback `127.0.0.1:8000:8000`).
   - **`backend/services/client_ip.py`:**
     - Canonical `extract_client_ip(request, trusted_proxies_cfg=None)` helper (re-exported in `backend/routers/widget.py` alongside legacy `get_client_ip` so existing `test_phase2_security_qa_followups.py` and `test_phase2_1_hardening_regression.py` contracts remain 100% intact).
     - Used by `public_tools.py` (replacing raw `X-Forwarded-For` parsing; `tests/test_public_sql_safety_tool.py` explicitly sets `TRUSTED_PROXIES="testclient"` in its `TestClient` fixture, where `"testclient"` is honored only when explicitly listed in `TRUSTED_PROXIES` and `ENVIRONMENT != "production"`), `users.py` audit/rate-limit calls, and `ApiRateLimiter`.

2. **Host SSH & Cloudflare Origin Lockdown (`deploy/lightsail_setup.sh` & `deploy/cloudflare_ufw_lockdown.sh`, strict LF `\n`):**
   - `deploy/lightsail_setup.sh` installs and enables `fail2ban` with `/etc/fail2ban/jail.d/dataspeak-sshd.local` (`maxretry = 5`, `findtime = 600`, `bantime = 3600`) and upgrades `ufw allow 22/tcp` to `ufw limit 22/tcp`.
   - `deploy/cloudflare_ufw_lockdown.sh` is a **standalone operator cutover script** supporting `--apply` (restricts UFW `80/tcp` and `443/tcp` solely to validated Cloudflare IPv4/IPv6 CIDRs and removes open `80/443 Anywhere` rules), `--refresh` (fetches latest CIDRs from `https://www.cloudflare.com/ips-v4` & `ips-v6` with strict CIDR regex validation before applying, falling back to the embedded canonical list), and `--rollback` (restores open `80/tcp` & `443/tcp` if needed). Keeping it standalone prevents `<ip>.sslip.io` bootstrap hosts from locking out HTTP checks before Cloudflare orange-cloud DNS is enabled.
   - `.github/workflows/ci-cd.yml` (`Verify Production Health`): keeps `PROD_HEALTH_URL` primary and updates the fallback documentation/comments for `https://api.dataspeak.live/health/ready` once Cloudflare UFW lockdown is applied.

3. **Route-Aware Browser Security Headers (`public/_headers`, `vercel.json`, `deploy/Caddyfile`, `backend/main.py`):**
   - **`public/_headers` (Cloudflare Pages live SPA & marketing site):** Add a `/*` baseline block with `Strict-Transport-Security: max-age=31536000; includeSubDomains`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), geolocation=(), payment=(), usb=(), microphone=(self)`, and `X-Frame-Options: SAMEORIGIN`, while preserving all route-specific `Cache-Control` rules (`/`, `/index.html`, `/assets/*`, SEO routes). Mirror the same security headers into root `vercel.json` alongside `X-Robots-Tag`.
   - **`deploy/Caddyfile` & FastAPI `SecurityHeadersMiddleware` (`backend/main.py`):** Emit `Strict-Transport-Security` (when HTTPS / production), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), geolocation=(), payment=(), usb=(), microphone=(self)`, and apply `X-Frame-Options: SAMEORIGIN` **only when path does NOT match `/embed/*` or `/api/widget/embed/*`** (those routes already enforce per-widget `Content-Security-Policy: frame-ancestors ...`, so omitting `SAMEORIGIN` there preserves external customer iframe embeds).

### 2. Shared `ApiRateLimiter` (`backend/services/api_rate_limiter.py`)

- Implements sliding-window / fixed-window atomic Redis counters (`REDIS_URL`) with a **bounded thread-safe in-memory LRU fallback** (`MAX_TRACKED_KEYS = 10,000`) when Redis is unset or momentarily unreachable.
  - *Resilience choice:* Unlike public anonymous `WidgetRateLimiter` (which stays fail-closed `503` in prod), `ApiRateLimiter` degrades gracefully to its in-process memory limiter on Redis blips. Because `api` runs `--workers 1` on the single Lightsail VM, the in-memory fallback still enforces accurate single-node throttling without locking operators or users out of `/api/auth/login` or `/api/chat`.
- Emits `HTTP 429` with `Retry-After` header and exposes `reset_api_rate_limiter_state()` + env overrides (`API_RATE_LIMIT_ENABLED`, per-policy `*_PER_WINDOW` env vars):
  - `auth_login` (`POST /api/auth/login`, `POST /api/auth/github-login`): `15 req / 60s / IP` + `5 failed attempts / 15m / (IP, email)` cooldown.
  - `auth_register` (`POST /api/auth/register`): `5 req / 10m / IP`.
  - `auth_otp_send` (`POST /api/auth/forgot-password`, `POST /api/auth/resend-verification`): `3 req / 10m / email` and `10 req / 10m / IP` (prevents Resend/SMTP quota exhaustion & email bombing).
  - `auth_otp_verify` (`POST /api/auth/verify-otp`, `POST /api/auth/reset-password`, `POST /api/auth/verify-email`): `10 req / 10m / IP` + hard **5-strike OTP deletion** per `(purpose, email)`.
  - `file_upload` (`POST /api/documents/upload`, `POST /api/files/upload-dataset`, `POST /api/auth/avatar`, `POST /api/chatbot/assets`): `15 req / 5m / user` and `30 req / 5m / IP`.
  - `dashboard_chat` (`POST /api/chat`, `POST /api/chat/stream`): default `120 req / 60s / user` (`CHAT_RATE_LIMIT_PER_MIN`, accommodating 50–100 query offline benchmark suites `pillar1_sql.py` / `pillar2_rag.py` while stopping sustained bot abuse).

### 3. Auth, CSPRNG Purpose-Scoped OTPs & Prod API Hygiene (`backend/routers/users.py`, `backend/main.py`)

1. **Cryptographic, Purpose-Bound HMAC OTPs (Zero DB Migration):**
   - Generate 6-digit OTP codes with `f"{secrets.randbelow(900_000) + 100_000:06d}"` (replacing `random.randint`).
   - Store `PasswordResetOTP.otp_code` as `v2:{purpose}:{hmac_hex}` where `purpose` is `"verify_email"` or `"reset_password"` and `hmac_hex = hmac.new(SECRET_KEY.encode(), f"{purpose}:{email.lower()}:{code}".encode(), hashlib.sha256).hexdigest()`.
   - Strictly reject unprefixed plaintext `otp_code` rows and verify digests with `hmac.compare_digest` (`tests/test_enterprise_identity.py` updated to use the helper `build_otp_record_code("reset_password", email, "654321")`).
   - Delete prior `PasswordResetOTP` rows for `(email, purpose)` before inserting a newly issued OTP so attackers cannot stack multiple concurrent valid codes.
   - Track failed OTP verifications per `(purpose, email)` (5 strikes within 10 minutes); on strike 5, delete the `PasswordResetOTP` row from PostgreSQL immediately and return `400/429` requiring a fresh OTP request.
2. **Anti-Enumeration & Production Error/Docs Hygiene:**
   - `POST /api/auth/resend-verification` returns a uniform `200 {"message": "If an unverified account exists with that email, a verification code has been sent."}` whether the email is unknown, already verified, or resent (matching `/forgot-password`).
   - Suppress raw `DEBUG:` email/OTP prints and sanitize `500` `HTTPException` / unhandled exception payloads when `ENVIRONMENT=production` (logging full tracebacks server-side while returning generic safe messages to clients).
   - When `ENVIRONMENT=production`, instantiate `FastAPI(..., docs_url=None, redoc_url=None, openapi_url=None)` so `/docs`, `/redoc`, and `/openapi.json` return `404` in production while remaining active in development/test mode.

### 4. Zero-RAM Malware Disarming & Crash-Safe File Uploads (`backend/services/upload_security.py`)

1. **Bounded Chunked Upload Reader (`stream_upload_to_tempfile` & `read_upload_bytes_bounded`):**
   - Reads `UploadFile` in `64 KB` chunks, validates magic bytes on chunk 0, updates SHA-256 incrementally, and aborts/unlinks immediately with `HTTP 413` if cumulative bytes exceed `max_bytes` (`25 MB` RAG documents, `25 MB` CSV/XLSX datasets, `15 MB` legacy `.xls`, `5 MB` user avatars, `1 MB` widget assets).
   - Sanitizes filenames via `os.path.basename` + control-character/path-separator stripping across `files.py`, `documents.py`, and `users.py`.
2. **Spreadsheet Bomb, Macro/XXE & Memory Guard (`inspect_tabular_upload_safety` & `tabular_reader.py`):**
   - For `.xlsx`: inspects ZIP central directory via `zipfile.ZipFile` *before* `pandas.read_excel`, rejecting archives with `> 250` entries, `> 100 MB` total uncompressed bytes (`MAX_XLSX_UNCOMPRESSED_BYTES`), `> 50:1` compression ratio (overall or any entry > 1 MB uncompressed), embedded macros (`vbaProject.bin`), or XML DTD/entity declarations (`<!DOCTYPE`, `<!ENTITY` in first/streamed XML chunks).
   - For `.xls`: enforces Compound File Binary magic (`\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1`) and `15 MB` size cap, rejecting HTML/XML masquerading as `.xls`.
   - For `.csv`: rejects NUL bytes and executable/script magic headers (`MZ`, `\x7fELF`, `#!`).
   - Enforces DataFrame cardinality bounds (`MAX_DATASET_ROWS = 200,000`, `MAX_DATASET_COLS = 250`, env-configurable) immediately during/after `read_tabular_file` so downstream profiling and AutoML cannot OOM the `1536m` `api` container.
   - **CSV Formula-Injection Neutralization at Download Boundary:** Keep raw cell values intact in storage so pandas/AutoML/charts never see mutated numeric strings; neutralize leading formula triggers (`=`, `+`, `-`, `@`, `\t`, `\r`) when streaming CSV downloads from `GET /api/files/datasets/{id}/download`, exempting valid signed numeric/currency/percentage literals (e.g. `-42.5`, `-$1,200.00`, `+12.5%`).
3. **PDF Active-Content Disarming (`inspect_pdf_active_content` wired into `documents.py` / `extractors.py`):**
   - Scans PDF catalog/objects before full text/vision extraction and rejects files containing `/JavaScript`, `/JS`, `/Launch`, `/RichMedia`, or `/EmbeddedFiles` (`HTTP 400`) alongside the existing `MAX_PAGE_BUDGET = 100` and `PDF_DEADLINE_SECONDS = 60.0` guards.
4. **Raster Image Verification & Re-Encoding (`verify_and_reencode_image` in `upload_security.py`):**
   - Used by both `users.py` (`upload_user_avatar`, max `5 MB`) and `widget_asset_service.py` (`store_asset`, max `1 MB`).
   - Validates raster magic bytes (`PNG`, `JPEG`, `WEBP`, `GIF` — strictly rejecting `SVG`), opens with Pillow under `Image.MAX_IMAGE_PIXELS = 16_000_000` (blocking decompression bombs), verifies structural integrity, and **re-encodes a clean raster image** (stripping EXIF metadata and any appended polyglot payload bytes; `tests/test_widget_appearance.py` updated to assert valid 1x1 PNG magic & dimensions).
   - Stores user avatars via `storage_service` (`avatars/avatar_u{id}_{hash}.{ext}`, surviving Docker container recreates on R2) with local fallback compatibility, and serves both `/api/auth/avatar/{filename}` and `/api/widget/assets/{asset_id}` with `X-Content-Type-Options: nosniff`, `Content-Disposition: inline`, and `Content-Security-Policy: default-src 'none'; sandbox`.

### 5. Supply-Chain CI Gates (`.github/workflows/ci-cd.yml`)

- Audit `backend/requirements.txt` (`pip-audit`) and `package.json` / `package-lock.json` (`npm audit --audit-level=high`), upgrade/patch vulnerable dependencies (recording an explicit `--ignore-vuln` flag with justification only if an upstream transitive advisory has no published fix), and remove `continue-on-error: true` from both security audit steps in `.github/workflows/ci-cd.yml`.

### 6. Automated Production Security & Hygiene Verifier (`backend/scripts/run_prod_security_audit.py` & Runbook)

- **`backend/scripts/run_prod_security_audit.py`:**
  - `--offline` mode (`$0`, runs in CI and locally): validates `deploy/Caddyfile`, `deploy/lightsail_setup.sh`, `deploy/cloudflare_ufw_lockdown.sh`, `docker-compose.prod.yml`, `Dockerfile`, `public/_headers`, `vercel.json`, and runs in-process `ENVIRONMENT=production` probes verifying `/docs` & `/openapi.json` `404`, security headers, evil-origin CORS non-reflection, `/embed` `frame-ancestors` preservation, OTP 5-strike lockout + cross-purpose rejection, `.xlsx` zip-bomb & PDF `/JavaScript` & polyglot image rejection, and `ApiRateLimiter` `429` + `Retry-After`.
  - Live mode (`--api-url https://api.<domain> --app-url https://app.<domain>`): executes safe, non-destructive black-box HTTP checks against live production (HTTPS/TLS & HSTS, Cloudflare edge presence, SPA & API security headers, `/health/live` & `/health/ready`, `/docs` & `/openapi.json` `404`, unauthorized CORS preflight check, oversized payload `413` check) and outputs a deterministic pass/fail table with non-zero exit code on failure.
- **`docs/setup/PROD_SECURITY_HARDENING_RUNBOOK.md`:** Step-by-step 10-minute operator checklist for Cloudflare Free DNS/SSL (`Full (Strict)`)/Bot Fight Mode/WAF rules, updating `PROD_HEALTH_URL`, running `sudo bash deploy/cloudflare_ufw_lockdown.sh --apply` on Lightsail, and running `run_prod_security_audit.py` post-deploy.

---

## Builder-Check Calls Made

1. **Cloudflare Pages `public/_headers` is the live SPA header source:** `.github/workflows/ci-cd.yml` deploys the live frontend (`app.dataspeak.live` / `www.dataspeak.live`) to Cloudflare Pages rather than Vercel (`vercel.json` has `git.deploymentEnabled: false`). We configure full security headers in `public/_headers` (preserving route `Cache-Control` rules) and mirror them in root `vercel.json`, leaving `demo-sites/*/vercel.json` untouched.
2. **Two-hop IP trust chain & existing pytest compatibility:** Caddy sets `trusted_proxies` to Cloudflare CIDRs (`client_ip_headers Cf-Connecting-Ip X-Forwarded-For`) and forwards verified `{client_ip}`; Uvicorn drops `--forwarded-allow-ips=*` in favor of `--forwarded-allow-ips=127.0.0.1` while `docker-compose.prod.yml` sets `TRUSTED_PROXIES=127.0.0.1,::1,172.16.0.0/12`. Both `widget.extract_client_ip` and legacy `widget.get_client_ip` remain backward-compatible, and `tests/test_public_sql_safety_tool.py` explicitly opts into `TRUSTED_PROXIES="testclient"`.
3. **CSV formula neutralization at download boundary + signed number exemption:** Raw dataset files stay unmodified in storage so pandas/AutoML/charts never treat negative numbers (`-42.5`, `-$1,200.00`) as quoted strings; CSV formula neutralization runs on `GET /api/files/datasets/{id}/download` and exempts valid signed numeric/currency/percentage literals.
4. **Graceful single-node fallback on Redis blips + benchmark-safe chat limit:** `ApiRateLimiter` falls back to its bounded in-memory limiter if Redis blips (avoiding `503` login/chat lockouts on the single-worker VM) and defaults `CHAT_RATE_LIMIT_PER_MIN=120` so 50–100 query benchmark suites (`pillar1_sql.py`, `pillar2_rag.py`) pass without hitting `429`.
5. **Strict `v2:` HMAC OTPs & unconditional Pillow re-encoding:** Plaintext unprefixed `PasswordResetOTP` rows are rejected (`tests/test_enterprise_identity.py` updated to use the `v2:reset_password:` helper), and widget assets + avatars are unconditionally re-encoded via Pillow (`tests/test_widget_appearance.py` updated to assert valid decoded 1x1 PNG rather than raw input byte identity).
6. **Standalone `cloudflare_ufw_lockdown.sh` (`--apply` / `--rollback`):** Kept separate from `lightsail_setup.sh` so `<ip>.sslip.io` bootstrap hosts never lock out HTTP checks before Cloudflare orange-cloud DNS and `PROD_HEALTH_URL` are active.
