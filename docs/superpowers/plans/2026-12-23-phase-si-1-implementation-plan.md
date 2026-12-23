# Phase SI-1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship Phase `SI-1` (`SI-R1`): OAuth 2.1 MCP Server & SSRF-safe MCP Client, BYOK Model-Swap & Glossary Regression Matrix, and ONNX INT8 + `bm25s` + Parent-Child RAG retrieval modernization across all 19 tracked tasks in `todo.md`.

**Architecture:** One guarded additive Alembic migration (`033_mcp_oauth_and_byok_eval_matrix` from head `032_billing_sandbox_and_walkthrough`) followed by three vertical-slice milestones in exact `todo.md` order (`SI-1.1` → `SI-1.2` → `SI-1.3`), each backed by deterministic `$0` offline tests and env-var rollback flags.

**Tech Stack:** FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, React/TypeScript/Vitest/Vite, `fastembed`, `onnxruntime` (`1.27.0`), `bm25s`, `faiss-cpu`, `cryptography` (Fernet).

**Spec:** [`docs/superpowers/specs/2026-12-23-phase-si-1-design.md`](../specs/2026-12-23-phase-si-1-design.md)

## Global Constraints

- Single linear Alembic head: `033_mcp_oauth_and_byok_eval_matrix` (`down_revision = "032_billing_sandbox_and_walkthrough"`), with every create/alter/drop guarded by `sa.inspect(bind)` and `disable_existing_loggers=False` preserved in `backend/migrations/env.py`.
- Zero write SQL (`INSERT`/`UPDATE`/`DELETE`/`DDL`) exposed through MCP tools; internal BI remains 100% read-only.
- Zero plaintext `mcp_live_...` tokens stored in the database; persist SHA-256 hex digest + short prefix only.
- Preserve `HP2-4.1-B` sidebar (`Focused (Core 8)` / `All (22)`); attach MCP UI to `AICredentialsPage.tsx` and Matrix UI to `FeedbackWorkspacePage.tsx` with zero new top-level sidebar items.
- Zero `pickle.load` / `pickle.dump` in the active `bm25s` code path; zero `torch`, `fitz` (`PyMuPDF`), `pdfplumber`, or `sklearn` loaded in steady-state `api` `sys.modules`.
- Zero live HuggingFace model downloads or live LLM calls in `$0` offline CI tests.
- On Windows PowerShell 5.1, invoke `trail.cmd` (not `trail`) and `npm.cmd` (not `npm`).

## Review Focus

1. **PKCE S256 verifier mismatch or replay of an already-exchanged authorization code** → must return `401` and never mint a second token (pinned in Task 2).
2. **MCP `tools/call` with a suspended tenant or exhausted monthly quota** → must fail closed (`403`/`429`) before executing SQL/RAG and record an `AuditLog` denial (pinned in Task 3).
3. **External MCP server returning an oversized (`> 256 KB`) or slow (`> 10s`) response, or redirecting to `169.254.169.254`** → must abort cleanly without leaking bytes or stalling `HybridAgentOrchestrator` (pinned in Task 4).
4. **BYOK matrix run where one candidate fails mid-run (bad key / provider error)** → must record that candidate as failed with error detail while completing and scoring the remaining candidates cleanly (pinned in Task 6).
5. **Legacy `bm25.pkl` generation loaded when `LEXICAL_INDEX_BACKEND=bm25s`, and single parent chunk exceeding the synthesis token cap** → legacy load must trigger a clean rebuild fallback with zero `pickle.load` in the active `bm25s` path, and `expand_parent_context()` must enforce the token cap (pinned in Tasks 9–10).

---

### Task 1 (`SI-1.1-A-T01`): Guarded migration `033_mcp_oauth_and_byok_eval_matrix`, ORM models & schemas

**Files:**
- Create: `backend/migrations/versions/033_mcp_oauth_and_byok_eval_matrix.py`
- Modify: `backend/models.py` (near `TenantSettings` `L42-L58` and `EvaluationRun` `L1158-L1172`; add new models)
- Modify: `backend/schemas.py`
- Test: `tests/test_si1_migration_033.py`

