# DataSpeakAI — Hardening Phase 2 Implementation Pathway (`HP2-0` – `HP2-5`)

**Document date:** 2026-12-15  
**Closure date:** 2026-12-17  
**Audit baseline:** Git revision `fe8a47f` (`v1.7.5`, Alembic head `030_widget_key_appearance`; `NR1`–`NR3`, `CE1`–`CE3`, and `FE1`–`FE3` completed)  
**Triggering audit:** Post-100% FYP Jury Evaluation Remarks & Production Cloudflare Pages (`app.dataspeak.live`) Runtime Telemetry  
**Document status:** **Officially Closed — Completed & Signed Off (`46/46` tasks across `HP2-0`–`HP2-5`; see [HP2 Hardening Sign-Off Report](reports/hp2_hardening_signoff.md))**  
**Audience:** Project owner, developers, reviewers, QA engineers, and AI coding agents  
**Planning method:** Dependency-based sprints; no promised calendar dates  
**Task namespace:** `HP2-` (`HP2-0` – `HP2-5`), e.g. `HP2-1.1-A-T01` (zero collision with `NR-`, `CE-`, `FE-`, or legacy Phase 6/7 IDs in `todo.md`)  
**Execution hierarchy:** Release → Phase → Milestone → Sprint → Task → Verification

> **Closure Notice (2026-12-17):** All 3 Hardening Phase 2 releases (`HP2-R1`, `HP2-R2`, `HP2-R3`), all 6 phases (`HP2-0`–`HP2-5`, `46/46` tasks), and all 12 jury/production findings (`HP2-I01`–`HP2-I12`) have been completed, verified, and archived in [`todo.md`](../todo.md) and [`CHANGELOG.md`](../CHANGELOG.md). See [`docs/reports/hp2_hardening_signoff.md`](reports/hp2_hardening_signoff.md) and [`docs/architecture/USE_CASE_DIAGRAM_AND_RBAC_MATRIX.md`](architecture/USE_CASE_DIAGRAM_AND_RBAC_MATRIX.md) for final sign-off evidence.
>
> Historical pathway note: Originally authored as an implementation roadmap following the 4-step workflow:
> 1. **Map one `HP2-*` phase** from this document into `todo.md` (`Selected phase work area`).
> 2. **Claim & implement** ready tasks in dependency order, keeping edits scoped to owned files.
> 3. **Verify** against deterministic CI suites, live multi-tenant checks, and `trail.cmd check`.
> 4. **Archive & log:** mark `[x]` with completion metadata, move completed task blocks to `todo.md` `## 📦 Archived / Completed Tasks`, and record summaries under `CHANGELOG.md` `## [Unreleased]`.

---

## Contents

