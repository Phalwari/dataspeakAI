# Phase `GR-1` Design Spec — Self-Hosted First-Party Telemetry, Cross-Host Attribution & Embed Referral Loop

**Date:** 2026-12-28  
**Pathway:** [Traffic, Attribution & PLG Pathway (`GR-1` – `GR-4`)](../../traffic_growth_plg_pathway.md)  
**Baseline revision:** `635044a` (`v1.11.2`, Alembic head `039_platform_announcements`)  
**Status:** Pending user approval

---

## 1. Intent & Why

DataSpeakAI has shipped its technical SEO & GEO foundation (`SEO-0`–`SEO-5`, `95/100`), free developer tools (`/tools/*`), engineering blog (`/blog/*`), and embeddable products (`widget.js` and `embed.js`). Before driving launch traffic across directories, Hacker News, Reddit, MCP registries, and syndication, we need to:
1. Measure which marketing pages, blog posts, free tools, and external referrers actually convert into new workspaces—using **cookie-free, ad-blocker-resistant, self-hosted first-party telemetry**.
2. Preserve first-touch attribution across the cross-origin jump from `www.dataspeak.live` → `app.dataspeak.live` and across GitHub OAuth redirects (`github.com`).
3. Turn every Free-tier deployed `widget.js` and `embed.js` (`<dataspeak-kpi-dashboard>`, `<dataspeak-ask-bar>`) into a measurable referral loop via `?utm_source=` tags without leaking branding onto paid white-label plans.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- Cookie-free anonymous tracking of `pageview`, `tool_run`, `cta_click`, and server-emitted `signup_completed` events in `marketing_telemetry_events`.
- Exact daily unique visitor deduplication (`visitor_day_hash`) without storing raw IP addresses or raw User-Agent strings.
- Loss-free first-touch `utm_source`, `utm_medium`, `utm_campaign`, `utm_content`, `utm_term`, external `referrer_host`, and `landing_path` preservation across `www.dataspeak.live` → `app.dataspeak.live` and GitHub OAuth callbacks.
- Persistent first-touch acquisition fields on `tenants` for newly created workspaces (Email/OTP and GitHub OAuth).
- Plan-gated `"Powered by DataSpeakAI"` referral links on both `widget.js` (`?utm_source=widget&utm_medium=powered_by`) and `embed.js` (`?utm_source=embed_bi&utm_medium=powered_by`).
- Superadmin visibility in `/platform/telemetry` (Acquisition & Traffic Funnel card + Top Sources + Top Entry Pages) and `/platform/tenants` (first-touch acquisition channel in the tenant detail drawer).
- Optional, env-gated Cloudflare Web Analytics beacon (`VITE_CF_BEACON_TOKEN`) on marketing pages.

### Non-Goals
- Session replay, click heatmaps, multi-touch attribution models, or third-party ad pixels.
- Cross-day persistent visitor tracking cookies or browser fingerprinting.
- Retroactively backfilling acquisition sources for existing tenants.

### Anti-Goals
- **Privacy leak:** Never persist raw client IPs, raw User-Agent strings, or referrer URL paths/query strings (only lowercase external hostname).
- **Spoofed conversions:** Public ingress `POST /api/public/telemetry/event` must strictly reject `"signup_completed"`; only server-side workspace creation in `backend/routers/users.py` emits it.
- **Invite contamination:** Team members registering with an `invite_token` join an existing tenant and must **never** populate or overwrite that tenant's acquisition fields or emit a `signup_completed` tenant acquisition event.
- **White-label branding flash:** Paid plans with `show_branding: false` must never flash `"Powered by DataSpeakAI"` in `embed.js` before the API response arrives.
- **Prerender or SEO regression:** No unguarded `window`/`localStorage` access during SSR prerendering (`src/entry-prerender.tsx`), and `validate_widget_backlink` in `tests/test_seo_contracts.py` must continue to pass.

---

## 3. Constraints & Existing Codebase Anchors

