# NR-4.2-A: Saved Analyses & Scheduled Reports — Design Doc

**Date:** 2026-12-02
**Phase:** NR2 / Phase NR-4 (`NR-4.2-A-T01` through `NR-4.2-A-T08`)
**Status:** Approved

---

## 1. Overview
Provide analysts with versioned, reusable **Saved Analyses** (referencing query templates, metric recipes, dashboards, or RAG queries) and **Scheduled Reports** backed by Celery, timezone-aware scheduling, idempotent run keys, reproducible snapshots with evidence links, and authorized recipient delivery.

## 2. Data Model (`backend/migrations/versions/014_saved_analyses.py`)
- **`SavedAnalysis` (`saved_analyses`)**:
  - `id`, `tenant_id`, `owner_id`
  - `title`, `description`, `analysis_type` (`query_template` | `metric_recipe` | `dashboard` | `rag_query`), `source_id`, `parameters_json`
  - `version` (integer, incremented on definition edit)
  - `visibility` (`private` | `shared`, default `private`), `shared_with_user_ids_json`
  - `is_archived` (boolean, default `False`), `created_at`, `updated_at`
- **`AnalysisSchedule` (`analysis_schedules`)**:
  - `id`, `analysis_id`, `tenant_id`, `owner_id`
  - `timezone` (IANA string, e.g. `UTC`), `recurrence` (`daily` | `weekly` | `monthly` | `cron`), `cron_expression` (nullable)
  - `recipients_json` (list of verified tenant user IDs/emails)
  - `is_paused`, `pause_reason`, `next_run_at`, `last_run_at`, `retention_days` (default `90`)
- **`AnalysisRun` (`analysis_runs`)**:
  - `id`, `analysis_id`, `schedule_id` (nullable), `tenant_id`
  - `run_key` (unique string for idempotent scheduled execution)
  - `status` (`pending` | `running` | `completed` | `failed` | `cancelled`)
  - `snapshot_json` (metric/source versions, filters, timestamps, completeness, evidence links)
  - `failure_reason`, `retry_count`, `token_usage`, `started_at`, `completed_at`, `expires_at`

## 3. Backend API (`backend/routers/analyses.py`)
- `GET /api/analyses` — list tenant-scoped analyses (filterable by `mine`, `shared`, `archived`)
- `POST /api/analyses` — create saved analysis (private by default)
- `PUT /api/analyses/{id}` — update definition (increments `version`) & sharing
- `POST /api/analyses/{id}/archive` — archive/unarchive
- `POST /api/analyses/{id}/rerun` — manual execution & snapshot creation
- `PUT /api/analyses/{id}/schedule` / `DELETE /api/analyses/{id}/schedule` — manage schedule
- `GET /api/analyses/{id}/schedule/preview` — preview next N run times in configured timezone
- `POST /api/analyses/{id}/schedule/pause` & `/resume`
- `GET /api/analyses/{id}/runs` — run history
- `POST /api/analyses/runs/{run_id}/cancel` — cancel pending/running run
- `GET /api/analyses/runs/{run_id}/snapshot` — authenticated snapshot retrieval

## 4. Celery & Delivery (`backend/services/analysis_scheduler.py`)
- `run_scheduled_analysis(schedule_id, run_key)`: idempotent on `run_key`, revalidates owner/tenant access & budget, captures snapshot, emails only verified/authorized recipients via `send_email`, and auto-pauses schedule on invalid/deleted source.
- `cleanup_expired_analysis_runs()`: purges expired snapshots per `retention_days`.

## 5. Frontend (`src/app/pages/dashboard/SavedAnalysesPage.tsx`)
- Route `/dashboard/analyses` + sidebar nav item.
- Tabs: **My Analyses**, **Shared**, **Archived**.
- Create/Edit modal, one-click **Rerun** & **Snapshot Viewer** (with evidence links), **Schedule Drawer** (timezone, recurrence, next-run preview, recipients, pause/resume), and **Run History** table.
