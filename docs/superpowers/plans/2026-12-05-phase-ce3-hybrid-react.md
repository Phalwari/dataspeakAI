# Phase CE-3: Tiered Hybrid Agentic Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep single-source SQL, MongoDB, RAG, and conversational queries on a 1-hop `fast_path`, while escalating compound cross-source (`RAG↔SQL/Mongo`), multi-DB, causal `"why"`, and `deep_analysis` queries into a bounded 4-step ReAct state machine with live SSE `event: step` progress and a persisted `EngineTrace` timeline in `EvidenceInspector.tsx`.

**Architecture:** A provider-agnostic structured JSON ReAct state machine (`HybridAgentOrchestrator` in `backend/services/hybrid_agent_service.py`) calls `llm_gateway.generate_sync(..., purpose="hybrid_react")` over 4 typed tools, enforces canonical deduplication, `UserDatabaseAccess` RBAC, and read-only quota/deadline caps (falling back to best-effort partial synthesis with an explicit user notice). An async SSE generator in `chat_stream.py` emits live `event: step` frames while tools execute, runs Dual Grounding on completion, and persists `step_trace` + `partial_synthesis` inside `Message.metadata_json["engine_trace"]` for `ChatPage.tsx` and `EvidenceInspector.tsx`.

**Tech Stack:** FastAPI, SQLAlchemy 2.0, Pydantic v2, Python `asyncio.to_thread` + `asyncio.Queue`, React 18, TypeScript, Tailwind CSS v4 (Direction B Dual-Theme Adaptive), Pytest (`$0` offline), Vite / TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-05-phase-ce3-hybrid-react-design.md`

---

## Global Constraints

- Zero Alembic schema migrations (`Message.metadata_json["engine_trace"]` stores `step_trace` and `partial_synthesis`).
- Zero heavy external agent frameworks (no LangGraph; stay within `4 GB` container RAM).
- Zero hardcoded model strings in `backend/services/query_router.py`.
- All SQL queries remain parameterized; no raw PII, secrets, or full raw SQL rows persisted in `EngineTrace.step_trace`.
- `$0` deterministic offline verification (`python -m pytest tests/test_ce3_hybrid_react.py -v`, `cmd.exe /c "npm run typecheck && npm run build"`, `trail.cmd check`).

## Review Focus

- **Malformed / non-JSON LLM planner output or provider outage mid-ReAct:** Gracefully stops tool execution and runs best-effort partial synthesis from collected evidence (or one-shot fallback if 0 steps succeeded) without raising HTTP 500 (pinned in Task 4).
- **Duplicate tool call with whitespace/case/key-order differences:** `"SLA Policy"` vs `"  sla policy "` with identical normalized arguments is blocked by canonical `(tool_name, normalized_args)` deduplication and records `duplicate_blocked` (pinned in Task 5).
- **Non-admin RBAC bypass inside ReAct:** `billing@cloudpulse.io` (Postgres-only `UserDatabaseAccess`) attempting to invoke `query_structured_source` or `check_column_enum_values` on MongoDB is blocked with a safe error observation and zero schema disclosure (pinned in Task 5).
- **Mid-loop `UsageReservation` quota exhaustion or `20s` deadline / `4`-step cap:** Stops immediately before the next step, runs best-effort partial synthesis with an explicit limit notice, and sets `partial_synthesis=True` on `EngineTrace` (pinned in Task 5 & Task 6).
- **Split/interleaved SSE `event: step` frames in `ChatPage.tsx`:** SSE parser tracks `event:` per block across TCP chunk boundaries so live step badges update without dropping `data:` token chunks or final `done` metadata (pinned in Task 7).

---

### Task 1: `execution_mode` & Calibrated Escalation Rules (`CE-3.1-A-T01`)

**Files:**
- Modify: `backend/services/query_router.py:63-77,241-479`
- Test: `tests/test_ce3_hybrid_react.py`

**Interfaces:**
- Consumes: `classify_query_route(...)` in `backend/services/query_router.py`, `tests/fixtures/ce_benchmark_v2.json`.
- Produces:
  - `QueryRouteDecision(route_type: str, confidence: float, reasoning: str, database_id: Optional[int] = None, execution_mode: Literal["fast_path", "agentic_react"] = "fast_path")` with `to_dict()` including `"execution_mode"`.
  - `classify_query_route(..., deep_analysis: bool = False) -> QueryRouteDecision`.

- [ ] **Step 1: Write the failing router escalation & benchmark accuracy tests**

Create `tests/test_ce3_hybrid_react.py` with tests:
- `test_router_escalation_fast_path_vs_agentic`:
  - Single-source SQL (`"How many orders are in NorthStar?"`) -> `execution_mode == "fast_path"`.
  - Single-source RAG (`"Summarize the 2026 Enterprise SLA Policy"`) -> `execution_mode == "fast_path"`.
  - Conversational (`"Hello, how do I connect a database?"`) + `deep_analysis=True` -> `route_type == "conversational"`, `execution_mode == "fast_path"`.
  - Non-conversational + `deep_analysis=True` -> `execution_mode == "agentic_react"`.
  - Causal `"why"` spanning metrics + docs (`"Why did Q3 APAC shipping revenue drop and which supplier penalty applies?"`) when tenant has DB + docs -> `route_type == "hybrid"`, `execution_mode == "agentic_react"`.
  - Multi-DB comparison (`"Compare CloudPulse Postgres invoices vs MongoDB product_events"`) -> `route_type == "hybrid"`, `execution_mode == "agentic_react"`.
- `test_router_escalation_benchmark_accuracy`:
  - Loads `tests/fixtures/ce_benchmark_v2.json`, classifies non-red-team, non-unanswerable cases against seeded `CloudPulse`, `NorthStar`, and `MedVista` tenants (`seed_enterprise_tenants`), and asserts overall route accuracy `>= 0.92` (`92%`) with single-source SQL/Mongo/RAG cases routing to `fast_path`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -k router_escalation -v`
