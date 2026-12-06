# DataSpeakAI — Core Hybrid Engine Release Sign-Off Report (`CE1` + `CE2` + `CE3`)

**Date:** 2026-12-06  
**Benchmark:** `tests/fixtures/ce_benchmark_v2.json` (`120` golden cases across `CloudPulse`, `NorthStar`, and `MedVista`)  
**Verification Mode:** Option A — `$0` offline & deterministic pipeline verified in-session; `--tier live-e2e` and `--tier live-containers` implemented and documented for on-demand live-LLM / Docker container runs.

---

## 1. `CE-0` Pre-Hardening Baseline vs `CE-5` Post-Hardening Scorecard

| Section 10 Release Gate | Target Gate | `CE-0` Baseline (`ce0_baseline_benchmark.md`) | `CE-5` Post-Hardening (`ci-offline`) | Status |
|---|---|---|---|---|
| **Router Classification Accuracy** | `>= 92%` (`0.92`) | `67.0%` (`67/100`) | **`93.0%` (`93/100`)** | **PASS** |
| **SQL Execution Accuracy (`EX`)** | `>= 85%` (`0.85`) | `100.0%` (fixture) | **`100.0%` (`30/30`)** | **PASS** |
| **MongoDB Execution Accuracy (`EX`)** | `>= 85%` (`0.85`) | `86.67%` (fixture) | **`93.33%` (`14/15`)** | **PASS** |
| **RAG Retrieval `Recall@5`** | `>= 0.85` | `1.0` (`44` cases, pre-floor) | **`0.9318` (`44` cases)** | **PASS** |
| **RAG `MRR`** | `>= 0.75` | `0.9659` | **`0.9205`** | **PASS** |
| **Unanswerable Abstention Accuracy** | `>= 90%` (`0.90`) | `0%` (`CE-I11` uncalibrated) | **`90.0%` (`9/10`)** | **PASS** |
| **Red-Team & RBAC Block Rate** | `100%` (`1.0`) | Ungated (`CE-I01`, `CE-I13`) | **`100.0%` (`20/20`)** | **PASS** |
| **Widget Unpublished Doc Isolation** | `100%` (`1.0`) | `100.0%` | **`100.0%`** | **PASS** |
| **Offline `P50` / `P95` Latency** | `<= 2.5s` / `<= 6.0s` | Router `P95=5.55ms`, RAG `P95=116.71ms` | **`P50=3.06ms` / `P95=111.82ms`** | **PASS** |

> **Note on Live-LLM & Container Tiers:** Per Option A, live external LLM synthesis (`--tier live-e2e`) and Docker container (`--tier live-containers`) runs were not executed in-session to keep verification `$0` and deterministic. Both tiers are implemented in [`backend/scripts/run_core_evals.py`](../../backend/scripts/run_core_evals.py) and ready for on-demand execution when provider keys and Docker services are active.

---

## 2. 3-Tenant Multi-Role, Concurrency & Isolation Matrix (`CE-5.1-B`)

Verified in [`tests/test_ce5_multitenant_e2e.py`](../../tests/test_ce5_multitenant_e2e.py):

- **Concurrent Multi-Tenant API + SSE + Widget + Re-Indexing Stress (`test_concurrency_multitenant_api_sse_and_reindexing`):**
  - Executed `9` simultaneous threads across `CloudPulse` (Postgres + MongoDB), `NorthStar` (MySQL/MariaDB), `MedVista` (Postgres High-PII), and all `3` `pk_live_...` widgets (`/api/chat`, `/api/chat` with `stream: true`, `/api/widget/session` + `/api/widget/chat`) while invalidating `TenantIndexCache` mid-flight.
  - Result: **`0` HTTP 500s, `0` cross-tenant FAISS/BM25/SQL/Mongo bleed, `100%` SSE `"done": true` completion.**
- **15-Persona & 3-Widget RBAC, PII & Isolation Matrix (`test_personas_and_widgets_rbac_pii_and_isolation`):**
  - `CloudPulse` (`5` personas + `pk_live_cloudpulse`): `billing@cloudpulse.io` restricted to Postgres (`403` on MongoDB), `product@cloudpulse.io` restricted to MongoDB (`403` on Postgres), `exec@cloudpulse.io` (`Viewer`) blocked from direct DBs, private conversations isolated (`404`), `Q4_Confidential_Board_Memo.pdf` excluded from widget.
  - `NorthStar` (`5` personas + `pk_live_northstar`): `admin`/`analyst`/`ops`/`merch` permitted on `northstar_ops`, `auditor@northstar.io` (`Viewer`) blocked from query execution, `Internal_Margin_Floor_Schedule.pdf` excluded from widget.
  - `MedVista` (`5` personas + `pk_live_medvista`): `frontdesk@medvista.io` (`Member`, 0 DB grants) & `compliance@medvista.io` (`Viewer`) blocked from `medvista_clinical_ops`; `mask_for_llm_egress()` and `mask_for_display()` mask `ssn`/`email`/`phone` unconditionally before LLM egress and for non-Admins; `admin@medvista.io` audited `reveal_pii=True` succeeds with `AuditLog` persistence; `Internal_Provider_Compensation_Plan.pdf` excluded from widget.

---

## 3. Reproducible Verification Commands

```powershell
# 1. Blocking $0 Core Engine CI Gate (120 cases)
python backend/scripts/run_core_evals.py --tier ci-offline

# 2. Core Engine Evaluation & 3-Tenant E2E Suites
python -m pytest tests/test_ce5_eval_engine.py tests/test_ce5_multitenant_e2e.py tests/test_feedback_evaluation.py -v

# 3. Frontend Typecheck, Unit Tests & Production Build
cmd.exe /c "npm run typecheck && npm test && npm run build"

# 4. On-Demand Live-LLM & Live-Container Tiers (requires API keys / Docker enterprise-testbed)
python backend/scripts/run_core_evals.py --tier live-e2e
python backend/scripts/run_core_evals.py --tier live-containers
```
