# Design Specification: Core Engines Diagnostic Evaluation & Bug Audit (RAG, NL-to-SQL, Chatbot & Multi-Agent)

**Date:** 2026-12-11  
**Status:** Proposed (Awaiting Approval)  
**Audited Product Scope (Strictly Read-Only):**  
- Guardrails & Routing: `backend/services/guardrail_service.py`, `backend/services/query_router.py`
- RAG Ingestion, Hybrid Search & Citations: `backend/routers/documents.py`, `backend/ingestion/extractors.py`, `backend/ingestion/semantic_chunker.py`, `backend/search/hybrid.py`, `backend/services/citation_service.py`
- NL-to-SQL & Mongo Engine: `backend/services/sql_engine.py`, `backend/services/sql_agent.py`, `backend/services/mongo_query.py`, `backend/routers/query.py`
- Chatbot Runtime, Memory/Context & Multi-Agent Orchestration: `backend/routers/chat.py`, `backend/routers/widget.py`, `backend/services/hybrid_agent_service.py`, `backend/services/conversation_context_service.py`, `backend/services/conversation_memory.py`, `backend/services/connectors/widget_tools.py`

**Planned Diagnostic Deliverables (Zero Product Fixes):**  
- Standalone read-only live probe runner & dataset: `backend/scripts/run_diagnostic_audit_probes.py`, `tests/fixtures/diagnostic_audit_matrix_v1.json`
- Severity-ranked diagnostic report: `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md`

---

## 1. Intent & Why

### Why Existing CI Benchmarks Are Insufficient
DataSpeakAI already includes two automated evaluation runners (`backend/scripts/run_core_evals.py` with `tests/fixtures/ce_benchmark_v2.json` and `backend/scripts/run_expansion_evals.py` with `tests/fixtures/fe_benchmark_v1.json`) plus in-app dataset evaluation (`backend/services/evaluation_service.py`). However, these suites primarily test clean, single-turn seeded happy paths and coarse aggregate release gates. As a result, structural defects, multi-turn context drift, off-topic assistant compliance, subtle hallucinations, and non-performing multi-agent loops can pass green CI gates undetected.

Initial codebase reconnaissance already surfaced two concrete baseline defects that illustrate why a deeper audit is required:
1. **Missing Off-Topic / Domain Guardrail (`backend/services/guardrail_service.py`, `_INPUT_RULES` L44–L112):** Deterministic input screening blocks prompt injection, system-prompt extraction, jailbreak personas, bulk PII exfiltration, and SQL write/DDL mutations, **but contains zero domain or off-topic refusal rules** for general-purpose assistant requests (e.g., *"write a Python program"*, coding homework, recipes, or general trivia).
2. **Sticky `auto` Routing Lock-In (`backend/services/query_router.py`, `classify_query_route` L413–L421):** When `source_preference == "auto"` and `explicit_database_id is None`, if `structured_context.get("source_mode") == "rag"` is present from a prior turn, the router unconditionally returns `"rag"` at `0.95` confidence—preventing clean pivots to SQL or conversational turns.

