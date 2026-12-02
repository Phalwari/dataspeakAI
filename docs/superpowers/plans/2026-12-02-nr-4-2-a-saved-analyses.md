# NR-4.2-A: Saved Analyses & Scheduled Reports Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build versioned Saved Analyses, timezone-aware Scheduled Reports with Celery idempotent execution, reproducible report snapshots with evidence links, authorized recipient delivery, run history/cancellation, and retention cleanup.

**Architecture:** Three new tenant-scoped SQLAlchemy models (`SavedAnalysis`, `AnalysisSchedule`, `AnalysisRun`) with Alembic migration `014_saved_analyses.py`, a FastAPI router (`/api/analyses`), a Celery task & scheduling service (`backend/services/analysis_scheduler.py`) reusing `send_email`, and a React dashboard page (`SavedAnalysesPage.tsx`) at `/dashboard/analyses`.

**Tech Stack:** FastAPI, SQLAlchemy 2.0, Alembic, Celery, Pydantic v2, React 18, TypeScript, Tailwind CSS v4, Vitest, Pytest.

**Spec:** [docs/plans/2026-12-02-nr-4-2-a-saved-analyses-design.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/phase_four_brainstorming/docs/plans/2026-12-02-nr-4-2-a-saved-analyses-design.md)

## Global Constraints

- Strict tenant isolation on all `SavedAnalysis`, `AnalysisSchedule`, and `AnalysisRun` queries (`tenant_id == current_user.tenant_id`).
- Private-by-default ownership (`visibility == "private"`); shared analyses only visible to explicitly listed `shared_with_user_ids_json` or tenant admins.
- Parameterized SQL only; no hardcoded secrets.
- `run_key` must be unique per scheduled occurrence to guarantee at-most-one effective report result.
- Deliveries only to explicitly authorized, verified tenant recipients; private report snapshots require authenticated access.

## Review Focus

- Cross-tenant IDOR on `/api/analyses/{id}` or `/api/analyses/runs/{run_id}/snapshot` — must return 404/403.
- Duplicate Celery execution for the same `run_key` — must short-circuit idempotently.
- Invalid or deleted `source_id` during scheduled run — must mark run failed, auto-pause schedule with `pause_reason`, and not crash worker.
- Invalid IANA timezone or cron expression — must return 422 validation error, never unhandled 500.
- Unverified or external email in `recipients_json` — must be rejected at schedule save time and skipped at delivery time.

---

### Task 1: Database Models, Migration & Pydantic Schemas (`NR-4.2-A-T01`, `T02`, `T03`)

**Files:**
- Modify: `backend/models.py`
- Create: `backend/migrations/versions/014_saved_analyses.py`
- Modify: `backend/schemas.py`
- Test: `tests/test_saved_analyses.py`

- [ ] **Step 1: Write failing model & schema tests** in `tests/test_saved_analyses.py` covering `SavedAnalysis` creation (private by default, version=1), `AnalysisSchedule` timezone/recurrence validation, and `AnalysisRun` unique `run_key` constraint.
- [ ] **Step 2: Run pytest** (`pytest tests/test_saved_analyses.py -v`) and verify it fails.
- [ ] **Step 3: Add `SavedAnalysis`, `AnalysisSchedule`, and `AnalysisRun` models** to `backend/models.py` and create `backend/migrations/versions/014_saved_analyses.py`.
- [ ] **Step 4: Add Pydantic schemas** (`SavedAnalysisCreate`, `SavedAnalysisUpdate`, `SavedAnalysisOut`, `AnalysisScheduleUpsert`, `AnalysisScheduleOut`, `AnalysisRunOut`, `SchedulePreviewOut`) to `backend/schemas.py`.
- [ ] **Step 5: Run pytest** and verify all model/schema tests pass.
- [ ] **Step 6: Commit** (`git commit -m "feat(analyses): add SavedAnalysis, AnalysisSchedule, AnalysisRun models and schemas"`).

---

### Task 2: Saved Analyses & Schedule CRUD Router (`NR-4.2-A-T01`, `T02`, `T03`, `T05`)