- **Alembic chain:** Current single linear head is `039_platform_announcements` (`backend/migrations/versions/039_platform_announcements.py`). The new migration is `040_marketing_attribution_and_telemetry.py` with `down_revision = "039_platform_announcements"`, using guarded `_has_table`, `_has_column`, and `_has_index` helpers matching migrations `038`/`039`. `tests/test_platform_console_hardening.py` explicitly upgrades to `"039_platform_announcements"` and must remain passing.
- **IP & rate limiting:** Use `extract_client_ip(request)` from `backend/services/client_ip.py` and `api_rate_limiter.check_or_raise(...)` from `backend/services/api_rate_limiter.py`.
- **Daily visitor hash:**
  ```python
  hmac.new(
      secret_bytes,
      f"telemetry:{utc_yyyy_mm_dd}:{client_ip}:{user_agent[:160]}".encode("utf-8"),
      hashlib.sha256,
  ).hexdigest()[:32]
  ```
  where `secret_bytes` derives from `auth.SECRET_KEY`.
- **CORS (`backend/main.py` `DecoupledCORSMiddleware`):** Currently only `/api/widget*`, `/api/voice/widget*`, `/api/chat/widget`, `/widget.js`, and `/embed*` bypass the dashboard credentialed allowlist. Non-public endpoints go through `CORSMiddleware` with explicit `allow_origins` and `allow_credentials=True`. For `path == "/api/public/telemetry/event"`, `DecoupledCORSMiddleware` explicitly allows `self.is_allowed_origin(origin)` **plus** `VITE_MARKETING_URL` (default `https://www.dataspeak.live`), `https://dataspeak.live`, and `VITE_APP_URL` (default `https://app.dataspeak.live`) without reflecting credentials (`access-control-allow-credentials` stripped) — ensuring telemetry from `www.dataspeak.live` works even when production `CORS_ORIGINS` only lists `https://app.dataspeak.live`.
- **UI & bundle rules (`DESIGN.md`):** `/platform/telemetry` and `/platform/tenants` follow Precision Data Instrument tokens (`>= 12px` / `text-xs` minimum, `.tabular-nums` on numbers, no banned indigo/neon hex tokens). `public/widget.js` stays `< 30 KB` gzipped; `dist/embed.js` stays `< 15 KB` gzipped.

---

## 4. Approaches Considered

| Approach | Description | Trade-offs | Decision |
| :--- | :--- | :--- | :--- |
| **A — Append-Only Event Ledger + Cross-Host URL Handoff + `Tenant` First-Touch Columns** | Store individual anonymous events in `marketing_telemetry_events` with daily-salted `visitor_day_hash`, plus 5 nullable acquisition columns on `tenants`. Pass first-touch params across `www` → `app` via URL query and hydrate `localStorage` before signup/OAuth. | ~150 bytes/row (easily pruned at >90 days). Gives exact unique daily visitor counts, flexible `7/14/30d` slicing, and identical SQL across SQLite (CI/dev) and PostgreSQL (prod). | **Chosen** |
| **B — Pre-Aggregated Daily Counter Buckets (`marketing_daily_rollups`) + `Tenant` Columns** | Upsert `(day, path, utm_source, event_type) -> count` on every hit. | Tiny storage at huge scale, **but** loses unique-visitor deduplication across multi-page sessions without Redis HyperLogLog and introduces SQLite/Postgres `UPSERT` dialect drift. | Rejected |

---

## 5. Detailed Design

### 5.1 Database Schema (`040_marketing_attribution_and_telemetry.py` & `backend/models.py`)

**Table `marketing_telemetry_events` (`models.MarketingTelemetryEvent`):**
- `id`: `Integer`, primary key, indexed
- `event_type`: `String(32)`, non-null (`"pageview"`, `"tool_run"`, `"cta_click"`, `"signup_completed"`)
- `path`: `String(255)`, non-null (normalized leading `/`, query/fragment stripped, truncated to 255 chars)
- `utm_source`: `String(120)`, nullable
- `utm_medium`: `String(120)`, nullable
- `utm_campaign`: `String(160)`, nullable
- `utm_content`: `String(160)`, nullable
- `utm_term`: `String(160)`, nullable
- `referrer_host`: `String(255)`, nullable (lowercase hostname only; self-referrals excluded)
- `visitor_day_hash`: `String(64)`, non-null, indexed
- `tenant_id`: `Integer`, `ForeignKey("tenants.id", ondelete="SET NULL")`, nullable, indexed
- `metadata_json`: `JSON`, nullable (max 8 keys; scalar values stringified/truncated to 120 chars)
- `created_at`: `DateTime`, non-null, default UTC now

