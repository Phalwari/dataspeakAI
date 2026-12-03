# NR-4.1-C — Structured Conversational Follow-ups (F-03) Design

**Date:** 2026-12-03  
**Phase / Sprint:** NR2 / Phase NR-4 (`NR-4.1-C`)  
**Scope:** Dashboard Chat (`/api/chat` + `ChatPage.tsx`)

---

## 1. Intent & Why

Currently, multi-turn follow-ups in dashboard chat rely on prose conversation summaries (`Conversation.summary_text`) and a single `prior_database_id` heuristic in `query_router.py`. When an analyst asks *"only Lahore"*, *"compare with the previous quarter"*, or *"same period last year"*, the system has no persisted structured state for active source, approved metric/version, entities, dimensions, filters, date range, timezone, or comparison mode. As a result:
- Filters and date ranges can silently drop or drift across turns.
- Ambiguous follow-ups (*"those two"*, *"same period last year"* with no anchor period) can guess an arbitrary target instead of asking for clarification.
- Failed or concurrent turns risk corrupting conversation assumptions.
- Users cannot see or remove the active assumptions applied to their conversation.

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
- Persist versioned structured context on `Conversation` (`context_state`, `context_version`) and snapshot each turn's `interpreted_context` on assistant `Message.metadata_json`.
- Resolve follow-up deltas using a **Hybrid** pipeline: deterministic rules first (zero latency, offline-testable) with a compact `LLMGateway` JSON fallback for complex paraphrases.
- Commit context updates **only** after a resolved execution, using optimistic CAS (`context_version`) checks so concurrent turns or failed/ambiguous turns never corrupt committed state.
- Revalidate database access (`UserDatabaseAccess`), approved glossary metrics (`GlossaryTerm.status == "approved"`), and cached schema columns before every execution.
- Surface active context chips (individual chip removal + **Reset** button) and clickable clarification option pills in `ChatPage.tsx`.

### Non-Goals
- Public standalone widget (`/api/widget/chat`) visitor context is out of scope for this sprint to keep anonymous visitor isolation boundaries separate.
- Migrating unreliable historical prose summaries into authoritative structured filters (existing conversations start with `context_state = None`, `context_version = 0`).

### Anti-Goals
- Never allow stale context to bypass current `UserDatabaseAccess` or `GlossaryTerm` approval status.
- Never silently pick an arbitrary database or date range when a follow-up is genuinely ambiguous.

## 3. Approaches Considered

1. **Hybrid: Deterministic parser first, compact `LLMGateway` JSON fallback (Chosen)**
   - *Trade-offs:* Fast, deterministic, offline-testable for core analyst patterns (resets, source switches, date/period shifts, `only X`, `those two`, ambiguity gates) while still handling free-form paraphrases via a bounded `LLMGateway` JSON call that degrades cleanly offline.
2. **Deterministic-only parser**
   - *Trade-offs:* Zero LLM cost/latency, but misses natural-language paraphrases (*"narrow that down to our northern branch"*).
3. **LLM-first extractor on every turn**
   - *Trade-offs:* Best arbitrary phrasing coverage, but adds an extra LLM round-trip, token cost, and latency to every chat turn.

## 4. Architecture & Contracts

### Data Model & Migration (`022_structured_conversation_context.py`)
- `Conversation.context_state`: `JSON`, nullable. Stores:
  `source_mode`, `database_id`, `database_name`, `metric` (`id`, `name`, `version`, `status`), `entities`, `dimensions`, `filters` (`field`, `op`, `value`), `date_range` (`start`, `end`, `label`), `timezone`, `comparison` (`type`, `label`).
- `Conversation.context_version`: `Integer`, non-null, default `0`.
- `Message.metadata_json`: Stores `interpreted_context`, `context_version`, `context_conflict`, and `revalidation_notices`.

### API Contracts (`backend/routers/chat.py`, `backend/schemas.py`)
- `ChatRequest`: adds `expected_context_version: Optional[int] = None`.
- `ChatResponse` & SSE `done` frame: adds `context_state`, `context_version`, `interpreted_context`, `context_conflict`, `clarification_needed`, `clarification_options`, `revalidation_notices`.
- `GET /api/chat/conversations/{id}`: returns `context_state` and `context_version`.
- `PATCH /api/chat/conversations/{id}/context`: updates or removes a specific chip (`remove_field`, `remove_key`, or `context_state`) with CAS `expected_context_version` check (`409 Conflict` on mismatch).
- `DELETE /api/chat/conversations/{id}/context`: resets `context_state = None` and increments `context_version`.

## 5. Verification
- Backend suite (`tests/test_structured_followups.py`): multi-turn SQL follow-ups, ambiguity clarification gates, topic reset & SQL/RAG switches, pre-execution revalidation (revoked DB access, retired metric), failed SQL non-mutation, optimistic CAS conflict, and `PATCH`/`DELETE` context endpoints with RBAC/tenant isolation.
- Frontend suite (`src/app/pages/dashboard/ChatPage.test.tsx`): active context chip rendering, single chip removal, reset button, and clarification option pill click.
- Regression & build: `alembic heads`, existing streaming/memory/evidence backend tests, `backend/tests`, `npm test`, `npm run build`, and `trail check`.
