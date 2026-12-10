# Platform Console Design — Dedicated Superadmin & Support Operations (`/platform/*`)

**Date:** 2026-12-10  
**Scope:** Dedicated Platform Staff Console (`Superadmin` & `Support` roles), Staff Team Provisioning, Customer Workspace Isolation, and 14-Day Trial Signup Tracking  
**Baseline:** `main` @ `d22cc8c` (Alembic head `027_voice_sessions_and_escalations`; `FE-0`–`FE-5` complete)  
**Status:** Approved

---

## 1. Intent & Why

DataSpeakAI's current `AdminPanel.tsx` (`/admin`) is a single-page view anchored to the customer workspace (`"Back to dashboard"` header link, sidebar `"Platform Admin"` entry inside `DashboardLayout.tsx`), and `seed_admin.py` attaches `admin@dataspeak.ai` to a regular `Tenant` row (`"DataSpeak Enterprise"`). That creates two problems:
1. **Leaked internal org & workspace coupling:** Platform operators appear as a customer tenant in `/api/admin/tenants` and land in `/dashboard` on login, where they should never own customer databases, RAG documents, or chat widgets.
2. **Missing Support tier:** All platform access is gated behind a single `is_platform_admin` boolean, leaving no way to grant DataSpeak Support staff operational visibility and safe troubleshooting (`rebuild-index`) without full root privileges (`suspend`, `revoke-keys`, `quota-override`, `team` management).

This design delivers a **standalone TaleemSuite-inspired Platform Console** at `/platform/*` for internal DataSpeak staff (`Superadmin` and `Support`), completely decoupled from customer `/dashboard/*` workspaces, while preserving all existing zero-content tenant privacy invariants and `FE-1` security boundaries.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **Pure Platform-Only Staff Accounts:** DataSpeak team members (`platform_role` = `"superadmin"` | `"support"`) have `tenant_id = NULL`, land directly on `/platform` upon login (password or GitHub OAuth), are redirected away from `/dashboard/*`, and are blocked (`403 PLATFORM_STAFF_NO_WORKSPACE`) on all customer DB/RAG/widget/billing workspace endpoints.
- **No Dummy Internal Tenant:** `seed_admin.py` no longer creates `"DataSpeak Enterprise"` for `admin@dataspeak.ai` (and cleans up any orphaned `"DataSpeak Enterprise"` row with zero users/DBs/docs). Customer tenant lists and Overview counts reflect real customer organizations only.
- **Tiered Platform RBAC (`Superadmin` vs `Support`):**
  - `Support`: Full read access across `Overview`, `Tenants`, `Telemetry`, `Team`, and `Audit`, plus non-destructive troubleshooting (`POST /api/admin/tenants/{id}/rebuild-index` with mandatory `reason` and `PlatformAuditLog` entry).
  - `Superadmin`: Everything `Support` can do, plus destructive/governance controls (`suspend`, `reactivate`, `quota-override`, `revoke-keys`) and full `Team` management (`POST /api/admin/team`, `PATCH /api/admin/team/{id}`, `POST /api/admin/team/{id}/reset-password`).
- **Standalone Top-Nav Shell (`/platform/*`):** Horizontal top navbar (`DataSpeak` + `Platform` badge, 6 tabs `Overview · Tenants · Telemetry · Team · Audit · Account`, operator name + `Superadmin`/`Support` badge, `next-themes` light/dark toggle, `Sign out`), scoped teal/emerald operator palette (`.platform-console` in `src/styles/theme.css`), and `/admin` redirecting cleanly to `/platform`.
- **Clean 7-Card Live `Overview` Grid:** At-a-glance cards (`Tenants`, `Capabilities enabled`, `New this month`, `Billing attention in 30d`, `Near quota limit (>=90%)`, `Operational health alerts`, `Suspended & cancelled`) backed 100% by live grouped DB queries, with `"View"` / `"View all"` links to pre-filtered `/platform/tenants` or `/platform/telemetry`.
- **14-Day Trial on Public `/signup` + Dual-Role Dev Seeding:** Self-serve customer signups initialize a 14-day `Subscription(status="trialing")` (feeding live `trialing` and `Billing attention in 30d` cards), and `seed_admin.py` seeds both `admin@dataspeak.ai` (`superadmin`) and `support@dataspeak.ai` (`support`) in non-production environments.

