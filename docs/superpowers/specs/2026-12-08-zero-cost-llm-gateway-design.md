# Zero-Cost Production LLM Gateway & Multi-Provider BYOK Design

**Date:** 2026-12-08
**Status:** Approved (M1 Ready for Implementation; M2–M5 Planned)
**Target:** `Phalwari/dataspeakAI` (`backend/services/llm_generation_service.py`, `backend/services/llm_metrics.py`, `backend/services/crypto_service.py`, `backend/models.py`, `backend/routers/tenants.py`, `backend/routers/widget.py`, `backend/services/llm_cache_service.py`, `src/app/pages/dashboard/SettingsPage.tsx`)

---

## 1. Goals & Non-Goals

### Goals
1. **Operate DataSpeakAI's LLM layer at $0/month in production** by expanding `LLMGateway` with a declarative OpenAI-compatible multi-provider failover chain across verified free-tier providers.
2. **Stop wasting scarce reasoning quota on cheap background tasks** via deterministic `purpose -> task_tier` model routing (`fast_lightweight`, `reasoning_heavy`, `multimodal`).
3. **Protect B2B tenant data** with `strict_privacy_mode` (global and per-tenant), excluding unpaid free-tier providers that train on API inputs and failing closed if no non-training provider is available.
4. **Support Multi-Provider Tenant Bring-Your-Own-Key (BYOK)** via an ordered `tenant_llm_providers` table, encrypted at rest with a dedicated `DATA_ENCRYPTION_KEY`/`ENCRYPTION_KEY` decoupled from JWT `SECRET_KEY`.
5. **Eliminate redundant LLM calls** with a tenant-isolated Redis response cache (with safe no-op fallback when Redis is unavailable) for public widget FAQ queries and repeated intent-routing prompts.

### Non-Goals
- Paid token billing or metered LLM markup (handled separately by `billing_service.py` / `usage_ledger_service.py`).
- Modifying existing `GEMINI_MODELS` to re-introduce deprecated `gemini-2.0-flash` or `gemini-2.5-flash` (which return HTTP 404).

---

## 2. Live-Verified Free-Tier Provider Matrix

| Provider | Free Tier | Key Limits | Active Model IDs | Trains on Free Tier? | Role in Failover |
|---|---|---|---|---|---|
| **Groq** | Yes (no card) | `llama-3.1-8b-instant`: 14,400 RPD, 30 RPM, 6k TPM, 500k TPD; `llama-3.3-70b-versatile`: 1,000 RPD, 30 RPM, 12k TPM; `openai/gpt-oss-120b`/`20b`: 1,000 RPD, 8k TPM (org-wide) | `openai/gpt-oss-120b`, `llama-3.3-70b-versatile`, `openai/gpt-oss-20b`, `llama-3.1-8b-instant` | No | Primary `fast_lightweight` & non-training `reasoning_heavy` workhorse |
| **Cloudflare Workers AI** | Yes (hard cap) | 10,000 Neurons/day (resets 00:00 UTC); OpenAI-compat `/ai/v1/chat/completions` | `@cf/openai/gpt-oss-120b`, `@cf/meta/llama-3.3-70b-instruct-fp8-fast`, `@cf/meta/llama-3.1-8b-instruct-fast` | No | Non-training edge failover after Groq |
| **Google Gemini (AI Studio)** | Yes | Shared RPM/RPD per **GCP project** (not per API key) | `gemini-flash-latest`, `gemini-3.6-flash`, `gemini-3.5-flash`, `gemini-flash-lite-latest` | Yes | Default `reasoning_heavy` & `multimodal` (excluded in `strict_privacy_mode`) |
| **OpenRouter (`:free`)** | Limited | 50 RPD ($0 lifetime spend) / 1,000 RPD ($10+ lifetime credits), 20 RPM; negative balance returns `402` | `google/gemma-4-31b-it:free`, `nvidia/nemotron-3-ultra-550b-a55b:free`, `google/gemma-4-26b-a4b-it:free`, `openrouter/free` | Yes (unless ZDR) | Secondary fallback (excluded in `strict_privacy_mode`) |
| **SambaNova Cloud** | Tiny cap | 20 RPD, 20 RPM, 200k TPD without card | `gpt-oss-120b`, `gemma-4-31B-it` | No | Emergency non-training overflow |
| **Mistral (Free Mode)** | Restricted | ~1 RPS baseline; frequent HTTP `402` without billing | `mistral-small-latest`, `open-mistral-nemo` | Yes | Last-resort cloud fallback (excluded in `strict_privacy_mode`) |
| **Ollama** | Local | Bound by local host resources | `OLLAMA_MODEL` (`llama3`) | No | Local self-hosted fallback |

---

## 3. Phased Architecture (Milestones 1–5)

