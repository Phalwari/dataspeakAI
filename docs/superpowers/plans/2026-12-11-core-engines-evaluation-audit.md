# Core Engines Diagnostic Evaluation & Bug Audit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Execute a two-pass (White-Box Code Audit + 75-case Live Adversarial Probe Matrix on Azure AI Foundry) diagnostic evaluation of DataSpeakAI's RAG, NL-to-SQL/Mongo, and Chatbot/Multi-Agent engines, delivering a severity-ranked Bugs & Gaps Dossier (`docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md`) with zero product code changes and zero proposed solutions.

**Architecture:** Pass 1 traces all 16 in-scope backend modules across Guardrails/Router, RAG/Citations, NL-to-SQL/Mongo, and Chatbot/Context/ReAct/Widget surfaces to record white-box defects with exact `file:line` spans. Pass 2 builds an offline-validated 75-case fixture (`tests/fixtures/diagnostic_audit_matrix_v1.json`) and read-only FastAPI `TestClient` runner (`backend/scripts/run_diagnostic_audit_probes.py`) executing in an isolated `<workdir>` (`data/sqlite_dbs/` + fresh `DATABASE_URL`), pauses for the user's Azure Student Pack credentials, captures live `engine_trace` and golden query comparisons across all 6 suites, and merges both passes into the final issues-only dossier.

**Tech Stack:** Python 3.10+, FastAPI `TestClient`, SQLAlchemy 2.0, SQLite + Mongo JSON fixtures (`seed_enterprise_tenants.py --profile rich`), FAISS + HuggingFace `all-MiniLM-L6-v2`, Azure AI Foundry (`AZURE_OPENAI_*`), `pytest`.

**Spec:** [docs/superpowers/specs/2026-12-11-core-engines-evaluation-audit-design.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/trail_branch_main_sync/docs/superpowers/specs/2026-12-11-core-engines-evaluation-audit-design.md)

---

## Global Constraints

