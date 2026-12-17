---
title: Precision Data Instrument tokens and lazy 3D landing isolation
author: Phalwari
date: 2026-12-17
branch: rebase_trail_with_main
touches:
  - public/widget.js
  - src/app/components/AuthShell.tsx
  - src/app/components/QueryChatPanel.tsx
  - src/app/components/cosmic/BrandMark.tsx
  - src/app/pages/dashboard/AICredentialsPage.tsx
  - src/app/pages/dashboard/AlertsPage.tsx
  - src/app/pages/dashboard/BusinessInsightsPage.tsx
  - src/app/pages/dashboard/ChatPage.tsx
  - src/app/pages/dashboard/DashboardOverview.tsx
  - src/app/pages/dashboard/DatabasesPage.tsx
---

## Decided
- Unified the Operate surfaces under the Precision Data Instrument token system (self-hosted IBM Plex Sans and JetBrains Mono, WCAG 2.1 AA Light/Dark contrast, >= 12px typography floor, .tabular-nums on KPIs and telemetry tables, and zero neon #3DF5FF/#9D5CFF or indigo gradients).
- Kept Three.js WebGL scenes lazily isolated to LandingPage via React.lazy and WebGLStageGuard so dashboard and platform entry chunks ship 0 KB of Three.js (verified via dist/assets/*.js WebGLRenderer scan).
- Fixed AuthShell mobile 390x844 horizontal clipping by replacing unconditional basis-[520px] on <main> with w-full min-w-0 lg:basis-[520px], and eliminated nested interactive <button> inside <div role="button"> across ChatPage and BusinessInsightsPage.
- In the code: src/styles/theme.css, src/app/components/AuthShell.tsx, src/app/components/landing3d/WebGLStageGuard.tsx, src/app/pages/dashboard/ChatPage.tsx, src/app/pages/dashboard/DatabasesPage.tsx, src/app/pages/dashboard/BusinessInsightsPage.tsx, src/app/pages/platform/PlatformTenantsPage.tsx, public/widget.js.

## Tried and ruled out
- Applying basis-[520px] unconditionally on AuthShell <main>: on 390px viewports it pushed the login card right edge past the screen.
- Nesting action buttons (Rename/Delete/Inspect) inside <div role="button"> cards: flagged by accessibility audits; use sibling <button> elements inside a non-interactive container.

## Watch out
- Always run npm run build:widget after touching shared widget or font utilities so public/widget.js stays in sync with src/widget/.
- Do not add transform or filter to .lx or .lx-hero ancestors in landing.css, as it detaches the fixed .lx-header on scroll.
