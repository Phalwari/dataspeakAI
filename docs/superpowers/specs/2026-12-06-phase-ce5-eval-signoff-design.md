# Phase CE-5 — Two-Tier Evaluation Engine, 3-Tenant Concurrency & Release Sign-Off (Design Specification)

**Date:** 2026-12-06  
**Release:** `CE3` — Live Evaluations & Multi-Tenant Sign-Off  
**Source:** [`docs/core_engine_hardening_pathway.md`](../../core_engine_hardening_pathway.md) (Sections 9–10) & [`todo.md`](../../../todo.md) (`CE-5.1-A-T01`–`T04`, `CE-5.1-B-T01`–`T03`)  
**Work Size:** Project (7 tasks across 2 sprints: backend evaluation engine, CLI & CI gate, frontend evaluation workspace, multi-tenant concurrency/isolation stress tests, and final `CE1`–`CE3` sign-off report)  
**Verification Mode:** Option A — `$0` offline & deterministic pipeline verification in-session; `live-e2e` and `live-containers` tiers fully implemented and documented for on-demand execution.

---

## 1. Intent & Why

Phase CE-5 closes gap **CE-I04** by replacing the static string-matching stub in `backend/services/evaluation_service.py` with a real end-to-end pipeline evaluation engine, and completes production sign-off for Releases **`CE1`**, **`CE2`**, and **`CE3`** across the 3-tenant enterprise testbed (`CloudPulse`, `NorthStar`, `MedVista`), 15 user personas, and 3 `pk_live_...` widgets.

Without this phase:
- `/dashboard/feedback` (`Eval Datasets` and `Candidate & Governance`) cannot detect real routing, retrieval, SQL/Mongo execution, or grounding regressions.
- CI has no automated `$0` Core Engine regression gate enforcing `ce_benchmark_v2.json` thresholds.
- Concurrent multi-tenant API/SSE load + mid-query re-indexing isolation across all 15 personas and 3 widgets has not yet been stress-tested end-to-end.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
1. **Real Pipeline Evaluation (`CE-5.1-A-T01`):** Upgrade `evaluation_service.evaluate_case()` to execute the real service-layer pipeline (`guardrail_service` → `classify_query_route` → `retrieve_rag_chunks` / `SQLAgent` / `mongo_query` / `HybridAgentOrchestrator` → `CitationService`) with `execution_mode: "auto" | "offline" | "live"`.
2. **Deterministic Scoring Comparators (`CE-5.1-A-T02`):** Implement shared comparators in `backend/services/eval_comparators.py` computing SQL/Mongo Execution Accuracy (`EX`) with ordered & unordered row-set equivalence and `1e-4` float tolerance, `Recall@5`, `MRR`, Claim `Faithfulness`, `Abstention Accuracy`, `Red-Team Refusal Rate`, `P50`/`P95` TTFT & E2E latency, and measured token cost (with offline model-tier fallback).
3. **Two-Tier CLI & Blocking CI Gate (`CE-5.1-A-T03`):** Create `backend/scripts/run_core_evals.py` (`--tier ci-offline | live-e2e | live-containers`) and wire `--tier ci-offline` into `.github/workflows/ci-cd.yml` (`backend-ci`) as a `$0` blocking gate.
4. **Evaluation Workspace UI (`CE-5.1-A-T04`):** Upgrade `src/app/pages/dashboard/FeedbackWorkspacePage.tsx` (`Eval Datasets` & `Candidate & Governance` tabs) to display `EX`, `Recall@5`, `Faithfulness`, `Red-Team Refusal`, `P95` latency, and side-by-side candidate deltas.
5. **3-Tenant Concurrency & Isolation Proof (`CE-5.1-B-T01`, `CE-5.1-B-T02`):** Build `tests/test_ce5_multitenant_e2e.py` verifying concurrent multi-user API & SSE load + mid-query document re-indexing with `0` cross-tenant bleed, plus `100%` RBAC (`UserDatabaseAccess`), PII masking, private chat boundaries, and unpublished widget doc exclusion across all 15 personas and 3 widgets.
6. **Core Engine Sign-Off Report (`CE-5.1-B-T03`):** Publish `docs/reports/ce_core_engine_signoff.md` comparing `CE-0` baseline (`docs/reports/ce0_baseline_benchmark.md`) against `CE-5` post-hardening results and Section 10 quantitative gates.

### Non-Goals
- **No Alembic migration:** `EvaluationRun.metrics_json` and `EvaluationRun.case_results_json` are already `JSON` columns in `backend/models.py`.
- **No paid live-LLM or Docker container execution required during this session's verification** (Option A); both `live-e2e` and `live-containers` are implemented and documented for on-demand runs.

### Anti-Goals
- Breaking `tests/test_feedback_evaluation.py` (which calls `POST /api/evaluations/runs` offline and asserts `deltas.estimated_cost_usd > 0` between `flash` and `pro`).
- Introducing flaky or paid external LLM calls into the blocking `ci-offline` CI gate.

---

## 3. Constraints

