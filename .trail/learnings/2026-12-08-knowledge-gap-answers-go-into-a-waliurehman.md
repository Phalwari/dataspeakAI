---
title: Knowledge gap answers go into a managed FAQ that bypasses upload auto-publish and is indexed synchronously
author: Waliurehman
date: 2026-12-08
branch: feat/fe2
cost: { minutes: 42, tokens: 250768 }
id: l-1d7eefd4
scope: repo
status: active
src: agent
touches:
  - backend/services/knowledge_gap_service.py
  - backend/routers/knowledge_gaps.py
  - tests/test_fe2_knowledge_gap_loop.py
  - src/app/pages/dashboard/knowledgeGaps.ts
  - src/app/pages/dashboard/components/KnowledgeGapsPanel.tsx
  - src/app/pages/dashboard/KnowledgeGapsPanel.test.tsx
  - backend/routers/documents.py
  - backend/routers/chat.py
  - todo.md
---

## Decided
- Resolving a knowledge gap appends to a per-tenant managed FAQ Document (Verified_Support_FAQ.md public / Verified_Internal_FAQ.md internal) created directly, never via the upload endpoint: upload auto-binds every new document to every enabled widget key, which would leak internal-only answers to the public widget. Widget exposure is controlled only by WidgetKeyDocument rows; an empty allow-list fails closed.
- The FAQ is re-indexed synchronously inside the resolve request (process_document on the request session) rather than via Celery/BackgroundTasks, because the phase gate is "the very next question retrieves the answer" and a background job races that turn. FAQ files are tiny, so latency is acceptable.
- The staff-written answer is published to the FAQ as written (it may contain intentional contact emails/phones); only the copy stored on the knowledge_gaps row is PII-masked, so the table stays PII-free.
- Capture hooks open a fresh Session bound to the request session's engine (bind=db.get_bind()), not SessionLocal: identical in production, and it keeps tests on their isolated in-memory engine.

## Watch out
- retrieve_rag_chunks hits carry document_id under hit["metadata"]["document_id"], not at the top level; a top-level lookup silently returns 0 and makes "not reachable" assertions pass vacuously.
- Tests that run process_document should chdir to tmp_path: uploads/, vector_store/ and storage paths are relative and tenant ids restart at 1 in each isolated DB.

In the code: backend/services/knowledge_gap_service.py (resolve_gap_to_kb, schedule_gap_capture, run_capture_in_new_session), backend/routers/documents.py (upload_document auto-publish, process_document), backend/routers/chat.py (retrieve_rag_chunks), tests/test_fe2_knowledge_gap_loop.py.
