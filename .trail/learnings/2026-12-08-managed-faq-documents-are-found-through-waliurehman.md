---
title: "Managed FAQ documents are found through knowledge gap references, never by file name, and the internal one can never be published to a widget"
author: Waliurehman
date: 2026-12-08
branch: feat/fe2
cost: { minutes: 26, tokens: 82739 }
id: l-781d4c19
scope: repo
status: active
replaces: l-1d7eefd4
src: agent
touches:
  - CHANGELOG.md
  - tests/test_prod_smoke_fixes.py
  - tests/test_redis_live_integration.py
  - backend/routers/api_keys.py
  - backend/routers/documents.py
---

## Decided
- Resolving a knowledge gap appends to a per-tenant managed FAQ Document (Verified_Support_FAQ.md public / Verified_Internal_FAQ.md internal) created directly, never via the upload endpoint, because upload auto-binds every new document to every enabled widget key.
- A managed FAQ is identified as a document with the FAQ name that some KnowledgeGap.resolved_document_id points to. Looking it up by name alone let a user-uploaded file with the same name (already auto-published to widgets) receive internal-only answers — a leak.
- The managed internal FAQ is rejected (400) by the widget document assignment endpoint; new widget keys get the managed public FAQ bound at creation (otherwise public answers silently skip new sites).
- One per-tenant lock covers both FAQs and resolve re-checks gap.status after acquiring it, so two concurrent resolves of the same gap (even with different visibilities) cannot both publish.
- The FAQ is re-indexed synchronously in the resolve request: the phase gate is "the very next question retrieves the answer", and a background job races that turn.
- The staff-written answer is published as written; only the copy on the knowledge_gaps row is PII-masked.
- Capture hooks open a Session bound to the request session's engine (bind=db.get_bind()), so tests stay on their isolated engine.

## Watch out
- retrieve_rag_chunks hits carry document_id under hit["metadata"]["document_id"]; a top-level lookup returns 0 and makes "not reachable" assertions pass vacuously.
- Run the backend suite from the repo root: tests/test_prod_smoke_fixes.py and tests/test_redis_live_integration.py resolve repo-root-relative paths and fail from backend/.

In the code: backend/services/knowledge_gap_service.py (managed_faq_document, resolve_gap_to_kb, bind_public_faq_to_widget_key, is_managed_internal_faq, schedule_gap_capture), backend/routers/api_keys.py (create_widget_key, assign_widget_key_documents), backend/routers/documents.py (upload_document auto-publish), tests/test_fe2_knowledge_gap_loop.py.
