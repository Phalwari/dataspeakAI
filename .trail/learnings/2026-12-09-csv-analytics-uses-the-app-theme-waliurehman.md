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
- Second pass (the user found the first, token-only version "white on white, one colour"): a gradient hero (indigo -> violet -> teal) holds the title, actions and KPI glass tiles; the page sits on a tinted canvas (`.csv-canvas`) with cards that have a thin accent border, a 3px accent top line and a soft glow in that accent. Light and dark each have their own hero and canvas values in `theme.css`.
- Charts use a fixed 6-hue order: light #4F46E5 #0D9488 #D97706 #DB2777 #0284C7 #7C3AED, dark the same with #6366F1 and #8B5CF6 at the ends. Light passes every dataviz check on #FFFFFF; dark passes on #151B2B with the last pair in the 6-8 CVD floor band, so multi-colour charts always name categories (axis labels or legend). Past six categories the rest fold into grey "Other"; hues are never cycled.
- Bars get one colour per category only when there are 2-6 unordered categories; time axes and longer lists keep one hue. Single-series charts take a different hue per chart card. Lines are drawn as areas with a gradient fill. The correlation heatmap is diverging (amber negative, indigo positive, neutral grey at 0).
- Upload is an "Upload dataset" button in the hero plus a page-wide drop overlay (only for drags that carry files, only on the landing view); the big dashed dropzone is gone.
- A failed analysis shows an error screen (404 = file no longer on the server, no retry button) instead of an empty dashboard.
- The model card warns when the best score is >= 0.99, because the sample COVID file reaches R² 0.998 only through a target built from other columns (stay length × daily cost ≈ total cost).
- The analysis screen shows elapsed time and a description of the pipeline, not fake per-step progress: the backend sends no progress, and a new file takes about 3 minutes.

## Tried and ruled out
- The first redesign on plain theme tokens: white cards on a white page with one chart colour read as flat, not premium.
- 8-hue palettes: every ordering tried failed the deutan CVD check on the orange/lime pair.
- Using the theme's dark `--chart-*` values for charts: they fail the lightness band check.
- Template fallback filters ("Month", "Status") when real data has no column list: they filtered columns the file did not have.

## Watch out
- Inside `.premium-page`, dark mode repaints any `bg-white/N` utility except /10 and /20 with the card colour. Use the `.csv-tile` / `.csv-glass` classes for white-alpha surfaces on the gradient.
- `.dark .premium-page .premium-page-header` forces its own background with !important, so the hero uses `.csv-hero`, not that class.
- `key_metrics` carry `format` ("currency"/"percent"), not `prefix`/`suffix`; KPIs recalculated under a filter must derive the sign from `format`.
- The dashboard template file is `@ts-nocheck`, so tsc does not catch undefined names there (the sample-data helpers still use CHART_COLORS).
- On the old local DB, datasets can be listed while their files are gone; that is what the 404 error screen is for.

In the code:
- src/app/pages/dashboard/csvAnalytics.ts (palettes, humanizeColumn, summarizeModel, insightItems, datasetLoadErrorMessage)
- src/app/pages/dashboard/CsvAnalyticsPage.tsx; src/app/components/templates/ECommerceTemplate.tsx
- Tests: csvAnalytics.test.ts, CsvAnalyticsPage.render.test.tsx
