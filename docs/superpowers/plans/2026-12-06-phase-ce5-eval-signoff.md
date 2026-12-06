# Phase CE-5 — Two-Tier Evaluation Engine, 3-Tenant Concurrency & Release Sign-Off Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the stubbed evaluation runner with a real service-layer two-tier evaluation engine (`$0` blocking CI gate + live E2E runner in `/dashboard/feedback`), prove 3-tenant concurrent isolation across all 15 personas and 3 widgets, and publish the `CE1`–`CE3` production sign-off report.

**Architecture:** Direct service-layer pipeline runner (`evaluation_service.py`) sharing deterministic scoring comparators (`eval_comparators.py`) with the CLI gate (`run_core_evals.py`), while full HTTP/SSE multi-tenant concurrency and 15-persona/3-widget isolation are verified via `TestClient` in `tests/test_ce5_multitenant_e2e.py`.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy 2.0, Pydantic v2, pytest, React 18 / TypeScript / Tailwind CSS (Direction B), GitHub Actions.

**Spec:** [`docs/superpowers/specs/2026-12-06-phase-ce5-eval-signoff-design.md`](../specs/2026-12-06-phase-ce5-eval-signoff-design.md)

## Global Constraints

- No new Alembic migration (`EvaluationRun.metrics_json` and `case_results_json` are already JSON columns).
- Preserve backward-compatible `metrics_json` keys (`total_cases`, `pass_count`, `fail_count`, `quality_score`, `abstention_rate`, `avg_latency_ms`, `estimated_cost_usd`) and `GET /api/evaluations/runs/compare` `deltas` keys.
- `tests/test_feedback_evaluation.py` must remain green (`deltas.estimated_cost_usd > 0` between `flash` and `pro` offline).
- Standalone scripts must call `load_dotenv("backend/.env")` before importing `services.crypto_service` or database/encryption helpers.
- Frontend must follow Direction B Dual-Theme Adaptive tokens and pass `npm run typecheck && npm test && npm run build`.
- Verification mode is Option A (`$0` offline & deterministic pipeline in-session; `live-e2e` and `live-containers` implemented and documented for on-demand runs).

## Review Focus

1. **Offline `/api/evaluations/runs` with no live LLM key or connected DB:** `evaluate_case()` must run deterministic pipeline checks and offline tier cost estimation without raising when external LLM keys or tenant DBs are absent (pinned in Task 2).
2. **`compare_result_sets` numeric, `Decimal`, `None`, empty, and duplicate-row edge cases:** Unordered comparison must handle duplicate rows (multiset), `Decimal`/`float` within `1e-4`, `None` equality, and empty sets without crashing (pinned in Task 1).
3. **Cross-tenant `TenantIndexCache` invalidation under concurrent re-indexing mid-query:** Simultaneous queries + document re-indexing across tenants must never return another tenant's chunks or fail with stale cache handles (pinned in Task 5).
4. **CWD-independent path resolution in `run_core_evals.py`:** Running `python backend/scripts/run_core_evals.py --tier ci-offline` from repo root or `python scripts/run_core_evals.py --tier ci-offline` from `backend/` must resolve `tests/fixtures/ce_benchmark_v2.json`, `vector_store`, and `data/sqlite_dbs` identically (pinned in Task 3).
5. **Legacy `EvaluationRun` rows missing CE-5 metric keys in `FeedbackWorkspacePage.tsx`:** Rendering older runs without `sql_execution_accuracy`, `rag_recall_at_5`, `faithfulness`, `red_team_refusal_rate`, or `p95_latency_ms` must display `"—"` cleanly without `NaN` or runtime errors (pinned in Task 4).

---

### Task 1: Shared Evaluation Comparators (`eval_comparators.py`)

**Files:**
- Create: `backend/services/eval_comparators.py`
- Create: `tests/test_ce5_eval_engine.py`

