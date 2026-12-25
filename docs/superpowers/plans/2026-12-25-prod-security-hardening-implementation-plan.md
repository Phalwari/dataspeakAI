# Production Security, Malware Disarming, DDoS Edge Shield & Crash Resilience (`SEC-PROD-1`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Harden DataSpeakAI for public-domain production traffic against account/OTP takeover, spoofed-IP rate-limit bypasses, DDoS floods, malicious/decompression-bomb uploads, OOM crashes on the 4 GB Lightsail VM, dependency CVEs, and live deployment drift.

**Architecture:** Volumetric floods and direct-to-IP scans are absorbed upstream via Cloudflare Free + standalone Lightsail UFW Cloudflare-CIDR lockdown + hardened host Caddy (`trusted_proxies`, `30MB` body cap, timeouts, `{client_ip}` forwarding) into a locked-down Uvicorn container (`--forwarded-allow-ips=127.0.0.1`, `TRUSTED_PROXIES=127.0.0.1,::1,172.16.0.0/12`). Inside FastAPI, a shared Redis-with-in-memory-fallback `ApiRateLimiter`, purpose-scoped HMAC-SHA256 OTPs (zero DB migration), and a streaming zero-RAM `upload_security` disarming layer protect every auth, chat, and file upload surface, verified in CI and against live URLs by `run_prod_security_audit.py`.

**Tech Stack:** FastAPI, Starlette ASGI Middleware, Redis (`redis-py` + thread-safe LRU fallback), Python `secrets`/`hmac`/`zipfile`, Pillow (`PIL`, `formats=["PNG","JPEG","WEBP","GIF"]`), PyMuPDF (`fitz`), Pandas, Caddy v2, UFW + `fail2ban`, Cloudflare Pages (`public/_headers`), GitHub Actions (`pip-audit` + `npm audit`), Pytest.

**Spec:** [`docs/superpowers/specs/2026-12-25-prod-security-hardening-design.md`](../specs/2026-12-25-prod-security-hardening-design.md)

## Global Constraints

- Zero new Alembic migrations: Alembic single head MUST remain `036_workplace_messaging_channels` (`tests/test_si4_migration_036.py`).
- Memory budget on 4 GB Lightsail VM (`3,448 MB` reserved across `postgres`, `redis`, `api` `1536m`, `worker` `1100m`): `0 MB` new background daemons and `< 32 MB` transient peak overhead per upload check.
- Strict LF (`\n`, zero `\r\n`) line endings on every file under `deploy/` (`Caddyfile`, `lightsail_setup.sh`, `cloudflare_ufw_lockdown.sh`, `backup_db.sh`, `init_local_pg.sql`, `migrate_neon_to_local.sh`), verified by `tests/test_cloud_deployment_configs.py`.
- Preserve `git.deploymentEnabled: false` in root `vercel.json` and leave `demo-sites/{cloudpulse,medvista,northstar}/vercel.json` unmodified.
- Preserve all route-specific `Cache-Control` rules in `public/_headers` (`tests/test_seo_contracts.py`).
- Never send `X-Frame-Options` on `/embed/*` or `/api/widget/embed/*` (which enforce per-widget `Content-Security-Policy: frame-ancestors ...`), and preserve `microphone=(self)` in `Permissions-Policy` so Web Voice Support works.

## Review Focus

1. **EXIF-rotated phone JPEGs & RGBA/animated GIF image re-encoding:** `verify_and_reencode_image` must apply `ImageOps.exif_transpose` before saving, convert RGBA/palette modes safely when needed, restrict `Image.open(..., formats=["PNG", "JPEG", "WEBP", "GIF"])` so `MicImagePlugin`/`TiffImagePlugin` never load, and handle GIFs cleanly without infinite `n_frames` loops (pinned in Task 3).
2. **Email case & whitespace variations across OTP issue, verify, and strike counters:** `"  Alice@Example.com "` and `"alice@example.com"` must normalize to `email.strip().lower()` across HMAC digest generation, DB lookup/deletion, and 5-strike tracking so users aren't locked out by casing and attackers can't bypass strikes via uppercase characters (pinned in Task 2).
3. **Legitimate multi-MB `xl/sharedStrings.xml` & negative financial numbers (`-42.5`, `-$1,200.00`, `+12.5%`):** `.xlsx` XML entity scanning must stream chunks rather than rejecting large valid string tables, and CSV download neutralization must preserve signed numeric/currency/percentage literals while neutralizing `=-1+1` and `-@SUM(A1)` (pinned in Task 3).
4. **IPv6 visitor IPs & IPv4 `:port` entries in `X-Forwarded-For`:** `extract_client_ip` must parse IPv6 literals (`2606:4700::1234`) and strip optional IPv4 `:port` suffixes (`203.0.113.9:54321`) without throwing or collapsing into the proxy gateway bucket (pinned in Task 1).
5. **Non-destructive live production audit execution:** `run_prod_security_audit.py --api-url ...` must never mutate DB state, trigger outbound OTP emails, or send multi-30MB payloads unless `--include-oversize-probe` or bounded expectation checks are safe (pinned in Task 5).