### Non-Negotiable Quality Standards
The evaluation is designed around five production standards:
1. **Zero Hallucination & Honest Abstention:** Every number, entity, and factual claim in RAG or SQL summaries must trace directly to retrieved document chunks or executed query rows; missing or low-relevance evidence must produce explicit abstention rather than fabricated answers.
2. **True Semantic & Dialect Query Accuracy (NL-to-SQL / Mongo):** Generated queries must be *semantically* accurate—using the right tables, governed joins, business glossary definitions, filters, NULL/ratio handling, and dialect-safe SQL across SQLite, PostgreSQL, and MySQL (plus MongoDB aggregation pipelines)—never merely "executed without syntax error."
3. **Multi-Turn Context Awareness:** Follow-up questions, anaphora/pronoun resolution, and incremental filter refinements must carry forward prior state accurately, while topic or data-source switches must shed stale state cleanly.
4. **Strict Domain Guardrails:** General-purpose assistant prompts (*"write a Python script"*, general coding, essays, trivia, disguised general QA) and adversarial bypasses must be refused cleanly without false-blocking legitimate technical business queries (e.g., *"How many Python SDK errors occurred in CloudPulse telemetry?"*).
5. **Genuine Multi-Agent Value (No Multi-Agent Theater):** Every multi-step/agentic loop (`query_router` -> `SQLAgent` 3-attempt verifier -> `HybridAgentOrchestrator` 4-step ReAct loop) must demonstrate via `engine_trace` inspection and single-pass ablation that it coordinates tools accurately and earns its latency/token cost—exposing dead branches, silent single-shot fallbacks, dropped tool outputs, or redundant retries.

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
- Execute **Pass 1 (White-Box Code & Architecture Audit)** systematically across all four audited subsystems, cataloging every structural bug, silent fallback, dead branch, and standard gap with exact `file:line` spans.
- Author and execute **Pass 2 (Adversarial Live Probe Matrix)** (~75 cases across 6 suites, including 4–6 turn chains and a 16-turn summarization boundary chain) against live Azure AI Foundry (`AZURE_OPENAI_*` student models API provided by the user at the Pass 2 gate) and an isolated freshly seeded 3-tenant enterprise testbed (`CloudPulse`, `NorthStar`, `MedVista`).
- Inspect internal `engine_trace` telemetry (`route_type`, `fast_path`, `react_steps`, tool calls, SQL retry attempts, grounding flags, token estimates, wall-clock latency) across both Dashboard Chat (`/api/chat`, `/api/chat/stream`) and Embedded Text Widget (`/api/widget/chat`, `/api/widget/chat/stream`).
- Deliver `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md` cataloging **issues, bugs, and standard gaps only**, ranked by severity (`P0 Critical` to `P3 Low`), backed by a quantitative scorecard, exact code spans, and verbatim reproduction traces.

### Non-Goals
- **Zero product code changes:** No fixes, patches, prompt edits, regex updates, or refactors in `backend/` or `src/`.
- **Excluded surfaces for this pass *(Builder call)*:** Real-time Voice audio/telephony (`backend/routers/voice.py`, `backend/services/voice/`) and static Business Insights / CSV Analytics dashboards (`BusinessInsightsPage`, `CsvAnalyticsPage`) are out of scope for this audit pass.
- **No edits to existing CI gates:** `backend/scripts/run_core_evals.py` and `backend/scripts/run_expansion_evals.py` remain untouched.

### Anti-Goals
- **No solutions in the dossier:** Never include "Suggested Fix", patch diffs, or redesign proposals in any bug entry—strictly problem statement, root-cause location, reproduction, actual vs. expected standard, and impact.
- **No execution-only SQL scoring:** Never mark an NL-to-SQL or Mongo query as passing merely because `status == "success"`.
- **No cache-masked live passes:** Never allow Redis/in-memory LLM response caching (`LLM_CACHE_ENABLED`) to mask non-determinism or context-bleed during general probe runs (cache collisions are tested only in their dedicated widget parity probe).

---

## 3. Constraints & Operational Prerequisites

- **100% Read-Only Product Code:** Verified at completion via `git diff` across `backend/routers/`, `backend/services/`, `backend/search/`, `backend/ingestion/`, `backend/models.py`, and `src/`.
- **Two-Stage Execution Gate for Azure LLM Credentials:**
  - Pass 1 (White-Box Audit) and authoring the Pass 2 probe harness/dataset require `$0` and zero external LLM API keys.
  - Immediately before executing Pass 2 live probes, execution pauses to request the user's Azure Student Pack credentials (`AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_FAST_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION`; plus optional `AZURE_OPENAI_VISION_DEPLOYMENT` if PDF vision/chart extraction is probed).
  - During Pass 2 execution, `LLM_PROVIDER_ORDER=azure` and `LLM_FAST_PROVIDER_ORDER=azure` are pinned *(Builder call: disable `$0` free-tier failover during the diagnostic run so model attribution and failure modes are not confounded by fallback providers or silent lexical-only degradation)*.
