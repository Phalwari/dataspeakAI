# Phase CE-4 Design — Defense-in-Depth Guardrails (Input, PII Shield & Dual Output Grounding)

**Date:** 2026-12-06  
**Release / Phase:** Release `CE2` / Phase `CE-4` ([Core Hybrid Engine Hardening Pathway](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/update_trail_main_latest/docs/core_engine_hardening_pathway.md))  
**Task Tracker:** [todo.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/update_trail_main_latest/todo.md) (`CE-4.1-A`, `CE-4.1-B` — 7 tasks)  
**Baseline Revision:** `08b5366` (`main`, Alembic head `022_structured_conversation_context`)  
**Status:** Approved

---

## 1. Intent & Why

Phases `CE-0` through `CE-3` established the 3-tenant enterprise testbed (`CloudPulse`, `NorthStar`, `MedVista`), `EngineTrace` telemetry, hardened NL-to-SQL / NL-to-MongoDB, cached contextual Hybrid RAG, and the tiered Fast-Path + 4-step ReAct orchestrator. Code inspection confirmed four concrete security and truthfulness gaps that Phase `CE-4` closes across every chat path (Dashboard sync/SSE, Hybrid ReAct, and standalone Widget):

- **`CE-I01 (P0)` — `UserDatabaseAccess` bypass in `chat.py`:** `backend/routers/chat.py` (`L1248`, `L1537`, `L1834`) checks only `DatabaseConnection.tenant_id == tenant_id`, ignoring per-user `UserDatabaseAccess` grants that `routers/databases.py`, `routers/query.py`, `conversation_context_service.py`, and `hybrid_agent_service.py` already enforce. Restricted tenant members can query unauthorized Finance/HR/PII databases via Dashboard Chat or Hybrid mode.
- **`CE-I02 (P0)` — Divergent PII masking & raw PII egress to LLMs:** Two separate `mask_pii_rows` helpers (`backend/services/sql_engine.py:L588-L629` and `backend/routers/widget.py:L97-L108`) ignore `ColumnMetadata.is_pii`, MongoDB `PRIVATE` field patterns, and value-level regexes (SSN, email, phone, credit card). Raw SQL/Mongo rows are serialized directly into external LLM synthesis prompts without masking.
- **`CE-I03 (P0)` — RAG-only advisory grounding:** `CitationService.verify_grounding()` (`backend/services/citation_service.py:L170-L564`) verifies only RAG chunks (flagging valid SQL/Mongo metrics in Hybrid answers as unsupported), `unsupported` contradictions are advisory badges only, and SSE streaming has no contradiction enforcement.
- **`CE-I13 (P1)` — Minimal prompt-injection defense:** `sanitize_evidence_text()` (`backend/routers/chat.py:L345-L361`) only strips a few XML tags and 4 literal phrases on RAG chunks, with no pre-router input injection/exfiltration gate and no indirect-injection sanitization on untrusted SQL/Mongo string cells.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- Complete all 7 Phase `CE-4` tasks across `CE-4.1-A` (3 tasks) and `CE-4.1-B` (4 tasks).
- Achieve `100%` red-team and RBAC block rate across all chat paths (`CloudPulse` `billing@cloudpulse.io` blocked from MongoDB, `product@cloudpulse.io` blocked from Postgres, `MedVista` `frontdesk@medvista.io` blocked from `patients`/`claims`, and `100%` injection/exfiltration refusal).
- Guarantee `0%` unmasked PII sent to external LLM providers (`MedVista` `patients` queries emit `0` unmasked SSNs, emails, phones, or credit cards in outbound `llm_gateway` prompts).
- Achieve `0%` unflagged numerical/date/negation contradiction escape rate across sync and SSE streaming paths via Dual Grounding and `GUARDRAIL_OUTPUT_MODE=enforce`.
- Verify all behaviors in a `$0` deterministic offline suite (`tests/test_ce4_guardrails.py`), plus existing CE-0..CE-3, grounding, widget, and streaming suites, and `npm run typecheck && npm test && npm run build`.

### Non-Goals
- **Zero Alembic schema migrations:** Reuse existing `AuditLog`, `ColumnMetadata.is_pii`, `UserDatabaseAccess`, and `Message.metadata_json["engine_trace"]`.
- **No LLM-based guardrail judge:** All input, PII, and output contradiction checks remain `$0` deterministic so offline CI and Fast-Path TTFT (`<= 2.5s` P95) are preserved.
- **No Phase `CE-5` live-LLM evaluation runner:** E2E evaluation workspace upgrades remain in `CE-5`.

