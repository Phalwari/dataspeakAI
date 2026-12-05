# Phase CE-3 Design — Tiered Hybrid Agentic Loop (Fast-Path + Bounded ReAct)

**Date:** 2026-12-05  
**Release / Phase:** Release `CE2` / Phase `CE-3` ([Core Hybrid Engine Hardening Pathway](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/update_trail_branch_main/docs/core_engine_hardening_pathway.md))  
**Task Tracker:** [todo.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/update_trail_branch_main/todo.md) (`CE-3.1-A`, `CE-3.1-B` — 7 tasks)  
**Baseline Revision:** `fa58098` (`main`, Alembic head `022_structured_conversation_context`)  
**Status:** Approved

---

## 1. Intent & Why

Phases `CE-0`, `CE-1`, and `CE-2` established the 3-tenant enterprise testbed (`CloudPulse`, `NorthStar`, `MedVista`), `EngineTrace` telemetry, hardened NL-to-SQL / NL-to-MongoDB, and cached contextual Hybrid RAG. Code inspection and the `CE-0` baseline confirmed four concrete gaps in multi-source and multi-hop orchestration:

- `backend/routers/chat.py` Hybrid Branch C runs one-shot RAG + SQL in parallel on the raw compound query without chaining `RAG→SQL` (e.g., CloudPulse SLA credit rules → Postgres `sla_incidents` + `invoices`) or `SQL→RAG→SQL` (e.g., NorthStar Q3 revenue drop → APAC Port Disruption PDF → `shipments` + supplier penalty) (`CE-I05`).
- `backend/services/query_router.py` has no `execution_mode` distinction between 1-hop `fast_path` and multi-hop `agentic_react`, and still contains a stale `"gemini-3.5-flash-lite"` string inside a legacy `requests.post` monkeypatch shim (`L445`) (`CE-I06`).
- `backend/routers/chat.py` executes retrieval and SQL synchronously *before* returning `StreamingResponse`, causing SSE dead-air (`CE-I16`) on multi-step queries.
- `EngineTrace` (`backend/services/engine_trace.py`) only records `react_steps: int` without a structured step timeline for `EvidenceInspector.tsx` (`CE-I14`).

Phase `CE-3` introduces a tiered hybrid architecture: clean single-source SQL, MongoDB, RAG, and conversational queries stay on the 1-hop `fast_path`, while compound cross-source (`RAG↔SQL/Mongo`), multi-DB comparison (`Postgres↔Mongo`), causal `"why"` spanning metrics + docs, and user-toggled `deep_analysis` queries escalate to a deterministic, bounded 4-step ReAct state machine with live SSE `event: step` progress and full `EngineTrace` visibility in `EvidenceInspector.tsx`.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- Complete all 7 Phase `CE-3` tasks across `CE-3.1-A` (3 tasks) and `CE-3.1-B` (4 tasks).
- Achieve `>= 92%` router accuracy across `ce_benchmark_v2.json` while keeping single-source SQL, MongoDB, RAG, and conversational queries on `fast_path`.
- Pass both `CloudPulse` (`RAG→SQL` SLA credit) and `NorthStar` (`SQL→RAG→SQL` APAC disruption root cause) end-to-end in `$0` deterministic offline tests (`tests/test_ce3_hybrid_react.py`).
- Render live SSE step badges during streaming in `ChatPage.tsx` and the persisted `EngineTrace` step timeline in `EvidenceInspector.tsx`, with `npm run typecheck && npm run build` passing with 0 errors.