**Indexes on `marketing_telemetry_events`:**
- `ix_marketing_telemetry_events_id` on `(id)`
- `ix_marketing_telemetry_events_visitor_day_hash` on `(visitor_day_hash)`
- `ix_marketing_telemetry_events_tenant_id` on `(tenant_id)`
- `ix_marketing_telemetry_created_event` on `(created_at, event_type)`

**Additive nullable columns on `tenants` (`models.Tenant`):**
- `acquisition_source`: `String(120)`, nullable
- `acquisition_medium`: `String(120)`, nullable
- `acquisition_campaign`: `String(160)`, nullable
- `acquisition_referrer`: `String(255)`, nullable
- `acquisition_landing_path`: `String(255)`, nullable

### 5.2 Public Telemetry Ingress (`backend/routers/public_telemetry.py` + `backend/services/marketing_telemetry_service.py`)

Mounted in `backend/main.py` alongside `public_tools`:
- **Endpoint:** `POST /api/public/telemetry/event` (returns HTTP `202 Accepted` with `{"recorded": true}` or `{"recorded": false}`).
- **Feature kill-switch:** `MARKETING_TELEMETRY_ENABLED` (default `"true"`). When false, returns `202 {"recorded": false}` without writing to the DB or throwing errors.
- **Rate limit:** `TELEMETRY_INGEST_LIMIT_PER_MIN` (default `60` req/min/IP) via `api_rate_limiter.check_or_raise("public_telemetry", client_ip, limit=..., window_seconds=60)`.
- **Pydantic schema `PublicTelemetryEventIn`:**
  - `event_type: Literal["pageview", "tool_run", "cta_click"]` (`"signup_completed"` rejected with `422`)
  - `path: str` (normalized to leading `/`, stripped of `?`/`#`, max 255)
  - `utm_source: Optional[str] = None` (max 120)
  - `utm_medium: Optional[str] = None` (max 120)
  - `utm_campaign: Optional[str] = None` (max 160)
  - `utm_content: Optional[str] = None` (max 160)
  - `utm_term: Optional[str] = None` (max 160)
  - `referrer: Optional[str] = None` (server parses hostname only via `urlparse`, lowercases, strips leading `www.`, returns `None` for self-hosts: `dataspeak.live`, `www.dataspeak.live`, `app.dataspeak.live`, `localhost`, `127.0.0.1`)
  - `metadata: Optional[dict[str, Union[str, int, float, bool]]] = None` (bounded to 8 keys, values `<= 120` chars)
- **CORS handling:** In `DecoupledCORSMiddleware`, handle `path == "/api/public/telemetry/event"` without browser credentials (`access-control-allow-credentials` stripped), allowing `self.is_allowed_origin(origin)` **plus** `VITE_MARKETING_URL` (default `https://www.dataspeak.live`), `https://dataspeak.live`, and `VITE_APP_URL` (default `https://app.dataspeak.live`), and replying `200` to `OPTIONS` preflight cleanly.
- **Retention helper:** `prune_old_marketing_telemetry(db: Session, retention_days: int = 90) -> int` in `backend/services/marketing_telemetry_service.py` deleting rows older than `utc_now() - timedelta(days=retention_days)`.

### 5.3 Client First-Touch Capture, Cross-Host Handoff & OAuth Survival (`src/app/utils/attribution.ts`)

- **Storage:** Key `dataspeak_first_touch_v1` in `localStorage` with `sessionStorage` fallback; 30-day TTL (`captured_at` ISO timestamp). All browser access guarded with `typeof window === "undefined"` so `entry-prerender.tsx` stays SSR-safe.
- **Capture rules (`captureFirstTouchFromWindow()`):**
  - Reads `utm_source`, `utm_medium`, `utm_campaign`, `utm_content`, `utm_term`, `ds_ref`, and `ds_lp` from `window.location.search`.
  - Reads external referrer hostname from `document.referrer` when `ds_ref` is absent (ignoring self-hosts).
  - Writes to storage if no valid unexpired record exists **OR** if the current URL explicitly carries a non-empty `utm_source` (fresh campaign click wins).
