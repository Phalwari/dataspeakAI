---
title: "CSV analytics uses two-phase quick-stats, real SSE progress, shared tabular reader, and isolated target caches"
author: Phalwari
date: 2026-12-16
branch: trail_main_branch_refresh_v2
touches:
  - backend/routers/file_insights.py
  - backend/routers/files.py
  - backend/services/automl_service.py
  - backend/services/storage.py
  - src/app/pages/dashboard/CsvAnalyticsPage.render.test.tsx
  - src/app/pages/dashboard/CsvAnalyticsPage.tsx
  - tests/test_hp2_baseline_probes.py
  - backend/services/tabular_reader.py
  - docs/superpowers/specs/2026-12-16-hp2-3-csv-analytics-design.md
  - tests/test_hp2_3_csv_analytics.py
---

## Decided
- CSV Analytics now uses a two-phase load: pure-pandas quick-stats renders KPIs, column profile, and rows in < 2s (zero LLM calls), then fetch() + ReadableStream consumes /api/file-insights/stream-ml/{id} SSE events (profiling -> strategy -> charts -> automl -> insights -> complete) with Authorization: Bearer header.
- Consolidated ai_domain_strategy and ai_chart_planner into ai_domain_strategy_and_charts with a strict 15s timeout (_invoke_llm_with_timeout) and deterministic fallback, running in parallel with detect_problem_type and run_automl_pipeline.
- All 4 CSV read sites (files.py, file_insights.py quick-stats & chat, automl_service.py) share read_tabular_file() (utf-8-sig -> utf-8 -> cp1252 -> latin-1, csv.Sniffer over ,;\t|).
- Custom target_column/problem_type runs use isolated Redis cache keys and never overwrite dataset.ml_insights_cache.
- Preserved .csv-hero, .csv-canvas, .csv-tile/.csv-glass, and the 6-hue CVD-safe palette from l-eb464548, while keeping a compact header upload button and active drag-drop overlay when a dataset is open.

## Tried and ruled out
- Keeping quick-stats synchronous with 2 LLM calls or blocking on /ml-analysis/{id}: caused 2-3 minute hangs and Cloudflare/Caddy 502/504 timeouts.
- Keeping all 4 LLM calls separate with timeouts only: still paid sequential strategy -> chart-planner round-trips.

## Watch out
- Small datasets (e.g. 2 rows) produce skewness: nan in deep_profile; file_insights.py must sanitize NaN/Inf floats via _sanitize_json_payload() before returning JSON.
- Pytest tests using isolated_db share tenant_id=1, dataset_id=1 across tests, so isolate L1 cache_get/cache_set per test to prevent cross-test cache bleed.

In the code:
- backend/services/tabular_reader.py (read_tabular_file, TabularReadError)
- backend/services/automl_service.py (ai_domain_strategy_and_charts, _invoke_llm_with_timeout, _filter_leaky_and_noise_features)
- backend/routers/file_insights.py (get_quick_stats, stream_ml_analysis, _sanitize_json_payload)
- backend/routers/files.py, backend/services/storage.py (dataset_file_exists, storage_available)
- src/app/pages/dashboard/CsvAnalyticsPage.tsx