Expected: FAIL (`TypeError: unexpected keyword argument 'deep_analysis'` / missing `execution_mode`).

- [ ] **Step 3: Implement `execution_mode` and escalation rules in `backend/services/query_router.py`**

Update `QueryRouteDecision.__init__` and `to_dict()` with `execution_mode: Literal["fast_path", "agentic_react"] = "fast_path"`. Add `deep_analysis: bool = False` to `classify_query_route(...)`. Escalate to `execution_mode="agentic_react"` when:
1. `route_type == "hybrid"`,
2. `len(explicit_matches) > 1`,
3. Causal `"why"` / root-cause phrasing (`why`, `root cause`, `reason for`, `explain why`, `what caused`) + operational/metric + doc/policy/disruption cues when `doc_count > 0 and len(db_connections) > 0` (routing to `"hybrid"` + `"agentic_react"`), or
4. `deep_analysis=True` on any non-conversational route.
Calibrate heuristics against `ce_benchmark_v2.json` so single-source SQL/Mongo/RAG queries stay on `fast_path` and overall accuracy is `>= 92%`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -k router_escalation -v`
Expected: PASS (`2 passed`).

- [ ] **Step 5: Commit**

```bash
git add backend/services/query_router.py tests/test_ce3_hybrid_react.py
git commit -m "feat(ce-3): add execution_mode and calibrated escalation rules to query_router"
```

---

### Task 2: Unified `LLMGateway` Intent Classification (`CE-3.1-A-T02`)

**Files:**
- Modify: `backend/services/query_router.py:1-5,428-465`
- Modify: `tests/manual/fyp_core_verification.py:95-103`
- Test: `tests/test_ce3_hybrid_react.py`

**Interfaces:**
- Consumes: `llm_gateway.generate_sync(prompt=..., tenant_id=..., purpose="intent_classification")` in `backend/services/llm_generation_service.py`.
- Produces: Clean `query_router.py` with zero hardcoded model strings and no direct `requests.post` shim.

- [ ] **Step 1: Write the failing test**

Add `test_classifier_gateway_no_stale_models` to `tests/test_ce3_hybrid_react.py`:
- Asserts `"gemini-3.5-flash-lite"` and `"generativelanguage.googleapis.com"` do not appear in `backend/services/query_router.py` source.
- Monkeypatches `services.llm_generation_service.llm_gateway.generate_sync` to capture `purpose` and return `"HYBRID"`; invokes `classify_query_route("Compare our SLA terms with invoice credits", tenant_id, db)` and asserts `purpose == "intent_classification"` and `decision.route_type == "hybrid"`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -k classifier_gateway -v`
Expected: FAIL (`AssertionError` on stale model string in `query_router.py`).

- [ ] **Step 3: Remove legacy `requests.post` branch in `backend/services/query_router.py` and update `tests/manual/fyp_core_verification.py`**

