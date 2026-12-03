# QA Fixes & Live Monitoring/Alerts Design (Approach B)

**Date:** 2026-12-03  
**Scope:** Resolve all confirmed risks (`R1`–`R9`) and UI/API contract gaps identified during execution of [`docs/testing/2026-12-02-recent-features-manual-test-plan.md`](../testing/2026-12-02-recent-features-manual-test-plan.md).

---

## 1. Backend & Contract Fixes

### 1.1 Governed Joins (`R1`–`R4`, `GJ-06`)
- **`backend/routers/joins.py` & `backend/services/join_service.py`:**
  - Support `status: Literal["approved", "rejected", "deprecated"]` in `JoinReviewRequest` (`deprecated` maps to `"deprecated"` / `"rejected"` consistently so `POST /api/joins/{id}/review` accepts `"deprecated"`).
  - Manual join creation (`POST /api/joins`) defaults to `status="pending_review"` (instead of auto-approving) so `GJ-06` and `GJ-07` (**Approve**) work as specified.
  - Ensure `direction` (`"left"` | `"inner"`) is respected on create and returned consistently; reject `"right"` cleanly with HTTP 422.
- **`src/app/pages/dashboard/JoinsPage.tsx`:**
  - Send `direction` instead of `join_type` on create; remove `RIGHT JOIN` (or keep only `LEFT JOIN` / `INNER JOIN` matching backend); render `join.direction` in the Type column (`R2`).
  - Align status filter values with backend (`pending_review`, `approved`, `deprecated`, `rejected`) (`R3`).
  - Render `steps` (resolved path) and `candidate_paths` (ambiguous clarification) from `POST /api/joins/resolve-path` (`R4`).

### 1.2 Live Schema Introspection & Revalidation (`R8`, `R9`, `SM-11`)
- **`backend/routers/monitoring.py` & `backend/services/monitoring_service.py`:**
  - Make `tables_json` optional in `ScanRequest`. When omitted (`tables_json is None`), introspect the live connected database via `DatabaseConnectionFactory.get_connection_url` + SQLAlchemy `inspect(engine)` (extracting tables, columns, types, nullability, and foreign keys) and run drift detection.
  - Keep existing caller-supplied `tables_json` / `profile_json` support intact so existing API tests and `A.5` scripts remain 100% compatible.
- **`src/app/pages/dashboard/MonitoringPage.tsx`:**
  - Add connection selector + **Scan Now** button (`POST /api/monitoring/databases/{id}/scan` with `{}`) (`R8`).
  - Add **Revalidate Connection** button (`POST /api/monitoring/databases/{id}/revalidate`) (`SM-11`).

### 1.3 Live KPI Alert Evaluation (`R6`, `R7`, `AL-03`, `AL-11`)
- **`backend/routers/alerts.py` & `backend/services/alert_service.py`:**
  - Make `observed_value` / `series` optional when evaluating a rule linked to a `connection_id` or `kpi_id` / `glossary_term_id` (falling back to live metric/SQL evaluation when omitted, while preserving manual `observed_value` / `series` payloads for `A.4` and preview testing).
- **`src/app/pages/dashboard/AlertsPage.tsx`:**
  - Add **Evaluate** action on rules (modal supporting both live evaluation and optional test `observed_value` / `preview` toggle) (`R6`).
  - Show explicit error toast `"Could not create alert rule"` when rule name is empty (`AL-03`).
  - Render `contributors_json` (segment, current, baseline, delta, % change) on triggered alert event cards (`AL-11`).

---

## 2. Frontend Feature & UX Fixes

### 2.1 Evidence Explorer & Chat Integration (`EV-05`, `EV-06`, `R5`)
- **`src/app/pages/dashboard/EvidenceExplorerPage.tsx`:** Display the assistant **Answer** text and **SQL Query** (when present) in the Evidence detail panel (`EV-05`).
- **`src/app/pages/dashboard/ChatPage.tsx`:** Add **Inspect Evidence** button (opening an Evidence slide-over drawer) and **Report Issue** button (opening a category/comment/correction modal calling `POST /api/feedback`) on assistant messages (`EV-06`, `R5`).

### 2.2 Saved Analyses (`SA-02`, `SA-03`, `SA-08`)
- **`src/app/pages/dashboard/SavedAnalysesPage.tsx`:**
  - Add `report_snapshot` (`Report Snapshot`) to the analysis type selector (`SA-02`).
  - Add **Edit** action on analysis cards calling `PATCH /api/analyses/{id}` (incrementing `version`) (`SA-03`).
  - Format schedule preview run timestamps using `Intl.DateTimeFormat(..., { timeZone: scheduleTimezone })` so switching `America/New_York` <-> `Asia/Karachi` visibly shifts the 5 preview times (`SA-08`).

### 2.3 Feedback & Evaluation Workspace (`FB-03`, `FB-05`, `FB-06`)
- **`src/app/pages/dashboard/FeedbackWorkspacePage.tsx`:**
  - Add detail drawer/modal on row click showing AI model, prompt version, and sources (`FB-03`).
  - Add **Triaged** and **Mark Duplicate** (selecting target feedback ID) actions (`FB-05`, `FB-06`).
  - Display redacted case previews on Eval Dataset cards (`FB-09`).

### 2.4 Enterprise Identity & Responsive Layout (`ID-17`, `ID-23`, `ID-32`, `X-04`)
- **`src/app/pages/dashboard/EnterpriseIdentityPage.tsx`:** Add `noValidate` to forms so custom validation toasts (`"Enter a SCIM token name"`, `"Schedule ID and new owner are required"`, `"Retention days must be between 7 and 3650"`) fire instead of native HTML5 tooltips.
- **`src/app/components/DashboardLayout.tsx`:** Auto-collapse the sidebar on mobile viewports (`< 768px`) with a slide-over drawer toggle so `<main>` never clips (`X-04`).

---

## 3. Verification Plan
1. Update/add backend `pytest` tests and frontend `vitest` tests for all modified contracts (`R1`–`R9`, `GJ-06`, `SM-11`).
2. Run `pytest` across all suites + `npm test && npm run build && npm run build:widget`.
3. Re-run the `browser` subagent against all previously failed/blocked test IDs to verify 100% pass.
4. Run `trail check` before finalizing.
