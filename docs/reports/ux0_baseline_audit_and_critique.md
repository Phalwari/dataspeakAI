# DataSpeakAI — `UX-0` Baseline UI/UX Audit & Dual-Agent Critique Report

**Report date:** 2026-12-17  
**Baseline revision:** `8ff932d` (PR #115 merged; branch `update_trail_branch_main_v3`)  
**Pathway reference:** [`docs/ui_ux_design_enhancement_pathway.md`](../ui_ux_design_enhancement_pathway.md)  
**Assessment Provenance:**  
- **Technical Audit:** `.impeccable/audit/2026-12-17T17-27-33Z__project.md`  
- **Dual-Agent Critique (`UX-0.1-B`):** `Method: dual-agent (A: 3bf2d87d-deef-4314-bb7a-116e61687278 · B: 439fda13-8594-464f-9079-07e1b64d9b6e)`  
- **Visual Baseline Capture (`UX-0.1-A-T04`):** Deferred — `node_modules` is not installed in the `update_trail_branch_main_v3` worktree, so local `vite` dev server & `impeccable shot` did not run in `UX-0`; live desktop (`1440×900`) and mobile (`390×844`) Light+Dark captures will run once dependencies are present in `UX-1`/`UX-2`.

---

## 1. Executive Baseline Scorecard

| Evaluation Surface / Tool | Baseline Score / Count | Rating Band / Status | Persisted Artifact |
|---|---|---|---|
| **Technical Quality Audit (Full App)** | **13 / 20** (`65%`) | **Acceptable** (`A11y: 3`, `Perf: 3`, `Theming: 2`, `Responsive: 3`, `Integrity: 2`) | `.impeccable/audit/2026-12-17T17-27-33Z__project.md` |
| **`LandingPage.tsx` (Persuade)** | **22 / 32** (`68.8%`) | **Acceptable** (`7, 10` n/a) | `.impeccable/critique/2026-12-17T17-29-29Z__src-app-pages-landingpage-tsx.md` |
| **`DashboardOverview.tsx` (Operate)** | **28 / 40** (`70.0%`) | **Good** | `.impeccable/critique/2026-12-17T17-29-29Z__src-app-pages-dashboard-dashboardoverview-tsx.md` |
| **`ChatPage.tsx` (Operate)** | **25 / 40** (`62.5%`) | **Acceptable** | `.impeccable/critique/2026-12-17T17-29-29Z__src-app-pages-dashboard-chatpage-tsx.md` |
| **`DatabasesPage.tsx` (Operate)** | **24 / 40** (`60.0%`) | **Acceptable** | `.impeccable/critique/2026-12-17T17-29-29Z__src-app-pages-dashboard-databasespage-tsx.md` |
| **`BusinessInsightsPage.tsx` (Operate)** | **27 / 40** (`67.5%`) | **Acceptable** | `.impeccable/critique/2026-12-17T17-29-29Z__src-app-pages-dashboard-businessinsightspage-tsx.md` |
| **`impeccable detect --json src/app`** | **17 findings** (`16` warn, `1` adv) | **Needs Cleanup** (`13` `ai-color-palette`, `2` `overused-font`, `1` `gradient-text`, `1` `codex-grid-background`) | Captured in Section 2 |
| **`impeccable doctor --json`** | **3 findings** (`2` route, `1` mention) | **Drift Recorded** (`design-md-dead-path`, `design-md-sprawl`, `design-md-coverage`) | Preserved uncompacted until `UX-1` |

---

## 2. Deterministic Detector & Code-Level Findings (`UX-0.1-A-T02`)

### 2.1 `impeccable detect --json src/app` (`17` Total)
| Antipattern | Severity | Count | File & Lines | Assessment B Verdict |
|---|---|---|---|---|
| `ai-color-palette` | warning | 8 | `src/app/pages/dashboard/ChatPage.tsx` (`L1073, 1147, 1275, 1364, 1420, 1432, 1839, 1931`) | **True positive** — `from-indigo-500/600` gradients |
| `ai-color-palette` | warning | 4 | `src/app/pages/dashboard/DashboardOverview.tsx` (`L609, 613`) | **True positive** — `from-indigo-50/950`, `text-indigo-950/100` |
| `ai-color-palette` | warning | 1 | `src/app/pages/checkout/SandboxCheckoutPage.tsx` (`L156`) | **True positive** — `text-indigo-300` |
| `overused-font` | warning | 2 | `src/app/components/auth/auth.css` (`L7`), `src/app/components/landing/landing.css` (`L26`) | **Intentional token match** (`'Space Grotesk'`), retiring in `UX-1` for `IBM Plex Sans` |
| `gradient-text` | warning | 1 | `src/app/components/landing/landing.css` (`L99`) | **True positive** — `.lx-shim` `background-clip: text` |
| `codex-grid-background` | advisory | 1 | `src/app/components/landing/landing.css` (`L287`) | **False positive / borderline** — `.lx-city` 3D isometric bar-city stage |

### 2.2 Cross-Cutting Trail Code Signals
- **Sub-12px typography violations:** `trail.cmd grep` found **`60` `text-[10px]`** hits across `17` files and **`125` `text-[11px]`** hits across `27` files (including `DashboardLayout.tsx`, `EvidenceInspector.tsx`, `ChatPage.tsx`, `DashboardOverview.tsx`, `DatabasesPage.tsx`, `BusinessInsightsPage.tsx`), violating `DESIGN.md`'s `12px` minimum floor.
- **Reduced motion:** `theme.css` (`L227-235, 1503, 1561`) and `LandingPage.tsx` (`MotionConfig` + `data-still`) implement intentional non-destructive `prefers-reduced-motion` handling.
- **Focus & Touch Targets:** `DashboardLayout.tsx` (`L529`) implements `h-11 w-11` (`44×44px`) mobile drawer trigger; however `DashboardOverview.tsx` (`L720, L731`) strips focus rings via `outline-none` on `<input type="date">`, and `ChatPage.tsx` (`L1705-1775`) + `BusinessInsightsPage.tsx` (`L818-921`) contain nested interactive controls (`<button>` inside `<div role="button">`).

---

## 3. Doctor & `PRODUCT.md` Drift Inventory (`UX-0.1-A-T01`)

1. **`DESIGN.md` (`3` `impeccable doctor` findings):**
   - `design-md-dead-path` (`route`): `` `Cmd/Ctrl+K` `` and `` `ui/alert-dialog.tsx` `` (actual file: `src/app/components/ui/alert-dialog.tsx`) flagged as missing paths.
   - `design-md-sprawl` (`route`): `4,726` bytes; left uncompacted in `UX-0` per owner instruction so `UX-1.1-A-T02` can author the unified `DESIGN.md` v2 cleanly.
   - `design-md-coverage` (`mention`): Missing canonical `Colors` and `Components` sections.
   - **Token contradiction (`UX-I01`):** `DESIGN.md` specifies Direction B (`IBM Plex Sans`, `#3B5BDB`/`#60A5FA`), while `src/styles/theme.css` ships Direction C (`Space Grotesk`, `#3DF5FF`/`#9D5CFF`).
2. **`PRODUCT.md` (`Operating Context` & `Live vs. Mocked Surfaces`):**
   - Still lists `ApiKeysPage` (removed in `l-a62d382f`), `AdminPanel` (redirected to `/platform/*`), and `DashboardOverview`, `AnalyticsPage`, `AIInsightsPage`, `UsagePage`, `LogsPage` as mocked — whereas all are now `[LIVE API]` surfaces (`AGENTS.md` §3.2). Refresh in `UX-1.1-A-T02`.

---

## 4. Locked Priority Backlog Mapped to `UX-1` – `UX-4`

| Priority | Finding | Target Phase / Sprint |
|---|---|---|
| **P0** | Unify `DESIGN.md` ↔ `theme.css` under Precision Data Instrument (`IBM Plex Sans` + `JetBrains Mono`, zero neon cyan/violet pairs) | `UX-1` (`UX-1.1-A`) |
| **P0** | Fix broken Dark-mode contrast on light-only pills/cards in `ChatPage.tsx` (`bg-emerald-50`, `text-purple-900`, `ActiveContextBar`) and inline `#090C12`/`#6C63FF` overrides in `BusinessInsightsPage.tsx` | `UX-1` (`UX-1.1-B`) & `UX-3` (`UX-3.1-A/B`) |
| **P0** | Eliminate nested `<button>` inside `<div role="button">` (`ChatPage` citation cards, `BusinessInsightsPage` View 1 cards) & convert raw overlays (`Evidence Explorer`, `Report Issue`, `drilldown-drawer`) to Radix `Sheet`/`Dialog` | `UX-3` (`UX-3.1-A`, `UX-3.1-B`) |
| **P1** | Clear all `17` `impeccable detect` findings (`13` indigo gradients, `2` `'Space Grotesk'` `overused-font`, `.lx-shim` `gradient-text`, `.lx-city`) | `UX-1` (`UX-1.1-B`) & `UX-2` (`UX-2.1-A`) |
| **P1** | Upgrade `LandingPage.tsx` with 4 lazy-loaded Three.js + `motion` 3D scenes, pause `WidgetPreview` auto-rotation on user interaction, restore mobile source tags & drawer signup CTA (`<= 720px`), remove `.lx-glitch`/`.lx-scanv` | `UX-2` (`UX-2.1-A`, `UX-2.1-B`) |
| **P1** | Enforce `>= 12px` (`text-xs`) typography floor across `60` `text-[10px]` and `125` `text-[11px]` instances; add `.tabular-nums` to `BusinessInsightsPage` & `DatabasesPage` KPIs | `UX-1` & `UX-3` |
| **P1** | Remove redundant `Get Started` gradient banner on `DashboardOverview.tsx`, fix `/dashboard/ai-insights` → `/dashboard/insights` Quick Action, fix `outline-none` on date inputs (`L720, L731`), add loading skeleton + error retry & `Port` input on `DatabasesPage.tsx` | `UX-3` (`UX-3.1-A`, `UX-3.1-B`) |
| **P2** | Responsive `adapt` (`390×844`, `768×1024`), edge-state `harden`, `/platform/*` sweep, `public/widget.js` rebuild, `polish`, and final re-audit + screenshots | `UX-4` (`UX-4.1-A`, `UX-4.1-B`) |
