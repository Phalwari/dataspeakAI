# Platform Console (Superadmin & Support) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a standalone TaleemSuite-inspired DataSpeak Platform Console (`/platform/*`) for internal `Superadmin` and `Support` staff with `tenant_id = NULL` workspace isolation, live 7-card `Overview` aggregates, `Team` CRUD provisioning, 14-day `trialing` self-signup tracking, and dual-role dev seeding.

**Architecture:** Add `users.platform_role` (`"superadmin"` | `"support"` | `None`) in linear Alembic migration `028_platform_roles_and_team` while keeping `is_platform_admin` backward-compatible for existing test fixtures; gate `/api/admin/*` routes with `require_platform_staff` vs `require_platform_superadmin` and block `tenant_id = NULL` staff from customer workspace APIs; and build a scoped `.platform-console` teal/emerald `PlatformLayout.tsx` shell with 6 lazy-loaded routes (`/platform`, `/platform/tenants`, `/platform/telemetry`, `/platform/team`, `/platform/audit`, `/platform/account`).

**Tech Stack:** Python 3.10+, FastAPI, SQLAlchemy 2.0, Alembic, React 18, React Router v7, TypeScript, Tailwind CSS v4 (Direction B tokens), `next-themes`, `lucide-react` 1.x, Vitest, pytest.

**Spec:** [`docs/superpowers/specs/2026-12-10-platform-superadmin-support-console-design.md`](../specs/2026-12-10-platform-superadmin-support-console-design.md)

## Global Constraints

- Single linear Alembic head `027_voice_sessions_and_escalations` → `028_platform_roles_and_team`; every DDL op guarded with `sa.inspect(bind)` (`has_column` / `has_index`); preserve `disable_existing_loggers=False` in `backend/migrations/env.py`.
- Zero f-string SQL interpolation; all SQLAlchemy queries must be ORM or parameterized `text()`.
- Strict zero-content tenant privacy across all `/api/admin/*` endpoints (no chat messages, SQL rows, RAG document contents, or decrypted secrets).
- Public `/api/auth/register` and SCIM (`scim_service.py`) always force `platform_role = None` and `is_platform_admin = False`; tenant-scoped OIDC callbacks (`oidc_service.py`) reject (`403`) any matched user with `get_platform_role(user) is not None`.
- Frontend uses Direction B Dual-Theme Adaptive tokens (`src/styles/theme.css`) + scoped `.platform-console` teal/emerald tokens; zero hardcoded `bg-gray-50` / `bg-white` / `text-gray-900`; use only valid `lucide-react` 1.x exports.
- All tests run `$0` and 100% offline; frontend must pass `npm run typecheck`, `npm test`, and `npm run build`.

## Review Focus

1. **`Support` hitting `GET /api/admin/tenants` (`backend/routers/analytics.py`):** `get_admin_tenants` currently checks `is_platform_admin` internally and would return `403` for `Support` (`tenant_id=None`, `is_platform_admin=False`) unless updated to `auth.is_platform_staff(current_user)` — pinned in Task 4.
2. **Pure platform staff hitting any customer workspace route (`Depends(get_current_user)`):** `get_current_user(request: Request = None, ...)` must reject `is_platform_staff(user) and user.tenant_id is None` with `403 PLATFORM_STAFF_NO_WORKSPACE` on customer routes while still allowing `/api/admin/*`, `/api/system/*`, `/api/auth/*`, and direct unit calls (`request=None`) — pinned in Task 2.
3. **Last-Superadmin lockout & cross-boundary mutation on `/api/admin/team/{user_id}`:** Must reject `400` on self-deactivation or demoting/deactivating the last active `superadmin`, return `404` for customer user IDs, and increment `token_version` on role/active changes — pinned in Task 5.
4. **Self-password change (`POST /api/auth/change-password`) invalidating the operator's own session:** Bumping `token_version += 1` invalidates the current JWT unless `change_password` returns a fresh `access_token` and `/platform/account` (plus `SettingsPage.tsx`) stores it in `localStorage` — pinned in Tasks 3 & 8.
5. **Expired 14-day trials (`status == "trialing"` with `current_period_end < now`) dropping out of `billing_attention_30d`:** `platform_overview` and tenant `billing_attention_30d` must include `trialing` subscriptions where `current_period_end <= now + 30 days` (including past-end trials awaiting upgrade) — pinned in Task 4.

---

### Task 1: Migration `028_platform_roles_and_team`, `User.platform_role` ORM & Platform Schemas

**Files:**
- Create: `backend/migrations/versions/028_platform_roles_and_team.py`
- Modify: `backend/models.py` (`User`)
- Modify: `backend/schemas.py` (`UserResponse`, `PlatformAdminAction`, platform overview & team schemas)
- Modify: `docs/database/Full_Project_Schemas.sql`
- Test: `tests/test_platform_console.py`