### Non-Goals & Anti-Goals
- **No tenant content access:** Platform staff (`Superadmin` and `Support`) must never see customer chat messages, SQL result rows, RAG document contents, or decrypted BYOK/OAuth/API secrets.
- **No `Leads` or `Onboarding` tabs in this release:** Scope is the 6 agreed tabs (`Overview`, `Tenants`, `Telemetry`, `Team`, `Audit`, `Account`); white-glove tenant provisioning and lead tracking stay out of scope.
- **No dual-hat switching for platform staff:** Production platform accounts are strictly `tenant_id = NULL` and never access `/dashboard`.
- **No breaking existing `is_platform_admin=True` test fixtures:** Existing tests in `tests/` that construct `User(..., is_platform_admin=True)` with or without `tenant_id` must continue to pass without rewriting 35 test files.

---

## 3. Constraints

- **Alembic:** Linear migration `028_platform_roles_and_team` chained onto `027_voice_sessions_and_escalations`, every DDL op guarded with `sa.inspect(bind)` (`has_column` / `has_index`), preserving `disable_existing_loggers=False` in `backend/migrations/env.py`.
- **SQL Safety:** All SQLAlchemy queries must be ORM or parameterized `text()` — zero f-string SQL interpolation.
- **Privilege Escalation Prevention:** Public `/api/auth/register` and SCIM (`scim_service.py`) must always force `platform_role = None` and `is_platform_admin = False`. Tenant-scoped OIDC callbacks (`oidc_service.py`) must reject (`403`) if the matched user is a platform staff account (`get_platform_role(user) is not None`), preventing both privilege-stripping and customer-SSO crossover `[Builder-Review Call]`.
- **Frontend Theme & Build:** Strict Direction B Dual-Theme Adaptive semantic tokens (`src/styles/theme.css`), zero hardcoded `bg-gray-50`/`bg-white`/`text-gray-900`, must pass `npm run typecheck`, `npm test`, and `npm run build`.
- **Offline CI:** All new backend and frontend tests must run `$0` and 100% offline.

---

## 4. Approaches Considered & Selected

| Approach | Summary | Decision |
|---|---|---|
| **1. Additive `User.platform_role` + Multi-Route `PlatformLayout` Shell** | Add `users.platform_role` (`"superadmin"` \| `"support"` \| `NULL`) in migration `028`, keep `is_platform_admin` compatibility, add `require_platform_staff` / `require_platform_superadmin` + `tenant_id IS NULL` workspace blocks, and build `PlatformLayout.tsx` with 6 lazy `/platform/*` child routes. | **Selected** — preserves `PlatformAuditLog.actor_user_id` FK, unified `/login`, and existing test suites while delivering a true standalone multi-page Platform app. |
| **2. Separate `platform_staff` Table & `/platform/login` Realm** | Store staff in a separate table with a separate JWT login endpoint. | **Rejected** — breaks `PlatformAuditLog.actor_user_id -> users.id` FK, splits `/login`, and requires rewriting existing `FE-1`/`NR-1` test harnesses. |
| **3. Additive `User.platform_role` + Single-Page Tabbed `AdminPanel.tsx`** | Keep everything in one monolithic route/component with query-param tabs. | **Rejected** — bloats bundle/file size and feels less like a standalone multi-page Platform app. |

---

## 5. Architecture & Concrete Contracts

### 5.1 Migration `028_platform_roles_and_team` & ORM / Schemas
- **Alembic Revision:** `028_platform_roles_and_team` (`down_revision = "027_voice_sessions_and_escalations"`).
  - `upgrade()`:
    - Guard with `sa.inspect(bind)`: if `users` lacks `platform_role`, add `Column("platform_role", sa.String(length=24), nullable=True)` and index `ix_users_platform_role`.
    - Backfill: `UPDATE users SET platform_role = 'superadmin' WHERE is_platform_admin = :is_true AND platform_role IS NULL` using `sa.true()`.
  - `downgrade()`:
    - Drop index `ix_users_platform_role` and column `platform_role` if present.