---

### Task 1: Verified Two-Hop Client IP Extraction & Shared `ApiRateLimiter`

**Files:**
- Create: `backend/services/client_ip.py`
- Create: `backend/services/api_rate_limiter.py`
- Modify: `backend/routers/widget.py:38-98`
- Modify: `backend/routers/public_tools.py:57-66`
- Modify: `tests/test_public_sql_safety_tool.py:20-35,123-138`
- Create: `tests/test_prod_security_hardening.py`

**Interfaces:**
- Produces in `backend/services/client_ip.py`:
  - `is_ip_in_trusted_proxies(ip_str: str, trusted_proxies_cfg: Optional[str] = None) -> bool` (honors literal `"testclient"` token ONLY when `"testclient"` is explicitly in `trusted_proxies_cfg` / `TRUSTED_PROXIES` AND `os.getenv("ENVIRONMENT", "development").lower() != "production"`).
  - `extract_client_ip(request: Request, trusted_proxies_cfg: Optional[str] = None) -> str` (right-to-left `X-Forwarded-For` walk when `request.client.host` is trusted, falling back to `X-Real-IP` from trusted proxy if XFF absent; strips IPv4 `:port` suffixes; validates IPv4/IPv6 via `ipaddress.ip_address`; ignores XFF when direct peer is untrusted).
- Produces in `backend/services/api_rate_limiter.py`:
  - `class ApiRateLimiter`:
    - `check_or_raise(self, bucket: str, key: str, *, limit: int, window_seconds: int, detail: Optional[str] = None) -> None` (raises `HTTPException(status_code=429, detail=..., headers={"Retry-After": str(retry_after)})`; uses Redis atomic fixed/sliding window when `REDIS_URL` is reachable, degrading gracefully on `redis.RedisError` to thread-safe bounded LRU `MAX_TRACKED_KEYS = 10_000`; respects `API_RATE_LIMIT_ENABLED=false` kill-switch).
    - `record_failure(self, bucket: str, key: str, *, window_seconds: int) -> int` (increments and returns current strike count within `window_seconds`).
    - `get_failures(self, bucket: str, key: str) -> int`
    - `clear_failures(self, bucket: str, key: str) -> None`
    - `reset(self) -> None`
  - Singleton `api_rate_limiter = ApiRateLimiter()` and `reset_api_rate_limiter_state() -> None`.

- [ ] **Step 1: Write failing unit & spoofing tests in `tests/test_prod_security_hardening.py` and update `tests/test_public_sql_safety_tool.py`**

Add Task 1 tests in `tests/test_prod_security_hardening.py`:
- `test_extract_client_ip_handles_ipv6_and_ipv4_with_port` (verifies `2606:4700::1234` and `203.0.113.9:54321` behind trusted `172.18.0.1` in `172.16.0.0/12`, and verifies `"testclient"` token is ignored when `ENVIRONMENT=production`).
- `test_public_tools_ignores_spoofed_xff_when_peer_untrusted` (verifies `public_tools` no longer trusts spoofed `X-Forwarded-For` when `TRUSTED_PROXIES` is unset).
- `test_api_rate_limiter_enforces_429_retry_after_and_redis_fallback` (verifies `429` + `Retry-After`, LRU cap eviction, and seamless fallback to in-memory enforcement when `redis_client.pipeline()` raises `ConnectionError`).
Update `tests/test_public_sql_safety_tool.py` `client` fixture to set `monkeypatch.setenv("TRUSTED_PROXIES", "testclient")`.

- [ ] **Step 2: Run pytest to verify Task 1 tests fail**

Run: `python -m pytest tests/test_prod_security_hardening.py tests/test_public_sql_safety_tool.py -q`
Expected: FAIL (`ModuleNotFoundError: No module named 'services.client_ip'`).