**Interfaces:**
- Consumes: Alembic head `032_billing_sandbox_and_walkthrough`, `models.TenantSettings`, `models.EvaluationRun`, `models.Tenant`, `models.User`, `models.EvaluationDataset`, `models.PromptVersion`.
- Produces:
  - ORM models: `models.McpAccessToken`, `models.McpExternalServer`, `models.EvaluationMatrixRun`.
  - Columns on `models.TenantSettings`: `embedding_provider_override: Optional[str]`, `embedding_model_override: Optional[str]`, `embedding_dimensions: Optional[int]`.
  - Pydantic schemas: `McpTokenCreate`, `McpTokenResponse`, `McpTokenIssuedResponse`, `McpExternalServerCreate`, `McpExternalServerResponse`, `EvaluationMatrixCandidate`, `EvaluationMatrixRunCreate`, `EvaluationMatrixRunResponse`, `PreflightCheckRequest`, `PreflightCheckResponse`.

- [ ] **Step 1: Write the failing test in `tests/test_si1_migration_033.py`**
  - Verify `upgrade()` creates `mcp_access_tokens`, `mcp_external_servers`, `evaluation_matrix_runs`, and adds `embedding_provider_override`, `embedding_model_override`, `embedding_dimensions` to `tenant_settings`.
  - Verify `upgrade()` is idempotent when re-run on an already-upgraded SQLite DB.
  - Verify `downgrade()` removes the 3 tables and 3 nullable columns cleanly without breaking existing rows.
  - Verify `python -m alembic heads` reports a single head: `033_mcp_oauth_and_byok_eval_matrix`.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si1_migration_033.py -q`
  - Expected: FAIL (`033_mcp_oauth_and_byok_eval_matrix` / models missing).
- [ ] **Step 3: Implement migration `033`, ORM models, and Pydantic schemas**
  - Mirror the guarded `sa.inspect(bind)` helper pattern from `backend/migrations/versions/032_billing_sandbox_and_walkthrough.py`.
  - Columns on `mcp_access_tokens`: `id`, `tenant_id` (FK `tenants.id` CASCADE), `user_id` (FK `users.id` CASCADE), `name`, `token_prefix`, `token_hash` (unique indexed SHA-256 hex), `scopes_json`, `code_challenge`, `code_challenge_method`, `code_used_at` (for single-use PKCE auth code replay protection), `last_used_at`, `expires_at`, `revoked_at`, `created_at`.
  - Columns on `mcp_external_servers`: `id`, `tenant_id` (FK CASCADE), `name`, `endpoint_url`, `auth_header_encrypted`, `enabled` (default `True`), `allowed_tools_json`, `timeout_seconds` (default `10`), `last_health_check_at`, `created_by_user_id` (FK SET NULL), `created_at`, `updated_at`.
  - Columns on `evaluation_matrix_runs`: `id`, `tenant_id` (FK CASCADE), `dataset_id` (FK CASCADE), `prompt_version_id` (FK CASCADE), `name`, `status`, `baseline_run_id` (nullable FK `evaluation_runs.id` SET NULL), `candidates_json`, `created_by_user_id` (FK SET NULL), `created_at`, `completed_at`.
- [ ] **Step 4: Run verification**
  - Run: `python -m alembic heads; python -m pytest tests/test_si1_migration_033.py -q`
  - Expected: Single head `033_mcp_oauth_and_byok_eval_matrix` and all tests PASS.
- [ ] **Step 5: Commit**
  - `git add backend/migrations/versions/033_mcp_oauth_and_byok_eval_matrix.py backend/models.py backend/schemas.py tests/test_si1_migration_033.py`
  - `git commit -m "feat(si-1): add guarded migration 033 for MCP OAuth, eval matrix, and embedding overrides"`

---

### Task 2 (`SI-1.1-A-T02`): OAuth 2.1 PKCE & scoped `mcp_live_...` token lifecycle

**Files:**
- Create: `backend/services/mcp_service.py`
- Test: `tests/test_si1_mcp_server.py`

**Interfaces:**
- Consumes: `models.McpAccessToken`, `models.User`, `models.Tenant`.
- Produces:
  - `MCP_SCOPES: tuple[str, ...] = ("mcp:sql:read", "mcp:rag:read", "mcp:glossary:read", "mcp:insights:read")`
  - `issue_mcp_token(db, *, tenant_id, user_id, name, scopes, expires_in_days=30, code_challenge=None, code_challenge_method=None) -> tuple[models.McpAccessToken, str]`
  - `exchange_pkce_code(db, *, token_id, code_verifier) -> tuple[models.McpAccessToken, str]`
  - `authenticate_mcp_token(db, raw_token: str, required_scope: Optional[str] = None) -> models.McpAccessToken`
  - `rotate_mcp_token(db, *, tenant_id, token_id) -> tuple[models.McpAccessToken, str]`
  - `revoke_mcp_token(db, *, tenant_id, token_id) -> models.McpAccessToken`

- [ ] **Step 1: Write failing token & PKCE tests in `tests/test_si1_mcp_server.py`**
  - Plaintext `mcp_live_...` is returned once on issue and never stored in `token_hash` or `token_prefix`.
  - Valid token passes `authenticate_mcp_token`; expired, revoked, unknown-scope, missing-scope (`403`), and cross-tenant (`403`) tokens fail closed.
  - Rotation revokes the old token immediately and mints a new working token.
  - **Review Focus #1:** PKCE `S256` verifier mismatch raises `401`; replaying an already-exchanged authorization code (`code_used_at` set) raises `401` and never mints a second token.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si1_mcp_server.py -q`
  - Expected: FAIL (`services.mcp_service` not found).
