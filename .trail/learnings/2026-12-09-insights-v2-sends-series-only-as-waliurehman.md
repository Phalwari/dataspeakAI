---
title: "Insights V2 sends series only as charts, not in key_metrics; the page still filters them for older backends"
author: Waliurehman
date: 2026-12-09
branch: fix/db-insights-dashboard
cost: { minutes: 57, tokens: 417321 }
id: l-adc4b65a
scope: repo
status: active
replaces: l-5bccb169
src: agent
touches:
  - backend/services/insights/runner.py
  - src/app/pages/dashboard/insightsDashboard.ts
  - CHANGELOG.md
  - backend/routers/connections.py
  - backend/routers/insights.py
  - backend/schemas.py
  - backend/scripts/insights_smoke.py
  - backend/services/dashboard_composer.py
  - backend/services/database_connection_service.py
  - backend/services/db_pipeline_service.py
---

## Decided
- From planner version 3, `execute_prepared_sql_plan` and the Mongo path in `backend/services/insights/runner.py` leave trend/breakdown metrics out of `key_metrics`. They are sent once, in `charts`, with `table`, `dimension`, `date_table`/`date_column`, `format` and `grain`. The earlier choice (keep series in `key_metrics`) was made before charts carried that metadata; now the chart payload is the richer copy, and two copies disagreed.
- What reads them now: the LLM summary input (`_llm_safe_points(metrics, charts)` in `db_pipeline_service.py`), the HTML export (`routers/insights.py`) and filter options (`_filter_options(charts)`) all read `charts`. `INSIGHTS_CACHE_VERSION` went to 7, so cached v6 payloads never mix with v7.
- The page still drops series from cards (`isScalarKpi` in `src/app/pages/dashboard/insightsDashboard.ts`), so a page talking to an older backend never prints `[object Object]`.
- Catalog discovery reads columns, PKs, FKs and row estimates in bulk (`get_multi_*` with `ObjectKind.ANY` inside `savepoint_guard`), falling back to `information_schema.columns`. Profiling and relationship checks use `sqlalchemy.table()/column()` built from the catalog, never `Table(autoload_with=)`. Reason: SQLAlchemy's Postgres column reflection joins `pg_collation`, which public read-only roles (EBI RNAcentral) cannot read; the error aborted the transaction and every table was skipped.
- The SQL compiler joins only the tables a metric reads (`_needed_steps`): the date table only with a date filter or for a trend. A plain COUNT joined to a 10M+ row date table timed out every KPI while `count(*)` alone took 0.2 s.
- Profiling and metric execution have separate windows for both SQL and Mongo (`PROFILE_BUDGET_SECONDS`, `EXECUTION_BUDGET_SECONDS` in `services/insights/runner.py`). Slow Atlas sampling used to consume the shared deadline and leave every KPI `budget_exceeded`.
- "All tables" scope leaves out tables over `LARGE_TABLE_ROWS` (10M, catalog estimate) and tables the profiler never reached, when other tables were sampled; both stay selectable in the table filter.
- A column with no profile sample is never summed (name evidence alone picked `taxId`, `status`).

## Watch out
- Code that wants a trend's values must read `charts` (where `kind == "trend"`), not `key_metrics`.
- `tests/test_insights_planner_v2.py` fails if the word "SELECT" appears anywhere in `planner.py`, warning text included.
- When a public database errors, check the backend log for DNS or `MySQL server has gone away` before suspecting the planner: those were network drops during testing.

## Tried and ruled out
- Raising the time budget: the cost was a wasted join and a shared deadline, not slow queries.