**Interfaces:**
- Consumes: `027_voice_sessions_and_escalations` (Alembic parent), `Base` (`backend/database.py`).
- Produces: `models.User.platform_role: Optional[str]`; `schemas.PlatformRole = Literal["superadmin", "support"]`; `schemas.UserResponse.platform_role`; `schemas.PlatformAdminAction`; `schemas.PlatformOverviewResponse`; `schemas.PlatformTeamMemberOut`; `schemas.PlatformTeamCreateRequest`; `schemas.PlatformTeamCreateResponse`; `schemas.PlatformTeamUpdateRequest`; `schemas.PlatformTeamResetPasswordRequest`; `schemas.PlatformTeamResetPasswordResponse`.

- [ ] **Step 1: Write the failing migration & schema test**

Create `tests/test_platform_console.py` with `test_migration_028_roundtrip_and_user_response_fallback(tmp_path)`:
- Run `alembic upgrade head`, `alembic downgrade -1`, `alembic upgrade head` against an isolated SQLite DB via `alembic.command`.
- Assert single head == `"028_platform_roles_and_team"`, `users.platform_role` exists with index `ix_users_platform_role`, and any legacy `is_platform_admin=True` row is backfilled to `platform_role="superadmin"`.
- Assert `schemas.UserResponse.model_validate(SimpleNamespace(..., is_platform_admin=True, platform_role=None)).platform_role == "superadmin"`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_platform_console.py -k migration_028 -q`
Expected: FAIL (`028_platform_roles_and_team` not found / `platform_role` missing).

- [ ] **Step 3: Implement migration `028`, `User.platform_role`, schemas, and SQL DDL**

- `backend/migrations/versions/028_platform_roles_and_team.py`:
  - `revision = "028_platform_roles_and_team"`, `down_revision = "027_voice_sessions_and_escalations"`.
  - In `upgrade()`: inspect `users`; if `platform_role` missing, `op.add_column("users", sa.Column("platform_role", sa.String(length=24), nullable=True))` and create index `ix_users_platform_role` if absent; execute parameterized backfill `UPDATE users SET platform_role = 'superadmin' WHERE is_platform_admin = :is_true AND platform_role IS NULL` with `sa.true()`.
  - In `downgrade()`: drop index `ix_users_platform_role` and column `platform_role` guarded by `sa.inspect(bind)`.
- `backend/models.py`: add `platform_role = Column(String(24), nullable=True, index=True)` to `User`.
- `backend/schemas.py`:
  - Add `PlatformRole = Literal["superadmin", "support"]`.
  - Add `platform_role: Optional[PlatformRole] = None` to `UserResponse` with a `model_validator(mode="after")` deriving `"superadmin"` when `platform_role is None and is_platform_admin`.
  - Extend `PlatformAdminAction` with `"team.member_created"`, `"team.role_updated"`, `"team.deactivated"`, `"team.reactivated"`, `"team.password_reset"`.
  - Define `PlatformOverviewResponse`, `PlatformTeamMemberOut`, `PlatformTeamCreateRequest`, `PlatformTeamCreateResponse`, `PlatformTeamUpdateRequest`, `PlatformTeamResetPasswordRequest`, `PlatformTeamResetPasswordResponse`.
- `docs/database/Full_Project_Schemas.sql`: add `platform_role VARCHAR(24)` + index on `users`.

- [ ] **Step 4: Run migration & schema verification**

Run: `python -m alembic -c backend/alembic.ini heads` and `python -m pytest tests/test_platform_console.py -k migration_028 -q`
Expected: Single head `028_platform_roles_and_team` and PASS.

- [ ] **Step 5: Commit**

`git add backend/migrations/versions/028_platform_roles_and_team.py backend/models.py backend/schemas.py docs/database/Full_Project_Schemas.sql tests/test_platform_console.py && git commit -m "feat(platform): add migration 028, User.platform_role, and platform schemas"`

---

### Task 2: Tiered Platform RBAC (`Superadmin` vs `Support`), Workspace Isolation & OIDC/SCIM Guards

**Files:**
- Modify: `backend/auth.py`
- Modify: `backend/dependencies.py`
- Modify: `backend/routers/admin.py`
- Modify: `backend/routers/analytics.py` (`get_system_health`, `get_admin_stats`)
- Modify: `backend/main.py` (`/api/system/llm-metrics`)
- Modify: `backend/services/oidc_service.py` (`_sync_user_role` / `process_callback`)
- Modify: `backend/services/scim_service.py` (`_sync_user_role`)
- Test: `tests/test_platform_console.py`

**Interfaces:**
- Consumes: `models.User.platform_role` (Task 1).
- Produces:
  - `auth.get_platform_role(user: Any) -> Optional[str]`
  - `auth.is_platform_staff(user: Any) -> bool`
  - `auth.is_platform_superadmin(user: Any) -> bool`
  - `dependencies.require_platform_staff(current_user: models.User = Depends(get_current_user)) -> models.User`
  - `dependencies.require_platform_superadmin(current_user: models.User = Depends(get_current_user)) -> models.User`
  - `dependencies.require_customer_tenant(current_user: models.User = Depends(get_current_user)) -> int`

- [ ] **Step 1: Write the failing RBAC, workspace-isolation & OIDC guard tests**

In `tests/test_platform_console.py`, add:
- `test_platform_role_rbac_and_workspace_isolation(isolated_app, isolated_db)`:
  - Create `superadmin` (`platform_role="superadmin"`, `tenant_id=None`), `support` (`platform_role="support"`, `tenant_id=None`), and customer `Admin` (`tenant_id=t1.id`, `is_platform_admin=False`).
  - Assert `support` gets `200` on `GET /api/admin/stats`, `GET /api/admin/system-health`, `GET /api/system/llm-metrics`, `GET /api/admin/llm-telemetry`, `GET /api/admin/audit-logs`, `GET /api/admin/tenants/{t1.id}`, and `POST /api/admin/tenants/{t1.id}/rebuild-index`, and gets `403` on `POST /suspend`, `/reactivate`, `PUT /quota-override`, `POST /revoke-keys`.
  - Assert both `superadmin` and `support` (`tenant_id=None`) get `403` with `code == "PLATFORM_STAFF_NO_WORKSPACE"` on customer workspace endpoints (`GET /api/databases`, `GET /api/tenant/current`, `POST /api/chat`, `GET /api/documents`), while `GET /api/auth/me` returns `200`.
  - Assert `oidc_service` callback matching a `support` or `superadmin` email raises `403` without clearing `platform_role`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_platform_console.py -k platform_role_rbac -q`