- [ ] **Step 3: Implement token lifecycle & PKCE helpers in `backend/services/mcp_service.py`**
  - Use `secrets.token_urlsafe(32)` prefixed with `mcp_live_`; hash with `hashlib.sha256` and compare via `hmac.compare_digest` for PKCE `S256` (`base64.urlsafe_b64encode(sha256(verifier)).rstrip(b"=")`).
  - Validate requested scopes against `MCP_SCOPES` and enforce single-use `code_used_at` on PKCE exchange.
- [ ] **Step 4: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si1_mcp_server.py -q`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add backend/services/mcp_service.py tests/test_si1_mcp_server.py`
  - `git commit -m "feat(si-1): add OAuth 2.1 PKCE and scoped mcp_live token lifecycle"`

---

### Task 3 (`SI-1.1-A-T03`, `SI-1.1-A-T04`): Streamable HTTP / JSON-RPC MCP Server, RBAC, PII masking, quota & audit

**Files:**
- Create: `backend/routers/mcp_server.py`
- Modify: `backend/services/mcp_service.py` (add `list_mcp_tools`, `execute_mcp_tool`)
- Modify: `backend/main.py` (mount `mcp_server.router` after `public_tools.router`)
- Test: `tests/test_si1_mcp_server.py`

**Interfaces:**
- Consumes: `mcp_service` token functions, `pii_service.mask_for_llm_egress`, `usage_ledger_service.reserve_monthly_quota`, `models.UserDatabaseAccess`, `models.AuditLog`, `models.Tenant`.
- Produces:
  - `GET /.well-known/oauth-protected-resource` (RFC 9728 metadata)
  - `POST /api/mcp` (JSON-RPC 2.0: `initialize`, `tools/list`, `tools/call`; gated by `MCP_SERVER_ENABLED`, returns `503` when `false`)
  - 4 governed tools: `query_governed_sql` (`mcp:sql:read`), `search_hybrid_rag` (`mcp:rag:read`), `list_business_glossary` (`mcp:glossary:read`), `get_kpi_insights` (`mcp:insights:read`)
  - Authenticated tenant-admin CRUD: `GET/POST /api/mcp/tokens`, `POST /api/mcp/tokens/{id}/rotate`, `DELETE /api/mcp/tokens/{id}`, `GET/POST/DELETE /api/mcp/servers`, `POST /api/mcp/servers/{id}/discover`

- [ ] **Step 1: Add failing JSON-RPC, governance & benchmark tests to `tests/test_si1_mcp_server.py`**
  - Verify `GET /.well-known/oauth-protected-resource` returns `/api/mcp` resource URL and all 4 `MCP_SCOPES`.
  - Verify `POST /api/mcp` `initialize` and `tools/list` return only tools covered by the caller's scopes.
  - Verify all 15 `SI-MCP-*` cases from `tests/fixtures/si_expansion_benchmark_v1.json` (allow/deny scopes, unauthorized DB denied, write SQL rejected).
  - Verify PII values (SSN/email/card) are masked via `pii_service.mask_for_llm_egress()` in tool output, and every call creates an `AuditLog` row.
  - Verify `MCP_SERVER_ENABLED=false` returns `503`.
  - **Review Focus #2:** Suspended tenant (`403`) or exhausted quota (`429`) fails closed before executing SQL/RAG and logs an `AuditLog` denial.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si1_mcp_server.py -q`
  - Expected: FAIL (`routers.mcp_server` missing).
