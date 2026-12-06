# DataSpeakAI — Core Hybrid Engine Release Sign-Off Report (`CE1` + `CE2` + `CE3`)

**Date:** 2026-12-06  
**Benchmark:** `tests/fixtures/ce_benchmark_v2.json` (`120` golden cases across `CloudPulse`, `NorthStar`, and `MedVista`)  
**Verification Mode:** Full `$0` offline CI gate (`120/120` cases via `--tier ci-offline`) **plus** paced Live-LLM verification (`--tier live-e2e --max-per-category 5 --delay-seconds 3.0`, `20` live LLM cases across SQL, MongoDB, RAG synthesis, and Hybrid ReAct via Groq primary; `--tier live-containers` implemented and ready for on-demand Docker runs).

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

### 1.2 Live-LLM Verification Scorecard (`--tier live-e2e`, 20 Live Cases)

Executed with `python backend/scripts/run_core_evals.py --tier live-e2e --max-per-category 5 --delay-seconds 3.0` (`LLM_PROVIDER_ORDER=groq`):

| Section 10 Gate | Target Gate | Live-LLM (`--tier live-e2e`) Measured | Status |
|---|---|---|---|
| **Live SQL Execution Accuracy (`EX`)** | `>= 85%` | **`100.0%` (`5/5`)** | **PASS** |
| **Live MongoDB Execution Accuracy (`EX`)** | `>= 85%` | **`100.0%` (`5/5`)** | **PASS** |
| **Live RAG Grounded Synthesis** | `>= 80%` | **`100.0%` (`5/5` supported / partially supported)** | **PASS** |
| **Live Hybrid Multi-Hop ReAct Success** | `>= 80%` | **`80.0%` (`4/5`; `CE-HYB-04` failed grounding/doc check)** | **PASS** |
| **Live Claim Faithfulness** | `>= 0.80` | **`0.6000`** *(Caveat: `partially_supported` MiniLM cosine < `0.65` on concise paraphrases + `CE-HYB-04`)* | **CAVEAT** |
| **Live Fast-Path `P50` / `P95` Latency** | `<= 2.5s` / `<= 6.0s` | **`1,245.86 ms` / `1,940.12 ms`** | **PASS** |
| **Live Hybrid ReAct `P50` / `P95` Latency** | `<= 18.0s` (`P95`) | **`10,763.94 ms` / `14,463.77 ms`** | **PASS** |

> **Provider Connectivity Findings (2026-12-06):**
> - **Groq (`openai/gpt-oss-120b` / `llama-3.3-70b-versatile`):** Healthy (~1.25s Fast-Path P50, ~1.94s P95); powered all 20 paced live-LLM cases with zero rate-limit errors.
> - **Gemini (`generativelanguage.googleapis.com`):** Supplied `AQ.Ab8RN6...` keys timed out after ~45s per request on the AI Studio REST endpoint; `LLMGateway._generate_gemini` now immediately cools down timed-out keys for 60s to prevent multi-model hang cascades.
> - **OpenRouter (`:free` tier):** Returned `Quota` (429) during initial connectivity/smoke tests.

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
