---
title: Direction B Dual-Theme Adaptive design system and UI standards
author: Phalwari
date: 2026-12-03
branch: ui_ux_design_audit
touches:
  - package-lock.json
  - package.json
  - public/widget.js
  - src/app/App.tsx
  - src/app/components/DashboardLayout.tsx
  - src/app/components/EvidenceInspector.tsx
  - src/app/components/SafeMarkdown.tsx
  - src/app/components/erd/TableDetailsDrawer.tsx
  - src/app/components/landing/IntegrationCards.css
  - src/app/components/landing/IntegrationCards.tsx
---

## Decided
- Locked DataSpeakAI frontend to **Direction B · Dual-Theme Adaptive** (DESIGN.md, src/styles/theme.css, src/styles/fonts.css with self-hosted IBM Plex Sans + JetBrains Mono in public/fonts/), synchronized via 
ext-themes ThemeProvider in src/app/App.tsx.
- Unified all 4 auth screens (LoginPage, SignupPage, ForgotPasswordPage, EmailVerificationPage) under src/app/components/AuthShell.tsx.
- Standardized all irreversible deletes/revokes on src/app/components/ConfirmActionDialog.tsx (ui/alert-dialog.tsx) rather than window.confirm() or unguarded 1-click deletes.

## Tried and ruled out
- Plus Jakarta Sans font-fetch triggered Impeccable's overused-font warning; replaced with IBM Plex Sans.
- AuthPages.css !important dark overrides and LandingPage.css / components/landing/* orphaned dark files were removed to eliminate visual world fragmentation.

## Watch out
- WidgetApp.tsx must only restore focus to launcherRef when transitioning isOpen from 	rue to alse (wasOpenRef), never on initial mount.
- In lucide-react@0.487.0, MessageSquareCheck is not exported (use ClipboardCheck).
