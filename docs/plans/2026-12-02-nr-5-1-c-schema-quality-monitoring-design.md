# NR-5.1-C: Schema and Data-Quality Monitoring — Design Doc

**Date:** 2026-12-02  
**Status:** Proposed (Awaiting Approval)  
**Baseline:** `a6ced72` (`main`)  
**Approach:** Observation + Manual Pause first (with full dependency impact, stale/invalid marking, and reviewed mapping repair + revalidation)

---

## 1. Goal & Scope
Enable teams to detect source schema and data-quality changes that invalidate metrics, governed joins (`NR-5.1-B`), or saved analyses (`NR-4.2-A`), surface accurate dependency impact, and repair/revalidate affected definitions safely—without silent meaning drift.

In this first pass, monitoring **observes, records change events, marks affected definitions `stale`/`invalid`, and supports manual pause/repair/revalidation** rather than automatically pausing scheduled runs on every breach.

---

## 2. Backend Architecture

### 2.1 Data Model (`backend/models.py` + `018_schema_quality_monitoring.py`)
1. **`SourceSchemaSnapshot`**: Stores point-in-time schema & profile snapshots per `database_id` (`tenant_id`, `version`, `collected_at`, `schema_hash`, `tables_json`, `profile_json` with row counts / null rates / freshness timestamps). Never overwrites prior snapshots.
2. **`SchemaDriftEvent`**: Explicit change events comparing snapshot `N` vs `N-1` (`event_type`: `column_added`, `column_removed`, `type_changed`, `relationship_changed`, `freshness_gap`, `null_spike`, `quality_rule_breach`; `severity`: `info` | `warning` | `breaking`; `target_table`, `target_column`, `measurements_json`, `status`: `open` | `acknowledged` | `repaired`).
3. **`SourceDependency`**: Tracks dependencies from `metric_definition`, `governed_join`, and `saved_analysis` to `(database_id, table_name, column_name)` and tracks `health_status` (`healthy` | `stale` | `invalid`).
4. **`QualityRule`**: Configurable per-tenant/per-table rules (e.g., max null rate, max freshness age in hours).

### 2.2 Services & API (`backend/services/monitoring_service.py`, `backend/routers/monitoring.py`)
- **Snapshot & Diff (`POST /api/monitoring/databases/{id}/scan`)**: Uses existing catalog reflection / `sql_engine` read-only queries (respecting host validation, query budgets, and timeouts) to capture a new `SourceSchemaSnapshot`, diff against the previous snapshot, and emit `SchemaDriftEvent` records.
- **Impact Analysis (`GET /api/monitoring/events`, `GET /api/monitoring/impact`)**: Maps breaking vs. non-breaking events to `SourceDependency` records, marking affected definitions `stale` or `invalid` (harmless `column_added` stays `info`).
- **Reviewed Repair & Revalidation (`POST /api/monitoring/events/{id}/repair`, `POST /api/monitoring/events/{id}/revalidate`)**:
  - Preview affected calculations before applying a column rename/replacement mapping (never auto-applied from name similarity alone).
  - Revalidate dependent metrics/joins/analyses against the new snapshot before clearing `stale`/`invalid` status and resuming paused schedules.
  - Retain acknowledgement and repair history on `SchemaDriftEvent`.

---

## 3. Frontend Architecture (`src/app/pages/dashboard/MonitoringPage.tsx` + `/dashboard/monitoring`)
- **Database Health & Snapshots:** Trigger scan, view snapshot history & freshness/null-rate profile metrics.
- **Drift & Quality Events Feed:** Filterable by `breaking` / `warning` / `info`, showing supporting measurements and affected dependents.
- **Repair & Revalidate Drawer:** Side-by-side mapping preview for renamed/removed columns, manual pause/resume toggle for affected scheduled analyses, and one-click revalidation test.

---

## 4. Verification Plan
- **Backend (`pytest`):** `tests/test_schema_quality_monitoring.py` covering snapshot versioning, `column_removed`, `type_changed`, `relationship_changed`, `freshness_gap`, `null_spike`, non-auto-applied rename suggestions, dependency impact marking, and repair + revalidation recovery.
- **Frontend:** `npm run build` passes with 0 errors.