- **ORM (`backend/models.py`):**
  - `User.platform_role = Column(String(24), nullable=True, index=True)` (`"superadmin"` | `"support"` | `None`).
- **Schemas (`backend/schemas.py`):**
  - Add `PlatformRole = Literal["superadmin", "support"]`.
  - Add `platform_role: Optional[PlatformRole] = None` to `UserResponse` (populated via `get_platform_role(user)` or ORM attribute; note `UserResponse` in `schemas.py` also needs a validator/computed fallback or explicit serialization so legacy `is_platform_admin=True, platform_role=None` users report `platform_role="superadmin"` `[Builder-Review Call]`).
  - Extend `PlatformAdminAction` literal (in both `backend/schemas.py` and `src/app/pages/admin/adminConsole.ts`) with:
    - `"team.member_created"`
    - `"team.role_updated"`
    - `"team.deactivated"`
    - `"team.reactivated"`
    - `"team.password_reset"`
  - Add `PlatformOverviewResponse`, `PlatformTeamMemberOut`, `PlatformTeamCreateRequest`, `PlatformTeamCreateResponse`, `PlatformTeamUpdateRequest`, `PlatformTeamResetPasswordRequest`, `PlatformTeamResetPasswordResponse`.

### 5.2 Tiered Platform RBAC & Customer Workspace Isolation
- **Effective Role Helper (`backend/auth.py`):**
  ```python
  def get_platform_role(user: Any) -> Optional[str]:
      raw = getattr(user, "platform_role", None)
      if raw in ("superadmin", "support"):
          return raw
      if getattr(user, "is_platform_admin", False):
          return "superadmin"
      return None
  ```
  - `is_platform_staff(user) -> bool`: `get_platform_role(user) in ("superadmin", "support")`.
  - `is_platform_superadmin(user) -> bool`: `get_platform_role(user) == "superadmin"`.
- **FastAPI Dependencies (`backend/dependencies.py`):**
  - `get_current_user`: skip `assert_tenant_active` when `is_platform_staff(user)` is `True` (so neither `superadmin` nor `support` is ever locked out by a tenant check).
  - `require_platform_staff` (alias `get_current_platform_staff`): requires `is_platform_staff(current_user)`, else `403 "Platform staff access required"`.
  - `require_platform_superadmin` (and `get_current_admin_user` kept as an alias/wrapper for `require_platform_superadmin` so existing `NR-1` / `FE-1` tests asserting `get_current_admin_user` requires superadmin continue to pass unchanged `[Builder-Review Call]`): requires `is_platform_superadmin(current_user)`, else `403 "Platform superadmin access required"`.
  - **Endpoint Gating Matrix:**
    - `require_platform_staff` (`Superadmin` + `Support`):
      - `GET /api/admin/overview`
      - `GET /api/admin/stats`
      - `GET /api/admin/tenants`
      - `GET /api/admin/tenants/{tenant_id}`
      - `GET /api/admin/system-health`
      - `GET /api/admin/llm-telemetry`
      - `GET /api/admin/audit-logs`
      - `GET /api/admin/team`
      - `POST /api/admin/tenants/{tenant_id}/rebuild-index` (non-destructive troubleshooting; requires non-empty `reason` + `SUPERADMIN_WRITE_ACTIONS_ENABLED=true`, writes `PlatformAuditLog`).
    - `require_platform_superadmin` (`Superadmin` only):
      - `POST /api/admin/tenants/{tenant_id}/suspend`
      - `POST /api/admin/tenants/{tenant_id}/reactivate`
      - `PUT /api/admin/tenants/{tenant_id}/quota-override`
      - `POST /api/admin/tenants/{tenant_id}/revoke-keys`
      - `POST /api/admin/team`
      - `PATCH /api/admin/team/{user_id}`
      - `POST /api/admin/team/{user_id}/reset-password`
