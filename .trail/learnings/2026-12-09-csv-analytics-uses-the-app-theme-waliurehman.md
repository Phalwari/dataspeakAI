---
title: "CSV Analytics uses the app theme with validated chart colours, and shows errors and model warnings instead of empty or fake content"
author: Waliurehman
date: 2026-12-09
branch: feat/csv-analytics-premium-ui
cost: { minutes: 26, tokens: 252212 }
id: l-eb464548
scope: repo
status: active
src: agent
touches:
  - src/app/pages/dashboard/csvAnalytics.ts
  - src/app/pages/dashboard/CsvAnalyticsPage.tsx
  - src/app/pages/dashboard/csvAnalytics.test.ts
  - src/app/pages/dashboard/CsvAnalyticsPage.render.test.tsx
  - src/app/components/templates/ECommerceTemplate.tsx
---

## Decided
- The CSV Analytics page and its dashboard use the app's theme tokens and shared premium-page header, not their own purple/teal palette.
- Charts use one hue for single-series charts and a fixed 4-hue categorical order (donuts fold the rest into "Other"). Light uses the theme's chart-1..4; dark uses #3B82F6, #0D9488, #D97706, #8B5CF6, because the theme's dark chart tokens fail the dataviz lightness band on the #111622 card. The correlation heatmap is diverging (amber negative, blue positive, neutral grey at 0).
- A failed analysis shows an error screen (404 = file no longer on the server, no retry button) instead of an empty dashboard.
- The model card warns when the best score is >= 0.99, because the sample COVID file reaches R² 0.998 only through a target built from other columns (stay length × daily cost ≈ total cost).
- The analysis screen shows elapsed time and a description of the pipeline, not fake per-step progress: the backend sends no progress, and a new file takes about 3 minutes.

## Tried and ruled out
- Using the theme's dark `--chart-*` values for charts: they fail the lightness band check.
- Template fallback filters ("Month", "Status") when real data has no column list: they filtered columns the file did not have.

## Watch out
- `key_metrics` carry `format` ("currency"/"percent"), not `prefix`/`suffix`; KPIs recalculated under a filter must derive the sign from `format`.
- The dashboard template file is `@ts-nocheck`, so tsc does not catch undefined names there (the sample-data helpers still use CHART_COLORS).
- On the old local DB, datasets can be listed while their files are gone; that is what the 404 error screen is for.

In the code:
- src/app/pages/dashboard/csvAnalytics.ts (palettes, humanizeColumn, summarizeModel, insightItems, datasetLoadErrorMessage)
- src/app/pages/dashboard/CsvAnalyticsPage.tsx; src/app/components/templates/ECommerceTemplate.tsx
- Tests: csvAnalytics.test.ts, CsvAnalyticsPage.render.test.tsx
