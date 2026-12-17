---
title: HP2-4.1-B adds Focused (Core 8) / All (22) toggle while keeping all 22 routes accessible
author: Umer
date: 2026-12-17
branch: sync_with_main
touches:
  - src/app/components/shell/navigation.ts
  - src/app/components/shell/PageShell.tsx
  - src/app/components/DashboardLayout.tsx
---

## Decided
- Extends l-a62d382f (Waliurehman, 2026-12-10): instead of deleting features or forcing a 7-hub layout, HP2-4.1-B keeps all 22 sidebar items across the 6 original groups and all 23 dashboard routes 100% accessible while adding a Focused (Core 8) / All (22) workspace mode switch in src/app/components/shell/navigation.ts and src/app/components/DashboardLayout.tsx.
- Focused mode defaults to the Core 8 walkthrough routes (Overview, AI Assistant, Databases, Knowledge Base, DB Insights, CSV Analytics, Chatbot Widget, Billing & Budgets) and dynamically keeps any active non-core route visible in the sidebar so navigation context is never lost; Cmd+K always indexes all 22 pages.
- Sibling pages share PageSubNav pill bars (Analytics Hub and Data Governance) inside standardized PageHeader / PageShell components (src/app/components/shell/PageShell.tsx), while CsvAnalyticsPage preserves .csv-hero/.csv-canvas (l-eb464548) and AuthShell stays forced-dark cosmic.

## Tried and ruled out
- Deleting secondary routes or hiding them behind feature flags: breaks existing deep links and Cmd+K workflows.

## Watch out
- Keep existing route paths and test-queried labels/headings intact when adopting PageShell; never strip .csv-hero/.csv-canvas on CsvAnalyticsPage.