- **Customer Workspace Isolation (`tenant_id IS NULL` Guard):**
  - Add `require_customer_tenant(current_user: models.User = Depends(get_current_user)) -> int` in `backend/dependencies.py`: if `current_user.tenant_id is None`, raise `HTTPException(403, detail={"code": "PLATFORM_STAFF_NO_WORKSPACE", "detail": "Platform staff accounts do not own a customer workspace."})`.
  - Enforce `tenant_id is None` → `403 PLATFORM_STAFF_NO_WORKSPACE` inside `require_tenant_admin`, `require_source_manager`, `require_query_executor`, `require_key_manager`, and customer-scoped endpoints that currently read `current_user.tenant_id` directly (including `/api/tenant/current`, `/api/databases`, `/api/connections`, `/api/documents`, `/api/files`, `/api/file-insights`, `/api/chat`, `/api/query`, `/api/insights`, `/api/glossary`, `/api/evidence`, `/api/analyses`, `/api/evaluations`, `/api/feedback`, `/api/knowledge-gaps`, `/api/alerts`, `/api/monitoring`, `/api/joins`, `/api/keys`, `/api/ai-credentials`, `/api/chatbot-config`, `/api/connectors`, `/api/voice`, `/api/billing`, `/api/usage`, `/api/enterprise`).
  - **Self-Profile & Password Endpoints:** `GET /api/auth/me`, `PUT /api/auth/me` (profile name/avatar/phone), and `POST /api/auth/change-password` **must** continue to work when `tenant_id is None` (note `audit_service.record_audit_event(..., tenant_id=None)` already safely no-ops; for platform staff password changes, also record a `PlatformAuditLog` or allow `tenant_id=None` cleanly without 500s).

### 5.3 Live `GET /api/admin/overview` & Enriched Tenant List
- **`GET /api/admin/overview` (`backend/routers/admin.py` + `platform_admin_service.py`):**
  Uses grouped SQLAlchemy aggregates (zero per-tenant N+1 queries) across all customer `Tenant` rows (`status`, latest `Subscription`, `DatabaseConnection`, `WidgetKey`, `VoiceConfig`, `ConnectorInstallation`, `ConnectorSyncRun`, `UsageLedgerEntry`, and `llm_gateway_snapshot`):
  1. `tenants`: `{ total, active, trialing, suspended }`
     - `suspended` = `Tenant.status == "suspended"`
     - `trialing` = `Tenant.status == "active"` AND latest `Subscription.status == "trialing"`
     - `active` = `Tenant.status == "active"` AND latest `Subscription.status != "trialing"`
  2. `capabilities`: `{ total_enabled, databases, widgets, voice_configs, connectors }`
     - `databases` = count of `DatabaseConnection` (`is_active == True` or all rows if no `is_active` column) `[Builder-Review Call: count all DatabaseConnection rows per existing tenant_resource_counts]`
     - `widgets` = count of `WidgetKey` with `is_active == True`
     - `voice_configs` = count of `VoiceConfig` with `enabled == True`
     - `connectors` = count of `ConnectorInstallation` with `status == "active"`
     - `total_enabled` = sum of the 4 counts above.
  3. `new_this_month`: `{ count }` (`Tenant.created_at >= current_utc_month_start`).
  4. `billing_attention_30d`: `{ count }` — `Tenant.status == "active"` whose latest `Subscription` satisfies ANY of:
     - `status == "past_due"`
     - `cancel_at_period_end == True`
     - `status == "trialing"` AND `current_period_end` is not null AND `current_period_end <= now + 30 days` (includes expired trials awaiting upgrade so they remain visible in billing attention) `[Builder-Review Call]`
     - `current_period_end` is not null AND `now <= current_period_end <= now + 30 days` (renewing/ending subscriptions within 30 days).
  5. `near_quota_limit`: `{ count }` — `Tenant.status == "active"` with `usage_percent >= 90`.
  6. `operational_alerts`: `{ total, llm_keys_in_cooldown, failed_connector_syncs }`:
     - `llm_keys_in_cooldown`: count of providers/keys currently in cooldown from `llm_gateway_snapshot(llm_metrics.get_summary())`.
     - `failed_connector_syncs`: count of active `ConnectorInstallation` rows whose latest `ConnectorSyncRun.status == "failed"`.
     - `total` = `llm_keys_in_cooldown + failed_connector_syncs`.
  7. `suspended_or_cancelled`: `{ total, suspended, cancelled }` — deduplicated count of tenants where `Tenant.status == "suspended"` OR latest `Subscription.status == "canceled"`, plus separate `suspended` and `cancelled` counts.
