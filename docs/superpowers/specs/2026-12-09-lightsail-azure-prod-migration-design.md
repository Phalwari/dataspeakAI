# Production Migration & Zero-Cost Optimization Design — Co-Located AWS Lightsail 4 GB + Microsoft Azure AI Foundry

**Date:** 2026-12-09  
**Release:** Production Optimization + Unified `FE-3`–`FE-5` Cutover  
**Baseline:** `main` @ `1ddc5f5` (`v1.3.1` + `FE-0`–`FE-5` complete; Alembic head `027_voice_sessions_and_escalations`, **no new Alembic migration**)  
**Status:** Ready for User Approval (Builder Check Passed)  

---

## 1. Intent & Why

A production latency and architecture audit established that external hosting and infrastructure (Neon Free 5-minute scale-to-zero cold sleeps + ~1,263 ms WAN hops, Upstash WAN round-trips, unbuffered Caddy SSE) account for **~25–30%** of observed production slowness, while backend orchestration defects account for the remaining **~70%**:
1. **LLM Gateway cascade waste (~15–18s/request):** Dead model IDs (`gemini-3.6-flash`, `gemini-3.5-flash`) remain in `GEMINI_MODELS`/`GEMINI_FAST_MODELS`, `GEMINI_SHARED_PROJECT_KEYS` defaults to `false` (retrying sibling GCP keys sequentially on shared-project `429`s), `LLMGateway.generate()` has no default total deadline, `generate_with_ollama()` probes `localhost:11434` in cloud prod, `GROQ_MODELS` prioritizes reasoning `openai/gpt-oss-120b` (+4–8s thinking-token TTFT) ahead of `llama-3.3-70b-versatile`, and `stream_chat_response` does not pass `purpose` down to `generate_stream()`.
2. **Unbounded SQL & Hybrid loops (>65–70s hangs):** `HybridAgentOrchestrator` and `SQLAgent` do not propagate `deadline_ts` into nested LLM calls and `execute_safe_sql()` timeouts, and `SQLAgent` runs an attempt-1 `SAVEPOINT` dry-run before every clean AST-validated `SELECT`, doubling WAN DB round-trips.
3. **0% Streaming Widget Redis cache hit rate (14–15s on repeat FAQs):** Streaming `widget.py` never calls `llm_cache.set_widget_faq()` inside `on_stream_complete`, and `not past_messages` disables FAQ caching after turn 1 even for standalone non-anaphoric questions.
4. **Post-stream CPU grounding freeze (+10–15s) & wrong UI badge:** Synchronous per-claim/per-chunk CPU `SentenceTransformer` grounding runs before `done: true` (even for SQL responses), and `stream_chat_response` omits `query_type` from `final_payload` (mislabeling SQL answers as RAG Knowledge Base).
5. **Cold Cross-Encoder (~15s first-query spike) & UI timer:** `cross-encoder/ms-marco-MiniLM-L-6-v2` is not warmed at boot, and `BusinessInsightsPage.tsx` waits for a 6-step ~3.65s animation timer even after cached API data arrives.

**Why this architecture:** Staying on the existing **4 GB AWS Lightsail** VM, co-locating **PostgreSQL 16** (`dataspeak` app DB + `cloudpulse_billing` demo DB) and **Redis 7** in memory-capped Docker containers, and adding **Microsoft Azure AI Foundry** (`$100` Azure for Students credit, no card, zero data training, `$0` incremental monthly cost) as Tier-1 LLM alongside the P0/P1 pipeline fixes reduces uncached chat latency by **80–90%** (`~2s–5s`), caps Complex SQL / Hybrid Auto at **`<15–20s`**, drops repeat Widget FAQs to **`<150 ms`**, and ships `FE-3`–`FE-5` cleanly in a single cutover on `main`.

