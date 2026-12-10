---
title: "Insights V2 sends series only as charts, not in key_metrics; the page still filters them for older backends"
author: Waliurehman
date: 2026-12-09
branch: fix/db-insights-dashboard
cost: { minutes: 1, tokens: 8471 }
id: l-adc4b65a
scope: repo
status: active
replaces: l-5bccb169
src: agent
touches:
  - backend/services/insights/runner.py
  - src/app/pages/dashboard/insightsDashboard.ts
---

## Decided
- From planner version 3, `execute_prepared_sql_plan` and the Mongo path in `backend/services/insights/runner.py` leave trend/breakdown metrics out of `key_metrics`. They are sent once, in `charts`, with `table`, `dimension`, `date_table`/`date_column`, `format` and `grain`. The earlier choice (keep series in `key_metrics`) was made before charts carried that metadata; now the chart payload is the richer copy, and two copies disagreed.
- What reads them now: the LLM summary input (`_llm_safe_points(metrics, charts)` in `db_pipeline_service.py`), the HTML export (`routers/insights.py`) and filter options (`_filter_options(charts)`) all read `charts`. `INSIGHTS_CACHE_VERSION` went to 7, so cached v6 payloads never mix with v7.
- The page still drops series from cards (`isScalarKpi` in `src/app/pages/dashboard/insightsDashboard.ts`), so a page talking to an older backend never prints `[object Object]`.

## Watch out
- Code that wants a trend's values must read `charts` (where `kind == "trend"`), not `key_metrics`.
