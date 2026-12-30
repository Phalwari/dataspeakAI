# Phase GR-1 — First-Party Telemetry, Cross-Host Attribution & Embed Referral Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build cookie-free self-hosted marketing telemetry (`marketing_telemetry_events`), cross-host + GitHub OAuth signup attribution on `tenants`, plan-gated `?utm_source=` referral links on `widget.js` and `embed.js`, and an Acquisition & Traffic Funnel in `/platform/telemetry` and `/platform/tenants`.

**Architecture:** Additive Alembic migration `040` adds `marketing_telemetry_events` (daily-salted HMAC `visitor_day_hash`, zero raw IPs/cookies) and 5 nullable first-touch `acquisition_*` columns on `tenants`. A rate-limited public ingress (`POST /api/public/telemetry/event`) and SSR-safe client helper (`attribution.ts` + `domains.ts`) preserve first-touch params across `www.dataspeak.live` → `app.dataspeak.live` and GitHub OAuth into `users.py`, while `WidgetApp.tsx` and `src/embed/*` emit attributable referral links and `PlatformTelemetryPage.tsx` / `TenantDetailSheet.tsx` surface the funnel to platform staff.

**Tech Stack:** FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, React 19, Preact (Shadow-DOM widget & embed bundles), TypeScript, Vitest, Pytest.

**Spec:** `docs/superpowers/specs/2026-12-28-phase-gr-1-design.md`

## Global Constraints

- Linear Alembic head advances `039_platform_announcements` → `040_marketing_attribution_and_telemetry`; `tests/test_platform_console_hardening.py` (`upgrade("039_platform_announcements")`) must remain passing.
- Zero raw client IP addresses, zero raw User-Agent strings, and zero referrer paths/queries persisted in `marketing_telemetry_events`.
- `POST /api/public/telemetry/event` rejects `"signup_completed"` (`422`); only server-side tenant creation in `backend/routers/users.py` emits it, and `invite_token` registrations never overwrite `Tenant.acquisition_*` or emit `signup_completed`.
- Bundle budgets: `public/widget.js` `< 30 KB` gzipped (must pass `validate_widget_backlink`), `dist/embed.js` `< 15 KB` gzipped; `0` SSR/prerender `window` access in `src/entry-prerender.tsx`.
- Precision Data Instrument UI rules (`DESIGN.md`): minimum `12px` (`text-xs`) typography, `.tabular-nums` on numbers, zero banned indigo/neon hex tokens (`impeccable.cmd detect --json src/app` returns `[]`).

## Review Focus

1. **Referrer URLs carrying query tokens or self-domain hosts** (e.g., `https://partner.io/cb?token=secret` or `https://app.dataspeak.live/verify-email?email=a@b.com`): `sanitize_referrer_host()` strips scheme/path/query/fragment/port and leading `www.`, returning `"partner.io"` for external hosts and `None` for `dataspeak.live`, `*.dataspeak.live`, `localhost`, and `127.0.0.1` (pinned in Task 2).
2. **Invited team members (`invite_token`) holding prior marketing attribution in browser storage**: `POST /api/auth/register` with `invite_token` + `attribution` payload leaves the existing `Tenant.acquisition_*` columns untouched and writes zero `signup_completed` events (pinned in Task 3).
3. **Existing `getAppHref()` callers with empty storage or pre-existing query strings** (e.g., `getAppHref("/signup?plan=pro")`): returns the unchanged URL when storage is empty (preserving all existing SEO/domain tests) and merges params via `URLSearchParams` without double-`?` or clobbering explicit query keys (pinned in Task 4).
4. **Empty, malformed, or non-JWT `sessionToken` passed to `<dataspeak-ask-bar>` / `<dataspeak-kpi-dashboard>`**: `readShowBrandingClaim(token)` returns `null` without throwing, preventing Shadow-DOM crashes and preventing branding flashes on paid white-label embeds before token exchange completes (pinned in Task 5).
5. **Existing `PlatformConsole.test.tsx` fetch mocks returning `404` for unmocked routes**: `PlatformTelemetryPage.tsx` treats HTTP `404` on `/api/admin/acquisition-telemetry` as unavailable (`acquisition = null`) without pushing to `failed` or firing an error toast, keeping existing `PlatformConsole.test.tsx` green (pinned in Task 6).

