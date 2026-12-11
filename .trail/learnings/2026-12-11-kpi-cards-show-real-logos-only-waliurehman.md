---
title: KPI cards show real logos only for sources the workspace actually has
author: Waliurehman
date: 2026-12-11
branch: chore/sync-main-2026-12-10
cost: { minutes: 38, tokens: 243866 }
id: l-9aea5342
scope: repo
status: active
src: agent
touches:
  - CHANGELOG.md
  - src/app/components/QueryChatPanel.tsx
  - src/app/components/DashboardLayout.tsx
  - src/app/components/templates/ECommerceTemplate.tsx
  - src/app/pages/dashboard/CsvAnalyticsPage.tsx
  - src/styles/theme.css
  - public/assets/logos/csv.svg
  - public/assets/logos/microsoft-excel.svg
  - src/app/components/landing/ChatDemo.tsx
  - src/app/components/landing/WidgetPreview.tsx
---

## Decided
- KPI cards follow one layout: icon tile and label on one row, then the value and a short note (the user found the stacked version too tall).
- Real brand or file-type logos replace the icon tile only when the number counts real things that have a logo: connected database engines and uploaded document file types. Generic metrics (queries, tokens, latency, cost) keep the solid primary icon tile, because there is no honest logo for them.
- Logos come from the workspace's own data (engine of each connected database, file type of each document), most common first. Types without a logo (MariaDB, Word, plain text) are skipped, and with no logo left the card falls back to its icon, never a guessed logo.

## Watch out
- The Overview API returns only a document count, so the Overview page fetches the document list separately for file types. That fetch is optional: when it fails the card keeps its icon.
- The Usage page test checks the wording "Out of 500K monthly limit", so the token card's note must keep that phrase.

In the code: src/app/components/cosmic/StatCard.tsx (`logos` prop), src/app/utils/sourceLogos.ts (`engineLogos`, `fileTypeLogos`), `.kpi-card*` rules in src/styles/theme.css; logo files in public/assets/landing and public/assets/logos.
