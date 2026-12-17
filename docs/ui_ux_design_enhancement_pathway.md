# DataSpeakAI — UI/UX Design Audit & 3D Architectural Enhancement Pathway (`UX-0` – `UX-4`)

**Document date:** 2026-12-17  
**Baseline:** Git revision `8ff932d` (PR #115 merged; Alembic head `032_billing_sandbox_and_walkthrough`; `NR1`–`NR3`, `CE1`–`CE3`, `FE1`–`FE3`, and `HP2-0`–`HP2-5` officially completed; `56` Vitest suites / `392` passing tests)  
**Document status:** **Approved Engineering Pathway — Ready for `UX-0` Execution**  
**Audience:** Project owner, frontend/UI engineers, design directors, QA engineers, and AI coding agents  
**Planning method:** Dependency-based sprints; no promised calendar dates; governed by Impeccable (`audit`, `critique`, `doctor`, `harden`, `adapt`, `polish`), Brainstorming spec gates, and Trail code intelligence  
**Task namespace:** `UX-` (`UI/UX Design & 3D Enhancement`), e.g. `UX-1.1-A-T01` (Phase `UX-1`, Milestone `1.1`, Sprint `A`, Task `01`) — zero collision with archived `NR-`, `CE-`, `FE-`, `HP2-`, or legacy Phase 6/7 IDs in `todo.md`  
**Execution hierarchy:** Release → Phase → Milestone → Sprint → Task → Verification

> This document defines the engineering pathway to audit, unify, and elevate DataSpeakAI's **UI/UX Design System, Core Operate Surfaces, and Hardware-Accelerated 3D Architectural Landing Page**. Creating this document does not modify `todo.md`, `CHANGELOG.md`, or source code. Future implementation follows the standard 4-step workflow:
> 1. **Map one `UX-*` phase** from this document into `todo.md` (`Selected phase work area`).
> 2. **Claim & implement** ready tasks in dependency order, keeping edits scoped to owned files.
> 3. **Verify** against deterministic Vitest suites, Impeccable `detect`/`audit`/`critique`/`shot` gates, and `trail.cmd check`.
> 4. **Archive & log:** mark `[x]` with completion metadata, move completed task blocks to `todo.md` `## 📦 Archived / Completed Tasks`, and record summaries under `CHANGELOG.md` `## [Unreleased]`.

---

## Contents

1. [Purpose, Approved Design & Architectural Decisions & Release Boundaries](#1-purpose-approved-design--architectural-decisions--release-boundaries)
2. [Verified UI/UX Baseline & Concrete Code Gaps (`UX-I01`–`UX-I14`)](#2-verified-uiux-baseline--concrete-code-gaps-ux-i01ux-i14)
3. [The 5-Tier Surface, Mode & Persona Audit Matrix](#3-the-5-tier-surface-mode--persona-audit-matrix)
4. [Release `UX1` / Phase `UX-0` — Impeccable Baseline Audit, Dual-Agent Critique & Doctor Alignment](#4-release-ux1--phase-ux-0--impeccable-baseline-audit-dual-agent-critique--doctor-alignment)
5. [Release `UX1` / Phase `UX-1` — "Precision Data Instrument" Token System, Typography & Shell Unification](#5-release-ux1--phase-ux-1--precision-data-instrument-token-system-typography--shell-unification)
6. [Release `UX2` / Phase `UX-2` — Hardware-Accelerated 3D Architectural Landing Showcase](#6-release-ux2--phase-ux-2--hardware-accelerated-3d-architectural-landing-showcase)
7. [Release `UX3` / Phase `UX-3` — Flagship Operate Workspace Craft Pass (Core 8 + Auth)](#7-release-ux3--phase-ux-3--flagship-operate-workspace-craft-pass-core-8--auth)
8. [Release `UX3` / Phase `UX-4` — Cross-Surface Hardening, Final Polish & Visual Regression Sign-Off](#8-release-ux3--phase-ux-4--cross-surface-hardening-final-polish--visual-regression-sign-off)
9. [Quantitative UI/UX Production Release Gates (Scorecard)](#9-quantitative-uiux-production-release-gates-scorecard)
10. [Public Design Contracts, Token Architecture & Non-Regression Invariants](#10-public-design-contracts-token-architecture--non-regression-invariants)
11. [Verification Commands, Rollout Controls & Rollback Playbook](#11-verification-commands-rollout-controls--rollback-playbook)
12. [`todo.md` & `CHANGELOG.md` Execution Protocol & First Execution Order](#12-todomd--changelogmd-execution-protocol--first-execution-order)
13. [Task Dispatch & Completion Templates](#13-task-dispatch--completion-templates)
14. [Glossary of UI/UX & 3D Architecture Terms](#14-glossary-of-uiux--3d-architecture-terms)

---

<a id="1-purpose-approved-design--architectural-decisions--release-boundaries"></a>
## 1. Purpose, Approved Design & Architectural Decisions & Release Boundaries

With `NR1`–`NR3`, `CE1`–`CE3`, `FE1`–`FE3`, and `HP2-0`–`HP2-5` complete, DataSpeakAI's backend, multi-tenant RBAC, hybrid RAG/SQL/MongoDB engine, and billing/walkthrough flows are production-hardened. However, a code-level Impeccable diagnostic at revision `8ff932d` surfaced **17 deterministic findings** across `src/app` (`13` `ai-color-palette`, `2` `overused-font`, `1` `gradient-text`, `1` `codex-grid-background`), a split-brain specification between `DESIGN.md` and `src/styles/theme.css`, and flat 2D landing visuals. This pathway executes **Approach 1 (Global Design-System Upgrade + Flagship Core 8 Craft Pass) + a Hardware-Accelerated 3D Architectural Landing Page** so both the public Persuade surface and the authenticated Operate surfaces achieve design-director craft.

### 1.1 Staged Releases (`UX1` → `UX2` → `UX3`)

| Release | Intended Outcome | Phases | Release Gate |
|---|---|---|---|
| **`UX1` — Audited Foundation & Unified Design System** | Baseline `audit` & dual-agent `critique` recorded; `DESIGN.md` ↔ `theme.css` unified under "Precision Data Instrument"; self-hosted `IBM Plex Sans` + `JetBrains Mono`; `0` `impeccable detect` warnings across `src/app` | `UX-0`, `UX-1` | Baseline recorded; `0` `impeccable detect` warnings; WCAG AA contrast verified across `:root` & `.dark` |
| **`UX2` — 3D Architectural Landing Showcase** | Four lazy-loaded WebGL/Three.js + `motion` v15 3D scroll/perspective scenes on `LandingPage.tsx`; `0 KB` Three.js bleed into dashboard bundle; `< 16.7ms` scroll frame budget; instant-LCP `<h1>` | `UX-2` | `0 KB` Three.js in dashboard chunks; `P95` scroll frame `< 16.7ms`; `LandingPage.hero.test.tsx` + `LandingPage.3d.test.tsx` pass |
| **`UX3` — Flagship Workspace Craft & Production Sign-Off** | Handcrafted UX elevation on Core 8 Operate journeys + `AuthShell`; desktop (`1440×900`) & mobile (`390×844`) Light/Dark verified; final hardening & polish | `UX-3`, `UX-4` | Technical Audit `>= 18/20`; UX Critique `>= 34/40`; `392+` Vitest tests green; `trail.cmd check` clean |

```mermaid
flowchart TD
    UX0["UX-0: Impeccable Baseline Audit, Dual Critique & Doctor"] --> UX1["UX-1: Precision Data Instrument Tokens, Fonts & Shell"]
    UX1 --> R1["UX1 Release Gate"]
    R1 --> UX2["UX-2: Hardware-Accelerated 3D Architectural Landing Showcase"]
    R1 --> UX3["UX-3: Flagship Operate Workspace Craft Pass"]
    UX2 --> R2["UX2 Release Gate"]
    UX3 --> R2
    R2 --> UX4["UX-4: Cross-Surface Hardening, Polish & Visual Sign-Off"]
    UX4 --> R3["UX3 Production Sign-Off"]
```

### 1.2 Owner-Approved Architectural & Design Decisions

1. **Mode-Scaled Design Direction (Impeccable Modes):**
   - **Operate Surfaces (Dashboard, Chat, Insights, Databases, Platform Console):** **"Precision Data Instrument"** — warm alabaster/stone light mode (`#F8F9FB` canvas, `#FFFFFF` cards, `#E2E6EF` hairlines) and deep graphite ink dark mode (`#0A0D12` canvas, `#11161F` cards, `#1F2737` hairlines), disciplined Mineral Teal (`#0B7285` light / `#4DA3FF` AA-calibrated mineral sky dark — strictly eliminating neon `#3DF5FF` + `#9D5CFF` pairs and all `from-indigo-*` gradients), crisp `1px` structural borders, and zero decorative neon glow.
   - **Persuade Surface (`LandingPage.tsx`):** **Interactive 3D Architectural Showcase** — dark sculptural stage with metallic slate, warm silver, and mineral-teal volumetric light (preserving the explicit light `#edeef1` band for `#widget` per Trail learning `l-a62d382f`).
2. **Typography & Design System Single Source of Truth:**
   - Resolve the split between `DESIGN.md` (`IBM Plex Sans` + `JetBrains Mono`) and `src/styles/theme.css` / `fonts.css` / `auth.css` / `landing.css` (`Space Grotesk` + `Space Mono`, flagged as `overused-font` by `impeccable detect`).
   - Self-host `IBM Plex Sans` (weights 400–700) and `JetBrains Mono` (400–700) `.woff2` files in `public/fonts/`, enforce `.tabular-nums` on all KPIs, counts, latencies, prices, and timestamps, enforce one `<h1>` per route, and enforce a `12px` (`text-xs`) readable UI floor.
3. **Four-Scene Hardware-Accelerated 3D Landing Architecture (`src/app/components/landing3d/`):**
   - Dynamically imported (`React.lazy` + `Suspense`) Three.js WebGL scenes combined with `motion` v15 scroll/pointer 3D transforms so authenticated `/dashboard/*` and `/platform/*` bundles incur **0 KB** of Three.js weight:
     1. **Hero 3D Relational Data Lattice & Crystalline Prism (`HeroDataLattice3D.tsx`):** Interactive 3D schema-node constellation & refracted geometric core with damped pointer camera parallax, instanced data pulses along relational edges, and depth fog — behind an instant-render `<h1>` (`"Your data. Beyond limits."`).
     2. **Scroll-Choreographed 3D Product Stage (`ProductStage3D.tsx`):** `perspective(1400px)` workspace stage that rotates smoothly from a 3D isometric pitch into flat alignment on scroll while floating Z-layers (`translateZ(36px..72px)`: verified SQL query card, RAG citation chip, live KPI sparkline) separate in 3D depth.
     3. **3D Isometric Hybrid Engine Stack & Specular Tilt Bento (`ArchitectureStack3D.tsx` + `TiltFeatureCard3D.tsx`):** Three-plane 3D vertical stack (*Data Sources → Semantic Schema & Vector Graph → Verified Grounded Answers*) that expands along the Z/Y axis on scroll/hover, plus 6 pointer-tracking 3D tilt feature cards (`rotateX`/`rotateY` + GPU-composited specular sheen).
     4. **3D Orbital Source Constellation (`ConnectorOrbit3D.tsx`):** Depth-sorted 3D orbital rings & travelling data packets for PostgreSQL, MySQL, MongoDB, SQLite, PDF, CSV/Excel, and Shopify in `#connect`, flowing cleanly into the preserved light-band `#widget` interactive Atlas/Forma/Orbit showcase (`WidgetPreview.tsx`) and a 3D sculptural CTA finale.
4. **Strict Preservation of Settled Product & Layout Contracts (Trail Learnings `l-a62d382f`, `HP2-4.1-B`, `Direction B`):**
   - Keep all 23 dashboard routes, the 6-group sidebar (`Workspace`, `Data Sources`, `Insights`, `Quality & Ops`, `Platform`, `System`), the `Focused (Core 8) / All (22)` sidebar switch, `PageShell`/`PageHeader`/`PageSubNav`, header controls, and every page's existing cards, widgets, and workflows.
   - Keep `.csv-hero`/`.csv-canvas` on `CsvAnalyticsPage.tsx`, `ConfirmActionDialog` destructive guards, `FloatingWidgetPreview.tsx` sandboxed srcdoc bridge (no `allow-same-origin`, `> 480px` open frame, `color-scheme: normal`, `280ms` shrink delay), fixed floating landing header (`.lx-header` with zero `transform`/`filter` on `.lx` or `.lx-hero` ancestors), and the light `#edeef1` `#widget` band.
5. **Evidence-Driven Impeccable Workflow (`Audit` + Dual-Agent `Critique` + `Doctor`):**
   - Every phase gates on measurable Impeccable artifacts (`.impeccable/audit/` and `.impeccable/critique/`), `craft-floor.md` pre-edit checks, `impeccable detect --json src/app` = `0` findings, and browser screenshots at desktop (`1440×900`) and mobile (`390×844`) in both Light and Dark themes.
6. **60fps GPU Frame Budget, Reduced-Motion & Headless/JSDOM Resilience:**
   - `IntersectionObserver` (`data-off="true"` + `useInView`) pauses WebGL `requestAnimationFrame` render loops, CSS animations, and SVG SMIL offscreen; WebGL pixel ratio is capped (`Math.min(window.devicePixelRatio, 2)`); geometries, materials, and renderers dispose cleanly on unmount; `prefers-reduced-motion: reduce`, user Pause button (`stopMotion`), and `getContext === null` (Vitest/jsdom or WebGL-disabled browsers) render a crisp static 3D isometric fallback cleanly.

### 1.3 Non-Goals (Out of Scope for `UX-0` – `UX-4`)
- Do **not** modify backend FastAPI routers, SQLAlchemy models, or Alembic migrations (`032` remains head).
- Do **not** delete dashboard routes, collapse the 6-group sidebar into a 7-hub layout, or remove existing page cards/tables.
- Do **not** introduce runtime external Google Fonts requests (all fonts remain self-hosted in `public/fonts/`).
- Do **not** relax `FloatingWidgetPreview.tsx` iframe sandboxing (`allow-same-origin` stays forbidden).

---

<a id="2-verified-uiux-baseline--concrete-code-gaps-ux-i01ux-i14"></a>
## 2. Verified UI/UX Baseline & Concrete Code Gaps (`UX-I01`–`UX-I14`)

**Severity:** `P0` blocks design-system coherence or release trust; `P1` causes deterministic Impeccable slop/a11y/visual-craft failures; `P2` degrades density, responsiveness, or polish. All source pointers reflect revision `8ff932d` and must be re-verified via `trail.cmd` before editing.

| ID / Priority | Component & File | Current Behavior Observed in Code | Design / UX Risk | Resolution |
|---|---|---|---|---|
| **UX-I01 / P0** | `DESIGN.md` (`L1–L60`) vs `src/styles/theme.css` (`L1–L139`) & `src/styles/fonts.css` | Split-brain spec: `DESIGN.md` specifies Direction B (`IBM Plex Sans`, `#3B5BDB`/`#60A5FA`), while `theme.css` ships Direction C Calm Cosmic (`Space Grotesk`, `#3DF5FF`/`#9D5CFF`); `impeccable context` flags `CONTEXT_STALE` (`design-md-dead-path` on `Cmd/Ctrl+K`, `ui/alert-dialog.tsx`) | Engineers and AI agents receive contradictory token, font, and palette rules | [UX-0.1-A](#sprint-ux-01-a--doctor-alignment-detector-scan--technical-audit), [UX-1.1-A](#sprint-ux-11-a--precision-data-instrument-tokens-self-hosted-fonts--designmd) |
| **UX-I02 / P1** | `src/app/pages/dashboard/ChatPage.tsx` (`L1073`, `L1147`, `L1275`, `L1364`, `L1420`, `L1432`, `L1839`, `L1931`) | 8 deterministic `ai-color-palette` warnings (`from-indigo-500` / `from-indigo-600` gradients) | Generic AI-wrapper aesthetic clashing with Precision Data Instrument tokens | [UX-1.1-B](#sprint-ux-11-b--shell-unification-auth-upgrade--ai-palette-elimination) |
| **UX-I03 / P1** | `src/app/pages/dashboard/DashboardOverview.tsx` (`L609`, `L613`), `src/app/pages/checkout/SandboxCheckoutPage.tsx` (`L156`) | 5 deterministic `ai-color-palette` warnings (`from-indigo-50`/`from-indigo-950`, `text-indigo-950`/`100`/`300`) | Hardcoded indigo utilities bypass theme tokens and fail Dark/Light consistency | [UX-1.1-B](#sprint-ux-11-b--shell-unification-auth-upgrade--ai-palette-elimination) |
| **UX-I04 / P1** | `src/app/components/auth/auth.css` (`L7`), `src/app/components/landing/landing.css` (`L26`), `src/styles/fonts.css` (`L1–L55`), `public/fonts/` | 2 deterministic `overused-font` warnings on `'Space Grotesk'`; self-hosted `IBM Plex Sans` & `JetBrains Mono` `.woff2` files absent from `public/fonts/` | Typography defaults to a saturated SaaS template font instead of `IBM Plex Sans` + `JetBrains Mono` | [UX-1.1-A](#sprint-ux-11-a--precision-data-instrument-tokens-self-hosted-fonts--designmd) |
| **UX-I05 / P1** | `src/app/components/landing/landing.css` (`L99`, `L287`) | Deterministic `gradient-text` (`background-clip: text + gradient`) and `codex-grid-background` (two-axis grid-line background) findings | Signature landing hero and backgrounds exhibit AI-template visual tells | [UX-2.1-A](#sprint-ux-21-a--webgl-stage-guard--hero-3d-relational-data-lattice) |
| **UX-I06 / P1** | `src/styles/theme.css` (`L80–L138`, `L140–L1565`) | `.dark` uses neon `#3DF5FF` + `#9D5CFF` + `0 0 26px` glow; ~1,400 lines of `.premium-dashboard.premium-page` override selectors patch legacy hardcoded classes | High CSS specificity debt and neon visual fatigue on long analytical sessions | [UX-1.1-A](#sprint-ux-11-a--precision-data-instrument-tokens-self-hosted-fonts--designmd) |
| **UX-I07 / P1** | `src/app/pages/LandingPage.tsx` (`L37–L68`, `L141–L525`), `HyperspaceCanvas.tsx`, `InsightsCity.tsx` | Flat 2D canvas/SVG animations with `#3DF5FF`/`#9D5CFF` strokes rather than interactive WebGL 3D & scroll-choreographed 3D depth scenes | Landing page lacks memorable 3D spatial craft and architectural product storytelling | [UX-2.1-A](#sprint-ux-21-a--webgl-stage-guard--hero-3d-relational-data-lattice), [UX-2.1-B](#sprint-ux-21-b--scroll-3d-product-stage-isometric-stack--orbital-constellation) |
| **UX-I08 / P1** | `.impeccable/` (absent) | No baseline technical `audit` (`0–20`) or dual-agent `critique` (`0–40`) snapshots exist | No quantitative UX/a11y/integrity baseline to measure release improvements | [UX-0.1-A](#sprint-ux-01-a--doctor-alignment-detector-scan--technical-audit), [UX-0.1-B](#sprint-ux-01-b--dual-agent-critique-synthesis--baseline-report) |
| **UX-I09 / P1** | `src/app/components/AuthShell.tsx`, `src/app/components/auth/auth.css` | Forced-dark cosmic auth wrapper uses `Space Grotesk` and legacy cosmic accents | First authenticated touchpoint feels disconnected from the Precision Data Instrument app | [UX-1.1-B](#sprint-ux-11-b--shell-unification-auth-upgrade--ai-palette-elimination) |
| **UX-I10 / P1** | `src/app/pages/dashboard/ChatPage.tsx`, `src/app/components/EvidenceInspector.tsx` | High visual competition between composer controls, mode pills, SSE ReAct step badges, and citation inspection drawers | Cognitive overload during multi-hop SQL/RAG analysis and verification | [UX-3.1-A](#sprint-ux-31-a--overview--ai-assistant-evidence-craft-pass) |
| **UX-I11 / P2** | `src/app/pages/dashboard/DatabasesPage.tsx`, `DatabaseErdPage.tsx`, `KnowledgeBasePage.tsx`, `UploadDocumentsPage.tsx` | Uneven card density, empty/skeleton state framing, and toolbar hierarchy across data-onboarding workflows | Higher friction during first-run database/document setup | [UX-3.1-B](#sprint-ux-31-b--data-sources-insights--widgetbilling-craft-pass) |
| **UX-I12 / P2** | `src/app/pages/dashboard/BusinessInsightsPage.tsx`, `AIInsightsPage.tsx` | Chart container chrome, KPI numeral alignment (`.tabular-nums`), and action modal hierarchy vary between Insights V2 and AI Decision Hub | Inconsistent scanability across BI surfaces | [UX-3.1-B](#sprint-ux-31-b--data-sources-insights--widgetbilling-craft-pass) |
| **UX-I13 / P2** | `src/app/pages/platform/Platform*.tsx` (6 pages) & secondary governance pages | Need systematic contrast, focus-ring, `[role="tab"]` active-state scoping, and `44×44px` touch-target verification under the new palette | Risk of subtle token contrast regressions on admin/governance views | [UX-4.1-A](#sprint-ux-41-a--responsive-adapt-production-hardening--platform-sweep) |
| **UX-I14 / P2** | Responsive (`390×844`) & Reduced-Motion (`prefers-reduced-motion: reduce`) coverage | Needs verified non-destructive reduced-motion transitions and zero horizontal overflow across mobile drawers, data tables, and 3D landing stages | Mobile viewport clipping or abrupt motion-kill regressions | [UX-4.1-A](#sprint-ux-41-a--responsive-adapt-production-hardening--platform-sweep) |

---

<a id="3-the-5-tier-surface-mode--persona-audit-matrix"></a>
## 3. The 5-Tier Surface, Mode & Persona Audit Matrix

Every audit, critique, and enhancement pass evaluates the product across **five surface tiers**, applying the matching Impeccable mode and `PRODUCT.md` user personas:

| Tier & Surface | Primary Files | Impeccable Mode | Target Personas | Viewports & Themes | Non-Negotiable Invariants |
|---|---|---|---|---|---|
| **Tier 1 · Persuade 3D Stage** | `LandingPage.tsx`, `NotFoundPage.tsx`, `src/app/components/landing/*`, `src/app/components/landing3d/*` | **Persuade** | Prospective CTO, BI Lead, First-Time Visitor | `1440×900`, `768×1024`, `390×844` (Sculptural Dark + `#edeef1` `#widget` band) | Instant-LCP `<h1>`, `.lx-glow-word` preserved (`LandingPage.hero.test.tsx`), fixed `.lx-header`, `0 KB` Three.js in dashboard |
| **Tier 2 · Auth & Onboarding Stage** | `AuthShell.tsx`, `LoginPage`, `SignupPage`, `ForgotPasswordPage`, `EmailVerificationPage` | **Operate** (Focused Entry) | Returning Analyst, Invited Member, Enterprise SSO User | `1440×900`, `390×844` (Precision Dark Stage) | Paste-safe 6-digit OTP inputs, `import.meta.env.DEV` quick-fill gate, keyboard & screen-reader form labels |
| **Tier 3 · Flagship Core 8 Operate** | `DashboardLayout`, `PageShell`, `DashboardOverview`, `ChatPage`, `DatabasesPage`, `DatabaseErdPage`, `KnowledgeBasePage`, `UploadDocumentsPage`, `BusinessInsightsPage`, `AIInsightsPage`, `CsvAnalyticsPage`, `ChatbotWidgetPage`, `BillingPage` | **Operate** | Business Analyst, Operational Manager, Software Engineer | `1440×900`, `768×1024`, `390×844` (Light + Dark) | All 23 routes & 6-group `Focused/All` toggle intact, `.csv-hero`/`.csv-canvas` preserved, `FloatingWidgetPreview` sandbox intact, `ConfirmActionDialog` on destructive actions |
| **Tier 4 · Extended Governance & Platform Console** | `PlatformOverviewPage`..`PlatformAccountPage` (6 pages), `VoiceSupportPage`, `AICredentialsPage`, `EnterpriseIdentityPage`, `MonitoringPage`, `AlertsPage`, `GlossaryPage`, `JoinsPage`, `FeedbackWorkspacePage`, `UsagePage`, `LogsPage`, `SettingsPage` | **Operate** | Tenant Admin, Platform Superadmin / Support, Compliance Auditor | `1440×900`, `390×844` (Light + Dark) | Semantic tokens only, `[role="tab"]` scoped active tabs, `44×44px` touch targets, `.tabular-nums` on telemetry |
| **Tier 5 · Embeddable White-Label Widget** | `src/widget/*`, `public/widget.js`, `FloatingWidgetPreview.tsx` | **Operate** (Embedded) | End-Customer Website Visitor | Desktop panel (`> 480px`) & Mobile (`<= 480px`) | Customer theme color `color-mix` precedence (`l-a62d382f`), `wasOpenRef` focus restore, `npm run build:widget` sync |

---

<a id="4-release-ux1--phase-ux-0--impeccable-baseline-audit-dual-agent-critique--doctor-alignment"></a>
## 4. Release `UX1` / Phase `UX-0` — Impeccable Baseline Audit, Dual-Agent Critique & Doctor Alignment

**Outcome:** Establish an objective, persisted baseline before any visual edits: repair/plan Impeccable artifact drift, capture `impeccable detect` findings, score the 5-dimension technical `audit` (`0–20`) and dual-agent `critique` (`0–40`), and archive desktop/mobile Light+Dark screenshots.

### Milestone `UX-0.1` — Diagnostic Baseline & Dual-Agent Critique

<a id="sprint-ux-01-a--doctor-alignment-detector-scan--technical-audit"></a>
#### Sprint `UX-0.1-A` — Doctor Alignment, Detector Scan & Technical Audit

**Owner:** Design Director & Frontend QA.  
**Dependencies:** None (`8ff932d` baseline).  
**Issues:** `UX-I01`, `UX-I08`.  
**Targets:** `.impeccable/audit/`, `DESIGN.md`, `PRODUCT.md`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `UX-0.1-A-T01` | Run `impeccable.cmd doctor` / review `CONTEXT_STALE` (`design-md-dead-path` on `Cmd/Ctrl+K`, `ui/alert-dialog.tsx`) and catalog all stale `DESIGN.md` & `PRODUCT.md` references (including formerly mocked pages that are now `[LIVE API]`) | Verified Impeccable artifact drift checklist |
| `UX-0.1-A-T02` | Execute `impeccable.cmd detect --json src/app` and capture the full baseline JSON (`17` findings across `ChatPage.tsx`, `DashboardOverview.tsx`, `SandboxCheckoutPage.tsx`, `auth.css`, `landing.css`) | Reproducible detector baseline snapshot |
| `UX-0.1-A-T03` | Run the 5-dimension technical `audit` (Accessibility, Performance, Theming, Responsive Design, Implementation Integrity) across Tier 1–4 and persist the baseline via `impeccable.cmd audit-storage write . <report>` | Baseline `??/20` technical audit in `.impeccable/audit/` |
| `UX-0.1-A-T04` | Capture baseline screenshots of `/`, `/login`, `/dashboard`, `/dashboard/chat`, `/dashboard/databases`, and `/dashboard/insights` at `1440×900` and `390×844` in Light and Dark themes | Visual before-state archive for regression comparison |

**Acceptance:** `.impeccable/audit/` holds the persisted baseline report; `impeccable detect` count (`17`) and before-screenshots are archived without modifying `src/` yet.

<a id="sprint-ux-01-b--dual-agent-critique-synthesis--baseline-report"></a>
#### Sprint `UX-0.1-B` — Dual-Agent Critique Synthesis & Baseline Report

**Owner:** Design Director & AI UI Agent.  
**Dependencies:** `UX-0.1-A`.  
**Issues:** `UX-I08`, `UX-I10`, `UX-I11`, `UX-I12`.  
**Targets:** `.impeccable/critique/`, `docs/reports/ux0_baseline_audit_and_critique.md`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `UX-0.1-B-T01` | Run isolated dual-agent `critique` (Assessment A heuristic/persona/cognitive-load director review + Assessment B detector/browser evidence) on `src/app/pages/LandingPage.tsx` and persist via `critique-storage write` | Landing baseline score (`??/40`) & priority issues |
| `UX-0.1-B-T02` | Run isolated dual-agent `critique` on `src/app/pages/dashboard/DashboardOverview.tsx` and `src/app/pages/dashboard/ChatPage.tsx` and persist via `critique-storage write` | Flagship workspace baseline scores (`??/40`) |
| `UX-0.1-B-T03` | Run isolated dual-agent `critique` on `src/app/pages/dashboard/DatabasesPage.tsx` and `src/app/pages/dashboard/BusinessInsightsPage.tsx` and persist via `critique-storage write` | Data & BI baseline scores (`??/40`) |
| `UX-0.1-B-T04` | Synthesize `UX-0.1-A` and `UX-0.1-B` into `docs/reports/ux0_baseline_audit_and_critique.md` locking the P0–P2 fix priorities for `UX-1`–`UX-4` | Signed-off baseline report for before/after comparison |

**Acceptance:** Every flagship surface has a persisted `.impeccable/critique/` snapshot; `docs/reports/ux0_baseline_audit_and_critique.md` documents the exact `UX-0` baseline scores.

---

<a id="5-release-ux1--phase-ux-1--precision-data-instrument-token-system-typography--shell-unification"></a>
## 5. Release `UX1` / Phase `UX-1` — "Precision Data Instrument" Token System, Typography & Shell Unification

**Outcome:** Eliminate the `DESIGN.md` ↔ `theme.css` split-brain state, replace the neon cyan/violet palette and `Space Grotesk` font with the self-hosted **Precision Data Instrument** design system (`IBM Plex Sans` + `JetBrains Mono`), clear all `17` deterministic `impeccable detect` warnings across `src/app`, and unify `DashboardLayout`, `PageShell`, and `AuthShell`.

### Milestone `UX-1.1` — Canonical Tokens, Typography & Unified Shells

<a id="sprint-ux-11-a--precision-data-instrument-tokens-self-hosted-fonts--designmd"></a>
#### Sprint `UX-1.1-A` — Precision Data Instrument Tokens, Self-Hosted Fonts & `DESIGN.md`

**Owner:** Design Systems & Frontend Lead.  
**Dependencies:** `UX-0.1-B`.  
**Issues:** `UX-I01`, `UX-I04`, `UX-I06`.  
**Targets:** `public/fonts/`, `src/styles/fonts.css`, `src/styles/theme.css`, `src/app/utils/chartPalette.ts`, `DESIGN.md`, `PRODUCT.md`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `UX-1.1-A-T01` | Add self-hosted `IBM Plex Sans` (400/500/600/700) and `JetBrains Mono` (400/500/700) `.woff2` files + license attribution in `public/fonts/` and update `@font-face` declarations in `src/styles/fonts.css` | Self-hosted `IBM Plex Sans` + `JetBrains Mono` with zero external font requests |
| `UX-1.1-A-T02` | Author canonical `DESIGN.md` v2 (and refresh `PRODUCT.md` operating context) defining the **Precision Data Instrument** Light/Dark palette, **Interactive 3D Architectural Showcase** landing rules, and valid file paths (clearing `CONTEXT_STALE`) | Zero `impeccable doctor` drift warnings; single source of truth |
| `UX-1.1-A-T03` | Refactor `:root`, `.dark`, and `@theme inline` tokens in `src/styles/theme.css` and calibrate `src/app/utils/chartPalette.ts` for WCAG 2.1 AA contrast (`>= 4.5:1` body, `>= 3:1` UI/charts) without `#3DF5FF`/`#9D5CFF` neon pairs | Clean, calibrated Light & Dark semantic CSS variables |
| `UX-1.1-A-T04` | Prune redundant `.premium-dashboard.premium-page` legacy override rules in `src/styles/theme.css`, preserving `[role="tab"]` scoping (`l-a62d382f`) and `.csv-hero`/`.csv-canvas` rules | Lean, maintainable stylesheet without specificity collisions |

**Acceptance:** `impeccable.cmd context` reports zero `CONTEXT_STALE` findings; `IBM Plex Sans` and `JetBrains Mono` load cleanly from `/fonts/` with zero network failures.

<a id="sprint-ux-11-b--shell-unification-auth-upgrade--ai-palette-elimination"></a>
#### Sprint `UX-1.1-B` — Shell Unification, Auth Upgrade & AI Palette Elimination

**Owner:** Frontend Engineering.  
**Dependencies:** `UX-1.1-A`.  
**Issues:** `UX-I02`, `UX-I03`, `UX-I04`, `UX-I09`.  
**Targets:** `src/app/components/DashboardLayout.tsx`, `src/app/components/shell/PageShell.tsx`, `src/app/components/AuthShell.tsx`, `src/app/components/auth/auth.css`, `src/app/pages/dashboard/ChatPage.tsx`, `src/app/pages/dashboard/DashboardOverview.tsx`, `src/app/pages/checkout/SandboxCheckoutPage.tsx`, `src/styles/theme.tokens.test.ts`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `UX-1.1-B-T01` | Replace all 13 `ai-color-palette` findings (`from-indigo-*`, `text-indigo-*`) in `ChatPage.tsx`, `DashboardOverview.tsx`, and `SandboxCheckoutPage.tsx` with semantic Precision Data Instrument tokens (`bg-primary`, `bg-accent`, `border-border`, `text-foreground`) | `0` `ai-color-palette` warnings across `src/app` |
| `UX-1.1-B-T02` | Refine `DashboardLayout.tsx` and `PageShell.tsx` hairline elevation, breadcrumb/top-bar rhythm, `44×44px` mobile triggers, and `:focus-visible` rings while preserving the 6-group sidebar, `Focused/All` toggle, and `Cmd+K` palette | Cohesive Light & Dark Operate shell across all 23 dashboard + 6 platform routes |
| `UX-1.1-B-T03` | Upgrade `AuthShell.tsx` and `src/app/components/auth/auth.css` to the Precision Data Instrument dark stage (`IBM Plex Sans`, removing `'Space Grotesk'` `overused-font` warning, crisp 1px card framing, solid wordmark) | Unified auth experience matching `LoginPage`, `SignupPage`, `ForgotPasswordPage`, `EmailVerificationPage` |
| `UX-1.1-B-T04` | Add `src/styles/theme.tokens.test.ts` verifying required semantic tokens exist in both `:root` and `.dark` and asserting `impeccable detect --json src/app/components/auth` returns `0` findings | Automated regression guard for token integrity |

**Acceptance:** `impeccable.cmd detect --json src/app/pages src/app/components/auth` returns `0` `ai-color-palette` and `0` `overused-font` findings; `npm.cmd test` passes `100%`.

---

<a id="6-release-ux2--phase-ux-2--hardware-accelerated-3d-architectural-landing-showcase"></a>
## 6. Release `UX2` / Phase `UX-2` — Hardware-Accelerated 3D Architectural Landing Showcase

**Outcome:** Transform `LandingPage.tsx` into a standout **Interactive 3D Architectural Showcase** with four choreographed WebGL/Three.js + `motion` v15 3D scenes (`HeroDataLattice3D`, `ProductStage3D`, `ArchitectureStack3D` + `TiltFeatureCard3D`, `ConnectorOrbit3D`), while keeping **0 KB** of Three.js in authenticated dashboard chunks and maintaining `< 16.7ms` scroll frames and instant LCP.

### Milestone `UX-2.1` — Lazy 3D Engine & Choreographed Landing Scenes

<a id="sprint-ux-21-a--webgl-stage-guard--hero-3d-relational-data-lattice"></a>
#### Sprint `UX-2.1-A` — WebGL Stage Guard & Hero 3D Relational Data Lattice

**Owner:** Creative Frontend & 3D Graphics Engineer.  
**Dependencies:** `UX-1.1-B`.  
**Issues:** `UX-I04`, `UX-I05`, `UX-I07`.  
**Targets:** `package.json`, `vite.config.ts`, `src/app/components/landing3d/WebGLStageGuard.tsx`, `src/app/components/landing3d/HeroDataLattice3D.tsx`, `src/app/pages/LandingPage.tsx`, `src/app/components/landing/landing.css`, `src/app/pages/LandingPage.3d.test.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `UX-2.1-A-T01` | Add `three` + `@types/three` to `package.json` with a dedicated lazy chunk boundary (`React.lazy` on `/` only) so `/dashboard/*` and `/platform/*` chunks ship `0 KB` of `three`; build `WebGLStageGuard.tsx` handling `VITE_LANDING_3D_ENABLED`, `prefers-reduced-motion`, `stopMotion`, `IntersectionObserver` pause, `dpr <= 2`, WebGL context loss/dispose, and jsdom `getContext === null` static fallback | Zero dashboard bundle bloat; bulletproof WebGL lifecycle & fallback |
| `UX-2.1-A-T02` | Build `HeroDataLattice3D.tsx` — real-time Three.js 3D relational schema lattice & refracted crystalline core with damped pointer camera parallax, instanced data pulses travelling along SQL/RAG edges, and atmospheric depth fog | Interactive 60fps 3D hero centerpiece |
| `UX-2.1-A-T03` | Wire `HeroDataLattice3D` into `LandingPage.tsx` and refactor `landing.css` to clear `overused-font` (`'Space Grotesk'`), `gradient-text`, and `codex-grid-background` warnings while preserving fixed floating `.lx-header` (no `transform`/`filter` on `.lx` or `.lx-hero`!) and `LandingPage.hero.test.tsx` (`<h1>` instant render + `.lx-glow-word`) | `0` `impeccable detect` warnings on `landing.css`; `LandingPage.hero.test.tsx` green |
| `UX-2.1-A-T04` | Author `src/app/pages/LandingPage.3d.test.tsx` verifying reduced-motion static fallback, user Pause/Play toggle (`stopMotion`), `getContext === null` safety, and clean renderer disposal on unmount | Automated 3D resilience test suite |

**Acceptance:** `LandingPage.hero.test.tsx` and `LandingPage.3d.test.tsx` pass; `impeccable detect --json src/app` reaches `0` total findings; `vite build` confirms `three` is absent from dashboard entry chunks.

<a id="sprint-ux-21-b--scroll-3d-product-stage-isometric-stack--orbital-constellation"></a>
#### Sprint `UX-2.1-B` — Scroll 3D Product Stage, Isometric Stack & Orbital Constellation

**Owner:** Creative Frontend & 3D Graphics Engineer.  
**Dependencies:** `UX-2.1-A`.  
**Issues:** `UX-I07`, `UX-I14`.  
**Targets:** `src/app/components/landing3d/ProductStage3D.tsx`, `src/app/components/landing3d/ArchitectureStack3D.tsx`, `src/app/components/landing3d/TiltFeatureCard3D.tsx`, `src/app/components/landing3d/ConnectorOrbit3D.tsx`, `src/app/pages/LandingPage.tsx`, `src/app/components/landing/landing.css`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `UX-2.1-B-T01` | Build `ProductStage3D.tsx` — scroll-linked (`motion/react` `useScroll` + `useTransform`) `perspective(1400px)` workspace showcase pitching from 3D isometric depth into crisp alignment as floating Z-layers (`translateZ`: SQL query card, RAG citation chip, live KPI sparkline) separate | Scroll-choreographed 3D product demonstration |
| `UX-2.1-B-T02` | Build `ArchitectureStack3D.tsx` (3-plane isometric hybrid engine stack: *Sources → Semantic Schema & Vector Graph → Verified Answers*) and `TiltFeatureCard3D.tsx` (GPU-composited `rotateX`/`rotateY` pointer-tracking bento cards with directional light sheen) | Interactive 3D architecture stack & tactile feature grid |
| `UX-2.1-B-T03` | Build `ConnectorOrbit3D.tsx` for `#connect` — depth-sorted 3D orbital rings & data streams connecting PostgreSQL, MySQL, MongoDB, SQLite, PDF, CSV/Excel, and Shopify while preserving `.lx-orbit-wrap` label clearance (`MYSQL`, `CSV · EXCEL`) across breakpoints | 3D orbital constellation replacing flat 2D planet SVG |
| `UX-2.1-B-T04` | Harmonize transitions into and out of the preserved `#edeef1` light-band `#widget` section (`WidgetPreview.tsx` Atlas/Forma/Orbit) and upgrade the final CTA stage with sculptural 3D depth framing | Seamless visual pacing across dark 3D bands and light `#widget` band |
| `UX-2.1-B-T05` | Profile scroll frame pacing (`< 16.7ms` `P95`, verifying `data-off="true"` halts offscreen WebGL `rAF` loops) at `1440×900` and `390×844` | Verified smooth 60fps scroll performance on desktop & mobile |

**Acceptance:** All 4 3D landing scenes render smoothly at `1440×900` and `390×844`, pause offscreen via `data-off`, respect `prefers-reduced-motion`, and keep `#widget` `#edeef1` and `.lx-header` contracts intact.

---

<a id="7-release-ux3--phase-ux-3--flagship-operate-workspace-craft-pass-core-8--auth"></a>
## 7. Release `UX3` / Phase `UX-3` — Flagship Operate Workspace Craft Pass (Core 8 + Auth)

**Outcome:** Elevate the daily analytical workflow across the Core 8 Operate surfaces so every KPI, chat turn, SQL/RAG citation drawer, database ERD, knowledge base upload, and BI insight card embodies Precision Data Instrument clarity, scanability, and restraint.

### Milestone `UX-3.1` — Core 8 Flagship Workflow Elevation

<a id="sprint-ux-31-a--overview--ai-assistant-evidence-craft-pass"></a>
#### Sprint `UX-3.1-A` — Overview & AI Assistant / Evidence Craft Pass

**Owner:** Frontend Engineering & UX Lead.  
**Dependencies:** `UX-1.1-B`.  
**Issues:** `UX-I10`, `UX-I12`.  
**Targets:** `src/app/pages/dashboard/DashboardOverview.tsx`, `src/app/pages/dashboard/HourlyActivityCard.tsx`, `src/app/pages/dashboard/ChatPage.tsx`, `src/app/components/EvidenceInspector.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `UX-3.1-A-T01` | Elevate `DashboardOverview.tsx` and `HourlyActivityCard.tsx` — crisp editorial KPI strip with `.tabular-nums`, semantic chart cards, interactive inventory donut keyboard/hover polish, and clean activity/quick-action hierarchy without removing any card | High-scanability executive workspace overview |
| `UX-3.1-A-T02` | Elevate `ChatPage.tsx` — calm high-focus message canvas, refined composer bar (`Deep Analysis` toggle, source selector, mode pills), structured SSE `step` timeline chips, and SQL/code block formatting in `JetBrains Mono` | Uncluttered conversational BI workspace |
| `UX-3.1-A-T03` | Elevate `EvidenceInspector.tsx` — structured SQL/Mongo result preview + RAG passage citation drawer with clear Dual-Grounding status hierarchy (`supported`, `partially_supported`, `abstained`) | Scannable verification drawer for analysts |
| `UX-3.1-A-T04` | Run and update/verify `ChatPage.test.tsx`, `KpiCards.pages.test.tsx`, and `HourlyActivityCard.test.tsx` ensuring all test-queried labels and assertions remain green | `100%` passing Overview & Chat Vitest suites |

**Acceptance:** Overview and Chat score `>= 34/40` on Impeccable critique; zero test regressions in `ChatPage.test.tsx` or `KpiCards.pages.test.tsx`.

<a id="sprint-ux-31-b--data-sources-insights--widgetbilling-craft-pass"></a>
#### Sprint `UX-3.1-B` — Data Sources, Insights & Widget/Billing Craft Pass

**Owner:** Frontend Engineering.  
**Dependencies:** `UX-1.1-B`.  
**Issues:** `UX-I11`, `UX-I12`, `UX-I13`.  
**Targets:** `src/app/pages/dashboard/DatabasesPage.tsx`, `src/app/pages/dashboard/DatabaseErdPage.tsx`, `src/app/components/erd/TableDetailsDrawer.tsx`, `src/app/pages/dashboard/KnowledgeBasePage.tsx`, `src/app/pages/dashboard/UploadDocumentsPage.tsx`, `src/app/pages/dashboard/BusinessInsightsPage.tsx`, `src/app/pages/dashboard/AIInsightsPage.tsx`, `src/app/pages/dashboard/ChatbotWidgetPage.tsx`, `src/app/pages/dashboard/BillingPage.tsx`, `src/app/pages/checkout/SandboxCheckoutPage.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `UX-3.1-B-T01` | Elevate `DatabasesPage.tsx`, `DatabaseErdPage.tsx`, and `TableDetailsDrawer.tsx` — clean connection cards, dialect badges, ERD canvas toolbar, and Light/Dark node contrast | Cohesive database & schema exploration UX |
| `UX-3.1-B-T02` | Elevate `KnowledgeBasePage.tsx` and `UploadDocumentsPage.tsx` — unified ingestion progress, chunk/index generation status hierarchy, and helpful empty states | Frictionless RAG document onboarding |
| `UX-3.1-B-T03` | Elevate `BusinessInsightsPage.tsx` and `AIInsightsPage.tsx` (`InsightMiniChart`, `ActionExecuteModal`) — unified BI card chrome, `.tabular-nums` metric alignment, and clear decision-card hierarchy | Consistent analytical rigor across Insights V2 & Decision Hub |
| `UX-3.1-B-T04` | Polish `ChatbotWidgetPage.tsx` (`AppearanceEditor.tsx`), `BillingPage.tsx`, and `SandboxCheckoutPage.tsx` while preserving `FloatingWidgetPreview.tsx` srcdoc iframe bridge and `ConfirmActionDialog` guards | Polished widget & billing surfaces |
| `UX-3.1-B-T05` | Run all Core 8 Vitest suites (`Database`, `KnowledgeBase.layout.test.tsx`, `BusinessInsightsPage.test.tsx`, `AIInsightsPage.test.tsx`, `BillingPage.test.tsx`, `SandboxCheckoutPage.test.tsx`, `CsvAnalyticsPage.render.test.tsx`) | `100%` passing Core 8 suites |

**Acceptance:** Core 8 data, insights, widget, and billing pages share unified spacing, `.tabular-nums` metrics, and accessible empty/loading/error states with zero regressions.

---

<a id="8-release-ux3--phase-ux-4--cross-surface-hardening-final-polish--visual-regression-sign-off"></a>
## 8. Release `UX3` / Phase `UX-4` — Cross-Surface Hardening, Final Polish & Visual Regression Sign-Off

**Outcome:** Harden responsive behavior, edge states, and reduced-motion accessibility across all 40+ routes (including the 6-page Platform Operator Console and white-label widget), run final Impeccable polish + re-audit, and publish the quantitative before/after sign-off report.

### Milestone `UX-4.1` — Responsive Hardening, Final Re-Audit & Sign-Off

<a id="sprint-ux-41-a--responsive-adapt-production-hardening--platform-sweep"></a>
#### Sprint `UX-4.1-A` — Responsive Adapt, Production Hardening & Platform Sweep

**Owner:** Frontend Engineering & Accessibility QA.  
**Dependencies:** `UX-2.1-B`, `UX-3.1-B`.  
**Issues:** `UX-I13`, `UX-I14`.  
**Targets:** `src/app/pages/platform/*.tsx`, secondary governance pages, `src/widget/*`, `public/widget.js`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `UX-4.1-A-T01` | Run `/impeccable adapt` across `390×844` and `768×1024` viewports — verify `>= 44×44px` touch targets, responsive table scroll containers, and mobile drawer dismissal (`Esc` + backdrop) | Zero horizontal overflow or undersized touch targets on mobile/tablet |
| `UX-4.1-A-T02` | Run `/impeccable harden` across error, empty, loading, and long-string truncation states; verify keyboard tab order and intentional `prefers-reduced-motion` fallbacks (never global `0.01ms` feedback-killing rules) | Resilient edge states and WCAG 2.1 AA keyboard/motion compliance |
| `UX-4.1-A-T03` | Sweep `/platform/*` (6 operator pages) and secondary governance routes (`VoiceSupport`, `AICredentials`, `EnterpriseIdentity`, `Monitoring`, `Alerts`, `Glossary`, `Joins`, `Usage`, `Logs`, `Settings`) for token contrast and `[role="tab"]` scoping | 100% cross-app visual consistency under Precision Data Instrument |
| `UX-4.1-A-T04` | Rebuild `public/widget.js` (`npm run build:widget`) if any shared font/style utility changed and verify white-label customer theme precedence and `FloatingWidgetPreview` isolation | Synchronized widget bundle (`public/widget.js`) |

**Acceptance:** Mobile (`390×844`) and tablet (`768×1024`) pass responsive checks; `PlatformConsole.test.tsx`, `VoiceSupportPage.test.tsx`, `AICredentialsPage.test.tsx`, and `EnterpriseIdentityPage.test.tsx` pass `100%`.

<a id="sprint-ux-41-b--final-polish-re-audit--visual-sign-off"></a>
#### Sprint `UX-4.1-B` — Final Polish, Re-Audit & Visual Sign-Off

**Owner:** Design Director & Release Integrator.  
**Dependencies:** `UX-4.1-A`.  
**Issues:** All `UX-I01`–`UX-I14`.  
**Targets:** `.impeccable/audit/`, `.impeccable/critique/`, `.trail/learnings/`, `docs/reports/ux_design_enhancement_signoff.md`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `UX-4.1-B-T01` | Run `/impeccable polish` final alignment, spacing, micro-copy, and visual-rhythm pass across flagship surfaces | Zero rough edges before final measurement |
| `UX-4.1-B-T02` | Re-run `impeccable.cmd detect --json src/app`, 5-dimension `audit` (`audit-storage write`), and dual-agent `critique` (`critique-storage write`) on flagship targets, plus capture final Light+Dark desktop/mobile screenshots | Measured `UX-4` scores proving improvement over `UX-0` |
| `UX-4.1-B-T03` | Execute full regression gate (`npm run typecheck`, `npm test`, `npm run build`, `npm run build:widget`, bundle chunk inspection confirming `0 KB` Three.js in dashboard, `trail.cmd check`) and record design-system learning via `trail.cmd note` | All automated gates & Trail checks green |
| `UX-4.1-B-T04` | Publish `docs/reports/ux_design_enhancement_signoff.md` comparing `UX-0` baseline vs `UX-4` post-enhancement scores against Section 9 release gates | Auditable UI/UX Release Sign-Off (`UX1` + `UX2` + `UX3`) |

**Acceptance:** Every Section 9 gate is met, `trail.cmd check` exits `0`, and `docs/reports/ux_design_enhancement_signoff.md` is signed off.

---

<a id="9-quantitative-uiux-production-release-gates-scorecard"></a>
## 9. Quantitative UI/UX Production Release Gates (Scorecard)

A `UX` release is **not** complete until every metric below is measured and meets its threshold:

| Metric | Scope | Required Gate | Verification Command / Source |
|---|---|---|---|
| **Impeccable Deterministic Detector** | All files under `src/app` | **`0` warnings/errors** (down from `17`) | `impeccable.cmd detect --json src/app` |
| **Technical Quality Audit Score** | 5 dimensions (A11y, Perf, Theming, Responsive, Integrity) | **`>= 18 / 20`** (`>= 3` per dimension) | `.impeccable/audit/` (`audit-storage`) |
| **Dual-Agent UX Critique Score** | `LandingPage`, `DashboardOverview`, `ChatPage`, `DatabasesPage`, `BusinessInsightsPage` | **`>= 34 / 40`** (and `0` open P0/P1 issues) | `.impeccable/critique/` (`critique-storage`) |
| **WCAG 2.1 AA Color Contrast** | `:root` Light & `.dark` Dark semantic tokens + charts | **`100%`** (`>= 4.5:1` body, `>= 3:1` UI/large text) | `theme.tokens.test.ts` + Audit check |
| **Typography & Numeral Discipline** | All KPIs, latencies, counts, timestamps, route `<h1>`s | **`>= 12px` floor**, `100%` `.tabular-nums` on KPIs | `IBM Plex Sans` + `JetBrains Mono` in `public/fonts/` |
| **3D Bundle Isolation** | Authenticated `/dashboard/*` & `/platform/*` entry chunks | **`0 KB`** Three.js in dashboard chunks | `vite build` chunk manifest inspection |
| **3D Landing Scroll Performance** | `HeroDataLattice3D`, `ProductStage3D`, `ArchitectureStack3D`, `ConnectorOrbit3D` | **`< 16.7ms` `P95` frame time** + offscreen `rAF` halt | Browser performance trace + `data-off="true"` |
| **Frontend Test Suite** | All Vitest unit/component/3D/token suites | **`100%` pass** (`>= 392` existing + new tests) | `npm.cmd test` |
| **Typecheck & Production Builds** | TypeScript, Vite SPA app, standalone widget bundle | **`0` errors** across all 3 builds | `npm.cmd run typecheck`, `build`, `build:widget` |

---

<a id="10-public-design-contracts-token-architecture--non-regression-invariants"></a>
## 10. Public Design Contracts, Token Architecture & Non-Regression Invariants

### 10.1 Precision Data Instrument Token Contract (`src/styles/theme.css`)

| Semantic Token | Light (`:root`) | Dark (`.dark`) | Role |
|---|---|---|---|
| `--background` | `#F8F9FB` | `#0A0D12` | Primary page canvas |
| `--sidebar` | `#FFFFFF` | `#0D1117` | Navigation rail & mobile drawer |
| `--card` | `#FFFFFF` | `#11161F` | Primary containers & cards |
| `--popover` / `--muted` | `#F1F3F7` | `#171E2B` | Elevated panels, hover surfaces, code headers |
| `--border` | `#E2E6EF` | `#1F2737` | Hairline 1px borders & dividers |
| `--foreground` | `#0B0F19` | `#EEF2F8` | Primary headings & body text |
| `--muted-foreground` | `#4E586D` | `#94A3B8` | Secondary labels, metadata, captions |
| `--primary` | `#0B7285` | `#38BDF8` *(calibrated AA)* | Primary CTAs, active nav, focus rings |
| `--primary-foreground` | `#FFFFFF` | `#061018` | Text on primary surfaces |
| `--destructive` | `#C8243F` | `#F87171` | Destructive actions & error states |

### 10.2 Preserved DOM, Security & Test Invariants (Mandatory)
1. **Hero LCP & Test Contract (`LandingPage.hero.test.tsx`):** `<h1>` renders `"Your data. Beyond limits."` immediately without `opacity-0` `lx-rise` delays, preserving `.lx-glow-word` on `"Beyond"` and `"limits."`.
2. **Fixed Floating Header (`.lx-header`):** `.lx` and `.lx-hero` must never carry `transform` or `filter` CSS properties so `position: fixed` does not detach on scroll.
3. **Preserved Light `#widget` Band (`l-a62d382f`):** `#widget` retains its `#edeef1` light surface and Atlas/Forma/Orbit interactive `WidgetPreview.tsx` layout inside the dark landing flow.
4. **Sidebar & Route Continuity (`HP2-4.1-B`):** All 23 dashboard routes, the 6-group sidebar, and the `Focused (Core 8) / All (22)` toggle remain 100% accessible.
5. **Widget Preview & CSV Invariants:** `FloatingWidgetPreview.tsx` keeps its sandboxed `srcdoc` bridge (no `allow-same-origin`, `> 480px` open frame, `color-scheme: normal`, `280ms` shrink delay); `CsvAnalyticsPage.tsx` preserves `.csv-hero`/`.csv-canvas`; all destructive actions use `ConfirmActionDialog`.

---

<a id="11-verification-commands-rollout-controls--rollback-playbook"></a>
## 11. Verification Commands, Rollout Controls & Rollback Playbook

### 11.1 Standard Verification Commands (Windows PowerShell)
```powershell
# 1. Load Impeccable project context & check for drift
C:\Users\Umer\.gemini\config\skills\impeccable\scripts\impeccable.cmd context

# 2. Deterministic design-slop & token scanner (target: 0 findings)
C:\Users\Umer\.gemini\config\skills\impeccable\scripts\impeccable.cmd detect --json src/app

# 3. TypeScript, Vitest (392+ tests), App & Widget production builds
npm.cmd run typecheck
npm.cmd test
npm.cmd run build
npm.cmd run build:widget

# 4. Trail learning & branch compliance check
trail.cmd check
```

### 11.2 Rollout Controls & Safe Rollback
| Control / Variable | Default (Target) | Rollback Value | Effect on Rollback |
|---|---|---|---|
| `VITE_LANDING_3D_ENABLED` | `true` | `false` | Disables WebGL Three.js scene mounting on `/` and renders the static 3D architectural fallback immediately without code edits |
| `prefers-reduced-motion: reduce` | Media query / `stopMotion` | Automatic | Halts continuous 3D rotation, pulses, and scroll-parallax while preserving layout visibility and interactive state |
| `public/fonts/*.woff2` | Self-hosted `IBM Plex Sans` & `JetBrains Mono` | `system-ui` fallback stack | Zero layout breakage if font files fail to load |

---

<a id="12-todomd--changelogmd-execution-protocol--first-execution-order"></a>
## 12. `todo.md` & `CHANGELOG.md` Execution Protocol & First Execution Order

1. **Mapping a Phase:** Select one phase (`UX-0` first) and populate `todo.md` → `### Selected phase work area` with its Milestones, Sprints, and `UX-*` Tasks.
2. **Execution Order:**
   - First: **`UX-0`** (`UX-0.1-A` → `UX-0.1-B`) to record Impeccable `audit`, dual-agent `critique`, `detect`, and baseline screenshots.
   - Second: **`UX-1`** (`UX-1.1-A` → `UX-1.1-B`) to unify `DESIGN.md`, `theme.css`, self-hosted fonts, `DashboardLayout`/`PageShell`/`AuthShell`, and clear all `17` detector findings.
   - Third (parallelizable): **`UX-2`** (4-scene 3D Landing Showcase) and **`UX-3`** (Flagship Core 8 Operate Craft Pass).
   - Final: **`UX-4`** (`UX-4.1-A` → `UX-4.1-B`) to harden mobile/platform/widget surfaces, re-audit, run full regression gates, record Trail learnings, and publish `docs/reports/ux_design_enhancement_signoff.md`.
3. **Completion & Archival:** Only after verification passes, mark `[x]` with `[Completed: YYYY-MM-DD | Agent/Role | Summary]`, move the task block to `todo.md` `## 📦 Archived / Completed Tasks`, and log under `CHANGELOG.md` `## [Unreleased]`.

---

<a id="13-task-dispatch--completion-templates"></a>
## 13. Task Dispatch & Completion Templates

### Task Dispatch Template (Copy into `todo.md` or Agent Prompt)
```markdown
- [ ] **<UX-X.Y-Z-TNN> — <Task Title>**
  - **Baseline / Branch:** `<git sha>` / `<branch>`
  - **Dependencies:** `<UX-... or None>`
  - **Issues Addressed:** `<UX-Ixx>`
  - **Owned Files:** `<explicit file list>`
  - **Acceptance Criteria:** `<verifiable outcome>`
  - **Verification:** `<exact impeccable / vitest / vite / trail commands>`
```

### Task Completion & Archive Template
```markdown
- [x] **<UX-X.Y-Z-TNN>** — <Summary of implemented behavior & verified scores>. [Completed: YYYY-MM-DD | <Owner> | `<verification command & exact pass counts>`]
```

---

<a id="14-glossary-of-uiux--3d-architecture-terms"></a>
## 14. Glossary of UI/UX & 3D Architecture Terms

- **Impeccable Modes (`Persuade` vs `Operate`):** Surface-level design postures where `Persuade` (landing/marketing) prioritizes distinction, spatial 3D storytelling, and conversion, while `Operate` (dashboards/editors/admin) prioritizes scanability, consistency, and restraint.
- **Precision Data Instrument:** DataSpeakAI's unified dual-theme Operate design system pairing warm alabaster light and deep graphite dark surfaces, `1px` structural hairlines, `IBM Plex Sans` + `JetBrains Mono`, and disciplined Mineral Teal accents without neon glow.
- **WebGL Stage Guard:** Shared runtime wrapper ensuring Three.js scenes load lazily only on `/`, pause offscreen via `IntersectionObserver`, cap `devicePixelRatio <= 2`, dispose GPU buffers cleanly, and degrade gracefully for `prefers-reduced-motion` or `getContext === null`.
- **Scroll-Choreographed 3D Perspective:** `motion/react` `useScroll` + `useTransform` pipeline driving CSS `perspective(1400px)` pitch and Z-axis layer separation (`translateZ`) on GPU-composited transforms without triggering layout thrashing.
- **Off-Screen Render Halt (`data-off`):** `IntersectionObserver` mechanism on `LandingPage.tsx` that pauses CSS animations, SVG SMIL packets, and WebGL `requestAnimationFrame` loops whenever a section leaves the viewport.
- **Dual-Agent Critique:** Impeccable evaluation protocol running an isolated Assessment A (Design Director heuristic, cognitive load, and persona review) and Assessment B (automated detector + browser screenshot evidence) before synthesis.
- **Tabular Numerals (`.tabular-nums`):** Fixed-width numeric glyph alignment (`font-variant-numeric: tabular-nums`) ensuring KPIs, timestamps, latencies, and table columns align vertically without horizontal jitter.