---

### Task 1: Migration `040_marketing_attribution_and_telemetry`, ORM Models & Pydantic Schemas (`GR-1.1-A-T01`)

**Files:**
- Create: `backend/migrations/versions/040_marketing_attribution_and_telemetry.py`
- Modify: `backend/models.py` (`Tenant` columns + `MarketingTelemetryEvent` class)
- Modify: `backend/schemas.py` (`PublicTelemetryEventIn`, `SignupAttributionIn`, `AcquisitionTelemetryResponse`, `AdminTenantDetail` + optional `attribution` on `UserCreate` and `GithubLoginRequest`)
- Test: `tests/test_gr1_migration_040.py`

**Interfaces:**
- Consumes: Alembic head `039_platform_announcements` (`backend/migrations/versions/039_platform_announcements.py`)
- Produces:
  - Migration `revision = "040_marketing_attribution_and_telemetry"`, `down_revision = "039_platform_announcements"`
  - `models.MarketingTelemetryEvent` (`marketing_telemetry_events`) with columns `id`, `event_type`, `path`, `utm_source`, `utm_medium`, `utm_campaign`, `utm_content`, `utm_term`, `referrer_host`, `visitor_day_hash`, `tenant_id`, `metadata_json`, `created_at` and indexes `ix_marketing_telemetry_events_id`, `ix_marketing_telemetry_events_visitor_day_hash`, `ix_marketing_telemetry_events_tenant_id`, `ix_marketing_telemetry_created_event`
  - `models.Tenant` nullable columns `acquisition_source`, `acquisition_medium`, `acquisition_campaign`, `acquisition_referrer`, `acquisition_landing_path`
  - `schemas.SignupAttributionIn`, `schemas.PublicTelemetryEventIn` (`event_type: Literal["pageview", "tool_run", "cta_click"]`), `schemas.AcquisitionTelemetryResponse`, and `acquisition_*` fields on `schemas.AdminTenantDetail`

- [ ] **Step 1: Write the failing test**

Create `tests/test_gr1_migration_040.py` with `test_migration_040_single_linear_head_and_roundtrip(tmp_path)`:
- Assert `ScriptDirectory.from_config(cfg).get_heads() == ["040_marketing_attribution_and_telemetry"]`.
- Upgrade a temporary SQLite DB to `"040_marketing_attribution_and_telemetry"`, assert `marketing_telemetry_events` columns and all 4 indexes exist, and assert `tenants` contains the 5 `acquisition_*` nullable columns.
- Downgrade to `"039_platform_announcements"` and verify `marketing_telemetry_events` and the 5 `tenants.acquisition_*` columns are removed, then re-upgrade to `"040_marketing_attribution_and_telemetry"`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_gr1_migration_040.py -v`
Expected: FAIL (head is still `039_platform_announcements` / migration `040` not found).

- [ ] **Step 3: Implement migration, ORM models & Pydantic schemas**

- Add `backend/migrations/versions/040_marketing_attribution_and_telemetry.py` using guarded `_has_table`, `_has_column`, and `_has_index` helpers matching `039_platform_announcements.py`.
- Add the 5 nullable `acquisition_*` columns on `models.Tenant` and add `models.MarketingTelemetryEvent` in `backend/models.py`.
- Add `SignupAttributionIn`, `PublicTelemetryEventIn`, `AcquisitionTelemetryResponse` (and nested daily/source/path/signup models), optional `attribution: Optional[SignupAttributionIn] = None` on `UserCreate` and `GithubLoginRequest`, and the 5 nullable `acquisition_*` fields on `AdminTenantDetail` in `backend/schemas.py`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_gr1_migration_040.py tests/test_platform_console_hardening.py -k "migration_040 or migration_039" -v`
Expected: PASS (both `040` and `039` migration tests green).

