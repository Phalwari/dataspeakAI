# Phase HP2-3 — Instant & Streaming CSV Analytics, Target Selection, and Resilient Ingestion

**Date:** 2026-12-16  
**Phase:** `HP2-3` (`HP2-R2`) — `HP2-3.1-A-T01..T03`, `HP2-3.1-B-T01..T03`, `HP2-3.2-A-T01..T03`  
**Issues Addressed:** `HP2-I05`, `HP2-I06`, `HP2-I07`, `HP2-I08`

---

## 1. Intent & Quality Guarantees

Resolve the CSV upload, timeout, target-selection, and UX gaps surfaced during the FYP jury evaluation and production Cloudflare/Caddy telemetry without compromising analytical quality:

- **Exact full-dataset KPIs & leak-free ML** preserved (`NR-2.1-A-T03` / `NR-2.1-B`).
- **6-hue CVD-safe palette** (`src/app/pages/dashboard/csvAnalytics.ts`), `.csv-hero` / `.csv-canvas` / `.csv-tile` / `.csv-glass` surfaces, and `l-eb464548` error/warning rules preserved.
- **No silent quality drop:** Consolidated LLM prompts retain the full compact column profile, numeric skewness/correlations, and visualization/KPI rules, falling back to deterministic computation only on `15s` timeout or LLM error.

---

## 2. Approaches Considered

| Approach | Tradeoffs | Decision |
| :--- | :--- | :--- |
| **1. Single-pass Strategy + Chart Plan + Parallel AutoML** | Merges `ai_domain_strategy` + `ai_chart_planner` into one structured LLM call (`15s` timeout + deterministic fallback) running in parallel with `detect_problem_type` and `run_automl_pipeline`, then runs `ai_generate_insights` (`15s` timeout + fallback) alongside `compute_kpis`. Lowest latency (`< 25s` P95) and halves LLM round-trips. | **Selected** |
| **2. Timeout + Parallelism Only** | Keeps all 4 LLM functions separate with `15s` timeouts. Smaller diff, but still pays sequential strategy → chart-planner round-trips and risks exceeding the `< 25s` P95 budget. | Rejected |

---

## 3. Architecture & Component Design

### Sprint `HP2-3.1-A` — `< 2s` Quick-Stats, Real SSE & Pipeline Speedup
1. **Pure-Pandas Quick-Stats (`backend/routers/file_insights.py`):**
   - `GET /api/file-insights/quick-stats/{file_id}` removes its two synchronous LLM calls and uses `deep_profile(df)` + deterministic strategy/KPIs/charts/summary so it responds in `< 2s`.
2. **Real Stage-by-Stage SSE (`backend/routers/file_insights.py`):**
   - Expose both `GET /api/file-insights/stream-ml/{file_id}` and `GET /api/file-insights/ml-analysis/{file_id}/stream` (accepting `refresh`, `target_column`, `problem_type`).
   - Replace synthetic `asyncio.sleep(0.05)` progress frames with an `asyncio.Queue` fed by `progress_cb(stage, step, total, message)` across `profiling` → `strategy` → `charts` → `automl` → `insights` → `complete`, with `Cache-Control: no-cache` and `X-Accel-Buffering: no`.
3. **LLM Consolidation & Timeout (`backend/services/automl_service.py`):**
   - `_invoke_llm_with_timeout(prompt, timeout_s=15.0)` enforces strict `15s` per-call bounds.
   - `ai_domain_strategy_and_charts(profile)` produces `{strategy, charts}` in a single LLM pass with deterministic fallback, while keeping `ai_domain_strategy` and `ai_chart_planner` exported for backward compatibility.
4. **Two-Phase Frontend (`src/app/pages/dashboard/CsvAnalyticsPage.tsx`):**
   - `handleSelectDataset` fetches `quick-stats` + `/files/{id}/data` in parallel for immediate dashboard rendering, then streams `/file-insights/stream-ml/{id}` via `fetch()` + `ReadableStream` (`Authorization: Bearer` header, abortable on switch/cancel) and upgrades `mlData` seamlessly on completion.

### Sprint `HP2-3.1-B` — Resilient Parser, Orphan Reconciliation & Persistent Upload
1. **Shared `read_tabular_file()` (`backend/services/tabular_reader.py`):**
   - Centralized CSV/Excel reader used by `files.py`, `file_insights.py`, and `automl_service.py`.
   - Tries `utf-8-sig`, `utf-8`, `cp1252`, `latin-1` and `csv.Sniffer` over `,`, `;`, `\t`, `|`, returning actionable `TabularReadError` (`400`) on malformed or empty files.
2. **Orphan Reconciliation (`backend/services/storage.py`, `backend/routers/files.py`, `CsvAnalyticsPage.tsx`):**
   - `dataset_file_exists(storage_key)` checks backing file presence without downloading objects.
   - `GET /api/files/datasets` returns `storage_available: bool`. Unavailable datasets render a **"File missing"** badge, cannot be clicked into a `404` screen, and offer a 1-click **Remove** action.
3. **Persistent Upload (`CsvAnalyticsPage.tsx`):**
   - Drag-and-drop stays active when a dataset is open, and a compact **"Upload CSV / Excel"** button remains accessible in the open-dataset toolbar.

### Sprint `HP2-3.2-A` — Target Picker, Leakage Guard & Inline CSV Q&A
1. **Steerable AutoML (`automl_service.py`, `file_insights.py`):**
   - Optional `target_column` and `problem_type` (`auto` | `regression` | `classification`) flow through `detect_problem_type()`, `run_full_pipeline()`, and `/stream-ml/{file_id}`.
   - Custom target runs use isolated Redis keys and never overwrite default `dataset.ml_insights_cache`.
2. **Automated Leakage Pre-Check (`automl_service.py`):**
   - Excludes ID/timestamp/constant columns and numeric features with `|corr(col, target)| > 0.98`, reporting `excluded_leaky_columns` and `leakage_warnings` in `automl_results`.
3. **Target Picker & Inline "Ask this CSV" (`CsvAnalyticsPage.tsx`):**
   - Open-dataset toolbar provides **Target Column**, **Task Type**, and **"Re-train Model"** controls, plus an inline **"Ask this CSV"** panel calling `POST /api/file-insights/chat/{file_id}`.

---

## 4. Verification Plan

- Backend (`pytest`): `tests/test_hp2_baseline_probes.py`, `tests/test_hp2_showcase_csvs.py`, `tests/test_hp2_3_csv_analytics.py`, `tests/test_storage_routers.py`, `tests/test_storage_adapter.py`.
- Frontend (`vitest` / `tsc` / `vite`): `npm.cmd run typecheck`, `npx.cmd vitest run`, `npm.cmd run build`.
- Repository compliance: `trail.cmd check`.