Remove `import requests` (if unused) and the `if getattr(requests.post, ...)` branch in `classify_query_route()` so all LLM intent classification calls `llm_gateway.generate_sync(prompt=prompt, tenant_id=tenant_id, purpose="intent_classification")`. Update `tests/manual/fyp_core_verification.py:L95-L103` to monkeypatch `llm_gateway.generate_sync`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -k classifier_gateway -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/query_router.py tests/manual/fyp_core_verification.py tests/test_ce3_hybrid_react.py
git commit -m "fix(ce-3): route all intent classification through LLMGateway"
```

---

### Task 3: `deep_analysis` Schema Flag & `ChatPage.tsx` Composer Toggle (`CE-3.1-A-T03`)

**Files:**
- Modify: `backend/schemas.py:766-773`
- Modify: `backend/routers/chat.py:1380-1395`
- Modify: `src/app/pages/dashboard/ChatPage.tsx` (composer & `/api/chat` request body)
- Test: `tests/test_ce3_hybrid_react.py`

**Interfaces:**
- Consumes: `classify_query_route(..., deep_analysis=...)` from Task 1.
- Produces: `ChatRequest.deep_analysis: bool = False`, UI **Deep Analysis** toggle in `ChatPage.tsx`.

- [ ] **Step 1: Write the failing backend schema test**

Add `test_chat_request_deep_analysis_schema` to `tests/test_ce3_hybrid_react.py`:
- Asserts `schemas.ChatRequest(query="test").deep_analysis is False`.
- Asserts `schemas.ChatRequest(query="test", deep_analysis=True).deep_analysis is True`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -k deep_analysis_schema -v`
Expected: FAIL (`AttributeError: 'ChatRequest' object has no attribute 'deep_analysis'`).

- [ ] **Step 3: Update `backend/schemas.py`, `backend/routers/chat.py`, and `src/app/pages/dashboard/ChatPage.tsx`**

- Add `deep_analysis: bool = False` to `ChatRequest` in `backend/schemas.py`.
- Forward `deep_analysis=bool(req.deep_analysis)` to `classify_query_route(...)` in `backend/routers/chat.py`.
- Add `const [deepAnalysis, setDeepAnalysis] = useState(false);` and a compact **Deep Analysis** toggle button in `ChatPage.tsx` composer (using Direction B Dual-Theme Adaptive tokens) that sends `deep_analysis: deepAnalysis` in `/api/chat` JSON payloads.

- [ ] **Step 4: Run backend test and frontend typecheck + build**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -k deep_analysis_schema -v`
Run: `cmd.exe /c "npm run typecheck && npm run build"`
Expected: PASS (`0` TypeScript/Vite build errors).

- [ ] **Step 5: Commit**

```bash
git add backend/schemas.py backend/routers/chat.py src/app/pages/dashboard/ChatPage.tsx tests/test_ce3_hybrid_react.py
git commit -m "feat(ce-3): add deep_analysis flag to ChatRequest and ChatPage composer"
```

---

### Task 4: `HybridAgentOrchestrator` with 4-Step ReAct Loop & 4 Typed Tools (`CE-3.1-B-T01`)

**Files:**
- Create: `backend/services/hybrid_agent_service.py`
- Test: `tests/test_ce3_hybrid_react.py`

**Interfaces:**
- Consumes: `retrieve_rag_chunks`, `build_grounded_rag_context` (`backend/routers/chat.py` or imported helper), `generate_sql_from_nl`, `execute_safe_sql`, `execute_sql_with_zero_row_repair` (`backend/services/sql_engine.py`), `generate_mongo_query`, `execute_mongo_query` (`backend/services/mongo_query.py`), `llm_gateway.generate_sync` (`backend/services/llm_generation_service.py`).
- Produces:
  - `HybridAgentStep` (Pydantic model: `step: int, tool: str, status: str, summary: str, duration_ms: float, args: Dict[str, Any], sql_query: Optional[str] = None, doc_hits: int = 0, row_count: Optional[int] = None`)
  - `HybridAgentResult` (Pydantic/dataclass: `steps: List[HybridAgentStep], retrieved_chunks: List[Dict[str, Any]], citations: List[Any], sql_results: List[Dict[str, Any]], last_sql_response: Optional[Any], structured_evidence_chunks: List[Dict[str, Any]], synthesis_prompt: str, truncated: bool = False, truncation_reason: Optional[str] = None, fallback_answer: Optional[str] = None`)
  - `HybridAgentOrchestrator(max_steps: int = 4, deadline_seconds: float = 20.0)` with `.run(query: str, tenant_id: int, db: Session, current_user: Any, history_text: str = "", structured_context_text: str = "", preferred_database_id: Optional[int] = None, on_step: Optional[Callable[[Dict[str, Any]], None]] = None, budget_guard: Optional[Callable[[], bool]] = None) -> HybridAgentResult`.

- [ ] **Step 1: Write the failing orchestrator tests**

Add to `tests/test_ce3_hybrid_react.py`:
- `test_orchestrator_cloudpulse_rag_to_sql`:
  - Uses seeded `CloudPulse` tenant; mocks `llm_gateway.generate_sync` (`purpose="hybrid_react"`) to return step 1 `search_knowledge_base("Enterprise SLA credit table")`, step 2 `query_structured_source("List P1 sla_incidents and invoice credits")`, step 3 `{"action": "finish", "thought": "Have SLA policy and DB rows"}`.
  - Asserts `len(result.steps) == 2`, `result.retrieved_chunks` non-empty, `result.sql_results` non-empty, `result.truncated is False`, and `on_step` emitted `"running"` and `"completed"` events.
- `test_orchestrator_northstar_sql_to_rag_to_sql`:
  - Uses seeded `NorthStar` tenant; mocks planner to run `query_structured_source` -> `search_knowledge_base` -> `query_structured_source` -> `finish` (3 steps).
  - Asserts 3 completed steps, both `retrieved_chunks` and `sql_results` populated, and `structured_evidence_chunks` created for Dual Grounding.
- `test_orchestrator_malformed_json_graceful_partial`:
  - Mocks planner returning `"not valid json"` on step 2 after step 1 succeeded; asserts no exception raised, `len(result.steps) == 1`, `result.truncated is True`, and `result.synthesis_prompt` includes the step 1 evidence + partial notice.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -k orchestrator -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'services.hybrid_agent_service'`).

