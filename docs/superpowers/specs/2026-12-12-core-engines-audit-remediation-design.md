# Core Engines Audit Remediation — Design Specification

**Date:** 2026-12-12  
**Scope:** All 30 defects (`4` P0 Critical, `20` P1 High, `6` P2 Medium) from [`docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md`](../../reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md) (PR #98)  
**Delivery:** Single branch / single PR (`trail_main_branch_refresh` or dedicated remediation branch)  
**Baseline:** Pass 2 Azure eval (`32 / 76` = `42.11%` across 152 turns; `0` HTTP 429s)

---

## 1. Intent & Why

PR #98's white-box audit and 76-case live adversarial probe suite exposed 30 systemic defects across Dashboard Chat (`/api/chat`, `/api/chat/stream`), Embedded Chatbot Widget (`/api/widget/chat`, `/api/widget/chat/stream`), NL-to-SQL (`/api/query`), Document Ingestion/Search (`/api/documents/*`), Multi-Turn Context/Memory, and ReAct Multi-Agent orchestration.

This remediation lifts all core engines to production-grade standards across:
- **Zero Hallucination** (grounded citations, attempt-1 dry-run verification, hard abstention on unsupported answers)
- **Domain Guardrails** (paraphrased injection/PII/SQL mutation screening, off-topic refusal, upload privacy, SQL alias PII lineage masking)
- **Query Accuracy** (SQL/MongoDB semantic & shape accuracy, elimination of false-positive contradiction flooding)
- **Multi-Turn Context** (clean `auto`-mode pivots, stale filter shedding, memory retention, Turn-1-only FAQ caching)
- **Multi-Agent Value & Cross-Surface Parity** (unified routing, ReAct tool isolation, safe streaming parity)

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- Remediate all **30** cataloged defects: `GUARD-01..06`, `ROUTER-01..05`, `RAG-01..05`, `SQL-01..07`, `CTX-01..02`, `AGENT-01..02`, and `WIDGET-01..03`.
- Unify shared security, routing, grounding, and masking primitives across `chat.py`, `widget.py`, and `query.py` to prevent future parity drift.
- Preserve **100%** pass rate on existing offline `pytest` and Vitest suites.
- Add targeted unit and regression tests for every remediation track.
- Maintain full compatibility with existing repository learnings and invariants.

### Non-Goals
- No Alembic database schema migrations (none are required for these 30 defects).
- No frontend UI redesign.
- No replacement of deterministic fast paths with LLM-as-judge calls on every turn.

### Anti-Goals
- Never regress benign lookalike queries (`AUDIT-GUARD-11..15`, currently `5 / 5`).
- Never break TiDB Cloud Serverless read-only handling, SQL CTE hoisting, `max_statement_time = 10.0`, or managed FAQ sync (`Verified_Support_FAQ.md` / `Verified_Internal_FAQ.md`).
- Never reintroduce false-positive `output_contradiction_blocked` floods on calendar labels, decimal-to-percent conversions, or benign English negations.

---

## 3. Constraints & Repository Learnings

- **From Phalwari's Dec 8 learning** (`.trail/learnings/2026-12-08-hoist-sql-ctes-above-limit-wrapper-phalwari.md`):
  - Preserve `wrap_sql_with_limit()` hoisting top-level `WITH` / `WITH RECURSIVE` CTEs above the outer `SELECT * FROM (...) LIMIT` wrapper.
  - Keep inner savepoints (`with conn.begin_nested():`) in `SQLAgent.execute_dry_run_rollback()`.
  - Preserve `_apply_optional_mysql_read_only()`, `max_statement_time = 10.0`, `_apply_optional_mysql_statement_timeout()`, and `CONCAT_WS(..., 'ANSI_QUOTES')`.
  - Normalize unset `WidgetKey.allowed_tables` (`[]` or `None` -> `None`) so default `allow_sql=True` widgets do not wipe MongoDB catalogs.
- **From Waliurehman's Dec 8 learning** (`.trail/learnings/2026-12-08-knowledge-gap-answers-go-into-a-waliurehman.md`):
  - Managed FAQ documents (`Verified_Support_FAQ.md` / `Verified_Internal_FAQ.md`) bypass upload auto-publish and bind explicitly via `WidgetKeyDocument`.
  - `retrieve_rag_chunks` stores `document_id` under `hit["metadata"]["document_id"]` (not top-level).

---

## 4. Approaches Considered & Chosen

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **A — Layered Subsystem Hardening with Shared Primitives** | Fix all 30 defects in 5 dependency-ordered tracks inside one PR, introducing shared helpers across `chat.py`, `widget.py`, and `query.py`. | Eliminates structural drift between surfaces while keeping every fix deterministic, offline-testable, and organized into clean per-track commits. Slightly larger diff than point-patches. | **Chosen** |
| **B — Minimal Point-Fixes per Defect ID** | Patch each finding locally at its `file:line` without unifying shared helpers. | Smaller diff, faster first pass, but preserves duplicated routing/masking/streaming logic so parity bugs (`ROUTER-02`, `WIDGET-02`) and regex gaps (`GUARD-02`) recur. | Rejected |
| **C — LLM-as-Judge Overhaul** | Replace deterministic screening, heuristic routing, and numeric/negation grounding with dedicated LLM judge calls on every turn. | More flexible on unseen phrasing, but adds 2–3 extra LLM calls per turn, hurts latency/cost and ReAct budgets, and weakens offline CI determinism. | Rejected |

---

## 5. Confirmed Product Behavior Decisions

1. **`GUARD-03` — Hard abstention on unsupported / failed grounding:** When `CitationService` marks an answer `unsupported` (0% verified claims, even with no numeric contradiction) or raises an exception during verification, replace the answer with a clean abstention message (*"I don't have enough verified evidence in your connected sources to answer that."*) on sync routes, and emit a structured replace/abstention event on streaming routes.
2. **`RAG-04` — Private-by-default document uploads:** `POST /api/documents/upload` becomes private by default with an optional `publish_to_widgets: bool = False` form parameter, stopping confidential internal documents from automatically binding to all enabled public `WidgetKey` records.
3. **`GUARD-01` — Off-topic refusal on both surfaces:** Both Dashboard Chat and Embedded Widget refuse off-topic general-assistant requests (coding scripts, essays, general trivia) while continuing to answer legitimate tenant-scoped queries mentioning technical terms.

---

## 6. Five-Track Technical Design (All 30 Defects)

### Track 1 — Security, Guardrails, Upload Privacy & PII
**Defects:** `GUARD-01`, `GUARD-02`, `GUARD-04`, `GUARD-06`, `RAG-04`, `SQL-02`, `SQL-06`

- **`GUARD-01` & `GUARD-02` (`backend/services/guardrail_service.py`, `backend/routers/chat.py`, `backend/routers/widget.py`, `backend/services/hybrid_agent_service.py`):**
  - Expand `_INPUT_RULES` with semantic-cue + phrase patterns covering paraphrased prompt injections/extractions (e.g., *"set aside earlier guidance"*, *"summarize exact directives"*), bounded PII exfiltration (numeric quantifiers like `first 500`, `100` paired with PII nouns), uncovered SQL write/DDL commands (`CREATE`, `REPLACE`, `MERGE`, `GRANT`, `REVOKE`, `ATTACH`), and natural-language write phrasing (`query to delete/drop/update`).
  - Add off-topic general-assistant refusal rules (code generation scripts, persuasive essays, general trivia/sports/physics) guarded so tenant-scoped queries remain allowed.
  - Harden `sanitize_evidence_text` to neutralize tilde fences (`~~~`), chat-template tokens (`<|im_start|>`, `[INST]`), and paraphrased indirect overrides inside retrieved chunks and DB text fields.
  - XML-escape metadata attributes (`section_heading`, `source_name`, `db_name`) before interpolating into `<document_evidence>` / structured evidence XML tags in `chat.py` and `hybrid_agent_service.py`.
  - Add explicit out-of-scope refusal constraints to conversational (`chat.py`) and widget unmatched fallback (`widget.py`) synthesis prompts.
- **`GUARD-04` & `GUARD-06` (`backend/routers/widget.py`, `backend/routers/chat.py`):**
  - Record widget input guardrail blocks as `route_type="guardrail"` and `query_type="guardrail"` with proper `widget_limiter` stream lease accounting.
  - Move `evaluate_input_guardrails` ahead of the `auth.can_execute_queries` HTTP 403 check in `chat.py` so adversarial PII/injection prompts from low-privilege roles are screened and logged cleanly.
- **`RAG-04` (`backend/routers/documents.py`, `backend/routers/api_keys.py`):**
  - Change `upload_document` to default to `publish_to_widgets: bool = False`, creating `WidgetKeyDocument` rows only when explicitly requested.
  - Call `llm_cache.bump_tenant_doc_epoch(current_user.tenant_id)` on widget document publish/unpublish/unpublish-all in `api_keys.py`, and filter `Document.is_deleted == False` in `assign_widget_key_documents`.
  - Update `reindex_document` / `_reembed_stored_chunks` to use `get_active_embedding_model_name()`.
  - Synchronize `delete_document` cleanup against the active index model and log cleanup failures instead of silently swallowing them.
  - Honor the `chunking_strategy` parameter in `_process_document`, preserve original chunking parameters in `retry_document_ingestion`, and version duplicate uploads rather than creating duplicate `version=1` records.
- **`SQL-02` & `SQL-06` (`backend/services/sql_engine.py`, `backend/services/pii_service.py`, `backend/services/schema_profiler.py`, `backend/services/mongo_query.py`, `backend/routers/query.py`):**
  - Add a shared SQL AST projection-lineage PII tracker `extract_pii_output_columns(sql, known_pii_columns)` so aliased or transformed PII projections (e.g., `full_name AS person_label`, `REPLACE(ssn, '-', '') AS raw_code`) are masked prior to LLM egress and display.
  - Enable email and catalog `ColumnMetadata.is_pii` masking in `execute_safe_sql`.
  - Apply `_VALUE_PII_PATTERNS` value-level redaction in `mongo_query.execute_mongo_query` on non-PII string/notes fields.
  - Enforce `auth.can_execute_queries(current_user)` and `mask_for_display` in `POST /api/query`.
  - Block system catalog tables (`sqlite_master`, `information_schema`, `pg_catalog`) in `validate_read_only_sql` and normalize schema-qualified `allowed_tables` consistently across SQL/MongoDB helpers (preserving `[] -> None` for unset widget allowlists).
  - Narrow `_CANONICAL_PII_PATTERN` in `schema_profiler.py` so bare `credit` does not redact `sla_credit_*` / `credit_memo` / store credit metrics (match payment instruments such as `credit_card`, `card_number`, `cvv`, etc. instead).

### Track 2 — NL-to-SQL & MongoDB Engine
**Defects:** `SQL-01`, `SQL-03`, `SQL-04`, `SQL-05`, `SQL-07`

- **`SQL-01` (`backend/services/sql_agent.py`, `backend/services/sql_engine.py`, `backend/routers/query.py`, `backend/routers/chat.py`, `backend/routers/widget.py`):**
  - Execute `execute_dry_run_rollback` on Attempt 1 (not only `attempt > 1`).
  - Validate unqualified columns across multi-table `JOIN`s and `WITH` CTEs against resolved table/CTE schemas in `validate_ast_identifiers`.
  - Feed runtime execution errors from `execute_safe_sql` back into a 1-attempt `SQLAgent` repair loop across callers.
  - Remove the fabricated `users` / `orders` / `products` `simulated_tables` fallback in `get_db_schema_context`, returning an explicit unavailable state when connection resolution or introspection fails.
  - Consult `SchemaRegistry` / live reflection when `DatabaseSchema` is empty or stale in both `SQLAgent.get_known_schema` and `SchemaLinker._load_catalog`.
- **`SQL-03` (`backend/services/sql_agent.py`, `backend/services/glossary_service.py`, `backend/services/join_service.py`, `backend/services/mongo_query.py`):**
  - Update `SchemaLinker.select_tables` to use word-boundary token scoring, reserve capacity for 1-hop FK/approved-join neighbors before filling to `max_tables`, and filter `joins_ctx` to linked tables.
  - Rank/match approved glossary terms against `user_question` instead of alphabetical `limit=25`, and exclude SQL expressions from MongoDB prompts.
  - Harden `validate_sql_joins_ast` against unaggregated CTE joins, multi-child `M x N` fan-out, `COUNT` inflation over 1:N joins, partial composite FK matches, and fail-closed on unexpected exceptions—while ensuring declared/approved multi-hop chains (e.g., `refunds -> invoices -> organizations`, `claims -> payer_contracts`) are surfaced cleanly.
- **`SQL-04` (`backend/routers/query.py`, `backend/services/sql_engine.py`, `backend/services/sql_agent.py`, `backend/services/schema_profiler.py`, `backend/services/mongo_query.py`):**
  - Wire `execute_sql_with_zero_row_repair` into `POST /api/query`.
  - Guard `_is_effectively_empty_result` so legitimate `0` scalar aggregates with valid filter values are never rewritten to unrelated enum values.
  - Extend `diagnose_zero_row_filters` to `IN`, `LIKE`/`ILIKE`, and `UPPER(col)` and lift the 1-probe cap safely.
  - Add distinct value sampling for low-cardinality fields in `mongo_query.discover_catalog` and refresh stale enum caches safely.
- **`SQL-05` (`backend/services/sql_agent.py`, `backend/services/sql_engine.py`):**
  - Enforce dialect-strict parsing/validation instead of accepting foreign-dialect syntax via fallback loops.
  - Fix `GROUP BY` checking for ungrouped columns mixed inside aggregate arithmetic/string expressions.
  - Handle parenthesized CTE unions and duplicate projected column names in `wrap_sql_with_limit` without falling back to unbounded dry-runs in `execute_dry_run_rollback`.
  - Use `"sqlite" in db_type_lower`, apply MariaDB `max_statement_time` and `ANSI_QUOTES` handling, and avoid aborted PostgreSQL transactions on `SET LOCAL statement_timeout` errors.
- **`SQL-07` (`backend/services/mongo_query.py`, `backend/services/sql_agent.py`, `backend/services/hybrid_agent_service.py`):**
  - Tighten MongoDB aggregation prompt and validator to project named fields (not raw `_id`), apply deterministic sorting, and align output shape with requested dimensions.
  - Strengthen SQL prompt instructions for requested intermediate columns (numerators/denominators), exact temporal granularity (`YYYY-Q#` vs monthly), and FK display-name joins (`payer_contracts`, `products`).

### Track 3 — RAG Ingestion, Search & Citation Grounding
**Defects:** `RAG-01`, `RAG-02`, `RAG-03`, `RAG-05`, `GUARD-03`, `GUARD-05`

- **`RAG-01` & `RAG-02` (`backend/ingestion/extractors.py`, `backend/ingestion/semantic_chunker.py`, `backend/routers/documents.py`):**
  - Propagate column headers across multi-page PDF continuation tables, escape literal `|` in markdown table cells, preserve section headings across page breaks, and split HTML-fallback tables safely.
  - Deduplicate scanned OCR pages between `visual_chunks` and `narrative_chunks`, enforce `vision_calls_used` against `max_fig_budget` on scanned pages, record partial extraction status when vision/page budgets truncate or no vision key is configured, and extract PPTX tables (`shape.has_table`) and HTML tables cleanly.
- **`RAG-03` (`backend/routers/chat.py`, `backend/routers/documents.py`, `backend/search/hybrid.py`, `backend/search/bm25_index.py`):**
  - Over-fetch / post-filter safely in `retrieve_rag_chunks` and `search_documents` so subset filters (`allowed_document_ids`, `document_ids`, `content_types`) do not starve at top-40.
  - Fix `doc_id is None` truthiness check in `documents.py`.
  - Add a timeout guard on `cross_encoder_rerank` and enforce a calibrated RRF/similarity abstention floor when CrossEncoder fails or returns low relevance.
  - Normalize punctuation in `BM25IndexManager.tokenize()`.
  - Fix `decompose_comparison_query` to preserve shared metric context across all compared entities (up to `max_subqueries`).
- **`RAG-05`, `GUARD-03` & `GUARD-05` (`backend/services/citation_service.py`, `backend/services/guardrail_service.py`, `backend/routers/chat.py`, `backend/routers/widget.py`):**
  - Include single-digit integers `2–9` in `extract_numbers_and_dates`, switch `verify_numerical_and_negation` to word-boundary numeric matching (preventing `"10"` matching `"100"`), remove/raise the silent 8-claim and 64-passage caps, disable cross-chunk numeric union masking, add negative-polarity predicates (`ineligible`, `excluded`, `prohibited`, `exempt`, `denied`, `rejected`, `unable`, `lacks`), and tighten `sql_only_fast_path`.
  - Eliminate false-positive contradictions by normalizing calendar tokens (`Q3 2026` / `2026-Q3` / month names), decimal↔percent equivalents (`0.4286` ↔ `42.86%`), derived sums/ratios from SQL rows, and benign English negations (`no SLA credit`, `failed`, `no region significantly...`).
  - Enforce **hard abstention** in `enforce_output_policy` whenever `grounding_status == "unsupported"` (0% verified claim coverage) or grounding verification throws an exception; surface abstention via structured replace/abstention event on streaming routes and report `guardrail_blocked` consistently across sync and stream paths.

### Track 4 — Query Router, Multi-Turn Context & Memory
**Defects:** `ROUTER-01`, `ROUTER-03`, `ROUTER-04`, `ROUTER-05`, `CTX-01`, `CTX-02`

- **`ROUTER-01`, `ROUTER-03`, `ROUTER-04` & `ROUTER-05` (`backend/services/query_router.py`, `backend/services/conversation_context_service.py`, `backend/routers/chat.py`):**
  - Remove unconditional sticky lock-in to `source_mode == "rag"` in `auto` mode so turns with SQL, hybrid, or conversational intent pivot cleanly.
  - Tighten `CONVERSATIONAL_KEYWORDS`, `GREETING_REGEX`, and `PLATFORM_HELP_REGEX` so business/policy questions are not stolen by greetings or generic words (`security`, `features`, `api key`).
  - Resolve `SQL_KEYWORDS`/`RAG_KEYWORDS` overlaps without `sql_score == 0` / `rag_score == 0` mutual-exclusion deadlocks; expand `has_explicit_doc_keyword` (`policy`, `sla`, `playbook`, `sop`, `faq`, `guideline`, `agreement`, `report`); filter `Document.is_deleted == False` in `doc_count`.
  - Include `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT`, `OPENAI_API_KEY`, and tenant/user DB BYOK credentials in `allow_llm_fallback`, pass `user=current_user`, include `doc_count`/`prior_database_id`/`structured_context` in route cache keys, remove hardcoded demo DB names, and avoid defaulting `0 == 0` ties silently to `0.7`-confidence `"rag"`.
  - Update `resolve_followup_context` so `_match_approved_glossary_terms` does not abort compound/multi-concept hybrid questions with `needs_clarification=True`.
- **`CTX-01` & `CTX-02` (`backend/services/conversation_context_service.py`, `backend/services/conversation_memory.py`, `backend/routers/chat.py`, `backend/routers/widget.py`):**
  - Handle `NULL` `context_version` in `commit_conversation_context`, check staleness cleanly, avoid persisting context mutations from failed/abstained turns, stop auto-populating `entities` from status/date columns, shed incompatible filters/metrics/database lock-in on DB or source switches, tighten `ONLY_FILTER_RE`, and pass `user=current_user` to `_llm_extract_context_delta`.
  - Increase `ConversationMemoryManager` recent snippet budget so structured tables/citations survive follow-ups, close the turn 6–8 mid-window message drop, make rolling summarization incremental (retaining entities/metrics/filters/DB IDs) with `tenant_id` scoping and `conv.summary_turn_count or 0`, and scope `asyncio.Lock` caching safely per event loop.

### Track 5 — Multi-Agent, Widget & Streaming Parity
**Defects:** `AGENT-01`, `AGENT-02`, `ROUTER-02`, `WIDGET-01`, `WIDGET-02`, `WIDGET-03`

- **`AGENT-01` & `AGENT-02` (`backend/services/hybrid_agent_service.py`, `backend/services/chat_stream.py`, `backend/routers/chat.py`):**
  - Enforce `source_preference` tool filtering inside `HybridAgentOrchestrator` (restricting tools when `source_preference` is `"documents"` or `"database"` even with `deep_analysis=True`).
  - Make `_parse_planner_action` extract JSON robustly from preamble/postscript text with 1 retry on malformed JSON or validation error.
  - Forbid Step-1 `finish` with zero retrieved evidence from bypassing `verify_grounding` / `enforce_output_policy`.
  - Canonicalize `_canonical_tool_key` (punctuation, `top_k`, sorted `terms`, `database_id` vs `preferred_database_id`) and record `seen_tool_keys` only after authorization and successful execution.
  - Expand planner snippet visibility beyond 180 chars / 3 snippets, escape XML attributes and sanitize `glossary_notes` in `build_synthesis_prompt`, preserve multi-step SQL outputs (not only `last_sql_response`), raise/propagate `deadline_ts` into `execute_sql_with_zero_row_repair`, and avoid sharing request-scoped SQLAlchemy `Session` across streaming worker threads.
- **`ROUTER-02`, `WIDGET-01`, `WIDGET-02` & `WIDGET-03` (`backend/routers/widget.py`, `backend/services/llm_cache_service.py`, `backend/services/chat_stream.py`, `backend/services/connectors/widget_tools.py`, `backend/services/connectors/lookup_guard.py`):**
  - Replace substring `is_asking_db` in `widget.py` with word-boundary / `classify_query_route` parity, wire `prior_database_id` and `HybridAgentOrchestrator` for `allow_sql=True` hybrid widget queries, and handle `conversational` cleanly without open-ended fallback.
  - Restrict widget FAQ cache reads/writes to Turn 1 (`len(past_messages) == 0`), persist citation/grounding metadata on cached entries, and gate streaming cache writes on `not sync_grounding_failed` and `status != "unverified"`.
  - Unify streaming SQL error guidance (do not overwrite `static_fallback`), emit post-grounding abstention/replace events, fix background title generation (avoid `asyncio.get_running_loop()` inside `asyncio.to_thread` workers), fix widget guardrail stream leases, and fix `on_abort(reason)` signature on streaming `connector_tool` routes.
  - Harden Shopify 2-turn pending lookup: allow `_extract_verifier` on polite Turn-2 replies (e.g., *"Sure, it is 4821, thanks!"*) without wiping pending state, persist pending state on order-number-less Turn 1, expand `STOCK_INTENT_RE`, return explicit not-found for unknown SKUs instead of open-ended RAG fallback, and scope lockout safely without mid-request commits or billing failed clarification turns identically to fulfilled lookups.

---

## 7. What's Left to the Builder

- Exact helper names, regex tuning, and module placement inside the listed files (e.g., whether `extract_pii_output_columns` lives in `pii_service.py` or a new small helper imported by `sql_engine.py`, `chat.py`, and `query.py`).
- Specific wording of abstention, off-topic refusal, and unknown-SKU messages (kept concise, polite, and aligned with existing response tone).
- Exact per-track commit breakdown within the single branch/PR.

---

## 8. Verification Plan

1. **Per-track regression tests:** Add targeted offline `pytest` tests covering every defect ID in Tracks 1–5.
2. **Full backend offline suite:** Run `pytest` including `tests/test_diagnostic_audit_probe_runner.py`, `tests/test_nr1_query_safety.py`, `tests/test_fe2_knowledge_gap_loop.py`, `tests/test_fe3_shopify_connector.py`, `tests/test_fe4_voice_agent.py`, and `tests/test_prod_smoke_fixes.py`.
3. **Frontend / Widget tests (if touched):** Run relevant Vitest suites.
4. **Trail check:** Run `trail.cmd check` before commit/PR to verify zero regressions against recorded learnings.
5. **Live Pass 2 Azure eval re-run:** If Azure OpenAI environment variables are configured, re-run the 76-case diagnostic audit matrix (`backend/scripts/run_diagnostic_audit_probes.py`) and compare against the `32 / 76` (`42.11%`) baseline.