Expected: FAIL (`get_platform_role` not defined / `support` gets `403` on reads / workspace returns `404` or `500` instead of `403 PLATFORM_STAFF_NO_WORKSPACE`).

- [ ] **Step 3: Implement tiered RBAC, `tenant_id is None` workspace guard & OIDC/SCIM protection**

- `backend/auth.py`: add `get_platform_role(user)`, `is_platform_staff(user)`, and `is_platform_superadmin(user)`.
- `backend/dependencies.py`:
  - Update `get_current_user(request: Request = None, token: str = Depends(oauth2_scheme), db: Session = Depends(get_db))`:
    - Bypass `assert_tenant_active` when `auth.is_platform_staff(user)` is `True`.
    - When `request is not None` and `auth.is_platform_staff(user)` and `user.tenant_id is None`: allow `/api/auth/`*, `/api/admin/`*, `/api/system/`*; for any other `/api/`* path, raise `HTTPException(403, detail={"code": "PLATFORM_STAFF_NO_WORKSPACE", "detail": "Platform staff accounts do not own a customer workspace."})`.
  - Add `require_platform_staff`, `require_platform_superadmin`, `require_customer_tenant`, and make `get_current_admin_user` call `require_platform_superadmin`.
  - Enforce `if current_user.tenant_id is None: raise HTTPException(403, detail={"code": "PLATFORM_STAFF_NO_WORKSPACE", ...})` in `require_tenant_admin`, `require_source_manager`, `require_query_executor`, `require_key_manager`.
- `backend/routers/admin.py`, `backend/routers/analytics.py` (`get_system_health`, `get_admin_stats`), and `backend/main.py` (`/api/system/llm-metrics`): use `require_platform_staff` on read routes and `rebuild_tenant_index`; keep `suspend`, `reactivate`, `upsert_quota_override`, `revoke_tenant_keys` on `require_platform_superadmin`.
- `backend/services/oidc_service.py`: reject (`403`) if matched user `auth.is_platform_staff(existing_user)` is `True`; otherwise keep `user.platform_role = None` and `user.is_platform_admin = False`.
- `backend/services/scim_service.py`: ensure `_sync_user_role` also sets `user.platform_role = None`.

- [ ] **Step 4: Run RBAC & existing admin regression tests**

Run: `python -m pytest tests/test_platform_console.py tests/test_fe1_superadmin_console.py tests/test_nr1_platform_admin.py -q`
Expected: PASS across all tests.

- [ ] **Step 5: Commit**

`git add backend/auth.py backend/dependencies.py backend/routers/admin.py backend/routers/analytics.py backend/main.py backend/services/oidc_service.py backend/services/scim_service.py tests/test_platform_console.py && git commit -m "feat(platform): add tiered superadmin/support RBAC and workspace isolation"`