1. [Purpose, decisions, and release boundaries](#purpose)
2. [Current system and verified baseline](#baseline)
3. [Current issues, reasons, and resolution mapping (HP2-I01 – HP2-I12)](#issues)
4. [Architecture and compatibility decisions](#decisions)
5. [How developers and agents work together](#coordination)
6. [HP2-R1 / Phase HP2-0 — Baseline reproduction, domain-accurate showcase fixtures, and migration control](#phase-hp2-0)
7. [HP2-R1 / Phase HP2-1 — Production SPA navigation, chunk-load resilience, and edge caching](#phase-hp2-1)
8. [HP2-R1 / Phase HP2-2 — End-to-end payment gateway integration and subscription lifecycle](#phase-hp2-2)
9. [HP2-R2 / Phase HP2-3 — Instant & streaming CSV analytics, target selection, and resilient ingestion](#phase-hp2-3)
10. [HP2-R2 / Phase HP2-4 — Cohesive UI design system, progressive navigation, and guided system walkthrough](#phase-hp2-4)
11. [HP2-R3 / Phase HP2-5 — Canonical RBAC vocabulary, UML Use Case alignment, and final defense sign-off](#phase-hp2-5)
12. [Public interfaces and additive migration register (031+)](#interfaces)
13. [Verification, quantitative release gates, rollout, and rollback](#verification)
14. [Existing backlog mapping and first execution order](#backlog)
15. [Task dispatch and completion templates](#templates)
16. [Glossary and engineering references](#references)

---

<a id="purpose"></a>
## 1. Purpose, decisions, and release boundaries

Following completion of `NR1`–`NR3` (security, query safety, durability), `CE1`–`CE3` (Hybrid RAG, NL-to-SQL/MongoDB, guardrails, evaluations), and `FE1`–`FE3` (platform console, knowledge gaps, Shopify connector, dual-channel voice agent), the 100% FYP jury evaluation and live production usage on `app.dataspeak.live` surfaced concrete operational, UX, commercial-billing, and SRS-traceability gaps. The objective of **Hardening Phase 2 (`HP2`)** is to resolve every one of these findings systematically without regressing any existing security, grounding, or multi-tenant isolation guarantees.

The project owner and roadmap baseline establish these staged releases:

| Release | Intended outcome | Required phases | Release boundary |
|---|---|---|---|
| **`HP2-R1` — Production Navigation Stability & Live Commercial Billing** | Zero transient chunk-load crashes on Cloudflare Pages; working Stripe Test/Live Checkout + built-in Interactive Sandbox Checkout gateway, real plan transitions (`Free` ↔ `Pro` ↔ `Enterprise`), webhook/return activation, printable invoices, and enforced plan entitlements | `HP2-0`, `HP2-1`, `HP2-2` | Every lazy route recovers automatically from chunk/deploy skew; upgrading a plan mutates `Subscription`, `Invoice`, `Payment`, and `UsageLedger` quotas in both Stripe and Sandbox modes |
| **`HP2-R2` — High-Speed Interactive CSV Analytics & Cohesive Guided UX** | `< 2s` instant statistical profiling + live SSE AutoML (`< 25s` P95, zero 3-minute blocking HTTP hangs), persistent dropzone, user-selectable ML target & problem type, non-leaky business showcase datasets, unified `PageShell` design system, progressive sidebar navigation, and an interactive in-app **Guided System Walkthrough** | `HP2-3`, `HP2-4` | Zero 502/504 timeouts on CSV upload/analysis; resilient CSV encoding/delimiter parsing; unified header/form/chart tokens across all 23 pages; 5-step guided tour verified |
| **`HP2-R3` — RBAC ↔ UML Use Case Traceability & Re-Defense Sign-Off** | Unified role vocabulary across backend/frontend/seeding, complete UML Use Case Diagram (with actor generalization hierarchy covering Platform Staff, Tenant Roles, and External Visitors/Callers), SRS traceability matrix, and automated E2E walkthrough smoke gate | `HP2-5` | 100% 1-to-1 parity between UI role dropdowns, `backend/auth.py`, and `docs/architecture/USE_CASE_DIAGRAM_AND_RBAC_MATRIX.md`; full 10-minute jury demo E2E suite green |

### What remains outside these releases

- **Presenter dataset-domain study:** The jury remark *"No understanding of data set"* is a presenter preparation item outside application code changes; however, `HP2-0.1-B` replaces leaky/toy sample datasets with clear, domain-authentic business datasets so presenters can explain every metric and target column naturally.
- **No autonomous write SQL:** Do not grant `INSERT`/`UPDATE`/`DELETE`/`DDL` access to customer databases.
- **No feature deletion:** Do not delete any of the 23 tenant dashboard pages, `/platform/*` operator pages, or existing `NR`/`CE`/`FE` capabilities; use progressive disclosure and unified UI shells instead.

### Reading the identifiers

`HP2-1.1-A-T01` means **Hardening Phase 2**, Phase `HP2-1`, Milestone `1.1`, Sprint `A`, Task `01`. Sprint steps are executable task boundaries. A task may be split further during dispatch, but its parent ID, acceptance criteria, and dependencies must remain traceable.

```mermaid
flowchart TD
    A["HP2-0: Baseline Probes and Clean Showcase Fixtures"] --> B["HP2-1: SPA Chunk Resilience and Edge Cache"]
    A --> C["HP2-2: Stripe and Sandbox Payment Lifecycle"]
    A --> D["HP2-3: Streaming CSV Analytics and Target Picker"]
    B --> R1["HP2-R1 Release Gate"]
    C --> R1
    R1 --> E["HP2-4: Unified UI Shell, Progressive Nav, and Walkthrough"]
    D --> E
    E --> R2["HP2-R2 Release Gate"]
    R2 --> F["HP2-5: Canonical RBAC, UML Use Case Matrix, and E2E Sign-Off"]
    F --> R3["HP2-R3 Final Re-Defense Gate"]
```

---

<a id="baseline"></a>
## 2. Current system and verified baseline

### 2.1 How the application currently works vs. what `HP2` preserves

| Area | Current execution path (`fe8a47f` / `v1.7.5`) | What `HP2` must preserve |
| :--- | :--- | :--- |
| **Routing & Cloudflare Pages CD** | `src/app/routes.ts` defines 29 lazy-loaded `/dashboard/*` and `/platform/*` routes via bare `import()`; `.github/workflows/ci-cd.yml` deploys `dist/` via `wrangler pages deploy dist`. | Domain split (`dataspeak.live` vs `app.dataspeak.live`), `withAppHostGuard`, `RouteHydrateFallback`, and `NotFoundPage` 404 handling. |
| **Billing & Subscriptions** | `backend/services/billing_service.py` + `backend/routers/billing.py` + `BillingPage.tsx` manage `Subscription`, `Invoice`, `Payment`, and `TenantBudgetPolicy` with Stripe Checkout/Webhook scaffolding. | `TenantBudgetPolicy` (monthly spend caps, warning thresholds, model downgrade/hard-stop), Stripe webhook signature verification, and `UsageLedger` integration. |
| **CSV & File Analytics** | `backend/routers/files.py`, `backend/routers/file_insights.py`, `backend/services/automl_service.py`, and `CsvAnalyticsPage.tsx` upload CSV/XLSX files, profile data, and run AutoML + LLM chart/insight generation. | Two-tier L1 Redis + L2 DB caching, full-dataset exact KPI computation (no sampling bias on aggregates), and the 6-hue CVD-safe chart palette (`csvAnalytics.ts`). |
| **Dashboard Shell & Theme** | `DashboardLayout.tsx` + `src/app/components/shell/navigation.ts` render 22 links across 6 sidebar groups; Landing/Auth force `dark cosmic`, while Dashboard defaults to light mode with dark toggle. | All 23 tenant dashboard routes, `Cmd+K` quick-jump palette, breadcrumb resolution, and light/dark theme support. |
| **RBAC & Platform Console** | `backend/auth.py`, `backend/dependencies.py`, `src/app/utils/permissions.ts`, and `/platform/*` separate `superadmin`/`support` (`tenant_id = NULL`) from tenant roles. | Strict tenant/platform isolation, `token_version` revocation, and `UserDatabaseAccess` per-database permissions. |

### 2.2 Audit evidence and limitations

Findings below were verified by direct source inspection and `trail.cmd` graph queries at revision `fe8a47f` (`v1.7.5`, 31 routers, 87 ORM models, 30 Alembic migrations):

| Area audited | Observed defect / behavior | Code evidence |
| :--- | :--- | :--- |
| **Production route loading** | Bare `async lazy(() => import(...))` across all 29 child routes has zero retry/backoff and no `vite:preloadError` recovery; `public/` has no `_headers` or `_redirects` for Cloudflare Pages. | [src/app/routes.ts](../src/app/routes.ts#L120-L357), [NotFoundPage.tsx](../src/app/pages/NotFoundPage.tsx#L49-L61), [ci-cd.yml](../.github/workflows/ci-cd.yml#L313-L319) |
| **Payment & subscription** | When `STRIPE_SECRET_KEY` is unset, `get_billing_mode()` returns `"test"` and `create_checkout_session()` loops directly back to `/dashboard/billing?checkout=success` without payment UI, `Subscription` update, `Invoice`, or `Payment`. | [billing_service.py](../backend/services/billing_service.py#L157-L158), [billing_service.py](../backend/services/billing_service.py#L289-L293), [BillingPage.tsx](../src/app/pages/dashboard/BillingPage.tsx#L238-L277) |
| **CSV upload & AutoML** | `CsvAnalyticsPage.tsx` calls synchronous `GET /api/file-insights/ml-analysis/{id}?refresh=true` (~2–3 min blocking across 3 LLM layers + AutoML), ignores `stream_ml_analysis` SSE, hides drag-drop when a dataset is open, and `files.py` uses bare `pd.read_csv(tmp_path)`. | [CsvAnalyticsPage.tsx](../src/app/pages/dashboard/CsvAnalyticsPage.tsx#L158-L238), [files.py](../backend/routers/files.py#L82-L87), [file_insights.py](../backend/routers/file_insights.py#L28-L111), [automl_service.py](../backend/services/automl_service.py#L1899-L2018) |
| **UI & system walkthrough** | `navigation.ts` lists 22 flat links at once; pages mix Tailwind v4, MUI v7, and Radix styles with inconsistent headers; no in-app onboarding stepper or guided walkthrough exists. | [navigation.ts](../src/app/components/shell/navigation.ts#L38-L91), [DashboardLayout.tsx](../src/app/components/DashboardLayout.tsx#L46-L150) |
| **RBAC ↔ UC diagram** | 9 role strings/aliases appear across `auth.py`, `schemas.py`, `seed_admin.py`, and `permissions.ts` (`superadmin`, `support`, `Admin`, `owner`, `Developer`, `Business Owner`, `Analyst`, `Member`, `business_analyst`, `Viewer`), with no matching UML Use Case diagram in `docs/architecture/`. | [backend/auth.py](../backend/auth.py#L64-L224), [src/app/utils/permissions.ts](../src/app/utils/permissions.ts#L135-L224) |

---

<a id="issues"></a>
## 3. Current issues, reasons, and resolution mapping (`HP2-I01` – `HP2-I12`)

**Severity:** `P0` blocks live production demos or core commercial/functional flows. `P1` is a major usability, correctness, or traceability failure flagged by the jury. `P2` is structural/maintainability alignment.

| ID / Priority | Jury Remark / Runtime Symptom | Root Cause in Codebase | Target Sprint |
| :--- | :--- | :--- | :--- |
| **`HP2-I01 / P0`** | *"When navigating to some dashboards, getting error as this page isn't available, after some time it works"* | All 29 lazy routes in `src/app/routes.ts` use bare `import()` without retry or `vite:preloadError` reload; transient network/edge hiccups or post-deploy chunk hash mismatches trigger `RouteErrorBoundary` (`NotFoundPage.tsx`). | [HP2-1.1-A](#hp2-11-a) |
| **`HP2-I02 / P1`** | Post-deploy stale `index.html` / MIME-type errors on Cloudflare Pages (`app.dataspeak.live`) | `public/` lacks `_headers` (`no-cache` on `/index.html`, `immutable` on `/assets/*`) and `_redirects` (`/assets/* 404` before SPA `/* /index.html 200`), allowing stale HTML or `200 text/html` responses for missing `.js` chunks. | [HP2-1.1-B](#hp2-11-b) |
| **`HP2-I03 / P0`** | *"No payment integration"* & *"Subscription module requires implementation"* | `billing_service.py` enters stub `"test"` mode when `STRIPE_SECRET_KEY` is empty; `create_checkout_session()` immediately returns `success_url` with no payment UI, no webhook, no `Subscription` tier update, and no `Invoice`/`Payment` record. | [HP2-2.1-A](#hp2-21-a), [HP2-2.1-B](#hp2-21-b) |
| **`HP2-I04 / P1`** | *"Subscription module requires implementation"* | `BillingPage.tsx` lacks self-serve plan downgrade/cancel/resume flows, printable invoice receipts, clear `Stripe Test` vs `Sandbox` mode status, and visible plan-limit enforcement prompts across gated modules. | [HP2-2.2-A](#hp2-22-a) |
| **`HP2-I05 / P0`** | *"Tenant features such as CSV upload and analysis not working properly"* | `CsvAnalyticsPage.tsx` blocks on synchronous `GET /api/file-insights/ml-analysis/{id}` (~2–3 min for 3 sequential LLM calls + AutoML), hitting 60–100s Cloudflare/Caddy `502`/`504` timeouts while ignoring `stream_ml_analysis` SSE. | [HP2-3.1-A](#hp2-31-a) |
| **`HP2-I06 / P1`** | *"CSV upload and analysis not working properly"* | Drag-and-drop disables when a dataset is open (`!showingLanding`), no compact upload bar stays visible, and `files.py` calls bare `pd.read_csv(tmp_path)` without encoding (`utf-8-sig`/`cp1252`/`latin-1`) or delimiter auto-detection. | [HP2-3.1-B](#hp2-31-b) |
| **`HP2-I07 / P1`** | *"CSV upload and analysis not working properly"* | AutoML auto-guesses target columns with no user target/problem-type picker, and orphaned `Dataset` DB rows whose storage files are missing remain listed until failing with a `404` screen in `_materialize_dataset_or_404()`. | [HP2-3.2-A](#hp2-32-a) |
| **`HP2-I08 / P1`** | *"Poor Example"* | Default showcase datasets include tautological/leaky formulas (e.g., sample COVID file reaching $R^2 = 0.998$ via `stay_length × daily_cost ≈ total_cost`, triggering a leakage warning banner) instead of realistic, decision-driven business examples. | [HP2-0.1-B](#hp2-01-b), [HP2-3.2-A](#hp2-32-a) |
| **`HP2-I09 / P1`** | *"UI design quality is poor"* | `navigation.ts` exposes 22 flat sidebar items with overlapping names; pages mix Tailwind v4, MUI v7, and Radix controls with inconsistent headers (`.csv-hero` vs `.premium-page-header`) and abrupt dark-to-light transitions. | [HP2-4.1-A](#hp2-41-a), [HP2-4.1-B](#hp2-41-b) |
| **`HP2-I10 / P1`** | *"System walkthrough is required"* | No in-app onboarding checklist or interactive step-by-step walkthrough guides evaluators or new tenants from Subscription → Data/CSV/Docs → Insights & Grounded Chat → Widget/Voice deployment. | [HP2-4.2-A](#hp2-42-a) |
| **`HP2-I11 / P1`** | *"Roles are added which are not represented in UC diagram"* | UI and `backend/auth.py` expose 2 platform roles + 5+ tenant roles that are absent from the project's UML Use Case diagram and SRS actor hierarchy. | [HP2-5.1-B](#hp2-51-b) |
| **`HP2-I12 / P2`** | Role vocabulary drift across backend and frontend | `auth.py`, `schemas.py`, `seed_admin.py`, and `permissions.ts` mix `owner`, `Admin`, `Tenant Admin`, `Business Owner`, `business_analyst`, `Analyst`, and `Member` inconsistently. | [HP2-5.1-A](#hp2-51-a) |

---

<a id="decisions"></a>
## 4. Architecture and compatibility decisions

These are the target engineering decisions for `HP2-0` – `HP2-5`:

| Area | Target decision | Why |
| :--- | :--- | :--- |
| **Lazy Route Resilience** | Wrap every lazy import in `src/app/routes.ts` with `lazyWithRetry()` (3 jittered retries) + global `vite:preloadError` listener with `sessionStorage`-guarded single reload, plus hover/idle route prefetching. | Eliminates transient chunk-fetch failures and post-deploy hash-skew errors without requiring manual page refreshes. |
| **Cloudflare Pages Edge Cache** | Ship `public/_headers` (`Cache-Control: no-cache, no-store, must-revalidate` on `/` and `/index.html`; `immutable` 1-year cache on `/assets/*`) and `public/_redirects` (`/assets/* 404` before `/* /index.html 200`). | Prevents browsers from holding stale `index.html` after releases and stops missing `.js` chunks from returning `200 text/html`. |
| **Dual-Mode Real Payment Gateway** | Support **Stripe Checkout (`BILLING_MODE=stripe`)** with synchronous return-URL verification (`POST /api/billing/checkout-session/confirm`) + webhooks, AND a built-in **Interactive Sandbox Checkout (`/checkout/sandbox/:sessionId`)** when `STRIPE_SECRET_KEY` is unset—executing the exact same `Subscription`, `Invoice`, `Payment`, and `UsageLedger` activation pipeline. | Eliminates the fake no-op redirect loop forever; evaluators see a real card-entry checkout flow, real plan upgrade, and real invoice receipts both with Stripe Test keys and in offline/local environments. |
| **Two-Phase CSV Analytics** | Split CSV open into **Phase A (`quick-stats`, pure pandas, `< 2s`)** + **Phase B (`stream-ml` SSE)** with parallelized/batched LLM calls (`< 25s` P95) and user-selected `target_column` / `problem_type`. | Eliminates 3-minute blocking HTTP requests and 502/504 timeouts while giving users immediate EDA charts and control over ML predictions. |
| **Resilient Tabular Ingestion** | Auto-detect encoding (`utf-8-sig`, `utf-8`, `cp1252`, `latin-1`) and delimiter (`,`, `;`, `\t`, `|`); validate storage existence on dataset listing; keep a compact upload dropzone/button available even when viewing a dataset. | Prevents `400` parse failures on standard Excel-exported CSVs and eliminates dead `404` dataset cards. |
| **Progressive Nav & `PageShell`** | Preserve all 23 routes (respecting learning `l-a62d382f`) while adding a **Focused View (8 Core Modules)** vs **Full Enterprise View (22 Modules)** sidebar toggle, contextual sub-tabs for sibling pages, and a unified `PageShell` / `PageHeader` design token layer (removing ad-hoc MUI/Tailwind form drift). | Solves *"UI design quality is poor"* for first-time evaluators without deleting any enterprise feature. |
| **Guided System Walkthrough** | Add a 5-step interactive `WalkthroughTour` + `OnboardingChecklist` launcher in the header & overview connecting `Plan → Data/CSV → Insights → Grounded Chat → Widget/Voice`, paired with 3 non-leaky business showcase datasets. | Directly satisfies *"System walkthrough is required"* and replaces *"Poor Example"* with a clear, realistic end-to-end story. |
| **Canonical RBAC & UML UC Matrix** | Standardize on **2 Platform Actors** (`Platform Superadmin`, `Platform Support`) and **5 Tenant Actors** (`Tenant Admin`, `Developer`, `Business Owner`, `Analyst`, `Viewer`) with backward-compatible aliases (`owner`, `member`, `business_analyst`) and a formal UML Use Case specification (`USE_CASE_DIAGRAM_AND_RBAC_MATRIX.md`). | Guarantees 100% traceability between the live UI, `backend/auth.py`, and the FYP report's Use Case diagram. |

---

<a id="coordination"></a>
## 5. How developers and agents work together

### 5.1 Sources of truth

1. Read [AGENTS.md](../AGENTS.md), [CHANGELOG.md](../CHANGELOG.md), [todo.md](../todo.md), and relevant `.trail/learnings/` entries before editing.
2. Run `trail.cmd ask "<task>" --source` before raw grepping or full-file reads, and run `trail.cmd check` before committing.
3. **Intentional learning update:** When implementing `HP2-4.1-B` (progressive sidebar disclosure), note in the commit message and save a `trail note --replaces` learning explaining that `HP2-4.1-B` extends Waliurehman's `l-a62d382f` by keeping all 22 routes accessible while adding a Focused/Full view toggle to address the FYP jury UI critique.
4. Creating this pathway file does not mark any task complete; implementation tasks are dispatched only after mapping a phase into `todo.md`.

### 5.2 Ownership and safe parallel work

| Role | Main ownership | Shared-file rule |
| :--- | :--- | :--- |
| **Release integrator** | Dependency order, `todo.md`, `CHANGELOG.md`, release gates | Serializes edits to `backend/models.py`, `backend/schemas.py`, `src/app/routes.ts`, and `navigation.ts` |
| **Frontend reliability & UX owner** | `lazyWithRetry.ts`, `public/_headers`, `public/_redirects`, `PageShell`, `WalkthroughTour` | Coordinates route/nav changes with `DashboardLayout.tsx` |
| **Billing & subscription owner** | `billing_service.py`, `routers/billing.py`, `BillingPage.tsx`, `SandboxCheckoutPage.tsx` | Coordinates plan entitlement checks with `usage_ledger_service.py` |
| **CSV & AutoML owner** | `routers/files.py`, `routers/file_insights.py`, `automl_service.py`, `CsvAnalyticsPage.tsx` | Preserves `csvAnalytics.ts` CVD-safe palettes and L1/L2 cache keys |
| **Security & RBAC/Docs owner** | `backend/auth.py`, `permissions.ts`, `USE_CASE_DIAGRAM_AND_RBAC_MATRIX.md` | Coordinates role label parity across `SettingsPage.tsx`, `EnterpriseIdentityPage.tsx`, and `PlatformTeamPage.tsx` |
| **QA / E2E reviewer** | Regression probes (`HP2-0`), Playwright/Vitest/Pytest walkthrough gates | Reviews failure modes and negative cases in parallel |

---

<a id="phase-hp2-0"></a>
## 6. `HP2-R1` / Phase `HP2-0` — Baseline reproduction, domain-accurate showcase fixtures, and migration control

**Outcome:** Reproducible automated tests for all 12 findings, non-leaky business showcase datasets, and an additive migration foundation (`031+`) ready for `HP2-1`–`HP2-5`.

### Milestone `HP2-0.1` — Defect reproduction & clean showcase fixtures

<a id="hp2-01-a"></a>
#### Sprint `HP2-0.1-A` — Reproduce all `HP2-I01`–`HP2-I12` findings as regression probes

**Owner:** QA / Backend & Frontend reviewers.  
**Dependencies:** None.  
**Issues:** `HP2-I01` through `HP2-I12`.  
**Targets:** `tests/`, `src/app/__tests__/`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-0.1-A-T01` | Add Vitest probe simulating a failing dynamic `import()` chunk load on `/dashboard/insights` and asserting `RouteErrorBoundary` currently renders without retry | Reproducible `HP2-I01` frontend test |
| `HP2-0.1-A-T02` | Add Pytest probe for stub-mode `POST /api/billing/checkout-session` verifying current no-op behavior (`plan_tier` stays `free`, zero `Invoice`/`Payment` rows) | Reproducible `HP2-I03` billing test |
| `HP2-0.1-A-T03` | Add Pytest probes for `cp1252` / semicolon CSV uploads and missing backing dataset files (`404` on listing-to-analysis) | Reproducible `HP2-I06` / `HP2-I07` tests |
| `HP2-0.1-A-T04` | Add cross-stack parity test comparing role constants in `backend/auth.py`, `backend/schemas.py`, and `src/app/utils/permissions.ts` | Reproducible `HP2-I12` role-drift check |

**Acceptance:** Every probe executes offline in `< 5s` and cleanly demonstrates the baseline defect before fixes are applied.

<a id="hp2-01-b"></a>
#### Sprint `HP2-0.1-B` — Non-leaky business showcase datasets & additive migration `031`

**Owner:** Data / Backend owner.  
**Dependencies:** `HP2-0.1-A`.  
**Issues:** `HP2-I08`, schema prep for `HP2-2` & `HP2-4`.  
**Targets:** `backend/scripts/ce_demo_data/`, `backend/models.py`, `backend/migrations/versions/`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-0.1-B-T01` | Replace tautological/leaky sample CSVs (e.g., `stay_length * daily_cost` $R^2=0.998$) with 3 realistic, non-leaky business CSVs (Retail Subscription Churn, Clinic Appointment No-Shows, SaaS Expansion Pipeline) achieving realistic `0.76–0.88` AUC/$R^2$ | 3 curated showcase CSV fixtures + data dictionary |
| `HP2-0.1-B-T02` | Author additive Alembic migration `031_billing_sandbox_and_walkthrough` adding `Subscription.checkout_mode`, `Invoice.receipt_number`, and `User.walkthrough_completed_at` (all nullable/defaulted) | `031` migration passing `upgrade` and `downgrade` |

**Acceptance:** Showcase CSVs trigger zero leakage warnings (`score < 0.99`) and migration `031` passes `schema_preflight.py` on both SQLite and PostgreSQL.

---

<a id="phase-hp2-1"></a>
## 7. `HP2-R1` / Phase `HP2-1` — Production SPA navigation, chunk-load resilience, and edge caching

**Outcome:** Navigating to any `/dashboard/*` or `/platform/*` route in production (`app.dataspeak.live`) never flashes *"This page failed to load"* on transient chunk errors or deploy hash rotations.

### Milestone `HP2-1.1` — Lazy chunk retry, `preloadError` recovery & Cloudflare Pages cache rules

<a id="hp2-11-a"></a>
#### Sprint `HP2-1.1-A` — Resilient lazy route loader & `RouteErrorBoundary` recovery

**Owner:** Frontend owner.  
**Dependencies:** `HP2-0.1-A-T01`.  
**Issues:** `HP2-I01`.  
**Targets:** `src/app/utils/lazyWithRetry.ts`, `src/app/routes.ts`, `src/main.tsx`, `src/app/pages/NotFoundPage.tsx`, `src/app/components/DashboardLayout.tsx`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-1.1-A-T01` | Implement `lazyWithRetry(importer, { retries: 3, baseDelayMs: 350 })` that retries transient dynamic `import()` failures with exponential backoff + jitter | `src/app/utils/lazyWithRetry.ts` |
| `HP2-1.1-A-T02` | Add a global `window.addEventListener("vite:preloadError", ...)` handler in `src/main.tsx` and chunk-error fallback inside `lazyWithRetry` that triggers a `sessionStorage`-guarded single hard reload (`window.location.reload()`) when a post-deploy chunk hash is gone | Infinite-reload-safe stale-deploy recovery |
| `HP2-1.1-A-T03` | Wrap all 29 lazy route definitions in `src/app/routes.ts` with `lazyWithRetry` and add idle/hover route preloading for top sidebar links in `DashboardLayout.tsx` | Zero bare `import()` calls in `routes.ts` |
| `HP2-1.1-A-T04` | Upgrade `RouteErrorBoundary` in `NotFoundPage.tsx` to detect chunk/network errors and provide a prominent **"Reload latest version"** action button alongside navigation home | Recoverable error UI with unit tests |

**Acceptance:** Simulated 2-failure dynamic import succeeds transparently on attempt 3 without showing `RouteErrorBoundary`; persistent chunk-404 performs at most 1 automatic reload per session key before displaying the recoverable UI.

<a id="hp2-11-b"></a>
#### Sprint `HP2-1.1-B` — Cloudflare Pages `_headers`, `_redirects`, and CD smoke check

**Owner:** Platform / DevOps owner.  
**Dependencies:** `HP2-1.1-A`.  
**Issues:** `HP2-I02`.  
**Targets:** `public/_headers`, `public/_redirects`, `.github/workflows/ci-cd.yml`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-1.1-B-T01` | Create `public/_headers` setting `Cache-Control: no-cache, no-store, must-revalidate` on `/` and `/index.html`, and `Cache-Control: public, max-age=31536000, immutable` on `/assets/*` | Verified `dist/_headers` in Vite build |
| `HP2-1.1-B-T02` | Create `public/_redirects` with `/assets/* /404.html 404` (explicit asset miss handling) before `/* /index.html 200` so missing JS chunks never return `200 text/html` | Verified `dist/_redirects` in Vite build |
| `HP2-1.1-B-T03` | Add post-deploy curl check in `.github/workflows/ci-cd.yml` (`deploy-frontend`) verifying `/index.html` `Cache-Control` and `/dashboard/insights` HTTP `200` | Automated Cloudflare Pages smoke gate |

**Acceptance:** `npm run build` copies `_headers` and `_redirects` into `dist/`; missing `/assets/nonexistent.js` returns `404` instead of `index.html`.

---

<a id="phase-hp2-2"></a>
## 8. `HP2-R1` / Phase `HP2-2` — End-to-end payment gateway integration and subscription lifecycle

**Outcome:** Evaluators and customers experience a complete, working payment & subscription lifecycle—both when Stripe Test/Live keys (`sk_test_...`) are configured and when running in built-in Interactive Sandbox Checkout mode.

### Milestone `HP2-2.1` — Real Stripe Checkout convergence + Interactive Sandbox Checkout Gateway

<a id="hp2-21-a"></a>
#### Sprint `HP2-2.1-A` — Stripe Hosted Checkout + synchronous return confirmation

**Owner:** Billing & Backend owner.  
**Dependencies:** `HP2-0.1-B-T02`.  
**Issues:** `HP2-I03`.  
**Targets:** `backend/services/billing_service.py`, `backend/routers/billing.py`, `backend/schemas.py`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-2.1-A-T01` | Extract shared `activate_subscription_checkout(...)` helper that atomically updates `Subscription` (`plan_tier`, `status="active"`, `current_period_start/end`), creates `Invoice` (with `receipt_number`), creates `Payment` (`status="succeeded"`), updates `Tenant.plan`, and writes `AuditLog` | Idempotent subscription + invoice activation helper |
| `HP2-2.1-A-T02` | Add `POST /api/billing/checkout-session/confirm` for `BILLING_MODE=stripe`: retrieves the Stripe Checkout Session via `STRIPE_SECRET_KEY`, verifies `payment_status == "paid"` and `client_reference_id == tenant_id`, and runs `activate_subscription_checkout(...)` idempotently alongside webhooks | Immediate plan upgrade on return from `checkout.stripe.com` even if webhook is delayed |
| `HP2-2.1-A-T03` | Add `POST /api/billing/subscription/cancel` and `POST /api/billing/subscription/resume` supporting `cancel_at_period_end` in both Stripe and Sandbox modes | Full subscription lifecycle endpoints |

**Acceptance:** Completing a Stripe Test Checkout session (`sk_test_...`) activates the `Pro` or `Enterprise` plan, creates a paid `Invoice` + `Payment`, and updates `get_effective_entitlements()` immediately.

<a id="hp2-21-b"></a>
#### Sprint `HP2-2.1-B` — Interactive Sandbox Checkout Gateway (when `STRIPE_SECRET_KEY` is unset)

**Owner:** Billing & Frontend owners.  
**Dependencies:** `HP2-2.1-A-T01`.  
**Issues:** `HP2-I03`.  
**Targets:** `backend/services/billing_service.py`, `backend/routers/billing.py`, `src/app/pages/checkout/SandboxCheckoutPage.tsx`, `src/app/routes.ts`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-2.1-B-T01` | Update `create_checkout_session()` in sandbox mode to persist a pending `CheckoutSession` state (in-memory/DB/signed token) and return `checkout_url = "${FRONTEND_URL}/checkout/sandbox/${session_id}?plan_tier=${plan_tier}"` instead of looping straight back to `success_url` | Real gateway redirect in sandbox mode |
| `HP2-2.1-B-T02` | Implement `POST /api/billing/sandbox/complete` validating the signed sandbox `session_id`, tenant ownership, and card test scenario (`4242...` → success via `activate_subscription_checkout`; `4000...` → declined `Payment` record + `402` error) | End-to-end sandbox payment processor |
| `HP2-2.1-B-T03` | Build `SandboxCheckoutPage.tsx` (`/checkout/sandbox/:sessionId`) with hosted-style split layout (Order Summary + Card Form with 1-click test card presets: *Visa 4242 Success* / *Card 4000 Declined* + Cancel button) | Complete interactive payment gateway UI |

**Acceptance:** Clicking "Upgrade to Pro" without `STRIPE_SECRET_KEY` opens the Interactive Sandbox Checkout page; submitting test card `4242` creates a paid `Invoice` + `Payment`, upgrades the tenant to `Pro`, and redirects to `/dashboard/billing?checkout=success`.

### Milestone `HP2-2.2` — Subscription Management UI, Receipts & Entitlement Visibility

<a id="hp2-22-a"></a>
#### Sprint `HP2-2.2-A` — `BillingPage.tsx` overhaul, printable invoices, and entitlement gates

**Owner:** Frontend owner.  
**Dependencies:** `HP2-2.1-A`, `HP2-2.1-B`.  
**Issues:** `HP2-I04`.  
**Targets:** `src/app/pages/dashboard/BillingPage.tsx`, `backend/routers/billing.py`, `src/app/components/PlanLimitBanner.tsx`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-2.2-A-T01` | Wire `?checkout=success&session_id=...` return handler on `BillingPage.tsx` to call `POST /api/billing/checkout-session/confirm` automatically and refresh plan + invoice tables | Zero manual "Reconcile" click needed |
| `HP2-2.2-A-T02` | Add Plan Switcher actions (Upgrade, Downgrade to Free, Cancel at Period End, Resume), Billing Mode indicator (`Stripe Live` / `Stripe Test` / `Interactive Sandbox`), and Printable Invoice Receipt modal (`GET /api/billing/invoices/{id}/receipt`) | Complete self-serve subscription UI |
| `HP2-2.2-A-T03` | Add reusable `PlanLimitBanner` showing current plan quota usage and 1-click "Upgrade Plan" CTA on `DatabasesPage`, `UploadDocumentsPage`, and `VoiceSupportPage` when near/at limit | Visible plan-gated entitlements |

**Acceptance:** Evaluator can upgrade `Free → Pro`, view the generated `\$49.00` invoice receipt, downgrade/cancel, and see updated quota limits across the workspace.

---

<a id="phase-hp2-3"></a>
## 9. `HP2-R2` / Phase `HP2-3` — Instant & streaming CSV analytics, target selection, and resilient ingestion

**Outcome:** Uploading any real-world CSV/Excel file succeeds reliably, renders instant EDA profiles in `< 2s`, streams AutoML progress via SSE in `< 25s` without proxy timeouts, and lets users pick their own prediction target.

### Milestone `HP2-3.1` — Streaming two-phase pipeline & resilient tabular upload

<a id="hp2-31-a"></a>
#### Sprint `HP2-3.1-A` — `< 2s` quick-stats + wired SSE AutoML streaming + pipeline speedup

**Owner:** CSV & AutoML owner.  
**Dependencies:** `HP2-0.1-A-T03`.  
**Issues:** `HP2-I05`.  
**Targets:** `src/app/pages/dashboard/CsvAnalyticsPage.tsx`, `backend/routers/file_insights.py`, `backend/services/automl_service.py`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-3.1-A-T01` | Refactor `handleSelectDataset` in `CsvAnalyticsPage.tsx` to load `/api/file-insights/quick-stats/{id}` + `/api/files/{id}/data` immediately (`< 2s`), rendering KPI summary, column types, and data preview while AutoML runs | Instant dataset landing without 3-minute blank spinner |
| `HP2-3.1-A-T02` | Wire `CsvAnalyticsPage.tsx` to consume `/api/file-insights/stream-ml/{id}` SSE events (emitting real stage progress: `profiling` → `strategy` → `charts` → `automl` → `insights` → `complete`) instead of blocking on `GET /ml-analysis/{id}` | Live stage progress bar; zero 502/504 timeouts |
| `HP2-3.1-A-T03` | Consolidate redundant sequential LLM calls in `automl_service.py` (`ai_domain_strategy` + `ai_chart_planner` + `ai_generate_insights`) into parallel/single-pass structured calls with strict `15s` per-call timeout and deterministic fallback | Cold AutoML + insights runtime `< 25s` P95 |

**Acceptance:** Newly uploaded 5,000-row CSV renders quick-stats in `< 2s` and completes streamed AutoML + charts in `< 25s` with zero HTTP timeout errors.

<a id="hp2-31-b"></a>
#### Sprint `HP2-3.1-B` — Resilient CSV parser, persistent dropzone, and storage reconciliation

**Owner:** CSV & Backend/Frontend owners.  
**Dependencies:** `HP2-0.1-A-T03`.  
**Issues:** `HP2-I06`, `HP2-I07`.  
**Targets:** `backend/routers/files.py`, `src/app/pages/dashboard/CsvAnalyticsPage.tsx`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-3.1-B-T01` | Upgrade `upload_dataset()` in `backend/routers/files.py` with encoding fallback chain (`utf-8-sig`, `utf-8`, `cp1252`, `latin-1`), `csv.Sniffer` delimiter detection (`,`, `;`, `\t`, `|`), and actionable `400` error details | Resilient CSV/Excel ingestion |
| `HP2-3.1-B-T02` | Filter/flag missing storage objects in `GET /api/files/datasets` (`storage_available: bool`) and auto-hide or offer 1-click cleanup for orphaned records so users never click into a dead `404` screen | Zero unexpected `404` dataset errors |
| `HP2-3.1-B-T03` | Keep a compact **"Upload CSV / Excel"** dropzone & button accessible in the `CsvAnalyticsPage` header even when a dataset is already open (removing the `!showingLanding` drag-drop block) | Frictionless multi-file uploads |

**Acceptance:** Uploading semicolon-delimited `cp1252` CSVs succeeds; orphaned DB rows never cause unhandled `404` analysis screens.

### Milestone `HP2-3.2` — User-controlled target selection & inline CSV Q&A

<a id="hp2-32-a"></a>
#### Sprint `HP2-3.2-A` — Target column & task-type picker + leakage guard + inline CSV chat

**Owner:** CSV & AutoML owner.  
**Dependencies:** `HP2-3.1-A`, `HP2-0.1-B-T01`.  
**Issues:** `HP2-I07`, `HP2-I08`.  
**Targets:** `backend/services/automl_service.py`, `backend/routers/file_insights.py`, `src/app/pages/dashboard/CsvAnalyticsPage.tsx`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-3.2-A-T01` | Add optional `target_column` and `problem_type` (`auto` / `regression` / `classification`) parameters to `detect_problem_type()`, `run_full_pipeline()`, and `/api/file-insights/stream-ml/{file_id}` | User-steerable AutoML training |
| `HP2-3.2-A-T02` | Add automated target-leakage pre-check (flagging deterministic/derived columns with `> 0.98` correlation to target and excluding ID/timestamp columns) + UI Target Selector dropdown with **"Re-train Model"** button | Accurate, non-leaky ML results |
| `HP2-3.2-A-T03` | Wire an inline **"Ask this CSV"** question bar on `CsvAnalyticsPage.tsx` calling `POST /api/file-insights/chat/{file_id}` | Interactive natural-language CSV Q&A |

**Acceptance:** Selecting a different target column re-trains AutoML via SSE and updates feature importance and metrics cleanly; showcase datasets produce realistic `0.76–0.88` scores without leakage warnings.

---

<a id="phase-hp2-4"></a>
## 10. `HP2-R2` / Phase `HP2-4` — Cohesive UI design system, progressive navigation, and guided system walkthrough

**Outcome:** The application presents a unified, modern SaaS aesthetic across every screen, reduces sidebar overwhelm via progressive disclosure, and guides any evaluator or new user through the entire platform in 5 clear steps.

### Milestone `HP2-4.1` — Unified `PageShell` design system & progressive sidebar navigation

<a id="hp2-41-a"></a>
#### Sprint `HP2-4.1-A` — Standardized `PageShell`, `PageHeader`, and unified component tokens

**Owner:** Frontend owner.  
**Dependencies:** `HP2-1.1-A`.  
**Issues:** `HP2-I09`.  
**Targets:** `src/app/components/shell/PageShell.tsx`, `src/styles/theme.css`, dashboard pages (`CsvAnalyticsPage.tsx`, `DatabasesPage.tsx`, `BillingPage.tsx`, `DashboardOverview.tsx`, etc.).

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-4.1-A-T01` | Create standardized `PageShell` and `PageHeader` components (consistent title, subtitle, breadcrumb slot, primary action slot, spacing scale, and card surface tokens) and adopt them across all 23 dashboard pages (replacing ad-hoc `.csv-hero` / `.premium-page-header` mismatches) | Visual consistency across every dashboard route |
| `HP2-4.1-A-T02` | Audit and replace inconsistent MUI v7 / mixed form inputs and tables on dashboard pages with the unified Radix + Tailwind v4 component primitives in `src/app/components/ui/` | Single cohesive component look-and-feel |
| `HP2-4.1-A-T03` | Smooth the Auth → Dashboard theme transition so user theme preference (`light` / `dark`) applies consistently with clean contrast tokens | Zero jarring visual style shifts |

**Acceptance:** Visual audit across Overview, Databases, Insights, CSV Analytics, Chat, Chatbot Widget, Voice Support, and Billing confirms uniform headers, typography, card radii, and button hierarchy.

<a id="hp2-41-b"></a>
#### Sprint `HP2-4.1-B` — Progressive sidebar disclosure & contextual sub-navigation

**Owner:** Frontend owner.  
**Dependencies:** `HP2-4.1-A`.  
**Issues:** `HP2-I09`.  
**Targets:** `src/app/components/shell/navigation.ts`, `src/app/components/DashboardLayout.tsx`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-4.1-B-T01` | Add collapsible sidebar groups and a **"Focused (Core 8)" / "All Features (22)"** workspace mode switch (persisted in `localStorage`, defaulting to Focused for new/demo sessions while keeping `Cmd+K` and all 23 routes 100% accessible) | Clean, uncluttered default sidebar |
| `HP2-4.1-B-T02` | Add contextual top pill sub-navigation inside closely related sibling pages (*Analytics Hub*: DB Insights · CSV Analytics · AI Insights · Saved Analyses; *Data Governance*: Databases · Glossary · Governed Joins · Monitoring) | Clear mental model without losing any URL |

**Acceptance:** Default sidebar shows 8 core workflow items without scrolling; toggling "All Features" reveals all 22 items, and every existing route still resolves directly.

### Milestone `HP2-4.2` — Interactive Guided System Walkthrough

<a id="hp2-42-a"></a>
#### Sprint `HP2-4.2-A` — 5-Step Guided Walkthrough Tour & Onboarding Checklist

**Owner:** Frontend + Backend owners.  
**Dependencies:** `HP2-2.2-A`, `HP2-3.2-A`, `HP2-4.1-B`.  
**Issues:** `HP2-I10`.  
**Targets:** `src/app/components/walkthrough/WalkthroughTour.tsx`, `src/app/components/walkthrough/OnboardingChecklist.tsx`, `src/app/pages/dashboard/DashboardOverview.tsx`, `backend/routers/users.py`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-4.2-A-T01` | Build `WalkthroughTour` (spotlight + step popover + *"Next / Skip / Replay"* controls) covering the 5-step end-to-end SaaS lifecycle: **1. Plan & Quotas** (`/dashboard/billing`) → **2. Connect DB or Upload CSV/PDF** (`/dashboard/databases`, `/dashboard/csv-analytics`) → **3. Explore Insights V2** (`/dashboard/insights`) → **4. Grounded AI Chat & Evidence** (`/dashboard/chat`, `/dashboard/evidence`) → **5. Deploy Widget & Voice** (`/dashboard/chatbot`, `/dashboard/voice-support`) | Interactive in-app system walkthrough |
| `HP2-4.2-A-T02` | Add an `OnboardingChecklist` card on `DashboardOverview.tsx` (auto-tracking real completion: has active plan, has DB/CSV/Doc, has run query, has widget key) plus a **"Start System Walkthrough"** button in the top header | Persistent, replayable walkthrough entry point |
| `HP2-4.2-A-T03` | Persist `walkthrough_completed_at` via `PATCH /api/users/me/walkthrough` (from migration `031`) with `localStorage` fallback | Cross-session walkthrough state |

**Acceptance:** Clicking **"Start System Walkthrough"** guides a presenter or new user cleanly through all 5 stages with live interactive actions on each page.

---

<a id="phase-hp2-5"></a>
## 11. `HP2-R3` / Phase `HP2-5` — Canonical RBAC vocabulary, UML Use Case alignment, and final defense sign-off

**Outcome:** Every role exposed in the UI and API matches the project's UML Use Case Diagram 1-for-1, and an automated E2E suite verifies the full re-defense flow.

### Milestone `HP2-5.1` — RBAC standardization, UML Use Case diagram & E2E sign-off

<a id="hp2-51-a"></a>
#### Sprint `HP2-5.1-A` — Canonical role vocabulary across backend, seeding, and UI

**Owner:** Security & Frontend owners.  
**Dependencies:** `HP2-0.1-A-T04`.  
**Issues:** `HP2-I12`.  
**Targets:** `backend/auth.py`, `backend/schemas.py`, `backend/scripts/seed_admin.py`, `src/app/utils/permissions.ts`, `SettingsPage.tsx`, `EnterpriseIdentityPage.tsx`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-5.1-A-T01` | Standardize canonical display/assignable roles to **2 Platform Actors** (`Platform Superadmin`, `Platform Support`) and **5 Tenant Actors** (`Tenant Admin`, `Developer`, `Business Owner`, `Analyst`, `Viewer`) | Single canonical role enum |
| `HP2-5.1-A-T02` | Map legacy aliases (`owner` → `Tenant Admin`, `member` / `business_analyst` → `Analyst`) cleanly in `auth.py` and `permissions.ts` `formatRoleName()` without breaking existing DB rows | Backward-compatible normalization |
| `HP2-5.1-A-T03` | Add role capability summary tooltips in `SettingsPage.tsx`, `EnterpriseIdentityPage.tsx`, and `PlatformTeamPage.tsx` | Clear UI explanation of each role's permissions |

**Acceptance:** `HP2-0.1-A-T04` parity test passes with zero stray or undocumented role labels in the UI.

<a id="hp2-51-b"></a>
#### Sprint `HP2-5.1-B` — Formal UML Use Case Diagram & SRS Role Traceability Matrix

**Owner:** Security / Architecture owner.  
**Dependencies:** `HP2-5.1-A`.  
**Issues:** `HP2-I11`.  
**Targets:** `docs/architecture/USE_CASE_DIAGRAM_AND_RBAC_MATRIX.md`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-5.1-B-T01` | Author `docs/architecture/USE_CASE_DIAGRAM_AND_RBAC_MATRIX.md` with a formal UML actor generalization hierarchy (`Viewer` ◁ `Analyst` ◁ `Business Owner` / `Developer` ◁ `Tenant Admin`; `Platform Support` ◁ `Platform Superadmin`; external actors: `Widget Visitor`, `Voice Caller`, `Stripe / OIDC / Shopify / Twilio`) | Complete actor model matching UI & code |
| `HP2-5.1-B-T02` | Include full PlantUML / Mermaid Use Case specifications covering all 7 subsystems and a 1-to-1 **Use Case → Actor → Backend Router → Frontend Route** traceability table | Presentation-ready diagram + SRS table |

**Acceptance:** Every role in `backend/auth.py` and `permissions.ts` appears explicitly in the Use Case diagram and traceability matrix.

<a id="hp2-51-c"></a>
#### Sprint `HP2-5.1-C` — End-to-End Re-Defense Rehearsal Gate

**Owner:** QA / Release integrator.  
**Dependencies:** `HP2-1`–`HP2-5.1-B`.  
**Issues:** All `HP2-I01`–`HP2-I12`.  
**Targets:** `tests/test_hp2_e2e_walkthrough.py`, `src/app/__tests__/hp2_routes_and_walkthrough.test.tsx`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `HP2-5.1-C-T01` | Run automated E2E walkthrough test: `Sandbox Checkout Pro Upgrade → Upload Non-Leaky CSV → Quick-Stats (<2s) + SSE AutoML Target Selection → Walkthrough Tour → Role Check` | Automated `HP2-R3` sign-off suite |
| `HP2-5.1-C-T02` | Run full CI gates (`pytest`, `npm run typecheck`, `npm test`, `npm run build`, `npm run build:widget`, `trail.cmd check`) and record sign-off evidence | Release readiness report |

**Acceptance:** All `HP2` regression tests and existing `NR`/`CE`/`FE` suites pass with zero regressions.

---

<a id="interfaces"></a>
## 12. Public interfaces and additive migration register (`031+`)

| Interface / Artifact | Change | Purpose |
| :--- | :--- | :--- |
| `POST /api/billing/checkout-session/confirm` | New endpoint | Verifies Stripe Checkout session on return URL and activates subscription idempotently |
| `POST /api/billing/sandbox/complete` | New endpoint | Processes Interactive Sandbox Checkout card submission (`4242` / `4000`) through the real subscription/invoice pipeline |
| `POST /api/billing/subscription/cancel` & `/resume` | New endpoints | Self-serve `cancel_at_period_end` toggle |
| `GET /api/billing/invoices/{id}/receipt` | New endpoint | Returns structured receipt payload for printable invoice modal |
| `GET /api/file-insights/stream-ml/{file_id}` | Extended query params | Accepts `target_column` and `problem_type` for user-steered AutoML SSE |
| `PATCH /api/users/me/walkthrough` | New endpoint | Persists `walkthrough_completed_at` for guided onboarding |
| `public/_headers` & `public/_redirects` | New static files | Cloudflare Pages cache control (`no-cache` HTML, `immutable` assets, asset-404 safety) |
| `031_billing_sandbox_and_walkthrough.py` | Additive Alembic migration | Adds nullable `Subscription.checkout_mode`, `Invoice.receipt_number`, `User.walkthrough_completed_at` |

---

<a id="verification"></a>
## 13. Verification, quantitative release gates, rollout, and rollback

### 13.1 Quantitative acceptance matrix

| Gate | Target metric | Verification method |
| :--- | :--- | :--- |
| **Route resilience (`HP2-1`)** | `0` unhandled `RouteErrorBoundary` screens on transient 2-attempt chunk failure; `0` `200 text/html` responses on `/assets/missing.js` | Vitest `lazyWithRetry` suite + Cloudflare curl check |
| **Payment & subscription (`HP2-2`)** | `100%` plan transition (`Free → Pro → Canceled`), `Invoice` + `Payment` creation in both `stripe` (test) and `sandbox` modes | Pytest `test_billing_service.py` + `BillingPage` Vitest |
| **CSV analytics (`HP2-3`)** | Quick-stats `< 2s`; streamed AutoML `< 25s` P95; `100%` parse success on `cp1252` & `;`-delimited CSVs; showcase $R^2$/AUC `< 0.99` (non-leaky) | Pytest `test_file_insights` + `CsvAnalyticsPage` Vitest |
| **UI & walkthrough (`HP2-4`)** | Default Focused sidebar shows `8` core items; `5/5` walkthrough steps navigable end-to-end without console errors | Vitest render tests + Playwright E2E |
| **RBAC ↔ UC parity (`HP2-5`)** | `100%` match between `auth.py`, `permissions.ts`, and `USE_CASE_DIAGRAM_AND_RBAC_MATRIX.md` | Cross-stack parity test + manual diagram review |

### 13.2 Verification commands

```powershell
# Frontend typecheck, unit tests, production build & widget bundle
npm run typecheck
npm run test
npm run build
npm run build:widget

# Backend test suite & trail compliance
pytest
trail.cmd check
```

### 13.3 Rollout & rollback

1. Run Alembic migration `031` (`python backend/scripts/migrate.py upgrade`) on Lightsail before restarting `api` / `worker`.
2. Configure `STRIPE_SECRET_KEY` (`sk_test_...` for evaluation or `sk_live_...` for production) if Stripe Hosted Checkout is desired; otherwise `BILLING_MODE=sandbox` activates the built-in Interactive Sandbox Checkout automatically.
3. Deploy frontend to Cloudflare Pages via GitHub Actions (`deploy-frontend`), then run the post-deploy `/index.html` header and `/dashboard/insights` smoke check.
4. **Rollback:** If `lazyWithRetry` or `PageShell` causes a UI regression, revert the frontend Cloudflare Pages deployment to the previous build; migration `031` is purely additive (`nullable` columns) so backend rollback remains schema-compatible.

---

<a id="backlog"></a>
## 14. Existing backlog mapping and first execution order

| Existing work / learning | `HP2` owner | Relationship |
| :--- | :--- | :--- |
| `NR-5.2-B` (Billing & Budgets) | `HP2-2` | Keeps `TenantBudgetPolicy` and Stripe webhook handlers; replaces silent stub checkout with real Stripe + Interactive Sandbox Checkout |
| `NR-2.1-A/B` (CSV/AutoML) | `HP2-3` | Keeps leak-free split & CVD-safe `csvAnalytics.ts` palettes; switches UI from blocking GET to `< 2s` quick-stats + SSE + target picker |
| `l-a62d382f` (App Redesign / Sidebar) | `HP2-4` | Preserves all 23 routes and existing cards while adding Focused/Full progressive disclosure + unified `PageShell` |
| `NR-1.1-A` & `FE-1` (RBAC & Platform roles) | `HP2-5` | Preserves `superadmin`/`support` and tenant capability matrix; aligns naming and documents UML Use Case generalization |

### Recommended First Execution Order
1. **`HP2-0.1-A` & `HP2-0.1-B`:** Lock in failing probes, non-leaky showcase CSVs, and additive migration `031`.
2. **`HP2-1.1-A` & `HP2-1.1-B`:** Fix the production *"this page isn't available"* chunk-loading and Cloudflare caching bug immediately.
3. **`HP2-2.1-A`, `HP2-2.1-B`, `HP2-2.2-A`:** Deliver full Stripe Test + Interactive Sandbox Checkout & Subscription Management.
4. **`HP2-3.1-A`, `HP2-3.1-B`, `HP2-3.2-A`:** Make CSV upload & AutoML fast, streamed, resilient, and user-steerable.
5. **`HP2-4.1-A`, `HP2-4.1-B`, `HP2-4.2-A`:** Unify the UI shell, add Focused/Full sidebar mode, and ship the 5-step Guided System Walkthrough.
6. **`HP2-5.1-A`, `HP2-5.1-B`, `HP2-5.1-C`:** Align RBAC vocabulary, generate the UML Use Case Diagram + Traceability Matrix, and run the final E2E rehearsal gate.

---

<a id="templates"></a>
## 15. Task dispatch and completion templates

```text
Pathway task: <exact HP2 task ID and title>
Release / milestone / sprint: <parent IDs>
Owner / reviewer: <assigned names or agent IDs>
Baseline revision: <verified current revision>
Dependencies: <completed IDs and agreed contract versions>
Owned files: <exact files the implementer may change>
Shared-file changes: <integration owner and coordinated patch requirements>
Issue / remark links: <HP2-Ixx>

Current behavior and reason:
<source-backed defect or capability gap>

Required behavior:
<specific outcome, including failure and edge-case behavior>

Verification:
<regression case, failure case, integration checks, actual commands>
```

### Definition of done for implementation tasks

- [ ] Current implementation was re-read via `trail.cmd`; changes are grounded in source and a reproducible test case.
- [ ] Happy path, failure path, and edge cases are implemented with zero silent stubs or placeholder success.
- [ ] Models, migrations, schemas, clients, and documentation agree.
- [ ] `pytest`, `npm run typecheck`, `npm test`, `npm run build`, and `trail.cmd check` pass.
- [ ] `todo.md` and `CHANGELOG.md` are updated per repository workflow.

---

<a id="references"></a>
## 16. Glossary and engineering references

### 16.1 Plain-language glossary

| Term | Meaning in `HP2` |
| :--- | :--- |
| **`ChunkLoadError` / `vite:preloadError`** | Browser failure when a lazy-loaded JS chunk fails to fetch or was replaced on the CDN by a newer deployment hash |
| **Immutable Asset Hashing** | Caching `/assets/*.js` forever (`immutable`) while keeping `/index.html` uncached (`no-cache`) so clients always load matching chunk hashes |
| **Sandbox Checkout Parity** | Running the exact same backend subscription, invoice, and payment persistence logic for both Stripe Checkout and the built-in Interactive Sandbox Checkout |
| **Two-Phase Tabular Profiling** | Returning fast pandas statistics in `< 2s` before streaming slower LLM/AutoML steps over SSE |
| **Target Leakage** | When an input feature deterministically encodes the prediction target (e.g., `stay_length × daily_cost ≈ total_cost`), inflating $R^2$ artificially |
| **Progressive Disclosure** | Showing the 8 core workflow items by default while keeping all 22 advanced governance modules 1 toggle away |
| **Actor Generalization** | UML Use Case inheritance where higher-privilege roles (`Tenant Admin`) inherit base use cases from specialized roles (`Analyst`, `Viewer`) |

### 16.2 Repository & external references

- [AGENTS.md](../AGENTS.md) — Engineering standards, security mandates, and production hardening rules
- [docs/next_release_implementation_pathway.md](next_release_implementation_pathway.md) — `NR1`–`NR3` pathway baseline
- [docs/core_engine_hardening_pathway.md](core_engine_hardening_pathway.md) — `CE-0`–`CE-5` pathway baseline
- [docs/feature_expansion_pathway.md](feature_expansion_pathway.md) — `FE-0`–`FE-5` pathway baseline
- [Vite Build & `preloadError` Guide](https://vite.dev/guide/build.html#load-error-handling)
- [Cloudflare Pages Headers & Redirects](https://developers.cloudflare.com/pages/configuration/headers/)
- [Stripe Checkout & Webhooks](https://docs.stripe.com/payments/checkout/how-checkout-works)
