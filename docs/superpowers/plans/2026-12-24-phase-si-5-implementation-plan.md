# Phase SI-5 Implementation Plan — Live Knowledge Sync & Source ACL Mirroring

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement Phase `SI-5` (`SI-R4`): guarded migration `037`, `KnowledgeSyncOrchestrator` + Celery Beat + 5 `KnowledgeSyncCapableConnector` adapters with deletion/unshare reconciliation, canonical chunk-level source ACLs enforced pre-rerank (`faiss.IDSelectorBatch` + masked `bm25s` + pluggable `PgVectorAclBackend`), auto-`SQ8` quantization (`> 50,000` vectors), Live Sources & ACL UI inside existing pages, and closing `SI-I04`/`SI-I18`.

**Architecture:** Unified Pre-Filtered Retrieval Core (Approach 1) with a modular `backend/services/knowledge_sync/` package and single-generation atomic swaps via `IndexGenerationManager`. Option A pluggable `PgVectorAclBackend` activated by `VECTOR_STORE_BACKEND=pgvector`.

**Tech Stack:** Python 3.10+, FastAPI, SQLAlchemy 2.0, Alembic, Celery, FAISS (`faiss-cpu 1.15.0`), `bm25s`, React 19, TypeScript, Vite, Vitest.

**Spec:** [docs/superpowers/specs/2026-12-24-phase-si-5-design.md](../specs/2026-12-24-phase-si-5-design.md)

## Global Constraints
- Single linear Alembic head: `036_workplace_messaging_channels` → `037_live_knowledge_sync_and_chunk_acls` (guarded with `sa.inspect(bind)` and `sa.true()`/`sa.false()`; direct `op.drop_column`/`op.drop_table` in `downgrade()`).
- Strict source ACL mirroring: **no** Admin/superadmin bypass on synced source ACLs.
- Disconnect (`DELETE /api/knowledge-sync/sources/{source_id}`) purges synced chunks, tombstones documents (`is_deleted=True`), rebuilds index (`full_rebuild=True`), invalidates `TenantIndexCache`, and bumps Redis `doc_epoch`.
- Synced docs (`external_source_id` truthy) with empty/None `acl_principals_json` fail closed (`[]`). Legacy manual uploads (`external_source_id` falsy, `acl_principals_json is None`) default to `["tenant:all", "widget:public"]` (widget visibility remains gated by `WidgetKeyDocument`).
- `KNOWLEDGE_SYNC_WORKERS_ENABLED=false` pauses background sync while keeping query-time ACL filters strictly enforced.
- `FAISS_SQ8_THRESHOLD_VECTORS` defaults to `50000` (`0` disables).
- Zero new top-level sidebar items (`HP2-4.1-B`).

## Review Focus
1. Empty/unknown/malformed `acl_principals_json` on a synced document must authorize zero callers (never `tenant:all`).
2. `2%`-selectivity ACL retrieval (10 authorized out of 500 chunks) must achieve `Recall@5 >= 0.85` with `0%` unauthorized leakage across both FAISS (`IDSelectorBatch`) and `bm25s`.
3. Disconnecting a source or deleting/unsharing an upstream file must immediately remove chunks from SQL, rebuild the generation, invalidate `TenantIndexCache`, and bump `doc_epoch`.
4. Webhook endpoint `POST /api/knowledge-sync/webhooks/{provider}` must fail closed (`401` invalid signature, `403` unconfigured secret).
5. Incremental index updates once active index is `IndexScalarQuantizer` (`SQ8`) must force `full_rebuild=True` to avoid unsupported in-place mutation.

---

### Task 1 (`SI-5.1-A-T01`): Migration `037`, ORM Models & Pydantic Schemas
- **Files:** Create `backend/migrations/versions/037_live_knowledge_sync_and_chunk_acls.py`, `tests/test_si5_migration_037.py`; Modify `backend/models.py`, `backend/schemas.py`.
- [ ] Write migration `037` with `_has_table`/`_has_column` guards adding `knowledge_source_connections`, nullable `documents.{source_connection_id,external_source_id,external_version,acl_principals_json}`, and nullable `document_chunks.acl_principals_json`.
- [ ] Add `KnowledgeSourceConnection` model and columns on `Document` / `DocumentChunk` in `backend/models.py`; add Pydantic schemas in `backend/schemas.py`.
- [ ] Verify single head `037_live_knowledge_sync_and_chunk_acls` and upgrade/re-upgrade/downgrade roundtrip via `tests/test_si5_migration_037.py`.