- **Event firing (`trackMarketingEvent(eventType, metadata?)`):**
  - Fires once per pathname change in `MarketingLayout.tsx` and `LandingPage.tsx` (`"pageview"`).
  - Fires on tool executions in `SqlSafetyCheckerPage.tsx` (`tool: "sql_safety_checker"`) and `SqlToErdToolPage.tsx` (`tool: "sql_to_erd"`).
  - Fires on signup CTA clicks (`"cta_click"`).
  - Uses `fetch(`${API_BASE_URL}/api/public/telemetry/event`, { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true }).catch(() => {})` — fire-and-forget, never blocks UI or surfaces errors.
  - Skipped when running in SSR (`typeof window === "undefined"`) or when `navigator.webdriver` is explicitly ignored only if desired (default: allow normal browser calls; mock/no-op cleanly in Vitest jsdom).
- **Cross-host URL passthrough (`src/app/config/domains.ts` `getAppHref`):**
  - When `path` starts with `/signup` or `/login` and resolves to a cross-origin URL (`http://` / `https://`), append non-empty stored first-touch fields (`utm_source`, `utm_medium`, `utm_campaign`, `utm_content`, `utm_term`, `ds_ref`, `ds_lp`) to query params without overwriting any param already present on `path`.
- **GitHub OAuth survival:**
  - `SignupPage.tsx` and `LoginPage.tsx` call `captureFirstTouchFromWindow()` on mount so `app.dataspeak.live`'s `localStorage` is hydrated **before** the user submits the signup form or clicks **Continue with GitHub**.
  - On `POST /api/auth/register` (`SignupPage.tsx`) and `POST /api/auth/github-login` (`LandingPage.tsx` & `LoginPage.tsx`), send optional `attribution: getStoredFirstTouch()`.
- **Optional Cloudflare Web Analytics beacon:**
  - If `import.meta.env.VITE_CF_BEACON_TOKEN` is non-empty, inject `<script defer src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon='{"token":"..."}'>` once on marketing pages. Complete no-op when unset.

### 5.4 Signup Attribution Persistence (`backend/routers/users.py` & `backend/schemas.py`)

- Add `schemas.SignupAttributionIn` (optional fields: `utm_source`, `utm_medium`, `utm_campaign`, `utm_content`, `utm_term`, `referrer_host`, `landing_path` — all sanitized & truncated server-side).
- Add `attribution: Optional[SignupAttributionIn] = None` to `schemas.UserCreate` and `schemas.GithubLoginRequest`.
- In `register_user` (strictly inside the `else:` branch creating `new_tenant` — **never** on `invite_token` joins):
  - Populate `new_tenant.acquisition_*` fields.
  - Insert `MarketingTelemetryEvent(event_type="signup_completed", path="/signup", ..., tenant_id=new_tenant.id, visitor_day_hash=..., metadata_json={"method": "email"})` inside the same transaction.
- In `github_login` (strictly inside `if not db_user:` when creating `new_tenant`):
  - Populate `new_tenant.acquisition_*` fields.
  - Insert `MarketingTelemetryEvent(event_type="signup_completed", path="/signup", ..., tenant_id=new_tenant.id, visitor_day_hash=..., metadata_json={"method": "github"})` inside the same transaction.

### 5.5 Embed Referral Attribution Loop (`widget.js` & `embed.js`)

- **`widget.js` (`src/widget/ui/WidgetApp.tsx`):**
  - Update footer link from `https://www.dataspeak.live` to `https://www.dataspeak.live/?utm_source=widget&utm_medium=powered_by` (keeps `CANONICAL_ORIGIN` prefix, preserving `validate_widget_backlink`).
  - Rebuild `public/widget.js` via `npm run build:widget` (`< 30 KB` gzipped).