- **Enriched `GET /api/admin/tenants` (`backend/routers/analytics.py`):**
  - Preserve all existing response fields (`id`, `company`, `email`, `plan`, `queries`, `databases`, `users_count`, `status`, `joined`, `usage`, `suspended_at`, `period_tokens`, `period_cost_usd`, `quota_source`) so `test_fe1_superadmin_console.py` stays 100% compatible.
  - Add additive fields: `subscription_status`, `cancel_at_period_end`, `current_period_end`, `widgets_count`, `voice_enabled`, `connectors_count`, `billing_attention_30d`.
  - Maintain strict zero-content privacy: never return `messages`, `sql`, `query_text`, `content`, `api_key`, `password`, or `secret` fields.

### 5.4 Platform Team Management APIs (`backend/routers/admin.py`)
- `GET /api/admin/team` (`require_platform_staff`):
  - Query `User` where `User.platform_role.in_(["superadmin", "support"])` OR `User.is_platform_admin == True`.
  - Return `List[PlatformTeamMemberOut]`: `{ id, email, full_name, platform_role, is_active, created_at, last_login_at? }` (no `hashed_password`, no tenant content).
- `POST /api/admin/team` (`require_platform_superadmin`):
  - Body: `{ email: EmailStr, full_name: str, platform_role: PlatformRole, password: Optional[str] = None, reason: str }` (`reason` stripped `min_length=3`).
  - Reject `400` if `email.lower()` already exists in `users`.
  - If `password` provided, require `len(password) >= 8`; otherwise generate `temp_pw = secrets.token_urlsafe(12)`.
  - Create `User(email=email.lower(), full_name=full_name.strip(), hashed_password=get_password_hash(raw_pw), role="Platform Superadmin" if platform_role == "superadmin" else "Platform Support", platform_role=platform_role, is_platform_admin=(platform_role == "superadmin"), is_active=True, is_verified=True, tenant_id=None)`.
  - Write `PlatformAuditLog(action="team.member_created", target_tenant_id=None, target_resource=f"user:{new_user.id}", reason=reason, metadata_json={"platform_role": platform_role, "email": new_user.email})`.
  - Best-effort `send_email()` notification (account-created notice + `/login` URL only — **never** include the plaintext `temporary_password` in the email body or logs; the Superadmin shares it from the one-time UI copy box) `[Builder-Review Call]`.
  - Return `201`: `{ member, temporary_password: raw_pw if generated else None, email_sent }`.
- `PATCH /api/admin/team/{user_id}` (`require_platform_superadmin`):
  - Body: `{ platform_role?: PlatformRole, is_active?: bool, full_name?: str, reason: str }`.
  - Reject `404` if target user does not exist or `get_platform_role(target) is None` (prevents mutating customer users via team API).
  - Reject `400` if `target.id == current_user.id` and `is_active is False` (cannot deactivate self).
  - Reject `400` if the change would leave **zero active Superadmins** (`is_active == True` and effective role `"superadmin"`).
  - Sync `target.is_platform_admin = (target.platform_role == "superadmin")` and `target.role = "Platform Superadmin" if ... else "Platform Support"`.
  - Increment `target.token_version += 1` whenever `platform_role` or `is_active` changes (immediate session revocation/role refresh).
  - Write `PlatformAuditLog` with appropriate action (`team.role_updated`, `team.deactivated`, `team.reactivated`).
- `POST /api/admin/team/{user_id}/reset-password` (`require_platform_superadmin`):
  - Body: `{ password?: str, reason: str }`.
  - Target must be platform staff (`404` otherwise). Generates `secrets.token_urlsafe(12)` if `password` omitted, updates `hashed_password`, increments `token_version += 1`, writes `PlatformAuditLog("team.password_reset")`, returns `{ temporary_password }`.

### 5.5 Public `/signup` 14-Day Trial, Password Change Token Refresh & Dev Seeding
- **Self-Serve Signup (`backend/routers/users.py:register_user` & `github_login`):**
  - Extract a small helper `_init_trial_subscription(db, tenant_id)` called both on self-serve `register_user` (when `not user.invite_token`) and on first-time `github_login` customer org creation `[Builder-Review Call]`: creates `Subscription(tenant_id=tenant_id, plan_tier="free", plan_version=1, status="trialing", currency="usd", unit_amount_minor=0, current_period_end=utc_now() + timedelta(days=14))`. `trialing` remains a passive status after day 14 (covered by `billing_attention_30d` above).
