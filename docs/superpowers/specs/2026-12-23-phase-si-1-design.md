# Phase SI-1 Design — OAuth MCP Server & Client (`§2.3`), BYOK Regression Suite (`§3.4`) & ONNX INT8 Retrieval Runtime Modernization

**Date:** 2026-12-23  
**Release / Phase:** `SI-R1` / Phase `SI-1` (`SI-1.1-A`, `SI-1.1-B`, `SI-1.2-A`, `SI-1.3-A`, `SI-1.3-B`)  
**Pathway reference:** [`docs/strategic_integrations_expansion_pathway.md`](../../strategic_integrations_expansion_pathway.md#phase-si-1)  
**Baseline:** `51ef655` (PR #131; Phase `SI-0` completed & verified; Alembic head `032_billing_sandbox_and_walkthrough`; next migration `033_mcp_oauth_and_byok_eval_matrix`)  
**Status:** Approved

---

## Intent & Why

Phase `SI-1` completes the shared **`SI-R1`** foundation across all three vertical wedges (`CloudPulse` B2B SaaS, `NorthStar` Commerce, and `MedVista` Clinical Group) by closing `SI-I05`, `SI-I06`, `SI-I07`, `SI-I15`, `SI-I16`, `SI-I17`, and `SI-I18`:

1. **Interoperability (`SI-1.1`):** Expose DataSpeakAI's governed SQL, Hybrid RAG, glossary, and KPI insights to Claude, ChatGPT, and Cursor via an OAuth 2.1 / scoped-token MCP Server while letting `HybridAgentOrchestrator` invoke tenant-approved, SSRF-guarded external MCP tools.
2. **Confidence to swap models & glossaries (`SI-1.2`):** Give enterprise admins a 1-click multi-BYOK model-swap regression matrix with exact SQL execution accuracy (`EX`), citation faithfulness, latency, and reconciled USD cost deltas, plus a glossary/join regression preflight check before publishing semantic edits.
3. **`4 GB`-safe retrieval modernization (`SI-1.3`):** Replace FP32 PyTorch `all-MiniLM-L6-v2` (`256`-token cap), per-query `ThreadPoolExecutor` reranking, and `pickle`-based `bm25.pkl` with ONNX INT8 `BAAI/bge-small-en-v1.5` (`512` tokens), a persistent bounded ONNX INT8 Cross-Encoder worker pool, memory-mapped pickle-free `bm25s`, Small-to-Big (`parent_chunk_id`) context assembly, and `api`/`worker` lazy-import isolation.

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Deliver all 19 tasks in `todo.md` Phase `SI-1` (`SI-1.1-A` 4, `SI-1.1-B` 3, `SI-1.2-A` 4, `SI-1.3-A` 4, `SI-1.3-B` 4).
  - Author a single linear, guarded additive Alembic migration `033_mcp_oauth_and_byok_eval_matrix`.
  - Keep existing `SI-0` contracts, `FE-3` Shopify connector, and `HP2-4.1-B` sidebar (`Focused (Core 8)` / `All (22)`) intact.
  - Transition the 3 closed baseline probes (`SI-I05`, `SI-I15`, `SI-I16`) in `tests/test_si0_baseline_probes.py` to assert the new `SI-1` invariants while keeping `SI-I01`–`SI-I04` and `SI-I18` intact for `SI-2`–`SI-5`.
- **Non-Goals:**
  - Cloud warehouse dialects, `WarehouseCostGuard`, or intra-tenant AST RLS/CLS compilation (Phase `SI-2`).
  - `GovernedActionEngine`, HITL queues, or CRM/ticketing connectors (Phase `SI-3`).
  - Slack, Microsoft Teams, or WhatsApp Business adapters (Phase `SI-4`).
  - Live Knowledge Sync, `faiss.IDSelectorBatch` ACL pre-filtering, or `SQ8` quantization (Phase `SI-5`).
  - Embeddable BI SDK, Helm/VPC charts, or Bedrock/vLLM adapters (Phase `SI-6`).
- **Anti-Goals:**
  - No write SQL (`INSERT`/`UPDATE`/`DELETE`/`DDL`) exposed through MCP tools.
  - No plaintext `mcp_live_...` tokens stored in the database (SHA-256 hash only).
  - No top-level sidebar bloat (attach MCP UI to `AICredentialsPage.tsx` and Matrix UI to `FeedbackWorkspacePage.tsx`).
  - No `pickle.load` / `pickle.dump` in the active `bm25s` code path.
  - No `torch`, `fitz` (`PyMuPDF`), `pdfplumber`, or `sklearn` loaded in steady-state `api` `sys.modules`.
  - No live HuggingFace model downloads or live LLM calls in `$0` offline CI tests.

## Approaches Considered

### Dependency Choice (Retrieval Runtime — `SI-1.3`)
- **Chosen — Option A (User selected):** Pin `fastembed` and `bm25s` in `backend/requirements.txt` (alongside existing `onnxruntime 1.27.0`), lazily imported behind feature flags with deterministic offline fakes for CI tests. Matches the pathway spec directly with mature quantization, tokenization, and mmap serialization.
- **Rejected — Option B:** Wrap `onnxruntime` directly and write a custom NumPy/SciPy mmap BM25 index. Fewer dependencies, but adds custom tokenization/quantization maintenance burden.

### Execution Strategy (Phase `SI-1` Sequencing)
- **Chosen — Approach 1 (User selected):** Single guarded migration `033` followed by vertical-slice milestone order (`SI-1.1` → `SI-1.2` → `SI-1.3`). Matches `todo.md` dependency order, keeps a single linear Alembic head, and lets `SI-1.3-B-T03` wire parent-child expansion directly into `mcp_service.py`.
- **Rejected — Approach 2 (Retrieval-first):** Front-loads the highest-risk dependency/artifact format changes (`fastembed`, `bm25s`, `generation_manager.py`) ahead of lower-risk MCP/Eval slices and diverges from `todo.md` sprint order.
- **Rejected — Approach 3 (3 separate specs/PRs):** Adds three separate design/plan/archive cycles and leaves `SI-1` partially open between merges.

---

## Detailed Design

### 1. Migration `033_mcp_oauth_and_byok_eval_matrix` (`SI-1.1-A-T01`)
- **Revision:** `033_mcp_oauth_and_byok_eval_matrix` (`down_revision = "032_billing_sandbox_and_walkthrough"`).
- **Guard pattern:** Check `sa.inspect(bind).get_table_names()` and `get_columns()` before every create/alter/drop (matching migration `032` and preserving `disable_existing_loggers=False` in `backend/migrations/env.py`).
- **New tables (`backend/models.py` + `backend/schemas.py`):**
  1. `mcp_access_tokens` (`McpAccessToken`): `id`, `tenant_id` (FK `tenants.id`, CASCADE), `user_id` (FK `users.id`, CASCADE), `name`, `token_prefix` (first 12 chars, e.g. `mcp_live_xxx`), `token_hash` (SHA-256 hex, unique indexed), `scopes_json` (JSON list), `code_challenge` (nullable `String(128)`), `code_challenge_method` (nullable `String(16)`), `last_used_at`, `expires_at`, `revoked_at`, `created_at`.
  2. `mcp_external_servers` (`McpExternalServer`): `id`, `tenant_id` (FK `tenants.id`, CASCADE), `name`, `endpoint_url`, `auth_header_encrypted` (nullable Fernet ciphertext), `enabled` (`Boolean`, default `True`), `allowed_tools_json` (JSON list), `timeout_seconds` (`Integer`, default `10`), `last_health_check_at`, `created_by_user_id` (nullable FK `users.id`, SET NULL), `created_at`, `updated_at`.
  3. `evaluation_matrix_runs` (`EvaluationMatrixRun`): `id`, `tenant_id` (FK `tenants.id`, CASCADE), `dataset_id` (FK `evaluation_datasets.id`, CASCADE), `prompt_version_id` (FK `prompt_versions.id`, CASCADE), `name`, `status` (`queued` / `running` / `completed` / `failed`), `baseline_run_id` (nullable FK `evaluation_runs.id`, SET NULL), `candidates_json` (list of `{provider, model, key_source, run_id, metrics, cost_usd, delta}`), `created_by_user_id` (nullable FK `users.id`, SET NULL), `created_at`, `completed_at`.
- **Additive nullable columns on `tenant_settings` (`TenantSettings`):**
  - `embedding_provider_override` (`String(64)`, nullable)
  - `embedding_model_override` (`String(128)`, nullable)
  - `embedding_dimensions` (`Integer`, nullable)

### 2. Milestone `SI-1.1` — OAuth MCP Server & SSRF-Safe MCP Client
- **`backend/services/mcp_service.py` (`SI-1.1-A-T02`, `T04`):**
  - Supported RBAC scopes: `mcp:sql:read`, `mcp:rag:read`, `mcp:glossary:read`, `mcp:insights:read`.
  - Token format: `mcp_live_<urlsafe_token_bytes(32)>`; store only SHA-256 hex digest + short prefix.
  - OAuth 2.1 PKCE support: store/verify `S256` `code_challenge` ↔ `code_verifier` during code exchange; support token issuance, introspection, rotation (atomically revokes prior token), and revocation.
  - Fail closed on expired (`401`), revoked (`401`), missing scope (`403`), or cross-tenant (`403`) tokens.
  - Tool dispatch enforces `UserDatabaseAccess`, `pii_service.mask_for_llm_egress()` before serialization, `UsageLedger` quota reservation, and `AuditLog` persistence.
- **`backend/routers/mcp_server.py` + `backend/main.py` (`SI-1.1-A-T03`, `T04`):**
  - `GET /.well-known/oauth-protected-resource`: RFC 9728 protected-resource metadata advertising `/api/mcp` and supported scopes.
  - `POST /api/mcp`: Streamable HTTP JSON-RPC 2.0 endpoint handling `initialize`, `tools/list`, and `tools/call` across the 4 governed tools: `query_governed_sql`, `search_hybrid_rag`, `list_business_glossary`, `get_kpi_insights`. Gated by `MCP_SERVER_ENABLED` (returns `503` when `false`).
  - Authenticated tenant-admin management endpoints: `GET/POST /api/mcp/tokens`, `POST /api/mcp/tokens/{id}/rotate`, `DELETE /api/mcp/tokens/{id}`, `GET/POST/DELETE /api/mcp/servers`, `POST /api/mcp/servers/{id}/discover`.
- **`backend/services/mcp_client_service.py` (`SI-1.1-B-T01`):**
  - Validates every target URL through `oidc_service.validate_fetch_url()` before opening any outbound connection (blocks `127.0.0.1`, `169.254.169.254`, RFC1918, non-`http`/`https`).
  - Enforces `timeout_seconds <= 10`, response body cap (`256 KB`), and Fernet decryption of `auth_header_encrypted` strictly at request time.
  - Exposes tool discovery and read-only invocation with structured errors.
- **`backend/services/hybrid_agent_service.py` (`SI-1.1-B-T02`):**
  - Dynamically registers tenant-approved external read-only MCP tools in `HybridAgentOrchestrator`, gated by `MCP_CLIENT_TOOLS_ENABLED` and `tenant_id`, recording invocation traces.
- **`src/app/pages/dashboard/AICredentialsPage.tsx` (`SI-1.1-B-T03`):**
  - Add an **MCP Interoperability** tab inside the existing page shell for issuing/rotating/revoking `mcp_live_...` tokens, copying ready-to-paste Claude Desktop / Cursor JSON config snippets, and registering/testing external MCP servers.

### 3. Milestone `SI-1.2` — BYOK Model-Swap & Glossary Regression Matrix
- **`backend/services/evaluation_service.py` & `backend/routers/evaluations.py` (`SI-1.2-A-T01`, `T02`):**
  - `POST /api/evaluations/matrix-runs` (plus `GET /api/evaluations/matrix-runs` and `GET /api/evaluations/matrix-runs/{id}`): validates 2–4 candidate `(provider, model, key_source)` tuples (`system` vs `tenant_llm_providers` BYOK), executes the frozen `EvaluationDataset` asynchronously (Celery/background task) propagating `services/llm_scope.py` (`set_llm_scope`), and stores grouped results in `EvaluationMatrixRun`.
  - Per-candidate scorecard: SQL Execution Accuracy (`EX`, `1e-4` float tolerance reusing `benchmarks/pillars/pillar1_sql.py` comparator), Citation Faithfulness, Abstention Accuracy, P95 latency, and USD cost delta reconciled `100%` against `LlmRequestUsage`.
- **`backend/routers/evaluations.py` & `backend/routers/glossary.py` (`SI-1.2-A-T03`):**
  - `POST /api/evaluations/preflight-check`: evaluates a proposed `GlossaryTerm` or `ApprovedJoin` edit against golden SQL cases and returns `{passed, regressed_case_ids, baseline_ex, candidate_ex}` before publish.
- **`src/app/pages/dashboard/FeedbackWorkspacePage.tsx` (`SI-1.2-A-T04`):**
  - Add a **BYOK Model-Swap Matrix** panel with 2–4 candidate selectors, async run status, side-by-side metric/cost delta table, and regression badges, covered by Vitest.

### 4. Milestone `SI-1.3` — ONNX INT8 Retrieval Runtime, Reranker Pool, `bm25s` & Parent-Child RAG
- **Dependencies (`backend/requirements.txt`):** Add pinned `fastembed` and `bm25s` (retaining `onnxruntime`).
- **Embeddings (`backend/services/embedding_provider.py`, `backend/search/generation_manager.py`, `backend/scripts/migrate_embeddings.py`) (`SI-1.3-A-T01`–`T04`):**
  - Default local provider under `EMBEDDING_RUNTIME_BACKEND=onnx_int8` becomes `BAAI/bge-small-en-v1.5` (`384d`, `512` tokens) via lazy `fastembed` import; also supports `Snowflake/snowflake-arctic-embed-s` and `intfloat/multilingual-e5-small`. Legacy `torch` / `all-MiniLM-L6-v2` path remains supported for reads and rollback.
  - Asymmetric query/document instruction prefixes (BGE query prefix; E5 `query: ` / `passage: `) + explicit L2 unit normalization across all providers.
  - Upgrade `GeminiEmbeddingProvider` default from deprecated `text-embedding-004` to `gemini-embedding-001` with explicit `taskType: "RETRIEVAL_QUERY"` vs `"RETRIEVAL_DOCUMENT"`.
  - Add `AzureOpenAIEmbeddingProvider` (`text-embedding-3-small`, Matryoshka `dimensions=512`) and per-tenant BYOK embedding lookup honoring `TenantSettings` overrides, `tenant_llm_providers`, and `strict_privacy_mode`.
  - Extend `backend/scripts/migrate_embeddings.py` for zero-downtime `(tenant_id, model_name)` generation swaps via `IndexGenerationManager`.
- **Reranker Pool & Parent-Child RAG (`backend/search/hybrid.py`, `backend/routers/chat.py`, `backend/services/mcp_service.py`) (`SI-1.3-B-T01`, `T03`):**
  - Replace per-query `ThreadPoolExecutor(max_workers=1)` with a module-level **persistent bounded worker pool** (`max_workers=2`) driving ONNX INT8 Cross-Encoder reranking (`mxbai-rerank-xsmall-v1` / quantized `ms-marco-MiniLM-L-6-v2`) with explicit `max_length=512` truncation (`<= 120ms` P95 for 20 candidates, zero orphaned threads).
  - Add `expand_parent_context()` gated by `RAG_PARENT_CONTEXT_EXPANSION=true`: retrieve/rerank `hierarchy_level == 1` child chunks, deduplicate by `parent_chunk_id`, and expand to `hierarchy_level == 0` parent sections/tables within a bounded synthesis token cap across `chat.py` and `mcp_service.py`.
- **Pickle-Free Lexical Index (`backend/search/bm25_index.py`, `backend/search/generation_manager.py`) (`SI-1.3-B-T02`):**
  - Replace `BM25Okapi` + `pickle.load`/`pickle.dump` (`bm25.pkl`) with `bm25s` memory-mapped (`mmap=True`) NumPy/SciPy artifacts in `bm25s/` subdir + `manifest.json`, gated by `LEXICAL_INDEX_BACKEND=bm25s`.
  - Provide automatic rebuild fallback when loading legacy `bm25.pkl` generations.
- **`api`/`worker` Memory Isolation (`SI-1.3-B-T04`):**
  - Ensure `fitz` (`PyMuPDF`), `pdfplumber`, `scikit-learn`, and `torch` are lazily imported only inside ingestion/training/fallback paths so steady-state `api` `sys.modules` contains zero of those modules.
- **Baseline Probe Transition (`tests/test_si0_baseline_probes.py`):**
  - Update `test_si0_probe_i05_no_mcp_server_routes`, `test_si0_probe_i15_bm25_uses_pickle_serialization`, and `test_si0_probe_i16_local_minilm_default_256_token_boundary` to verify the closed `SI-1` behavior. Leave `SI-I01`–`SI-I04` and `SI-I18` untouched.

---

## Feature Flags & `$0`-Downtime Rollback

| Env Variable | Default | Rollback Value | Effect |
|---|---|---|---|
| `MCP_SERVER_ENABLED` | `true` | `false` | Disables `/api/mcp` external ingress (`503`) |
| `MCP_CLIENT_TOOLS_ENABLED` | `true` | `false` | Disables outbound MCP client calls in `HybridAgentOrchestrator` |
| `EMBEDDING_RUNTIME_BACKEND` | `onnx_int8` | `torch` | Reverts local bi-encoder & reranker runtime to legacy PyTorch |
| `DEFAULT_LOCAL_EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | `all-MiniLM-L6-v2` | Rolls pointer back to legacy `all-MiniLM-L6-v2` index |
| `LEXICAL_INDEX_BACKEND` | `bm25s` | `legacy_bm25` | Falls back from `bm25s` mmap to legacy `BM25Okapi` loader |
| `RAG_PARENT_CONTEXT_EXPANSION` | `true` | `false` | Serves leaf child chunks directly without parent expansion |

## What's Left to the Builder

- Exact `fastembed` / `bm25s` pinned versions compatible with installed `onnxruntime 1.27.0`, `numpy`, and `scipy` in the current Python environment.
- Exact UI layout polish inside `AICredentialsPage.tsx` (new tab) and `FeedbackWorkspacePage.tsx` (new panel) matching existing Precision Data Instrument design tokens.
- Clean helper decomposition and test fake construction so all `SI-1` unit tests run offline in seconds with zero network or HuggingFace weight downloads.

## Verification Gates

- `python -m alembic heads` (single head: `033_mcp_oauth_and_byok_eval_matrix`)
- `python -m pytest tests/test_si1_mcp_server.py -q`
- `python -m pytest tests/test_si1_eval_matrix.py -q`
- `python -m pytest tests/test_si1_onnx_embeddings_and_byok.py -q`
- `python -m pytest tests/test_si1_reranker_bm25s_parent_rag.py -q`
- `python -m pytest tests/test_si0_baseline_probes.py tests/test_si0_connector_v2_contract.py tests/test_si0_seed_profile.py -q`
- `npm.cmd run typecheck`, targeted Vitest tests, and `npm.cmd run build`
- `trail.cmd check --base origin/main`