- [ ] **Step 3: Implement `backend/services/client_ip.py`, `backend/services/api_rate_limiter.py`, and wire `widget.py` + `public_tools.py`**

Re-export `extract_client_ip` and `_is_ip_in_trusted_proxies = is_ip_in_trusted_proxies` in `backend/routers/widget.py` (keeping `get_client_ip` intact for `test_phase2_1_hardening_regression.py`), and replace `_extract_client_ip` in `backend/routers/public_tools.py` with `extract_client_ip(request)`.

- [ ] **Step 4: Run Task 1 and existing security regression tests**

Run: `python -m pytest tests/test_prod_security_hardening.py tests/test_public_sql_safety_tool.py tests/test_phase2_security_qa_followups.py tests/test_phase2_1_hardening_regression.py -q`
Expected: PASS.

- [ ] **Step 5: Commit Task 1**

```bash
git add docs/superpowers/specs/2026-12-25-prod-security-hardening-design.md docs/superpowers/plans/2026-12-25-prod-security-hardening-implementation-plan.md backend/services/client_ip.py backend/services/api_rate_limiter.py backend/routers/widget.py backend/routers/public_tools.py tests/test_public_sql_safety_tool.py tests/test_prod_security_hardening.py
git commit -m "feat(security): add verified client_ip extractor and resilient ApiRateLimiter"
```

---

### Task 2: CSPRNG Purpose-Scoped HMAC OTPs, 5-Strike Lockout & Prod API Hygiene

**Files:**
- Modify: `backend/routers/users.py:45-235,355-390,560-744`
- Modify: `backend/routers/chat.py:1231-1255`
- Modify: `backend/main.py:85-225`
- Modify: `tests/test_enterprise_identity.py:1005-1025`
- Modify: `tests/test_prod_security_hardening.py`

**Interfaces:**
- Consumes: `extract_client_ip` from `services.client_ip`; `api_rate_limiter` from `services.api_rate_limiter`.
- Produces in `backend/routers/users.py`:
  - `OTP_PURPOSE_VERIFY_EMAIL = "verify_email"` and `OTP_PURPOSE_RESET_PASSWORD = "reset_password"`.
  - `generate_secure_otp_code() -> str` (`f"{secrets.randbelow(900_000) + 100_000:06d}"`).
  - `build_otp_record_code(purpose: str, email: str, otp_code: str, secret_key: Optional[str] = None) -> str` -> returns `f"v2:{purpose}:{hmac_sha256_hex}"` over `f"{purpose}:{email.strip().lower()}:{otp_code.strip()}"`.
  - `verify_otp_record_code(stored_value: str, *, purpose: str, email: str, candidate_code: str, secret_key: Optional[str] = None) -> bool` -> rejects any string not starting with `f"v2:{purpose}:"`, compares digest via `hmac.compare_digest`.
- Produces in `backend/main.py`:
  - `create_fastapi_app(env_mode: Optional[str] = None) -> FastAPI` or module-level `FastAPI` disabling `docs_url`, `redoc_url`, `openapi_url` when `ENVIRONMENT == "production"`, plus `SecurityHeadersMiddleware` (`X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), geolocation=(), payment=(), usb=(), microphone=(self)`, `Strict-Transport-Security: max-age=31536000; includeSubDomains` when `ENVIRONMENT == "production"`, and `X-Frame-Options: SAMEORIGIN` on all paths EXCEPT `/embed/*` and `/api/widget/embed/*`) and production unhandled `Exception` handler returning generic `500 {"detail": "Internal server error"}`.

- [ ] **Step 1: Write failing auth/OTP/hygiene tests in `tests/test_prod_security_hardening.py`**

Add Task 2 tests:
- `test_otp_purpose_isolation_and_plaintext_row_rejection` (`verify_email` OTP rejected on `/api/auth/verify-otp` & `/api/auth/reset-password`; raw `"123456"` DB row rejected).
- `test_otp_5_strike_lockout_deletes_active_otp_and_normalizes_email` (`test_otp_email_case_and_whitespace_normalized_across_flow_and_strikes`: 4 wrong guesses with mixed-case `"  Victim@Example.com "` followed by 5th wrong guess deletes the DB OTP row so a 6th attempt with the *correct* OTP fails).
- `test_issuing_new_otp_replaces_prior_same_purpose_otp` (requesting `/forgot-password` twice invalidates the first OTP while leaving an active `verify_email` OTP untouched).
- `test_resend_verification_returns_uniform_200_anti_enumeration` (unknown email, already-verified email, and unverified email all return HTTP `200` with identical `"If an unverified account exists with that email, a verification code has been sent."` message).
- `test_auth_and_chat_rate_limits_enforce_429` (verifies `auth_login`, `auth_otp_send`, and `CHAT_RATE_LIMIT_PER_MIN` override).
- `test_prod_disables_openapi_docs_sets_route_aware_headers_and_sanitizes_500`.

