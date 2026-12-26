# Platform / Superadmin Console Hardening & Ops Upgrade

**Date:** 2026-12-26  
**Approach:** Approach B — Production-Grade SaaS Ops Console  
**Status:** Approved

## 1. Intent & Why
Give DataSpeak's `superadmin` and `support` teams a trustworthy, industry-standard internal operations console where every metric reflects live database and service state, destructive actions are safely guarded and auditable, and daily customer triage happens without leaving `/platform/*`.

## 2. Goals, Non-Goals & Anti-Goals
- **Goals:**
  1. **Zero hardcoded numbers:** Every metric in the console — `queries used`, `quota remaining` (queries, billable units, tokens, voice minutes, databases), `usage %`, `daily trends`, and `system health` (DB, Redis, queue, LLM gateway) — is computed from live DB/service state.
  2. **Runtime quota alignment:** Keep existing `monthly_query_limit` and `max_databases` enforcement intact, align displayed `voice_minutes` directly with `UsageLedgerEntry` (`feature == "voice_call"`), and return real `quota_remaining` values everywhere.
  3. **Operator security hardening:** Per-operator rate limiting on `/api/admin/*`, typed confirmation + audit reason on destructive mutations, **Force Logout** (token revocation via `token_version` bump) for platform staff and tenant users, and searchable/exportable audit logs (actor, date range, action, tenant, CSV/JSON via authenticated Blob download).
  4. **Day-to-day ops features:**
     - **Tabbed Tenant Detail** (`Overview`, `Users`, `Billing & Plan`, `Diagnostics`).
     - **Platform Announcements / Maintenance Banner** (create/edit/toggle in console; rendered in tenant dashboards via `GET /api/system/announcements/active`).
     - **Upgraded Telemetry & Health** (live DB/Redis/queue/LLM dependency probes, `7d`/`14d`/`30d` timeframe selector, opt-in 30s auto-refresh).
  5. **Verification & UI craft:** Full pytest + Vitest suites, Impeccable `Operate`-mode polish across all 6 `/platform/*` pages, and `trail check`.
- **Non-Goals:**
  - TOTP 2FA / hardware keys for platform staff.
  - Time-boxed tenant impersonation across all 23 tenant routers.
  - Enforcing Starter plan `max_databases=2` by default (only explicit operator overrides are enforced, preserving existing tenant behavior).
- **Anti-Goals:**
  - Never expose tenant chat transcripts, SQL text, document chunks, or raw API keys in `/platform/*` or `/api/admin/*`.
  - Never render hardcoded `"healthy"` or placeholder quota figures.
  - Never break the direct-call tenant-scoped branch in `get_admin_tenants` tested by `tests/test_nr1_platform_admin.py`.
  - Never put JWT tokens in URL query parameters for audit export downloads.

## 3. Approaches Considered
- **Approach A (Hardening Only):** Zero migrations and fastest, but leaves support/admins without tenant user, plan/trial, diagnostics, or maintenance banner controls.
- **Approach B (Selected — Production-Grade SaaS Ops Console):** Closes security/data-truth gaps and adds the highest-value daily ops tools in 1 additive migration (`039`), cleanly scoped to the platform module.
- **Approach C (Full Enterprise Control Plane):** Adds TOTP MFA, tenant impersonation, and feature flags; deferred to a follow-up phase to avoid touching core auth and all 23 tenant routers at once.

## 4. Architecture & Schema Changes
- **Migration `039_platform_announcements.py`** (chained onto `038_embedded_bi_sdk_and_semantic_packages`):
  - Table `platform_announcements`: `id`, `title`, `message`, `severity` (`info` | `warning` | `maintenance`), `is_active`, `starts_at`, `ends_at`, `created_by_user_id`, `created_at`, `updated_at`.
- **Live Quota & Health (`backend/services/platform_admin_service.py`, `backend/routers/analytics.py`):**
  - `period_voice_minutes_by_tenant()`, `compute_quota_remaining()`, `live_system_health()`, `tenant_users()`, `tenant_billing()`, `tenant_diagnostics()`.
  - `GET /api/admin/tenants` includes live `period_queries`, `monthly_query_limit`, `queries_remaining`, `billable_units_used`, `billable_units_limit`, `billable_units_remaining`, `voice_minutes_used`.
  - `GET /api/admin/tenants/{id}` includes `period_usage.voice_minutes` and `quota_remaining`.
  - `GET /api/admin/system-health` performs real DB `SELECT 1` + latency probe, optional Redis ping probe, and LLM gateway cooldown/error probe.
- **Security, Audit Export, Tenant Ops & Announcements (`backend/routers/admin.py`, `backend/schemas.py`):**
  - Per-operator sliding-window rate limiter on `/api/admin/*`.
  - `GET /api/admin/llm-telemetry?days=7..30`.
  - `GET /api/admin/audit-logs` filters: `actor_email`, `from_date`, `to_date`, plus `GET /api/admin/audit-logs/export?format=csv|json`.
  - `POST /api/admin/team/{user_id}/revoke-sessions` (`superadmin`, audited).
  - `GET /api/admin/tenants/{id}/users` (`staff`), `POST /api/admin/tenants/{id}/users/{user_id}/revoke-sessions` (`superadmin`, audited).
  - `GET /api/admin/tenants/{id}/billing` (`staff`), `PATCH /api/admin/tenants/{id}/plan` (`superadmin`, audited).
  - `GET /api/admin/tenants/{id}/diagnostics` (`staff`, read-only metadata/counts only).
  - `GET /api/admin/announcements` (`staff`), `POST /api/admin/announcements` (`superadmin`, audited), `PATCH /api/admin/announcements/{id}` (`superadmin`, audited).
  - `GET /api/system/announcements/active` (authenticated users).
- **Frontend (`src/app/pages/admin/*`, `src/app/pages/platform/*`, `src/app/components/DashboardLayout.tsx`):**
  - Tabbed `TenantDetailSheet` (`Overview`, `Users`, `Billing & Plan`, `Diagnostics`) with live `quota_remaining` and `tabular-nums`.
  - Typed confirmation in `TenantActionDialog` (`tenant.suspend`, `tenant.revoke_keys`) and `PlatformTeamPage` (`deactivate`, `demote`).
  - Force logout on `PlatformTeamPage` and `TenantDetailSheet` Users tab.
  - Platform Announcements management on `PlatformOverviewPage` and live top banner in `DashboardLayout`.
  - Telemetry timeframe selector (`7d`/`14d`/`30d`), auto-refresh toggle, and live dependency probe cards on `PlatformTelemetryPage`.
  - Audit filters (`actor_email`, date range) and authenticated Blob export (`CSV`/`JSON`) on `PlatformAuditPage`.

## 5. Verification Plan
- Backend: `pytest tests/test_platform_console.py tests/test_fe1_superadmin_console.py tests/test_nr1_platform_admin.py` + new hardening tests (migration 039 roundtrip, live quota math, live system health, force logout, tenant users/billing/diagnostics, audit export, announcements, RBAC 403).
- Frontend: `npx.cmd vitest run src/app/pages/platform/PlatformConsole.test.tsx src/app/pages/admin/AdminPanel.test.tsx` + `npm.cmd run build`.
- Trail: `trail.cmd check`.