- [ ] **Step 5: Commit**

```bash
git add backend/migrations/versions/040_marketing_attribution_and_telemetry.py backend/models.py backend/schemas.py tests/test_gr1_migration_040.py
git commit -m "feat(gr-1): add migration 040, telemetry ORM model, and attribution schemas"
```

---

### Task 2: Marketing Telemetry Service, Public Ingress Router & Non-Credentialed CORS (`GR-1.1-A-T02`)

**Files:**
- Create: `backend/services/marketing_telemetry_service.py`
- Create: `backend/routers/public_telemetry.py`
- Modify: `backend/main.py` (`DecoupledCORSMiddleware` + `app.include_router(public_telemetry.router)`)
- Test: `tests/test_gr1_public_telemetry.py`

**Interfaces:**
- Consumes: `models.MarketingTelemetryEvent`, `schemas.PublicTelemetryEventIn`, `services.client_ip.extract_client_ip`, `services.api_rate_limiter.api_rate_limiter`, `auth.SECRET_KEY`
- Produces:
  - `compute_visitor_day_hash(client_ip: str, user_agent: str, now: datetime | None = None) -> str` (32-char HMAC-SHA256 hex keyed on `auth.SECRET_KEY` and `telemetry:{utc_yyyy_mm_dd}:{client_ip}:{ua[:160]}`)
  - `sanitize_referrer_host(raw_referrer: str | None) -> str | None` (lowercased hostname without leading `www.`, `None` for self-hosts `dataspeak.live`, `*.dataspeak.live`, `localhost`, `127.0.0.1`)
  - `normalize_telemetry_path(raw_path: str) -> str` (leading `/`, query/fragment stripped, max 255 chars)
  - `sanitize_metadata(metadata: dict | None) -> dict | None` (max 8 keys, scalar values stringified/truncated to `<= 120` chars)
  - `record_marketing_event(db: Session, *, event_type: str, path: str, visitor_day_hash: str, utm_source: str | None = None, utm_medium: str | None = None, utm_campaign: str | None = None, utm_content: str | None = None, utm_term: str | None = None, referrer_host: str | None = None, tenant_id: int | None = None, metadata: dict | None = None, commit: bool = True) -> models.MarketingTelemetryEvent | None`
  - `prune_old_marketing_telemetry(db: Session, retention_days: int = 90) -> int`
  - `POST /api/public/telemetry/event` returning HTTP `202 {"recorded": bool}`

- [ ] **Step 1: Write the failing test**