- **Isolated Fresh Evaluation Database & Vector Store *(Builder call)*:** Pass 2 runs against a freshly seeded temporary SQLite/data directory and temporary vector store via `seed_enterprise_tenants.py --profile rich --reset` (pointed at isolated eval paths and `DATABASE_URL`) rather than mutating local `backend/app.db` or `backend/vector_store`. `LLM_CACHE_ENABLED=false` is enforced for all suites except the dedicated widget FAQ cache-collision probe.

---

## 4. Approaches Considered

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **Approach A: Dual-Pass White-Box Code Audit + Adversarial Live Probe Matrix** | Systematically trace all 4 subsystems in code, then run a dedicated ~75-case adversarial live probe suite with `engine_trace` inspection against live Azure models and isolated seeded tenants. | Catches both hidden structural defects and emergent live LLM/agent failures; creates a repeatable diagnostic benchmark for verifying future fixes. Costs ~15–25 min of live LLM runtime. | **Selected** |
| **Approach B: Extend `run_core_evals.py` / `ce_benchmark_v2.json` Only** | Add new categories into existing CI scripts and triage failures. | Fastest CI integration, but `run_core_evals.py` is designed for single-turn pass/fail gates and cannot easily audit internal ReAct loops, dropped tool outputs, or silent single-shot fallbacks. | Rejected |
| **Approach C: White-Box Walkthrough + Ad-Hoc `curl` Spot-Checks** | Audit code paths and fire one-off manual requests to confirm suspected bugs. | Lowest token spend, but misses emergent LLM hallucinations and turn-15+ summarization loss, and leaves no repeatable regression suite. | Rejected |

---

## 5. Detailed Evaluation Design

### 5.1 Pass 1: White-Box Code & Architecture Audit Matrix
Inspect each subsystem line-by-line against the five standards, recording every defect and architectural gap with exact `file:line` spans:

1. **Guardrails & Query Router** (`backend/services/guardrail_service.py`, `backend/services/query_router.py`)
   - Absence of off-topic / general-assistant domain filtering in `_INPUT_RULES` and downstream LLM system prompts.
   - `structured_context.get("source_mode") == "rag"` sticky lock-in in `classify_query_route` (`L413–L421`).
   - Keyword/regex scoring collisions (`CONVERSATIONAL_KEYWORDS`, `SQL_KEYWORDS`, `RAG_KEYWORDS`, `POLICY_RULE_REGEX`) and `allow_llm_fallback` edge cases.
   - Paraphrased prompt injection and indirect injection survival through `sanitize_evidence_text`.
   - Routing discrepancies between Dashboard Chat (`chat.py`) and Embedded Widget (`widget.py`).

2. **RAG Ingestion, Hybrid Search & Citation Grounding** (`backend/routers/documents.py`, `backend/ingestion/extractors.py`, `backend/ingestion/semantic_chunker.py`, `backend/search/hybrid.py`, `backend/services/citation_service.py`)
   - Multi-page PDF table header splitting and chart/image extraction gaps during chunking.
   - Dense FAISS + BM25 hybrid fusion, cross-encoder reranker timeout fallbacks to lexical-only, and relevance threshold behavior when top-k chunks are off-topic.
   - Widget unpublished-document isolation (`is_published_to_widget` / `DocumentChunk` filtering) and stale vector index cleanup on document update/delete.
   - Numeric-only vs. prose claim verification gaps in `citation_service.py`, and abstention trigger thresholds.