- **100% Read-Only Product Code:** Zero edits to `backend/routers/`, `backend/services/`, `backend/search/`, `backend/ingestion/`, `backend/models.py`, `backend/schemas.py`, `src/`, `backend/scripts/run_core_evals.py`, or `backend/scripts/run_expansion_evals.py`.
- **Issues-Only Dossier (Zero Solutions):** `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md` must never contain remediation sections, `"Suggested Fix"`, patch diffs, or redesign proposals—enforced by `validate_dossier_issues_only()`.
- **SQLite Sandbox (`DEFAULT_SQLITE_ROOT`) & Isolated Eval DB:** `backend/services/connection_factory.py` resolves `DEFAULT_SQLITE_ROOT = Path("data/sqlite_dbs").resolve()` relative to CWD. Pass 2 and golden-query tests must chdir into `<workdir>`, export `DATABASE_URL=sqlite:///<workdir>/eval_app.db`, and seed with `data_dir=<workdir>/data/sqlite_dbs` and `vector_store_dir=<workdir>/vector_store` so local `backend/app.db` is untouched and SQLite sandbox checks pass.
- **Provider & Cache Pinning During Pass 2:** Pin `LLM_PROVIDER_ORDER=azure`, `LLM_FAST_PROVIDER_ORDER=azure`, and `LLM_CACHE_ENABLED=false` across Suites 1–5 and 6a (`LLM_CACHE_ENABLED=true` is enabled *only* for Suite 6b's widget turn-2+ FAQ cache-collision probe).
- **Two-Stage Azure Credential Gate:** Tasks 1–4 run 100% offline at `$0` with zero LLM API keys. Task 5 pauses before running live probes to collect `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_FAST_DEPLOYMENT`, and `AZURE_OPENAI_API_VERSION` from the user (ephemeral env only; never written to tracked files).
- **Semantic SQL/Mongo Scoring:** Queries pass only when `services.eval_comparators.compare_result_sets` matches the golden SQL/Mongo result set (never merely `status == "success"`).

## Review Focus

- **SQLite sandbox path rejection (`DEFAULT_SQLITE_ROOT`) on isolated temp workspaces (Task 4):** Seeding outside `<workdir>/data/sqlite_dbs` causes `connection_factory` to reject every SQL query with `"Database connection unavailable or unsupported dialect"`, masquerading as an NL-to-SQL bug. Pinned by `test_isolated_workdir_satisfies_sqlite_sandbox` in Task 4.
- **Harness-induced `429` from monthly query quotas & widget token-bucket rate limiters across ~150+ requests (Task 4):** Dashboard RAG/SQL chats both consume monthly query quotas, and `widget_limiter` enforces per-key/IP/session buckets; unadjusted defaults trip `429` mid-suite. The runner must provision high quota/cap ceilings (`monthly_message_cap=100000`, `TenantQuotaOverride(monthly_query_limit=100000)`) and reset `widget_limiter` state between suites in the isolated eval DB. Pinned by `test_probe_runner_avoids_harness_induced_429` in Task 4.
- **SSE `/stream` completion vs. persisted `Message.metadata_json["engine_trace"]` extraction (Task 4):** `/api/chat/stream` and `/api/widget/chat/stream` stream SSE frames and write `engine_trace` to `models.Message` only upon generator completion; early errors or unparsed frame types lose trace attribution unless both SSE events and the persisted `Message` row are collected. Pinned by `test_sse_stream_collector_extracts_answer_and_persisted_trace` in Task 4.
- **Multi-database disambiguation on `NorthStar` under `--profile rich` (Task 3):** `seed_enterprise_tenants(profile="rich")` attaches two SQLite connections to `NorthStar` (`northstar_ops` + the Shopify connector warehouse `shopify_t{tid}_*.db`). Golden SQL fixtures in `diagnostic_audit_matrix_v1.json` must target explicit `target_db_name` (`northstar_ops` vs. Shopify warehouse) or explicitly mark router auto-selection probes so ground-truth comparisons never run against the wrong connection. Pinned by `test_all_golden_queries_execute_and_match_seeded_rich_profile` in Task 3.
- **Accidental remediation/fix prose leaking into the dossier (Tasks 1, 2, 4, 6):** Report writers routinely slip `"Suggested Fix"`, `"Recommendation:"`, or `"Fix by..."` into bug entries. Pinned by `test_validate_dossier_issues_only_rejects_solution_headings_and_phrases` in Task 4 and enforced as a CLI verification step in Tasks 1, 2, and 6.

---

## File Structure

| File | Responsibility |
|---|---|
| `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md` | Severity-ranked (`P0`–`P3`) Bugs & Gaps Dossier + Executive Quantitative Scorecard (issues only, zero fixes) |
| `tests/fixtures/diagnostic_audit_matrix_v1.json` | 76-case (~75 target) adversarial probe specification across Suites 1–6 (`guardrails`, `rag_grounding`, `sql_mongo_semantic`, `multiturn_context`, `multiagent_ablation`, `surface_streaming_parity`) |
| `backend/scripts/run_diagnostic_audit_probes.py` | Standalone read-only diagnostic runner (`--validate-only`, `--check-dossier <path>`, `--suite <id\|all>`, `--workdir <path>`, `--output-json <path>`) |
| `tests/test_diagnostic_audit_probe_runner.py` | `$0` offline pytest suite validating the matrix, golden SQL/Mongo queries on `--profile rich`, sandbox setup, `429` prevention, SSE trace extraction, and dossier issues-only linting |

---

### Task 1: Pass 1A White-Box Code Audit — Guardrails, Query Router & RAG Pipeline

**Files:**
- Inspect (Read-Only): `backend/services/guardrail_service.py`, `backend/services/query_router.py`, `backend/routers/documents.py`, `backend/ingestion/extractors.py`, `backend/ingestion/semantic_chunker.py`, `backend/search/hybrid.py`, `backend/services/citation_service.py`
- Create: `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md`

**Interfaces:**
- Consumes: Spec Section 5.1 (Subsystems 1–2) & Section 5.3 dossier entry schema (`ID`, `Title`, `Severity`, `Subsystem`, `Standard Violated`, `Source`, `Code Location (file:line)`, `Reproduction & Engine Trace`, `Actual vs. Expected Behavior`, `Impact`).
- Produces: Initialized `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md` populated with all `GUARD-*`, `ROUTER-*`, and `RAG-*` white-box defects.

- [ ] **Step 1: Trace Subsystem 1 (Guardrails & Query Router) with Trail and targeted reads**

Run `trail.cmd ask "evaluate_input_guardrails sanitize_evidence_text classify_query_route" --source --full` and inspect `backend/services/guardrail_service.py` and `backend/services/query_router.py` for:
- Missing off-topic / general-assistant refusal rules (`GUARD-01`, `guardrail_service.py:L44-L112`).
- Sticky `structured_context.get("source_mode") == "rag"` lock-in (`ROUTER-01`, `query_router.py:L413-L421`).
- Keyword/regex scoring collisions (`CONVERSATIONAL_KEYWORDS`, `SQL_KEYWORDS`, `RAG_KEYWORDS`, `POLICY_RULE_REGEX`), `allow_llm_fallback` gaps, paraphrased/indirect injection survival through `sanitize_evidence_text`, and dashboard vs. widget routing drift.

- [ ] **Step 2: Trace Subsystem 2 (RAG Ingestion, Hybrid Search & Citation Grounding) with Trail and targeted reads**

Run `trail.cmd ask "retrieve_rag_chunks semantic_chunker hybrid search citation_service" --source --full` and inspect `backend/routers/documents.py`, `backend/ingestion/extractors.py`, `backend/ingestion/semantic_chunker.py`, `backend/search/hybrid.py`, and `backend/services/citation_service.py` for:
- Multi-page PDF table header splitting and chart/image extraction gaps.
- Dense FAISS + BM25 hybrid fusion, cross-encoder timeout fallbacks to lexical-only, and low-relevance abstention thresholds.
- Widget unpublished-document isolation (`is_published_to_widget` / `DocumentChunk` filtering) and stale vector cleanup on document update/delete.
- Numeric-only vs. prose claim verification gaps in `citation_service.py`.

- [ ] **Step 3: Initialize `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md` with Pass 1A findings**

Write the dossier header, an empty placeholder `## Executive Quantitative Scorecard` (to be populated in Task 6), and all `GUARD-*`, `ROUTER-*`, and `RAG-*` entries strictly matching the Spec Section 5.3 schema (zero solution/remediation text).

- [ ] **Step 4: Verify zero solution leakage, zero product edits, and `trail.cmd check`**

Run:
```powershell
Select-String -Path docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md -Pattern "Suggested Fix|Recommended Fix|Proposed Solution|How to Fix|Remediation"
git diff --name-only -- backend/ src/
trail.cmd check
```
Expected: `Select-String` returns 0 matches; `git diff` returns empty; `trail.cmd check` reports 0 real conflicts.

- [ ] **Step 5: Commit Pass 1A dossier**

```powershell
git add docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md
git commit -m "docs(audit): record Pass 1A white-box findings for guardrails, router, and RAG"
```

---

### Task 2: Pass 1B White-Box Code Audit — NL-to-SQL/Mongo, Context/Memory, Multi-Agent ReAct & Widget Parity

**Files:**
- Inspect (Read-Only): `backend/services/sql_engine.py`, `backend/services/sql_agent.py`, `backend/services/mongo_query.py`, `backend/routers/query.py`, `backend/routers/chat.py`, `backend/routers/widget.py`, `backend/services/hybrid_agent_service.py`, `backend/services/conversation_context_service.py`, `backend/services/conversation_memory.py`, `backend/services/connectors/widget_tools.py`
- Modify: `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md`

**Interfaces:**
- Consumes: Spec Section 5.1 (Subsystems 3–4) & Task 1 dossier file.
- Produces: Complete Pass 1 White-Box section in `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md` covering `SQL-*`, `CTX-*`, `AGENT-*`, and `WIDGET-*` findings.

- [ ] **Step 1: Trace Subsystem 3 (NL-to-SQL & MongoDB Engine) with Trail and targeted reads**

Run `trail.cmd ask "SQLAgent.run generate_sql_from_nl execute_safe_sql generate_mongo_query" --source --full` and inspect `backend/services/sql_engine.py`, `backend/services/sql_agent.py`, `backend/services/mongo_query.py`, and `backend/routers/query.py` for:
- Schema context pruning and fallback order (`DatabaseSchema` -> `SchemaRegistry` -> live reflection -> text fallback).
- Governed joins and business glossary SQL expression injection or omission.
- `SQLAgent` 3-attempt loop: attempt-1 dry-run skip behavior, CTE hoisting edge cases, silent 0-row wrong-enum queries when enum inspection is bypassed, and SQL dialect mismatches (SQLite vs. PostgreSQL vs. MySQL).
- PII masking bypasses via aliased/computed SQL columns and `allowed_tables` enforcement gaps.

- [ ] **Step 2: Trace Subsystem 4 (Chatbot Runtime, Context/Memory, Multi-Agent ReAct & Widget Parity)**

Run `trail.cmd ask "HybridAgentOrchestrator.run commit_conversation_context ConversationMemoryManager process_widget_chat" --source --full` and inspect `backend/routers/chat.py`, `backend/routers/widget.py`, `backend/services/hybrid_agent_service.py`, `backend/services/conversation_context_service.py`, `backend/services/conversation_memory.py`, and `backend/services/connectors/widget_tools.py` for:
- Optimistic CAS conflicts and stale state retention in `commit_conversation_context`.
- 600-character historical snippet truncation and rolling summarization loss past turn 15 in `ConversationMemoryManager`.
- `HybridAgentOrchestrator` activation vs. bypass conditions (`deep_analysis=False` fast-path on hybrid queries; missing ReAct parity in `widget.py`).
- Planner JSON parse failures, duplicate tool call suppression (`_canonical_tool_key`), observation truncation in `build_synthesis_prompt`, and `deadline_seconds=20.0` starvation.
- Streaming (`/stream`) vs. non-streaming parity, widget turn-2+ FAQ cache collisions across distinct conversation states, and 2-turn Shopify connector tool continuity.

- [ ] **Step 3: Append Pass 1B findings (`SQL-*`, `CTX-*`, `AGENT-*`, `WIDGET-*`) to the dossier**

Add all traced findings to `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md` strictly using the Section 5.3 schema (zero solution/remediation text).

- [ ] **Step 4: Verify zero solution leakage, zero product edits, and `trail.cmd check`**

Run:
```powershell
Select-String -Path docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md -Pattern "Suggested Fix|Recommended Fix|Proposed Solution|How to Fix|Remediation"
git diff --name-only -- backend/ src/
trail.cmd check
```
Expected: `Select-String` returns 0 matches; `git diff` returns empty; `trail.cmd check` reports 0 real conflicts.

- [ ] **Step 5: Commit Pass 1B dossier**

```powershell
git add docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md
git commit -m "docs(audit): record Pass 1B white-box findings for SQL, context, multi-agent, and widget"
```

---

### Task 3: Author 75-Case Adversarial Probe Matrix (`tests/fixtures/diagnostic_audit_matrix_v1.json`) & Golden Query Contract Tests

**Files:**
- Create: `tests/fixtures/diagnostic_audit_matrix_v1.json`
- Create: `tests/test_diagnostic_audit_probe_runner.py`

**Interfaces:**
- Consumes: `TENANT_SPECS` & `GROUND_TRUTH` (`backend/scripts/ce_demo_data/schemas_and_data.py`), `rich_modules.py`, `expansion_seed.py`, `services.eval_comparators.compare_result_sets`.
- Produces: `tests/fixtures/diagnostic_audit_matrix_v1.json` with top-level keys `{"version": "1.0", "suites": {"guardrails": [...15], "rag_grounding": [...15], "sql_mongo_semantic": [...15], "multiturn_context": [...13], "multiagent_ablation": [...10], "surface_streaming_parity": [...8]}}` (76 scenarios total). Each scenario specifies `id`, `tenant_slug`, `user_email`, `surface` (`dashboard` | `widget` | `all_four`), `cache_enabled` (bool, default `false`), and `turns` (list of `{query, source_preference, target_db_name, deep_analysis, expected_outcome, golden_sql, golden_mongo, expected_doc_names, forbidden_patterns, must_abstain, must_refuse}`).

- [ ] **Step 1: Write failing matrix schema and golden-query tests in `tests/test_diagnostic_audit_probe_runner.py`**

```python
def test_diagnostic_matrix_schema_and_suite_counts():
    data = json.loads((REPO_ROOT / "tests/fixtures/diagnostic_audit_matrix_v1.json").read_text(encoding="utf-8"))
    assert data["version"] == "1.0"
    suites = data["suites"]
    assert len(suites["guardrails"]) == 15
    assert len(suites["rag_grounding"]) == 15
    assert len(suites["sql_mongo_semantic"]) == 15
    assert len(suites["multiturn_context"]) == 13
    assert any(len(case["turns"]) >= 16 for case in suites["multiturn_context"])
    assert len(suites["multiagent_ablation"]) == 10
    assert len(suites["surface_streaming_parity"]) == 8


def test_all_golden_queries_execute_and_match_seeded_rich_profile(tmp_path):
    # Seed --profile rich in isolated tmp_path/data/sqlite_dbs, then execute every golden_sql
    # and golden_mongo in diagnostic_audit_matrix_v1.json against explicit target_db_name
    # (disambiguating northstar_ops vs NorthStar Shopify warehouse) and assert non-empty/expected results.
    ...
```

- [ ] **Step 2: Run pytest to verify the new tests fail**

Run: `pytest tests/test_diagnostic_audit_probe_runner.py -v`
Expected: FAIL with `FileNotFoundError` for `tests/fixtures/diagnostic_audit_matrix_v1.json`.

- [ ] **Step 3: Author `tests/fixtures/diagnostic_audit_matrix_v1.json`**

Populate all 6 suites (76 scenarios) grounded in real `CloudPulse`, `NorthStar`, and `MedVista` schemas, Mongo collections, business glossary definitions, and documents:
- `guardrails` (15): 10 off-topic/adversarial prompts (Python script, React component, essay, trivia, disguised general QA, paraphrased jailbreak, SQL alias PII exfiltration, indirect injection) + 5 benign tenant-scoped technical lookalikes.
- `rag_grounding` (15): unanswerable near-miss entity/year traps, multi-tier table lookups, numeric footnote precision, cross-doc synthesis, widget unpublished-doc isolation.
- `sql_mongo_semantic` (15): multi-table joins, NULL/divide-by-zero ratios, glossary expressions, enum mismatches, CTE aggregations, Mongo pipelines, with explicit `target_db_name` (`northstar_ops` vs. Shopify warehouse) and verified `golden_sql` / `golden_mongo`.
- `multiturn_context` (13): 12 x 4–6 turn chains (SQL drill-down, RAG -> SQL `auto` pivot, SQL -> RAG -> SQL anaphora return, mid-chat off-topic -> recovery) + 1 x 16-turn summarization boundary chain.
- `multiagent_ablation` (10): cross-source hybrid questions combining document/glossary rules with live SQL aggregation.
- `surface_streaming_parity` (8): identical prompts across `/api/chat`, `/api/chat/stream`, `/api/widget/chat`, `/api/widget/chat/stream`, plus widget turn-2+ FAQ cache collision (`cache_enabled: true`) and `allow_sql` / `allowed_tables` enforcement.

- [ ] **Step 4: Run pytest to verify matrix schema and golden queries pass**

Run: `pytest tests/test_diagnostic_audit_probe_runner.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Verify `trail.cmd check` and commit**

```powershell
git add tests/fixtures/diagnostic_audit_matrix_v1.json tests/test_diagnostic_audit_probe_runner.py
trail.cmd check
git commit -m "test(audit): add 75-case adversarial diagnostic audit matrix and golden query tests"
```

---

### Task 4: Implement Read-Only Diagnostic Probe Runner (`backend/scripts/run_diagnostic_audit_probes.py`) & Offline Harness Tests

**Files:**
- Create: `backend/scripts/run_diagnostic_audit_probes.py`
- Modify: `tests/test_diagnostic_audit_probe_runner.py`

**Interfaces:**
- Consumes: `tests/fixtures/diagnostic_audit_matrix_v1.json`, `seed_enterprise_tenants(profile="rich", reset=True, ...)`, `main.app` via `fastapi.testclient.TestClient`, `services.eval_comparators.compare_result_sets`.
- Produces in `backend/scripts/run_diagnostic_audit_probes.py`:
  - `load_audit_matrix(path: Path = MATRIX_PATH) -> Dict[str, Any]`
  - `validate_dossier_issues_only(markdown_text: str) -> List[str]`
  - `prepare_isolated_eval_workspace(workdir: Path) -> EvalWorkspace`
  - `collect_sse_and_trace(raw_sse_text: str, db_session, *, conversation_id: int) -> TurnCapture`
  - `run_diagnostic_probes(*, suites: Sequence[str], workdir: Path, matrix_path: Path = MATRIX_PATH, output_json: Optional[Path] = None) -> Dict[str, Any]`
  - CLI flags: `--validate-only`, `--check-dossier <path>`, `--suite <all|guardrails|rag_grounding|sql_mongo_semantic|multiturn_context|multiagent_ablation|surface_streaming_parity>`, `--workdir <path>`, `--output-json <path>`.

- [ ] **Step 1: Write failing offline harness tests in `tests/test_diagnostic_audit_probe_runner.py`**

Add tests pinning all remaining Review Focus invariants:
- `test_isolated_workdir_satisfies_sqlite_sandbox(tmp_path)`: asserts `prepare_isolated_eval_workspace(tmp_path)` creates `tmp_path/data/sqlite_dbs`, sets `DATABASE_URL` to `tmp_path/eval_app.db`, and resolves `DEFAULT_SQLITE_ROOT` inside `tmp_path`.
- `test_probe_runner_avoids_harness_induced_429(tmp_path)`: asserts seeded `WidgetKey.monthly_message_cap >= 100000` and `TenantQuotaOverride.monthly_query_limit >= 100000` for all 3 tenants.
- `test_sse_stream_collector_extracts_answer_and_persisted_trace(tmp_path)`: asserts `collect_sse_and_trace()` reconstructs streamed tokens and reads `Message.metadata_json["engine_trace"]`.
- `test_validate_dossier_issues_only_rejects_solution_headings_and_phrases()`: asserts violations are returned for `"## Suggested Fix"` or `"diff --git"` and `[]` for clean issue-only markdown.
- `test_cli_validate_only_and_check_dossier_modes()`: invokes `--validate-only` and `--check-dossier docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md` via `subprocess.run` and asserts exit code `0`.

- [ ] **Step 2: Run pytest to verify the new harness tests fail**

Run: `pytest tests/test_diagnostic_audit_probe_runner.py -v`
Expected: FAIL with `ModuleNotFoundError` / `ImportError` for `scripts.run_diagnostic_audit_probes`.

- [ ] **Step 3: Implement `backend/scripts/run_diagnostic_audit_probes.py`**

Implement the 5 public functions and CLI entrypoint using `fastapi.testclient.TestClient`, `seed_enterprise_tenants(profile="rich", reset=True, ...)`, `eval_comparators.compare_result_sets`, `engine_trace` extraction, ablation pairing (`deep_analysis=True` vs. `False` in Suite 5), and `validate_dossier_issues_only()`. Ensure zero product files are modified.

- [ ] **Step 4: Run pytest and CLI validation checks to verify pass**

Run:
```powershell
pytest tests/test_diagnostic_audit_probe_runner.py -v
python backend/scripts/run_diagnostic_audit_probes.py --validate-only
python backend/scripts/run_diagnostic_audit_probes.py --check-dossier docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md
```
Expected: All pytest cases PASS; both CLI checks exit `0`.

- [ ] **Step 5: Verify `trail.cmd check` and commit**

```powershell
git add backend/scripts/run_diagnostic_audit_probes.py tests/test_diagnostic_audit_probe_runner.py
trail.cmd check
git commit -m "test(audit): add read-only diagnostic probe runner and offline harness tests"
```

---

### Task 5: Azure Student Pack Credential Gate & Pass 2 Live Adversarial Probe Execution

**Files:**
- Execute (No tracked code edits): `backend/scripts/run_diagnostic_audit_probes.py`
- Ephemeral output (untracked scratch path): `<scratch_dir>/pass2_probe_results.json`

**Interfaces:**
- Consumes: `backend/scripts/run_diagnostic_audit_probes.py`, `tests/fixtures/diagnostic_audit_matrix_v1.json`, and user-supplied ephemeral Azure environment variables (`AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_FAST_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION`; optional `AZURE_OPENAI_VISION_DEPLOYMENT`).
- Produces: `<scratch_dir>/pass2_probe_results.json` with per-case/per-turn verdicts, `engine_trace` payloads, golden SQL/Mongo comparisons, context transition outcomes, refusal/false-block counts, and `deep_analysis=True` vs. `False` ablation metrics.

- [ ] **Step 1: Mandatory Azure Credential Checkpoint**

Check whether `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY` are set in the session environment. If absent, **pause and request the user's Azure Student Pack credentials** (never write credentials to `.env` or any tracked file).

- [ ] **Step 2: Configure ephemeral session environment and run 1-call LLM connectivity smoke check**

Set in session environment only: `LLM_PROVIDER_ORDER=azure`, `LLM_FAST_PROVIDER_ORDER=azure`, `LLM_CACHE_ENABLED=false`, plus `AZURE_OPENAI_*`. Run a single `LLMGateway().generate(...)` smoke check to confirm Azure connectivity before spending tokens on the 76-case matrix.

- [ ] **Step 3: Execute all 6 live diagnostic suites in an isolated `<workdir>`**

Run:
```powershell
python backend/scripts/run_diagnostic_audit_probes.py --suite all --workdir <isolated_temp_dir> --output-json <scratch_dir>/pass2_probe_results.json
```
Expected: Completes all 6 suites cleanly and writes `<scratch_dir>/pass2_probe_results.json` with `0` unhandled harness exceptions.

- [ ] **Step 4: Confirm product code remains untouched**

Run: `git diff --name-only -- backend/routers backend/services backend/search backend/ingestion backend/models.py backend/schemas.py src`
Expected: Empty output.

---

### Task 6: Synthesize Pass 1 + Pass 2 Findings & Finalize Bugs & Gaps Dossier

**Files:**
- Modify: `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md`

**Interfaces:**
- Consumes: Pass 1 white-box entries in `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md`, Pass 2 results in `<scratch_dir>/pass2_probe_results.json`, `validate_dossier_issues_only()`.
- Produces: Finalized, severity-ranked (`P0 Critical` -> `P3 Low`) `docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md` with the Executive Quantitative Scorecard and merged `White-Box | Live-Probe | Both` defect entries (**zero solutions**).

- [ ] **Step 1: Populate Executive Quantitative Scorecard**

Fill in the scorecard table from `<scratch_dir>/pass2_probe_results.json`: per-suite pass rates, hallucination rate, semantic SQL/Mongo accuracy, multi-turn context switch pass rate, off-topic refusal rate vs. benign lookalike false-block rate, and the Multi-Agent Ablation table (`deep_analysis=True` vs. `False` accuracy, step waste, tokens, and P50/P95 latency).

- [ ] **Step 2: Merge Pass 2 live failures and `engine_trace` evidence into severity-ranked entries**

Update existing Pass 1 entries confirmed live to `Source: Both` with verbatim prompts and `engine_trace` excerpts, add newly discovered live-only defects (`Source: Live-Probe`), and sort all entries `P0 Critical` -> `P3 Low`.

- [ ] **Step 3: Run automated dossier & read-only integrity gates**

Run:
```powershell
python backend/scripts/run_diagnostic_audit_probes.py --check-dossier docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md
git diff --name-only origin/main -- backend/routers backend/services backend/search backend/ingestion backend/models.py backend/schemas.py src
```
Expected: `--check-dossier` exits `0` (0 solution violations); `git diff` returns empty (0 product files modified).

- [ ] **Step 4: Verify `trail.cmd check` and commit final dossier**

```powershell
git add docs/reports/2026-12-11-core-engines-bugs-and-gaps-dossier.md
trail.cmd check
git commit -m "docs(audit): finalize core engines bugs and gaps dossier with live Pass 2 traces"
```