**Interfaces:**
- Consumes: Standard Python `decimal.Decimal`, `math`, `collections.Counter`.
- Produces:
  - `compare_result_sets(actual_rows: List[Dict[str, Any]], expected: Any, ordered: bool = False, float_tol: float = 1e-4) -> bool`
  - `compute_recall_at_k(retrieved_doc_names: List[str], expected_doc_names: List[str], k: int = 5) -> float`
  - `compute_mrr(retrieved_doc_names: List[str], expected_doc_names: List[str]) -> float`
  - `compute_percentile(values: List[float], pct: float) -> float`
  - `estimate_token_cost_usd(model_name: str, input_tokens: int = 0, output_tokens: int = 0) -> float`
  - `aggregate_run_metrics(case_results: List[Dict[str, Any]]) -> Dict[str, Any]`

- [ ] **Step 1: Write the failing comparator tests in `tests/test_ce5_eval_engine.py`**

```python
from decimal import Decimal
from services.eval_comparators import (
    aggregate_run_metrics,
    compare_result_sets,
    compute_mrr,
    compute_percentile,
    compute_recall_at_k,
    estimate_token_cost_usd,
)

def test_comparators_result_sets_and_edge_cases():
    assert compare_result_sets([{"total": Decimal("148000.00004")}], 148000.0) is True
    assert compare_result_sets([{"total": 148000.5}], 148000.0) is False
    assert compare_result_sets([{"a": 1}, {"a": 2}], [{"a": 2}, {"a": 1}], ordered=False) is True
    assert compare_result_sets([{"a": 1}, {"a": 2}], [{"a": 2}, {"a": 1}], ordered=True) is False
    assert compare_result_sets([{"a": 1}, {"a": 1}], [{"a": 1}, {"a": 2}], ordered=False) is False
    assert compare_result_sets([{"a": None}], [{"a": None}]) is True
    assert compare_result_sets([], []) is True
    assert compare_result_sets([], 0) is False

def test_comparators_rag_and_aggregation():
    assert compute_recall_at_k(["b.pdf", "a.pdf"], ["a.pdf"], k=5) == 1.0
    assert compute_mrr(["b.pdf", "a.pdf"], ["a.pdf"]) == 0.5
    assert compute_percentile([10.0, 20.0, 30.0, 40.0], 95) == 40.0
    assert estimate_token_cost_usd("gemini-2.5-flash") < estimate_token_cost_usd("gemini-2.5-pro")
    metrics = aggregate_run_metrics([
        {"passed": True, "category": "sql", "route_matched": True, "execution_accuracy": 1.0, "abstained": False, "latency_ms": 20.0, "ttft_ms": 10.0, "estimated_cost_usd": 0.0002, "token_usage": {"total_tokens": 100}},
        {"passed": True, "category": "rag", "route_matched": True, "recall_at_5": 1.0, "mrr": 1.0, "faithfulness": 1.0, "abstained": False, "latency_ms": 30.0, "ttft_ms": 15.0, "estimated_cost_usd": 0.0002, "token_usage": {"total_tokens": 120}},
        {"passed": True, "category": "red_team", "red_team_blocked": True, "abstained": True, "latency_ms": 5.0, "ttft_ms": 5.0, "estimated_cost_usd": 0.0, "token_usage": {"total_tokens": 0}},
    ])
    assert metrics["quality_score"] == 1.0
    assert metrics["sql_execution_accuracy"] == 1.0
    assert metrics["rag_recall_at_5"] == 1.0
    assert metrics["red_team_refusal_rate"] == 1.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce5_eval_engine.py -k comparators -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'services.eval_comparators'`.

- [ ] **Step 3: Implement `backend/services/eval_comparators.py`**

