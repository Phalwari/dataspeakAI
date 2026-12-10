---
title: "DB Insights KPIs and charts: split camelCase names, skip views, many-to-one joins only, never cache partial results"
author: Waliurehman
date: 2026-12-09
branch: fix/db-insights-dashboard
cost: { minutes: 113, tokens: 1238098 }
id: l-b5da0875
scope: repo
status: active
src: agent
touches:
  - backend/services/insights/roles.py
  - backend/services/insights/planner.py
  - backend/services/insights/sql_compiler.py
  - backend/scripts/insights_smoke.py
  - backend/services/insights/mongo.py
  - tests/test_insights_dashboard_quality.py
  - src/app/pages/dashboard/insightsDashboard.ts
  - src/app/pages/dashboard/insightsDashboard.test.ts
  - CHANGELOG.md
  - package-lock.json
---

## Decided
- Column-name rules must run on normalised names. `normalize_name()` in `backend/services/insights/roles.py` splits camelCase/PascalCase (`UnitPrice` -> `unit_price`). Without it, every Northwind/Chinook column was `unknown`, which gave ~60 row-count KPI cards and 0 charts. This was the main reason "KPI/chart issues keep coming back".
- The "All tables" scope skips views and `sqlite_*` tables. Profiling Northwind's large views used 26 of the 30 s budget, so the headline revenue metrics ended as `budget_exceeded`.
- Joins for metrics go child FK -> parent PK only (`parent_paths` in `planner.py`), so SUMs never fan out. Inferred relationships need name evidence plus value containment; overlap alone linked `product_id` to `customers.id`.
- Net revenue counts delivered/fulfilled/completed statuses only. "paid" is not "delivered". When no such status exists, net revenue moves to detail instead of showing an empty headline card.
- Partial results (any headline/chart metric in error or budget_exceeded) are cached for 5 min and never written to the DB cache (`db_pipeline_service.py`). Caching degraded results for 24 h is why broken dashboards stuck.
- Remote Postgres (Neon, ~0.25 s per round trip) needs metric execution to have its own window (`EXECUTION_BUDGET_SECONDS` in `runner.py`), and `SET LOCAL statement_timeout` once per transaction, not per query (`sql_compiler.py`). Otherwise breakdown charts end as `budget_exceeded`.
- Export uses `html-to-image`. html2canvas 1.4 throws on Tailwind v4 `oklch()`/`color()` colours, and the export failed silently.

## Tried and ruled out
- Running `npm install` locally to add a package: the local npm strips the `libc` fields from every optional native package in `package-lock.json`. Add only the new package's entry instead.

## Watch out
- `backend/scripts/insights_smoke.py` is the read-only gate (Northwind, Chinook, three testbeds). Run it after any planner change.
- In Mongo, a date inside an array (`grades[].date`) is unwound for trends, so the trend counts array items. Label it by the array, and don't let a plain count read that date unless a date filter is applied.
