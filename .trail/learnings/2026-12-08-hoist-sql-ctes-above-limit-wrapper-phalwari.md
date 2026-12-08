---
title: "Hoist SQL CTEs above LIMIT wrapper, handle TiDB read-only, and normalize empty widget allowed_tables"
author: Phalwari
date: 2026-12-08
branch: update_trail_upstream_main
touches:
  - CHANGELOG.md
  - backend/routers/monitoring.py
  - backend/routers/widget.py
  - backend/services/citation_service.py
  - backend/services/query_router.py
  - backend/services/sql_agent.py
  - backend/services/sql_engine.py
  - src/app/pages/dashboard/MonitoringPage.tsx
  - tests/test_prod_smoke_fixes.py
  - tests/test_nr1_query_safety.py
---

## Decided
- Hoist top-level `WITH` / `WITH RECURSIVE` CTEs above the outer `SELECT * FROM (...) LIMIT` wrapper using `wrap_sql_with_limit()` in `backend/services/sql_engine.py`, and run `SQLAgent.execute_dry_run_rollback()`'s primary bounded check inside an inner savepoint (`with conn.begin_nested():`) in `backend/services/sql_agent.py`.
- Use `_apply_optional_mysql_read_only()` (per-connection capability flag on `conn_handle.info`) in `execute_safe_sql` so TiDB Cloud Serverless MySQL connections succeed while relying on fail-closed AST `validate_read_only_sql`, and keep `CONCAT_WS(..., 'ANSI_QUOTES')` aligned across `execute_safe_sql` and `execute_dry_run_rollback` (required by `test_mysql_live_connection_and_preview_with_ansi_quotes`).
- Normalize `WidgetKey.allowed_tables` (`[]` -> `None`) in `backend/routers/widget.py` so default `allow_sql=True` widgets do not wipe MongoDB catalogs.

## Tried and ruled out
- Wrapping CTE queries directly as `SELECT * FROM (WITH ... SELECT ...) AS _dataspeak_bounded_q LIMIT N`: rejected by PostgreSQL, MySQL 8, TiDB, and SQLite, and on PostgreSQL a failed first dry-run without an inner savepoint aborts the outer transaction (`InFailedSqlTransaction`).
- Unconditional `SET SESSION TRANSACTION READ ONLY;` on MySQL connections: rejected by TiDB Cloud Serverless.
- Passing `WidgetKey.allowed_tables=[]` directly to `generate_mongo_query`: `mongo_query.py` checks `if allowed_tables is not None:` and filters the catalog to `{}`.

## Watch out
- Always distinguish "unset allowlist" (`[]` or `None` -> `None`) from an explicit table/collection allowlist in widget SQL/MongoDB paths.
- Keep `max_statement_time = 10.0` and `_apply_optional_mysql_statement_timeout` intact in `sql_engine.py` (asserted by `tests/test_nr1_query_safety.py`).