### Non-Goals
- **Zero Alembic schema migrations:** Persist `EngineTrace` and its `step_trace` inside the existing `Message.metadata_json["engine_trace"]` JSON column.
- **No heavy external agent frameworks:** Do not introduce LangGraph or similar frameworks that bloat the `4 GB` container budget or break `$0` offline CI.
- **No out-of-phase CE-4/CE-5 work:** Do not implement CE-4's full centralized input injection shield, unified PII egress redaction across all routes, or hard-blocking Dual Output contradiction refusal (CE-3 wires Dual Grounding on completion using `citation_service` with RAG chunks + structured SQL/Mongo evidence summaries; CE-4 upgrades it to hard-blocking + unified PII shield). Do not run full live-LLM E2E evaluations yet (deferred to CE-5).

### Anti-Goals
- Never slow down clean single-source SQL, MongoDB, RAG, or conversational queries with ReAct planning overhead.
- Never allow runaway loops, duplicate identical tool calls, `> 4` steps, or `> 20s` wall-clock execution.
- Never allow RBAC bypass inside ReAct tools: `UserDatabaseAccess` and `allowed_tables` must be propagated into every tool call.
- Never persist raw PII, secrets, or full raw SQL rows inside `EngineTrace.step_trace`.

---

## 3. Approaches Considered & Selected

### Approach 1 (Selected) — Provider-Agnostic Structured JSON ReAct State Machine over `LLMGateway`
- **Planner:** `HybridAgentOrchestrator` (`backend/services/hybrid_agent_service.py`) drives a deterministic Python state machine (`max_steps=4`, `deadline_seconds=20.0`, canonical `(tool_name, normalized_args)` deduplication, `UserDatabaseAccess`/`allowed_tables` enforcement, pre-step `UsageReservation` budget guard). Each planning turn calls `llm_gateway.generate_sync(..., purpose="hybrid_react")` expecting a strict JSON action (`tool_call` or `finish`), validated via Pydantic tool schemas, with a clean partial-synthesis fallback if malformed or unavailable.
- **Live SSE Streaming:** When `stream=True` and `execution_mode == "agentic_react"`, `chat.py` delegates to an async SSE generator in `chat_stream.py` that yields `event: step` frames (`{step, tool, status, summary}`) as each tool runs in a worker thread, then streams final synthesis tokens, runs Dual Grounding (RAG chunks + structured SQL/Mongo evidence summaries), and persists the PII-scrubbed step timeline on `EngineTrace`.
- **Trade-off:** Works identically across Gemini, Groq, and OpenRouter without modifying `LLMGateway`'s provider adapters, stays tightly scoped to CE-3's owned files, and is 100% deterministic in `$0` offline pytest.

### Approach 2 (Rejected) — Native Provider Function/Tool Calling in `LLMGateway`
- Add a `generate_with_tools()` abstraction in `LLMGateway` translating the 4 typed tools into Gemini `functionDeclarations` and OpenAI-compatible `tools` payloads for Groq/OpenRouter.
- **Trade-off:** Expands blast radius into `llm_generation_service.py` and introduces per-provider tool-call translation and fallback edge cases across Gemini, Groq, and OpenRouter.

### Owner Decision — Boundary Behavior (Best-Effort Partial Synthesis)
- When the ReAct loop hits `max_steps=4`, the `20s` wall-clock deadline, or a `UsageReservation` quota ceiling before emitting `finish`, stop tool calls immediately, synthesize a best-effort answer from the verified evidence collected so far, include an explicit notice telling the user which limit was reached, and record `partial_synthesis=True` (and `abstained=False` when verified evidence is synthesized, or `abstained=True` if no usable evidence was collected *(author call)*) on `EngineTrace`.

---

## 4. Component Design (7 Tasks Across 2 Sprints)

### Milestone `CE-3.1` — Tiered Routing & Guarded Agentic State Machine

#### Sprint `CE-3.1-A` — Calibrated Query Router & Escalation Policy

