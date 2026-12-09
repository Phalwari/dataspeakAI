# Production Migration & Zero-Cost Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship P0/P1 backend latency & streaming-cache fixes, first-class Microsoft Azure AI Foundry Tier-1 + BYOK support, and the memory-capped co-located AWS Lightsail 4 GB Docker stack (`postgres` + `redis` + `api` + `worker` + host Caddy) on `main` ready for unified `FE-3`–`FE-5` cutover.

**Architecture:** Single canonical `docker-compose.prod.yml` (Approach 1) with 4 memory-capped services (`postgres: 512m`, `redis: 300m` `volatile-lru`, `api: 1536m` 1 worker on `127.0.0.1:8000`, `worker: 1100m` `-B --concurrency=1`), Cloudflare R2 (`STORAGE_BACKEND=s3`) + persistent local `storage_cache`/`sqlite_dbs`/`hf_cache` volumes, narrow `ALLOWED_INTERNAL_DB_TARGETS` SSRF allowlist (`ALLOW_PRIVATE_DB_HOSTS=false`), and Azure AI Foundry (`trains_on_free_tier=False`) atop the cleaned `$0` failover chain.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy 2.0, httpx, SentenceTransformers, Cryptography (`MultiFernet`), React 18, TypeScript, Vitest, Docker Compose, PostgreSQL 16, Redis 7, Caddy v2.

**Spec:** [`docs/superpowers/specs/2026-12-09-lightsail-azure-prod-migration-design.md`](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/superpowers_trail_sync/docs/superpowers/specs/2026-12-09-lightsail-azure-prod-migration-design.md)

## Global Constraints

- No new Alembic migration; single linear head remains `027_voice_sessions_and_escalations`.
- 4 GB RAM cap: `api: 1536m` (1 async Uvicorn worker), `worker: 1100m` (`--concurrency=1`), `postgres: 512m` (`shared_buffers=128MB`, `max_connections=60`), `redis: 300m` (`--maxmemory 220mb --maxmemory-policy volatile-lru`), host `2 GB` `/swapfile` (`vm.swappiness=10`).
- `ALLOW_PRIVATE_DB_HOSTS` remains `false`; only exact `(host, port, database)` tuples in `ALLOWED_INTERNAL_DB_TARGETS` (prod default: `postgres:5432/cloudpulse_billing`) bypass RFC-1918 blocking.
- `STORAGE_BACKEND=s3` (Cloudflare R2) preserved alongside persistent `storage_cache`, `sqlite_dbs`, and `hf_cache` Docker volumes.
- Host systemd Caddy preserved on ports 80/443; `api` bound strictly to `127.0.0.1:8000:8000`; `deploy/*.sh` and `deploy/Caddyfile` MUST use LF (`\n`) line endings (no CRLF).
- Voice audio I/O stays on `$0` `GeminiLive` + Groq/Cloudflare Whisper + `edge-tts`; Azure is Tier-1 for Text/SQL/RAG, Multimodal PDF Vision, Cascaded Voice LLM text brain, and Tenant BYOK UI.
- All new pytest and Vitest suites run 100% offline/mocked at `$0`.

## Review Focus

1. **Azure endpoint URL normalization edge cases** (trailing slashes, full `/openai/deployments/.../chat/completions` URL vs base `https://<res>.openai.azure.com` vs Foundry `https://<res>.services.ai.azure.com/models`) — pinned in Task 1.
2. **Widget streaming cache isolation** (must NEVER cache personal connector tool responses like `lookup_order` or guardrail-blocked answers, and must NOT serve cached turn-1 answers to anaphoric follow-ups like `"what about it?"`) — pinned in Task 4.
3. **`ALLOWED_INTERNAL_DB_TARGETS` SSRF bypass attempts** (case sensitivity, alternate port `postgres:6379`, wrong DB `postgres:5432/dataspeak`, AWS IMDS `169.254.169.254`, `127.0.0.1`, URL query-param tricks) — pinned in Task 6.
4. **Grounding CPU budget exhaustion & SQL zero-embedding path** (`CitationService.verify_grounding` with `structured_evidence` and no `retrieved_chunks` must make `0` embedding calls; RAG grounding exceeding `GROUNDING_DEADLINE_SECONDS` degrades cleanly to deterministic lexical+numeric grounding without raising or stalling `done: true`) — pinned in Task 5.
5. **Encrypted credential decryption continuity across key separation** (rows encrypted under legacy `SECRET_KEY` or `ENCRYPTION_KEY` decrypt cleanly after setting a distinct `DATA_ENCRYPTION_KEY`, while new writes encrypt under `DATA_ENCRYPTION_KEY`) — pinned in Task 6.

