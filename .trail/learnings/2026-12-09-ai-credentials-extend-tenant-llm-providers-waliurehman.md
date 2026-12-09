---
title: "AI Credentials: extend tenant_llm_providers, default to system keys, scope via contextvar"
author: Waliurehman
date: 2026-12-09
branch: feat/ai-credentials
cost: { minutes: 1, tokens: 1812 }
id: l-9672e62a
scope: repo
status: active
src: agent
---

## Decided
- BYOK lives in ONE table: `tenant_llm_providers` (user_id NULL = organization key, set = personal key). The old backup/dashboard-saas-ui-pre-sync branch had a separate `llm_credentials` table (migration 016); it was not ported, because main already encrypted and routed through tenant_llm_providers and two tables would drift.
- System keys are the default key source on purpose: the product owner wants platform keys to keep working unchanged, and an org or member that adds keys opts in to using them. Migration 025 backfills `own` only for orgs that already had an enabled key, so upgrading never changes routing.
- The org/member a request belongs to travels in a contextvar (`services/llm_scope.py`), set at chat/query/widget entry points and inside the stream generators; `generate_sync` copies the context into its pool thread. This avoided threading user_id through every LLM caller.
- The branch's dark landing page/CSS was brought back on purpose (the owner asked for all of the branch UI), overriding the earlier learning that main had removed it.

## Watch out
- The baseline migration builds tables from current models, so a FRESH database already has 025's columns at revision 024. Backfills in 025 run only when the column was actually added; tests simulate a real pre-025 DB by dropping `llm_key_mode` first.
- `tenant_settings.strict_privacy_mode` and `byok_fallback_to_system` have no DB default, so any INSERT into tenant_settings in a migration must set them explicitly.
- Background title/summary tasks scheduled via sync BackgroundTasks don't inherit the scope, so they use system keys.
- When local `main` has diverged, branch from `origin/main`, and use LF blobs for 3-way merges or every line conflicts (CRLF).