- [ ] **Step 2: Run pytest to verify Task 2 tests fail**

Run: `python -m pytest tests/test_prod_security_hardening.py -k "otp or resend_verification or auth_and_chat or prod_disables" -q`
Expected: FAIL.

- [ ] **Step 3: Implement OTP HMAC + 5-strike lockout + rate limits in `users.py` & `chat.py`, prod headers/docs/500 hygiene in `main.py`, and update `tests/test_enterprise_identity.py`**

Pin spec thresholds (all env-overridable):
- `auth_login`: `15 / 60s / IP` + `5 failed logins / 900s / (IP, email)` (`429`).
- `auth_register`: `5 / 600s / IP`.
- `auth_otp_send`: `3 / 600s / email` and `10 / 600s / IP`.
- `auth_otp_verify`: `10 / 600s / IP` + 5-strike deletion per `(purpose, email)` (`600s` window).
- `dashboard_chat` (`POST /api/chat` in `backend/routers/chat.py`): `int(os.getenv("CHAT_RATE_LIMIT_PER_MIN", "120")) / 60s / user_id`.
- Sanitize `register_user` and `forgot_password` `500` error details and gate `DEBUG:` prints behind `ENVIRONMENT != "production"`.
- Update `tests/test_enterprise_identity.py:L1009-L1021` to use `build_otp_record_code("reset_password", admin_a.email, "654321")`.

- [ ] **Step 4: Run Task 2 and existing auth/identity/widget test suites**

Run: `python -m pytest tests/test_prod_security_hardening.py tests/test_enterprise_identity.py tests/test_rbac_capabilities.py -q`
Expected: PASS (remembering to call `reset_api_rate_limiter_state()` in test setup/autouse fixture inside `test_prod_security_hardening.py` if needed).

- [ ] **Step 5: Commit Task 2**

```bash
git add backend/routers/users.py backend/routers/chat.py backend/main.py tests/test_enterprise_identity.py tests/test_prod_security_hardening.py
git commit -m "feat(security): harden OTPs with purpose-bound HMAC, 5-strike lockout, and prod API hygiene"
```

---

### Task 3: Zero-RAM Malware Disarming, Bomb/Active-Content Guards & Safe CSV/Image Handling

**Files:**
- Create: `backend/services/upload_security.py`
- Modify: `backend/routers/files.py:50-126,405-426`
- Modify: `backend/services/tabular_reader.py:63-120`
- Modify: `backend/routers/documents.py:624-705`
- Modify: `backend/ingestion/extractors.py:73-125`
- Modify: `backend/routers/users.py:444-555`
- Modify: `backend/services/widget_asset_service.py:1-64`
- Modify: `backend/routers/chatbot_config.py:89-102`
- Modify: `backend/routers/widget.py` (asset response headers around `/api/widget/assets/{asset_id}`)
- Modify: `tests/test_widget_appearance.py:245-265`
- Modify: `tests/test_prod_security_hardening.py`