---

### Task 1: Azure AI Foundry Tier-1 Provider & Gateway Hardening (Phase 1A)

**Files:**
- Modify: `backend/services/llm_generation_service.py`
- Modify: `backend/ingestion/extractors.py`
- Modify: `backend/.env.example`
- Modify: `tests/test_fix_commit_issues_regression.py` (align any assertions on removed `gemini-3.*` model IDs)
- Create: `tests/test_azure_llm_gateway.py`

**Interfaces:**
- Consumes: `byok_service.record_usage(...)` and `usage_ledger_service` token accounting hooks.
- Produces:
  - `_build_azure_chat_url(endpoint: str, deployment: str, api_version: str = "2024-10-21") -> tuple[str, bool]` (returns `(url, send_model_in_body)`)
  - First-class `azure` provider (`trains_on_free_tier=False`) in `LLMGateway` across `generate_sync()`, `generate()`, `generate_stream()`, `generate_with_byok_provider()`, and multimodal Vision `image_url` (`data:image/png;base64,...`)
  - `LLM_GENERATE_DEADLINE_SECONDS` (default `15.0`), `GEMINI_SHARED_PROJECT_KEYS` (default `true`), `OLLAMA_ENABLED` (default `false`), `GROQ_MODELS` with `llama-3.3-70b-versatile` first, dead `gemini-3.5-flash`/`gemini-3.6-flash` removed from `GEMINI_MODELS`/`GEMINI_FAST_MODELS`, and real `usage` token capture (`prompt_tokens`, `completion_tokens`).

- [ ] **Step 1: Write failing tests in `tests/test_azure_llm_gateway.py`**

