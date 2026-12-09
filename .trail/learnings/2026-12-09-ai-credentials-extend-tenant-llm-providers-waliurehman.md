---
title: "AI Credentials: extend tenant_llm_providers, default to system keys, scope via contextvar"
author: Waliurehman
date: 2026-12-09
branch: feat/ai-credentials
cost: { minutes: 53, tokens: 277989 }
id: l-9672e62a
scope: repo
status: active
src: agent
touches:
  - backend/requirements.txt
  - ".github/workflows/ci-cd.yml"
  - CHANGELOG.md
  - ".agents/ai-credentials-pr/pr_description.md"
  - ".agents/ai-credentials-visual-check/ai-credentials-dark.png"
  - ".agents/ai-credentials-visual-check/ai-credentials-light.png"
  - ".agents/ai-credentials-visual-check/ai-credentials-usage-dark.png"
  - ".agents/ai-credentials-visual-check/ai-credentials-usage-light.png"
  - ".agents/ai-credentials-visual-check/chat-dark.png"
  - ".agents/ai-credentials-visual-check/chat-light.png"
---

## Decided
- BYOK lives in ONE table: `tenant_llm_providers` (user_id NULL = organization key, set = personal key). The old backup/dashboard-saas-ui-pre-sync branch had a separate `llm_credentials` table (migration 016); it was not ported, because main already encrypted and routed through tenant_llm_providers and two tables would drift.
- System keys are the default key source on purpose: the product owner wants platform keys to keep working unchanged, and an org or member that adds keys opts in to using them. Migration 025 backfills `own` only for orgs that already had an enabled key, so upgrading never changes routing.
- The org/member a request belongs to travels in a contextvar (`services/llm_scope.py`), set at chat/query/widget entry points and inside the stream generators; `generate_sync` copies the context into its pool thread. This avoided threading user_id through every LLM caller.
- The branch's dark landing page/CSS was brought back on purpose (the owner asked for all of the branch UI), overriding the earlier learning that main had removed it.
- AI Credentials lets customers add only Gemini, Groq and OpenRouter for now, at the product owner's request. Validation code for the other providers stays in place so each can be re-enabled by adding it back to the list once it is tested end to end. The older tenant llm-config API keeps its wider provider list, so keys saved there keep working.
- A customer's own Gemini key (personal or organization) tries the fast models first and, on a timeout or a per-model 429, moves to the next model on the same key, bounded by a separate budget. The product owner wants "the system picks the fast model, and if it's unavailable goes to the next". Before this, an own key started on the slowest model and a single timeout ended the attempt, so on a slow Gemini day every own-key request failed after ~11 s.
- The system key pool keeps breaking on timeout (Phalwari's stream-budget learning still holds there: many system keys x models would exhaust the budget). A single customer key cannot, so the BYOK path gets its own budget instead.
- A slow model is not the key's fault: BYOK timeouts do not put the key on cooldown.
- A global autouse fixture in the test conftest clears the LLM request scope before and after every test. Route handlers (chat, query, widget, chat streams) bind the organization/member with set_llm_scope; in production each request has its own context, but many tests call chat_endpoint / process_widget_chat directly in the test's own context, so the scope stayed bound for every later test.

## Watch out
- The baseline migration builds tables from current models, so a FRESH database already has 025's columns at revision 024. Backfills in 025 run only when the column was actually added; tests simulate a real pre-025 DB by dropping `llm_key_mode` first.
- `tenant_settings.strict_privacy_mode` and `byok_fallback_to_system` have no DB default, so any INSERT into tenant_settings in a migration must set them explicitly.
- Background title/summary tasks scheduled via sync BackgroundTasks don't inherit the scope, so they use system keys.
- When local `main` has diverged, branch from `origin/main`, and use LF blobs for 3-way merges or every line conflicts (CRLF).
- A local SQLite database that ran the old backup/dashboard-saas-ui-pre-sync branch carries two alembic heads (main's 022 plus the branch-only `016_llm_byok_credentials`). On this code, login then fails with "no such column: users.llm_key_mode" / "tenants.status", because main's 023-025 never ran on it. Repair (back up first): `alembic stamp --purge 022_structured_conversation_context`, then `alembic upgrade head`; main's migrations are guarded, so this succeeded on a copy. Keys stored in the old `llm_credentials` table are not carried over and must be re-added on the AI Credentials page.
- An own Gemini key with no model chosen gets a single model attempt (~10 s timeout), while the system path tries several Gemini models; on a slow Gemini day own keys time out and fall to the next key source.

In the code: backend/services/byok_service.py (SUPPORTED_PROVIDERS), backend/schemas.py (ALLOWED_BYOK_PROVIDERS, shared with the legacy routes), LLMGateway.generate_with_byok_provider.
- In the stream path, moving to the next model is allowed only before the first token is sent; otherwise text would be repeated.

In the code: backend/services/llm_generation_service.py (_byok_gemini_models, _byok_model_budget, _generate_gemini byok=True, generate_stream is_byok branch); env LLM_BYOK_MODEL_BUDGET_SECONDS (default 25); tests in tests/test_ai_credentials.py (-k "byok_gemini or system_gemini").
- Gemini answers a wrong or revoked key with HTTP 400 and reason API_KEY_INVALID ("API key not valid"), not 401/403 like Groq and OpenRouter. Code that maps only 401/403 to "key rejected" shows users a raw "HTTP 400" for a bad Gemini key, so the error body has to be checked too. Found while adding a fake Gemini key in a real browser run.

In the code: backend/routers/ai_credentials.py (_provider_error), test tests/test_ai_credentials.py::test_api_gemini_invalid_key_400_reads_as_rejected.
- The Frontend CI job runs `npm run typecheck` (`tsc --noEmit`) before tests and build. `npm run build` (Vite) strips types without checking them, so a file can build locally and still fail CI. Run `npm run typecheck` locally before pushing frontend changes.
- Mapping over `as const` tuple arrays with a destructured callback (`rows.map(([label, value]) => ...)`) fails tsc ("readonly ... cannot be assigned to the mutable type"). Index the row instead (`row[0]`, `row[1]`).

In the code: .github/workflows/ci-cd.yml (Frontend CI steps), package.json "typecheck", src/app/components/landing/ProductScenes.tsx.
- Symptom: test_llm_privacy_routing::test_strict_privacy_routes_groq_cloudflare_sambanova_only failed only in the full CI run (Gemini called despite LLM_STRICT_PRIVACY_MODE=true): the leaked tenant's strict_privacy_mode=False overrode the env flag. It passed alone and in per-file runs. Reproduce with `pytest tests/test_prod_qa_v111_fixes.py tests/test_llm_privacy_routing.py`.
- Per-file local runs cannot catch cross-test leaks; only a single-process run in CI order does.

In the code: tests/conftest.py (_isolate_llm_scope), backend/services/llm_scope.py, _resolve_ai_credentials in backend/services/llm_generation_service.py.