**Interfaces:**
- Consumes: `api_rate_limiter` (`file_upload`: `15 / 300s / user`, `30 / 300s / IP`), `extract_client_ip`, `storage_service`.
- Produces in `backend/services/upload_security.py`:
  - Constants: `CHUNK_SIZE_BYTES = 65_536`, `MAX_DOCUMENT_BYTES = 25 * 1024 * 1024`, `MAX_DATASET_BYTES = 25 * 1024 * 1024`, `MAX_XLS_BYTES = 15 * 1024 * 1024`, `MAX_AVATAR_BYTES = 5 * 1024 * 1024`, `MAX_WIDGET_ASSET_BYTES = 1 * 1024 * 1024`, `MAX_XLSX_ENTRIES = 250`, `MAX_XLSX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024`, `MAX_XLSX_COMPRESSION_RATIO = 50.0`, `MAX_IMAGE_PIXELS = 16_000_000`.
  - `class UploadSecurityError(ValueError)` (carries `status_code: int = 400`).
  - `sanitize_upload_filename(raw_name: Optional[str], default_name: str) -> str`
  - `async def stream_upload_to_tempfile(upload_file: UploadFile, *, max_bytes: int, suffix: str, first_chunk_validator: Optional[Callable[[bytes], None]] = None) -> Tuple[str, int, str]` -> returns `(tmp_path, size_bytes, sha256_hex)`; raises `HTTPException(413)` immediately on `size > max_bytes` and unlinks `tmp_path`.
  - `async def read_upload_bytes_bounded(upload_file: UploadFile, *, max_bytes: int) -> bytes` -> reads in 64 KB chunks; raises `HTTPException(413)` above `max_bytes` or `HTTPException(400)` on empty.
  - `inspect_tabular_upload_safety(file_path: str, ext: str) -> None` -> checks `.xlsx` ZIP entry count, uncompressed total, compression ratio (`>50:1` when uncompressed `> 1 MB`), `vbaProject.bin` macros, and streamed XML chunks for `<!DOCTYPE` / `<!ENTITY`; checks `.xls` OLE2 magic `\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1`; checks `.csv` non-binary/non-executable headers.
  - `enforce_dataframe_bounds(df: pd.DataFrame, *, max_rows: Optional[int] = None, max_cols: Optional[int] = None) -> None` -> defaults `MAX_DATASET_ROWS=200_000`, `MAX_DATASET_COLS=250`.
  - `neutralize_csv_cell(value: Any) -> Any` and `sanitize_csv_file_for_download(file_path: str) -> Iterator[bytes]` -> prefixes strings starting with `=`, `+`, `-`, `@`, `\t`, `\r` (after optional leading whitespace check where applicable: check raw first char in `('=', '+', '-', '@', '\t', '\r')`) with `'`, **exempting** valid signed numeric/currency/percentage literals matching `^[+-]?(?:\$?\d[\d,]*(?:\.\d+)?|\.\d+)%?$`.
  - `inspect_pdf_active_content(file_path: str) -> None` -> rejects PDFs containing `/JavaScript`, `/JS`, `/Launch`, `/RichMedia`, or `/EmbeddedFiles` tokens/xref objects (`UploadSecurityError` -> `HTTP 400`).
  - `verify_and_reencode_image(data: bytes, *, max_bytes: int, max_pixels: int = 16_000_000) -> Tuple[bytes, str, str]` -> validates magic bytes (`png`, `jpg`, `webp`, `gif`), opens with `Image.open(BytesIO(data), formats=["PNG", "JPEG", "WEBP", "GIF"])` under bounded pixel check (`width * height <= max_pixels`), applies `ImageOps.exif_transpose` for single-frame images, re-encodes into a fresh `BytesIO` buffer (stripping EXIF & trailing polyglot bytes), and returns `(clean_bytes, ext, content_type)`.

- [ ] **Step 1: Write failing upload security & malware-disarming tests in `tests/test_prod_security_hardening.py` and update `tests/test_widget_appearance.py`**

Add Task 3 tests:
- `test_dataset_upload_enforces_streaming_size_cap_and_rejects_xlsx_zip_macro_xxe_bombs` (tests `413` above `MAX_DATASET_BYTES`, `400` on 100:1 `.xlsx` zip bomb, `400` on `xl/vbaProject.bin`, `400` on `<!ENTITY` XXE in `xl/workbook.xml`, and `400` on HTML masquerading as `.xls`).
- `test_large_shared_strings_xlsx_accepted_and_negative_numbers_preserved_on_csv_download` (valid `.xlsx` passes; downloading a CSV via `GET /api/files/datasets/{id}/download` turns `=CMD|' /C calc'!A0`, `+SUM(A1:A2)`, `-2+3`, `@SUM(1,2)` into `'...` while keeping `-42.5`, `-$1,200.00`, `+12.5%` unchanged, while `GET /api/files/{id}/data` raw analytics rows stay unquoted).
- `test_dataframe_row_and_col_caps_prevent_oom` (`MAX_DATASET_ROWS` / `MAX_DATASET_COLS` env override triggers clean `400` error).
- `test_pdf_with_javascript_or_launch_action_rejected_on_upload` (`POST /api/documents/upload` rejects crafted `%PDF-1.4` containing `/S /JavaScript /JS (app.alert(1))` or `/S /Launch` with `400`, while clean PDF succeeds).
- `test_exif_rotated_jpeg_and_gif_avatar_reencode_cleanly_and_strip_polyglot_payload` (verifies SVG rejected, PNG with trailing `<script>alert(1)</script>` payload has trailing bytes stripped after Pillow re-encode, EXIF-rotated JPEG transposes cleanly, GIF re-encodes safely, avatar persists via `storage_service`, and `GET /api/auth/avatar/{filename}` + `GET /api/widget/assets/{id}` return `X-Content-Type-Options: nosniff` and `Content-Security-Policy: default-src 'none'; sandbox`).
Update `tests/test_widget_appearance.py:L258` to assert `resp.status_code == 200`, PNG magic header `b"\x89PNG\r\n\x1a\n"`, `Content-Security-Policy` sandbox header, and decoded `1x1` dimensions via `PIL.Image.open`.