---

### Task 3: 14-Day Trial Self-Signup, Password Change Token Refresh & Dual-Role Staff Seeding

**Files:**
- Modify: `backend/routers/users.py` (`register_user`, `github_login`, `change_password`)
- Modify: `backend/scripts/seed_admin.py`
- Modify: `tests/test_phase4_stage_a_regression.py` (`test_seed_superadmin_idempotency_and_rbac`)
- Test: `tests/test_platform_console.py`

**Interfaces:**
- Consumes: `models.User.platform_role` (Task 1), `models.Subscription` (`backend/models.py`).
- Produces: `_init_trial_subscription(db: Session, tenant_id: int) -> models.Subscription`; `change_password` returning `{"message": ..., "access_token": ..., "token_type": "bearer"}`; `seed_admin.seed_superadmin()` seeding `admin@dataspeak.ai` (`superadmin`, `tenant_id=None`) and `support@dataspeak.ai` (`support`, `tenant_id=None`).

- [ ] **Step 1: Write the failing trial-signup, password-refresh, and seeding tests**

In `tests/test_platform_console.py`, add:
- `test_signup_and_github_create_14_day_trial_subscription(isolated_app, isolated_db, monkeypatch)`:
  - `POST /api/auth/register` (no `invite_token`) creates `Subscription` with `status == "trialing"`, `plan_tier == "free"`, and `current_period_end` ~14 days ahead.
  - Mocked first-time `POST /api/auth/github-login` creates `Subscription(status="trialing")` for the new tenant.
- `test_change_password_returns_fresh_token_valid_after_version_bump(isolated_app, isolated_db)`:
  - `POST /api/auth/change-password` returns `access_token`; calling `GET /api/auth/me` with the new `access_token` succeeds (`200`), while the old token returns `401`.
- Update `tests/test_phase4_stage_a_regression.py::test_seed_superadmin_idempotency_and_rbac`: assert `admin@dataspeak.ai` has `tenant_id is None`, `platform_role == "superadmin"`, `is_platform_admin is True`, `support@dataspeak.ai` has `tenant_id is None`, `platform_role == "support"`, `is_platform_admin is False`, no `"DataSpeak Enterprise"` tenant is created, and the 4 standard customer `Role` rows exist.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_platform_console.py -k "trial_subscription or change_password" tests/test_phase4_stage_a_regression.py -k seed_superadmin -q`
Expected: FAIL.

- [ ] **Step 3: Implement `_init_trial_subscription`, `change_password` token refresh & `seed_admin.py` updates**

- `backend/routers/users.py`:
  - Add `_init_trial_subscription(db: Session, tenant_id: int)` creating `Subscription(tenant_id=tenant_id, plan_tier="free", plan_version=1, status="trialing", currency="usd", unit_amount_minor=0, current_period_end=datetime.now(timezone.utc) + timedelta(days=14))`. Call it in `register_user` (when `not user.invite_token`) and in `github_login` (when `not db_user`).
  - In `change_password`: after `db.commit()`, issue a fresh JWT with `tv: current_user.token_version` and return `{"message": "Password updated successfully", "access_token": new_token, "token_type": "bearer"}`.
- `backend/scripts/seed_admin.py`:
  - Stop creating `"DataSpeak Enterprise"` tenant.
  - Seed/verify `admin@dataspeak.ai` (`platform_role="superadmin"`, `is_platform_admin=True`, `role="Platform Superadmin"`, `tenant_id=None`) and `support@dataspeak.ai` (`DEFAULT_SUPPORT_EMAIL`, `DEFAULT_SUPPORT_PASSWORD="SupportPassword123!"`, `platform_role="support"`, `is_platform_admin=False`, `role="Platform Support"`, `tenant_id=None`), preserving existing passwords.
  - Detach `admin@dataspeak.ai` from any legacy `"DataSpeak Enterprise"` tenant and delete `"DataSpeak Enterprise"` only if it has 0 remaining users, 0 `DatabaseConnection`s, and 0 `Document`s.
  - Keep seeding the 4 standard customer `Role` rows (`Admin`, `Developer`, `Business Owner`, `Viewer`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_platform_console.py tests/test_phase4_stage_a_regression.py -k "trial_subscription or change_password or seed_superadmin" -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add backend/routers/users.py backend/scripts/seed_admin.py tests/test_platform_console.py tests/test_phase4_stage_a_regression.py && git commit -m "feat(platform): add 14-day trial signup, password token refresh, and dual-role seeding"`

---

### Task 4: Live `GET /api/admin/overview` (7-Card Aggregates) & Enriched `GET /api/admin/tenants`

