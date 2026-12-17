# DataSpeakAI — Design System (`DESIGN.md` v2)

**Canonical Identity:** **Precision Data Instrument** (Operate) + **Interactive 3D Architectural Showcase** (Persuade Landing)
**Themes:** Light (`#F8F9FB` Alabaster) & Dark (`#0A0D12` Graphite), synchronized via `next-themes` (`ThemeProvider attribute="class"`).

## Design Principles

1. **Precision & Restraint in Operate Surfaces:** Prioritize scanability, `.tabular-nums`, `1px` hairline borders, and disciplined Mineral Teal accents over neon glow, purple gradients, or glassmorphism.
2. **Mode-Scaled Continuity:** Operate surfaces (`DashboardLayout`, `PageShell`, `PlatformLayout`, `AuthShell`) share one semantic token system in `src/styles/theme.css`. The public landing page (`src/app/pages/LandingPage.tsx`) uses a sculptural dark 3D stage while preserving the `#edeef1` `#widget` band.
3. **Accessible by Default:** WCAG 2.1 AA contrast (`>= 4.5:1` body, `>= 3:1` UI/charts), `44x44px` mobile touch targets, `focus-visible` rings, `Esc` dismissal, and non-destructive `prefers-reduced-motion` fallbacks.

## Colors

Defined in `src/styles/theme.css` (`:root` and `.dark`) and `src/app/utils/chartPalette.ts`. Never hardcode `bg-white`, `text-gray-*`, `from-indigo-*`, `#3DF5FF`, or `#9D5CFF`.

| Semantic Token | Light (`:root`) | Dark (`.dark`) | Role |
|---|---|---|---|
| `--background` | `#F8F9FB` | `#0A0D12` | Primary page canvas |
| `--sidebar` | `#FFFFFF` | `#0D1117` | Navigation rail & mobile drawer |
| `--card` | `#FFFFFF` | `#11161F` | Primary containers & cards |
| `--popover` / `--muted` | `#F1F3F7` | `#171E2B` | Elevated panels & hover surfaces |
| `--border` | `#E2E6EF` | `#1F2737` | Hairline 1px borders & dividers |
| `--foreground` | `#0B0F19` | `#EEF2F8` | Primary headings & body text |
| `--muted-foreground` | `#4E586D` | `#94A3B8` | Secondary labels & metadata |
| `--primary` | `#0B7285` | `#38BDF8` | Primary CTAs, active nav, focus rings |
| `--primary-foreground` | `#FFFFFF` | `#061018` | Text on primary surfaces |
| `--destructive` | `#C8243F` | `#F87171` | Destructive actions & error states |

## Typography

- **UI Sans:** `IBM Plex Sans`, system-ui, `-apple-system`, sans-serif (self-hosted in `public/fonts/` via `src/styles/fonts.css`).
- **Monospace:** `JetBrains Mono`, ui-monospace, SFMono-Regular, monospace (SQL, API keys, code, timestamps).
- **Scale & Numerals:** One `<h1>` per route (`text-2xl font-semibold tracking-tight`), minimum readable UI floor of `12px` (`text-xs`), and `.tabular-nums` on all KPIs, counts, latencies, and prices.

## Components

- **App Shell (`src/app/components/DashboardLayout.tsx`, `src/app/components/shell/PageShell.tsx`):** Preserves the 6-group sidebar (`Workspace`, `Data Sources`, `Insights`, `Quality & Ops`, `Platform`, `System`), `Focused (Core 8) / All (22)` toggle, Command Palette (Cmd+K / Ctrl+K), and `PageHeader` / `PageSubNav`.
- **Auth Stage (`src/app/components/AuthShell.tsx`):** Forced-dark Precision Data Instrument split stage (`#0A0D12` canvas, `#11161F` card, `1px` border, solid brand wordmark) for login, signup, password recovery, and paste-safe 6-digit OTP verification.
- **Destructive Guards (`src/app/components/ui/alert-dialog.tsx`):** All deletes, revocations, and downgrades use `ConfirmActionDialog` naming the target resource and blast radius.
- **Preserved Surface Contracts:** Keep `[role="tab"]` active-tab scoping, `.csv-hero`/`.csv-canvas` on `src/app/pages/dashboard/CsvAnalyticsPage.tsx`, and the sandboxed `src/app/pages/dashboard/FloatingWidgetPreview.tsx` srcdoc bridge (no `allow-same-origin`).