- [ ] **Step 2: Run pytest to verify Task 3 tests fail**

Run: `python -m pytest tests/test_prod_security_hardening.py -k "xlsx or csv_download or dataframe or pdf_with_javascript or avatar_reencode" -q`
Expected: FAIL (`ModuleNotFoundError: No module named 'services.upload_security'`).

- [ ] **Step 3: Implement `backend/services/upload_security.py` and wire all 4 upload endpoints + `tabular_reader.py` + `extractors.py`**

Ensure `GET /api/files/datasets/{id}/download` streams sanitized CSV (`StreamingResponse` with `Content-Disposition: attachment; filename="..."` and `X-Content-Type-Options: nosniff`) when `dataset.file_type == "csv"`, and returns `FileResponse` with `X-Content-Type-Options: nosniff` for Excel files. Ensure `users.py` `get_avatar_image` loads from `storage_service` (`avatars/{filename}`) first with fallback to `AVATARS_DIR` for legacy local avatars.

- [ ] **Step 4: Run Task 3 and existing upload/RAG/CSV/widget tests**

Run: `python -m pytest tests/test_prod_security_hardening.py tests/test_widget_appearance.py tests/test_storage_routers.py tests/test_hp2_3_csv_analytics.py tests/test_audit_track1_upload_privacy.py -q`
Expected: PASS.

- [ ] **Step 5: Commit Task 3**

```bash
git add backend/services/upload_security.py backend/routers/files.py backend/services/tabular_reader.py backend/routers/documents.py backend/ingestion/extractors.py backend/routers/users.py backend/services/widget_asset_service.py backend/routers/chatbot_config.py backend/routers/widget.py tests/test_widget_appearance.py tests/test_prod_security_hardening.py
git commit -m "feat(security): add zero-RAM upload disarming, bomb guards, and Pillow image re-encoding"
```

---

### Task 4: Edge, Caddy, Lightsail Firewall, Docker Proxy & CI Supply-Chain Hardening

**Files:**
- Create: `deploy/cloudflare_ufw_lockdown.sh` (strict LF `\n`)
- Create: `backend/scripts/check_pip_audit.py`
- Modify: `deploy/Caddyfile` (strict LF `\n`)
- Modify: `deploy/lightsail_setup.sh` (strict LF `\n`)
- Modify: `Dockerfile:48-50`
- Modify: `docker-compose.prod.yml:40-46,115-120`
- Modify: `public/_headers`
- Modify: `vercel.json`
- Modify: `.github/workflows/ci-cd.yml:75-80,110-116,240-260`
- Modify: `tests/test_prod_security_hardening.py`

**Interfaces:**
- Produces:
  - `deploy/cloudflare_ufw_lockdown.sh`: supports `--apply`, `--refresh`, `--rollback`, and `--dry-run` (strict LF `\n`, embedded official Cloudflare IPv4 15 CIDRs + IPv6 7 CIDRs, strict regex CIDR validator `^([0-9]{1,3}\.){3}[0-9]{1,3}/[0-9]{1,2}$` / IPv6 equivalent before running `ufw`).
  - `backend/scripts/check_pip_audit.py`: `evaluate_pip_audit_report(report: dict, ignored_ids: Optional[set[str]] = None) -> Tuple[List[str], List[str]]` returning `(fixable_failures, unfixed_advisories)`; CLI runs `pip-audit -r requirements.txt --format=json` (or `--input-json` for offline tests), prints advisory summary, and exits `1` if `fixable_failures` is non-empty.

