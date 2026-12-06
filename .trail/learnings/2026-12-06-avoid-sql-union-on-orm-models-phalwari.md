---
title: Avoid SQL UNION on ORM models with JSON columns on PostgreSQL
author: Phalwari
date: 2026-12-06
branch: trail_main_branch_sync
touches:
  - ".env.example"
  - backend/routers/chat.py
  - backend/routers/databases.py
  - backend/services/guardrail_service.py
  - backend/services/llm_generation_service.py
  - docker-compose.prod.yml
  - src/app/components/EvidenceInspector.tsx
  - src/app/pages/dashboard/ChatPage.tsx
  - src/app/components/EvidenceInspector.test.tsx
  - tests/test_prod_qa_fixes.py
---

## Decided
- Use sqlalchemy.or_() filters instead of .union() in list_conversations (ackend/routers/chat.py).
- Cool down timed-out keys and reak out of the model loop in LLMGateway.generate_stream (ackend/services/llm_generation_service.py) just like generate, with a 15s default LLM_REQUEST_TIMEOUT so dead primary keys fail over to secondary providers before ReAct or proxy timeouts.

## Tried and ruled out
- SQLAlchemy .union() across owned_query, shared_query, and unowned_query: works on SQLite but throws 500 on PostgreSQL because models.Conversation.context_state is a JSON column and PostgreSQL lacks an equality operator for UNION deduplication.

## Watch out
- Never use SQL UNION (without ALL) on ORM models containing JSON columns (Conversation, DatabaseConnection, etc.) when targeting PostgreSQL.
- In the code: ackend/routers/chat.py (list_conversations), ackend/services/llm_generation_service.py (LLMGateway.generate_stream).