### Milestone 1: Generic OpenAI-Compatible Provider Registry & Multi-Provider Failover
- Replace hardcoded `if provider_name == "openrouter"` branches in `backend/services/llm_generation_service.py` with a frozen `ProviderSpec` dataclass and `OPENAI_COMPAT_PROVIDERS` registry.
- Default failover order: `gemini -> groq -> cloudflare -> openrouter -> sambanova -> mistral -> ollama`.
- Add `QUOTA_STATUS_CODES = {402, 403, 429}` so HTTP `402` (OpenRouter negative balance / Mistral billing wall) triggers 60s `_key_cooldowns` quarantine and instant failover.
- Record 5xx/404 and quota errors in `llm_metrics` consistently across both `generate()` and `generate_stream()`.
- Keep `_resolve_vision_provider_order()` scoped to `VISION_PROVIDERS = ("gemini", "groq", "openrouter")`.
- Document Gemini's single-GCP-project shared-quota caveat and add `GEMINI_SHARED_PROJECT_KEYS` (`true`/`1`) fast-fail so a `429` on one Gemini key quarantines sibling keys in the same project immediately instead of burning latency.

### Milestone 2: Purpose-Based Model Routing
- Map all 16+ caller `purpose=` strings (`conversation_title`, `conversation_summary`, `intent_classification`/`intent_routing`, `rag_query_rewrite`, `context_resolution`, `widget_chat`, `nl_to_sql`, `mongo_query`, `sql_synthesis`, `sql_summary`, `rag_synthesis`, `rag_chat`, `hybrid_chat`, `hybrid_react`, `document_search`, `ai_insights`, `ocr`) to `fast_lightweight`, `reasoning_heavy`, or `multimodal`.
- Route `fast_lightweight` via `LLM_FAST_PROVIDER_ORDER` (default `groq,cloudflare,gemini,sambanova,openrouter,mistral`) using `fast_models`, preserving Gemini and 70B/120B models for `reasoning_heavy`.
- Track `requests_by_tier` in `LLMMetrics`.

### Milestone 3: Privacy-Aware Provider Routing (`strict_privacy_mode`)
- Add global `LLM_STRICT_PRIVACY_MODE` env var and per-tenant `tenant_settings.strict_privacy_mode` flag.
- When active, exclude all system free-tier training providers (`gemini`, `mistral`, `openrouter`) across both text and vision (`generate_multimodal_vision`) paths, routing strictly to `Tenant BYOK -> groq -> cloudflare -> sambanova -> ollama` and **failing closed** if none succeed.

### Milestone 4: Crypto Hardening & Multi-Provider Tenant BYOK
- **Crypto prerequisite (`backend/services/crypto_service.py`)**: Prioritize `DATA_ENCRYPTION_KEY` then `ENCRYPTION_KEY` over `SECRET_KEY`, with `MultiFernet` decryption fallback to `SECRET_KEY` for legacy ciphertexts.
- **Schema & Alembic Migration `023_tenant_llm_byok_and_privacy.py`**:
  - Add `strict_privacy_mode` (`Boolean`, default `False`) and `byok_fallback_to_system` (`Boolean`, default `False`) to `tenant_settings`.
  - Create `tenant_llm_providers` table (`id`, `tenant_id`, `provider`, `label`, `api_key_encrypted`, `base_url`, `model`, `priority`, `is_enabled`, `created_at`, `updated_at`) for ordered multi-provider BYOK failover per tenant.
- **Backend & UI**:
  - `backend/services/tenant_llm_config_service.py` (60s in-process TTL cache for decrypted runtime config; never stores plaintext keys in Redis).
  - Tenant-admin CRUD + connection-test endpoints in `backend/routers/tenants.py` with SSRF validation on custom `base_url` and `AuditLog` entries.
  - `LLMGateway` evaluates the tenant's `tenant_llm_providers` chain in `priority` order before system pools, failing closed when `byok_fallback_to_system=False`.
  - Add `"AI & Privacy"` tab in `src/app/pages/dashboard/SettingsPage.tsx`.

### Milestone 5: Redis Response Caching, Deployment Config & Mocked Test Suite
- Create `backend/services/llm_cache_service.py` using `REDIS_URL` (supporting `rediss://` TLS) with safe no-op fallback on connection error/unset URL.
- Cache normalized public widget FAQ responses (`backend/routers/widget.py`, `allow_sql=False`, stateless turn) keyed by `t:{tenant_id}:e:{doc_epoch}:widget:{sha256}` with O(1) `INCR` epoch invalidation in `backend/routers/documents.py`.
- Cache deterministic `intent_classification` decisions in `backend/services/query_router.py`.
- Update `.env.example`, `backend/.env.example`, and `render.yaml`, and verify all milestones with 100% mocked offline `pytest` suites.