### Task 2 (`SI-5.1-B-T01`): Canonical Source ACL Normalization
- **Files:** Create `backend/services/knowledge_sync/__init__.py`, `backend/services/knowledge_sync/acl.py`.
- [ ] Implement `normalize_acl_principals`, `effective_document_principals`, `effective_chunk_principals`, `resolve_caller_principals` (strict, no Admin bypass), and `chunk_authorized`.

### Task 3 (`SI-5.1-A-T03`): Five `KnowledgeSyncCapableConnector` Adapters
- **Files:** Create `backend/services/knowledge_sync/adapters/{__init__,base_adapter,google_drive,sharepoint,notion,confluence,s3_source}.py`.
- [ ] Implement `KnowledgeSyncItem`, `KnowledgeSyncBatch`, SSRF URL validation via `oidc_service.validate_fetch_url`, all 5 adapters implementing `KnowledgeSyncCapableConnector` with injectable offline `transport`, and `ADAPTER_REGISTRY` / `get_adapter`.

### Task 4 (`SI-5.1-A-T02`, `SI-5.1-A-T04`): `KnowledgeSyncOrchestrator`, Router & Celery Beat
- **Files:** Create `backend/services/knowledge_sync/orchestrator.py`, `backend/routers/knowledge_sync.py`; Modify `backend/main.py`, `backend/celery_app.py`.
- [ ] Implement `sync_source`, `disconnect_source` (purge + tombstone + rebuild + invalidate + `doc_epoch` bump), `sync_all_due_sources` Celery task, Beat schedule, and mounted FastAPI router with HMAC webhook auth (`401`/`403`).

### Task 5 (`SI-5.1-B-T02`, `SI-5.1-B-T03`): Pre-Filtered ACL Retrieval (`IDSelectorBatch` + Masked `bm25s` + `PgVectorAclBackend`) & Auto-`SQ8`
- **Files:** Create `backend/search/pgvector_backend.py`; Modify `backend/search/bm25_index.py`, `backend/search/generation_manager.py`, `backend/routers/chat.py`, `backend/routers/documents.py`, `backend/services/mcp_service.py`, `backend/services/channels/base.py`, `backend/routers/widget.py`, `backend/services/voice/orchestrator.py`, `backend/services/hybrid_agent_service.py`.
- [ ] Add `allowed_chunk_ids` pre-filter masking to `BM25IndexManager.search()`.
- [ ] Add parameterized `PgVectorAclBackend` behind `VECTOR_STORE_BACKEND=pgvector`.
- [ ] Add `get_faiss_sq8_threshold()` and `maybe_quantize_faiss_index()` to `generation_manager.py`, force `full_rebuild=True` when active index is `IndexScalarQuantizer`, and record `quantization` in `active_generation.json`.
- [ ] Wire `caller_principals` / `current_user` into `retrieve_rag_chunks()` (with `faiss.IDSelectorBatch`) and across all RAG surfaces.

### Task 6 (`SI-5.1-B-T04`): Live Sources & ACL Inspector UI
- **Files:** Modify `src/app/pages/dashboard/UploadDocumentsPage.tsx`, `src/app/pages/dashboard/KnowledgeBasePage.tsx`; Create `src/app/pages/dashboard/__tests__/KnowledgeSyncAndAcls.test.tsx`.
- [ ] Add Live Sources connect/list/sync/disconnect panel in `UploadDocumentsPage.tsx` and ACL principal badges + inspector modal in `KnowledgeBasePage.tsx`.
- [ ] Verify with `npm.cmd run typecheck`, Vitest, and `npm.cmd run build`.

### Task 7 (`SI-5.1-B-T05`): SI-5 Verification Suite, Probe Closure & Docs
- **Files:** Create `tests/test_si5_knowledge_sync_and_acls.py`; Modify `tests/test_si0_baseline_probes.py`, `todo.md`, `CHANGELOG.md`.
- [ ] Run full SI-5 test suite, flip `SI-I04` & `SI-I18` probes to assert closed state, run regressions, run `trail.cmd check --base origin/main`, archive all 9 tasks in `todo.md`, and update `CHANGELOG.md`.