**Files:**
- Modify: `backend/services/platform_admin_service.py`
- Modify: `backend/routers/admin.py` (`GET /api/admin/overview`)
- Modify: `backend/routers/analytics.py` (`get_admin_tenants`)
- Test: `tests/test_platform_console.py`

**Interfaces:**
- Consumes: `require_platform_staff` (Task 2), `models.Tenant`, `models.Subscription`, `models.DatabaseConnection`, `models.WidgetKey`, `models.VoiceConfig`, `models.ConnectorInstallation`, `models.ConnectorSyncRun`, `llm_metrics`.
- Produces: `platform_admin_service.platform_overview(db: Session, now: Optional[datetime] = None) -> Dict[str, Any]`; `GET /api/admin/overview` (`PlatformOverviewResponse`); enriched `GET /api/admin/tenants` items with `subscription_status`, `cancel_at_period_end`, `current_period_end`, `widgets_count`, `voice_enabled`, `connectors_count`, `billing_attention_30d`.

- [ ] **Step 1: Write the failing overview & enriched tenant-list tests**

In `tests/test_platform_console.py`, add:
- `test_platform_overview_7_cards_and_support_tenants_access(isolated_app, isolated_db)`:
  - Seed 4 tenants: (1) active paid with DB + active widget + enabled voice + active connector (latest sync `"failed"`), (2) active `trialing` expiring in 10 days, (3) active `trialing` expired 2 days ago (verifies Review Focus #5), (4) `suspended` tenant with `Subscription(status="canceled")`. Also seed a quota override at `>=90%` usage on tenant 1.
  - Call `GET /api/admin/overview` and `GET /api/admin/tenants` as **Support** (`tenant_id=None`, `is_platform_admin=False`) — assert `200` on both (verifies Review Focus #1).
  - Assert exact card counts: `tenants={total:4, active:1, trialing:2, suspended:1}`, `capabilities.total_enabled == 4`, `billing_attention_30d.count == 2`, `near_quota_limit.count == 1`, `operational_alerts.failed_connector_syncs == 1`, `suspended_or_cancelled.total == 1`.
  - Assert zero forbidden content keys (`messages`, `sql`, `query_text`, `content`, `api_key`, `password`, `secret`) in both responses.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_platform_console.py -k platform_overview -q`
Expected: FAIL (`404` on `/api/admin/overview` and `403` for Support on `/api/admin/tenants`).

- [ ] **Step 3: Implement `platform_overview`, `/api/admin/overview`, and enriched `get_admin_tenants`**

- `backend/services/platform_admin_service.py`:
  - Add grouped aggregate helpers (`latest_subscriptions_by_tenant`, `capability_counts_by_tenant`, `failed_connector_syncs_count`, `is_billing_attention_30d(tenant_status, sub, now)`, and `platform_overview(db, now=None)`).
- `backend/routers/admin.py`:
  - Add `GET /api/admin/overview` gated by `require_platform_staff`, returning `schemas.PlatformOverviewResponse`.
- `backend/routers/analytics.py:get_admin_tenants`:
  - Switch dependency from `get_current_admin_user` to `require_platform_staff` and internal check to `auth.is_platform_staff(current_user)`.
  - Append `subscription_status`, `cancel_at_period_end`, `current_period_end`, `widgets_count`, `voice_enabled`, `connectors_count`, and `billing_attention_30d` to each item while preserving all existing fields.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_platform_console.py tests/test_fe1_superadmin_console.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add backend/services/platform_admin_service.py backend/routers/admin.py backend/routers/analytics.py tests/test_platform_console.py && git commit -m "feat(platform): add live 7-card /api/admin/overview and enriched tenant list"`

---

### Task 5: Platform Team Management APIs (`/api/admin/team`)

**Files:**
- Modify: `backend/services/platform_admin_service.py` (`count_active_superadmins`)
- Modify: `backend/routers/admin.py` (`GET/POST /api/admin/team`, `PATCH /api/admin/team/{user_id}`, `POST /api/admin/team/{user_id}/reset-password`)
- Test: `tests/test_platform_console.py`

**Interfaces:**
- Consumes: `require_platform_staff`, `require_platform_superadmin` (Task 2), `record_audit` (`platform_admin_service.py`).
- Produces: `GET /api/admin/team`, `POST /api/admin/team`, `PATCH /api/admin/team/{user_id}`, `POST /api/admin/team/{user_id}/reset-password`.

- [ ] **Step 1: Write the failing Team API tests**

In `tests/test_platform_console.py`, add `test_platform_team_crud_guards_and_audit(isolated_app, isolated_db, monkeypatch)`:
- `Support` can `GET /api/admin/team` (`200`) but gets `403` on `POST /api/admin/team`, `PATCH /api/admin/team/{id}`, and `POST /reset-password`.
- `Superadmin` creates a `Support` member via `POST /api/admin/team` (`201`): asserts `tenant_id is None`, `is_platform_admin is False`, `is_verified is True`, `temporary_password` is returned, `send_email` mock was called **without** `temporary_password` in the email body, and `PlatformAuditLog("team.member_created")` was written.
- Duplicate email returns `400`; mutating a customer user ID returns `404`; self-deactivation returns `400`; demoting or deactivating the last active `superadmin` returns `400`.
- `PATCH /api/admin/team/{id}` promoting `Support` → `Superadmin` bumps `token_version` (old JWT returns `401`) and sets `is_platform_admin=True`.
- `POST /api/admin/team/{id}/reset-password` returns a new `temporary_password`, bumps `token_version`, and logs `team.password_reset`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_platform_console.py -k platform_team -q`
Expected: FAIL (`404` on `/api/admin/team`).

- [ ] **Step 3: Implement Team CRUD endpoints & last-superadmin guards**

- `backend/services/platform_admin_service.py`: add `count_active_superadmins(db: Session) -> int` and `list_platform_team(db: Session) -> List[models.User]`.
- `backend/routers/admin.py`: implement `GET /api/admin/team` (`require_platform_staff`), `POST /api/admin/team` (`require_platform_superadmin`, status `201`), `PATCH /api/admin/team/{user_id}` (`require_platform_superadmin`), and `POST /api/admin/team/{user_id}/reset-password` (`require_platform_superadmin`), enforcing all guards, `token_version += 1` revocation, `PlatformAuditLog` writes, and password-free email notifications.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_platform_console.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add backend/services/platform_admin_service.py backend/routers/admin.py tests/test_platform_console.py && git commit -m "feat(platform): add /api/admin/team provisioning and role management APIs"`

---

### Task 6: Frontend Platform Permissions, `.platform-console` Teal Theme, `PlatformLayout` Shell & Auth Redirects

**Files:**
- Modify: `src/app/utils/permissions.ts`
- Modify: `src/app/utils/permissions.test.ts`
- Modify: `src/styles/theme.css`
- Create: `src/app/components/PlatformLayout.tsx`
- Modify: `src/app/routes.ts`
- Modify: `src/app/pages/LoginPage.tsx`
- Modify: `src/app/pages/LandingPage.tsx`
- Modify: `src/app/components/DashboardLayout.tsx`
- Create: `src/app/pages/platform/PlatformConsole.test.tsx`

**Interfaces:**
- Consumes: `UserResponse.platform_role` (Task 1).
- Produces:
  - `getPlatformRole(user: PermissionUser | null | undefined): "superadmin" | "support" | null`
  - `canAccessPlatformConsole(user: PermissionUser | null | undefined): boolean`
  - `isPlatformSuperadmin(user: PermissionUser | null | undefined): boolean`
  - `PlatformLayout` exporting `usePlatformContext(): { platformUser: PermissionUser; platformRole: "superadmin" | "support"; refreshPlatformUser: () => Promise<void> }`
  - `.platform-console` CSS scope in `src/styles/theme.css`.

- [ ] **Step 1: Write failing permission & shell boundary tests**

- In `src/app/utils/permissions.test.ts`: test `getPlatformRole`, `canAccessPlatformConsole`, and `isPlatformSuperadmin` for `support`, `superadmin`, legacy `{ is_platform_admin: true }`, and customer `Admin` (`false`).
- In `src/app/pages/platform/PlatformConsole.test.tsx`: test that `PlatformLayout` renders the top navbar (`DataSpeak`, `Platform`, 6 nav tabs `Overview`, `Tenants`, `Telemetry`, `Team`, `Audit`, `Account`, role badge `Support`/`Superadmin`, theme toggle, `Sign out`) for `support` and `superadmin`, and renders the `HTTP 403 Forbidden` `Platform Permission Boundary` screen for a customer `Admin` (`is_platform_admin: false, platform_role: null`).

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `npx.cmd vitest run src/app/utils/permissions.test.ts src/app/pages/platform/PlatformConsole.test.tsx`
Expected: FAIL (`canAccessPlatformConsole` / `PlatformLayout` not found).

- [ ] **Step 3: Implement permissions, `.platform-console` CSS tokens, `PlatformLayout.tsx`, routes & auth redirects**

- `src/app/utils/permissions.ts`: extend `PermissionUser` with `platform_role?: "superadmin" | "support" | null`; add `getPlatformRole`, `canAccessPlatformConsole`, `isPlatformSuperadmin`, and keep `canAccessPlatformAdmin` as an alias for `canAccessPlatformConsole`.
- `src/styles/theme.css`: add `.platform-console` and `.dark .platform-console` teal/emerald semantic tokens (`--primary: #0D9488` light / `#2DD4BF` dark, `--background: #070B0E` dark, `--card: #0E151B` dark, etc.).
- `src/app/components/PlatformLayout.tsx`: implement TaleemSuite-style sticky top-nav shell with `next-themes` toggle, `Sign out`, `/api/auth/me` verification, `403` boundary card, and `<Outlet context={...} />`.
- `src/app/routes.ts`: mount `/platform` with `PlatformLayout` + 6 lazy child routes (`index`, `tenants`, `telemetry`, `team`, `audit`, `account`) and redirect `/admin` → `<Navigate to="/platform" replace />`.
- `src/app/pages/LoginPage.tsx` & `src/app/pages/LandingPage.tsx`: route `canAccessPlatformConsole(user)` to `/platform` after password, OIDC, or GitHub OAuth login; add dev-only `Support` quick-fill button alongside `Superadmin` in `LoginPage.tsx`.
- `src/app/components/DashboardLayout.tsx`: redirect pure platform staff (`canAccessPlatformConsole(userData) && !userData.tenant_id`) to `/platform` and remove the customer sidebar `"Platform Admin"` block.

- [ ] **Step 4: Run Vitest to verify it passes**

Run: `npx.cmd vitest run src/app/utils/permissions.test.ts src/app/pages/platform/PlatformConsole.test.tsx`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add src/app/utils/permissions.ts src/app/utils/permissions.test.ts src/styles/theme.css src/app/components/PlatformLayout.tsx src/app/routes.ts src/app/pages/LoginPage.tsx src/app/pages/LandingPage.tsx src/app/components/DashboardLayout.tsx src/app/pages/platform/PlatformConsole.test.tsx && git commit -m "feat(platform): add PlatformLayout top-nav shell, teal theme, and auth redirects"`

---

### Task 7: `Overview`, `Tenants` (Filterable + Role-Gated), `Telemetry` & `Audit` Platform Pages

**Files:**
- Modify: `src/app/pages/admin/adminConsole.ts`
- Modify: `src/app/pages/admin/components/TenantDetailSheet.tsx`
- Modify: `src/app/pages/admin/components/AuditLogTable.tsx`
- Create: `src/app/pages/platform/PlatformOverviewPage.tsx`
- Create: `src/app/pages/platform/PlatformTenantsPage.tsx`
- Create: `src/app/pages/platform/PlatformTelemetryPage.tsx`
- Create: `src/app/pages/platform/PlatformAuditPage.tsx`
- Test: `src/app/pages/platform/PlatformConsole.test.tsx`

**Interfaces:**
- Consumes: `PlatformLayout` context (Task 6), `/api/admin/overview`, enriched `/api/admin/tenants` (Task 4), `LlmTelemetryPanel`, `TenantDetailSheet`, `TenantActionDialog`, `AuditLogTable`.
- Produces: 4 lazy-loaded platform route components + `TenantDetailSheet.canRunSuperadminActions?: boolean` prop.

- [ ] **Step 1: Write failing page tests for `Overview`, `Tenants`, `Telemetry`, and `Audit`**

In `src/app/pages/platform/PlatformConsole.test.tsx`, add tests verifying:
- `PlatformOverviewPage` renders all 7 live cards from `GET /api/admin/overview` (`Tenants`, `Capabilities enabled`, `New this month`, `Billing attention in 30d`, `Near quota limit`, `Operational health alerts`, `Suspended & cancelled`) with zero `"Simulated"` text and working `"View"` / `"View all"` links.
- `PlatformTenantsPage` applies URL `?filter=near_limit` / `billing_attention` / `suspended_cancelled` filters, shows only `Rebuild Index` to `Support`, and shows all 5 actions (`Suspend`/`Reactivate`, `Quota Override`, `Revoke Keys`, `Rebuild Index`) to `Superadmin`.
- `PlatformTelemetryPage` renders live `LlmTelemetryPanel` + system health + Global Platform Activity Curve; `PlatformAuditPage` renders `AuditLogTable` including `team.*` actions with `"Platform Team"` target fallback.

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `npx.cmd vitest run src/app/pages/platform/PlatformConsole.test.tsx`
Expected: FAIL (page modules not found).

- [ ] **Step 3: Implement `Overview`, `Tenants`, `Telemetry`, and `Audit` pages + shared component updates**

- `src/app/pages/admin/adminConsole.ts`: add `PlatformOverview`, `PlatformTeamMember`, `PlatformTeamCreateResponse`, `TenantFilterKey`, `PlatformAdminAction` (`team.*` values), and `TenantItem` enrichment fields.
- `src/app/pages/admin/components/TenantDetailSheet.tsx`: add optional `canRunSuperadminActions = true` prop; when `false` (`Support`), hide or disable `Suspend`/`Reactivate`, `Quota Override`, and `Revoke Keys` while keeping `Rebuild Index` enabled.
- `src/app/pages/admin/components/AuditLogTable.tsx`: add human-readable labels for `team.*` actions and render `"Platform Team"` when `target_tenant_id == null`.
- Create `PlatformOverviewPage.tsx`, `PlatformTenantsPage.tsx`, `PlatformTelemetryPage.tsx`, and `PlatformAuditPage.tsx` using Direction B semantic tokens and valid `lucide-react` 1.x icons.

- [ ] **Step 4: Run Vitest to verify all pass**

Run: `npx.cmd vitest run src/app/pages/platform/PlatformConsole.test.tsx src/app/pages/admin/AdminPanel.test.tsx`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add src/app/pages/admin/adminConsole.ts src/app/pages/admin/components/TenantDetailSheet.tsx src/app/pages/admin/components/AuditLogTable.tsx src/app/pages/platform/PlatformOverviewPage.tsx src/app/pages/platform/PlatformTenantsPage.tsx src/app/pages/platform/PlatformTelemetryPage.tsx src/app/pages/platform/PlatformAuditPage.tsx src/app/pages/platform/PlatformConsole.test.tsx && git commit -m "feat(platform): add Overview, Tenants, Telemetry, and Audit console pages"`

---

### Task 8: `Team` & `Account` Platform Pages, Full Regression Gate & Docs Sync

**Files:**
- Create: `src/app/pages/platform/PlatformTeamPage.tsx`
- Create: `src/app/pages/platform/PlatformAccountPage.tsx`
- Modify: `src/app/pages/dashboard/SettingsPage.tsx` (store returned `access_token` on password change)
- Modify: `AGENTS.md`
- Modify: `CHANGELOG.md`
- Test: `src/app/pages/platform/PlatformConsole.test.tsx`

**Interfaces:**
- Consumes: `/api/admin/team*` (Task 5), `POST /api/auth/change-password` returning `access_token` (Task 3), `PUT /api/auth/me`.
- Produces: `PlatformTeamPage`, `PlatformAccountPage`.

- [ ] **Step 1: Write failing tests for `Team` & `Account` pages**

In `src/app/pages/platform/PlatformConsole.test.tsx`, add tests verifying:
- `PlatformTeamPage`: `Support` sees read-only roster without `"Add Team Member"` or mutation controls; `Superadmin` submits `"Add Team Member"` modal and sees the one-time `temporary_password` copy banner, and can change role / deactivate / reset password with mandatory `reason`.
- `PlatformAccountPage`: updates profile name (`PUT /api/auth/me`) and changes password (`POST /api/auth/change-password`), updating `localStorage.getItem("token")` when `access_token` is returned (verifies Review Focus #4).

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `npx.cmd vitest run src/app/pages/platform/PlatformConsole.test.tsx -t "Team|Account"`
Expected: FAIL (page modules not found).

- [ ] **Step 3: Implement `PlatformTeamPage.tsx`, `PlatformAccountPage.tsx`, `SettingsPage.tsx` token update & docs**

- Create `src/app/pages/platform/PlatformTeamPage.tsx` and `src/app/pages/platform/PlatformAccountPage.tsx` using Direction B semantic tokens.
- In `src/app/pages/dashboard/SettingsPage.tsx`: if `POST /api/auth/change-password` returns `data.access_token`, call `localStorage.setItem("token", data.access_token)`.
- Update `AGENTS.md` (document `/platform/*`, `Superadmin` & `Support` roles, migration `028`, and `support@dataspeak.ai` dev seeding) and `CHANGELOG.md` (`## [Unreleased]`).

- [ ] **Step 4: Run full verification gate**

Run:
1. `python -m alembic -c backend/alembic.ini heads` → single head `028_platform_roles_and_team`
2. `python -m pytest tests/test_platform_console.py tests/test_fe1_superadmin_console.py tests/test_nr1_platform_admin.py tests/test_phase4_stage_a_regression.py tests/test_enterprise_identity.py -q` → PASS
3. `npm run typecheck` → PASS
4. `npm test` → PASS
5. `npm run build` → PASS
6. `trail.cmd build` and `trail.cmd check` → PASS

- [ ] **Step 5: Commit**

`git add src/app/pages/platform/PlatformTeamPage.tsx src/app/pages/platform/PlatformAccountPage.tsx src/app/pages/dashboard/SettingsPage.tsx src/app/pages/platform/PlatformConsole.test.tsx AGENTS.md CHANGELOG.md && git commit -m "feat(platform): add Team and Account pages, sync docs, and verify full gate"`