**Files:**
- Create: `backend/routers/analyses.py`
- Modify: `backend/main.py` (register `analyses` router)
- Test: `tests/test_saved_analyses.py`

- [ ] **Step 1: Write failing API tests** for:
  - Create/list/update/archive saved analysis (verifying `version` increments on edit and `private` visibility enforces owner-only access).
  - Cross-tenant isolation (404 on other tenant's analysis).
  - Schedule upsert + `GET /api/analyses/{id}/schedule/preview` returning next 5 run timestamps in the configured IANA timezone.
  - Rejecting unverified or non-tenant recipients with 422/400.
  - Manual `POST /api/analyses/{id}/rerun` creating an `AnalysisRun` with `snapshot_json` (versions, filters, timestamps, completeness, evidence links) and `GET /api/analyses/runs/{run_id}/snapshot`.
- [ ] **Step 2: Run pytest** and verify tests fail.
- [ ] **Step 3: Implement `backend/routers/analyses.py`** and mount it in `backend/main.py`.
- [ ] **Step 4: Run pytest** and verify all router tests pass.
- [ ] **Step 5: Commit** (`git commit -m "feat(analyses): implement /api/analyses router and schedule preview"`).

---

### Task 3: Celery Execution, Delivery, Cancellation & Retention (`NR-4.2-A-T04`, `T06`, `T07`, `T08`)

**Files:**
- Create: `backend/services/analysis_scheduler.py`
- Modify: `backend/routers/analyses.py` (add `POST /api/analyses/runs/{run_id}/cancel`)
- Test: `tests/test_saved_analyses.py`

- [ ] **Step 1: Write failing tests** for:
  - Idempotent `run_scheduled_analysis(schedule_id, run_key)` (second call with same `run_key` does not duplicate).
  - Revalidating owner/tenant access & budget before execution.
  - Auto-pausing schedule (`is_paused=True`, `pause_reason=...`) when `source_id` is invalid/deleted.
  - Delivering report summary via `send_email` only to verified, authorized recipients.
  - Cancelling a pending/running run via `POST /api/analyses/runs/{run_id}/cancel`.
  - `cleanup_expired_analysis_runs()` deleting runs past `expires_at`.
- [ ] **Step 2: Run pytest** and verify tests fail.
- [ ] **Step 3: Implement `backend/services/analysis_scheduler.py`** with Celery tasks `run_scheduled_analysis` and `cleanup_expired_analysis_runs`, plus `cancel` endpoint in `backend/routers/analyses.py`.
- [ ] **Step 4: Run pytest** and verify all tests pass.
- [ ] **Step 5: Commit** (`git commit -m "feat(analyses): add Celery scheduled execution, delivery, cancellation, and retention"`).

---

### Task 4: Frontend Saved Analyses Page & Navigation (`NR-4.2-A-T01`–`T07`)

**Files:**
- Create: `src/app/pages/dashboard/SavedAnalysesPage.tsx`
- Modify: `src/app/routes.ts`
- Modify: `src/app/components/DashboardLayout.tsx`

- [ ] **Step 1: Create `SavedAnalysesPage.tsx`** with:
  - Tabs: **My Analyses**, **Shared**, **Archived**
  - Create / Edit modal (title, description, type, source, parameters, visibility/sharing)
  - One-click **Rerun** & **Snapshot Viewer** modal (showing versions, filters, completeness, evidence links)
  - **Schedule Drawer** (timezone selector, recurrence, next-run preview, verified recipient picker, pause/resume)
  - **Run History** table with status badges and **Cancel** button for pending/running runs
- [ ] **Step 2: Register `/dashboard/analyses`** in `src/app/routes.ts` and add sidebar link in `src/app/components/DashboardLayout.tsx`.
- [ ] **Step 3: Run `npm run build`** (`cmd.exe /c "npm run build"`) and verify 0 errors.
- [ ] **Step 4: Commit** (`git commit -m "feat(ui): add SavedAnalysesPage and /dashboard/analyses route"`).
