# HP2-5 Design Spec — Canonical RBAC Vocabulary, UML Use Case Alignment & Final Defense Sign-Off

**Date:** 2026-12-17  
**Release / Phase:** `HP2-R3` / `HP2-5` (`HP2-5.1-A`, `HP2-5.1-B`, `HP2-5.1-C`)  
**Pathway Reference:** [Hardening Phase 2 Implementation Pathway — Section 11](../../hardening_phase2_implementation_pathway.md#phase-hp2-5)  
**Issues Addressed:** `HP2-I11` (*"Roles are added which are not represented in UC diagram"*), `HP2-I12` (role vocabulary drift across backend and frontend)

---

## 1. Intent & Why

Resolve the remaining FYP jury traceability and RBAC consistency remarks (`HP2-I11`, `HP2-I12`) and execute the final `HP2-R3` E2E rehearsal and sign-off gate across all `HP2` releases (`HP2-0`–`HP2-5`).

## 2. Goals, Non-Goals & Anti-Goals

- **Goals:**
  1. Standardize on **2 Platform Actors** (`Platform Superadmin` / `superadmin`, `Platform Support` / `support`) and **5 Tenant Actors** (`Tenant Admin` / `Admin`, `Developer`, `Business Owner`, `Analyst`, `Viewer`) across `backend/auth.py`, `backend/schemas.py`, `backend/scripts/seed_admin.py`, and `src/app/utils/permissions.ts`.
  2. Normalize legacy role aliases (`owner` → `Admin` / `"Tenant Admin"`, `member` and `business_analyst` → `Analyst` / `"Analyst"`, `team member` → `Viewer` / `"Viewer"`) without breaking existing database rows, JWTs, or OIDC/SCIM mappings.
  3. Surface role capability summaries/tooltips in `SettingsPage.tsx`, `EnterpriseIdentityPage.tsx`, and `PlatformTeamPage.tsx`.
  4. Publish `docs/architecture/USE_CASE_DIAGRAM_AND_RBAC_MATRIX.md` with formal UML actor generalization, subsystem use case diagrams (Mermaid + PlantUML), and a 1-to-1 `Use Case → Actor → Backend Router → Frontend Route` traceability table.
  5. Deliver offline E2E rehearsal tests (`tests/test_hp2_e2e_walkthrough.py`, `src/app/__tests__/hp2_routes_and_walkthrough.test.tsx`), run all verification gates, and publish `docs/reports/hp2_hardening_signoff.md`.
- **Non-Goals:**
  - No database migrations (Alembic head remains `032_billing_sandbox_and_walkthrough`).
  - No deletion of existing capabilities, routes, or backward-compatible RBAC guards.
- **Anti-Goals:**
  - Mutating stored `"Admin"` DB strings into `"Tenant Admin"` (would break existing tenant DB rows, OIDC/SCIM configs, and JWT claims).
  - Weakening `InviteCreate` / `TenantMemberUpdate` strict validation or platform/tenant isolation.

## 3. Approaches Considered

1. **Chosen — Canonical Stored Keys + Canonical Display Labels + Single Alias Normalizer (Zero Migration):**
   Keep stored tenant keys (`Admin`, `Developer`, `Business Owner`, `Analyst`, `Viewer`) and platform keys (`superadmin`, `support`) unchanged, remove `"Member"` as a top-level capability key, route all capability/display lookups through `normalize_tenant_role()` / `normalizeTenantRole()`, and use canonical display labels (`Platform Superadmin`, `Platform Support`, `Tenant Admin`, `Developer`, `Business Owner`, `Analyst`, `Viewer`) in UI dropdowns and badges.
   - *Trade-off:* Stored `"Admin"` stays `"Admin"` internally while displaying as `"Tenant Admin"`; zero DB migration or token invalidation risk.
2. **Rejected — Rename Stored DB Role Strings (`Admin` → `Tenant Admin`):**
   Requires an Alembic data migration, breaks existing JWTs, OIDC/SCIM group mappings, and historical seed scripts.

## 4. Breakdown

- **Sprint `HP2-5.1-A` (`T01`–`T03`):** Backend/frontend canonical role vocabulary, legacy alias normalization, `seed_admin.py` `Analyst` role seeding, UI capability summaries, and parity unit tests.
- **Sprint `HP2-5.1-B` (`T01`–`T02`):** `docs/architecture/USE_CASE_DIAGRAM_AND_RBAC_MATRIX.md` with UML actor hierarchy, 7-subsystem diagrams (Mermaid + PlantUML), and verified 1-to-1 traceability matrix.
- **Sprint `HP2-5.1-C` (`T01`–`T02`):** Automated E2E walkthrough tests (Pytest + Vitest), verification gates (`typecheck`, `vitest`, `build`, `build:widget`, `py_compile`, `trail.cmd check`), `docs/reports/hp2_hardening_signoff.md`, and `todo.md` / `CHANGELOG.md` closure.