1. **`CE-3.1-A-T01` — Add `execution_mode` (`fast_path` | `agentic_react`) and Calibrated Escalation Rules (`backend/services/query_router.py`)**
   - **Owned File:** `backend/services/query_router.py`
   - **Design:**
     - Update `QueryRouteDecision` to accept `execution_mode: Literal["fast_path", "agentic_react"] = "fast_path"` and include `"execution_mode": self.execution_mode` in `to_dict()`.
     - Add `deep_analysis: bool = False` to `classify_query_route(...)`.
     - Escalation policy:
       - Stay `fast_path` for clean single-source `sql`, `rag`, and `conversational` queries (unless `deep_analysis=True` on non-conversational queries, or causal `"why"` spanning metrics + docs).
       - Escalate to `agentic_react` when any of the following hold:
         1. `route_type == "hybrid"`.
         2. Multiple explicit database sources match (`len(explicit_matches) > 1`, e.g., `Postgres↔Mongo` comparison).
         3. Causal `"why"` / root-cause phrasing (e.g., `"why did ... drop"`, `"root cause"`, `"explain why ..."` + operational metric/document cues) when the tenant has both databases and documents (`doc_count > 0 and len(db_connections) > 0`), routing to `hybrid` + `agentic_react` *(author call)*.
         4. `deep_analysis == True` on non-conversational queries (keeping greetings and platform-help queries on `fast_path` *(author call)*).
     - Calibrate router heuristics & keyword rules so `ce_benchmark_v2.json` achieves `>= 92%` offline router accuracy while keeping single-source SQL/Mongo/RAG on `fast_path`.

2. **`CE-3.1-A-T02` — Route LLM Intent Classifier Consistently Through `LLMGateway` (`backend/services/query_router.py`)**
   - **Owned File:** `backend/services/query_router.py`
   - **Design:**
     - Remove the stale `"gemini-3.5-flash-lite"` direct `requests.post` branch (`L444–L453`) in `classify_query_route()` and always route LLM intent classification through `llm_gateway.generate_sync(prompt=prompt, tenant_id=tenant_id, purpose="intent_classification")` (removing unused `import requests` if no longer referenced in `query_router.py` *(author call)*).
     - Verify any existing test that monkeypatched `requests.post` for `query_router` (updating it to monkeypatch `llm_gateway.generate_sync` if needed) so there are zero hardcoded model strings in `query_router.py` and unified cooldowns/token accounting apply.

3. **`CE-3.1-A-T03` — Add `deep_analysis: bool = False` to `ChatRequest` and Composer Toggle in `ChatPage.tsx` (`backend/schemas.py`, `src/app/pages/dashboard/ChatPage.tsx`)**
   - **Owned Files:** `backend/schemas.py`, `src/app/pages/dashboard/ChatPage.tsx` (plus forwarding `deep_analysis` in `backend/routers/chat.py` *(author call)*)
   - **Design:**
     - Add `deep_analysis: bool = False` to `ChatRequest` in `backend/schemas.py`.
     - Forward `deep_analysis=bool(req.deep_analysis)` into `classify_query_route(...)` in `backend/routers/chat.py`.
     - Add a compact **Deep Analysis** toggle button in the `ChatPage.tsx` composer (using Direction B Dual-Theme Adaptive tokens) that sends `deep_analysis: true` in `/api/chat` payloads when enabled.

#### Sprint `CE-3.1-B` — Guarded 4-Step Agentic State Machine & SSE Telemetry

