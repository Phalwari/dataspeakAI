# Live Production Smoke-Check Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Resolve the 5 live production smoke-check findings across KPI Alerts, Widget SQL/MongoDB routing, CSV size formatting, Monitoring UI, and Demo Widget URL normalization.

**Architecture:** Fix `AlertEventResponse` + `rich_modules.py` seeding for Alerts, thread `allowed_database_ids` into `classify_query_route` for `allow_sql=True` widgets (with MongoDB support in `widget.py`), fix `formatDatasetSize` in `CsvAnalyticsPage.tsx`, wire `/api/monitoring/quality-rules` and `/api/monitoring/databases/{id}/snapshots` in `MonitoringPage.tsx`, and normalize `apiBase` in `demo-sites/*/src/hooks/useDataSpeakWidget.ts`.

**Tech Stack:** Python / FastAPI / Pydantic v2 / SQLAlchemy, React 18 / TypeScript / Vitest / Tailwind CSS v4.

**Spec:** `docs/superpowers/specs/2026-12-08-prod-smoke-fixes-design.md`

## Global Constraints
- Preserve `allow_sql=False` strict RAG-only behavior and `current_user is None` fail-closed RBAC.
- Keep all widget SQL/MongoDB outputs behind `mask_for_llm_egress` and `sanitize_structured_rows`.
- Use theme-aware Tailwind tokens in `MonitoringPage.tsx` (no hardcoded light colors).

## Review Focus
- Already-seeded production `AlertEvent` rows with string emails in `delivered_to_json` must serialize without HTTP 500.
- `allow_sql=True` widgets with `allowed_tables` must enforce table/collection allowlists on both SQL and MongoDB plans.
- `allow_sql=True` policy/FAQ questions must still route to RAG, not fail with a SQL error.
- `CsvAnalyticsPage.tsx` `formatDatasetSize` must handle string sizes (`"4.2 KB"`), numeric bytes (`4096`), numeric strings (`"4096"`), and `null`/`undefined`.
- `useDataSpeakWidget.ts` must handle missing protocol schemes and warn on bare IPv4 addresses.

---

### Task 1: Fix KPI Alerts `500` (`GET /api/alerts/events`)
**Files:** `backend/schemas.py`, `backend/scripts/ce_demo_data/rich_modules.py`, `tests/test_prod_smoke_fixes.py`
- [ ] Widen `AlertEventResponse.delivered_to_json` to `Optional[List[Union[int, str]]] = None`.
- [ ] Update `rich_modules.py` to seed `delivered_to_json=[admin_user.id]`.
- [ ] Add unit + API tests in `tests/test_prod_smoke_fixes.py`.

### Task 2: Widget Natural-Language SQL & MongoDB Routing (Option A)
**Files:** `backend/services/query_router.py`, `backend/routers/widget.py`, `tests/test_prod_smoke_fixes.py`
- [ ] Add `allowed_database_ids: Optional[List[int]] = None` to `_get_router_accessible_databases`, `auto_select_database`, and `classify_query_route`.
- [ ] Wire `classify_query_route` and MongoDB execution (`execute_mongo_query` + collection allowlist + PII masking) into `process_widget_chat` for `allow_sql=True`.
- [ ] Add tests in `tests/test_prod_smoke_fixes.py` for NL SQL routing, MongoDB routing + allowlist, `allow_sql=False` blocking, and FAQ->RAG routing.

### Task 3: Fix CSV Analytics `NaN KB` Formatting
**Files:** `src/app/pages/dashboard/CsvAnalyticsPage.tsx`, `src/app/pages/dashboard/CsvAnalyticsPage.test.ts`
- [ ] Export and use `formatDatasetSize` in `CsvAnalyticsPage.tsx`.
- [ ] Add Vitest coverage in `CsvAnalyticsPage.test.ts`.

### Task 4: Surface Quality Rules & Schema Snapshots in Monitoring UI
**Files:** `src/app/pages/dashboard/MonitoringPage.tsx`
- [ ] Fetch `/api/monitoring/quality-rules` and `/api/monitoring/databases/${selectedConnId}/snapshots` and render theme-aware cards.

### Task 5: Harden `useDataSpeakWidget.ts` Across All 3 Demo Sites
**Files:** `demo-sites/{cloudpulse,northstar,medvista}/src/hooks/useDataSpeakWidget.ts`
- [ ] Add `normalizeApiBase(raw: string): string` with scheme normalization and bare IPv4 warning.

### Task 6: Verification, Changelog & Trail Check
- [ ] Update `CHANGELOG.md` under `## [Unreleased]`.
- [ ] Run pytest, Vitest + typecheck + build, demo-site builds, and `trail.cmd check`.