Create `tests/test_gr1_public_telemetry.py` covering:
- `test_public_telemetry_records_event_without_raw_ip_or_ua` (`202 {"recorded": true}`, verifies row contains 32-char hex `visitor_day_hash`, deterministic within same UTC day, differs across UTC dates, zero raw IP/UA persisted).
- `test_sanitize_referrer_host_strips_tokens_and_self_hosts` (**Review Focus #1**: `"https://partner.io/cb?token=secret"` → `"partner.io"`, `"https://www.news.ycombinator.com:8443/item?id=1"` → `"news.ycombinator.com"`, `"https://app.dataspeak.live/verify-email?email=a@b.com"` → `None`, `"https://dataspeak.live/"` → `None`, `"http://localhost:5173/"` → `None`).
- `test_public_telemetry_rejects_signup_completed_with_422`.
- `test_public_telemetry_kill_switch_and_rate_limit` (`MARKETING_TELEMETRY_ENABLED=false` → `202 {"recorded": false}`; exceeding `TELEMETRY_INGEST_LIMIT_PER_MIN` → `429`).
- `test_public_telemetry_cors_allows_marketing_origin_without_credentials` (`OPTIONS` preflight + `POST` from `https://www.dataspeak.live` returns `200`/`202` with `Access-Control-Allow-Origin: https://www.dataspeak.live` and **no** `access-control-allow-credentials` header).
- `test_prune_old_marketing_telemetry_deletes_rows_older_than_90_days`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_gr1_public_telemetry.py -v`
Expected: FAIL (module `marketing_telemetry_service` / route `/api/public/telemetry/event` not found).

- [ ] **Step 3: Implement service, router & CORS rule**

- Create `backend/services/marketing_telemetry_service.py` implementing the exact signatures above.
- Create `backend/routers/public_telemetry.py` exposing `POST /api/public/telemetry/event` with `MARKETING_TELEMETRY_ENABLED` kill-switch (default `"true"`) and `api_rate_limiter.check_or_raise("public_telemetry", client_ip, limit=int(os.getenv("TELEMETRY_INGEST_LIMIT_PER_MIN", "60")), window_seconds=60)`.
- Update `DecoupledCORSMiddleware` in `backend/main.py` so `path == "/api/public/telemetry/event"` allows `self.is_allowed_origin(origin)` **plus** `VITE_MARKETING_URL` (default `https://www.dataspeak.live`), `https://dataspeak.live`, and `VITE_APP_URL` (default `https://app.dataspeak.live`) without reflecting credentials (`access-control-allow-credentials` stripped), and mount `public_telemetry.router`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_gr1_public_telemetry.py -v`
Expected: PASS (all 6 tests green).

- [ ] **Step 5: Commit**

```bash
git add backend/services/marketing_telemetry_service.py backend/routers/public_telemetry.py backend/main.py tests/test_gr1_public_telemetry.py
git commit -m "feat(gr-1): add cookie-free telemetry service, ingress endpoint, and CORS rule"
```

---

### Task 3: Workspace Signup Attribution Persistence & Admin Aggregation API (`GR-1.1-A-T03`)

**Files:**
- Modify: `backend/routers/users.py` (`register_user`, `github_login`)
- Modify: `backend/services/platform_admin_service.py` (`get_acquisition_telemetry`, `tenant_detail`)
- Modify: `backend/routers/admin.py` (`GET /api/admin/acquisition-telemetry`)
- Test: `tests/test_gr1_signup_and_admin_telemetry.py`

**Interfaces:**
- Consumes: `marketing_telemetry_service` (`compute_visitor_day_hash`, `sanitize_referrer_host`, `normalize_telemetry_path`, `record_marketing_event`), `schemas.SignupAttributionIn`, `schemas.AcquisitionTelemetryResponse`
- Produces:
  - `GET /api/admin/acquisition-telemetry?days=7|14|30` (`Depends(require_platform_staff)`) returning `{ days, totals: { unique_visitors, pageviews, tool_runs, cta_clicks, signups, visitor_to_signup_rate_pct }, daily_series, top_sources, top_paths, recent_signups }`
  - `tenant_detail(db, tenant)` including `acquisition_source`, `acquisition_medium`, `acquisition_campaign`, `acquisition_referrer`, `acquisition_landing_path`

- [ ] **Step 1: Write the failing test**

Create `tests/test_gr1_signup_and_admin_telemetry.py` covering:
- `test_email_register_persists_acquisition_and_emits_signup_event`: `POST /api/auth/register` (no `invite_token`) with `attribution` writes all 5 `Tenant.acquisition_*` fields and records one `signup_completed` event with `metadata_json={"method": "email"}`.
- `test_github_first_login_persists_acquisition_repeat_login_skips`: first `POST /api/auth/github-login` persists `Tenant.acquisition_*` and emits `signup_completed` (`method="github"`); second login creates no duplicate event.
- `test_invite_token_register_never_overwrites_acquisition_or_emits_signup`: (**Review Focus #2**) invited user passing `attribution` leaves existing `Tenant.acquisition_*` unchanged and writes zero `signup_completed` events.
- `test_admin_acquisition_telemetry_aggregates_and_enforces_rbac`: seeds events across days/sources/paths, asserts `GET /api/admin/acquisition-telemetry?days=14` returns exact `unique_visitors`, `pageviews`, `tool_runs`, `cta_clicks`, `signups`, `visitor_to_signup_rate_pct`, `top_sources` (`utm_source` → `referrer_host` → `"direct"`), `top_paths`, `recent_signups`; asserts non-platform tenant Admin receives `403`.
- `test_admin_tenant_detail_includes_acquisition_fields`: asserts `GET /api/admin/tenants/{id}` includes all 5 `acquisition_*` keys.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_gr1_signup_and_admin_telemetry.py -v`
Expected: FAIL (`GET /api/admin/acquisition-telemetry` 404, `acquisition_*` fields `None`/missing).

- [ ] **Step 3: Implement signup persistence & admin aggregation**

- In `backend/routers/users.py`: add a small local helper `_apply_signup_attribution(db, request, tenant, attribution, method)` that populates `tenant.acquisition_*` (sanitized & truncated) and calls `record_marketing_event(..., event_type="signup_completed", path="/signup", tenant_id=tenant.id, metadata={"method": method}, commit=False)`. Invoke strictly in the `else:` branch of `register_user` (new tenant) and the `if not db_user:` branch of `github_login`.
- In `backend/services/platform_admin_service.py`: extend `tenant_detail()` with the 5 `acquisition_*` keys and add `get_acquisition_telemetry(db: Session, days: int = 14) -> Dict[str, Any]`.
- In `backend/routers/admin.py`: add `GET /api/admin/acquisition-telemetry` (`days: int = Query(14, ge=7, le=30)`, `Depends(require_platform_staff)`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_gr1_signup_and_admin_telemetry.py tests/test_platform_console.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/routers/users.py backend/services/platform_admin_service.py backend/routers/admin.py tests/test_gr1_signup_and_admin_telemetry.py
git commit -m "feat(gr-1): persist first-touch signup attribution and add admin funnel endpoint"
```

---

### Task 4: Client First-Touch Attribution, Cross-Host URL Handoff, OAuth Hydration & Optional CF Beacon (`GR-1.2-A-T01`)

**Files:**
- Create: `src/app/utils/attribution.ts`
- Modify: `src/app/config/domains.ts` (`getAppHref` cross-origin param passthrough)
- Modify: `src/app/components/marketing/MarketingLayout.tsx` (pageview + optional CF beacon + CTA click)
- Modify: `src/app/pages/LandingPage.tsx` (pageview + optional CF beacon + `attribution` on `/api/auth/github-login`)
- Modify: `src/app/pages/marketing/SqlSafetyCheckerPage.tsx` (`tool_run` event)
- Modify: `src/app/pages/marketing/SqlToErdToolPage.tsx` (`tool_run` event)
- Modify: `src/app/pages/SignupPage.tsx` (hydrate on mount + attach `attribution` on `/api/auth/register`)
- Modify: `src/app/pages/LoginPage.tsx` (hydrate on mount + attach `attribution` on `/api/auth/github-login`)
- Test: `src/app/utils/__tests__/attribution.test.ts`

**Interfaces:**
- Consumes: `API_BASE_URL` (`src/app/config/api.ts`), `POST /api/public/telemetry/event`, `POST /api/auth/register`, `POST /api/auth/github-login`
- Produces:
  - `export interface AttributionPayload { utm_source?: string; utm_medium?: string; utm_campaign?: string; utm_content?: string; utm_term?: string; referrer_host?: string; landing_path?: string; }`
  - `export function captureFirstTouchFromWindow(): AttributionPayload | null`
  - `export function getStoredFirstTouch(): AttributionPayload | null`
  - `export function appendAttributionParams(url: string): string`
  - `export function trackMarketingEvent(eventType: "pageview" | "tool_run" | "cta_click", metadata?: Record<string, string | number | boolean>): void`
  - `export function maybeInjectCloudflareBeacon(): void` (no-op unless `import.meta.env.VITE_CF_BEACON_TOKEN` is non-empty)

- [ ] **Step 1: Write the failing test**

Create `src/app/utils/__tests__/attribution.test.ts` covering:
- `captureFirstTouchFromWindow()` persists first-touch `utm_*`, external `referrer_host` (ignores `dataspeak.live`/`www.dataspeak.live`/`app.dataspeak.live`/`localhost`), `landing_path`, respects 30-day TTL, and updates when a fresh `utm_source` arrives in the URL.
- `getAppHref()` returns unchanged string when storage is empty (**Review Focus #3**), merges `utm_*`/`ds_ref`/`ds_lp` cleanly onto cross-origin `/signup?plan=pro` without double-`?` or clobbering existing query params, and does not append to non-auth paths.
- `trackMarketingEvent()` posts JSON with `keepalive: true` and swallows network errors silently.
- `maybeInjectCloudflareBeacon()` is a no-op when `VITE_CF_BEACON_TOKEN` is empty.

- [ ] **Step 2: Run test to verify it fails**

Run: `npx.cmd vitest run src/app/utils/__tests__/attribution.test.ts`
Expected: FAIL (module `../attribution` not found).

- [ ] **Step 3: Implement `attribution.ts` and wire marketing/auth callers**

- Implement `src/app/utils/attribution.ts` with `typeof window === "undefined"` guards everywhere and storage key `"dataspeak_first_touch_v1"` (`localStorage` with `sessionStorage` fallback).
- Update `getAppHref()` in `src/app/config/domains.ts` to call `appendAttributionParams()` only when resolving a cross-origin URL targeting `/signup` or `/login` and when stored attribution is non-empty.
- Wire `captureFirstTouchFromWindow()`, `trackMarketingEvent("pageview")`, and `maybeInjectCloudflareBeacon()` into `MarketingLayout.tsx` and `LandingPage.tsx`; wire `tool_run` in `SqlSafetyCheckerPage.tsx` and `SqlToErdToolPage.tsx`; wire `cta_click` on `AppAuthLink` for `/signup` in `MarketingLayout.tsx`.
- Hydrate on mount in `SignupPage.tsx` and `LoginPage.tsx`, and send `attribution: getStoredFirstTouch()` in `/api/auth/register` (`SignupPage.tsx`) and `/api/auth/github-login` (`LandingPage.tsx`, `LoginPage.tsx`).

- [ ] **Step 4: Run tests and build prerender check**

Run: `npx.cmd vitest run src/app/utils/__tests__/attribution.test.ts src/app/__tests__/seo_head_and_routes.test.tsx`
Expected: PASS.
Run: `npm.cmd run build`
Expected: exit `0` (`17` prerendered routes + `4` `noindex` auth shells, zero SSR `window` errors).

- [ ] **Step 5: Commit**

```bash
git add src/app/utils/attribution.ts src/app/utils/__tests__/attribution.test.ts src/app/config/domains.ts src/app/components/marketing/MarketingLayout.tsx src/app/pages/LandingPage.tsx src/app/pages/marketing/SqlSafetyCheckerPage.tsx src/app/pages/marketing/SqlToErdToolPage.tsx src/app/pages/SignupPage.tsx src/app/pages/LoginPage.tsx
git commit -m "feat(gr-1): add first-touch attribution capture, cross-host handoff, and telemetry beacons"
```

---

### Task 5: Plan-Gated Embed Referral Attribution Loop (`widget.js` & `embed.js`) (`GR-1.2-A-T02`)

**Files:**
- Modify: `src/widget/ui/WidgetApp.tsx` (referral UTM query on footer link)
- Modify: `backend/routers/embed_analytics.py` (`effective_show_branding`, write-time `403` gate, JWT claim + response field)
- Modify: `src/embed/client.ts` (`readShowBrandingClaim` + `show_branding?: boolean` response types)
- Modify: `src/embed/styles.ts` (`.ds-footer` styling)
- Modify: `src/embed/KpiDashboard.tsx` (zero-flash `.ds-footer`)
- Modify: `src/embed/AskBar.tsx` (zero-flash `.ds-footer`)
- Rebuild: `public/widget.js` (`npm.cmd run build:widget`), `dist/embed.js` (`npm.cmd run build:embed`)
- Test: `tests/test_gr1_embed_referrals.py`, `src/embed/__tests__/embedBranding.test.tsx`

**Interfaces:**
- Consumes: `services.widget_appearance_service.can_remove_branding`, `services.widget_appearance_service.BRANDING_REMOVAL_ERROR`
- Produces:
  - `effective_show_branding(db: Session, tenant_id: int, appearance_json: Any) -> bool` (checks `appearance_json.branding.show_branding`, falling back to flat `bool` `appearance_json.get("show_branding")`; returns `False` only when requested `False` AND `can_remove_branding(db, tenant_id)`)
  - `show_branding` boolean claim in `embed_bi` session JWT + field in `/api/embed/sessions`, `/api/embed/kpis`, `/api/embed/ask` responses
  - `readShowBrandingClaim(sessionToken: string): boolean | null` in `src/embed/client.ts`
  - Footer referral URLs: `https://www.dataspeak.live/?utm_source=widget&utm_medium=powered_by` (`widget.js`) and `https://www.dataspeak.live/?utm_source=embed_bi&utm_medium=powered_by` (`embed.js`)

- [ ] **Step 1: Write the failing tests**

- Create `tests/test_gr1_embed_referrals.py`:
  - Free-tier `POST /api/embed/keys` and `PATCH /api/embed/keys/{id}` with `appearance={"branding": {"show_branding": False}}` return `403` with `BRANDING_REMOVAL_REQUIRES_PAID_PLAN`.
  - Pro/Enterprise tenant can save `show_branding: False`; `POST /api/embed/sessions` returns `show_branding: False` and encodes `show_branding: False` in the JWT payload; `/kpis` and `/ask` return `show_branding: False`.
  - Free-tier tenant gets `show_branding: True` in session JWT and responses even if DB `appearance_json` has `show_branding: False`.
- Create `src/embed/__tests__/embedBranding.test.tsx`:
  - `readShowBrandingClaim` returns `true`/`false` for valid base64url JWTs and `null` for `""`, `"not-a-jwt"`, or invalid JSON without throwing (**Review Focus #4**).
  - `<AskBar>` renders `"Powered by DataSpeakAI"` linking to `https://www.dataspeak.live/?utm_source=embed_bi&utm_medium=powered_by` immediately on mount for a Free-tier JWT (`show_branding: true`) and renders NO footer for a paid JWT (`show_branding: false`) or malformed token.
  - `<KpiDashboard>` behaves identically on initial render and updates from `/api/embed/kpis` response.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_gr1_embed_referrals.py -v; npx.cmd vitest run src/embed/__tests__/embedBranding.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement widget UTM link, embed branding gate, JWT claim & `.ds-footer`, then rebuild bundles**

- Update `src/widget/ui/WidgetApp.tsx` line ~757 link href to `https://www.dataspeak.live/?utm_source=widget&utm_medium=powered_by`.
- Update `backend/routers/embed_analytics.py` with `effective_show_branding`, write-time `403` enforcement on create/update, JWT claim, and response fields.
- Update `src/embed/client.ts`, `src/embed/styles.ts`, `src/embed/KpiDashboard.tsx`, and `src/embed/AskBar.tsx`.
- Run `npm.cmd run build:widget` and `npm.cmd run build:embed` (verify `public/widget.js` `< 30 KB` gzipped and `dist/embed.js` `< 15 KB` gzipped).

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_gr1_embed_referrals.py tests/test_si6_embed_sdk.py tests/test_seo_contracts.py -q; npx.cmd vitest run src/embed/__tests__/embedBranding.test.tsx`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/widget/ui/WidgetApp.tsx public/widget.js backend/routers/embed_analytics.py src/embed/client.ts src/embed/styles.ts src/embed/KpiDashboard.tsx src/embed/AskBar.tsx tests/test_gr1_embed_referrals.py src/embed/__tests__/embedBranding.test.tsx
git commit -m "feat(gr-1): add plan-gated referral UTM links to widget.js and embed.js"
```

---

### Task 6: Superadmin Acquisition Funnel UI (`/platform/telemetry` & `/platform/tenants`) & Sign-Off (`GR-1.2-A-T03`)

**Files:**
- Modify: `src/app/pages/admin/adminConsole.ts` (`AcquisitionTelemetry` types + optional `acquisition_*` on `TenantDetail`)
- Modify: `src/app/pages/platform/PlatformTelemetryPage.tsx` (Acquisition & Traffic Funnel card, graceful `404` degradation)
- Modify: `src/app/pages/admin/components/TenantDetailSheet.tsx` (first-touch Acquisition section in Overview tab)
- Modify: `src/app/pages/platform/PlatformConsole.test.tsx`
- Modify: `todo.md` & `CHANGELOG.md`

**Interfaces:**
- Consumes: `GET /api/admin/acquisition-telemetry?days=7|14|30`, `GET /api/admin/tenants/{id}` (`acquisition_*`)
- Produces: Superadmin UI displaying Unique Visitors, Pageviews, Tool Runs, Workspace Signups, conversion `%` (`.tabular-nums`, `>= 12px`), Top Sources table, Top Entry Pages table, and per-tenant first-touch acquisition metadata.

- [ ] **Step 1: Write the failing tests**

Add tests in `src/app/pages/platform/PlatformConsole.test.tsx`:
- `renders Acquisition & Traffic Funnel metrics, top sources, and top entry pages when endpoint succeeds` (asserts Unique Visitors, Pageviews, Tool Runs, Workspace Signups, conversion `%`, source name, and entry path render).
- `renders TenantDetailSheet acquisition summary and Direct / Unattributed fallback`.
- Verify the existing `PlatformTelemetryPage` test (which returns `404` for unmocked routes) expects **zero** error toast (**Review Focus #5**).

- [ ] **Step 2: Run test to verify it fails**

Run: `npx.cmd vitest run src/app/pages/platform/PlatformConsole.test.tsx`
Expected: FAIL (new Acquisition assertions fail).

- [ ] **Step 3: Implement UI types, funnel card & tenant acquisition rows**

- Extend `src/app/pages/admin/adminConsole.ts` with `AcquisitionTelemetry` and optional `acquisition_*` fields on `TenantDetail`.
- Update `PlatformTelemetryPage.tsx` to fetch `/api/admin/acquisition-telemetry?days=${days}` alongside existing endpoints; treat `404` silently (`acquisition = null`, do not push to `failed`). Render **Acquisition & Traffic Funnel** card with 4 KPI tiles (`.tabular-nums`, `text-xs` minimum), Top Sources table, and Top Entry Pages table.
- Update `TenantDetailSheet.tsx` Overview tab to display a concise **Acquisition** `<section>` (`Source`, `Medium`, `Campaign`, `Referrer`, `Landing path`, or `"Direct / Unattributed"` when all are null).

- [ ] **Step 4: Run full verification suite**

Run:
- `npx.cmd vitest run src/app/pages/platform/PlatformConsole.test.tsx src/app/utils/__tests__/attribution.test.ts src/embed/__tests__/embedBranding.test.tsx`
- `npm.cmd run typecheck`
- `npm.cmd run build`
- `impeccable.cmd detect --json src/app` (expected: `[]`)
- `trail.cmd check --base origin/main` (expected: `0` real conflicts)

- [ ] **Step 5: Update `todo.md` & `CHANGELOG.md`, then commit**

Archive completed `GR-1` tasks in `todo.md`, log the `GR-1` summary under `## [Unreleased]` in `CHANGELOG.md`, and commit:
```bash
git add src/app/pages/admin/adminConsole.ts src/app/pages/platform/PlatformTelemetryPage.tsx src/app/pages/admin/components/TenantDetailSheet.tsx src/app/pages/platform/PlatformConsole.test.tsx todo.md CHANGELOG.md
git commit -m "feat(gr-1): surface acquisition funnel in platform telemetry and tenant detail"
```