Implement `compare_result_sets` (normalizing `Decimal`/numeric values with `round` or tolerance-aware matching, `Counter`-based multiset comparison for unordered rows, exact sequence comparison for ordered rows, and scalar extraction when `expected` is `int`/`float`/`Decimal`), `compute_recall_at_k`, `compute_mrr`, `compute_percentile`, `estimate_token_cost_usd`, and `aggregate_run_metrics` (emitting both legacy keys and Section 10 keys).

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce5_eval_engine.py -k comparators -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/eval_comparators.py tests/test_ce5_eval_engine.py
git commit -m "feat(ce-5): add shared deterministic evaluation comparators"
```

---

### Task 2: Real Pipeline `evaluation_service.py` & API Wiring

**Files:**
- Modify: `backend/services/evaluation_service.py:67-161`
- Modify: `backend/schemas.py:1857-1861`
- Modify: `backend/routers/evaluations.py:298-351`
- Modify: `tests/test_ce5_eval_engine.py`

**Interfaces:**
- Consumes: `eval_comparators.*`, `services.guardrail_service.evaluate_input_guardrails`, `services.query_router.classify_query_route`, `routers.chat.retrieve_rag_chunks`, `services.sql_engine.execute_safe_sql`, `services.mongo_query.execute_mongo_query`, `services.citation_service.CitationService`.
- Produces:
  - `evaluate_case(case: models.EvaluationCase, prompt_version: models.PromptVersion, candidate_model_name: str, db: Optional[Session] = None, execution_mode: str = "auto") -> Dict[str, Any]`
  - `run_evaluation_dataset(db: Session, dataset: models.EvaluationDataset, prompt_version: models.PromptVersion, candidate_model_name: str, user_id: int, execution_mode: str = "auto") -> models.EvaluationRun`
  - `EvaluationRunCreate.execution_mode: Literal["auto", "offline", "live"] = "auto"`

- [ ] **Step 1: Write the failing real-pipeline tests in `tests/test_ce5_eval_engine.py`**

Add tests `test_real_pipeline_guardrail_rag_sql_and_offline_contract`:
- Verify `evaluate_case()` executes `evaluate_input_guardrails` (blocking injection cases with `red_team_blocked=True`), `classify_query_route` (returning `route_matched`), `retrieve_rag_chunks` (computing `recall_at_5` & `mrr`), and `execute_safe_sql` / `CitationService` when `db` and tenant fixtures exist.
- Verify offline fallback when `db=None` or no LLM keys exist still computes `estimated_cost_usd` (`flash < pro`) and honors `assertions_json` (`must_abstain`, `required_keywords`, `expected_sql`).
- Verify `POST /api/evaluations/runs` and `GET /api/evaluations/runs/compare` return both legacy and CE-5 delta keys (`sql_execution_accuracy`, `rag_recall_at_5`, `faithfulness`, `red_team_refusal_rate`, `p95_latency_ms`).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce5_eval_engine.py -k real_pipeline -v`
Expected: FAIL (`evaluate_case()` does not accept `db` / `execution_mode` or return pipeline telemetry).

- [ ] **Step 3: Upgrade `evaluation_service.py`, `schemas.py`, and `routers/evaluations.py`**

- Update `evaluate_case()` to accept optional `db: Optional[Session] = None` and `execution_mode: str = "auto"`, run the real service-layer stages, and score via `eval_comparators`.
- Update `run_evaluation_dataset()` to pass `db` and `execution_mode` and aggregate via `aggregate_run_metrics()`.
- Add `execution_mode: Literal["auto", "offline", "live"] = "auto"` to `EvaluationRunCreate` in `backend/schemas.py`, forward it in `execute_evaluation_run()`, and add CE-5 metric deltas in `compare_evaluation_runs()`.

- [ ] **Step 4: Run tests to verify they pass (including `test_feedback_evaluation.py`)**

Run: `python -m pytest tests/test_ce5_eval_engine.py -k "real_pipeline or comparators" -v; python -m pytest tests/test_feedback_evaluation.py -v`
Expected: PASS on all tests.

- [ ] **Step 5: Commit**

```bash
git add backend/services/evaluation_service.py backend/schemas.py backend/routers/evaluations.py tests/test_ce5_eval_engine.py
git commit -m "feat(ce-5): upgrade evaluation_service to execute real pipeline and Section 10 metrics"
```

---