4. **`CE-3.1-B-T01` — Build `HybridAgentOrchestrator` with Strict 4-Step ReAct Loop & 4 Typed Tools (`backend/services/hybrid_agent_service.py`)**
   - **Owned File:** `backend/services/hybrid_agent_service.py`
   - **Design:**
     - Implement `HybridAgentOrchestrator` with `max_steps: int = 4` and `deadline_seconds: float = 20.0`.
     - Define 4 Pydantic-validated typed tools:
       1. `search_knowledge_base(query: str, top_k: int = 4)` → calls `retrieve_rag_chunks` + `build_grounded_rag_context`, returning compact chunk summaries + citations.
       2. `query_structured_source(question: str, database_id: Optional[int] = None)` → routes to `SQLAgent` / `execute_sql_with_zero_row_repair` (for SQL) or `generate_mongo_query` / `execute_mongo_query` (for MongoDB) on an authorized `DatabaseConnection`, returning bounded row previews (`<= 10` rows for observation), generated SQL/pipeline, and column names.
       3. `lookup_glossary_and_joins(terms: List[str], database_id: Optional[int] = None)` → queries tenant `GlossaryTerm` and `ApprovedJoin` metadata.
       4. `check_column_enum_values(table_name: str, column_name: str, database_id: Optional[int] = None)` → reads non-PII `ColumnMetadata.sample_data` (never returning `is_pii=True` values).
     - Planner step calls `llm_gateway.generate_sync(..., purpose="hybrid_react")` expecting strict JSON:
       - `{"action": "tool_call", "tool": "<name>", "args": {...}, "thought": "..."}` or `{"action": "finish", "thought": "..."}`.
       - If the LLM returns invalid JSON or is unavailable, gracefully stop the loop and synthesize from collected evidence (or fall back to one-shot RAG + SQL if zero steps succeeded *(author call)*).
     - Emit `on_step` callbacks (`Callable[[Dict[str, Any]], None]`) on `running` and `completed`/`duplicate_blocked`/`error`/`skipped`.
     - Return `HybridAgentResult` (`steps`, `retrieved_chunks`, `citations`, `sql_results`, `last_sql_response`, `structured_evidence_summary`, `truncated`, `truncation_reason`, `synthesis_prompt`).

5. **`CE-3.1-B-T02` — Enforce Loop-Safety Invariants, `UserDatabaseAccess` Propagation & `UsageReservation` Budget Guard (`backend/services/hybrid_agent_service.py`, `backend/routers/chat.py`)**
   - **Owned Files:** `backend/services/hybrid_agent_service.py`, `backend/routers/chat.py`
   - **Design:**
     - **Canonical deduplication:** Normalize `(tool_name, canonical_json(args))` (lowercased/stripped string values, sorted dict keys); block identical repeated calls without re-executing, record a `duplicate_blocked` step observation, and prompt the planner to choose a different tool/args or `finish`.
     - **`UserDatabaseAccess` & `allowed_tables` propagation:** For non-Admin users (`current_user.role` not `"admin"`/`"superadmin"`), resolve authorized `database_id`s from `models.UserDatabaseAccess` (which is database-level in `backend/models.py`, keeping zero Alembic migrations) and propagate an optional `allowed_tables` allowlist (defaulting to `None` for Dashboard Chat unless supplied by a caller/widget context) into every structured/enum/join tool *(author call)*. Block unauthorized `database_id`s with a safe observation without disclosing schema.
     - **`UsageReservation` budget guard:** Before each step, perform a read-only capacity check (`billable_units + active_reserved_units < billable_units_limit` using `usage_ledger_service.get_usage_summary(db, tenant_id)` and `get_tenant_plan_limits(db, tenant_id)`, without adding new `UsageReservation` writes to `/api/chat`, plus an injectable `budget_guard` callable for deterministic testing) *(author call)*. If exhausted, stop immediately and trigger best-effort partial synthesis with `truncation_reason="quota_budget_exhausted"`.
     - **Wall-clock & step caps:** Enforce `time.monotonic() < deadline` and `step_idx < max_steps` before every step; on trigger, stop immediately and run best-effort partial synthesis with an explicit user notice (`truncation_reason="deadline_exceeded"` or `"max_steps_reached"`).