- [ ] **Step 3: Implement `execute_mcp_tool` in `backend/services/mcp_service.py`, create `backend/routers/mcp_server.py`, and register in `backend/main.py`**
  - Keep `query_governed_sql` strictly read-only (`validate_read_only_sql`) and scoped to `UserDatabaseAccess`.
  - Reserve monthly quota via `reserve_monthly_quota()` inside `tools/call` before dispatch; catch `QuotaExceededError` → `429` + `AuditLog`.
  - Serialize tool results only after `pii_service.mask_for_llm_egress()`.
- [ ] **Step 4: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si1_mcp_server.py -q`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add backend/services/mcp_service.py backend/routers/mcp_server.py backend/main.py tests/test_si1_mcp_server.py`
  - `git commit -m "feat(si-1): add Streamable HTTP MCP server with RBAC, PII masking, quota, and audit"`

---

### Task 4 (`SI-1.1-B-T01`, `SI-1.1-B-T02`): SSRF-safe `McpClientService` & `HybridAgentOrchestrator` integration

**Files:**
- Create: `backend/services/mcp_client_service.py`
- Modify: `backend/services/hybrid_agent_service.py`
- Test: `tests/test_si1_mcp_client.py`

**Interfaces:**
- Consumes: `oidc_service.validate_fetch_url()`, `crypto` Fernet helper, `models.McpExternalServer`.
- Produces:
  - `MAX_MCP_RESPONSE_BYTES = 262_144` (`256 KB`), `MAX_MCP_TIMEOUT_SECONDS = 10`.
  - `McpClientService.discover_tools(server: models.McpExternalServer) -> list[dict]`
  - `McpClientService.invoke_tool(server: models.McpExternalServer, tool_name: str, arguments: dict) -> dict`
  - `HybridAgentOrchestrator` tenant-scoped external read-only MCP tool loader gated by `MCP_CLIENT_TOOLS_ENABLED`.