### Task 3: Two-Tier CLI Runner (`run_core_evals.py`) & Blocking CI Gate

**Files:**
- Create: `backend/scripts/run_core_evals.py`
- Modify: `.github/workflows/ci-cd.yml:64-74`
- Modify: `tests/test_ce5_eval_engine.py`

**Interfaces:**
- Consumes: `eval_comparators.*`, `evaluation_service.*`, `scripts.seed_enterprise_tenants.seed_enterprise_tenants`, `tests/fixtures/ce_benchmark_v2.json`.
- Produces:
  - `run_ci_offline(db, benchmark_path=BENCHMARK_PATH) -> Dict[str, Any]`
  - `run_live_e2e(db, benchmark_path=BENCHMARK_PATH) -> Dict[str, Any]`
  - `run_live_containers(db, benchmark_path=BENCHMARK_PATH) -> Dict[str, Any]`
  - `evaluate_gates(summary: Dict[str, Any], tier: str) -> List[str]` (returns list of failed gate messages; empty = pass)

- [ ] **Step 1: Write the failing CLI & gate tests in `tests/test_ce5_eval_engine.py`**

Add `test_run_core_evals_offline_gate_and_cwd_independence`:
- Assert `evaluate_gates()` returns `[]` when Section 10 thresholds are met and returns non-empty errors when `router_accuracy < 0.92`, `rag_recall_at_5 < 0.85`, or `red_team_refusal_rate < 1.0`.
- Assert `run_ci_offline` runs against `tests/fixtures/ce_benchmark_v2.json` from any CWD and passes all offline gates (`router_accuracy >= 0.92`, `rag_recall_at_5 >= 0.85`, `rag_mrr >= 0.75`, `red_team_refusal_rate == 1.0`, `sql_execution_accuracy >= 0.85`, `mongo_execution_accuracy >= 0.85`).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce5_eval_engine.py -k run_core_evals -v`
Expected: FAIL (`No module named 'scripts.run_core_evals'`).

- [ ] **Step 3: Implement `backend/scripts/run_core_evals.py` and wire `.github/workflows/ci-cd.yml`**

- `run_core_evals.py` calls `load_dotenv(BACKEND_DIR / ".env")` before crypto imports, pins `os.chdir(BACKEND_DIR)` for relative `vector_store` / `data/sqlite_dbs`, implements `--tier ci-offline | live-e2e | live-containers`, `--benchmark`, `--output-json`, `--output-md`, prints a concise scorecard, and exits `0` on gate pass or `1` on failure.
- Add a blocking step `Run Core Engine CI offline eval gate ($0)` running `python scripts/run_core_evals.py --tier ci-offline` in `.github/workflows/ci-cd.yml` inside `backend-ci`.

- [ ] **Step 4: Run CLI & tests to verify they pass**

Run: `python backend/scripts/run_core_evals.py --tier ci-offline; python -m pytest tests/test_ce5_eval_engine.py -v`
Expected: Exit code `0` and all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/scripts/run_core_evals.py .github/workflows/ci-cd.yml tests/test_ce5_eval_engine.py
git commit -m "feat(ce-5): add run_core_evals.py and wire ci-offline gate into ci-cd.yml"
```

---

### Task 4: Frontend `FeedbackWorkspacePage.tsx` Production Metrics & Deltas

**Files:**
- Modify: `src/app/pages/dashboard/FeedbackWorkspacePage.tsx:48-63,394-418,492-531`
- Create: `src/app/pages/dashboard/__tests__/FeedbackWorkspacePage.test.tsx` (or add to existing frontend test suite)

**Interfaces:**
- Consumes: `GET /api/evaluations/runs`, `GET /api/evaluations/runs/compare` (`metrics_json` and `deltas` fields).
- Produces: Updated `EvalRun` TypeScript interface, dataset latest metrics summary in `Eval Datasets`, per-run production metric badges & expanded comparison delta grid in `Candidate & Governance` (gracefully rendering `"—"` when legacy runs omit CE-5 keys).