6. **`CE-3.1-B-T03` — Emit Structured SSE `event: step` Progress Frames in `chat_stream.py` and Run Dual Grounding (`backend/services/chat_stream.py`, `backend/routers/chat.py`, `backend/services/engine_trace.py`)**
   - **Owned Files:** `backend/services/chat_stream.py`, `backend/routers/chat.py`, `backend/services/engine_trace.py`
   - **Design:**
     - Extend `EngineTrace` and `EngineTraceBuilder` additively in `backend/services/engine_trace.py` with `step_trace: List[Dict[str, Any]] = Field(default_factory=list)` and `partial_synthesis: bool = False`, scrubbing all string fields with `_scrub_text`.
     - Add `stream_hybrid_agent_response(...)` in `backend/services/chat_stream.py` that runs `HybridAgentOrchestrator` in a worker thread (`asyncio.to_thread`) pushing step events onto an `asyncio.Queue` so the SSE generator yields live frames without dead-air:
       - `event: step\ndata: {"step": 1, "tool": "search_knowledge_base", "status": "running", "summary": "..."}\n\n`
       - `event: step\ndata: {"step": 1, "tool": "search_knowledge_base", "status": "completed", "summary": "...", "duration_ms": 42.1}\n\n`
     - After the ReAct loop completes (or hits a boundary and builds the partial-synthesis prompt), stream final synthesis tokens via `stream_chat_response` / token chunks, run Dual Grounding in `on_complete` (passing both RAG `retrieved_chunks` and synthetic structured-row evidence chunks from SQL/Mongo tool results into `citation_service.verify_grounding` so valid SQL/Mongo figures are grounded rather than flagged unsupported), persist `engine_trace` (`fast_path=False`, `react_steps`, `step_trace`, `partial_synthesis`), and emit the final `done: true` frame including `engine_trace`.
     - Wire both sync (`stream=False`) and streaming (`stream=True`) paths in `backend/routers/chat.py` when `route_decision.execution_mode == "agentic_react"`.

7. **`CE-3.1-B-T04` — Render Live Step Badges in `ChatPage.tsx` and Persisted `EngineTrace` Step Timeline in `EvidenceInspector.tsx` (`src/app/pages/dashboard/ChatPage.tsx`, `src/app/components/EvidenceInspector.tsx`)**
   - **Owned Files:** `src/app/pages/dashboard/ChatPage.tsx`, `src/app/components/EvidenceInspector.tsx` (plus `backend/routers/evidence.py` if needed to include `engine_trace` in Evidence Explorer detail responses *(author call)*)
   - **Design:**
     - Update `ChatPage.tsx` SSE parser (`handleSendMessage`) to track `event: step` frames (not just `data:` lines) and render live step progress badges (step number, human-readable tool label, running spinner / completed check / blocked warning icon, summary) while streaming, plus pass `engine_trace` into `EvidenceInspectorData` when opening `EvidenceInspector`.
     - Update `EvidenceInspector.tsx` (`EvidenceInspectorData` interface + `"trace"` / `"Reasoning Trace"` tab shown when `engine_trace?.step_trace?.length > 0`) to display:
       - Execution mode badge (`Agentic ReAct` vs `Fast-Path`) and step count.
       - Partial-synthesis warning banner if `engine_trace.partial_synthesis` is true.
       - Ordered step timeline cards showing step number, tool name, status badge, duration (`ms`), sanitized inputs, generated SQL/Mongo query snippet (when present), and document hit / row count summary.

---

## 5. What's Left to the Builder

- Exact planner prompt wording and causal `"why"` regex heuristics inside `query_router.py` and `hybrid_agent_service.py`.
- Internal helper function/class names beyond the public contracts specified above.
- Exact test fixture organization inside `tests/test_ce3_hybrid_react.py`.

---

## 6. Verification Plan

1. `python -m pytest tests/test_ce3_hybrid_react.py -v`
2. `python -m pytest tests/test_ce0_engine_trace.py tests/test_ce1_sql_hardening.py tests/test_ce1_mongo_hardening.py tests/test_ce2_rag_retrieval.py tests/test_phase7_1_2_streaming_backend.py -v`
3. `cmd.exe /c "npm run typecheck && npm run build"`
4. `trail.cmd check`