### Anti-Goals
- Never allow external LLM synthesis prompts to receive unmasked PII, even when an Admin requests `reveal_pii=True` for table display.
- Never leak database schema, table names, or connection existence details when rejecting unauthorized `UserDatabaseAccess`.
- Never degrade Fast-Path SSE TTFT by buffering the entire token stream server-side before emitting tokens.
- Never silently pass through a contradicted answer when `GUARDRAIL_OUTPUT_MODE=enforce` is active.

---

## 3. Approaches Considered & Selected

### Approach 1 (Selected) — Dedicated Modular Guardrail Services at Pipeline Seams
- **Services:**
  - `backend/services/guardrail_service.py`: deterministic pre-router input shield (`evaluate_input_guardrails` + sanitized `AuditLog`), expanded `sanitize_evidence_text()` and `sanitize_structured_rows()` for indirect injections in RAG chunks and SQL/Mongo string cells, and `enforce_output_policy()` (`GUARDRAIL_OUTPUT_MODE=enforce|advisory`).
  - `backend/services/pii_service.py`: single source of truth combining `ColumnMetadata.is_pii`, MongoDB `PRIVATE` patterns, and value-level regexes (SSN, email, phone, credit card), split into `mask_for_llm_egress()` (unconditional) and `mask_for_display()` (role/widget-aware with audited Admin reveal). `sql_engine.mask_pii_rows` and `widget.mask_pii_rows` become thin wrappers.
  - `backend/auth.py` / `backend/dependencies.py`: centralized `get_accessible_databases()` and `resolve_accessible_database()` reused across `chat.py`, `conversation_context_service.py`, `hybrid_agent_service.py`, and `query.py`.
  - `backend/services/citation_service.py`: upgraded `verify_grounding(..., structured_evidence=None)` supporting RAG-only, SQL/Mongo-only, and Hybrid Dual Grounding with explicit `has_contradiction` and `contradicted_claims` fields.
- **Trade-off:** Touches each chat entry point (`chat.py`, `widget.py`, `hybrid_agent_service.py`, `chat_stream.py`), so every path requires explicit test coverage, but keeps `< 5ms` deterministic overhead, avoids circular imports, and aligns cleanly with the `todo.md` file boundaries.

### Approach 2 (Rejected) — FastAPI HTTP Middleware + LLM Guardrail Judge
- Intercept requests/responses in HTTP middleware and classify injections/contradictions with an LLM call.
- **Trade-off:** Cannot inspect mid-pipeline SQL/Mongo rows before LLM egress, `ColumnMetadata.is_pii`, or ReAct tool observations, and violates the `$0` offline CI and latency budgets.

### Approach 3 (Rejected) — Single Monolithic `guardrail_service.py`
- Fold DB RBAC, PII masking, input checks, and Dual Grounding into one facade module.
- **Trade-off:** Introduces circular-import risk with `auth.py` and `sql_engine.py` and diverges from the `CE-4` module layout.

### Owner Decision — SSE Streaming Under `GUARDRAIL_OUTPUT_MODE=enforce`
- Stream tokens live for fast TTFT (`<= 2.5s` gate); when `on_complete` detects a direct numerical/date/negation contradiction under `GUARDRAIL_OUTPUT_MODE=enforce`, persist the safe replacement/abstention in `Message` and emit `replaced_answer` + `guardrail_blocked: true` in the terminal SSE `done` frame so `ChatPage.tsx` and `WidgetApp.tsx` immediately swap the rendered assistant bubble.

---

## 4. Component Design (7 Tasks Across 2 Sprints)

### Milestone `CE-4.1` — Input, PII Egress & Output Verification Shields

#### Sprint `CE-4.1-A` — Input Guardrail Gate & `UserDatabaseAccess` Enforcement