- **`embed.js` backend (`backend/routers/embed_analytics.py`):**
  - Import `can_remove_branding` and `BRANDING_REMOVAL_ERROR` from `services.widget_appearance_service`.
  - Match the canonical nested `WidgetAppearance` shape already used by `src/embed/styles.ts` (`normalizeAppearance()`): `appearance_json.branding.show_branding`.
  - Add helper `effective_show_branding(db, tenant_id, appearance_json) -> bool`: extracts `requested = appearance_json["branding"]["show_branding"]` when nested (falling back to flat `appearance_json.get("show_branding")` only if it is a `bool`). Returns `False` **only** when `requested is False and can_remove_branding(db, tenant_id)`; otherwise `True`.
  - On `POST /api/embed/keys` and `PATCH /api/embed/keys/{id}`, reject `requested is False` for free-tier tenants with `403` (`BRANDING_REMOVAL_ERROR`), matching widget branding enforcement.
  - Embed `"show_branding": show_branding` as a claim inside the `embed_bi` session JWT in `POST /api/embed/sessions` **and** return `"show_branding": show_branding` in responses from `POST /api/embed/sessions`, `POST /api/embed/kpis`, and `POST /api/embed/ask`.
- **`embed.js` frontend (`src/embed/client.ts`, `src/embed/KpiDashboard.tsx`, `src/embed/AskBar.tsx`, `src/embed/styles.ts`):**
  - Add `show_branding?: boolean` to `EmbedKpiResponse` and `EmbedAskResponse`.
  - Add a tiny helper `readShowBrandingClaim(sessionToken: string): boolean | null` in `src/embed/client.ts` that base64url-decodes the JWT payload (`JSON.parse`) purely for instant initial display (server still enforces the gate). Initialize `showBranding` state from `readShowBrandingClaim(sessionToken)` so **both** `<dataspeak-kpi-dashboard>` and `<dataspeak-ask-bar>` show the referral link immediately on Free tier and **never** flash branding on paid white-label plans (even before a user submits a question in `<dataspeak-ask-bar>`). Update `showBranding = data.show_branding !== false` when any API response returns.
  - When `showBranding === true`, render compact Shadow-DOM `.ds-footer` with `"Powered by DataSpeakAI"` linking to `https://www.dataspeak.live/?utm_source=embed_bi&utm_medium=powered_by` (`target="_blank"`, `rel="noopener noreferrer"`).
  - Rebuild `dist/embed.js` via `npm run build:embed` (`< 15 KB` gzipped).

### 5.6 Superadmin Console Visibility (`/platform/telemetry` & `/platform/tenants`)

- **Backend API (`backend/routers/admin.py` + `backend/services/platform_admin_service.py`):**
  - `GET /api/admin/acquisition-telemetry?days=7|14|30` (`Depends(require_platform_staff)`):
    - `totals`: `unique_visitors`, `pageviews`, `tool_runs`, `cta_clicks`, `signups`, `visitor_to_signup_rate_pct`
    - `daily_series`: array of `{ date, unique_visitors, pageviews, signups }`
    - `top_sources`: array of `{ source, visitors, pageviews, signups }` (coalescing `utm_source` → `referrer_host` → `"direct"`)
    - `top_paths`: array of `{ path, visitors, pageviews }`
    - `recent_signups`: array of `{ tenant_id, tenant_name, created_at, source, medium, campaign, referrer, landing_path }`
  - Extend `get_admin_tenant_detail` & `schemas.AdminTenantDetail` with nullable `acquisition_source`, `acquisition_medium`, `acquisition_campaign`, `acquisition_referrer`, `acquisition_landing_path`.
- **Frontend (`src/app/pages/platform/PlatformTelemetryPage.tsx` & `PlatformTenantsPage.tsx`):**
  - `PlatformTelemetryPage.tsx`: Fetch `/api/admin/acquisition-telemetry?days=${days}` alongside existing stats/health/LLM calls (degrade gracefully on non-OK so existing tests stay green). Render **Acquisition & Traffic Funnel** card with 4 KPI tiles (Unique Visitors, Pageviews, Tool Runs, Signups + conversion rate), Top Sources table, and Top Entry Pages table using `.tabular-nums` and `>= 12px` text.
  - `PlatformTenantsPage.tsx`: Render first-touch acquisition summary inside the tenant detail drawer (`utm_source` / `referrer` / `landing_path`, or `"Direct / Unattributed"`).

---

## 6. What's Left to the Builder

- Exact Tailwind utility spacing inside `PlatformTelemetryPage.tsx` and `PlatformTenantsPage.tsx` matching neighboring cards.
- Helper naming for string normalization/truncation inside `marketing_telemetry_service.py`.
- Test fixture setup names (matching existing `tests/test_platform_console*.py` and `tests/test_si6_embed_sdk.py` patterns).