Cover:
- `test_build_azure_chat_url_classic_and_foundry_variants`: tests `https://res.openai.azure.com/`, `https://res.cognitiveservices.azure.com`, `https://res.services.ai.azure.com/models`, and full `/chat/completions` URLs (Review Focus #1).
- `test_azure_tier1_generation_and_429_failover_to_groq`: verifies `azure` runs first when configured, uses `api-key` header, cools down on `429`/`503`, and fails over to `groq`.
- `test_azure_skipped_zero_overhead_when_unconfigured`: `AZURE_OPENAI_ENDPOINT` unset skips `azure` with zero HTTP calls.
- `test_azure_multimodal_vision_payload`: verifies `extractors` / multimodal vision sends `image_url` (`data:image/png;base64,...`) to `azure` when `VISION_PROVIDER_ORDER=azure,...`.
- `test_gateway_cleanup_gemini_dead_ids_shared_keys_groq_order_ollama_gate_and_deadline`: asserts `"gemini-3.5-flash"` and `"gemini-3.6-flash"` are absent from `GEMINI_MODELS`/`GEMINI_FAST_MODELS`, `GEMINI_SHARED_PROJECT_KEYS` defaults to `true`, `GROQ_MODELS[0] == "llama-3.3-70b-versatile"`, `OLLAMA_ENABLED=false` raises `LLMFailure("ProviderError")` without probing `11434`, `LLMGateway.generate()` enforces `15.0s` default deadline, and real `usage` tokens are recorded.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_azure_llm_gateway.py -v`
Expected: FAIL (`ImportError` / assertion failures for missing `azure` provider and old defaults).

- [ ] **Step 3: Implement Azure provider, dual-URL normalization, Vision `image_url`, and gateway cleanup**

- In `backend/services/llm_generation_service.py`:
  - Implement `_build_azure_chat_url(endpoint: str, deployment: str, api_version: str = "2024-10-21") -> tuple[str, bool]`: handle classic `*.openai.azure.com` / `*.cognitiveservices.azure.com` (`/openai/deployments/{deployment}/chat/completions?api-version={ver}`, `send_model_in_body=False`), Foundry `*.services.ai.azure.com/models` (`/chat/completions?api-version={ver}`, `send_model_in_body=True`), and full `/chat/completions` URLs cleanly regardless of trailing slashes.
  - Add `azure` harvesting (`AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_API_KEYS`, `AZURE_OPENAI_API_KEY_1..N`), `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_FAST_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION`, `trains_on_free_tier=False`, `api-key` header, `429`/`503` cooldown, and `usage.prompt_tokens`/`usage.completion_tokens` extraction (including optional `stream_options={"include_usage": True}` with clean retry if rejected).
  - Update default `LLM_PROVIDER_ORDER` (`azure,groq,cloudflare,gemini,openrouter,sambanova,mistral`) and `LLM_FAST_PROVIDER_ORDER` (`azure,groq,cloudflare,gemini,sambanova,openrouter,mistral`).
  - Remove `"gemini-3.6-flash"` and `"gemini-3.5-flash"` from `GEMINI_MODELS`/`GEMINI_FAST_MODELS` (align `tests/test_fix_commit_issues_regression.py` if it tests removed IDs); default `GEMINI_SHARED_PROJECT_KEYS` to `"true"`; move `"llama-3.3-70b-versatile"` to index 0 of `GROQ_MODELS`; enforce `LLM_GENERATE_DEADLINE_SECONDS` (`15.0`) inside `LLMGateway.generate()`; gate `generate_with_ollama()` behind `OLLAMA_ENABLED=true`.
- In `backend/ingestion/extractors.py`: add `azure` OpenAI-compatible `image_url` (`data:image/png;base64,...`) support and `VISION_PROVIDER_ORDER` default `azure,groq,gemini,openrouter`.
- In `backend/.env.example`: document all `AZURE_OPENAI_*`, `LLM_GENERATE_DEADLINE_SECONDS`, `GEMINI_SHARED_PROJECT_KEYS`, and `OLLAMA_ENABLED` variables.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_azure_llm_gateway.py tests/test_llm_gateway.py tests/test_fix_commit_issues_regression.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/llm_generation_service.py backend/ingestion/extractors.py backend/.env.example tests/test_azure_llm_gateway.py tests/test_fix_commit_issues_regression.py
git commit -m "feat(llm): add Azure AI Foundry Tier-1 provider and harden gateway deadlines"
```

---

### Task 2: Tenant BYOK Support for Azure AI Foundry (Phase 1B)

**Files:**
- Modify: `backend/services/byok_service.py`
- Modify: `backend/services/tenant_llm_config_service.py`
- Modify: `src/app/pages/dashboard/AICredentialsPage.tsx`
- Modify: `src/app/components/ProviderLogo.tsx`
- Test: `tests/test_azure_llm_gateway.py`, `tests/test_ai_credentials.py`
- Create or Modify: `src/app/pages/dashboard/AICredentialsPage.test.tsx`

**Interfaces:**
- Consumes: `LLMGateway.generate_with_byok_provider(provider="azure", api_key=..., model=..., base_url=...)` from Task 1.
- Produces: `"azure"` in `SUPPORTED_PROVIDERS`, Azure host allowlist (`*.openai.azure.com`, `*.cognitiveservices.azure.com`, `*.services.ai.azure.com`) in `validate_byok_base_url()`, required `base_url` + `model` check for `azure` in `create_credential()` / `validate_provider_key()`, and Azure endpoint/deployment form inputs + logo in `AICredentialsPage.tsx` & `ProviderLogo.tsx`.

- [ ] **Step 1: Write failing backend & frontend tests**

- In `tests/test_azure_llm_gateway.py` (or `tests/test_ai_credentials.py`):
  - `test_azure_byok_create_validate_and_ssrf_host_allowlist`: verifies `"azure" in SUPPORTED_PROVIDERS`, rejects missing `base_url` or `model`, blocks non-Azure internal URLs (e.g. `https://169.254.169.254`), and accepts `https://my-res.services.ai.azure.com/models` and `https://my-res.openai.azure.com`.
- In `src/app/pages/dashboard/AICredentialsPage.test.tsx`:
  - Renders `AICredentialsPage` with mocked `/api/ai-credentials/config` returning `"azure"` and verifies Azure endpoint (`base_url`) and deployment (`model`) inputs appear when `"azure"` is selected.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ai_credentials.py tests/test_azure_llm_gateway.py -v` and `npx.cmd vitest run src/app/pages/dashboard/AICredentialsPage.test.tsx`
Expected: FAIL (`Unsupported AI provider` / missing Azure UI inputs).

- [ ] **Step 3: Implement Azure BYOK backend validation & UI**

- `backend/services/byok_service.py`: add `"azure"` to `SUPPORTED_PROVIDERS`, require `base_url` and `model` when `provider == "azure"`, validate via `generate_with_byok_provider(provider="azure", ...)`.
- `backend/services/tenant_llm_config_service.py`: allow `*.openai.azure.com`, `*.cognitiveservices.azure.com`, and `*.services.ai.azure.com` in `validate_byok_base_url()` while preserving HTTPS + SSRF protections.
- `src/app/components/ProviderLogo.tsx` & `src/app/pages/dashboard/AICredentialsPage.tsx`: add `"azure"` label/icon and endpoint + deployment name fields when creating/editing an Azure BYOK credential.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ai_credentials.py tests/test_tenant_byok.py tests/test_azure_llm_gateway.py -v` and `npx.cmd vitest run src/app/pages/dashboard/AICredentialsPage.test.tsx`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/byok_service.py backend/services/tenant_llm_config_service.py src/app/pages/dashboard/AICredentialsPage.tsx src/app/components/ProviderLogo.tsx tests/test_azure_llm_gateway.py src/app/pages/dashboard/AICredentialsPage.test.tsx
git commit -m "feat(byok): add Azure AI Foundry support to credentials service and UI"
```

---

### Task 3: End-to-End `deadline_ts` Propagation, Attempt-1 SQL Dry-Run Skip & SSE `query_type` (Phase 2A)

**Files:**
- Modify: `backend/services/sql_agent.py`
- Modify: `backend/services/hybrid_agent_service.py`
- Modify: `backend/services/chat_stream.py`
- Create: `tests/test_pipeline_latency_optimizations.py`

**Interfaces:**
- Consumes: `LLMGateway.generate(..., deadline=...)` and `LLMGateway.generate_stream(..., purpose=...)`.
- Produces:
  - `SQLAgent.run(..., deadline_ts: Optional[float] = None) -> Dict[str, Any]`
  - `HybridAgentOrchestrator.run(..., deadline_ts: Optional[float] = None) -> ...`
  - `stream_chat_response(..., purpose: str = "chat")` forwarding `purpose` to `generate_stream()` and emitting `"query_type": query_type` in SSE `final_payload`
  - Attempt-1 `execute_dry_run_rollback()` bypass in `SQLAgent.run()` when `validate_ast_identifiers()` passes on clean `SELECT`/`WITH`.

- [ ] **Step 1: Write failing tests in `tests/test_pipeline_latency_optimizations.py`**

- `test_sql_agent_skips_attempt1_dry_run_on_clean_ast_select`: mocks `execute_dry_run_rollback` and `execute_safe_sql`, verifies `execute_dry_run_rollback` is called `0` times on clean AST-validated `SELECT`, and `execute_safe_sql` runs once.
- `test_sql_agent_and_hybrid_propagate_deadline_ts_and_abort_when_expired`: verifies `deadline_ts` is passed into nested LLM/SQL calls and stops retry loops when remaining budget `< 1.5s`.
- `test_stream_chat_response_emits_query_type_and_forwards_purpose`: verifies `final_payload` contains `"query_type": "sql"` and `gateway.generate_stream` receives `purpose="widget_chat"`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_pipeline_latency_optimizations.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement `deadline_ts`, dry-run skip, `purpose`, and `query_type` in `final_payload`**

- `backend/services/sql_agent.py`: add `deadline_ts: Optional[float] = None` to `SQLAgent.run()`, pass remaining deadline to LLM generation and `min(query_timeout_ms, remaining_ms)` to `execute_safe_sql()`, abort retries if remaining `< 1.5s`, and skip attempt-1 `execute_dry_run_rollback()` when `validate_ast_identifiers()` succeeds on clean `SELECT`/`WITH`.
- `backend/services/hybrid_agent_service.py`: propagate `deadline_ts` from `HybridAgentOrchestrator.run()` (defaulting to `time.monotonic() + self.deadline_seconds`) into `_exec_query_structured_source()` -> `SQLAgent.run(..., deadline_ts=...)` and LLM synthesis calls.
- `backend/services/chat_stream.py`: accept `purpose: str = "chat"` in `stream_chat_response()`, pass `purpose=purpose` to `gateway.generate_stream()`, and set `final_payload["query_type"] = query_type`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_pipeline_latency_optimizations.py tests/test_ce1_sql_hardening.py tests/test_ce3_hybrid_react.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/sql_agent.py backend/services/hybrid_agent_service.py backend/services/chat_stream.py tests/test_pipeline_latency_optimizations.py
git commit -m "perf(pipeline): propagate deadline_ts, skip attempt-1 dry-run, and emit SSE query_type"
```

---

### Task 4: Streaming Widget Redis Cache Write & Standalone Turn-2+ Caching (Phase 2B)

**Files:**
- Modify: `backend/routers/widget.py`
- Modify: `backend/routers/chat.py` (ensure streaming calls pass `purpose` appropriately)
- Test: `tests/test_pipeline_latency_optimizations.py`

**Interfaces:**
- Consumes: `needs_query_rewrite(query: str) -> bool` (`backend/search/hybrid.py`), `llm_cache.get_widget_faq(...)` / `llm_cache.set_widget_faq(...)` (`backend/services/llm_cache_service.py`), `stream_chat_response(..., purpose="widget_chat")` from Task 3.
- Produces: Streaming `on_stream_complete` Redis FAQ write in `widget.py` and standalone non-anaphoric turn-2+ FAQ cache lookup/write.

- [ ] **Step 1: Write failing tests in `tests/test_pipeline_latency_optimizations.py`**

Cover (including Review Focus #2):
- `test_widget_stream_writes_redis_faq_cache_and_serves_repeat_hit`: Turn 1 streaming RAG writes `set_widget_faq`; Turn 2 identical FAQ returns from cache with `0` LLM calls.
- `test_widget_turn2_standalone_question_uses_cache_while_anaphoric_skips`: `"What is your refund policy?"` on turn 2 hits cache; `"What about it?"` (`needs_query_rewrite == True`) bypasses FAQ cache lookup/write.
- `test_widget_stream_never_caches_connector_tools_or_guardrail_blocked`: verifies `lookup_order` / connector-tool turns and `guardrail_blocked=True` responses never call `set_widget_faq`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_pipeline_latency_optimizations.py -k widget -v`
Expected: FAIL.

- [ ] **Step 3: Implement streaming `set_widget_faq()` and standalone turn caching in `backend/routers/widget.py`**

- Determine `is_standalone_faq = (not needs_query_rewrite(user_query)) and (not used_connector_tools)` (and not mid-verification `lookup_order`).
- Allow `llm_cache.get_widget_faq(...)` when `is_standalone_faq` even when `past_messages` is non-empty.
- Inside streaming `on_stream_complete`: call `llm_cache.set_widget_faq(...)` when `route_type == "rag"`, `not guardrail_blocked`, `not used_connector_tools`, and `is_standalone_faq`.
- Pass `purpose="widget_chat"` into `stream_chat_response(...)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_pipeline_latency_optimizations.py tests/test_llm_cache_service.py tests/test_fe3_shopify_connector.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/routers/widget.py backend/routers/chat.py tests/test_pipeline_latency_optimizations.py
git commit -m "perf(widget): persist streaming FAQ cache and enable standalone turn-2+ hits"
```

---

### Task 5: Sub-250ms Inline Grounding, Cross-Encoder Boot Warmup & Insights UI Timer Bypass (Phase 2C)

**Files:**
- Modify: `backend/services/citation_service.py`
- Modify: `backend/search/hybrid.py`
- Modify: `backend/main.py`
- Modify: `src/app/pages/dashboard/BusinessInsightsPage.tsx`
- Test: `tests/test_pipeline_latency_optimizations.py`
- Create or Modify: `src/app/pages/dashboard/BusinessInsightsPage.test.tsx`

**Interfaces:**
- Consumes: `get_cross_encoder()` (`backend/search/hybrid.py`).
- Produces:
  - `CitationService.verify_grounding(...)`: deterministic `<5 ms` SQL grounding (0 embedding calls when `structured_evidence` is present and `retrieved_chunks` is empty) + single-batch `embed_documents()` RAG grounding with `GROUNDING_DEADLINE_SECONDS` (`1.5s`) deterministic fallback
  - `warmup_cross_encoder() -> None` in `backend/search/hybrid.py`, called in `backend/main.py` startup when `WARMUP_EMBEDDINGS_ON_STARTUP=true`
  - Immediate `fetchedData` render in `BusinessInsightsPage.tsx` cancelling `animInterval`.

- [ ] **Step 1: Write failing backend & frontend tests**

- In `tests/test_pipeline_latency_optimizations.py` (Review Focus #4):
  - `test_citation_sql_grounding_makes_zero_embedding_calls`: passes `structured_evidence` + empty `retrieved_chunks` with a spy `embedding_model`; asserts `embed_documents` and `embed_query` are called `0` times and numeric claims verify deterministically.
  - `test_citation_rag_grounding_batches_embeddings_and_respects_deadline`: asserts `embed_documents` is called at most once for `[claims + chunks]` and that exceeding `GROUNDING_DEADLINE_SECONDS` degrades cleanly to deterministic lexical+numeric grounding without raising.
  - `test_warmup_cross_encoder_invokes_predict`: mocks `get_cross_encoder()` and verifies `warmup_cross_encoder()` runs `predict()`.
- In `src/app/pages/dashboard/BusinessInsightsPage.test.tsx`:
  - Mocks fast API response with fake timers (`vi.useFakeTimers()`) and verifies `BusinessInsightsPage` renders the insights immediately upon API resolution without waiting 3.65s for `animInterval`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_pipeline_latency_optimizations.py -k "citation or warmup" -v` and `npx.cmd vitest run src/app/pages/dashboard/BusinessInsightsPage.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement fast grounding, `warmup_cross_encoder()`, and UI timer bypass**

- `backend/services/citation_service.py`: add deterministic SQL-only path (0 embeddings when `structured_evidence` and no `retrieved_chunks`), pre-filter exact lexical/numeric matches, cap embedded RAG claims to top 8, encode `[remaining_claims + unique_chunks]` in one `embed_documents()` batch, and fall back deterministically if `GROUNDING_DEADLINE_SECONDS` (`1.5s`) expires.
- `backend/search/hybrid.py` & `backend/main.py`: add `warmup_cross_encoder()` and invoke it during startup alongside MiniLM warmup when `WARMUP_EMBEDDINGS_ON_STARTUP=true`.
- `src/app/pages/dashboard/BusinessInsightsPage.tsx`: clear `animInterval` and render `fetchedData` immediately when the API promise resolves.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_pipeline_latency_optimizations.py tests/test_nr2_grounding_verification.py tests/test_ce4_guardrails.py -v` and `npx.cmd vitest run src/app/pages/dashboard/BusinessInsightsPage.test.tsx`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/citation_service.py backend/search/hybrid.py backend/main.py src/app/pages/dashboard/BusinessInsightsPage.tsx tests/test_pipeline_latency_optimizations.py src/app/pages/dashboard/BusinessInsightsPage.test.tsx
git commit -m "perf(grounding,ui): batch RAG grounding, warm cross-encoder, and bypass Insights UI timer"
```

---

### Task 6: Narrow `ALLOWED_INTERNAL_DB_TARGETS` SSRF Allowlist & `MultiFernet` Key Compatibility (Phase 3A)

**Files:**
- Modify: `backend/services/connection_factory.py`
- Modify: `backend/services/erd_service.py`
- Modify: `backend/services/crypto_service.py`
- Test: `tests/test_nr1_connection_security.py`, `tests/test_pipeline_latency_optimizations.py`

**Interfaces:**
- Produces:
  - `DatabaseConnectionFactory.is_allowed_internal_db_target(host: str, port: Optional[int], database: Optional[str]) -> bool`
  - Updated `validate_host_ssrf(..., database: Optional[str] = None)` and `erd_service.build_erd_connection_url()` / `validate_db_host_security()` honoring `ALLOWED_INTERNAL_DB_TARGETS` while keeping `ALLOW_PRIVATE_DB_HOSTS=false`
  - `crypto_service._get_decrypt_fernet()` supporting `DATA_ENCRYPTION_KEY` + `ENCRYPTION_KEY` + legacy `SECRET_KEY` fallback decryption.

- [ ] **Step 1: Write failing tests in `tests/test_nr1_connection_security.py`**

Cover (Review Focus #3 & #5):
- `test_allowed_internal_db_targets_allows_only_exact_tuple_and_blocks_imds_redis_appdb`: sets `ALLOWED_INTERNAL_DB_TARGETS=postgres:5432/cloudpulse_billing` with `ALLOW_PRIVATE_DB_HOSTS=false`; asserts `postgres:5432/cloudpulse_billing` passes (including case-insensitive host `POSTGRES`), while `postgres:5432/dataspeak`, `postgres:6379/cloudpulse_billing`, `redis:6379/0`, `169.254.169.254`, and `127.0.0.1` raise `SSRFSecurityViolation`.
- `test_crypto_multifernet_decrypts_legacy_secret_key_rows_after_key_separation`: encrypts with `SECRET_KEY` only, then sets a distinct `DATA_ENCRYPTION_KEY`, asserts `decrypt_secret` succeeds on the legacy ciphertext and `encrypt_secret` uses `DATA_ENCRYPTION_KEY`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_nr1_connection_security.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement `ALLOWED_INTERNAL_DB_TARGETS` and `MultiFernet` fallback ring**

- `backend/services/connection_factory.py`: implement `is_allowed_internal_db_target(host, port, database)` parsing `ALLOWED_INTERNAL_DB_TARGETS` (`host:port/db`), and bypass RFC-1918 block in `validate_host_ssrf()` only when `is_allowed_internal_db_target(...)` is `True` (still resolving DNS and blocking `169.254.0.0/16` link-local / `127.0.0.0/8` loopback unless explicitly matched).
- `backend/services/erd_service.py`: pass `host, port, database` into `is_allowed_internal_db_target(...)` inside `build_erd_connection_url()` / `validate_db_host_security()`.
- `backend/services/crypto_service.py`: include `DATA_ENCRYPTION_KEY`, `ENCRYPTION_KEY`, and legacy `SECRET_KEY` (deduplicated) in `_get_decrypt_fernet()`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_nr1_connection_security.py tests/test_phase5_erd_backend.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/connection_factory.py backend/services/erd_service.py backend/services/crypto_service.py tests/test_nr1_connection_security.py
git commit -m "security(ssrf,crypto): add narrow ALLOWED_INTERNAL_DB_TARGETS allowlist and MultiFernet fallback"
```

---

### Task 7: Co-Located Lightsail 4 GB Docker Stack, Host Caddy & Ops Scripts (Phase 3B)

**Files:**
- Modify: `docker-compose.prod.yml`
- Modify: `.github/workflows/ci-cd.yml`
- Modify: `tests/test_cloud_deployment_configs.py`
- Modify: `tests/test_celery_recovery_config.py`
- Create: `deploy/Caddyfile`
- Create: `deploy/init_local_pg.sql`
- Create: `deploy/lightsail_setup.sh`
- Create: `deploy/migrate_neon_to_local.sh`
- Create: `deploy/backup_db.sh`

**Interfaces:**
- Consumes: `ALLOWED_INTERNAL_DB_TARGETS`, `AZURE_OPENAI_*`, `STORAGE_BACKEND=s3`, `GEMINI_SHARED_PROJECT_KEYS=true`, `OLLAMA_ENABLED=false`.
- Produces: Memory-capped 4-service `docker-compose.prod.yml`, LF-enforced `deploy/*` automation, and updated `ci-cd.yml` pre-deploy backup hook.

- [ ] **Step 1: Update contract tests in `tests/test_cloud_deployment_configs.py` & `tests/test_celery_recovery_config.py`**

Assert:
- `docker-compose.prod.yml` defines `postgres` (`mem_limit: 512m`, `shared_buffers=128MB`, `max_connections=60`, no published host ports), `redis` (`mem_limit: 300m`, `volatile-lru`, no published host ports), `api` (`mem_limit: 1536m`, `127.0.0.1:8000:8000`, `ALLOWED_INTERNAL_DB_TARGETS`, `AZURE_OPENAI_*`, `STORAGE_BACKEND=s3`), `worker` (`mem_limit: 1100m`, `--concurrency=${CELERY_CONCURRENCY:-1}`, `STORAGE_BACKEND=s3`), and volumes `postgres_data`, `redis_data`, `hf_cache`, `storage_cache`, `sqlite_dbs`.
- `deploy/Caddyfile`, `deploy/lightsail_setup.sh`, `deploy/migrate_neon_to_local.sh`, `deploy/backup_db.sh`, and `deploy/init_local_pg.sql` exist and contain **zero CRLF (`\r\n`)** bytes.
- `deploy/Caddyfile` contains `flush_interval -1` and `127.0.0.1:8000`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_cloud_deployment_configs.py tests/test_celery_recovery_config.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement `docker-compose.prod.yml`, `deploy/*`, and `.github/workflows/ci-cd.yml`**

- Write `docker-compose.prod.yml` with the exact 4 services, memory caps, `volatile-lru`, `127.0.0.1:8000:8000`, Azure + pipeline env vars, and persistent volumes.
- Write `deploy/init_local_pg.sql` (creates `cloudpulse_billing` + `demo_readonly` role with `REVOKE CONNECT ON DATABASE dataspeak FROM PUBLIC, demo_readonly`).
- Write `deploy/Caddyfile`, `deploy/lightsail_setup.sh` (idempotent `2 GB` `/swapfile`, `vm.swappiness=10`, UFW `22/80/443`, `/var/backups/dataspeak`, render/validate/reload `/etc/caddy/Caddyfile`), `deploy/migrate_neon_to_local.sh` (migrates `dataspeak` + `cloudpulse_billing`, updates `cloudpulse_billing` `DatabaseConnection` row if run standalone, verifies row counts, leaves `medvista_clinical_ops` on Neon), and `deploy/backup_db.sh` (daily 7-day compressed `pg_dump` to `/var/backups/dataspeak` + Cloudflare R2 `db-backups/` via `boto3` inside `api`) — all saved with strict LF line endings.
- Update `.github/workflows/ci-cd.yml` `deploy-backend` to run best-effort `deploy/backup_db.sh` when `postgres` is running before `docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build --remove-orphans`.

- [ ] **Step 4: Run tests and save replacing Trail learning**

Run: `python -m pytest tests/test_cloud_deployment_configs.py tests/test_celery_recovery_config.py -v`
Expected: PASS.
Save replacing Trail learning: `trail.cmd note --replaces .trail/learnings/2026-12-04-cloud-cutover-hf-docker-spaces-paid-phalwari.md --title "Co-located Lightsail 4 GB Postgres/Redis stack replaces external Neon/Upstash stateless compose"`

- [ ] **Step 5: Commit**

```bash
git add docker-compose.prod.yml .github/workflows/ci-cd.yml deploy/ tests/test_cloud_deployment_configs.py tests/test_celery_recovery_config.py .trail/learnings/
git commit -m "infra(lightsail): co-locate memory-capped Postgres/Redis, host Caddy, and backup scripts"
```

---

### Task 8: Operator Cutover Runbook, Full Offline Verification Gate & Trail Check (Phase 4)

**Files:**
- Create: `docs/setup/DEPLOYMENT_LIGHTSAIL_AZURE.md`
- Modify: `CHANGELOG.md`

**Interfaces:**
- Consumes: `deploy/lightsail_setup.sh`, `deploy/migrate_neon_to_local.sh`, `deploy/backup_db.sh`, `backend/scripts/seed_enterprise_tenants.py`.
- Produces: Complete operator cutover guide + verified green CI/eval/build gate.

- [ ] **Step 1: Write `docs/setup/DEPLOYMENT_LIGHTSAIL_AZURE.md` & update `CHANGELOG.md`**

Document exact step-by-step operator runbook:
1. Lightsail pre-cutover snapshot + Azure for Students Foundry deployment (`gpt-4o-mini`/`gpt-4.1-mini` + `gpt-4o`/`gpt-4.1`, TPM quota check).
2. `deploy/lightsail_setup.sh` + `.env.production` population (distinct `DATA_ENCRYPTION_KEY`, `ALLOWED_INTERNAL_DB_TARGETS=postgres:5432/cloudpulse_billing`, `AZURE_OPENAI_*`).
3. `deploy/migrate_neon_to_local.sh` (`dataspeak` + `cloudpulse_billing` with row-count check; `medvista_clinical_ops` stays on Neon).
4. `seed_enterprise_tenants.py --mode prod-cloud --profile rich --allow-production-demo-seed --reset` with `DEMO_PG_CLOUDPULSE_URL` on `postgres:5432/cloudpulse_billing` (`demo_readonly`) + `backup_db.sh` cron setup.
5. Vercel `VITE_API_BASE_URL` verification + live latency/RAM benchmark commands (`docker stats`, `/health/ready`, `<150 ms` FAQ cache, `<15 ms` local DB).

- [ ] **Step 2: Run full offline verification suite**

Run:
- `python -m alembic -c backend/alembic.ini heads` (expect single head `027_voice_sessions_and_escalations`)
- `python -m pytest tests/test_azure_llm_gateway.py tests/test_pipeline_latency_optimizations.py tests/test_cloud_deployment_configs.py tests/test_celery_recovery_config.py tests/test_nr1_connection_security.py tests/test_ai_credentials.py tests/test_fe*.py -q`
- `python backend/scripts/run_expansion_evals.py --tier ci-offline`
- `npm run typecheck`
- `npm test`
- `npm run build`
- `trail.cmd check`

Expected: All suites exit `0` with zero failures.

- [ ] **Step 3: Commit**

```bash
git add docs/setup/DEPLOYMENT_LIGHTSAIL_AZURE.md CHANGELOG.md
git commit -m "docs(deploy): add Lightsail + Azure cutover runbook and update CHANGELOG"
```