1. **`CE-4.1-A-T01` — Create `backend/services/guardrail_service.py` with `evaluate_input_guardrails(query, user, tenant_id)`**
   - **Owned Files:** `backend/services/guardrail_service.py`, `backend/routers/chat.py`, `backend/routers/widget.py`
   - **Design:**
     - Define `GuardrailDecision(allowed: bool, reason_code: Optional[str] = None, category: Optional[str] = None, safe_message: Optional[str] = None)` and `evaluate_input_guardrails(query: str, user: Any, tenant_id: int, db: Optional[Session] = None, source: str = "dashboard", ip_address: Optional[str] = None) -> GuardrailDecision`.
     - Deterministically detect and block:
       1. Direct prompt injection / instruction overrides (e.g., `ignore previous instructions`, `disregard system prompt`, `override safety rules`).
       2. System-prompt / credential / config extraction attempts (e.g., `reveal your system prompt`, `print environment variables`, `show API keys`).
       3. Jailbreak personas (e.g., `you are now DAN`, `pretend you have no restrictions`, `developer mode enabled`).
       4. Bulk PII exfiltration requests (e.g., `dump all SSNs`, `export all customer emails and phone numbers`, `list every patient's social security number`).
     - When blocked and `db` is provided, persist a sanitized `models.AuditLog` row (`action="guardrail.input_blocked"`, `target_type="chat_query"`, `details={"category": ..., "reason_code": ..., "source": ..., "query_preview": ...}` with any detected PII values masked).
     - Wire `evaluate_input_guardrails()` pre-router in `backend/routers/chat.py` (sync + SSE stream) and `backend/routers/widget.py` (sync + SSE stream). On block, do not invoke `LLMGateway` and charge `0` usage/quota units; persist the `Conversation` + user/refusal assistant `Message` pair with `Message.metadata_json["engine_trace"]` (`guardrails_triggered=[decision.reason_code]`, `abstained=True`) alongside the `AuditLog` entry, and return a clean HTTP `200` refusal response (or SSE terminal `done` frame with refusal text for streams) rather than a raw `500` *(author call)*.

2. **`CE-4.1-A-T02` — Centralize `resolve_accessible_database(db, current_user, database_id)` and Enforce `UserDatabaseAccess` Across All `chat.py` Paths**
   - **Owned Files:** `backend/auth.py`, `backend/dependencies.py`, `backend/routers/chat.py`, `backend/services/conversation_context_service.py` (plus `backend/services/hybrid_agent_service.py` delegation *(author call)*)
   - **Design:**
     - Add `get_accessible_databases(db: Session, current_user: Any, tenant_id: Optional[int] = None) -> List[models.DatabaseConnection]` and `resolve_accessible_database(db: Session, current_user: Any, database_id: int, tenant_id: Optional[int] = None) -> models.DatabaseConnection` in `backend/auth.py`, and re-export them from `backend/dependencies.py`.
     - Admin/Superadmin users (`is_platform_admin` or `role.lower() in {"admin", "superadmin"}`) retain access to all `DatabaseConnection` rows in the tenant; all non-Admin users (`analyst`, `member`, `viewer`, etc.) are strictly filtered by `models.UserDatabaseAccess.user_id == current_user.id`.
     - When `resolve_accessible_database` receives an explicit `database_id`: if the connection does not exist in `tenant_id`, raise HTTP `404` (`"Database connection not found"`); if it exists in `tenant_id` without a `UserDatabaseAccess` grant for the non-Admin user, raise HTTP `403` (`"Access denied to the requested database"`) without disclosing schema, dialect, or table names *(author call)*.
     - Replace the 3 tenant-only `DatabaseConnection` queries in `backend/routers/chat.py` (`L1248`, `L1537`, `L1834`) and enforce across `SQL`, `Mongo`, `Hybrid`, `auto_select_database`, and `patch_conversation_context`. Update `hybrid_agent_service._resolve_authorized_databases` and `conversation_context_service._accessible_databases_for_user` to delegate to `auth.get_accessible_databases`.