- [ ] **Step 1: Write failing tests in `tests/test_si1_mcp_client.py`**
  - Private/link-local URLs (`http://127.0.0.1:8000/mcp`, `http://169.254.169.254/latest/meta-data`, `http://10.0.0.5/mcp`) are rejected before any HTTP call.
  - Fernet-encrypted auth headers are decrypted only at request time and never logged/returned.
  - **Review Focus #3:** Responses `> 256 KB`, timeouts `> 10s`, and HTTP redirects targeting `169.254.169.254` abort cleanly with structured error dicts and do not stall `HybridAgentOrchestrator`.
  - With `MCP_CLIENT_TOOLS_ENABLED=true`, approved external tools execute inside `HybridAgentOrchestrator` with tenant isolation and trace logging; with `false`, zero external calls occur.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si1_mcp_client.py -q`
  - Expected: FAIL (`mcp_client_service` missing).
- [ ] **Step 3: Implement `backend/services/mcp_client_service.py` and wire into `backend/services/hybrid_agent_service.py`**
  - Disable automatic HTTP redirects (or re-validate every redirect `Location` via `oidc_service.validate_fetch_url()`).
  - Stream response chunks and abort once cumulative bytes exceed `MAX_MCP_RESPONSE_BYTES`.
  - Gate `HybridAgentOrchestrator` registration on `os.getenv("MCP_CLIENT_TOOLS_ENABLED", "true").lower() == "true"`.
- [ ] **Step 4: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si1_mcp_client.py -q`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add backend/services/mcp_client_service.py backend/services/hybrid_agent_service.py tests/test_si1_mcp_client.py`
  - `git commit -m "feat(si-1): add SSRF-safe McpClientService and HybridAgentOrchestrator hook"`

---

### Task 5 (`SI-1.1-B-T03`): MCP Interoperability tab inside `AICredentialsPage.tsx`

**Files:**
- Modify: `src/app/pages/dashboard/AICredentialsPage.tsx`
- Create: `src/app/pages/dashboard/__tests__/AICredentialsMcpTab.test.tsx`

**Interfaces:**
- Consumes: `/api/mcp/tokens`, `/api/mcp/tokens/{id}/rotate`, `/api/mcp/tokens/{id}`, `/api/mcp/servers`, `/api/mcp/servers/{id}/discover`.
- Produces: Self-serve **MCP Interoperability** tab inside `AICredentialsPage.tsx` (zero new top-level sidebar routes).

- [ ] **Step 1: Write failing Vitest test in `src/app/pages/dashboard/__tests__/AICredentialsMcpTab.test.tsx`**
  - Renders `AICredentialsPage`, switches to **MCP Interoperability** tab, creates a scoped `mcp_live_...` token (mocked `fetch`), verifies one-time reveal + Claude Desktop/Cursor JSON config snippet, revokes a token, and registers an external MCP server.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `npx.cmd vitest run src/app/pages/dashboard/__tests__/AICredentialsMcpTab.test.tsx`
  - Expected: FAIL (MCP tab missing).
- [ ] **Step 3: Add the MCP Interoperability tab to `src/app/pages/dashboard/AICredentialsPage.tsx`**
  - Keep existing AI Credentials tab unchanged as the default view; reuse existing button/card/toast conventions and Precision Data Instrument tokens.
- [ ] **Step 4: Run frontend checks**
  - Run: `npm.cmd run typecheck; npx.cmd vitest run src/app/pages/dashboard/__tests__/AICredentialsMcpTab.test.tsx; npm.cmd run build`
  - Expected: 0 TS errors, test PASS, clean build.
- [ ] **Step 5: Commit**
  - `git add src/app/pages/dashboard/AICredentialsPage.tsx src/app/pages/dashboard/__tests__/AICredentialsMcpTab.test.tsx`
  - `git commit -m "feat(si-1): add MCP Interoperability tab to AICredentialsPage"`

---

### Task 6 (`SI-1.2-A-T01`, `SI-1.2-A-T02`, `SI-1.2-A-T03`): BYOK Model-Swap Matrix runner & Glossary/Join regression preflight

**Files:**
- Modify: `backend/services/evaluation_service.py`
- Modify: `backend/routers/evaluations.py`
- Modify: `backend/routers/glossary.py`
- Test: `tests/test_si1_eval_matrix.py`

**Interfaces:**
- Consumes: `models.EvaluationMatrixRun`, `models.EvaluationDataset`, `models.EvaluationRun`, `models.LlmRequestUsage`, `services/llm_scope.py` (`set_llm_scope`), `benchmarks/pillars/pillar1_sql.py` comparator (`1e-4` float tolerance).
- Produces:
  - `POST /api/evaluations/matrix-runs` (2–4 candidates; returns `EvaluationMatrixRunResponse`), `GET /api/evaluations/matrix-runs`, `GET /api/evaluations/matrix-runs/{id}`.
  - `POST /api/evaluations/preflight-check` returning `{passed, regressed_case_ids, baseline_ex, candidate_ex}`.
  - Optional preflight hook query param / call helper in `backend/routers/glossary.py`.

- [ ] **Step 1: Write failing tests in `tests/test_si1_eval_matrix.py`**
  - Matrix run rejects `< 2` or `> 4` candidates (`422`).
  - Executing 2–3 candidates on a frozen dataset propagates `llm_scope` per candidate (`system` vs `own` BYOK), computes SQL `EX` at `1e-4` float tolerance, Citation Faithfulness, Abstention Accuracy, P95 latency, and reconciles USD cost delta `100%` against `LlmRequestUsage`.
  - **Review Focus #4:** When candidate #2 fails mid-run (bad key / provider error), candidate #2 is marked `failed` with error message while candidates #1 and #3 complete and are scored cleanly.
  - `POST /api/evaluations/preflight-check` flags a synthetic `GlossaryTerm` / `ApprovedJoin` regression with `passed=False` and exact `regressed_case_ids`.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si1_eval_matrix.py -q`
  - Expected: FAIL (endpoints/helpers missing).
- [ ] **Step 3: Implement matrix runner, scorecard reconciliation, and preflight check**
  - Add `run_evaluation_matrix()` and `run_glossary_preflight_check()` in `backend/services/evaluation_service.py`.
  - Wire routes in `backend/routers/evaluations.py` (using FastAPI `BackgroundTasks` with clean sync-friendly test path) and expose preflight warning hook in `backend/routers/glossary.py`.
- [ ] **Step 4: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si1_eval_matrix.py -q`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add backend/services/evaluation_service.py backend/routers/evaluations.py backend/routers/glossary.py tests/test_si1_eval_matrix.py`
  - `git commit -m "feat(si-1): add BYOK model-swap matrix runner and glossary regression preflight"`

---

### Task 7 (`SI-1.2-A-T04`): BYOK Model-Swap Matrix panel in `FeedbackWorkspacePage.tsx`