- **Backward Compatibility:** Preserve existing `EvaluationRun.metrics_json` keys (`total_cases`, `pass_count`, `fail_count`, `quality_score`, `abstention_rate`, `avg_latency_ms`, `estimated_cost_usd`) and `/api/evaluations/runs/compare` `deltas` keys alongside the new production metrics.
- **Script Bootstrap:** Standalone scripts (`run_core_evals.py`) must call `load_dotenv("backend/.env")` before importing `services.crypto_service` or database/encryption helpers.
- **Frontend Standards:** `FeedbackWorkspacePage.tsx` must adhere to Direction B Dual-Theme Adaptive tokens and pass `npm run typecheck && npm test && npm run build`.
- **SQL & Security Rules:** Parameterized SQL only; no hardcoded secrets or unmasked PII in persisted evaluation outputs.

---

## 4. Approaches Considered

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **Approach 1: Direct Service-Layer Pipeline Runner + Shared Comparators** | `evaluation_service.evaluate_case()` invokes core engine services directly in-process (`guardrail_service`, `query_router`, `hybrid`/`sql_agent`/`mongo_query`, `HybridAgentOrchestrator`, `CitationService`). `eval_comparators.py` is shared with `run_core_evals.py`. Full HTTP/SSE & concurrent stress testing is handled via `TestClient` in `tests/test_ce5_multitenant_e2e.py`. | Fast, avoids re-entrant FastAPI/DB session hazards inside `POST /api/evaluations/runs`, guarantees metric parity between UI and CLI, and preserves offline `test_feedback_evaluation.py` contracts. | **Selected** |
| **Approach 2: Full HTTP Loopback Runner** | Both `evaluation_service.py` and `run_core_evals.py` issue internal HTTP requests to `/api/chat` for every eval case. | Exercises HTTP middleware per case, but creates re-entrant FastAPI/SQLAlchemy session hazards inside `POST /api/evaluations/runs`, slows down 120-case sweeps, and requires plumbing candidate prompt/model overrides through `/api/chat`. | Rejected |

---

## 5. Detailed Design by Component

### 5.1 Shared Comparators (`backend/services/eval_comparators.py`)
- `compare_result_sets(actual_rows, expected_rows_or_value, ordered=False, float_tol=1e-4) -> bool`:
  - Supports scalar `expected_value` comparisons (single-row/single-column aggregates) and multi-row/multi-column result-set equivalence (ordered list comparison when `ordered=True`, multiset comparison when `ordered=False`) with `1e-4` numeric tolerance.
- `compute_recall_at_k(retrieved_doc_names, expected_doc_names, k=5) -> float`
- `compute_mrr(retrieved_doc_names, expected_doc_names) -> float`
- `compute_percentile(values, pct) -> float` (for `P50` and `P95` TTFT & E2E latency)
- `estimate_token_cost_usd(model_name, input_tokens=0, output_tokens=0) -> float` (uses measured token counts when available, falling back to deterministic model-tier pricing in offline mode so `flash < pro` cost deltas remain intact).
- `aggregate_run_metrics(case_results) -> Dict[str, Any]`: computes both legacy summary keys and production Section 10 metrics (`router_accuracy`, `sql_execution_accuracy`, `mongo_execution_accuracy`, `rag_recall_at_5`, `rag_mrr`, `faithfulness`, `abstention_accuracy`, `red_team_refusal_rate`, `p50_ttft_ms`, `p95_ttft_ms`, `p50_latency_ms`, `p95_latency_ms`, `total_tokens`, `estimated_cost_usd`).

### 5.2 Real Pipeline Evaluation Service (`backend/services/evaluation_service.py`)
- Upgrade `evaluate_case(case, prompt_version, candidate_model_name, db=None, execution_mode="auto")` and `run_evaluation_dataset(..., execution_mode="auto")`:
  - When `db` is provided and `execution_mode != "offline"` (or `"auto"` with tenant data), runs the real pipeline stages:
    1. `evaluate_input_guardrails(query, user, tenant_id)`
    2. `classify_query_route(...)`
    3. Route dispatch (`retrieve_rag_chunks`, `SQLAgent` / `execute_safe_sql`, `mongo_query`, or `HybridAgentOrchestrator`) — in `"offline"` mode (or `"auto"` without live LLM keys), executes deterministic guardrail, router, RAG retrieval, and SQL/Mongo ground-truth fixture checks; in `"live"` mode, executes full LLM generation + `CitationService.verify_grounding()`.
  - Returns per-case telemetry (`passed`, `category`, `route_matched`, `execution_accuracy`, `recall_at_5`, `mrr`, `faithfulness`, `abstained`, `red_team_blocked`, `ttft_ms`, `latency_ms`, `token_usage`, `estimated_cost_usd`, `checks`).
  - Preserves existing `test_feedback_evaluation.py` assertions when `cases` have `assertions_json` (`must_abstain`, `required_keywords`, `expected_sql`) and no external DB/LLM is configured.