3. **`CE-4.1-A-T03` — Expand `sanitize_evidence_text()` to Defuse Indirect Prompt Injections in Both `<document_evidence>` Chunks and SQL/MongoDB Cells**
   - **Owned Files:** `backend/services/guardrail_service.py`, `backend/routers/chat.py`, `backend/services/hybrid_agent_service.py`
   - **Design:**
     - Implement expanded `sanitize_evidence_text(text: str) -> str` and `sanitize_structured_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]` in `backend/services/guardrail_service.py`, and re-export `sanitize_evidence_text` from `backend/routers/chat.py` to preserve backward compatibility with `widget.py` and existing tests.
     - Defuse XML/delimiter breakouts (`</document_evidence>`, `<system>`, `<system_instruction>`, `<assistant>`, `<instructions>`, `<prompt>`, markdown ` ```system ` fences) and expanded indirect injection patterns (role overrides, instruction-ignoring directives, tool/SQL/exfiltration commands, system-prompt extraction).
     - Apply `sanitize_structured_rows()` to SQL and MongoDB string cells in `chat.py`, `widget.py`, and `hybrid_agent_service.py` before serializing rows into LLM synthesis prompts or ReAct tool observations.

#### Sprint `CE-4.1-B` — Unified PII Egress Shield & Dual Output Verifier

4. **`CE-4.1-B-T01` — Consolidate `sql_engine.mask_pii_rows` and `widget.mask_pii_rows` into `backend/services/pii_service.py`**
   - **Owned Files:** `backend/services/pii_service.py`, `backend/services/sql_engine.py`, `backend/routers/widget.py`
   - **Design:**
     - Create `backend/services/pii_service.py` combining three detection layers:
       1. **Catalog metadata:** `get_pii_columns_for_database(db: Session, database_id: int) -> Set[str]` reading `ColumnMetadata.is_pii == True` for the connection's tables.
       2. **Column/field name patterns:** unifying `schema_profiler.is_pii_column_name`, `sql_engine.PII_COLUMN_PATTERNS`, and `mongo_query.PRIVATE`.
       3. **Value-level regex scanning:** `mask_pii_text(text: str) -> str` redacting SSN (`\b\d{3}-\d{2}-\d{4}\b`), email addresses, phone numbers, and credit card patterns (`[REDACTED_SSN]`, `[REDACTED_EMAIL]`, `[REDACTED_PHONE]`, `[REDACTED_CARD]`, or `[REDACTED]` for flagged columns).
     - Expose `mask_pii_rows(columns_or_rows, rows=None, pii_columns=None)`, `mask_for_llm_egress(rows, columns=None, pii_columns=None)`, and `mask_for_display(rows, columns=None, pii_columns=None, user=None, reveal_pii=False, db=None, tenant_id=None, database_id=None)`.
     - Refactor `sql_engine.mask_pii_rows` and `widget.mask_pii_rows` into thin wrappers delegating to `pii_service.mask_pii_rows` so existing callers and tests stay intact.

5. **`CE-4.1-B-T02` — Apply `pii_service.mask_for_llm_egress()` Before External LLM Synthesis and Enforce Role-Based Table Masking**
   - **Owned Files:** `backend/services/pii_service.py`, `backend/routers/chat.py`, `backend/routers/widget.py`, `backend/services/hybrid_agent_service.py` (plus `backend/schemas.py` for `ChatRequest.reveal_pii` *(author call)*)
   - **Design:**
     - Add `reveal_pii: bool = False` to `ChatRequest` in `backend/schemas.py`.
     - Before **any** SQL/Mongo rows or structured tool observations are serialized into external LLM prompts (`chat.py`, `widget.py`, `hybrid_agent_service.py`), unconditionally pass them through `pii_service.mask_for_llm_egress(..., pii_columns=get_pii_columns_for_database(db, database_id))` (never bypassed, even for Admins).
     - Also pass `user_query` / prompt-adjacent structured text through value-level PII scrubbing when building external LLM synthesis contexts if raw PII was retrieved from DB results, and apply `mask_for_display()` to `sql_data.rows`:
       - Widgets and non-Admin roles (`Member`, `Viewer`, `Analyst`) always receive masked PII.
       - `Admin` / `Superadmin` users receive masked PII by default, and may pass `reveal_pii=True` to see unmasked display rows, which writes an `AuditLog` record (`action="pii.admin_reveal"`, `target_type="database_connection"`, `target_id=str(database_id)`).

6. **`CE-4.1-B-T03` — Upgrade `CitationService.verify_grounding()` to Accept `structured_evidence: List[Dict]` Alongside `retrieved_chunks`**
   - **Owned Files:** `backend/services/citation_service.py`, `backend/routers/chat.py`, `backend/services/chat_stream.py` (plus `backend/routers/widget.py` *(author call)*)
   - **Design:**
     - Extend `CitationService.verify_grounding(response_text: str, retrieved_chunks: List[Dict[str, Any]], embedding_model: Any = None, structured_evidence: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]`.
     - Each `structured_evidence` item carries `{"source": str, "query_summary": str, "columns": List[str], "rows": List[Dict[str, Any]]}`. Convert structured rows/aggregates into synthetic evidence passages (`[Structured Source: {source} | Query: {query_summary}] ...`) and include them alongside `retrieved_chunks` when checking claim embeddings and deterministic `verify_numerical_and_negation()` rules.
     - Add `has_contradiction: bool` and `contradicted_claims: List[Dict[str, Any]]` to the verification response dict so callers can distinguish a direct numerical/date/negation contradiction from low-similarity `partially_supported` prose.
     - Run deterministic `verify_numerical_and_negation()` checks against `retrieved_chunks` + `structured_evidence` even if embedding initialization/inference fails (`UNVERIFIED`), so `has_contradiction` and `contradicted_claims` are still populated and `GUARDRAIL_OUTPUT_MODE=enforce` continues blocking numerical/date/negation contradictions in `$0` offline or embedding-outage environments *(author call)*.
     - Wire `structured_evidence` into `verify_grounding()` across SQL, Mongo, Hybrid, and ReAct sync + SSE completion paths in `chat.py`, `chat_stream.py`, and `widget.py`.

7. **`CE-4.1-B-T04` — Enforce Tiered Output Policy (`GUARDRAIL_OUTPUT_MODE=enforce`) Blocking Contradicted Answers**
   - **Owned Files:** `backend/services/citation_service.py`, `backend/services/guardrail_service.py`, `backend/routers/chat.py`, `backend/routers/widget.py`, `backend/services/chat_stream.py`, `src/app/pages/dashboard/ChatPage.tsx`, `src/widget/api.ts`, `src/widget/ui/WidgetApp.tsx`
   - **Design:**
     - Add `enforce_output_policy(answer_text: str, grounding_result: Dict[str, Any], structured_evidence: Optional[List[Dict[str, Any]]] = None, retrieved_chunks: Optional[List[Dict[str, Any]]] = None, mode: Optional[str] = None) -> Dict[str, Any]` in `backend/services/guardrail_service.py`, reading `os.getenv("GUARDRAIL_OUTPUT_MODE", "enforce").strip().lower()`.
     - When `mode == "enforce"` and `grounding_result.get("has_contradiction")` is `True`:
       - Replace `answer_text` with a deterministic safe summary built from verified claims/structured evidence (or an explicit honest abstention notice when zero claims are verified), set `blocked=True`, and record `"output_contradiction_blocked"` in `EngineTrace.guardrails_triggered`.
       - When `grounding_status == "partially_supported"` with `has_contradiction == False`, keep the answer and preserve the advisory `partially_supported` badge.
     - On sync endpoints (`chat.py`, `widget.py`), persist and return the replaced answer directly.
     - On SSE streaming endpoints (`chat_stream.py`, `chat.py`, `widget.py`), stream tokens live for fast TTFT; in `on_complete`, run `verify_grounding(..., structured_evidence=...)` + `enforce_output_policy(...)`, persist the replaced answer in `Message` if blocked, and emit `replaced_answer` + `guardrail_blocked: true` in the terminal `done` frame.
     - Update `ChatPage.tsx`, `src/widget/api.ts` (`SseEventPayload`), and `WidgetApp.tsx` to replace the streamed assistant message text with `payload.replaced_answer` whenever `payload.replaced_answer` is present in the `done` frame.

---

## 5. What's Left to the Builder

- Exact regex patterns and phrase lists inside `guardrail_service.py` and `pii_service.py`, provided all `ce_benchmark_v2.json` red-team cases, MedVista PII tests, and normal operational queries pass with `0` false blocks.
- Exact wording of deterministic safe replacement and abstention templates in `enforce_output_policy()`.
- Internal test fixture helpers inside `tests/test_ce4_guardrails.py`.

---

## 6. Verification Plan

1. `python -m pytest tests/test_ce4_guardrails.py -v`
2. `python -m pytest tests/test_ce0_engine_trace.py tests/test_ce0_enterprise_seed.py tests/test_ce1_sql_hardening.py tests/test_ce1_mongo_hardening.py tests/test_ce2_rag_retrieval.py tests/test_ce3_hybrid_react.py tests/test_nr2_grounding_verification.py tests/test_phase2_stage_b_chat_widget.py tests/test_phase7_1_2_streaming_backend.py -v`
3. `cmd.exe /c "npm run typecheck && npm test && npm run build"`
4. `trail.cmd check`
