# DataSpeakAI — Design System (`DESIGN.md`)

**Canonical Visual Identity:** **Direction B · Dual-Theme Adaptive**  
**Modes:** Light (`#F9FAFB` Alabaster) & Dark (`#090C12` Obsidian-Slate), synchronized via `next-themes` (`ThemeProvider attribute="class"`).

---

## 1. Design Philosophy & Principles

1. **Precision & Restraint in Operate Surfaces:** Prioritize scanability, tabular numerals, clear hierarchy, and hairline borders over decorative gradients, glassmorphism, or neon accents.
2. **One Unified Visual World:** Landing, Auth (`Login`, `Signup`, `ForgotPassword`, `EmailVerification`), Core Dashboard, BI Insights, and Admin share one semantic token system.
3. **Security-First Transparency:** Never ship undisclosed mock metrics or dead controls. Clearly separate live telemetry from unbacked features, confirm all irreversible actions with `ConfirmActionDialog` (`AlertDialog`), and preserve tenant boundaries.
4. **Accessible by Default:** WCAG 2.1 AA contrast (`≥ 4.5:1` body, `≥ 3:1` large text), keyboard-accessible controls (`<button>`/`<Link>`, `focus-visible` rings, `Esc` dismissal), and intentional `prefers-reduced-motion` fallbacks.

---

## 2. Color Tokens (`src/styles/theme.css`)

| Semantic Token | Light (`:root`) | Dark (`.dark`) | Usage |
|---|---|---|---|
| `--background` | `#F9FAFB` | `#090C12` | Page canvas |
| `--sidebar` | `#FFFFFF` | `#0D111A` | Navigation rail & drawer |
| `--card` | `#FFFFFF` | `#111622` | Primary containers & cards |
| `--popover` / `--muted` | `#F4F4F5` | `#181F2E` | Elevated panels, hover surfaces, code headers |
| `--border` | `#E4E4E7` | `#242E42` | Hairline 1px borders & dividers |
| `--foreground` | `#09090B` | `#F1F5F9` | Primary headings & body text |
| `--muted-foreground` | `#52525B` *(7.20:1)* | `#94A3B8` *(6.40:1)* | Secondary labels, captions, metadata |
| `--primary` | `#3B5BDB` *(6.05:1)* | `#60A5FA` *(7.31:1)* | Primary CTAs, active nav, focus rings |
| `--primary-foreground` | `#FFFFFF` | `#090C12` | Text on primary surfaces |
| `--destructive` | `#DC2626` | `#F87171` | Destructive actions & error states |

> **Rule:** Never hardcode `bg-white`, `text-gray-400`, `text-slate-400`, or inline hex palettes in new UI. Use semantic Tailwind tokens (`bg-background`, `bg-card`, `text-foreground`, `text-muted-foreground`, `border-border`, `bg-primary`).

---

## 3. Typography & Scale

- **UI Sans:** `IBM Plex Sans`, system-ui, `-apple-system`, sans-serif
- **Monospace (SQL, API keys, code):** `JetBrains Mono`, ui-monospace, SFMono-Regular, monospace
- **Tabular Numerals:** Apply `.tabular-nums` to all KPIs, latencies, row counts, and timestamps.
- **Hierarchy:**
  - Exactly one `<h1>` per route (`text-2xl font-semibold tracking-tight`).
  - Minimum readable UI text floor: `12px` (`text-xs`). Never use `7px–10px` body/label text.

---

## 4. Layout, Navigation & Component Standards

- **Shell (`DashboardLayout`):**
  - Desktop (`≥ 768px`): Collapsible rail (`w-64` / `w-16`), native `.custom-sidebar-scroll` (never custom JS mouse-only drag).
  - Mobile (`< 768px`): Fixed overlay drawer with backdrop, `Esc` close, and `44×44px` header trigger.
  - Top Bar: Dynamic route breadcrumb + `Cmd/Ctrl+K` quick-jump palette + Sun/Moon Theme Toggle + Alerts link + User menu.
- **Destructive Actions:** Always use `ConfirmActionDialog` (`ui/alert-dialog.tsx`) naming the target resource and blast radius. Never use `window.confirm()` or unguarded 1-click deletes.
- **Auth Surfaces (`AuthShell`):** All 4 auth routes (`Login`, `Signup`, `ForgotPassword`, `EmailVerification`) render inside `AuthShell` with solid brand wordmarks (no gradient text or rainbow top bars) and paste-safe, labeled 6-digit OTP inputs.

## 5. Legacy Dark-Mode Compatibility

- `DashboardLayout` applies `.premium-dashboard.premium-page` to the content surface for every dashboard route. Shared cards and page headers use semantic tokens in both themes; its dark-mode compatibility rules map legacy light surfaces, text, borders, hover states, and status colors to dark tokens.
- New and substantially revised UI should use semantic tokens directly rather than relying on compatibility selectors.
- Dashboard labels must remain at least 12px. Dashboard Overview follows the reference-inspired KPI, analytics, data-source, activity, and quick-action layout. Its analytics row uses equal-width purple-accented chart cards, a violet area chart, and a live inventory donut. Hovering or keyboard-focusing a source highlights its slice and updates the donut center; clicking pins or clears that selection. Existing dashboard pages retain their workflows and receive the shared visual treatment.