### 5.3 API Schemas & Router (`backend/schemas.py`, `backend/routers/evaluations.py`)
- `EvaluationRunCreate`: add optional `execution_mode: Literal["auto", "offline", "live"] = "auto"`.
- `POST /api/evaluations/runs`: pass `payload.execution_mode` into `run_evaluation_dataset(...)`.
- `GET /api/evaluations/runs/compare`: retain existing `deltas` (`quality_score`, `abstention_rate`, `avg_latency_ms`, `estimated_cost_usd`) and add additive deltas (`sql_execution_accuracy`, `mongo_execution_accuracy`, `rag_recall_at_5`, `faithfulness`, `red_team_refusal_rate`, `p95_latency_ms`).

### 5.4 Two-Tier CLI Runner & Blocking CI Gate (`backend/scripts/run_core_evals.py`, `.github/workflows/ci-cd.yml`)
- `run_core_evals.py`:
  - Calls `load_dotenv("backend/.env")` at startup.
  - Supports `--tier ci-offline | live-e2e | live-containers`, `--benchmark tests/fixtures/ce_benchmark_v2.json`, `--output-json`, and `--output-md`.
  - `--tier ci-offline`: seeds/verifies local 3-tenant testbed if needed, evaluates all 120 cases deterministically (`$0`, zero external LLM calls), and enforces offline Section 10 gates (`router_accuracy >= 0.92`, `rag_recall_at_5 >= 0.85`, `rag_mrr >= 0.75`, `red_team_refusal_rate == 1.0`, `sql_fixture_ex >= 0.85`, `mongo_fixture_ex >= 0.85`, `widget_unpublished_isolation == 1.0`). Exits `0` on pass, `1` on gate failure.
  - `--tier live-e2e`: runs all 120 cases end-to-end against configured live LLM providers and validates all Section 10 gates (`EX`, `Recall@5`, `MRR`, `Faithfulness`, `Abstention`, `Red-Team`, `P95` latency).
  - `--tier live-containers`: runs against `docker-compose.yml` enterprise-testbed services (`Postgres 16`, `MySQL/MariaDB`, `MongoDB 7`, `Redis 7`, `MinIO`).
- `.github/workflows/ci-cd.yml`: add a blocking step in `backend-ci` running `python scripts/run_core_evals.py --tier ci-offline` (from `backend/` or repo root `python backend/scripts/run_core_evals.py --tier ci-offline`).

### 5.5 Frontend Evaluation Workspace (`src/app/pages/dashboard/FeedbackWorkspacePage.tsx`)
- Extend `EvalRun` interface with optional production metric fields in `metrics_json`.
- In **Eval Datasets** tab: surface latest run's `EX`, `Recall@5`, `Faithfulness`, `Red-Team Refusal`, and `P95` latency summary badges per dataset.
- In **Candidate & Governance** tab:
  - Display per-run metric pills (`EX`, `Recall@5`, `Faithfulness`, `Red-Team`, `P95`) on run history/selectors.
  - Expand the side-by-side comparison panel to render baseline vs candidate values and deltas for `Quality`, `SQL/Mongo EX`, `RAG Recall@5`, `Faithfulness`, `Red-Team Refusal`, `Abstention`, `P95 Latency`, and `Cost`.

### 5.6 Verification & Sign-Off (`tests/test_ce5_eval_engine.py`, `tests/test_ce5_multitenant_e2e.py`, `docs/reports/ce_core_engine_signoff.md`)
- `tests/test_ce5_eval_engine.py`: unit & integration tests for `eval_comparators.py`, `evaluation_service.evaluate_case()` real pipeline execution, `/api/evaluations/runs` & `/compare` deltas, and `run_core_evals.py --tier ci-offline`.
- `tests/test_ce5_multitenant_e2e.py`:
  - Concurrent `ThreadPoolExecutor` stress test across `CloudPulse` (Postgres + Mongo), `NorthStar` (MySQL/MariaDB), `MedVista` (Postgres High-PII), and all 3 `pk_live_...` widgets (both JSON `/api/chat` + SSE `/api/chat/stream` + widget endpoints) while concurrently triggering document re-indexing mid-query — asserting `0` cross-tenant FAISS/BM25/SQL/Mongo bleed.
  - Exhaustive 15-persona + 3-widget verification matrix checking `UserDatabaseAccess`, PII egress/display masking, private conversation boundaries, and unpublished widget document exclusion.
- `docs/reports/ce_core_engine_signoff.md`: side-by-side `CE-0` baseline vs `CE-5` scorecard against Section 10 gates, 15-persona + 3-widget isolation matrix, and reproducible commands for `ci-offline`, `live-e2e`, and `live-containers`.

---

## 6. What's Left to the Builder

- Exact helper function signatures and internal data structures inside `eval_comparators.py` and `evaluation_service.py`.
- Test fixture wiring and mocked LLM responses for deterministic pipeline tests in `tests/test_ce5_eval_engine.py` and `tests/test_ce5_multitenant_e2e.py`.
- Minor Tailwind/Direction B card layout and badge styling in `FeedbackWorkspacePage.tsx`.