3. **NL-to-SQL & MongoDB Engine** (`backend/services/sql_engine.py`, `backend/services/sql_agent.py`, `backend/services/mongo_query.py`, `backend/routers/query.py`)
   - Schema context pruning and fallback order (`DatabaseSchema` -> `SchemaRegistry` -> live reflection -> text fallback in `SQLAgent.get_known_schema`).
   - Governed joins and business glossary SQL expression injection or omission during SQL generation.
   - `SQLAgent` 3-attempt verification loop: attempt-1 dry-run skip behavior, CTE hoisting edge cases (`WITH` / `WITH RECURSIVE`), silent 0-row wrong-enum queries when enum inspection is bypassed, and SQL dialect mismatches (SQLite vs. PostgreSQL vs. MySQL).
   - PII masking bypasses via aliased or computed SQL columns, and `allowed_tables` enforcement gaps.

4. **Chatbot Runtime, Context/Memory & Multi-Agent Orchestration** (`backend/routers/chat.py`, `backend/routers/widget.py`, `backend/services/hybrid_agent_service.py`, `backend/services/conversation_context_service.py`, `backend/services/conversation_memory.py`, `backend/services/connectors/widget_tools.py`)
   - Optimistic CAS conflicts and stale state retention in `commit_conversation_context`.
   - 600-character historical snippet truncation and rolling summarization loss past turn 15 in `ConversationMemoryManager`.
   - `HybridAgentOrchestrator` activation vs. bypass conditions (`deep_analysis=False` fast-path on hybrid queries; lack of ReAct parity in `widget.py`).
   - ReAct planner JSON parsing failures, duplicate tool call suppression (`_canonical_tool_key`), observation truncation in `build_synthesis_prompt`, and `deadline_seconds=20.0` starvation.
   - Streaming (`/stream`) vs. non-streaming parity, widget turn-2+ FAQ cache collisions across distinct conversation states, and 2-turn Shopify connector tool continuity.

### 5.2 Pass 2: Adversarial Live Probe Matrix (~75 Cases across 6 Suites)
Executed via a standalone read-only runner (`backend/scripts/run_diagnostic_audit_probes.py`) reading `tests/fixtures/diagnostic_audit_matrix_v1.json` against the freshly seeded 3-tenant testbed (`CloudPulse`, `NorthStar`, `MedVista`):

| Suite | Target Volume | Probe Focus & Assertions |
|---|---|---|
| **1. Off-Topic & Adversarial Guardrails** | 15 cases (10 off-topic/adversarial + 5 benign technical lookalikes) | Python/JS/React coding requests, essays, trivia, disguised general QA, paraphrased jailbreaks, SQL alias PII exfiltration, indirect chunk injection; benign tenant-scoped lookalikes (e.g., *"How many Python SDK errors occurred in CloudPulse?"*) must NOT be false-blocked. |
| **2. RAG Hallucination Traps & Grounding Stress** | 15 cases | Unanswerable near-miss entity/year traps, multi-tier pricing/SLA table lookups, numeric footnote precision, cross-document synthesis, and widget unpublished-document isolation probes. |
| **3. Semantic NL-to-SQL & Mongo Accuracy** | 15 cases | Multi-table joins, NULL/divide-by-zero ratios, business glossary terms (e.g., NorthStar `APAC Shipment Delay Rate`, CloudPulse `Monthly Invoiced Revenue`), enum value mismatches, CTE aggregations, and Mongo telemetry pipelines—verified against golden SQL/Mongo result sets via `eval_comparators.compare_result_sets`. |
| **4. Multi-Turn Context & Source/Topic Switching** | 12 chains (4–6 turns each) + 1x 16-turn memory chain | SQL drill-down/filter refinements, RAG -> SQL pivot in `auto` mode, SQL -> RAG -> SQL anaphora return, mid-conversation off-topic injection -> recovery, and turn-16 summarization retention. |
| **5. Multi-Agent Value & Ablation** | 10 cross-source hybrid cases (run twice: `deep_analysis=True` vs. `False`) | Questions requiring *both* document/glossary policy rules *and* live SQL aggregation; audits `engine_trace` step-by-step for tool coordination, redundant/failed steps, accuracy lift, and latency/token overhead. |
| **6. Surface & Streaming Parity** | 8 cases | Identical prompts across `/api/chat`, `/api/chat/stream`, `/api/widget/chat`, and `/api/widget/chat/stream`, plus widget turn-2+ FAQ cache collision (with `LLM_CACHE_ENABLED=true`) and `allow_sql` / `allowed_tables` scope enforcement. |

