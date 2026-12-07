---
title: Use transaction SET LOCAL timeout for Neon and break outer key loop on LLM timeout
author: Phalwari
date: 2026-12-07
branch: prod_test_pr_sync
touches:
  - src/app/components/ui/dialog.tsx
  - src/app/pages/dashboard/ChatPage.tsx
  - src/app/pages/dashboard/ChatbotWidgetPage.tsx
  - src/app/pages/dashboard/DatabasesPage.tsx
  - src/app/pages/dashboard/KnowledgeBasePage.tsx
  - src/app/utils/permissions.ts
  - src/app/utils/permissions.test.ts
---

## Decided
- Use transaction-scoped SET LOCAL statement_timeout inside PostgreSQL connections (ackend/services/sql_engine.py, ackend/services/sql_agent.py, ackend/services/connection_factory.py) and preserve sslmode=require on decrypted connection_strings in ackend/services/erd_service.py instead of startup options="-c statement_timeout=...".
- Cap LLMGateway.generate and generate_stream (ackend/services/llm_generation_service.py) to 1 timed-out key per provider before breaking the outer provider key loop, with LLM_REQUEST_TIMEOUT=10 and LLM_STREAM_TOTAL_TIMEOUT_SECONDS=35.

## Tried and ruled out
- Passing options="-c statement_timeout=..." in connect_args for non-pooler hosts: Neon serverless endpoints (ep-*.neon.tech) reject statement_timeout as a startup parameter even when "pooler" is absent from the hostname.
- Setting LLM_STREAM_TOTAL_TIMEOUT_SECONDS=18.0 with LLM_REQUEST_TIMEOUT=15.0 and only breaking the inner model loop on Timeout: multiple Gemini keys exhausted the entire 18s stream budget before Groq/OpenRouter could run.

## Watch out
- In the code: ackend/services/erd_service.py (uild_erd_connection_url), ackend/services/sql_engine.py (execute_safe_sql), ackend/services/sql_agent.py (execute_dry_run_rollback), ackend/services/llm_generation_service.py (LLMGateway.generate, LLMGateway.generate_stream).