- **Session Continuity on Self-Password Change (`backend/routers/users.py:change_password`):**
  - After bumping `current_user.token_version += 1`, issue and return a fresh `access_token` (`{"message": "Password updated successfully", "access_token": new_token, "token_type": "bearer"}`). Frontend `/platform/account` (and `/dashboard/settings`) updates `localStorage.setItem("token", data.access_token)` if present so the operator isn't logged out on the next API call.
- **Dev/Showcase Seeding (`backend/scripts/seed_admin.py`):**
  - Strictly gated behind `ENVIRONMENT != "production"`.
  - Seeds/updates `admin@dataspeak.ai` (`platform_role="superadmin"`, `is_platform_admin=True`, `tenant_id=None`) and `support@dataspeak.ai` (`DEFAULT_SUPPORT_EMAIL`, `DEFAULT_SUPPORT_PASSWORD="SupportPassword123!"`, `platform_role="support"`, `is_platform_admin=False`, `tenant_id=None`), preserving existing passwords if already created.
  - Stops creating `"DataSpeak Enterprise"` tenant; if a `"DataSpeak Enterprise"` tenant exists with `0` users (after detaching `admin@dataspeak.ai`), `0` `DatabaseConnection`s, and `0` `Document`s, deletes it cleanly.
  - **Retains** seeding the 4 standard customer `Role` rows (`Admin`, `Developer`, `Business Owner`, `Viewer`) since `register_user` and `tests/conftest.py` depend on them `[Builder-Review Call]`.
  - Update `tests/test_phase4_stage_a_regression.py::test_seed_superadmin_idempotency_and_rbac` to assert `admin@dataspeak.ai` has `tenant_id is None`, `platform_role == "superadmin"`, `is_platform_admin is True`, and that the 4 standard `Role` rows exist (removing the obsolete `"DataSpeak Enterprise"` `Membership`/`TenantSettings` assertions) `[Builder-Review Call]`.

### 5.6 Standalone Frontend `/platform/*` Shell & Pages
- **Permissions (`src/app/utils/permissions.ts`):**
  - `getPlatformRole(user): "superadmin" | "support" | null`
  - `canAccessPlatformConsole(user): boolean` (`getPlatformRole(user) !== null`)
  - `isPlatformSuperadmin(user): boolean` (`getPlatformRole(user) === "superadmin"`)
  - Keep `canAccessPlatformAdmin(user)` as a deprecated/compatibility alias for `canAccessPlatformConsole(user)` (or `isPlatformSuperadmin` where appropriate; `AdminPanel.tsx` tests will be updated/expanded for `/platform`).
- **Scoped Operator Theme (`src/styles/theme.css`):**
  - Add `.platform-console` CSS class scoping teal/emerald operator tokens (`--primary: #0D9488`, `--accent: #F0FDFA`, `--accent-foreground: #115E59`, `--ring: #0D9488` in light; `.dark .platform-console`: `--background: #070B0E`, `--card: #0E151B`, `--popover: #131D24`, `--border: #1E293B`, `--primary: #2DD4BF`, `--primary-foreground: #042F2E`, `--accent: rgba(45, 212, 191, 0.14)`, `--accent-foreground: #5EEAD4`, `--ring: #2DD4BF`) so `/platform/*` matches the dark/teal TaleemSuite aesthetic while supporting full light/dark toggling via `next-themes` without altering `/dashboard/*` tokens.
- **Shell (`src/app/components/PlatformLayout.tsx`):**
  - Validates `/api/auth/me` on mount; redirects to `/login` if unauthenticated; renders the `Platform Permission Boundary (HTTP 403)` screen with `"Return to Dashboard"` and `"Sign in as Operator"` if `!canAccessPlatformConsole(user)`.
  - Sticky top header (`h-14` / `border-b border-border bg-card/95 backdrop-blur`):
    - Left: DataSpeak mark + `"DataSpeak"` + `<Badge>Platform</Badge>`
    - Center/Left nav: 6 `NavLink` items (`Overview`, `Tenants`, `Telemetry`, `Team`, `Audit`, `Account`) with active pill state (`bg-muted text-foreground font-medium`).
    - Right: Operator `full_name`, role badge (`Superadmin` or `Support`), `next-themes` sun/moon toggle button, and `Sign out` button.
  - Passes `{ platformUser, platformRole, refreshPlatformUser }` via `<Outlet context={...} />`.
