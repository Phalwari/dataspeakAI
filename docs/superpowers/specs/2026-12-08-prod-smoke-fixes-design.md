# Live Production Smoke-Check Fixes — Design Spec

**Date:** 2026-12-08  
**Baseline:** `efbf626` (`main`, `v1.2.3` / PR #65)  
**Scope:** 5 targeted fixes for issues discovered during the live production smoke check across `https://dataspeak-ai.vercel.app` and the 3 standalone demo websites.

## Intent & Goals
1. Fix `GET /api/alerts/events` HTTP 500 on CloudPulse (`AlertEventResponse` serialization failure).
2. Enable `allow_sql=True` widgets (NorthStar, CloudPulse) to answer natural-language SQL and MongoDB questions without requiring literal `"sql"`/`"table"` keywords, while keeping `allow_sql=False` widgets (MedVista) strictly RAG-only.
3. Fix `NaN KB` dataset size rendering in `CsvAnalyticsPage.tsx`.
4. Surface seeded Schema Snapshots (`2`) and Data Quality Rules (`3`) in `MonitoringPage.tsx`.
5. Normalize `apiBase` in `useDataSpeakWidget.ts` across all 3 demo sites so missing schemes or bare IPs fail loudly/safely.

## Non-Goals & Constraints
- Do not weaken `allow_sql=False` widget restrictions or `current_user is None` fail-closed RBAC on dashboard routes.
- Keep all widget structured queries behind `validate_widget_sql` (for SQL) / collection allowlist (for MongoDB), `mask_for_llm_egress`, and `sanitize_structured_rows`.
- Zero database schema migrations.

## Approaches Considered
- **Option A — Reuse `classify_query_route` (Selected):** Scope `classify_query_route` via an explicit `allowed_database_ids` parameter when called from `process_widget_chat` (`allow_sql=True`), routing SQL/MongoDB vs. RAG accurately.
- **Option B — Expand `db_keywords` heuristics in `widget.py` (Rejected):** Brittle and prone to misrouting FAQ/policy questions into SQL.

## Verification
- Backend pytest: `tests/test_prod_smoke_fixes.py`, `tests/test_nr5_alerts.py`, `tests/test_widget_security.py`.
- Frontend Vitest, typecheck, and build: `npm run typecheck && npm test && npm run build`.
- Demo sites build: `npm run build` in `demo-sites/{cloudpulse,northstar,medvista}`.
- `trail.cmd check`.