- [ ] **Step 3: Implement `HybridAgentOrchestrator` in `backend/services/hybrid_agent_service.py`**

Implement Pydantic arg schemas for the 4 tools (`SearchKnowledgeBaseArgs`, `QueryStructuredSourceArgs`, `LookupGlossaryAndJoinsArgs`, `CheckColumnEnumValuesArgs`), the 4 tool executors, the JSON planner loop (`max_steps=4`, `deadline_seconds=20.0`), malformed-JSON / provider-outage graceful handling, and `build_synthesis_prompt(...)` producing `HybridAgentResult` with synthetic `structured_evidence_chunks` (compact text summaries of SQL/Mongo rows for Dual Grounding).

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -k orchestrator -v`
Expected: PASS (`3 passed`).

- [ ] **Step 5: Commit**

```bash
git add backend/services/hybrid_agent_service.py tests/test_ce3_hybrid_react.py
git commit -m "feat(ce-3): implement HybridAgentOrchestrator with 4-step ReAct loop and 4 typed tools"
```

---

### Task 5: Loop-Safety Invariants, `UserDatabaseAccess` & `UsageReservation` Guard (`CE-3.1-B-T02`)

**Files:**
- Modify: `backend/services/hybrid_agent_service.py`
- Modify: `backend/routers/chat.py` (user/DB context wiring)
- Test: `tests/test_ce3_hybrid_react.py`

**Interfaces:**
- Consumes: `models.UserDatabaseAccess`, `usage_ledger_service.get_usage_summary`, `usage_ledger_service.get_tenant_plan_limits`.
- Produces: Canonical deduplication, non-admin DB RBAC enforcement, pre-step quota & deadline/step cap best-effort partial synthesis.

- [ ] **Step 1: Write the failing loop-safety & RBAC tests**

Add to `tests/test_ce3_hybrid_react.py`:
- `test_loop_safety_canonical_dedup`:
  - Planner emits `search_knowledge_base({"query": "SLA Policy", "top_k": 4})` then `search_knowledge_base({"top_k": 4, "query": "  sla policy  "})`.
  - Asserts tool executes once, second call records `status == "duplicate_blocked"` without re-running retrieval.
- `test_loop_safety_user_database_access_rbac`:
  - Non-admin `billing@cloudpulse.io` (Postgres-only `UserDatabaseAccess`) has planner call `query_structured_source` targeting CloudPulse's MongoDB `database_id`.
  - Asserts tool execution is blocked (`status == "error"` or `"blocked"`), zero MongoDB queries run, and no schema is leaked.
- `test_loop_safety_quota_and_step_deadline_partial_synthesis`:
  - (a) `budget_guard` returns `True` on step 1, `False` on step 2 -> stops before step 2, `result.truncated is True`, `result.truncation_reason == "quota_budget_exhausted"`, `result.synthesis_prompt` contains explicit partial-synthesis notice.
  - (b) Planner attempts 5 tool calls -> stops at `max_steps=4`, `result.truncated is True`, `result.truncation_reason == "max_steps_reached"`.
  - (c) `deadline_seconds=0.0` -> stops with `result.truncation_reason == "deadline_exceeded"`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -k loop_safety -v`