**Files:**
- Modify: `src/app/pages/dashboard/FeedbackWorkspacePage.tsx`
- Create: `src/app/pages/dashboard/__tests__/FeedbackMatrixPanel.test.tsx`

**Interfaces:**
- Consumes: `GET/POST /api/evaluations/matrix-runs`, `POST /api/evaluations/preflight-check`.
- Produces: **BYOK Model-Swap Matrix** tab/panel inside `FeedbackWorkspacePage.tsx` showing side-by-side SQL `EX`, Citation Faithfulness, Abstention, P95 latency, USD cost delta, and regression badges.

- [ ] **Step 1: Write failing Vitest test in `src/app/pages/dashboard/__tests__/FeedbackMatrixPanel.test.tsx`**
  - Renders `FeedbackWorkspacePage`, opens the Matrix panel, selects 2 candidates, triggers `POST /api/evaluations/matrix-runs`, and asserts side-by-side delta cells and regression badge rendering.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `npx.cmd vitest run src/app/pages/dashboard/__tests__/FeedbackMatrixPanel.test.tsx`
  - Expected: FAIL (panel missing).
- [ ] **Step 3: Implement the BYOK Model-Swap Matrix panel in `src/app/pages/dashboard/FeedbackWorkspacePage.tsx`**
- [ ] **Step 4: Run frontend checks**
  - Run: `npm.cmd run typecheck; npx.cmd vitest run src/app/pages/dashboard/__tests__/FeedbackMatrixPanel.test.tsx; npm.cmd run build`
  - Expected: 0 TS errors, test PASS, clean build.
- [ ] **Step 5: Commit**
  - `git add src/app/pages/dashboard/FeedbackWorkspacePage.tsx src/app/pages/dashboard/__tests__/FeedbackMatrixPanel.test.tsx`
  - `git commit -m "feat(si-1): add BYOK Model-Swap Matrix panel to FeedbackWorkspacePage"`

---

### Task 8 (`SI-1.3-A-T01`–`T04`): Pin `fastembed` + `bm25s`, ONNX INT8 `bge-small-en-v1.5`, asymmetric prefixes, `gemini-embedding-001` & Azure BYOK embeddings

**Files:**
- Modify: `backend/requirements.txt`
- Modify: `backend/services/embedding_provider.py`
- Modify: `backend/search/generation_manager.py`
- Modify: `backend/scripts/migrate_embeddings.py`
- Test: `tests/test_si1_onnx_embeddings_and_byok.py`

**Interfaces:**
- Consumes: `models.TenantSettings` (`embedding_provider_override`, `embedding_model_override`, `embedding_dimensions`), `models.TenantLLMProvider`.
- Produces:
  - `DEFAULT_LOCAL_MODEL = "BAAI/bge-small-en-v1.5"` (`384d`, `512` tokens) under `EMBEDDING_RUNTIME_BACKEND=onnx_int8` (fallback `torch` / `all-MiniLM-L6-v2` preserved).
  - `DEFAULT_GEMINI_MODEL = "gemini-embedding-001"` with `taskType: "RETRIEVAL_QUERY"` / `"RETRIEVAL_DOCUMENT"`.
  - `OnnxFastEmbedProvider` (supports `BAAI/bge-small-en-v1.5`, `Snowflake/snowflake-arctic-embed-s`, `intfloat/multilingual-e5-small`).
  - `AzureOpenAIEmbeddingProvider` (`text-embedding-3-small`, Matryoshka `dimensions=512`).
  - `resolve_tenant_embedding_provider(db, tenant_id: int) -> EmbeddingProvider`.
  - Explicit L2 unit normalization helper `_l2_normalize(vec)`.

- [ ] **Step 1: Install & pin `fastembed` and `bm25s` compatible with `onnxruntime 1.27.0`**
  - Run: `pip install fastembed bm25s` and record exact installed versions in `backend/requirements.txt`.