> **Already Verified on `main` (`1ddc5f5`, Not Rebuilt Here):**
> - React `lazy()` route code-splitting is already active across all dashboard/admin routes in [`src/app/routes.ts`](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/superpowers_trail_sync/src/app/routes.ts).
> - RRF `{doc_id}_None` chunk collision is already fixed via `_chunk_key()` in [`backend/search/hybrid.py`](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/superpowers_trail_sync/backend/search/hybrid.py#L8-L16).
> - BM25 `.in_()` batching is already implemented in [`backend/routers/chat.py`](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/superpowers_trail_sync/backend/routers/chat.py#L267-L273) and [`backend/routers/documents.py`](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/superpowers_trail_sync/backend/routers/documents.py#L938-L944).
> - `auto_select_database()` skips live reflection on cataloged DBs, and `get_current_admin_user()` (`is_platform_admin`) + `seed_admin.py` (`ENVIRONMENT=production` guard) are already enforced.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **Uncached RAG / Simple SQL:** `~2s–5s` end-to-end latency.
- **Complex SQL / Hybrid Auto:** `<15s–20s` hard ceiling via end-to-end `deadline_ts` propagation (zero browser timeouts).
- **Repeat Streaming Widget FAQs:** `<150 ms` (`0` LLM tokens) via `set_widget_faq()` inside `on_stream_complete` + standalone non-anaphoric turn caching.
- **Sub-250ms Inline Grounding:** `<5 ms` deterministic SQL row grounding + single-batch MiniLM RAG grounding (`1.5s` hard timeout fallback), preserving `GUARDRAIL_OUTPUT_MODE=enforce` contradiction replacement and `FE-2` `schedule_gap_capture()`.
- **Co-Located Data Plane (`<5–15 ms`):** PostgreSQL 16 (`dataspeak` + `cloudpulse_billing`) and Redis 7 inside private Docker Compose networking on Lightsail, with `pg_dump`/`pg_restore` migration from Neon (`dataspeak` + `cloudpulse_billing`) followed by Alembic `upgrade head` (`027`) and `seed_enterprise_tenants.py --profile rich`.
- **Enterprise Tier-1 Azure AI Foundry:** First-class `azure` provider (`trains_on_free_tier=False`) for Text/SQL/RAG, Multimodal PDF Vision, Cascaded Voice LLM text brain, and Tenant BYOK UI (`AICredentialsPage.tsx`), backed by the cleaned `$0` failover chain (`Groq non-reasoning → Cloudflare → fixed Gemini → OpenRouter :free`).
- **Strict 4 GB RAM Stability + Dual-Target Backups:** Container memory caps (`api` `1536m` / 1 worker, `worker` `1100m` / `-B --concurrency=1`, `postgres` `512m`, `redis` `300m`), `2 GB` `/swapfile` (`vm.swappiness=10`), and daily 7-day compressed `pg_dump` backups saved both locally (`/var/backups/dataspeak`) and in Cloudflare R2 (`db-backups/`).

### Non-Goals & Anti-Goals
- **No new Alembic migration:** Schema remains at linear head `027_voice_sessions_and_escalations` (`TenantLLMProvider` already stores `base_url` and `model`).
- **Do NOT migrate `medvista_clinical_ops`, `northstar_ops`, or `cloudpulse_telemetry` into Lightsail Postgres:** Leave `medvista_clinical_ops` on external Neon Free, `northstar_ops` on TiDB/Aiven MySQL (+ local `./data/sqlite_dbs/` Shopify SQLite warehouse), and `cloudpulse_telemetry` on MongoDB Atlas M0.
- **Do NOT drop Cloudflare R2 (`STORAGE_BACKEND=s3`):** Keep R2 as `$0` off-host source of truth while adding persistent local Docker volumes (`storage_cache`, `sqlite_dbs`, `hf_cache`).
- **Do NOT run Caddy inside Docker Compose:** Keep existing host systemd Caddy (`<static-ip>.sslip.io` Let's Encrypt cert preserved on ports 80/443), version-control `deploy/Caddyfile`, bind `api` to `127.0.0.1:8000:8000`, and reload via `deploy/lightsail_setup.sh`.
- **Do NOT set `ALLOW_PRIVATE_DB_HOSTS=true` globally in production:** Keep `ALLOW_PRIVATE_DB_HOSTS=false` so AWS IMDS (`169.254.169.254`), `redis:6379`, and `postgres:5432/dataspeak` remain SSRF-blocked.
- **Do NOT route Voice audio I/O (`gpt-4o-realtime`) to Azure:** Keep Voice audio I/O on `$0` `GeminiLive` + Groq/Cloudflare Whisper + `edge-tts` so audio tokens never drain the `$100` Azure credit.

---

## 3. Constraints

- **4 GB Lightsail RAM Budget:** Container limits sum to `3,448 MB` (`api: 1536m`, `worker: 1100m`, `postgres: 512m`, `redis: 300m`), leaving `~550 MB` for Ubuntu OS + host systemd Caddy, cushioned by a `2 GB` `/swapfile` (`vm.swappiness=10`).
- **SSRF & Demo DB Isolation:** `ALLOWED_INTERNAL_DB_TARGETS` (comma-separated `host:port/dbname`, defaulted to `postgres:5432/cloudpulse_billing` in prod compose, empty in dev/CI) allows only exact `(host.lower(), port, database)` matches in `connection_factory.py` and `erd_service.py` while keeping `ALLOW_PRIVATE_DB_HOSTS=false`. Inside PostgreSQL, `cloudpulse_billing` is queried via a dedicated `demo_readonly` role with `REVOKE CONNECT ON DATABASE dataspeak FROM PUBLIC, demo_readonly` and read-only `SELECT` grants on `cloudpulse_billing`.
- **Encryption Key Rotation Compatibility:** Separating `DATA_ENCRYPTION_KEY` from `SECRET_KEY` during Neon `pg_restore` must not break decryption of existing encrypted rows (`DatabaseConnection`, `TenantLLMProvider`, `ConnectorInstallation`). `crypto_service.py` must support `MultiFernet` fallback decryption across `DATA_ENCRYPTION_KEY`, `ENCRYPTION_KEY`, and legacy `SECRET_KEY`-derived keys while encrypting all new writes with primary `DATA_ENCRYPTION_KEY`.
- **CI Offline `$0` Invariant:** All regression tests for Azure, deadlines, streaming cache, grounding, SSRF allowlist, and compose/deploy contracts run 100% offline/mocked at `$0`.

---

## 4. Approaches Considered & Selected

| Approach | Summary | Trade-Offs | Decision |
|---|---|---|---|
| **1. Canonical Co-Located `docker-compose.prod.yml` in 4 Atomic Phases** | Upgrade `docker-compose.prod.yml` directly into the memory-capped 4-service Lightsail stack (`postgres` 512m, `redis` 300m, `api` 1536m, `worker` 1100m), update config contract tests + Trail learning, and ship Phases 1→4 cleanly on `main`. | Updates existing stateless compose assertions in `test_cloud_deployment_configs.py` / `test_celery_recovery_config.py`. | **Selected** — zero compose-file drift; matches `ci-cd.yml` directly. |
| **2. Dual-Compose Overlay (`docker-compose.prod.yml` + `docker-compose.lightsail.yml`)** | Keep `docker-compose.prod.yml` external-only and layer `postgres`, `redis`, RAM limits, and local volumes in an override file. | Leaves legacy tests untouched, but duplicates env blocks and requires multi-file `-f` flags in SSH, backup, and migration scripts. | **Rejected** |
| **3. Two-Stage Release (Code Fixes First on Neon/Upstash, Lightsail DB/Redis Cutover Second)** | Ship Phases 1–2 first against Neon/Upstash, then ship Phases 3–4 in a second release. | Isolates before/after DB latency, but doubles release cycles and keeps Neon cold-starts in release 1. | **Rejected** |

---

## 5. Concrete Architecture & File-Level Design (4 Phases)

### Phase 1 — LLM Gateway & Microsoft Azure AI Foundry
**Primary Files:** `backend/services/llm_generation_service.py`, `backend/services/byok_service.py`, `backend/services/tenant_llm_config_service.py`, `backend/ingestion/extractors.py`, `src/app/pages/dashboard/AICredentialsPage.tsx`, `src/app/components/ProviderLogo.tsx`, `backend/.env.example`

1. **First-Class `azure` Provider (`trains_on_free_tier=False`):**
   - **Env vars:** `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_API_KEYS` (plus `AZURE_OPENAI_API_KEY_1..N`), `AZURE_OPENAI_DEPLOYMENT` (heavy default, e.g. `gpt-4o` / `gpt-4.1`), `AZURE_OPENAI_FAST_DEPLOYMENT` (fast default, e.g. `gpt-4o-mini` / `gpt-4.1-mini`), `AZURE_OPENAI_VISION_DEPLOYMENT` (defaults to `AZURE_OPENAI_DEPLOYMENT`), `AZURE_OPENAI_API_VERSION` (`2024-10-21`).
   - **Dual Endpoint URL Builder:** Support both classic Azure OpenAI endpoints (`https://<res>.openai.azure.com` or `*.cognitiveservices.azure.com` → `{base}/openai/deployments/{deployment}/chat/completions?api-version={ver}`) and Azure AI Foundry unified endpoints (`https://<res>.services.ai.azure.com/models` → `{base}/chat/completions?api-version={ver}` with `"model": deployment` in body), authenticating via `api-key` header. Skip `azure` with 0 ms overhead when endpoint or keys are unset.
   - **Default Orders:**
     - `LLM_PROVIDER_ORDER`: `azure,groq,cloudflare,gemini,openrouter,sambanova,mistral`
     - `LLM_FAST_PROVIDER_ORDER`: `azure,groq,cloudflare,gemini,sambanova,openrouter,mistral`
     - `VISION_PROVIDER_ORDER`: `azure,groq,gemini,openrouter` (supporting OpenAI-compatible `image_url` `data:image/png;base64,...` in `extractors.py` / multimodal helper).
   - **Cooldown & Token Accounting:** Instant `429`/`503` key+deployment cooldown failover to the cleaned `$0` chain; extract `usage.prompt_tokens` / `usage.completion_tokens` (and `stream_options: {"include_usage": True}` with clean fallback if rejected by an endpoint) into `UsageLedgerEntry` and `byok_service.record_usage()`.
2. **Tenant BYOK Support (`azure`):**
   - Add `"azure"` to `SUPPORTED_PROVIDERS` in `backend/services/byok_service.py` (`("azure", "gemini", "groq", "openrouter")`).
   - Allow `https://*.openai.azure.com`, `https://*.cognitiveservices.azure.com`, and `https://*.services.ai.azure.com` in `validate_byok_base_url()` (`tenant_llm_config_service.py`), require `base_url` (endpoint) and `model` (deployment) for `azure` BYOK credentials, validate via `generate_with_byok_provider()`, and add Azure endpoint/deployment fields + logo to `AICredentialsPage.tsx` and `ProviderLogo.tsx`.
3. **Gateway Cleanup & Deadlines:**
   - Remove dead `"gemini-3.6-flash"` and `"gemini-3.5-flash"` from `GEMINI_MODELS` and `GEMINI_FAST_MODELS` (retaining `"gemini-2.5-flash"`, `"gemini-flash-latest"`, `"gemini-2.5-flash-lite"`, `"gemini-flash-lite-latest"`).
   - Default `GEMINI_SHARED_PROJECT_KEYS=true` so a `429` cools down sibling GCP keys in the same project immediately.
   - Reorder `GROQ_MODELS` so non-reasoning `"llama-3.3-70b-versatile"` precedes `"openai/gpt-oss-120b"`, and forward `purpose` from `stream_chat_response(..., purpose=...)` to `llm_gateway.generate_stream(..., purpose=purpose)` so widget/summary streams use `fast_lightweight`.
   - Enforce a `15.0s` default total deadline (`LLM_GENERATE_DEADLINE_SECONDS=15.0`) in `LLMGateway.generate()` when `deadline` is `None`.
   - Gate `generate_with_ollama()` behind `OLLAMA_ENABLED=true` (default `false`), failing fast with `LLMFailure("ProviderError")` when disabled so `localhost:11434` is never probed in cloud prod.

### Phase 2 — Pipeline, Streaming Cache, Sub-250ms Grounding & UI Latency Fixes
**Primary Files:** `backend/services/sql_agent.py`, `backend/services/hybrid_agent_service.py`, `backend/services/chat_stream.py`, `backend/routers/chat.py`, `backend/routers/widget.py`, `backend/services/citation_service.py`, `backend/search/hybrid.py`, `backend/main.py`, `src/app/pages/dashboard/BusinessInsightsPage.tsx`

1. **End-to-End `deadline_ts` & Single-Hop Clean SQL:**
   - Propagate `deadline_ts: Optional[float]` across `HybridAgentOrchestrator.run()` (`<18–20s` ceiling) → `_exec_query_structured_source()` → `SQLAgent.run()` → every LLM call (`deadline=deadline_ts`) and `execute_safe_sql()` timeout (`min(query_timeout, remaining_ms)`), aborting retry loops when remaining budget `< 1.5s`.
   - In `SQLAgent`, skip the redundant attempt-1 `SAVEPOINT` `execute_dry_run_rollback()` when the query already passed deterministic AST validation (`SELECT`/`WITH` read-only, single statement, authorized tables) and run directly via `execute_safe_sql()`.
   - Audit and ensure no per-request `NullPool` live reflection runs on cataloged `DatabaseConnection`s during SQL routing/introspection.
2. **Streaming Widget Redis Cache & Standalone Turn Caching (`widget.py`):**
   - Call `llm_cache.set_widget_faq(...)` inside streaming `on_stream_complete` in `widget.py` whenever `!guardrail_blocked`, `route_type == "rag"`, and no live connector personal `lookup_order` tool output was used.
   - Allow FAQ cache lookup and write on turn 2+ whenever `not needs_query_rewrite(user_query)` (standalone non-anaphoric questions and not in a mid-verification `lookup_order` state) for `<150 ms` repeat FAQ hits (`0` LLM tokens).
3. **SSE `query_type` & Sub-250ms Inline Grounding (`chat_stream.py`, `citation_service.py`):**
   - Include `"query_type": query_type` in `final_payload` in `stream_chat_response()`.
   - **Deterministic SQL Grounding (`<5 ms`):** When `structured_evidence` is present and `retrieved_chunks` is empty (`query_type == "sql"`), bypass `SentenceTransformer` embeddings in `CitationService.verify_grounding()` and verify claims deterministically against `structured_evidence` rows/aggregates.
   - **Batched RAG Grounding (`~100–250 ms`, `1.5s` hard cap):** Pre-filter claims with exact lexical/number support, cap embedded claims (top 8 factual claims), encode `[remaining_claims + unique_chunk_texts]` in **one batched `embed_documents()` call**, and fall back to deterministic lexical+numeric grounding if `GROUNDING_DEADLINE_SECONDS=1.5` is exceeded—preserving `GUARDRAIL_OUTPUT_MODE=enforce` and `FE-2` `schedule_gap_capture()`.
4. **Cross-Encoder Boot Warmup & Insights UI Timer Bypass:**
   - Add `warmup_cross_encoder()` in `backend/search/hybrid.py` and invoke it during FastAPI startup in `backend/main.py` when `WARMUP_EMBEDDINGS_ON_STARTUP=true`.
   - In `src/app/pages/dashboard/BusinessInsightsPage.tsx`, clear `animInterval` and render `fetchedData` immediately upon API completion instead of waiting for the 6-step ~3.65s timer (`animationDone`), while still animating during genuinely slow uncached runs.

### Phase 3 — Co-Located Lightsail 4 GB Stack, SSRF Allowlist & Ops Scripts
**Primary Files:** `docker-compose.prod.yml`, `backend/services/connection_factory.py`, `backend/services/erd_service.py`, `backend/services/crypto_service.py`, `deploy/Caddyfile`, `deploy/lightsail_setup.sh`, `deploy/init_local_pg.sql`, `deploy/migrate_neon_to_local.sh`, `deploy/backup_db.sh`, `.github/workflows/ci-cd.yml`, `tests/test_cloud_deployment_configs.py`, `tests/test_celery_recovery_config.py`

1. **Memory-Capped 4-Service `docker-compose.prod.yml`:**
   - `postgres`: `postgres:16-alpine`, `mem_limit: 512m`, `-c shared_buffers=128MB -c work_mem=4MB -c maintenance_work_mem=64MB -c max_connections=60` *(builder call: `128MB` shared_buffers instead of `256MB` avoids Linux OOM-kills inside a `512m` cgroup)*, internal network only, `postgres_data` volume, `pg_isready` healthcheck, mounts `deploy/init_local_pg.sql` creating `cloudpulse_billing` + `demo_readonly` (`REVOKE CONNECT ON DATABASE dataspeak FROM PUBLIC, demo_readonly`).
   - `redis`: `redis:7-alpine`, `mem_limit: 300m`, `redis-server --appendonly yes --maxmemory 220mb --maxmemory-policy volatile-lru` *(builder call: `volatile-lru` instead of `allkeys-lru` so untagged Celery broker lists are never evicted while TTL-tagged `LLMCacheService` keys are)*, internal network only, `redis_data` volume, `redis-cli ping` healthcheck.
   - `api`: `mem_limit: 1536m`, ports `["127.0.0.1:8000:8000"]`, 1 async Uvicorn worker, `STORAGE_BACKEND: s3`, `STORAGE_CACHE_DIR: /app/storage_cache`, `ALLOWED_INTERNAL_DB_TARGETS: ${ALLOWED_INTERNAL_DB_TARGETS:-postgres:5432/cloudpulse_billing}`, `GEMINI_SHARED_PROJECT_KEYS: ${GEMINI_SHARED_PROJECT_KEYS:-true}`, `OLLAMA_ENABLED: ${OLLAMA_ENABLED:-false}`, Azure env vars, volumes `hf_cache`, `storage_cache:/app/storage_cache`, `sqlite_dbs:/app/data/sqlite_dbs`.
   - `worker`: `mem_limit: 1100m`, `celery -A celery_app worker -B --schedule=/tmp/celerybeat-schedule --loglevel=info --concurrency=${CELERY_CONCURRENCY:-1}`, same Azure/LLM/S3 env vars and `hf_cache` + `storage_cache` + `sqlite_dbs` volumes.
2. **Narrow SSRF Internal Target Allowlist (`connection_factory.py`, `erd_service.py`):**
   - Add `is_allowed_internal_db_target(host, port, database)` reading `ALLOWED_INTERNAL_DB_TARGETS` (`postgres:5432/cloudpulse_billing` in prod compose; empty in dev/CI) while keeping `ALLOW_PRIVATE_DB_HOSTS=false`.
3. **Encryption Key Compatibility (`crypto_service.py`):**
   - `MultiFernet` decryption ring (`DATA_ENCRYPTION_KEY`, `ENCRYPTION_KEY`, legacy `SECRET_KEY`-derived Fernet key) for `decrypt_secret()`, encrypting all new writes with primary `DATA_ENCRYPTION_KEY`.
4. **Host Caddy, Ops Scripts & CI/CD:**
   - `deploy/Caddyfile` (`${CADDY_DOMAIN}`, `reverse_proxy 127.0.0.1:8000 { flush_interval -1 }`, WebSocket support, security headers, LF).
   - `deploy/lightsail_setup.sh` (idempotent `2 GB` `/swapfile`, `vm.swappiness=10`, UFW `22/80/443`, `/var/backups/dataspeak`, render/validate/reload `/etc/caddy/Caddyfile`, LF).
   - `deploy/migrate_neon_to_local.sh`: takes `NEON_APP_DATABASE_URL` and `NEON_CLOUDPULSE_DATABASE_URL`, starts local `postgres` + `redis`, runs `pg_dump --no-owner --no-acl` -> `pg_restore` into local `dataspeak` and `cloudpulse_billing`, applies `demo_readonly` grants, verifies table row counts match Neon, and leaves `medvista_clinical_ops` on Neon untouched, LF. *(Builder call: after `pg_restore`, the cutover runs `seed_enterprise_tenants.py --mode prod-cloud --profile rich --allow-production-demo-seed --reset` with `DEMO_PG_CLOUDPULSE_URL=postgresql://demo_readonly:<pass>@postgres:5432/cloudpulse_billing`—which preserves all non-demo production tenants while updating `CloudPulse`'s `DatabaseConnection` to local Postgres and seeding `FE-3`–`FE-5` Shopify/Voice artifacts; `migrate_neon_to_local.sh` also updates any existing `cloudpulse_billing` `DatabaseConnection` row in-place via `crypto_service` if run standalone without `--reset`.)*
   - `deploy/backup_db.sh`: daily compressed `pg_dump` of `dataspeak` + `cloudpulse_billing` to `/var/backups/dataspeak` AND Cloudflare R2 `db-backups/` via `boto3` inside `api` with 7-day retention, LF.
   - Update `.github/workflows/ci-cd.yml` (`deploy-backend`), `tests/test_cloud_deployment_configs.py`, and `tests/test_celery_recovery_config.py`. *(Builder call: `ci-cd.yml` retains the `refs/tags/v*` / `workflow_dispatch` production gate, runs a best-effort pre-deploy `deploy/backup_db.sh` when `postgres` is already running before `docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build --remove-orphans`, and keeps host `sudo` Caddy/swap/cron setup in `deploy/lightsail_setup.sh` so CI SSH does not require passwordless `sudo`.)*

### Phase 4 — Offline Regression Suite, Runbook & Cutover Verification
**Primary Files:** `tests/test_azure_llm_gateway.py`, `tests/test_pipeline_latency_optimizations.py`, `tests/test_cloud_deployment_configs.py`, `docs/setup/DEPLOYMENT_LIGHTSAIL_AZURE.md`
- 100% mocked/offline `$0` test suites verifying Azure dual-URL formatting, tier routing, `429`/`503` failover, BYOK validation, dead Gemini ID removal, `GEMINI_SHARED_PROJECT_KEYS=true`, Groq non-reasoning order, `15s` `generate()` deadline, `OLLAMA_ENABLED=false`, `deadline_ts` propagation, attempt-1 dry-run skip, streaming `set_widget_faq()` + standalone turn-2+ caching, SSE `query_type`, `<5 ms` deterministic SQL grounding + batched RAG grounding, `warmup_cross_encoder()`, `BusinessInsightsPage` timer bypass, `ALLOWED_INTERNAL_DB_TARGETS` SSRF isolation, `MultiFernet` fallback, and compose/deploy contracts.
- Complete step-by-step operator cutover guide in `docs/setup/DEPLOYMENT_LIGHTSAIL_AZURE.md`.

---

## 6. Left to the Builder
- Exact helper function names and internal decomposition within `llm_generation_service.py`, `citation_service.py`, `sql_agent.py`, and `deploy/*.sh`.
- Exact Tailwind styling for the Azure endpoint/deployment inputs on `AICredentialsPage.tsx`.
- Exact unit test fixture structure inside the new `tests/` files (provided all `$0` offline assertions and existing test suites pass).