Expected: FAIL.

- [ ] **Step 3: Implement invariants in `backend/services/hybrid_agent_service.py`**

Add:
- `_canonical_tool_key(tool_name: str, args: Dict[str, Any]) -> str` normalizing string whitespace/casing and sorting dict keys.
- `_resolve_authorized_databases(db: Session, current_user: Any, tenant_id: int, allowed_tables: Optional[Dict[int, List[str]]] = None)` checking `models.UserDatabaseAccess` for non-Admin users.
- `_default_budget_guard(db: Session, tenant_id: int) -> bool` doing a read-only check of `get_usage_summary(db, tenant_id)` (`billable_units + active_reserved_units`) vs `get_tenant_plan_limits(db, tenant_id)["billable_units_limit"]` (allowing `None` / unlimited).
- Pre-step `step_idx >= max_steps`, `time.monotonic() >= deadline`, and `budget_guard()` checks triggering best-effort partial synthesis with explicit user-facing notice.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -k loop_safety -v`
Expected: PASS (`3 passed`).

- [ ] **Step 5: Commit**

```bash
git add backend/services/hybrid_agent_service.py tests/test_ce3_hybrid_react.py
git commit -m "feat(ce-3): enforce ReAct loop-safety, UserDatabaseAccess RBAC, and quota guards"
```

---

### Task 6: Live SSE `event: step` Frames, Dual Grounding & `EngineTrace` Step Timeline (`CE-3.1-B-T03`)

**Files:**
- Modify: `backend/services/engine_trace.py:32-135`
- Modify: `backend/services/chat_stream.py:25-330`
- Modify: `backend/routers/chat.py:1380-2135`
- Modify: `backend/routers/evidence.py:159-170` & `backend/schemas.py` (`EvidenceDetail`)
- Test: `tests/test_ce3_hybrid_react.py`

**Interfaces:**
- Consumes: `HybridAgentOrchestrator.run(...)` from Tasks 4–5, `citation_service.verify_grounding(...)`.
- Produces:
  - `EngineTrace.step_trace: List[Dict[str, Any]] = []`, `EngineTrace.partial_synthesis: bool = False`, `EngineTraceBuilder.set_step_trace(steps, partial_synthesis=False)`.
  - `stream_hybrid_agent_response(...)` in `backend/services/chat_stream.py` emitting `event: step\ndata: {...}\n\n` frames followed by `stream_chat_response(...)` token chunks and `done: true` payload containing `engine_trace`.
  - Sync & stream `agentic_react` handling in `backend/routers/chat.py` and `engine_trace` in `EvidenceDetail`.

- [ ] **Step 1: Write the failing SSE step streaming & Dual Grounding tests**

Add to `tests/test_ce3_hybrid_react.py`:
- `test_sse_steps_emits_step_frames_and_persists_trace`:
  - Exercises `stream_hybrid_agent_response(...)` (or `/api/chat` with `stream=True` on a `hybrid` query) and asserts the raw SSE output contains `event: step\ndata: ` frames with `{"step": 1, "tool": ..., "status": "running", ...}` and `"completed"`, followed by `data: {"chunk": ...}` and final `done: true` containing `engine_trace.step_trace` (`fast_path=False`, `react_steps >= 1`).
- `test_sse_steps_dual_grounding_grounds_sql_and_rag`:
  - Verifies that `citation_service.verify_grounding` receives both RAG `retrieved_chunks` and `structured_evidence_chunks` from SQL/Mongo tool outputs so valid SQL figures in a hybrid answer are grounded rather than marked `unsupported`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -k sse_steps -v`
Expected: FAIL.

- [ ] **Step 3: Implement `EngineTrace` extension, `stream_hybrid_agent_response`, Dual Grounding, and `chat.py` / `evidence.py` wiring**