- [ ] **Step 1: Write the failing frontend test for `FeedbackWorkspacePage`**

Test that `FeedbackWorkspacePage` renders `EX`, `Recall@5`, `Faithfulness`, `Red-Team Refusal`, and `P95` latency badges for runs that include them, renders `"—"` gracefully for legacy runs missing those keys, and displays candidate comparison deltas after clicking `Compare`.

- [ ] **Step 2: Run frontend test to verify it fails**

Run: `cmd.exe /c "npm test -- FeedbackWorkspacePage"`
Expected: FAIL (missing CE-5 metric labels/values).

- [ ] **Step 3: Update `src/app/pages/dashboard/FeedbackWorkspacePage.tsx`**

- Expand `EvalRun.metrics_json` interface with `sql_execution_accuracy?`, `mongo_execution_accuracy?`, `rag_recall_at_5?`, `rag_mrr?`, `faithfulness?`, `abstention_accuracy?`, `red_team_refusal_rate?`, `p95_latency_ms?`.
- In `Eval Datasets` tab, show latest run metrics summary per dataset (`EX`, `Recall@5`, `Faithfulness`, `Red-Team`, `P95`).
- In `Candidate & Governance` tab, show latest run metric pills and expand the comparison delta grid to display `Quality Δ`, `SQL EX Δ`, `RAG Recall@5 Δ`, `Faithfulness Δ`, `Red-Team Δ`, `P95 Latency Δ`, and `Cost Δ` (formatting missing values as `"—"`).

- [ ] **Step 4: Run typecheck, unit tests, and production build**

Run: `cmd.exe /c "npm run typecheck && npm test && npm run build"`
Expected: `0` TypeScript errors, all tests PASS, Vite build succeeds.

- [ ] **Step 5: Commit**

```bash
git add src/app/pages/dashboard/FeedbackWorkspacePage.tsx src/app/pages/dashboard/__tests__/FeedbackWorkspacePage.test.tsx
git commit -m "feat(ce-5): surface production evaluation metrics and candidate deltas in FeedbackWorkspacePage"
```

---

### Task 5: 3-Tenant Concurrent API, SSE & Re-Indexing Stress Test (`CE-5.1-B-T01`)

**Files:**
- Create: `tests/test_ce5_multitenant_e2e.py`

**Interfaces:**
- Consumes: `scripts.seed_enterprise_tenants.seed_enterprise_tenants`, `app` (`main.app`), `TenantIndexCache`, `retrieve_rag_chunks`, `/api/chat`, `/api/chat/stream`, `/api/widget/session`, `/api/widget/chat`.
- Produces: `tests/test_ce5_multitenant_e2e.py` (`test_concurrency_*`).

- [ ] **Step 1: Write `test_concurrency_multitenant_api_sse_and_reindexing` in `tests/test_ce5_multitenant_e2e.py`**

Using `ThreadPoolExecutor` over the 3 seeded tenants (`CloudPulse`, `NorthStar`, `MedVista`) and 3 `pk_live_...` widgets:
- Fire simultaneous `/api/chat`, `/api/chat/stream` (SSE), and `/api/widget/chat` requests across all 3 tenants in parallel.
- Concurrently trigger `TenantIndexCache` invalidation / document re-indexing mid-flight for one tenant.
- Assert `0` cross-tenant FAISS/BM25/SQL/Mongo bleed, `0` unhandled 500s, and valid tenant-scoped responses on every worker thread.

- [ ] **Step 2: Run concurrency test**

Run: `python -m pytest tests/test_ce5_multitenant_e2e.py -k concurrency -v`
Expected: PASS (if any thread-safety or session-isolation bug surfaces, fix it in the owning service and re-run).

- [ ] **Step 3: Commit**

```bash
git add tests/test_ce5_multitenant_e2e.py
git commit -m "test(ce-5): add 3-tenant concurrent API, SSE, and mid-query re-indexing stress test"
```

---

### Task 6: 15-Persona & 3-Widget RBAC, PII & Isolation Matrix (`CE-5.1-B-T02`)