- [ ] **Step 2: Write failing tests in `tests/test_si1_onnx_embeddings_and_byok.py`**
  - `DEFAULT_LOCAL_MODEL == "BAAI/bge-small-en-v1.5"` and `DEFAULT_GEMINI_MODEL == "gemini-embedding-001"`.
  - Breadcrumb-prefixed markdown table (~420 tokens) is not truncated at 256 tokens under `OnnxFastEmbedProvider` (mocked backend).
  - Asymmetric query/document prefixes applied (BGE query instruction, E5 `query: ` / `passage: `) and output vectors have L2 norm ≈ `1.0` (`abs(norm - 1.0) < 1e-5`).
  - `GeminiEmbeddingProvider` payload uses `gemini-embedding-001` with `taskType` `"RETRIEVAL_QUERY"` vs `"RETRIEVAL_DOCUMENT"`.
  - `AzureOpenAIEmbeddingProvider` sends `dimensions=512`; `strict_privacy_mode` tenant resolves its own Azure BYOK key via `resolve_tenant_embedding_provider()` without touching global keys.
  - Zero-downtime `(tenant_id, model_name)` generation swap via `IndexGenerationManager` keeps legacy `all-MiniLM-L6-v2` reads intact.
- [ ] **Step 3: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si1_onnx_embeddings_and_byok.py -q`
  - Expected: FAIL.
- [ ] **Step 4: Implement changes in `embedding_provider.py`, `generation_manager.py`, and `migrate_embeddings.py`**
  - Lazy-import `fastembed` only inside `OnnxFastEmbedProvider._get_model()` so module import never loads `torch` or downloads weights.
- [ ] **Step 5: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si1_onnx_embeddings_and_byok.py -q`
  - Expected: PASS.
- [ ] **Step 6: Commit**
  - `git add backend/requirements.txt backend/services/embedding_provider.py backend/search/generation_manager.py backend/scripts/migrate_embeddings.py tests/test_si1_onnx_embeddings_and_byok.py`
  - `git commit -m "feat(si-1): add ONNX INT8 bge-small embeddings, gemini-embedding-001, and Azure BYOK routing"`

---

### Task 9 (`SI-1.3-B-T01`, `SI-1.3-B-T02`): Persistent ONNX INT8 Cross-Encoder pool & pickle-free `bm25s` mmap

**Files:**
- Modify: `backend/search/hybrid.py` (`L58-L116`)
- Modify: `backend/search/bm25_index.py`
- Modify: `backend/search/generation_manager.py`
- Test: `tests/test_si1_reranker_bm25s_parent_rag.py`

**Interfaces:**
- Consumes: `fastembed.rerank.cross_encoder.TextCrossEncoder` (lazy), `bm25s` (lazy), `LEXICAL_INDEX_BACKEND` (`bm25s` default, `legacy_bm25` rollback), `EMBEDDING_RUNTIME_BACKEND` (`onnx_int8` default, `torch` rollback).
- Produces:
  - Module-level persistent bounded `ThreadPoolExecutor(max_workers=2)` for `cross_encoder_rerank()` with explicit `max_length=512` truncation.
  - `BM25IndexManager` writing/loading memory-mapped `bm25s/` artifacts with zero `pickle.load` / `pickle.dump` calls in active `bm25s` path, plus automatic rebuild fallback for legacy `bm25.pkl` generations.

- [ ] **Step 1: Write failing tests in `tests/test_si1_reranker_bm25s_parent_rag.py`**
  - Verify `cross_encoder_rerank()` reuses a single persistent bounded pool across repeated calls (no per-query `ThreadPoolExecutor` creation), enforces `max_length=512`, and completes 20 candidates in `<= 120ms` P95 (with deterministic fake ONNX scorer).
  - Verify `BM25IndexManager.build_index()` / `save_index()` / `load_index()` under `LEXICAL_INDEX_BACKEND=bm25s` produces zero `bm25.pkl` files and executes zero `pickle.load`/`pickle.dump` calls.
  - **Review Focus #5a:** Loading a legacy directory containing only `bm25.pkl` (no `bm25s/` dir) when `LEXICAL_INDEX_BACKEND=bm25s` signals/triggers a clean rebuild fallback without invoking `pickle.load` inside the active `bm25s` loader.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si1_reranker_bm25s_parent_rag.py -q`
  - Expected: FAIL.
- [ ] **Step 3: Implement persistent reranker pool in `hybrid.py`, `bm25s` mmap in `bm25_index.py`, and update `generation_manager.py` completeness checks**
  - Accept either `bm25s/manifest.json` (or `bm25s/` artifacts) or legacy `bm25.pkl` inside `IndexGenerationManager._is_complete_generation_dir()` so legacy generations remain readable during transition.
