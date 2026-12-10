---
title: "App redesign keeps the original sidebar and page content, theme only"
author: Waliurehman
date: 2026-12-10
branch: chore/sync-main-2026-12-10
cost: { minutes: 94, tokens: 878212 }
id: l-a62d382f
scope: repo
status: active
src: agent
touches:
  - src/app/components/AuthShell.tsx
  - src/app/components/auth/PasswordInput.tsx
  - src/app/components/auth/auth.css
  - src/app/components/auth/useResendCooldown.ts
  - src/app/pages/EmailVerificationPage.tsx
  - src/app/pages/ForgotPasswordPage.tsx
  - src/app/pages/LoginPage.tsx
  - src/app/pages/SignupPage.tsx
  - src/app/pages/dashboard/EnterpriseIdentityPage.test.tsx
  - src/app/utils/passwordStrength.test.ts
---

## Decided
- The Calm Cosmic app redesign keeps the original six-group sidebar (Workspace, Data Sources, Insights, Quality & Ops, Platform, System) with every page listed, the original header (breadcrumb, Quick jump, org chip, role badge, theme toggle, bell, avatar menu) and every page's existing content. Only colours, fonts, tokens and layout styling change. The user asked for this after seeing a 7-hub sidebar with tab bars.
- In the code: `src/app/components/shell/navigation.ts` (`navigationGroups`, `findBreadcrumb`) feeds the sidebar, breadcrumb and Quick jump palette in `DashboardLayout.tsx`; active item styling is `.nav-item-active` in `src/styles/theme.css`.
## Tried and ruled out
- Seven hub items plus `HubTabs`/`PageHeader` tab bars and rewritten page content (e.g. dropping the Overview donut or subscription card): rejected by the user. Restyle pages by swapping colour utilities for tokens; do not remove cards, sections or copy.
## Watch out
- Landing and auth stay forced-dark (`dark cosmic` root class); the app is light by default with the dark toggle.