- [ ] **Step 1: Write failing infra/header/CI audit contract tests in `tests/test_prod_security_hardening.py`**

Add Task 4 tests:
- `test_deploy_caddyfile_cloudflare_ufw_and_lightsail_security_contracts` (asserts strict LF `\n` across all `deploy/*` files including `cloudflare_ufw_lockdown.sh`; `Caddyfile` contains `trusted_proxies static`, `Cf-Connecting-Ip`, `max_size 30MB`, `Strict-Transport-Security`, `@not_embed`, `flush_interval -1`, `header_up X-Forwarded-For {client_ip}`; `lightsail_setup.sh` configures `fail2ban` and `ufw limit 22/tcp`; `cloudflare_ufw_lockdown.sh` supports `--apply`, `--refresh`, `--rollback`, `--dry-run`).
- `test_dockerfile_and_compose_prod_eliminate_wildcard_forwarded_ips` (asserts `--forwarded-allow-ips=*` is absent from both `Dockerfile` and `docker-compose.prod.yml`, `--forwarded-allow-ips=127.0.0.1` is set, and `TRUSTED_PROXIES` defaults to `127.0.0.1,::1,172.16.0.0/12`).
- `test_public_headers_and_vercel_json_enforce_security_headers` (asserts `public/_headers` `/*` block and root `vercel.json` include `Strict-Transport-Security`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy` with `microphone=(self)`, and `X-Frame-Options`, while `demo-sites/*/vercel.json` remain untouched).
- `test_check_pip_audit_blocks_fixable_vulns_and_logs_zero_fix_advisories` (unit-tests `evaluate_pip_audit_report` on synthetic JSON payloads and asserts `.github/workflows/ci-cd.yml` has removed `continue-on-error: true` from both `pip-audit` and `npm audit`).

- [ ] **Step 2: Run pytest to verify Task 4 tests fail**

Run: `python -m pytest tests/test_prod_security_hardening.py -k "caddyfile or wildcard_forwarded or public_headers or check_pip_audit" -q`
Expected: FAIL.

- [ ] **Step 3: Implement `deploy/cloudflare_ufw_lockdown.sh`, `deploy/Caddyfile`, `deploy/lightsail_setup.sh`, `Dockerfile`, `docker-compose.prod.yml`, `public/_headers`, `vercel.json`, `backend/scripts/check_pip_audit.py`, and `.github/workflows/ci-cd.yml`**

CRITICAL: Write `deploy/Caddyfile`, `deploy/lightsail_setup.sh`, and `deploy/cloudflare_ufw_lockdown.sh` with binary-verified LF (`\n`) line endings (never CRLF on Windows—verify `b"\r\n" not in path.read_bytes()`!).

- [ ] **Step 4: Run Task 4, cloud deployment config contracts, SEO contracts, and `npm.cmd audit`**

Run: `python -m pytest tests/test_prod_security_hardening.py tests/test_cloud_deployment_configs.py tests/test_seo_contracts.py -q; npm.cmd audit --audit-level=high`
Expected: PASS and `found 0 vulnerabilities`.

- [ ] **Step 5: Commit Task 4**

```bash
git add deploy/cloudflare_ufw_lockdown.sh deploy/Caddyfile deploy/lightsail_setup.sh Dockerfile docker-compose.prod.yml public/_headers vercel.json backend/scripts/check_pip_audit.py .github/workflows/ci-cd.yml tests/test_prod_security_hardening.py
git commit -m "feat(infra,ci): harden Caddy, Lightsail UFW/fail2ban, SPA headers, and blocking CI audits"
```

---

### Task 5: Automated Production Security & Hygiene Verifier (`run_prod_security_audit.py`) & Cutover Runbook

**Files:**
- Create: `backend/scripts/run_prod_security_audit.py`
- Create: `docs/setup/PROD_SECURITY_HARDENING_RUNBOOK.md`
- Modify: `.github/workflows/ci-cd.yml` (add `$0` offline audit gate step `python backend/scripts/run_prod_security_audit.py --offline` in `backend-ci`)
- Modify: `CHANGELOG.md`
- Modify: `tests/test_prod_security_hardening.py`

**Interfaces:**
- Consumes: Tasks 1–4 modules and static config files.
- Produces in `backend/scripts/run_prod_security_audit.py`:
  - `dataclass CheckResult(check_id: str, category: str, passed: bool, detail: str)`
  - `run_offline_audit(repo_root: Path) -> List[CheckResult]` (checks all static infra contracts + spins up an isolated `ENVIRONMENT=production` FastAPI `TestClient` against a temporary SQLite DB to verify `/docs` & `/openapi.json` `404`, API security headers, `/embed` `frame-ancestors` without `X-Frame-Options`, evil-origin CORS non-reflection, OTP 5-strike lockout + cross-purpose rejection, `.xlsx` zip-bomb & PDF `/JavaScript` & polyglot avatar rejection, and `ApiRateLimiter` `429` + `Retry-After`).
  - `run_live_audit(api_url: str, app_url: Optional[str] = None, *, transport: Optional[httpx.BaseTransport] = None, timeout: float = 15.0) -> List[CheckResult]` (strictly non-destructive `GET`/`OPTIONS` black-box probes: HTTPS enforcement, `/health/live` & `/health/ready` `200`, `/docs` & `/openapi.json` `404`, API & SPA `Strict-Transport-Security` + `X-Content-Type-Options: nosniff` + `Referrer-Policy` + `Permissions-Policy`, evil-origin `Origin: https://evil-attacker.invalid` CORS credential non-reflection, and Cloudflare edge header report).
  - CLI entrypoint supporting `--offline`, `--api-url`, `--app-url`, `--json`, exiting `0` iff all checks pass else `1`.

- [ ] **Step 1: Write failing offline & mock-live audit runner tests in `tests/test_prod_security_hardening.py`**

Add Task 5 tests:
- `test_run_offline_prod_security_audit_passes_all_checks` (asserts `run_offline_audit(REPO_ROOT)` returns `>= 12` checks and `all(c.passed for c in results)`).
- `test_live_audit_mode_is_strictly_non_destructive_and_detects_misconfigurations` (uses `httpx.MockTransport` to verify: (a) only safe `GET`/`OPTIONS`/`HEAD` requests are sent—zero mutating `POST` to auth/OTP/DB, (b) compliant mock prod responses pass with `0` failures, and (c) exposed `/docs` `200`, missing HSTS, or reflected `Access-Control-Allow-Credentials: true` on `https://evil-attacker.invalid` fails the specific check and causes CLI exit code `1`).

- [ ] **Step 2: Run pytest to verify Task 5 tests fail**

Run: `python -m pytest tests/test_prod_security_hardening.py -k "prod_security_audit or live_audit_mode" -q`
Expected: FAIL (`ModuleNotFoundError: No module named 'scripts.run_prod_security_audit'`).

- [ ] **Step 3: Implement `backend/scripts/run_prod_security_audit.py`, `docs/setup/PROD_SECURITY_HARDENING_RUNBOOK.md`, wire CI step in `.github/workflows/ci-cd.yml`, and update `CHANGELOG.md`**

Document the exact 10-minute Cloudflare Free DNS/SSL (`Full (Strict)`)/Bot Fight Mode/WAF setup, `PROD_HEALTH_URL` secret update, `sudo bash deploy/cloudflare_ufw_lockdown.sh --apply` (& `--rollback`), and live `python backend/scripts/run_prod_security_audit.py --api-url https://api.<domain> --app-url https://app.<domain>` verification command in `docs/setup/PROD_SECURITY_HARDENING_RUNBOOK.md`.

- [ ] **Step 4: Run full verification gates (`run_prod_security_audit.py --offline`, pytest, benchmarks smoke, frontend typecheck/test/build, `trail.cmd check`)**

Run:
- `python backend/scripts/run_prod_security_audit.py --offline`
- `python -m pytest tests/test_prod_security_hardening.py tests/test_cloud_deployment_configs.py tests/test_seo_contracts.py tests/test_si4_migration_036.py -q`
- `npm.cmd run typecheck; npm.cmd test; npm.cmd run build; npm.cmd audit --audit-level=high`
- `trail.cmd check --base origin/main`
Expected: All commands exit `0` (verify single Alembic head `036_workplace_messaging_channels` and zero source conflicts in `trail.cmd check`).

- [ ] **Step 5: Commit Task 5**

```bash
git add backend/scripts/run_prod_security_audit.py docs/setup/PROD_SECURITY_HARDENING_RUNBOOK.md .github/workflows/ci-cd.yml CHANGELOG.md tests/test_prod_security_hardening.py
git commit -m "feat(security): add automated prod security & hygiene audit runner and cutover runbook"
```
