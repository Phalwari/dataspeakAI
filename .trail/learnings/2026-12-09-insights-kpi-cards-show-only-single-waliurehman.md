---
title: Insights KPI cards show only single values; trend and breakdown series stay in the KPI list but are never a card value
author: Waliurehman
date: 2026-12-09
branch: fix/insights-kpi-object-values
cost: { minutes: 9, tokens: 61458 }
id: l-5bccb169
scope: repo
status: active
src: agent
touches:
  - CHANGELOG.md
  - backend/services/insights/runner.py
  - src/app/pages/dashboard/BusinessInsightsPage.test.tsx
  - src/app/pages/dashboard/BusinessInsightsPage.tsx
  - tests/test_insights_kpi_card_values.py
  - backend/services/llm_generation_service.py
  - tests/test_llm_purpose_routing.py
  - backend/routers/databases.py
  - backend/services/connection_factory.py
  - backend/services/database_connection_service.py
---

## Decided
- Trend and breakdown metrics stay in the Insights `key_metrics` list (status, reason and id are still useful there), but their `value` is always null; the series lives in `raw_value` and in `charts`.
- Every KPI now carries `kind`, and the page filters series out of the card grid by `kind`, or by an object/array value for responses from older backends that send no `kind`.
- Mongo and SQL KPIs share one number formatter (2 decimals, trailing zeros trimmed; `$` for revenue).

## Tried and ruled out
- Dropping trend/breakdown from `key_metrics` in the backend: it changes the payload other code reads (exports, cache, LLM summary input) and would not fix a page talking to an older backend; filtering in the page fixes both.

## Watch out
- The Mongo path built its own KPI dicts, separate from the SQL `_metric_payload`; it printed the raw series (shown as "[object Object]") and unrounded floats. Change both paths together.
- The page's count animation turns any value into text with `String()`, so any object value prints as "[object Object]".

In the code:
- backend/services/insights/runner.py: `_format_metric_value`, `_metric_payload`, Mongo branch of `execute_prepared_mongo_plan`
- src/app/pages/dashboard/BusinessInsightsPage.tsx: `isScalarKpi`, `baseKpis`
- tests/test_insights_kpi_card_values.py; BusinessInsightsPage.test.tsx "never prints [object Object]"