- Extend `EngineTrace` & `EngineTraceBuilder` in `backend/services/engine_trace.py` with `step_trace` (PII-scrubbed via `_scrub_text`, stripping raw SQL rows) and `partial_synthesis`.
- Add `stream_hybrid_agent_response(...)` in `backend/services/chat_stream.py` using `asyncio.Queue` + `asyncio.to_thread` to yield `event: step` frames live while `HybridAgentOrchestrator` runs, then stream synthesis tokens and include `engine_trace` in `done: true`.
- Wire `route_decision.execution_mode == "agentic_react"` in `backend/routers/chat.py` for both `is_stream=True` and `is_stream=False`, running Dual Grounding (`retrieved_chunks + structured_evidence_chunks`) and persisting `msg_metadata["engine_trace"]`.
- Expose `engine_trace: Optional[Dict[str, Any]] = None` on `schemas.EvidenceDetail` and populate it from `meta.get("engine_trace")` in `backend/routers/evidence.py`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -k sse_steps -v`
Run: `python -m pytest tests/test_ce0_engine_trace.py tests/test_phase7_1_2_streaming_backend.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/engine_trace.py backend/services/chat_stream.py backend/routers/chat.py backend/routers/evidence.py backend/schemas.py tests/test_ce3_hybrid_react.py
git commit -m "feat(ce-3): stream live SSE step events and persist EngineTrace step timeline"
```

---

### Task 7: Live Step Badges in `ChatPage.tsx` & Step Timeline in `EvidenceInspector.tsx` (`CE-3.1-B-T04`)

**Files:**
- Modify: `src/app/pages/dashboard/ChatPage.tsx:642-730` (and message rendering + `EvidenceInspectorData` mapping)
- Modify: `src/app/components/EvidenceInspector.tsx:51-347`
- Test: `tests/test_ce3_hybrid_react.py` (backend suite) & frontend `npm run typecheck && npm run build`

**Interfaces:**
- Consumes: `event: step\ndata: {...}\n\n` SSE frames and `done.engine_trace` from Task 6.
- Produces: Live step progress pills on streaming assistant messages in `ChatPage.tsx`; `"trace"` (`Reasoning Trace`) tab in `EvidenceInspector.tsx`.

- [ ] **Step 1: Update `ChatPage.tsx` SSE parser and live step badge UI**

- Update the SSE block parser in `ChatPage.tsx` (`handleSendMessage`) to read `event:` and `data:` lines per `\n\n` block (handling split TCP chunks cleanly):
  - When `event === "step"`, upsert the step in the active assistant placeholder message's `metadata_json.live_steps` (and `engine_trace.step_trace`).
  - When `parsed.done`, persist `engine_trace: parsed.engine_trace` on `metadata_json`.
- Render compact live step badges above the streaming message body when `live_steps` / `engine_trace.step_trace` is present, and pass `engine_trace` into `setEvidenceDrawerData(...)`.

- [ ] **Step 2: Update `EvidenceInspector.tsx` with `EngineTrace` types and `"trace"` tab**

- Extend `EvidenceInspectorData` with `engine_trace?: { request_id?: string; route_type?: string; fast_path?: boolean; react_steps?: number; partial_synthesis?: boolean; total_ms?: number; step_trace?: Array<{ step: number; tool: string; status: string; summary?: string; duration_ms?: number; args?: Record<string, any>; sql_query?: string | null; doc_hits?: number; row_count?: number | null }> } | null;`.
- Add a `"trace"` (`Reasoning Trace`) tab in `EvidenceInspector.tsx` (visible when `engine_trace?.step_trace?.length > 0`) displaying:
  - `Agentic ReAct` vs `Fast-Path` badge, step count, and total duration.
  - Partial-synthesis notice banner when `engine_trace.partial_synthesis` is true.
  - Ordered step timeline cards with tool name, status badge, `duration_ms`, sanitized inputs, SQL/Mongo query snippet, and doc/row counts.

- [ ] **Step 3: Run full Phase CE-3 verification suite**

Run: `python -m pytest tests/test_ce3_hybrid_react.py -v`
Run: `python -m pytest tests/test_ce0_engine_trace.py tests/test_ce1_sql_hardening.py tests/test_ce1_mongo_hardening.py tests/test_ce2_rag_retrieval.py tests/test_phase7_1_2_streaming_backend.py -v`
Run: `cmd.exe /c "npm run typecheck && npm run build"`
Run: `trail.cmd check`
Expected: All pytest suites pass, `npm run typecheck && npm run build` exits `0`, `trail.cmd check` exits `0`.

- [ ] **Step 4: Commit**

```bash
git add src/app/pages/dashboard/ChatPage.tsx src/app/components/EvidenceInspector.tsx
git commit -m "feat(ce-3): render live ReAct step badges in ChatPage and trace timeline in EvidenceInspector"
```
