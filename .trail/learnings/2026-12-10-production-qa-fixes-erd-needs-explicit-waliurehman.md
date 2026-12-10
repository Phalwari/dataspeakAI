---
title: "Production QA fixes: ERD needs explicit driver, grounding compares numbers by value, timeouts fall back to lexical, CSV avg means mean"
author: Waliurehman
date: 2026-12-10
branch: fix/qa-report-2026-12-10
cost: { minutes: 104, tokens: 369599 }
id: l-57e95c22
scope: repo
status: active
src: agent
touches:
  - report.md
  - backend/scripts/remediate_qa_2026_12_10.py
  - backend/services/erd_service.py
  - backend/services/citation_service.py
  - backend/services/automl_service.py
  - backend/services/analysis_scheduler.py
  - backend/scripts/ce_demo_data/rich_modules.py
---

## Decided
- The ERD must name the database driver explicitly (postgresql+psycopg2, mysql+pymysql). SQLAlchemy 2.1 maps a bare postgresql:// URL to psycopg 3, which isn't installed, so the ERD returned 502 while every other path worked.
- Grounding compares numbers by value, not by substring. SQL SUM over REAL/DOUBLE returns 52831.149999999994, the answer says 52,831.15, and the substring check marked correct rows as contradicted, then withheld them.
- A grounding timeout falls back to the lexical check instead of returning "unverified". The 1.5 s deadline was too short for CPU embeddings, and every "unverified" answer was captured as a false Knowledge Gap.
- CSV Analytics chart plans from the LLM use "avg"; the aggregator only knew "mean", so it fell back to "sum" and churn counts were shown as rates. A 0/1 target column always uses mean.
- Saved-analysis parameters_json holds a definition ({sql, database_id} or {metrics:[{target_ref, aggregation}]}) and runs on every rerun. It never holds results.

## Tried and ruled out
- Routing ERD URLs through DatabaseConnectionFactory.get_connection_url: it does a DNS lookup (unreachable host becomes 400, not 502) and passes bare postgresql:// strings through unchanged.
- Letting the public /api/widget/session handshake accept Origin "null", or adding "null" to a key allowlist, so the sandboxed preview can sign in: any page can send a null origin (sandboxed iframes, data: URLs), so this would bypass every allowlist. M9 was fixed the other way (2026-12-10): the preview iframe has no allow-same-origin and gets a session from the authenticated POST /api/keys/widget/{id}/preview-session. That token has preview: true and is bound to origin "null", and is_session_origin_allowed() (widget_session_service.py) accepts it only from that origin. Any new route that re-checks the origin of a session token must use that helper, or the preview breaks.

## Watch out
- Postgres has no ROUND(double precision, int). Seeded or glossary SQL must use ROUND(CAST(x AS NUMERIC), n).
- The metadata catalog stores Postgres tables under schema "public", not the database name. Use the shared default-schema helper.
- CSV Analytics results are cached for 24 h in the dataset row and Redis. Clear them after changing the aggregation logic.

In the code: backend/services/erd_service.py (default_schema_for, URL building), backend/services/citation_service.py (_numbers_match, _lexical_grounding, GROUNDING_DEADLINE_SECONDS), backend/services/automl_service.py (resolve_chart_aggregation), backend/services/analysis_scheduler.py (build_analysis_snapshot), backend/scripts/remediate_qa_2026_12_10.py (fixes existing rows; dry run by default).
