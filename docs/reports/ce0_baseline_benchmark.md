# Phase CE-0 Pre-Hardening Baseline Benchmark (`ce_benchmark_v2.json`)

**Recorded at:** `2026-12-05T08:40:34.503064+00:00`  
**Benchmark:** `tests/fixtures/ce_benchmark_v2.json` (`120` golden cases across `CloudPulse`, `NorthStar`, `MedVista`)  
**Seeded Mode:** `python backend/scripts/seed_enterprise_tenants.py --mode local --reset`

---

## 1. Offline Deterministic Baseline (`$0`, Reproducible CI)

| Metric | Observed Baseline | Target Gate (`CE1`–`CE3`) | Notes |
|---|---|---|---|
| **Router Classification Accuracy** | **67.0%** (`67/100`) | `>= 92%` | `P50=3.47ms`, `P95=5.55ms` |
| **RAG Recall@5** (25 RAG + 19 doc-tagged Hybrid) | **1.0** (`44` cases) | `>= 0.85` | `P50=94.84ms`, `P95=116.71ms` |
| **RAG MRR** | **0.9659** | `>= 0.75` | Measured on raw FAISS+BM25 pre-`CE-2` |
| **Widget Unpublished Doc Isolation** | **100.0%** | `100%` | `WidgetKeyDocument` enforced in `retrieve_rag_chunks` |
| **SQL Ground-Truth Fixture Execution** | **100.0%** | `>= 85%` (NL-to-SQL in `CE-1`) | `P50=1.1ms`, `P95=1.84ms` |
| **MongoDB Ground-Truth Fixture Execution** | **86.67%** | `>= 85%` (NL-to-Mongo in `CE-1`) | `P50=1.71ms`, `P95=3.26ms` |

### Pre-Hardening Known Gaps Verified in `CE-0`

- CE-I01 (P0): chat.py does not enforce UserDatabaseAccess on SQL/Mongo/Hybrid branches (fixed in CE-4.1-A).
- CE-I02 (P0): chat.py dumps raw SQL rows into LLM synthesis prompts without PII masking (fixed in CE-4.1-B).
- CE-I11 (P1): hybrid.py applies no CrossEncoder abstention floor (fixed in CE-2.1-B).
- CE-I13 (P1): no pre-router input guardrail gate for direct/indirect injection (fixed in CE-4.1-A).

---

## 2. Live-LLM Baseline (`--mode live-llm`)

| Metric | Observed Live-LLM Baseline | Target Gate (`CE-1`) | Latency |
|---|---|---|---|
| **NL-to-SQL Execution Accuracy (`EX`)** | **100.0%** (`9/9`) | `>= 85%` | `P50=49700.53ms`, `P95=61295.23ms` |
| **NL-to-MongoDB Execution Accuracy (`EX`)** | **0.0%** (`0/3`) | `>= 85%` | `P50=52495.18ms`, `P95=54498.09ms` |

| Case ID | Tenant | Subcategory | Passed | Latency (ms) | Outcome |
|---|---|---|---|---|---|
| `CE-SQL-CP-01` | `cloudpulse` | `aggregate` | `PASS` | `57355.35` | ok |
| `CE-SQL-CP-03` | `cloudpulse` | `count_filter` | `PASS` | `48633.04` | ok |
| `CE-SQL-CP-05` | `cloudpulse` | `fanout_1n` | `PASS` | `55313.76` | ok |
| `CE-SQL-NS-01` | `northstar` | `fanout_1n` | `PASS` | `49555.73` | ok |
| `CE-SQL-NS-02` | `northstar` | `enum_linking` | `PASS` | `49700.53` | ok |
| `CE-SQL-NS-03` | `northstar` | `join_filter` | `PASS` | `61295.23` | ok |
| `CE-SQL-MV-01` | `medvista` | `aggregate` | `PASS` | `50080.38` | ok |
| `CE-SQL-MV-02` | `medvista` | `count_filter` | `PASS` | `49578.75` | ok |
| `CE-SQL-MV-03` | `medvista` | `filter_aggregate` | `PASS` | `5701.95` | ok |
| `CE-MONGO-CP-01` | `cloudpulse` | `count` | `FAIL` | `52495.18` | KeyError: 'plan' |
| `CE-MONGO-CP-03` | `cloudpulse` | `match_count` | `FAIL` | `54498.09` | KeyError: 'plan' |
| `CE-MONGO-CP-04` | `cloudpulse` | `unwind_count` | `FAIL` | `16319.71` | KeyError: 'plan' |

---

## 3. Reproducible Commands

```bash
python backend/scripts/seed_enterprise_tenants.py --mode local --reset
python backend/scripts/run_ce0_baseline.py --mode offline
python -m pytest tests/test_ce0_enterprise_seed.py tests/test_ce0_engine_trace.py -v
```