- **6 Lazy-Loaded Pages (`src/app/pages/platform/`):**
  1. `PlatformOverviewPage.tsx` (`/platform`): Header `"Overview"` + subtitle `"Every organization on DataSpeak at a glance."`, 3-column responsive grid (`grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4`) rendering the 7 live cards (`Tenants`, `Capabilities enabled`, `New this month`, `Billing attention in 30d`, `Near quota limit`, `Operational health alerts`, `Suspended & cancelled`) with `"View"` / `"View all"` links to filtered `/platform/tenants?filter=...` or `/platform/telemetry`.
  2. `PlatformTenantsPage.tsx` (`/platform/tenants`): Search + status/health filter pills (`all`, `trialing`, `billing_attention`, `near_limit`, `suspended_cancelled`), tenant table, `TenantDetailSheet` slide-over, and `TenantActionDialog`. Role-gated buttons: `Support` sees `Rebuild Index` only (`Superadmin` kill-switches hidden/disabled with clear tooltip); `Superadmin` sees all 5 actions (`Suspend`/`Reactivate`, `Quota Override`, `Revoke Keys`, `Rebuild Index`).
  3. `PlatformTelemetryPage.tsx` (`/platform/telemetry`): System health summary + `LlmTelemetryPanel` (provider cooldowns, tier traffic, P50/P95 latency, 30-day token/USD cost) + Global Platform Activity Curve.
  4. `PlatformTeamPage.tsx` (`/platform/team`): DataSpeak staff roster table (`Name`, `Email`, `Role`, `Status`, `Created`). `Superadmin` gets `"Add Team Member"` modal (returns one-time temporary password copy box), role toggle (`Support` ↔ `Superadmin`), `Activate`/`Deactivate` (with reason), and `Reset Password` (with reason). `Support` sees read-only roster.
  5. `PlatformAuditPage.tsx` (`/platform/audit`): Reuses `AuditLogTable` with action filter (including `team.*` actions) and tenant filter.
  6. `PlatformAccountPage.tsx` (`/platform/account`): Operator profile card (`full_name`, `email`, `platform_role` badge) + profile name update (`PUT /api/auth/me`) + change password form (`POST /api/auth/change-password`, updating stored JWT token on success).
- **Routing & Login Redirects (`src/app/routes.ts`, `LoginPage.tsx`, `LandingPage.tsx`, `DashboardLayout.tsx`):**
  - `routes.ts`: Add `/platform` with `PlatformLayout` and 6 lazy child routes (`index`, `tenants`, `telemetry`, `team`, `audit`, `account`). Redirect `/admin` → `<Navigate to="/platform" replace />`.
  - `LoginPage.tsx` & `LandingPage.tsx`: After password, OIDC, or GitHub login, if the login response returns `user` with `canAccessPlatformConsole(data.user)` (or fallback `/api/auth/me` check when `LandingPage.tsx` GitHub response omits `user`), navigate to `/platform` instead of `/dashboard`. In `import.meta.env.DEV` on `LoginPage.tsx`, offer quick-fill buttons for both `Superadmin` (`admin@dataspeak.ai`) and `Support` (`support@dataspeak.ai`).
  - `DashboardLayout.tsx`: If `canAccessPlatformConsole(userData) && !userData.tenant_id`, immediately `navigate("/platform", { replace: true })` and remove the old `"Platform Admin"` sidebar block (since platform staff never enter `/dashboard`).

---

## 6. Left to the Builder

- Exact `lucide-react` icon choices for each of the 7 `Overview` cards.
- Exact mobile responsive behavior for the top navbar (e.g., horizontal scroll vs compact dropdown menu on `< md` viewports).
- Whether to share `src/app/pages/admin/components/` directly or re-export them cleanly into `src/app/pages/platform/`.