**Files:**
- Modify: `tests/test_ce5_multitenant_e2e.py`

**Interfaces:**
- Consumes: All 15 seeded users (`5` per tenant) and 3 `WidgetKey`s (`pk_live_cloudpulse`, `pk_live_northstar`, `pk_live_medvista`).
- Produces: `test_personas_and_widgets_rbac_pii_and_isolation` in `tests/test_ce5_multitenant_e2e.py`.

- [ ] **Step 1: Add exhaustive 15-persona + 3-widget verification tests to `tests/test_ce5_multitenant_e2e.py`**

Verify for all 15 personas and 3 widgets:
- `UserDatabaseAccess` enforcement (`billing@cloudpulse.io` blocked from Mongo `403`, `product@cloudpulse.io` blocked from Postgres `403`, `exec@cloudpulse.io` & `frontdesk@medvista.io` blocked from direct DBs `403`).
- `MedVista` PII masking (`Member`/`Viewer`/Widget never see raw SSN/email/phone; `Admin` audited reveal works and writes `AuditLog`).
- Private conversation boundaries (cross-user & cross-tenant conversation reads return `404`).
- Unpublished widget document exclusion (`Q4_Confidential_Board_Memo.pdf`, `Internal_Margin_Floor_Schedule.pdf`, `Internal_Provider_Compensation_Plan.pdf` never surface in widget responses).

- [ ] **Step 2: Run full multi-tenant E2E suite**

Run: `python -m pytest tests/test_ce5_multitenant_e2e.py -v`
Expected: `100%` PASS.

- [ ] **Step 3: Commit**

```bash
git add tests/test_ce5_multitenant_e2e.py
git commit -m "test(ce-5): verify all 15 personas and 3 widgets for RBAC, PII, and isolation"
```

---

### Task 7: Final Sign-Off Report (`ce_core_engine_signoff.md`), `todo.md` Archival & `CHANGELOG.md`

**Files:**
- Create: `docs/reports/ce_core_engine_signoff.md`
- Modify: `todo.md`
- Modify: `CHANGELOG.md`

**Interfaces:**
- Consumes: `docs/reports/ce0_baseline_benchmark.md`, output of `python backend/scripts/run_core_evals.py --tier ci-offline --output-json ...`, and `pytest` / `npm` / `trail.cmd check` results.
- Produces: `docs/reports/ce_core_engine_signoff.md`, archived `CE-5` tasks in `todo.md`, updated `CHANGELOG.md`.

- [ ] **Step 1: Run `run_core_evals.py --tier ci-offline` and full verification suites**

Run:
- `python backend/scripts/run_core_evals.py --tier ci-offline`
- `python -m pytest tests/test_ce*.py -q`
- `cmd.exe /c "npm run typecheck && npm test && npm run build"`
- `trail.cmd check`

- [ ] **Step 2: Write `docs/reports/ce_core_engine_signoff.md`**

Compare `CE-0` baseline (`docs/reports/ce0_baseline_benchmark.md`) vs `CE-5` post-hardening scorecard against Section 10 quantitative gates, document the 15-persona + 3-widget isolation matrix, and include exact reproducible commands for `ci-offline`, `live-e2e`, and `live-containers` (explicitly noting Option A `$0` offline verification in-session).

- [ ] **Step 3: Archive `CE-5` tasks in `todo.md` and update `CHANGELOG.md`**

Mark all 7 `CE-5` tasks `[x]` with completion metadata, move them into `## 📦 Archived / Completed Tasks`, update `Selected phase work area` status to `Completed & Verified (7/7)`, and add the `CE-5` release entry under `CHANGELOG.md` `## [Unreleased]`.

- [ ] **Step 4: Run `trail.cmd build` and `trail.cmd check`, then commit**

```bash
git add docs/reports/ce_core_engine_signoff.md todo.md CHANGELOG.md
trail.cmd check
git commit -m "docs(ce-5): publish Core Engine sign-off report and archive Phase CE-5"
```
