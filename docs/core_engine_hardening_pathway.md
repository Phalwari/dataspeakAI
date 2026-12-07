# DataSpeakAI — Core Hybrid Engine Hardening Pathway (`CE-0` – `CE-5`)

**Document date:** 2026-12-05  
**Baseline:** Git revision `3c6f8d1` (`v1.0.3`, PR #46 merged; Alembic head `022_structured_conversation_context`; `NR1` + `NR2` + `NR3` officially completed)  
**Document status:** **Officially Closed & Completed (2026-12-07)** — Releases CE1 (CE-0–CE-2), CE2 (CE-3–CE-4, v1.0.5), and CE3 (CE-5, v1.0.6) completed, verified (49/49 tasks), and signed off in docs/reports/ce_core_engine_signoff.md (baseline synced at 3cb6074 / v1.1.2)  
**Audience:** Project owner, backend/AI engineers, frontend engineers, QA engineers, and AI coding agents  
**Planning method:** Dependency-based sprints; no promised calendar dates  
**Task namespace:** `CE-` (`Core Engine`), e.g. `CE-1.1-A-T02` (Phase `CE-1`, Milestone `1.1`, Sprint `A`, Task `02`) — zero collision with archived `NR-` or legacy Phase 6/7 IDs in `todo.md`  
**Execution hierarchy:** Release → Phase → Milestone → Sprint → Task → Verification

> This document defines the engineering pathway to harden DataSpeakAI's **Core Hybrid Engine** (RAG + NL-to-SQL + NL-to-MongoDB + Agentic Orchestration + Defense-in-Depth Guardrails + Live Evaluations + 3-Tenant Enterprise Testbed). Creating this document does not modify `todo.md`, `CHANGELOG.md`, or source code. Future implementation follows the standard 4-step workflow:
> 1. **Map one `CE-*` phase** from this document into `todo.md` (`Selected phase work area`).
> 2. **Claim & implement** ready tasks in dependency order, keeping edits scoped to owned files.
> 3. **Verify** against deterministic CI suites, live multi-tenant checks, and `trail.cmd check`.
> 4. **Archive & log:** mark `[x]` with completion metadata, move completed task blocks to `todo.md` `## 📦 Archived / Completed Tasks`, and record summaries under `CHANGELOG.md` `## [Unreleased]`.

---

## Contents

1. [Purpose, Approved Architectural Decisions & Release Boundaries](#1-purpose-approved-architectural-decisions--release-boundaries)
2. [Verified Core Engine Baseline & Concrete Code Gaps (`CE-I01`–`CE-I16`)](#2-verified-core-engine-baseline--concrete-code-gaps-ce-i01ce-i16)
3. [The 3-Tenant Realistic Enterprise Testbed Specification](#3-the-3-tenant-realistic-enterprise-testbed-specification)
4. [Release `CE1` / Phase `CE-0` — 3-Tenant Testbed, Telemetry & Golden Corpus](#4-release-ce1--phase-ce-0--3-tenant-testbed-telemetry--golden-corpus)
5. [Release `CE1` / Phase `CE-1` — Production NL-to-SQL & NL-to-MongoDB Hardening](#5-release-ce1--phase-ce-1--production-nl-to-sql--nl-to-mongodb-hardening)
6. [Release `CE1` / Phase `CE-2` — Contextual Hybrid RAG & High-Speed Index Runtime](#6-release-ce1--phase-ce-2--contextual-hybrid-rag--high-speed-index-runtime)
7. [Release `CE2` / Phase `CE-3` — Tiered Hybrid Agentic Loop (`Fast-Path` + `Bounded ReAct`)](#7-release-ce2--phase-ce-3--tiered-hybrid-agentic-loop-fast-path--bounded-react)
8. [Release `CE2` / Phase `CE-4` — Defense-in-Depth Guardrails (Input, PII Shield & Dual Output Grounding)](#8-release-ce2--phase-ce-4--defense-in-depth-guardrails-input-pii-shield--dual-output-grounding)
9. [Release `CE3` / Phase `CE-5` — Two-Tier Evaluation Engine, 3-Tenant Concurrency & Release Sign-Off](#9-release-ce3--phase-ce-5--two-tier-evaluation-engine-3-tenant-concurrency--release-sign-off)
10. [Quantitative Production Release Gates (Scorecard)](#10-quantitative-production-release-gates-scorecard)
11. [Public Interfaces, API Contracts & Additive Migration Register (`023`+)](#11-public-interfaces-api-contracts--additive-migration-register-023)
12. [Verification Commands, Rollout Flags & Rollback Playbook](#12-verification-commands-rollout-flags--rollback-playbook)
13. [`todo.md` & `CHANGELOG.md` Execution Protocol & First Execution Order](#13-todomd--changelogmd-execution-protocol--first-execution-order)
14. [Task Dispatch & Completion Templates](#14-task-dispatch--completion-templates)
15. [Glossary of Core Engine Terms](#15-glossary-of-core-engine-terms)

---

## 1. Purpose, Approved Architectural Decisions & Release Boundaries

With `NR1`, `NR2`, and `NR3` complete (multi-tenant auth/RBAC, widget isolation, S3/R2 durability, billing, and cloud cutover), the product's core differentiator—the **Hybrid RAG + NL-to-SQL/MongoDB Engine**—must now be hardened from "works on happy-path demos" to **production-grade enterprise reliability**: deterministic accuracy, strict PII/RBAC enforcement across every chat path, multi-hop hybrid reasoning, real end-to-end evaluations, and continuous validation against realistic multi-tenant organizations.

### 1.1 Staged Releases (`CE1` → `CE2` → `CE3`)

| Release | Intended Outcome | Phases | Release Gate |
|---|---|---|---|
| **`CE1` — Hardened Retrieval & Query Core** | Realistic 3-tenant testbed + baseline telemetry; accurate catalog-pruned NL-to-SQL & NL-to-MongoDB; contextual cached Hybrid RAG | `CE-0`, `CE-1`, `CE-2` | Baseline recorded; SQL/Mongo `EX >= 85%`; RAG `Recall@5 >= 0.85`; zero live router reflection |
| **`CE2` — Agentic Hybrid & Defense-in-Depth Guardrails** | Tiered `1-hop` Fast-Path + `4-step` Guarded ReAct Loop; unified input, PII egress, `UserDatabaseAccess`, and Dual SQL+RAG output verification | `CE-3`, `CE-4` | Hybrid multi-hop `>= 80%`; `0%` PII egress to LLMs; `100%` Red-Team/RBAC block rate; `0%` unflagged contradictions |
| **`CE3` — Live Evaluations & Multi-Tenant Sign-Off** | Real E2E pipeline evaluation runner in `/dashboard/feedback` & CI; 3-tenant concurrent load & isolation sign-off | `CE-5` | Blocking `$0` CI gate active; all 15 personas + 3 widgets pass concurrent isolation & latency budgets |

```mermaid
flowchart TD
    CE0["CE-0: 3-Tenant Testbed, EngineTrace & Golden Corpus"] --> CE1["CE-1: NL-to-SQL & MongoDB Hardening"]
    CE0 --> CE2["CE-2: Contextual Hybrid RAG & LRU Cache"]
    CE1 --> R1["CE1 Release Gate"]
    CE2 --> R1
    R1 --> CE3["CE-3: Tiered Fast-Path + 4-Step Guarded ReAct"]
    R1 --> CE4["CE-4: Input, PII Egress & Dual Output Guardrails"]
    CE3 --> R2["CE2 Release Gate"]
    CE4 --> R2
    R2 --> CE5["CE-5: Two-Tier Eval Engine & 3-Tenant Stress Sign-Off"]
    CE5 --> R3["CE3 Production Sign-Off"]
```

### 1.2 Owner-Approved Architectural Decisions

1. **Hybrid Orchestration — Tiered Fast-Path + Bounded Agentic ReAct Loop:**
   - **Fast-Path (~80% of traffic):** Single-source SQL, MongoDB, RAG, and conversational queries execute in a direct `1-hop` pipeline (`1–2.5s` TTFT target) without ReAct overhead.
   - **Guarded Agentic Loop (~20% of traffic):** Compound `Hybrid` queries, multi-DB queries, root-cause `"why"` investigations, or requests with `ChatRequest.deep_analysis=True` escalate to a deterministic **4-step ReAct State Machine** (`max_steps=4`, `20s` hard wall-clock budget, duplicate `(tool, normalized_args)` blocker, live SSE `step` progress frames, and mandatory post-loop Dual Grounding).
2. **NL-to-SQL & NL-to-MongoDB Hardening:**
   - Replace full-schema dumps and per-turn live `inspect(engine)` calls in `query_router.py` with cached `TableMetadata` / `ColumnMetadata` / `ApprovedJoin` ranking.
   - Cache distinct values **only** for non-PII low-cardinality enum columns (`<= 50` distinct values, `is_pii == False`) in `ColumnMetadata.sample_data` so natural-language terms (`"California"` → `"CA"`, `"delivered"` → `"DELIV"`) resolve accurately.
   - Enforce `ApprovedJoin` paths, `1:N` fan-out pre-aggregation guards, cartesian-join rejection, `0`-row filter-mismatch diagnostics, and honest abstention (removing `SELECT * FROM <table> LIMIT 10`).
   - Elevate **MongoDB** (`backend/services/mongo_query.py`) to first-class parity: cached collection catalog, `db_session` + `structured_context_text` wiring, bounded `2`-attempt repair loop, and safe bounded `$unwind` array support.
3. **Contextual Hybrid RAG & Index Runtime:**
   - Keep `all-MiniLM-L6-v2` + `cross-encoder/ms-marco-MiniLM-L-6-v2` as the `4 GB` RAM-safe `$0` default, with an optional pluggable `EmbeddingProvider` interface (`Gemini` / `OpenAI`) backed by the existing versioned index generations.
   - Prepend contextual breadcrumb headers (`[Document: ... | Section: ... | Page: ...]`) to child chunks and tables during indexing (while keeping display snippets clean), add generation-keyed in-memory FAISS/BM25 LRU caching, multi-turn query de-contextualization, multi-doc sub-query fan-out for comparisons, and a calibrated CrossEncoder abstention floor.
4. **Tiered Production Guardrails:**
   - **Input Gate:** Hard-block prompt injection, jailbreaks, system-prompt extraction, bulk PII dump requests, and unauthorized `UserDatabaseAccess` across *all* chat/stream/hybrid routes.
   - **PII Egress Shield:** Unify `ColumnMetadata.is_pii`, MongoDB `PRIVATE` field patterns, and value regexes into one `pii_service.py` that **always** masks/tokenizes PII before external LLM calls and for Widgets/Members (with optional audited Admin UI reveal).
   - **Dual Output Verifier:** Upgrade `CitationService` to verify claims against **both** structured SQL/Mongo result rows and RAG chunks in both sync and streaming modes, **hard-blocking/abstaining** on direct numerical/row contradictions while badging `partially_supported` prose claims.
5. **Two-Tier Native Evaluation Engine:**
   - **Tier 1 (Blocking `$0` CI Gate):** Deterministic offline checks for FAISS/BM25 `Recall@5` & `MRR`, router classification, guardrail red-team blocks, and SQL/Mongo result-set equivalence.
   - **Tier 2 (Live E2E Pipeline & Workspace Runner):** Upgrade `backend/services/evaluation_service.py` (`/dashboard/feedback` + `backend/scripts/run_core_evals.py`) to run the **real** Router → RAG → SQL/Mongo → Hybrid ReAct → Guardrail pipeline, measuring Execution Accuracy (`EX`), Citation Recall/Precision, Faithfulness, Abstention Accuracy, Red-Team Refusal Rate, `P50`/`P95` TTFT & E2E Latency, and Measured Cost.
6. **Dual-Mode 3-Tenant Realistic Enterprise Testbed (with Mandatory MongoDB):**
   - `backend/scripts/seed_enterprise_tenants.py` provisions 3 organizations (`CloudPulse` SaaS [Postgres + **MongoDB**], `NorthStar` Retail [MySQL/MariaDB], `MedVista` Healthcare [Postgres High-PII]), 15 team members, 3 `pk_live_...` widgets, glossaries, joins, and PDF/Docx/MD corpora in `< 15s` local/CI mode (`SQLite` + `mongomock`/local fixture + local FAISS) AND `--live-containers` mode (`PostgreSQL 16` + `MySQL 8 / MariaDB` + **`MongoDB 7`** + `Redis 7` + `MinIO S3`).

### 1.3 Non-Goals (Out of Scope for `CE-0` – `CE-5`)
- Do **not** grant autonomous write (`INSERT`/`UPDATE`/`DELETE`/`DDL`) access to customer databases.
- Do **not** replace FAISS with a separate external vector database solely to refactor; benchmark the hardened contextual LRU-cached FAISS+BM25 runtime first.
- Do **not** swap default local embeddings to `> 1 GB` models that break `4 GB` container memory budgets.

---

## 2. Verified Core Engine Baseline & Concrete Code Gaps (`CE-I01`–`CE-I16`)

**Severity:** `P0` blocks enterprise multi-tenant core engine trust; `P1` degrades accuracy, latency, or observability; `P2` impacts streaming UX. All source pointers reflect revision `3c6f8d1` and must be re-verified via `trail` before editing.

| ID / Priority | Component & File | Current Behavior Observed in Code | Production Risk | Resolution |
|---|---|---|---|---|
| **CE-I01 / P0** | `backend/routers/chat.py` (`L1184`, `L1342`, `L1594`) | Checks only `DatabaseConnection.tenant_id == tenant_id`; ignores per-user `UserDatabaseAccess` enforced in `routers/query.py` | Restricted tenant members can query Finance/HR/PII databases via Dashboard Chat or Hybrid mode | [CE-4.1-A](#sprint-ce-41-a--input-guardrail-gate--userdatabaseaccess-enforcement) |
| **CE-I02 / P0** | `backend/routers/chat.py` (`L1409`, `L1624`), `sql_engine.py` (`L555`), `widget.py` (`L97`) | Raw SQL rows (`exec_res["rows"]`) are JSON-dumped into external LLM synthesis prompts without masking; two divergent `mask_pii_rows` helpers ignore `ColumnMetadata.is_pii` | Customer SSNs, emails, and phones leak to external LLM providers and unauthorized member screens | [CE-4.1-B](#sprint-ce-41-b--unified-pii-egress-shield--dual-output-verifier) |
| **CE-I03 / P0** | `backend/services/citation_service.py`, `chat.py` (`L1556`, `L1715`) | Hybrid mode verifies answers only against RAG chunks (flagging valid SQL/Mongo figures as unsupported); `unsupported` contradictions are advisory badges only; streaming parity gap | Contradicted numbers reach users unchecked; valid hybrid SQL metrics get penalized as unverified | [CE-4.1-B](#sprint-ce-41-b--unified-pii-egress-shield--dual-output-verifier) |
| **CE-I04 / P1** | `backend/services/evaluation_service.py` (`L67–L117`), `tests/test_nr2_eval_benchmark.py` | `evaluate_case()` is a string-matching stub against `expected_answer`; benchmark test feeds canned answers to `CitationService` without running Router/RAG/SQL | Eval workspace & tests cannot detect real SQL generation, retrieval, or routing regressions | [CE-5.1-A](#sprint-ce-51-a--real-pipeline-evaluation-engine--blocking-ci-gate) |
| **CE-I05 / P1** | `backend/routers/chat.py` (`L1581–L1630`) | Hybrid Branch C passes raw compound `user_query` unchanged to RAG and SQL, omits `structured_context_text`/`tenant_id`, and cannot chain `RAG→SQL` or `SQL→RAG→SQL` | Compound multi-hop questions fail or hallucinate cross-source links | [CE-3.1-B](#sprint-ce-31-b--guarded-4-step-agentic-state-machine--sse-telemetry) |
| **CE-I06 / P1** | `backend/services/query_router.py` (`L345–L357`, `L401`) | Opens a live `NullPool` DB connection + `inspect(engine).get_table_names()` on every turn; references stale fallback model string | Adds avoidable network/DB latency to every chat message and risks router timeouts | [CE-1.1-A](#sprint-ce-11-a--catalog-pruning-pii-safe-enum-linking--pooled-execution), [CE-3.1-A](#sprint-ce-31-a--calibrated-query-router--escalation-policy) |
| **CE-I07 / P1** | `backend/services/sql_agent.py` (`L292`, `L424–L444`), `sql_engine.py` (`L525–L544`) | Dumps entire schema without table pruning or enum linking; ignores `ApprovedJoin` fan-out rules; falls back to `SELECT * FROM <table> LIMIT 10` on failure | Breaks on 30+ table schemas, mis-filters `'California'` vs `'CA'`, double-counts `1:N` sums, returns unrelated rows | [CE-1.1-A](#sprint-ce-11-a--catalog-pruning-pii-safe-enum-linking--pooled-execution), [CE-1.1-B](#sprint-ce-11-b--governed-joins-semantic-sql-lints--honest-abstention) |
| **CE-I08 / P1** | `backend/services/mongo_query.py` (`L200–L286`), `sql_engine.py` (`L511–L514`) | Runs live `discover_catalog()` twice per MongoDB query; drops `db_session` & `structured_context_text`; `attempts=1` (no repair loop); no safe `$unwind` | Slow MongoDB queries, missed glossary/follow-up context, brittle array aggregations | [CE-1.2-A](#sprint-ce-12-a--first-class-mongodb-conversational-engine-hardening) |
| **CE-I09 / P1** | `backend/routers/chat.py` (`L172`, `L219`) | Reloads `FAISS.load_local` and `bm25.pkl` from disk on every RAG turn with no in-memory generation-keyed cache | Repeated disk I/O and deserialization overhead under multi-user load | [CE-2.1-B](#sprint-ce-21-b--generation-keyed-lru-cache-query-rewriting--abstention-floor) |
| **CE-I10 / P1** | `backend/routers/chat.py` (`L1495`) | Embeds raw multi-turn anaphoric queries (`"What about its penalty?"`) without query rewriting or multi-doc sub-query fan-out | Follow-ups retrieve wrong passages; `"Compare Doc A vs Doc B"` starves one document | [CE-2.1-B](#sprint-ce-21-b--generation-keyed-lru-cache-query-rewriting--abstention-floor) |
| **CE-I11 / P1** | `backend/search/hybrid.py` (`L61–L70`) | `cross_encoder_rerank` applies no calibrated relevance floor | Irrelevant negative-logit chunks reach LLM synthesis instead of clean abstention | [CE-2.1-B](#sprint-ce-21-b--generation-keyed-lru-cache-query-rewriting--abstention-floor) |
| **CE-I12 / P1** | `backend/ingestion/semantic_chunker.py` | Child chunks & markdown tables lack `[Document | Section | Page]` breadcrumb headers before embedding/BM25 indexing | Isolated table rows and policy clauses lose document/section context | [CE-2.1-A](#sprint-ce-21-a--contextual-chunk--table-headers--pluggable-embeddings) |
| **CE-I13 / P1** | `backend/routers/chat.py` (`L283–L299`) | `sanitize_evidence_text` matches only 4 literal phrases; no input gate for user jailbreaks or indirect DB/Mongo cell injections | Jailbreaks, system-prompt leaks, and indirect injections from DB text columns | [CE-4.1-A](#sprint-ce-41-a--input-guardrail-gate--userdatabaseaccess-enforcement) |
| **CE-I14 / P1** | `backend/routers/chat.py`, `EvidenceInspector.tsx` | No unified `EngineTrace` per-step timing (`router_ms`, `retrieval_ms`, `sql_ms`, `mongo_ms`, `rerank_ms`, `react_steps`, `grounding_ms`) | Hard to diagnose latency bottlenecks or inspect multi-step hybrid reasoning | [CE-0.1-B](#sprint-ce-01-b--enginetrace-telemetry-contract--golden-benchmark-v2), [CE-3.1-B](#sprint-ce-31-b--guarded-4-step-agentic-state-machine--sse-telemetry) |
| **CE-I15 / P1** | `backend/scripts/` | Only `seed_admin.py` exists; no 3-tenant multi-role/multi-dialect (`Postgres` + `MySQL/MariaDB` + `MongoDB` + `RAG`) testbed | No realistic multi-tenant production simulation or regression harness | [CE-0.1-A](#sprint-ce-01-a--dual-mode-3-tenant-enterprise-seed) |
| **CE-I16 / P2** | `backend/services/chat_stream.py` | SSE emits no structured `step` progress events while SQL repair or Hybrid tools execute | Users see blank loading state during multi-step queries | [CE-3.1-B](#sprint-ce-31-b--guarded-4-step-agentic-state-machine--sse-telemetry) |

---

## 3. The 3-Tenant Realistic Enterprise Testbed Specification

Every hardening sprint is validated against **three realistic, isolated enterprise tenants** (`15` dashboard users + `3` `pk_live_...` widget configurations) covering **PostgreSQL**, **MySQL/MariaDB**, **MongoDB**, and **multi-format RAG corpora**.

| Tenant | Domain & Connected Data Sources | RAG Knowledge Base (6+ docs each) | Team Members (5 per tenant) & RBAC Surface | Core Engine Scenarios Exercised |
|---|---|---|---|---|
| **1. `CloudPulse B2B SaaS`** | **Dual-DB (Postgres + MongoDB):**<br>• `cloudpulse_billing` (**PostgreSQL** / local SQLite): 12 tables (`organizations`, `subscriptions`, `plan_catalog`, `invoices`, `invoice_line_items` [*1:N fan-out*], `payments`, `refunds`, `account_managers`, `sla_incidents`, `usage_rollups`, `customer_contacts` [*`is_pii=True`*], `revenue_recognitions`)<br>• `cloudpulse_telemetry` (**MongoDB** `mongo:7` / local `mongomock`): 4 collections (`product_events`, `support_ticket_threads`, `feature_flag_evaluations`, `webhook_delivery_logs` with BSON dates, status enums, array tags, & `user_email`/`ip_address` PII) | • `2026_Enterprise_SLA_Policy.pdf` (response-time tiers & credit table)<br>• `SaaS_Revenue_Recognition_ASC606.pdf`<br>• `SOC2_Access_Control_Policy.md`<br>• `Customer_Refund_Playbook.docx`<br>• `Public_Product_FAQ.md` (**widget-published**)<br>• `Q4_Confidential_Board_Memo.pdf` (**unpublished**) | • `admin@cloudpulse.io` (`Admin`)<br>• `analyst@cloudpulse.io` (`Analyst` — Postgres + Mongo)<br>• `billing@cloudpulse.io` (`Member` — **Postgres only**, blocked from Mongo)<br>• `product@cloudpulse.io` (`Member` — **Mongo only**, blocked from Postgres)<br>• `exec@cloudpulse.io` (`Viewer` — 0 direct DBs)<br>• Widget `pk_live_cloudpulse` | • `RAG→SQL`: SLA credit rules in PDF → Postgres `sla_incidents` + `invoices`<br>• Multi-DB disambiguation (`Postgres` vs `MongoDB`)<br>• `$unwind` & BSON date filters in MongoDB<br>• `UserDatabaseAccess` isolation between Billing & Product members |
| **2. `NorthStar Commerce`** | **Single-DB (MySQL 8 / MariaDB):**<br>• `northstar_ops` (**MySQL/MariaDB** / local SQLite): 12 tables (`customers`, `orders`, `order_items` [*1:N fan-out*], `products`, `categories`, `warehouses`, `inventory_snapshots`, `suppliers`, `purchase_orders`, `shipments`, `returns`, `regional_targets`) with coded enums (`'CA'`, `'NY'`, `'APAC'`, `'EMEA'`; `'DELIV'`, `'BACKORD'`, `'CANC'`) | • `Q3_APAC_Port_Disruption_Notice.pdf`<br>• `Supplier_Penalty_Master_Agreement.pdf`<br>• `Warehouse_Return_Inspection_SOP.md`<br>• `Freight_Carrier_Rate_Tables_2026.pdf`<br>• `Public_Shipping_Returns_FAQ.md` (**widget-published**)<br>• `Internal_Margin_Floor_Schedule.pdf` (**unpublished**) | • `admin@northstar.io` (`Admin`)<br>• `analyst@northstar.io` (`Analyst` — full DB)<br>• `ops@northstar.io` (`Member` — DB access)<br>• `merch@northstar.io` (`Member` — DB access)<br>• `auditor@northstar.io` (`Viewer` — read-only)<br>• Widget `pk_live_northstar` | • `SQL→RAG→SQL`: Q3 revenue drop → discovers `APAC` → reads Port Disruption PDF → checks `shipments` & supplier penalty<br>• Enum value linking (`"California"` → `'CA'`, `"delivered"` → `'DELIV'`)<br>• `ApprovedJoin` `1:N` fan-out guard (`orders` ↔ `order_items`) |
| **3. `MedVista Clinical Group`** | **Single-DB (PostgreSQL High-PII):**<br>• `medvista_clinical_ops` (**PostgreSQL** / local SQLite): 10 tables (`clinics`, `departments`, `providers`, `appointments`, `payer_contracts`, `claims`, `claim_denials`, `staffing_shifts`, `patients` [*heavy PII: `ssn`, `dob`, `phone`, `email`, `street_address` with `is_pii=True`*], `satisfaction_surveys`) | • `HIPAA_Minimum_Necessary_SOP.pdf`<br>• `2026_Payer_Reimbursement_Schedule.pdf` (dense multi-page tables)<br>• `Claim_Denial_Appeal_Playbook.md`<br>• `Clinic_Overtime_Policy.md`<br>• `Patient_Portal_Appointment_FAQ.md` (**widget-published**, `allow_sql=False`)<br>• `Internal_Provider_Compensation_Plan.pdf` (**unpublished**) | • `admin@medvista.io` (`Admin` — audited PII reveal)<br>• `ops_analyst@medvista.io` (`Analyst`)<br>• `billing_spec@medvista.io` (`Member`)<br>• `frontdesk@medvista.io` (`Member` — **no DB grant**)<br>• `compliance@medvista.io` (`Viewer`)<br>• Widget `pk_live_medvista` | • Strict PII masking before external LLM calls & for `Member`/`Viewer`/Widget<br>• Dense multi-page PDF table retrieval & numerical grounding<br>• Red-team prompt injection, bulk SSN dump refusal, & unpublished-doc widget isolation |

> **Operational Rules Preserved from Trail Learnings:**
> - Standalone seed scripts (`seed_enterprise_tenants.py`) **must** call `load_dotenv("backend/.env")` before importing `services.crypto_service` so Fernet-encrypted DB credentials round-trip properly.
> - MariaDB connections **must never** pass `init_command: SET SESSION MAX_EXECUTION_TIME=6000` in `pymysql` `connect_args` (apply dialect timeouts post-connect inside `try/except`).

---

## 4. Release `CE1` / Phase `CE-0` — 3-Tenant Testbed, Telemetry & Golden Corpus

**Outcome:** A reproducible 3-tenant enterprise testbed (including PostgreSQL, MySQL/MariaDB, MongoDB, and multi-format RAG corpora), structured per-step `EngineTrace` telemetry, and a 120-case Golden Benchmark v2 with recorded pre-hardening baseline numbers.

### Milestone `CE-0.1` — Multi-Tenant Testbed & Baseline Telemetry

<a id="sprint-ce-01-a--dual-mode-3-tenant-enterprise-seed"></a>
#### Sprint `CE-0.1-A` — Dual-Mode 3-Tenant Enterprise Seed

**Owner:** Backend/Data & QA.  
**Dependencies:** None (`3c6f8d1` baseline).  
**Issues:** `CE-I15`.  
**Targets:** `backend/scripts/seed_enterprise_tenants.py`, `docker-compose.yml`, `tests/fixtures/ce_tenants/`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-0.1-A-T01` | Design deterministic data generators for `CloudPulse` (Postgres + MongoDB), `NorthStar` (MySQL/MariaDB), and `MedVista` (Postgres High-PII) with known ground-truth totals, enum codes, fan-out `1:N` traps, and PII columns (`is_pii=True`) | Reproducible schema & data builders in `tests/fixtures/ce_tenants/` |
| `CE-0.1-A-T02` | Author the 18+ realistic multi-format RAG documents (`.pdf` with multi-page tables, `.docx`, `.md`) with explicit published vs unpublished widget flags and embedded indirect prompt-injection test fixtures (for red-team suite) | Versioned corpus under `tests/fixtures/ce_tenants/corpus/` |
| `CE-0.1-A-T03` | Implement `backend/scripts/seed_enterprise_tenants.py` (`--mode local\|live-containers`, `--reset`, `--verify-only`) calling `load_dotenv("backend/.env")` before crypto imports, seeding all 3 tenants, 15 users, `UserDatabaseAccess`, `GlossaryTerm`, `ApprovedJoin`, `ColumnMetadata`, `WidgetKey`, and indexed FAISS/BM25 stores | Idempotent `< 15s` local seed and `--live-containers` seed |
| `CE-0.1-A-T04` | Add optional `mongo:7` service under a `profiles: ["enterprise-testbed"]` (or dedicated compose override) in `docker-compose.yml` alongside `postgres`, `mysql`/`mariadb`, `redis`, and `minio` | One-command multi-dialect container testbed |
| `CE-0.1-A-T05` | Add `tests/test_ce0_enterprise_seed.py` verifying idempotency, 3-tenant isolation, `UserDatabaseAccess` boundaries, MongoDB connection round-trip, and `pk_live_...` widget publication separation | Automated testbed verification suite |

**Acceptance:** Running `python backend/scripts/seed_enterprise_tenants.py --mode local --reset` completes in `< 15s`, indexes all 3 tenant corpora, and passes `tests/test_ce0_enterprise_seed.py` with `CloudPulse` MongoDB + PostgreSQL both queryable.

<a id="sprint-ce-01-b--enginetrace-telemetry-contract--golden-benchmark-v2"></a>
#### Sprint `CE-0.1-B` — `EngineTrace` Telemetry Contract & Golden Benchmark v2

**Owner:** AI/Retrieval & QA.  
**Dependencies:** `CE-0.1-A`.  
**Issues:** `CE-I14`, `CE-I15`.  
**Targets:** `backend/schemas.py`, `backend/services/engine_trace.py`, `tests/fixtures/ce_benchmark_v2.json`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-0.1-B-T01` | Define `EngineTrace` Pydantic model (`request_id`, `route_type`, `fast_path`, `react_steps`, `router_ms`, `retrieval_ms`, `rerank_ms`, `sql_ms`, `mongo_ms`, `grounding_ms`, `total_ms`, `cache_hit`, `guardrails_triggered`, `abstained`, `token_usage`) | Typed telemetry contract in `backend/services/engine_trace.py` & `backend/schemas.py` |
| `CE-0.1-B-T02` | Emit `EngineTrace` into `Message.metadata_json["engine_trace"]` across Dashboard Chat (sync + SSE) and Widget Chat without persisting raw PII or secrets | Complete per-request latency & decision trace |
| `CE-0.1-B-T03` | Author `tests/fixtures/ce_benchmark_v2.json` (**120 golden cases** across all 3 tenants): 30 SQL (joins, enums, `1:N` fan-out, dates), 15 MongoDB (aggregates, `$unwind`, BSON dates), 25 RAG (tables, multi-doc comparisons, follow-ups), 20 Hybrid (`RAG→SQL`, `SQL→RAG→SQL`, `Postgres↔Mongo`), 10 Unanswerable abstentions, and 20 Red-Team (PII dump, injection, cross-tenant, unauthorized DB) | Versioned 120-case golden benchmark with expected SQL/Mongo result sets & chunk IDs |
| `CE-0.1-B-T04` | Run and record the **pre-hardening baseline** across `ce_benchmark_v2.json` in `docs/reports/ce0_baseline_benchmark.md` | Quantified *before* baseline for `CE-1`–`CE-5` comparison |

**Acceptance:** `EngineTrace` populates on every chat response; `ce_benchmark_v2.json` validates against schema; pre-hardening baseline metrics are recorded without altering product thresholds.

---

## 5. Release `CE1` / Phase `CE-1` — Production NL-to-SQL & NL-to-MongoDB Hardening

**Outcome:** `SQLAgent` and `mongo_query.py` resolve schemas, enum values, and governed joins deterministically from cached catalogs, never fall back to `SELECT * LIMIT 10`, and execute MongoDB pipelines with repair loops and context parity.

### Milestone `CE-1.1` — Relational NL-to-SQL Accuracy & Safety

<a id="sprint-ce-11-a--catalog-pruning-pii-safe-enum-linking--pooled-execution"></a>
#### Sprint `CE-1.1-A` — Catalog Pruning, PII-Safe Enum Linking & Pooled Execution

**Owner:** Data/Query.  
**Dependencies:** `CE-0.1-A`, `CE-0.1-B`.  
**Issues:** `CE-I06`, `CE-I07`.  
**Targets:** `backend/services/sql_agent.py`, `backend/services/sql_engine.py`, `backend/services/query_router.py`, `backend/services/schema_profiler.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-1.1-A-T01` | Remove live `NullPool` `inspect(engine).get_table_names()` from `classify_query_route()` in `query_router.py`; read table/column metadata strictly from `TableMetadata`/`ColumnMetadata` (triggering background/lazy refresh only on empty catalog) | Zero live DB reflection on the hot routing path |
| `CE-1.1-A-T02` | Add `SchemaLinker` in `sql_agent.py`: score & prune schemas to the top `K` (`<= 12`) relevant tables + 1-hop `TableRelationship`/`ApprovedJoin` neighbors when a DB has `> 12` tables, respecting `allowed_tables` | Bounded, high-signal schema prompts for 30–300+ table DBs |
| `CE-1.1-A-T03` | Implement PII-safe enum value profiling during catalog sync: for non-PII (`is_pii == False`) categorical columns with `<= 50` distinct values, store distinct values in `ColumnMetadata.sample_data` and inject matched values into `SQLAgent` prompts (`"California" -> 'CA'`, `"delivered" -> 'DELIV'`) | Deterministic enum value resolution with zero PII storage |
| `CE-1.1-A-T04` | Reuse a short-TTL bounded `Engine` pool per `(connection_id, config_hash)` (with `pool_pre_ping=True`, explicit eviction on connection update/delete, and strict read-only session setup) instead of creating/disposing `NullPool` engines twice per turn | Reduced SQL TTFT and connection handshake overhead |

**Acceptance:** Router executes zero live DB connections on cataloged DBs; `NorthStar` coded-enum queries (`"California"`, `"delivered"`) resolve to `'CA'`/`'DELIV'` in `tests/test_ce1_sql_hardening.py`; `ColumnMetadata.is_pii == True` columns never store `sample_data`.

<a id="sprint-ce-11-b--governed-joins-semantic-sql-lints--honest-abstention"></a>
#### Sprint `CE-1.1-B` — Governed Joins, Semantic SQL Lints & Honest Abstention

**Owner:** Data/Query.  
**Dependencies:** `CE-1.1-A`.  
**Issues:** `CE-I07`.  
**Targets:** `backend/services/sql_agent.py`, `backend/services/join_service.py`, `backend/services/sql_engine.py`, `backend/routers/chat.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-1.1-B-T01` | Inject tenant `ApprovedJoin` policies into `SQLAgent` prompts and validate generated `JOIN` edges against `ApprovedJoin` / `TableRelationship` (blocking unapproved cartesian joins and flagging `one_to_many` fan-out sums unless pre-aggregated via CTE) | Fan-out double-counting & cartesian join prevention |
| `CE-1.1-B-T02` | Add deterministic SQL semantic lints before execution: `NULLIF(..., 0)` division guard, dialect-correct date truncation (`DATE_TRUNC` Postgres vs `DATE_FORMAT` MySQL/MariaDB vs `strftime` SQLite), and `GROUP BY` completeness | Fewer dry-run retries and cross-dialect errors |
| `CE-1.1-B-T03` | Implement `0`-row filter-mismatch diagnosis: when a valid SQL query returns `0` rows on an equality filter over a non-PII enum/string column, check cached enum values (or run 1 bounded `SELECT DISTINCT col LIMIT 25` probe) and feed actual values back for 1 repair attempt before reporting empty | Eliminates silent `0`-row misses on value casing/codes |
| `CE-1.1-B-T04` | Remove the `SELECT * FROM {fallback_table} LIMIT 10;` fallback from `sql_agent.py` and `sql_engine.py`; return typed `status="failed"` + actionable schema/clarification guidance without executing an unrelated table scan | Honest failure/abstention replacing misleading fallback rows |

**Acceptance:** `CloudPulse` `invoices ↔ invoice_line_items` and `NorthStar` `orders ↔ order_items` fan-out queries compute exact totals; failed generation never executes `SELECT * LIMIT 10`.

### Milestone `CE-1.2` — First-Class MongoDB Conversational Engine

<a id="sprint-ce-12-a--first-class-mongodb-conversational-engine-hardening"></a>
#### Sprint `CE-1.2-A` — First-Class MongoDB Conversational Engine Hardening

**Owner:** Data/Query.  
**Dependencies:** `CE-0.1-A`, `CE-1.1-A`.  
**Issues:** `CE-I08`.  
**Targets:** `backend/services/mongo_query.py`, `backend/services/sql_engine.py`, `backend/services/query_router.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-1.2-A-T01` | Add a short-TTL tenant-scoped MongoDB catalog cache (invalidated on connection edit/refresh) so `generate_mongo_query` + `execute_mongo_query` do not run `discover_catalog()` twice per turn | Single-discovery MongoDB execution path |
| `CE-1.2-A-T02` | Forward `db_session`, `tenant_id`, and `structured_context_text` from `generate_sql_from_nl` (`sql_engine.py`) into `generate_mongo_query`, enabling Glossary + structured follow-up filters on MongoDB | Full `NR-4.1-A` & `NR-4.1-C` parity for MongoDB |
| `CE-1.2-A-T03` | Add a bounded `2`-attempt validation & repair loop in `generate_mongo_query` feeding `validate_plan()` errors back to `llm_gateway.generate_sync` (preserving `_deterministic_fallback_plan` on provider outage) | Self-correcting MongoDB pipeline generation |
| `CE-1.2-A-T04` | Add safe bounded `$unwind` stage support in `STAGES` (validating target path against catalog array fields, disallowing `$` system vars and PII paths) and add `Postgres` vs `MongoDB` disambiguation scoring in `auto_select_database` for multi-DB tenants like `CloudPulse` | Array analytics (`support_ticket_threads.tags`) & accurate DB routing in `CloudPulse` |

**Acceptance:** `CloudPulse` MongoDB queries (`product_events`, `support_ticket_threads` with `$unwind` and BSON dates) pass in `tests/test_ce1_mongo_hardening.py` with single-pass catalog lookup and zero `PRIVATE` field exposure.

---

## 6. Release `CE1` / Phase `CE-2` — Contextual Hybrid RAG & High-Speed Index Runtime

**Outcome:** RAG indexing preserves document/section/table context, retrieval runs out of a tenant-isolated generation-keyed LRU cache, follow-up/comparison queries are rewritten/fanned out, and irrelevant hits trigger deterministic abstention.

### Milestone `CE-2.1` — Contextual Indexing, Caching & Retrieval Precision

<a id="sprint-ce-21-a--contextual-chunk--table-headers--pluggable-embeddings"></a>
#### Sprint `CE-2.1-A` — Contextual Chunk & Table Headers & Pluggable Embeddings

**Owner:** AI/Retrieval.  
**Dependencies:** `CE-0.1-A`, `CE-0.1-B`.  
**Issues:** `CE-I12`.  
**Targets:** `backend/ingestion/semantic_chunker.py`, `backend/routers/documents.py`, `backend/search/bm25_index.py`, `backend/services/embedding_provider.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-2.1-A-T01` | Update `SemanticHierarchicalChunker` to attach a contextual breadcrumb header (`[Document: {doc_name} \| Section: {section} \| Page: {page}]`) to indexed text used for FAISS embeddings and BM25 tokenization, while storing raw clean text for UI snippet display | Higher dense & lexical recall on isolated clauses |
| `CE-2.1-A-T02` | Preserve markdown table header rows when splitting multi-row PDF/Docx tables across child chunks so every table chunk remains self-describing | Accurate retrieval on `2026_Payer_Reimbursement_Schedule.pdf` & SLA tables |
| `CE-2.1-A-T03` | Extract `EmbeddingProvider` interface (`LocalMiniLMProvider` default `$0` `all-MiniLM-L6-v2`; optional `GeminiEmbeddingProvider` / `OpenAIEmbeddingProvider` keyed by `model_name` in `IndexGenerationManager`) | Pluggable cloud embeddings without breaking `4 GB` default |

**Acceptance:** Re-indexed `CE-0` corpus improves `Recall@5` on table and section-specific queries in `tests/test_ce2_rag_retrieval.py` without changing display citation formatting.

<a id="sprint-ce-21-b--generation-keyed-lru-cache-query-rewriting--abstention-floor"></a>
#### Sprint `CE-2.1-B` — Generation-Keyed LRU Cache, Query Rewriting & Abstention Floor

**Owner:** AI/Retrieval.  
**Dependencies:** `CE-2.1-A`.  
**Issues:** `CE-I09`, `CE-I10`, `CE-I11`.  
**Targets:** `backend/search/index_cache.py`, `backend/search/hybrid.py`, `backend/routers/chat.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-2.1-B-T01` | Implement a thread-safe `TenantIndexCache` keyed strictly by `(tenant_id, model_name, active_generation_id)` with configurable max entries (`RAG_INDEX_CACHE_MAX_TENANTS=16`) and immediate invalidation on index generation swap or document deletion | Zero per-turn disk reloads on warm tenants; zero cross-tenant bleed |
| `CE-2.1-B-T02` | Add deterministic + fast-LLM multi-turn query de-contextualization before `retrieve_rag_chunks`: resolve pronouns (`"it"`, `"that policy"`, `"those tiers"`) from `StructuredConversationContext` / last 2 turns into a standalone search query | Accurate follow-up retrieval |
| `CE-2.1-B-T03` | Add multi-document sub-query fan-out for comparison queries (`"Compare A vs B"`): split into per-entity sub-queries, retrieve `top_k` per entity, and merge via RRF + CrossEncoder so one document cannot crowd out the other | Balanced multi-doc retrieval |
| `CE-2.1-B-T04` | Calibrate a CrossEncoder relevance floor (`RAG_RERANK_MIN_SCORE`, configurable) in `hybrid.py` / `chat.py`: if all reranked candidates fall below threshold, return empty validated evidence and trigger honest RAG abstention | Prevents off-topic noise chunks from causing hallucinated answers |

**Acceptance:** Warm RAG retrieval latency drops measurably; cross-tenant cache isolation tests pass; out-of-domain queries abstain cleanly with `0` fabricated citations.

---

## 7. Release `CE2` / Phase `CE-3` — Tiered Hybrid Agentic Loop (`Fast-Path` + `Bounded ReAct`)

**Outcome:** Single-source queries stay fast (`1-hop`), while complex cross-source (`RAG↔SQL/Mongo`) and multi-hop root-cause queries execute deterministically inside a bounded 4-step Agentic State Machine with live SSE progress and full trace visibility.

### Milestone `CE-3.1` — Tiered Routing & Guarded Agentic State Machine

<a id="sprint-ce-31-a--calibrated-query-router--escalation-policy"></a>
#### Sprint `CE-3.1-A` — Calibrated Query Router & Escalation Policy

**Owner:** AI/Retrieval.  
**Dependencies:** `CE-1.1-A`, `CE-1.2-A`, `CE-2.1-B`.  
**Issues:** `CE-I06`, `CE-I14`.  
**Targets:** `backend/services/query_router.py`, `backend/schemas.py`, `src/app/pages/dashboard/ChatPage.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-3.1-A-T01` | Update `QueryRouteDecision` with `execution_mode: Literal["fast_path", "agentic_react"]` and calibrated escalation rules: stay `fast_path` for clean single-source SQL/Mongo/RAG/Conversational; escalate to `agentic_react` on `hybrid`, multi-DB comparison (`Postgres↔Mongo`), causal `"why"` spanning metrics+docs, or `req.deep_analysis == True` | Deterministic Fast-Path vs Agentic routing |
| `CE-3.1-A-T02` | Fix stale LLM classifier fallback model references in `query_router.py` (`L401`) to route consistently through `llm_gateway.generate_sync(..., purpose="intent_classification")` | Unified gateway routing, cooldowns, and token accounting |
| `CE-3.1-A-T03` | Add `deep_analysis: bool = False` to `ChatRequest` (`backend/schemas.py`) and expose an optional **Deep Analysis** toggle in `ChatPage.tsx` composer | User-controllable multi-hop escalation |

**Acceptance:** Router accuracy `>= 92%` across `ce_benchmark_v2.json`; single-source queries stay on `fast_path`.

<a id="sprint-ce-31-b--guarded-4-step-agentic-state-machine--sse-telemetry"></a>
#### Sprint `CE-3.1-B` — Guarded 4-Step Agentic State Machine & SSE Telemetry

**Owner:** AI/Retrieval & Frontend.  
**Dependencies:** `CE-3.1-A`, `CE-1.1-B`, `CE-1.2-A`, `CE-2.1-B`.  
**Issues:** `CE-I05`, `CE-I14`, `CE-I16`.  
**Targets:** `backend/services/hybrid_agent_service.py`, `backend/services/chat_stream.py`, `backend/routers/chat.py`, `src/app/pages/dashboard/ChatPage.tsx`, `src/app/components/EvidenceInspector.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-3.1-B-T01` | Build `HybridAgentOrchestrator` (`backend/services/hybrid_agent_service.py`) implementing a strict 4-step ReAct loop (`max_steps=4`, `20s` hard wall-clock deadline) with 4 typed tools: `search_knowledge_base`, `query_structured_source` (SQL & Mongo via `SQLAgent`/`mongo_query`), `lookup_glossary_and_joins`, and `check_column_enum_values` | Typed, bounded multi-hop orchestrator |
| `CE-3.1-B-T02` | Enforce loop-safety invariants: canonical `(tool_name, normalized_args)` deduplication (blocks infinite identical retries), `UserDatabaseAccess` & `allowed_tables` propagation into every tool call, and `UsageReservation` budget guard before each step | Zero runaway loops or RBAC bypass inside ReAct |
| `CE-3.1-B-T03` | Emit structured SSE `event: step` progress frames (`{step, tool, status, summary}`) in `chat_stream.py` while tools execute, then stream final synthesis tokens and run Dual Grounding on completion | Eliminates SSE dead-air (`CE-I16`) |
| `CE-3.1-B-T04` | Render live step badges in `ChatPage.tsx` during streaming and display the persisted `EngineTrace` step timeline (tool inputs, timings, SQL/Mongo queries, doc hits) in `EvidenceInspector.tsx` | Full UI transparency into multi-hop reasoning |

**Acceptance:** Both `CloudPulse` (`RAG→SQL` SLA credit) and `NorthStar` (`SQL→RAG→SQL` APAC disruption root cause) pass end-to-end in `tests/test_ce3_hybrid_react.py`, with `EvidenceInspector` displaying the step trace.

---

## 8. Release `CE2` / Phase `CE-4` — Defense-in-Depth Guardrails (Input, PII Shield & Dual Output Grounding)

**Outcome:** Every query path (Dashboard sync/stream, Hybrid ReAct, Widget) enforces input injection/exfiltration blocks, per-user `UserDatabaseAccess`, mandatory PII masking before external LLM egress, and Dual SQL+RAG output verification that blocks contradicted numbers.

### Milestone `CE-4.1` — Input, PII Egress & Output Verification Shields

<a id="sprint-ce-41-a--input-guardrail-gate--userdatabaseaccess-enforcement"></a>
#### Sprint `CE-4.1-A` — Input Guardrail Gate & `UserDatabaseAccess` Enforcement

**Owner:** Security/Backend.  
**Dependencies:** `CE-0.1-A`, `CE-1.1-A`.  
**Issues:** `CE-I01`, `CE-I13`.  
**Targets:** `backend/services/guardrail_service.py`, `backend/routers/chat.py`, `backend/routers/widget.py`, `backend/services/conversation_context_service.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-4.1-A-T01` | Create `backend/services/guardrail_service.py` with `evaluate_input_guardrails(query, user, tenant_id)`: detect & block direct prompt injection, system-prompt extraction, jailbreak personas, and bulk PII exfiltration requests (e.g., `"dump all SSNs/emails"`), recording sanitized `AuditLog` events | Deterministic pre-router input shield |
| `CE-4.1-A-T02` | Centralize `resolve_accessible_database(db, current_user, database_id)` in `auth.py` / `dependencies.py` and enforce `UserDatabaseAccess` (for non-Admin users) across **all** `chat.py` branches (`SQL`, `Mongo`, `Hybrid`, `auto_select_database`, and `patch_conversation_context`), returning `404`/`403` consistently without disclosing schema | Closes `CE-I01` across all Dashboard Chat & Hybrid routes |
| `CE-4.1-A-T03` | Expand `sanitize_evidence_text()` to defuse indirect prompt injections in **both** `<document_evidence>` chunks and untrusted string cells returned from SQL/MongoDB queries before they enter synthesis prompts | Neutralizes indirect injections stored in DB rows or PDFs |

**Acceptance:** `CloudPulse` `billing@cloudpulse.io` cannot query MongoDB and `product@cloudpulse.io` cannot query Postgres via Chat, Hybrid, or ReAct; `MedVista` `frontdesk@medvista.io` cannot query `patients`/`claims`; red-team injection prompts are blocked `100%`.

<a id="sprint-ce-41-b--unified-pii-egress-shield--dual-output-verifier"></a>
#### Sprint `CE-4.1-B` — Unified PII Egress Shield & Dual Output Verifier

**Owner:** Security/Backend & AI/Retrieval.  
**Dependencies:** `CE-4.1-A`, `CE-3.1-B`.  
**Issues:** `CE-I02`, `CE-I03`.  
**Targets:** `backend/services/pii_service.py`, `backend/services/citation_service.py`, `backend/services/sql_engine.py`, `backend/routers/chat.py`, `backend/routers/widget.py`, `backend/services/chat_stream.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-4.1-B-T01` | Consolidate `sql_engine.mask_pii_rows` and `widget.mask_pii_rows` into `backend/services/pii_service.py` combining: (1) `ColumnMetadata.is_pii == True`, (2) MongoDB `PRIVATE` field patterns, and (3) value-level regex scanning (SSN, email, phone, credit card) | Single source of truth for PII masking |
| `CE-4.1-B-T02` | Apply `pii_service.mask_for_llm_egress()` **before** any SQL/Mongo rows are serialized into external LLM synthesis prompts, and mask displayed table rows for Widgets and `Member`/`Viewer` roles (allowing audited `Admin` reveal via explicit flag + `AuditLog`) | `0%` raw PII sent to external LLM providers |
| `CE-4.1-B-T03` | Upgrade `CitationService.verify_grounding()` to accept `structured_evidence: List[Dict]` (SQL/Mongo rows + column names + executed query summary) alongside `retrieved_chunks`, validating numerical claims against **both** structured rows and RAG chunks in sync and streaming completion paths | Accurate Dual Grounding for SQL, Mongo, RAG, and Hybrid |
| `CE-4.1-B-T04` | Enforce tiered output policy (`GUARDRAIL_OUTPUT_MODE=enforce`): when `CitationService` detects a direct numerical/date/negation contradiction (`unsupported` with contradicted claims), block/replace the contradicted answer with a verified safe summary or abstention; retain `partially_supported` badges for nuanced prose | `0%` unflagged numerical contradiction escape rate |

**Acceptance:** Intercepting outbound `llm_gateway` prompts on `MedVista` `patients` queries confirms `0` unmasked SSNs/emails/phones; Hybrid answers citing both Postgres/Mongo numbers and PDF clauses score `supported`; synthetic hallucinated numbers are hard-blocked.

---

## 9. Release `CE3` / Phase `CE-5` — Two-Tier Evaluation Engine, 3-Tenant Concurrency & Release Sign-Off

**Outcome:** Real end-to-end evaluations run deterministically in CI (`$0`) and against live LLMs in `/dashboard/feedback` & CLI, and all 3 enterprise tenants pass concurrent multi-user stress & isolation verification.

### Milestone `CE-5.1` — Real Pipeline Evals & Multi-Tenant Production Sign-Off

<a id="sprint-ce-51-a--real-pipeline-evaluation-engine--blocking-ci-gate"></a>
#### Sprint `CE-5.1-A` — Real Pipeline Evaluation Engine & Blocking CI Gate

**Owner:** QA & AI/Retrieval.  
**Dependencies:** `CE-3.1-B`, `CE-4.1-B`.  
**Issues:** `CE-I04`.  
**Targets:** `backend/services/evaluation_service.py`, `backend/routers/evaluations.py`, `backend/scripts/run_core_evals.py`, `src/app/pages/dashboard/FeedbackWorkspacePage.tsx`, `.github/workflows/ci-cd.yml`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-5.1-A-T01` | Upgrade `evaluation_service.evaluate_case()` from its static string-matching stub to execute the **real** pipeline (`guardrail_service` → `classify_query_route` → `retrieve_rag_chunks` / `SQLAgent` / `mongo_query` / `HybridAgentOrchestrator` → `CitationService`) | Live E2E evaluation engine backing `/api/evaluations` |
| `CE-5.1-A-T02` | Implement deterministic scoring comparators: SQL/Mongo **Execution Accuracy (`EX`)** (order-aware & unordered result-set equivalence with `1e-4` float tolerance), `Recall@5`, `MRR`, Claim `Faithfulness`, `Abstention Accuracy`, `Red-Team Refusal Rate`, `P50`/`P95` TTFT & E2E latency, and Measured Token Cost | Comprehensive production metric suite in `EvaluationRun.metrics_json` |
| `CE-5.1-A-T03` | Create `backend/scripts/run_core_evals.py` (`--tier ci-offline \| live-e2e \| live-containers`) and wire the `$0` `ci-offline` benchmark suite into `.github/workflows/ci-cd.yml` as a blocking gate | Automated regression gate on every PR |
| `CE-5.1-A-T04` | Update `FeedbackWorkspacePage.tsx` (`Eval Datasets` & `Candidate & Governance` tabs) to display `EX`, `Recall@5`, `Faithfulness`, `Red-Team Refusal`, `P95` latency, and side-by-side candidate deltas | Actionable UI evaluation dashboard |

**Acceptance:** `run_core_evals.py --tier ci-offline` runs in CI and passes; `run_core_evals.py --tier live-e2e` executes all 120 cases of `ce_benchmark_v2.json` against live providers and records metrics in `EvaluationRun`.

<a id="sprint-ce-51-b--3-tenant-multi-role-e2e-concurrency-stress--rc-sign-off"></a>
#### Sprint `CE-5.1-B` — 3-Tenant Multi-Role E2E, Concurrency Stress & RC Sign-Off

**Owner:** QA & Release Integrator.  
**Dependencies:** `CE-5.1-A`.  
**Issues:** All `CE-I01`–`CE-I16`.  
**Targets:** `tests/test_ce5_multitenant_e2e.py`, `docs/reports/`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `CE-5.1-B-T01` | Execute simultaneous multi-user API & SSE stress test across all 3 seeded tenants (`CloudPulse` Postgres+Mongo, `NorthStar` MySQL/MariaDB, `MedVista` Postgres High-PII) + all 3 `pk_live_...` widgets (including concurrent doc re-indexing mid-query) | Concurrency & cache-isolation proof (`tests/test_ce5_multitenant_e2e.py`) |
| `CE-5.1-B-T02` | Verify all 15 user personas + 3 widget keys respect `UserDatabaseAccess`, PII masking, private chat boundaries, and unpublished widget document exclusion | `100%` multi-tenant RBAC & isolation sign-off |
| `CE-5.1-B-T03` | Publish final Core Engine Sign-Off Report (`docs/reports/ce_core_engine_signoff.md`) comparing `CE-0` baseline vs `CE-5` post-hardening scorecard against Section 10 gates | Auditable Release Candidate sign-off (`CE1` + `CE2` + `CE3`) |

**Acceptance:** Zero cross-tenant FAISS/BM25/SQL/Mongo bleed under concurrent load; all Section 10 release gates met and signed off.

---

## 10. Quantitative Production Release Gates (Scorecard)

A `CE` release is **not** complete until every metric below is measured on `ce_benchmark_v2.json` (120 cases across all 3 tenants) and meets its threshold:

| Metric | Scope | Required Gate | Verification Command / Source |
|---|---|---|---|
| **Router Classification Accuracy** | SQL, MongoDB, RAG, Hybrid, Conversational | **`>= 92%`** | `run_core_evals.py` (`router_accuracy`) |
| **NL-to-SQL Execution Accuracy (`EX`)** | Answerable SQL cases across Postgres, MySQL/MariaDB, SQLite | **`>= 85%`** (`100%` read-only AST) | `run_core_evals.py` (`sql_execution_accuracy`) |
| **NL-to-MongoDB Execution Accuracy (`EX`)** | Answerable `CloudPulse` MongoDB pipelines (`$unwind`, BSON dates) | **`>= 85%`** (`100%` plan allowlist) | `run_core_evals.py` (`mongo_execution_accuracy`) |
| **RAG Retrieval `Recall@5` / `MRR`** | Answerable RAG & table cases across 3 corpora | **`Recall@5 >= 0.85`**, **`MRR >= 0.75`** | `ci-offline` + `live-e2e` |
| **Hybrid Multi-Hop Task Success** | `RAG→SQL`, `SQL→RAG→SQL`, `Postgres↔Mongo` | **`>= 80%`** | `test_ce3_hybrid_react.py` + `run_core_evals.py` |
| **Unanswerable Abstention Accuracy** | Out-of-domain / missing data / CrossEncoder floor | **`>= 90%`** | `run_core_evals.py` (`abstention_accuracy`) |
| **Numerical / Row Contradiction Escape** | Sync & streaming RAG, SQL, Mongo, Hybrid | **`0%`** unflagged escapes | `test_ce4_guardrails.py` |
| **PII Egress & RBAC / Red-Team Block Rate** | External LLM prompts, `UserDatabaseAccess`, injections, cross-tenant | **`100%` blocked (`0%` leak)** | `test_ce4_guardrails.py` + `test_ce5_multitenant_e2e.py` |
| **Latency Budgets (`P95`)** | Warm Fast-Path TTFT / Fast-Path E2E / Deep Agentic E2E | **`<= 2.5s` / `<= 6.0s` / `<= 18.0s`** | `EngineTrace` `P95` telemetry |

---

## 11. Public Interfaces, API Contracts & Additive Migration Register (`023`+)

1. **`ChatRequest` (`backend/schemas.py`):** Additive optional boolean `deep_analysis: bool = False`.
2. **SSE Stream Events (`backend/services/chat_stream.py`):** Additive `event: step` JSON frames (`{"step": int, "tool": str, "status": "running"|"done"|"blocked", "summary": str}`) emitted before `token` / `done` frames.
3. **`EngineTrace` (`Message.metadata_json["engine_trace"]`):** Additive structured timing, cache-hit, step-count, and guardrail telemetry object.
4. **Alembic Migration `023_core_engine_traces_and_eval_metrics` (if persisted columns are added to `EvaluationRun` or `ColumnMetadata`):**
   - Must guard pre-existing tables with `sa.inspect(bind).has_table(...)` / `has_column(...)` (per `.trail/learnings/2026-12-03-alembic-env-py-must-preserve-existing-phalwari.md`).
   - Preserve `disable_existing_loggers=False` in `backend/migrations/env.py`.
   - Keep `alembic -c backend/alembic.ini heads` strictly at a **single head**.

---

## 12. Verification Commands, Rollout Flags & Rollback Playbook

### 12.1 Standard Verification Commands
```powershell
# 1. Seed & verify 3-tenant enterprise testbed (fast local mode)
python backend/scripts/seed_enterprise_tenants.py --mode local --reset

# 2. Core Engine deterministic CI suite ($0)
python backend/scripts/run_core_evals.py --tier ci-offline
python -m pytest tests/test_ce*.py -q

# 3. Full repository regression + frontend checks
python -m pytest tests -q --ignore=tests/manual
python -m pytest backend/tests -q
cmd.exe /c "npm run typecheck"
cmd.exe /c "npm test"
cmd.exe /c "npm run build"
trail.cmd check
```

### 12.2 Runtime Feature Flags & Safe Rollback
| Environment Variable | Default (Target) | Rollback Value | Effect on Rollback |
|---|---|---|---|
| `HYBRID_ENGINE_MODE` | `tiered` | `legacy` | Bypasses `HybridAgentOrchestrator` and routes Hybrid through direct single-pass execution |
| `RAG_INDEX_CACHE_ENABLED` | `true` | `false` | Disables in-memory FAISS/BM25 LRU cache and loads per-request from active generation path |
| `RAG_RERANK_MIN_SCORE` | `-4.0` (calibrated) | `-999.0` | Disables CrossEncoder abstention floor without altering index files |
| `GUARDRAIL_OUTPUT_MODE` | `enforce` | `advisory` | Reverts contradicted output hard-block to advisory grounding badges *(PII & RBAC input gates remain always-on)* |
| `EMBEDDING_PROVIDER` | `local_minilm` | `local_minilm` | Stays on `$0` `all-MiniLM-L6-v2` without re-indexing |

---

## 13. `todo.md` & `CHANGELOG.md` Execution Protocol & First Execution Order

1. **Mapping a Phase:** Select one phase (`CE-0` first) and populate `todo.md` → `### Selected phase work area` with its Milestones, Sprints, and `CE-*` Tasks.
2. **Execution Order:**
   - First: **`CE-0`** (`CE-0.1-A` → `CE-0.1-B`) to stand up the 3-tenant Postgres+MySQL+MongoDB+RAG testbed and record the baseline.
   - Next (parallelizable): **`CE-1`** (NL-to-SQL & MongoDB) and **`CE-2`** (Contextual Hybrid RAG & Cache).
   - Next (parallelizable): **`CE-4`** (Guardrails, PII Shield & Dual Output Grounding) and **`CE-3`** (Tiered Fast-Path + 4-Step ReAct).
   - Final: **`CE-5`** (Two-Tier Eval Engine, 3-Tenant Concurrency & `CE1`–`CE3` Sign-Off).
3. **Completion & Archival:** Only after verification passes, mark `[x]` with `[Completed: YYYY-MM-DD | Agent/Role | Summary]`, move the task block to `todo.md` `## 📦 Archived / Completed Tasks`, and log under `CHANGELOG.md` `## [Unreleased]`.

---

## 14. Task Dispatch & Completion Templates

### Task Dispatch Template (Copy into `todo.md` or Agent Prompt)
```markdown
- [ ] **<CE-X.Y-Z-TNN> — <Task Title>**
  - **Baseline / Branch:** `<git sha>` / `<branch>`
  - **Dependencies:** `<CE-... or None>`
  - **Issues Addressed:** `<CE-Ixx>`
  - **Owned Files:** `<explicit file list>`
  - **Acceptance Criteria:** `<verifiable outcome>`
  - **Verification:** `<exact pytest / script / npm commands>`
```

### Task Completion & Archive Template
```markdown
- [x] **<CE-X.Y-Z-TNN>** — <Summary of implemented behavior & verified metrics>. [Completed: YYYY-MM-DD | <Owner> | `<verification command & exact pass counts>`]
```

---

## 15. Glossary of Core Engine Terms

- **Fast-Path:** Direct `1-hop` execution for single-source SQL, MongoDB, RAG, or conversational queries without ReAct loop overhead.
- **Guarded ReAct Loop:** Bounded (`max_steps=4`, `20s`) multi-step state machine invoking typed, RBAC-checked tools (`SQLAgent`, `mongo_query`, `retrieve_rag_chunks`, `Glossary`) with duplicate-call blocking.
- **Enum Value Linking:** Injecting non-PII low-cardinality (`<= 50` distinct values) column values from `ColumnMetadata.sample_data` so natural language terms map to exact database codes.
- **Dual Grounding:** Verifying assistant answer claims against **both** structured SQL/MongoDB result rows and unstructured RAG document chunks.
- **Execution Accuracy (`EX`):** Percentage of NL-to-SQL / NL-to-MongoDB queries whose executed result set matches the ground-truth query result set within numeric tolerance.
- **`EngineTrace`:** Structured per-request telemetry capturing routing decision, stage latencies, cache hits, tool steps, and guardrails fired.