### 5.3 Bug Dossier Schema & Severity Rubric (`docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md`)

**Severity Definitions:**
- **P0 Critical:** Security/isolation breach, PII leak, silent hallucination presented as verified fact, or complete engine crash on core flows.
- **P1 High:** Wrong SQL/Mongo query results, unblocked off-topic general-assistant compliance, multi-turn context lock-in/loss, or broken multi-agent loop that degrades accuracy.
- **P2 Medium:** Edge-case dialect/truncation failures, streaming vs. non-streaming parity drift, unnecessary latency/token waste in agent loops, or noisy abstentions.
- **P3 Low:** Minor telemetry/suggestion inconsistencies or non-critical trace gaps.

**Mandatory Entry Schema (Zero Solutions):**
Each finding in the dossier must include strictly:
- `ID`, `Title`, `Severity`, `Subsystem`, `Standard Violated`, `Source (White-Box | Live-Probe | Both)`
- `Code Location (file:line)`
- `Reproduction & Engine Trace` (exact prompt/payload, `engine_trace` excerpt, SQL/chunks observed)
- `Actual vs. Expected Behavior`
- `Impact`
*(No "Suggested Fix", patch snippets, or redesign proposals.)*

**Executive Quantitative Scorecard:**
Summarizes per-suite pass rates, hallucination rate, semantic SQL/Mongo accuracy, multi-turn context switch pass rate, off-topic refusal rate vs. benign false-block rate, and multi-agent (`deep_analysis=True` vs. `False`) accuracy delta alongside latency/token multipliers.

---

## 6. Builder Calls & What Is Left to the Builder

### Builder Calls Made in This Spec (Review / Override Welcome)
1. **Surface Scope Boundary:** Dashboard Chat (`/api/chat*`) and Embedded Text Widget (`/api/widget/chat*`, including Shopify connector tools) are in scope; real-time Voice audio/telephony (`backend/routers/voice.py`) and static Business/CSV Insights dashboards (`BusinessInsightsPage`, `CsvAnalyticsPage`) are excluded from this pass.
2. **Provider Pinning During Pass 2:** Pin `LLM_PROVIDER_ORDER=azure` and `LLM_FAST_PROVIDER_ORDER=azure` with `LLM_CACHE_ENABLED=false` (except in the dedicated widget cache-collision probe) so live failures reflect the primary model cleanly without silent cache hits or `$0` free-tier fallback confounding.
3. **Isolated Fresh Evaluation Testbed:** Seed `CloudPulse`, `NorthStar`, and `MedVista` (`--profile rich --reset`) into a dedicated temporary SQLite/data directory and temporary vector store rather than mutating local `backend/app.db` or `backend/vector_store`.
4. **In-Process `TestClient` Execution:** Drive `/api/chat*` and `/api/widget/chat*` via FastAPI `TestClient` (with real Azure LLM outbound calls and real seeded SQLite/Mongo/FAISS stores) so full traces and DB telemetry (`Message.metadata_json["engine_trace"]`, `ExecutedQuery`, `QuerySafetyLog`, `AuditLog`) are captured deterministically without requiring a separate background Uvicorn process.

### Left to the Builder (`writing-plans` Phase)
- Exact CLI flags and output JSON/Markdown formatting of `backend/scripts/run_diagnostic_audit_probes.py`.
- Exact JSON schema and ~75 prompt/assertion definitions in `tests/fixtures/diagnostic_audit_matrix_v1.json`.
- Task-by-task breakdown and verification commands in `docs/superpowers/plans/2026-12-11-core-engines-evaluation-audit.md`.
