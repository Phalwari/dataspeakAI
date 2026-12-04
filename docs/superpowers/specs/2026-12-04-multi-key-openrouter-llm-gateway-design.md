# Multi-Key LLM Gateway, OpenRouter Provider & Configurable Order

**Date:** 2026-12-04  
**Status:** Approved  

## Intent & Why
Enable production on AWS Lightsail to rotate across multiple free-tier API keys per provider (Gemini, Groq, OpenRouter) without code edits, keep chat, NL-to-SQL, RAG, and insights resilient when any key or provider hits rate limits, and replace deprecated/unverified model IDs with verified active free-tier models.

## Goals
1. Support multiple keys per provider via comma-separated env vars (`GEMINI_API_KEYS`, `GROQ_API_KEYS`, `OPENROUTER_API_KEYS`) plus singular and `_1.._15` forms, with round-robin rotation and 60s cooldown on `429`/`403`.
2. Add OpenRouter (`https://openrouter.ai/api/v1/chat/completions`) to both `LLMGateway.generate` and `LLMGateway.generate_stream`, plus `get_openrouter_keys()` / `get_openrouter_key()` in `backend/services/multi_llm.py`.
3. Add `LLM_PROVIDER_ORDER` env var (default: `gemini,groq,openrouter`) so provider priority can be changed in `.env.production` without code changes.
4. Update default free-tier model lists (and multimodal default from `gemini-2.5-flash` to `gemini-flash-latest`) and forward all LLM env vars to both `api` and `worker` in `docker-compose.prod.yml` and `.env.example`.

## Non-Goals & Constraints
- **Non-Goals:** No Stripe env forwarding yet; no frontend UI provider-picker changes.
- **Constraints:** Preserve `docker-compose.prod.yml` stateless volume contract (`hf_cache:/home/appuser/.cache/huggingface`) and healthcheck settings (`tests/test_cloud_deployment_configs.py`).

## Approaches Considered
- **Option A (Selected): `Gemini → Groq → OpenRouter` default + `LLM_PROVIDER_ORDER` override.** Maximizes free-tier context/multimodal on Gemini, fast failover on Groq, and protects OpenRouter's 50 RPD/key cap while still allowing reordering via env.
- **Option B (Rejected): `Groq → Gemini → OpenRouter`.** Faster for short prompts, but burns Groq's stricter tokens-per-minute quota first on large RAG prompts.

## Technical Design
- **Model Lists:**
  - `GEMINI_MODELS`: `["gemini-flash-latest", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-flash-lite-latest"]` (`GEMINI_MODEL` override; `generate_multimodal_with_gemini` defaults to `gemini-flash-latest`).
  - `GROQ_MODELS`: `["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b", "llama-3.1-8b-instant"]` (`GROQ_MODEL` override).
  - `OPENROUTER_MODELS`: `["google/gemma-4-31b-it:free", "nvidia/nemotron-3-ultra-550b-a55b:free", "google/gemma-4-26b-a4b-it:free", "openrouter/free"]` (`OPENROUTER_MODEL` override).
- **OpenRouter Headers:** Send `Authorization: Bearer <key>`, `Content-Type: application/json`, `HTTP-Referer` (from `FRONTEND_URL` or `https://dataspeak-ai.vercel.app`), and `X-Title: DataSpeakAI`.
- **Prod Compose Forwarding (`api` & `worker`):** `GEMINI_API_KEY`, `GEMINI_API_KEYS`, `GEMINI_MODEL`, `GROQ_API_KEY`, `GROQ_API_KEYS`, `GROQ_MODEL`, `OPENROUTER_API_KEY`, `OPENROUTER_API_KEYS`, `OPENROUTER_MODEL`, `LLM_PROVIDER_ORDER`.

## Verification
- Unit tests in `tests/test_llm_gateway_openrouter.py` (multi-key harvesting/rotation, `LLM_PROVIDER_ORDER`, 429 failover across all 3 providers, OpenRouter SSE streaming, multimodal default).
- Config tests in `tests/test_cloud_deployment_configs.py`.
- Existing regression suite `tests/test_phase7_sprint7_1_stage1.py`.