- [ ] **Step 4: Run test to verify it passes**
  - Run: `python -m pytest tests/test_si1_reranker_bm25s_parent_rag.py -q`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add backend/search/hybrid.py backend/search/bm25_index.py backend/search/generation_manager.py tests/test_si1_reranker_bm25s_parent_rag.py`
  - `git commit -m "feat(si-1): add persistent ONNX INT8 reranker pool and pickle-free bm25s mmap"`

---

### Task 10 (`SI-1.3-B-T03`, `SI-1.3-B-T04`): Small-to-Big parent-child RAG, `api` memory isolation & `SI-0` probe transition

**Files:**
- Modify: `backend/search/hybrid.py` (add `expand_parent_context`)
- Modify: `backend/routers/chat.py` (call `expand_parent_context` in `retrieve_rag_chunks`)
- Modify: `backend/services/mcp_service.py` (call `expand_parent_context` in `search_hybrid_rag`)
- Modify: `tests/test_si0_baseline_probes.py` (transition `SI-I05`, `SI-I15`, `SI-I16` only)
- Test: `tests/test_si1_reranker_bm25s_parent_rag.py`

**Interfaces:**
- Consumes: `models.DocumentChunk` (`parent_chunk_id`, `hierarchy_level`), `RAG_PARENT_CONTEXT_EXPANSION` env flag (default `true`).
- Produces: `expand_parent_context(hits: list[dict], db: Session, max_tokens: int = 2400) -> list[dict]`.

- [ ] **Step 1: Add failing tests in `tests/test_si1_reranker_bm25s_parent_rag.py`**
  - Two `hierarchy_level == 1` child hits sharing one `parent_chunk_id` expand to the single `hierarchy_level == 0` parent section/table exactly once, preserving all clauses/rows and breadcrumbs (`SI-RAG-01`..`03`).
  - **Review Focus #5b:** When a single parent chunk exceeds `max_tokens`, `expand_parent_context()` truncates cleanly at the token budget without dropping the matched child context.
  - When `RAG_PARENT_CONTEXT_EXPANSION=false`, leaf child hits are returned untouched.
  - Subprocess import-hygiene check: importing `backend.main` does **not** load `torch`, `fitz`, `pdfplumber`, or `sklearn` into `sys.modules`.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_si1_reranker_bm25s_parent_rag.py -q`
  - Expected: FAIL.
- [ ] **Step 3: Implement `expand_parent_context()`, wire into `chat.py` and `mcp_service.py`, fix any eager heavy imports found, and update `SI-I05`, `SI-I15`, `SI-I16` in `tests/test_si0_baseline_probes.py`**
  - Leave `SI-I01`–`SI-I04` and `SI-I18` untouched in `tests/test_si0_baseline_probes.py`.
- [ ] **Step 4: Run tests to verify they pass**
  - Run: `python -m pytest tests/test_si1_reranker_bm25s_parent_rag.py tests/test_si0_baseline_probes.py -q`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add backend/search/hybrid.py backend/routers/chat.py backend/services/mcp_service.py tests/test_si1_reranker_bm25s_parent_rag.py tests/test_si0_baseline_probes.py`
  - `git commit -m "feat(si-1): add parent-child RAG expansion, enforce api import hygiene, and update closed SI-0 probes"`

---

### Task 11: Phase `SI-1` Final Verification, Archive in `todo.md` & `CHANGELOG.md`

**Files:**
- Modify: `todo.md` (archive all 19 completed `SI-1` task blocks with metadata)
- Modify: `CHANGELOG.md` (add Phase `SI-1` entry under `## [Unreleased]`)

- [ ] **Step 1: Run full `SI-1` + `SI-0` verification gates**
  - Run:
    - `python -m alembic heads`
    - `python -m pytest tests/test_si1_*.py tests/test_si0_*.py tests/test_fe3_shopify_connector.py -q`
    - `npm.cmd run typecheck`
    - `npx.cmd vitest run src/app/pages/dashboard/__tests__/AICredentialsMcpTab.test.tsx src/app/pages/dashboard/__tests__/FeedbackMatrixPanel.test.tsx`
    - `npm.cmd run build`
    - `trail.cmd check --base origin/main`
  - Expected: Single Alembic head `033`, all pytest & Vitest suites green, 0 TS/build errors, 0 real Trail conflicts.
- [ ] **Step 2: Archive all 19 `SI-1` tasks in `todo.md` and log summary in `CHANGELOG.md`**
- [ ] **Step 3: Commit final archive & changelog**
  - `git add todo.md CHANGELOG.md`
  - `git commit -m "docs(si-1): archive completed Phase SI-1 tasks (19/19) and update changelog"`
