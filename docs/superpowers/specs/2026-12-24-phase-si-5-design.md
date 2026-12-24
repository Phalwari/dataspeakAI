# Phase SI-5 Design Spec — Live Knowledge Sync (Zero-Upload RAG) & Source ACL Mirroring

**Date:** 2026-12-24  
**Release / Phase:** `SI-R4` / Phase `SI-5` (`SI-5.1-A`, `SI-5.1-B`)  
**Source Pathway:** [docs/strategic_integrations_expansion_pathway.md](../../strategic_integrations_expansion_pathway.md#phase-si-5) (§10)  
**Baseline:** `01196ae` (`origin/main`, PR #135; Alembic head `036_workplace_messaging_channels`; next migration `037_live_knowledge_sync_and_chunk_acls`)  
**Issues Addressed:** `SI-I04`, `SI-I10`, `SI-I18`  
**Status:** Approved (2026-12-24) — Ready for Implementation Planning & Execution

---

## 1. Intent & Why

DataSpeakAI's Hybrid RAG currently requires manual document uploads and applies only coarse tenant-level visibility plus `publish_to_widgets`. That creates two enterprise blockers:

1. **Stale knowledge (`SI-I10`):** HR policies, SOPs, runbooks, and pricing sheets living in Google Drive, Microsoft SharePoint/OneDrive, Notion, Confluence, or Amazon S3 drift out of sync with the indexed knowledge base.
2. **Source ACL leakage & filter starvation (`SI-I04`, `SI-I18`):** Syncing restricted enterprise docs without mirrored user/group ACLs risks exposing confidential chunks across employees. Conversely, Python post-filtering top-40 unfiltered FAISS hits starves to `0` results when a user is authorized for `< 2–5%` of documents, while unquantized `IndexFlatL2` vectors risk OOM past `50,000` vectors on the `4 GB` Lightsail envelope.

Phase `SI-5` solves both with an incremental delta-sync engine (`KnowledgeSyncOrchestrator`), 5 `KnowledgeSyncCapableConnector` adapters, deletion/unshare reconciliation with immediate `doc_epoch` & `TenantIndexCache` invalidation, canonical chunk-level ACL filtering pushed **pre-rerank** via `faiss.IDSelectorBatch` + masked `bm25s` (+ pluggable `PgVectorAclBackend`), and automatic `IndexScalarQuantizer` (`SQ8`) compression above `50,000` vectors.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- Complete all 9 Phase `SI-5` tasks mapped in `todo.md` (`SI-5.1-A-T01`..`T04`, `SI-5.1-B-T01`..`T05`).
- Single linear Alembic migration `037_live_knowledge_sync_and_chunk_acls` passing upgrade, idempotent re-upgrade, and downgrade roundtrip on SQLite.
- `0%` unauthorized chunk exposure across Dashboard Chat, Document Search (`POST /api/documents/search`), MCP (`search_hybrid_rag`), and Slack/Teams channels.
- `Recall@5 >= 0.85` at `2%` ACL selectivity via `faiss.IDSelectorBatch` + masked `bm25s`.
- Auto-`SQ8` quantization footprint `<= 30%` of `IndexFlatL2` when `ntotal > FAISS_SQ8_THRESHOLD_VECTORS` (default `50000`, `0` disables).
- Upstream deletions and unshares purge `Document`/`DocumentChunk` rows, atomically swap the index generation, invalidate `TenantIndexCache`, and bump Redis `doc_epoch` within `1` delta cycle.
- All tests and acceptance criteria pass offline in `$0` CI (no live SaaS credentials required).
- Zero new top-level sidebar items (preserve `HP2-4.1-B` Focused/All toggle).

### Non-Goals
- Live interactive OAuth browser redirects to Google/Microsoft/Notion/Atlassian inside CI or automated tests.
- Changing `docker-compose.prod.yml` `4 GB` Lightsail memory limits (`api` 1536m, `worker` 1100m, `postgres` 512m, `redis` 300m `volatile-lru`).
- Adding a persisted `scim_groups` / `scim_group_members` table in `037` (not required; existing SCIM sync maps group `displayName` to `User.role` via `group_role_mapping`).
- Rewriting manual document upload, `documents._process_document()`, or `IndexGenerationManager`'s single-generation atomic swap model.

### Anti-Goals
- **Fail-open synced ACLs:** Empty, null, or malformed `acl_principals_json` on a synced document (`external_source_id IS NOT NULL`) must **never** default to `tenant:all`.
- **Top-40 post-filtering:** Never retrieve top-40 unfiltered FAISS/BM25 hits and filter ACLs afterward in Python.
- **Pickle deserialization:** Keep `bm25s` mmap lexical indexing pickle-free.
- **Disconnecting a Live Source (`DELETE /api/knowledge-sync/sources/{source_id}` — user-approved):** Purges all `DocumentChunk` rows and tombstones (`is_deleted = True`) all `Document` rows linked to `source_connection_id`, deletes the `KnowledgeSourceConnection`, rebuilds the tenant index (`full_rebuild=True`), invalidates `TenantIndexCache`, and bumps Redis `doc_epoch`.
- **Tenant `Admin` / `superadmin` vs. synced source ACLs (approved default):** Strictly mirror source ACLs with **no admin bypass**, so confidential HR/finance documents restricted to `user:hr@acme.com` remain hidden even from tenant admins.
- **Widget publication nuance:** Verified `models.Document` has no `publish_to_widgets` column (widget publication is governed by `WidgetKeyDocument` + `allowed_document_ids`). Legacy manual uploads (`external_source_id IS NULL`, `acl_principals_json IS NULL`) return `["tenant:all", "widget:public"]` from `effective_document_principals(doc)` so existing `WidgetKeyDocument`-governed flows keep working unchanged; synced docs (`external_source_id IS NOT NULL`) strictly require explicit `"widget:public"` in `acl_principals_json` and fail closed (`[]`) when empty/None.
- **Cache invalidation:** `TenantIndexCache.invalidate_tenant(tenant_id)` already exists in `backend/search/index_cache.py:L131` and is reused directly.

---

## 3. Constraints & Preserved Trail Learnings

- **Linear Alembic head:** `036_workplace_messaging_channels` → `037_live_knowledge_sync_and_chunk_acls`. Guard every table/column addition with `sa.inspect(bind)` `has_table` / `has_column` checks and `sa.true()` / `sa.false()` boolean defaults. Downgrade uses direct `op.drop_column` / `op.drop_table` (matching migration `036` to avoid SQLite FK reflection errors on batch rebuild).
- **Verified FAISS runtime (`faiss-cpu` `1.15.0`):** Confirmed `faiss.IndexScalarQuantizer(d, faiss.ScalarQuantizer.QT_8bit)` supports `faiss.SearchParameters(sel=faiss.IDSelectorBatch(np.array(ids, dtype=np.int64)))` natively.
- **RAG hit shape invariant:** `retrieve_rag_chunks()` must continue returning `document_id` under `hit["metadata"]["document_id"]`.
- **Feature flags:**
  - `KNOWLEDGE_SYNC_WORKERS_ENABLED` (default `true`): setting `false` pauses background delta sync while **keeping query-time ACL filters strictly enforced**.
  - `FAISS_SQ8_THRESHOLD_VECTORS` (default `50000`): setting `0` disables automatic `SQ8` compression.
  - `VECTOR_STORE_BACKEND` (default `faiss`): setting `pgvector` activates the pluggable `PgVectorAclBackend`.

---

## 4. Approaches Considered

| Approach | Summary | Tradeoffs | Decision |
|---|---|---|---|
| **Approach 1 — Unified Pre-Filtered Retrieval Core + Modular `knowledge_sync` Package** | Single atomic FAISS+`bm25s` generation per `(tenant, model)`, SQL-resolved authorized chunk IDs passed into `faiss.IDSelectorBatch` and masked `bm25s`, pluggable `PgVectorAclBackend` (Option A), auto-`SQ8`, and `backend/services/knowledge_sync/` package. | Preserves `IndexGenerationManager`'s atomic swap and `4 GB` RAM budget; eliminates `2%`-selectivity starvation cleanly. | **Selected** |
| **Approach 2 — Per-Principal Sharded FAISS Sub-Indexes** | Separate FAISS/BM25 sub-index per user/group ACL principal. | Avoids runtime selector masks, but explodes index count and RAM on multi-group ACLs and breaks single-generation atomic swaps. | Rejected |
| **Approach 3 — Over-Fetch (`k=2000`) + Python Post-Filter** | Keep current over-fetch pattern in `chat.py` and filter ACLs in Python afterward. | Minimal code change, but violates `SI-I18` and still starves or degrades latency at `2%` selectivity past a few thousand chunks. | Rejected |

**`pgvector` scope decision (Option A):** Ship a pluggable `PgVectorAclBackend` (`backend/search/pgvector_backend.py`) behind `VECTOR_STORE_BACKEND=pgvector` that builds and executes parameterized SQL (`WHERE tenant_id = :tenant_id AND acl_principals && :principals` with `pgvector` HNSW `<=>`), verified with SQL-contract and mock tests in `$0` SQLite CI while keeping FAISS `IDSelectorBatch` + masked `bm25s` as the default production path.

---

## 5. Component Design

### 5.1 Migration `037_live_knowledge_sync_and_chunk_acls`, Models & Schemas (`SI-5.1-A-T01`)

**New table: `knowledge_source_connections`** (ORM model `KnowledgeSourceConnection` in `backend/models.py`):
- `id`: Integer PK autoincrement
- `tenant_id`: Integer FK `tenants.id` (`ON DELETE CASCADE`), not null, indexed
- `provider`: String(32), not null (`google_drive`, `sharepoint`, `notion`, `confluence`, `s3`)
- `display_name`: String(128), not null
- `external_workspace_id`: String(255), nullable
- `encrypted_credentials_json`: Text, nullable (Fernet via `crypto.encrypt_password` / `decrypt_password`)
- `config_json`: JSON, nullable (provider-specific settings: folder IDs, site/drive ID, root page/space key, S3 bucket/prefix, base URL)
- `delta_cursor`: JSON, nullable
- `sync_status`: String(32), not null, `server_default="idle"` (`idle`, `syncing`, `error`, `paused`)
- `last_synced_at`: DateTime, nullable
- `last_error`: Text, nullable
- `documents_synced_count`: Integer, not null, `server_default="0"`
- `enabled`: Boolean, not null, `server_default=sa.true()`
- `created_by_user_id`: Integer FK `users.id` (`ON DELETE SET NULL`), nullable
- `created_at`: DateTime, not null
- `updated_at`: DateTime, not null

**New nullable columns on `documents`** (`Document`):
- `source_connection_id`: Integer FK `knowledge_source_connections.id` (`ON DELETE SET NULL`), nullable, indexed
- `external_source_id`: String(512), nullable, indexed
- `external_version`: String(255), nullable
- `acl_principals_json`: JSON, nullable

**New nullable column on `document_chunks`** (`DocumentChunk`):
- `acl_principals_json`: JSON, nullable

**Schemas (`backend/schemas.py`):** Pydantic v2 request/response models `KnowledgeSourceCreate`, `KnowledgeSourceResponse` (never returns decrypted secrets), `KnowledgeSourceSyncResponse`, and optional ACL fields on document list/chunk response schemas.

---

### 5.2 Canonical Source ACL Model (`SI-5.1-B-T01`)

**File:** `backend/services/knowledge_sync/acl.py`

**Canonical principal format:**
- `user:<lowercase_email>`
- `group:<lowercase_slug>` (alphanumeric + `-`/`_`/`.`, stripped)
- `tenant:all`
- `widget:public`

**Key functions:**
- `normalize_acl_principals(raw: Optional[Sequence[str]]) -> List[str]`: normalizes, deduplicates, sorts, and drops invalid/empty strings.
- `effective_document_principals(doc) -> List[str]`:
  - If `doc.external_source_id` is non-empty (**synced document**): returns `normalize_acl_principals(doc.acl_principals_json)`. Empty or `None` returns `[]` (**fail-closed**).
  - If `doc.external_source_id` is empty/null (**legacy manual upload**):
    - If `doc.acl_principals_json` is not `None`: returns `normalize_acl_principals(doc.acl_principals_json)`.
    - Otherwise returns `["tenant:all", "widget:public"]` (widget visibility remains strictly gated by `WidgetKeyDocument` / `allowed_document_ids`).
- `effective_chunk_principals(chunk, doc) -> List[str]`: uses `chunk.acl_principals_json` when explicitly set (not `None`), otherwise delegates to `effective_document_principals(doc)`.
- `resolve_caller_principals(db, *, tenant_id: int, user: Optional[models.User] = None, is_widget: bool = False, extra_groups: Optional[Iterable[str]] = None) -> Set[str]`:
  - If `is_widget` is `True` or `user is None`: returns `{"widget:public"}`.
  - For an authenticated tenant member (`user`):
    - Adds `tenant:all`
    - Adds `user:<user.email.lower()>`
    - Adds `group:<slug(user.role)>` (if `user.role` set)
    - Checks `OIDCProviderConfig.group_role_mapping` (if present for tenant) to include any group names mapped to `user.role`
    - Adds any normalized `group:<g>` from `extra_groups` (e.g., live OIDC claims or channel bindings).
- `chunk_authorized(chunk_principals: Sequence[str], caller_principals: Set[str]) -> bool`: returns `bool(set(chunk_principals) & caller_principals)` (empty chunk ACL always returns `False`).

*Note on existing SCIM model:* Verified `backend/models.py` has no `ScimGroup` / `ScimGroupMember` ORM table; `sync_scim_group()` in `backend/services/scim_service.py` maps SCIM groups to `User.role` via `OIDCProviderConfig.group_role_mapping`. Deriving role-mapped groups + accepting `extra_groups` keeps `SI-5` self-contained without speculative DDL.

---

### 5.3 `KnowledgeSyncOrchestrator`, Router & Celery Beat (`SI-5.1-A-T02`, `SI-5.1-A-T04`)

**Files:**
- `backend/services/knowledge_sync/__init__.py`
- `backend/services/knowledge_sync/orchestrator.py`
- `backend/routers/knowledge_sync.py` (mounted in `backend/main.py`)
- `backend/celery_app.py` (periodic Beat entry + task)
- `backend/search/index_cache.py` (add `invalidate_tenant(tenant_id)` if not already present)

**Orchestrator flow (`KnowledgeSyncOrchestrator.sync_source`):**
1. Check `KNOWLEDGE_SYNC_WORKERS_ENABLED` env flag (default `true`). If `false`, return `{"status": "skipped", "reason": "knowledge_sync_disabled"}`.
2. Load `KnowledgeSourceConnection`; skip if disabled or `is_tenant_suspended(db, conn.tenant_id)`.
3. Mark `sync_status = "syncing"`, decrypt credentials via `crypto.decrypt_password`.
4. Instantiate matching adapter (or use injected `adapter` for offline tests) and call `sync_knowledge_delta(cursor=conn.delta_cursor, ...)`.
5. **Upsert reconciliation (idempotent):**
   - For each upserted item (`KnowledgeSyncItem`: `external_source_id`, `external_version`, `title`, `content`, `mime_type`, `acl_principals`, optional `file_bytes`):
     - Look up existing `Document` by `(tenant_id, source_connection_id, external_source_id)`.
     - If found and `external_version` unchanged:
       - If normalized `acl_principals` unchanged → skip (0 re-ingestion, 0 re-embedding).
       - If only `acl_principals` changed → update `Document.acl_principals_json` and all its `DocumentChunk.acl_principals_json` in place, set `index_dirty = True` (cache + `doc_epoch` invalidated).
     - If new or `external_version` changed → persist bytes to temp/storage path, create/update `Document` (with `external_source_id`, `external_version`, `acl_principals_json`), invoke `documents._process_document(...)`, and propagate normalized `acl_principals_json` onto all created `DocumentChunk` rows.
6. **Deletion & unshare reconciliation (`SI-5.1-A-T04`):**
   - For each `external_source_id` in `deleted_external_ids`:
     - Delete matching `DocumentChunk` rows and mark/delete `Document` (`is_deleted = True` or hard delete chunks + tombstone doc).
     - Record `needs_full_rebuild = True`.
7. **Atomic index swap & invalidation:**
   - When `needs_full_rebuild` is `True`, call `IndexGenerationManager(tenant_id, active_model_name).build_and_publish_generation(..., full_rebuild=True, live_document_ids=...)` so deleted/unshared vectors disappear immediately from both FAISS and `bm25s`.
   - Upsert lookups filter `is_deleted == False` (builder call: if an upstream deleted file is later re-created with the same `external_source_id`, create a fresh `Document` row rather than resurrecting tombstoned citation/evidence IDs).
   - Whenever any doc was upserted, ACL-updated, or deleted: call `get_tenant_index_cache().invalidate_tenant(tenant_id)` and `llm_cache.bump_tenant_doc_epoch(tenant_id)`.
8. Persist updated `delta_cursor`, `last_synced_at`, `documents_synced_count`, `sync_status = "idle"`, `last_error = None`. On exception, record `sync_status = "error"`, `last_error = str(exc)[:1000]`, without advancing `delta_cursor`.

**API endpoints (`backend/routers/knowledge_sync.py`):**
- `GET /api/knowledge-sync/sources` (`get_current_user` / `require_rag_reader`)
- `POST /api/knowledge-sync/sources` (`require_source_manager`)
- `DELETE /api/knowledge-sync/sources/{source_id}` (`require_source_manager`)
- `POST /api/knowledge-sync/sources/{source_id}/sync` (`require_source_manager`)
- `POST /api/knowledge-sync/webhooks/{provider}` (HMAC/token-validated invalidation trigger: routes via `source_id` query param or `external_workspace_id` lookup, verifies HMAC-SHA256 / constant-time token against `encrypted_credentials_json["webhook_secret"]`, returns `401` on invalid signature and `403` when no secret is configured — builder call)

**Celery Beat (`backend/celery_app.py`):**
- Add periodic task `knowledge_sync.sync_all_due_sources` (default every 900s / 15 min) iterating enabled `KnowledgeSourceConnection` rows, skipping suspended tenants, and exiting early when `KNOWLEDGE_SYNC_WORKERS_ENABLED=false`.

---

### 5.4 Five `KnowledgeSyncCapableConnector` Adapters (`SI-5.1-A-T03`)

**Directory:** `backend/services/knowledge_sync/adapters/`
- `base_adapter.py`: shared `KnowledgeSyncItem` dataclass, `KnowledgeSyncBatch` (extends `KnowledgeDeltaResult` with `upserted_items`, `deleted_external_ids`, `next_cursor`), and SSRF validation wrapper (`oidc_service.validate_fetch_url`).
- `google_drive.py`: **Google Drive** adapter using `changes.list` delta cursor + permissions API (`emailAddress`, `domain`, `group`) → canonical principals.
- `sharepoint.py`: **Microsoft SharePoint / OneDrive** adapter using Graph `/delta` cursor + item permissions (`grantedToIdentitiesV2`, `grantedToV2`) → canonical principals.
- `notion.py`: **Notion** adapter using `last_edited_time` search cursor + block extraction + page access metadata → canonical principals.
- `confluence.py`: **Confluence** adapter using page `version.number` / `lastModified` CQL delta + content restrictions → canonical principals.
- `s3_source.py`: **Amazon S3** adapter using prefix listing ETag / S3 event notifications + object ACL/tag principals (`x-amz-meta-acl-principals` or explicit `config_json` default ACLs; empty defaults fail closed).

Every adapter:
- Implements `KnowledgeSyncCapableConnector` (`sync_knowledge_delta`, `list_acl_principals`).
- Accepts an injectable `transport` callable/client so offline tests mock HTTP/SDK responses deterministically with zero network calls.
- Validates any configured external `base_url` / webhook URL through `oidc_service.validate_fetch_url()` (blocks loopback / link-local / private IPs).

---

### 5.5 Pre-Filtered ACL Retrieval & Pluggable `pgvector` Backend (`SI-5.1-B-T02`)

**Files:**
- `backend/routers/chat.py` (`retrieve_rag_chunks`)
- `backend/search/bm25_index.py` (`BM25IndexManager.search`)
- `backend/search/pgvector_backend.py` (new — Option A)
- `backend/routers/documents.py` (`search_documents`)
- `backend/services/mcp_service.py` (`execute_mcp_tool` -> `search_hybrid_rag`)
- `backend/services/channels/base.py` (Slack/Teams BI/RAG query helper)

**SQL authorization pre-resolution (once per query):**
- When `caller_principals` is provided (or resolved from `current_user`):
  - Query `(DocumentChunk.id, DocumentChunk.document_id, DocumentChunk.acl_principals_json, Document.acl_principals_json, Document.external_source_id, Document.publish_to_widgets)` filtered by `tenant_id`, `status == "Completed"`, `is_deleted == False`, and `allowed_document_ids` (if provided).
  - Build `authorized_chunk_ids: Set[int]` using `chunk_authorized(effective_chunk_principals(chunk, doc), caller_principals)`.
  - If `authorized_chunk_ids` is empty → return `[]` immediately (`0%` unauthorized leakage).
- When `caller_principals is None` and `current_user is None` (existing internal/legacy callers passing only `allowed_document_ids`): keep existing `active_doc_ids` filtering untouched for backward compatibility with existing tests, while callers that handle user/external queries (`chat_endpoint`, `search_documents`, `mcp_service`, `channels/base.py`) explicitly pass `caller_principals` / `current_user`.

**FAISS `IDSelectorBatch` pre-filtering (`chat.py` & `documents.py`):**
- Map `authorized_chunk_ids` to internal FAISS integer indices `allowed_faiss_ids: List[int]` by scanning `vectorstore.index_to_docstore_id` and reading `doc.metadata.get("chunk_id")` (falling back to `document_id` membership only for legacy chunks that lack `chunk_id` metadata).
- If `allowed_faiss_ids` is empty → skip FAISS search (0 dense hits).
- Construct:
  ```python
  import faiss
  selector = faiss.IDSelectorBatch(np.array(allowed_faiss_ids, dtype=np.int64))
  params = faiss.SearchParameters(sel=selector)
  scores, indices = vectorstore.index.search(query_vec, min(dense_fetch_k, len(allowed_faiss_ids)), params=params)
  ```
- Because `IDSelectorBatch` filters *inside* `index.search()`, even at `2%` selectivity across thousands of vectors, FAISS returns the exact top-`k` authorized neighbors with zero filter starvation.

**Masked `bm25s` pre-filtering (`backend/search/bm25_index.py`):**
- Extend `BM25IndexManager.search(self, query: str, top_k: int = 50, allowed_chunk_ids: Optional[Set[int]] = None)`.
- When `allowed_chunk_ids` is provided:
  - Build `allowed_positions = [i for i, cid in enumerate(self.doc_ids) if cid in allowed_chunk_ids]`.
  - If empty, return `[]`.
  - For `bm25s`, retrieve scores over all `len(self.doc_ids)` or apply a candidate mask (`weight_mask` or scoring only allowed positions before selecting top-`k`) so unauthorized documents never consume top-`k` slots.
  - For legacy `BM25Okapi`, score with `get_scores(query_tokens)`, filter to `allowed_positions`, then sort and take top-`k`.

**Pluggable `PgVectorAclBackend` (`backend/search/pgvector_backend.py`, Option A):**
- Activated when `VECTOR_STORE_BACKEND=pgvector`.
- Provides `PgVectorAclBackend.search(db, *, tenant_id, query_embedding, caller_principals, top_k=5, allowed_document_ids=None)`:
  - Builds parameterized SQLAlchemy `text()` query using `WHERE c.tenant_id = :tenant_id AND c.acl_principals && CAST(:principals AS text[])` and `ORDER BY c.embedding <=> CAST(:qvec AS vector) LIMIT :top_k` (never string-interpolated!).
  - Verified in `$0` SQLite CI with SQL-statement contract tests and mock session execution asserting parameter bindings, `&&` overlap filter, tenant scoping, and empty-principal fail-closed behavior.

**All RAG retrieval surfaces wired (zero unguarded bypasses):**
1. **Dashboard Chat (`backend/routers/chat.py`):** `chat_endpoint` resolves `caller_principals = resolve_caller_principals(db, tenant_id=..., user=current_user)` and passes it to both `retrieve_rag_chunks()` call sites (`L2220` RAG-only and `L2337` dual-grounding).
2. **Document Search (`backend/routers/documents.py`):** `search_documents` resolves `caller_principals` and applies the same `IDSelectorBatch` + masked `bm25s` pre-filtering before reranking and answer synthesis.
3. **MCP Server (`backend/services/mcp_service.py`):** `search_hybrid_rag` passes `caller_principals = resolve_caller_principals(db, tenant_id=token.tenant_id, user=user)` into `retrieve_rag_chunks()`.
4. **Workplace Channels (`backend/services/channels/base.py`):** adds/wires RAG helper passing `caller_principals = resolve_caller_principals(db, tenant_id=tenant_id, user=bound_user, extra_groups=...)` for Slack/Teams queries.
5. **Widget, Voice & Hybrid Agent (builder call):** `process_widget_chat` (`backend/routers/widget.py`) and `VoiceSessionOrchestrator._execute_tool` (`backend/services/voice/orchestrator.py`) pass `caller_principals={"widget:public"}` (`is_widget=True`), and `HybridAgentOrchestrator._exec_search_knowledge_base` (`backend/services/hybrid_agent_service.py`) forwards the caller's `caller_principals` so synced private docs never leak through secondary call sites.

---

### 5.6 Auto-`SQ8` FAISS Quantization (`SI-5.1-B-T03`)

**File:** `backend/search/generation_manager.py` (and `backend/search/index_cache.py` metadata passthrough)

- Function `get_faiss_sq8_threshold() -> int`: reads `FAISS_SQ8_THRESHOLD_VECTORS` (default `50000`; `0` or negative disables).
- Function `maybe_quantize_faiss_index(index, threshold: Optional[int] = None) -> Tuple[Any, str]`:
  - Resolves threshold (`get_faiss_sq8_threshold()` if `None`).
  - If `threshold <= 0` or `index.ntotal <= threshold` or `index` is already an `IndexScalarQuantizer`: returns `(index, "SQ8" if isinstance(index, faiss.IndexScalarQuantizer) else "Flat")`.
  - Extracts float32 vectors via `index.reconstruct_n(0, index.ntotal)`.
  - Creates `sq_index = faiss.IndexScalarQuantizer(index.d, faiss.ScalarQuantizer.QT_8bit)`.
  - Calls `sq_index.train(vectors)` and `sq_index.add(vectors)`.
  - Returns `(sq_index, "SQ8")`.
- Called inside `IndexGenerationManager.build_and_publish_generation()` right before `vectorstore.save_local(staging_gen_dir)`.
- **Incremental update rule once `SQ8` is active (builder call):** If the loaded active index is already an `IndexScalarQuantizer`, force `full_rebuild=True` (retraining `SQ8` from current SQL chunks / `source_snapshot`) rather than mutating via `vectorstore.delete()`/`add_texts()`, keeping quantization bounds accurate and avoiding unsupported in-place deletions.
- Records `"quantization": quant_mode` in `pointer_data` (`active_generation.json`).
- Because `faiss.IndexScalarQuantizer` uses `QT_8bit` (1 byte per float32 dimension vs 4 bytes), serialized size and resident memory drop to `~25%` (`<= 30%`) of `IndexFlatL2`.

---

### 5.7 Frontend UI (`SI-5.1-B-T04`)

**Files:**
- `src/app/pages/dashboard/UploadDocumentsPage.tsx`: add a **Live Sources** section/tab with:
  - Provider selector & Connect modal/form for Google Drive, SharePoint/OneDrive, Notion, Confluence, and Amazon S3 (display name, credentials JSON/token, optional folder/bucket/prefix/base URL).
  - Connected source cards showing provider badge, `sync_status` pill (`idle`, `syncing`, `error`, `paused`), `last_synced_at` / cursor lag indicator, `documents_synced_count`, `last_error` callout (when present), **Sync Now** button, and **Disconnect** action.
- `src/app/pages/dashboard/KnowledgeBasePage.tsx`:
  - Show compact source provider + ACL principal badge(s) on each document row (e.g., `Tenant All`, `Fail-Closed (0)`, or `+N principals`).
  - Add an ACL Inspector dialog/drawer triggered from the badge listing normalized effective principals (`user:...`, `group:...`, `tenant:all`, `widget:public`), `external_source_id`, and `external_version`.
- Zero new top-level sidebar items (`HP2-4.1-B` Focused/All navigation preserved).

---

### 5.8 Verification & Closing `SI-I04` / `SI-I18` (`SI-5.1-B-T05`)

- `tests/test_si5_migration_037.py`: verifies single linear Alembic head `037_live_knowledge_sync_and_chunk_acls`, upgrade, idempotent re-upgrade, and downgrade roundtrip on SQLite.
- `tests/test_si5_knowledge_sync_and_acls.py`: covers:
  - Canonical ACL normalization & fail-closed behavior on empty/unknown synced ACLs.
  - Legacy manual upload backward compatibility (`tenant:all` / `widget:public`).
  - `KnowledgeSyncOrchestrator` delta idempotency (unchanged version skipped, ACL-only update skips re-embedding, deletion/unshare purges rows + bumps `doc_epoch` + invalidates `TenantIndexCache`).
  - All 5 `KnowledgeSyncCapableConnector` adapters offline with mocked transports + SSRF rejection on private/loopback URLs.
  - `2%`-selectivity ACL starvation test with real `faiss.IndexFlatL2` + `IDSelectorBatch` and masked `bm25s` asserting `Recall@5 >= 0.85` and `0%` unauthorized chunk exposure across Dashboard Chat, Search, MCP, and Slack/Teams.
  - `PgVectorAclBackend` parameterized SQL contract test (asserting `&&`, `tenant_id`, and empty-principal fail-closed).
  - `SQ8` quantization test verifying `IndexScalarQuantizer` serialized/memory ratio `<= 30%` of `IndexFlatL2` and `IDSelectorBatch` compatibility on the quantized index.
  - Mid-session permission revocation test (removing `group:finance` immediately denies retrieval on the very next query).
- Flip `test_si0_probe_i04_*` and `test_si0_probe_i18_*` in `tests/test_si0_baseline_probes.py` to assert closed state (matching the `SI-1`–`SI-4` convention).
- Frontend Vitest tests for Live Sources panel and ACL badges/inspector + `npm.cmd run typecheck` + `npm.cmd run build`.

---

## 6. What's Left to the Builder

- Exact styling details inside `UploadDocumentsPage.tsx` and `KnowledgeBasePage.tsx` matching existing `PageShell` / Radix UI primitives.
- Internal helper decomposition inside `adapters/*.py` (e.g., pagination loops, ETag parsing) as long as all 5 satisfy `KnowledgeSyncCapableConnector` and support injectable offline transports.
- Exact `TenantIndexCache.invalidate_tenant()` implementation matching the existing cache dictionary lock in `backend/search/index_cache.py`.
- Whether `documents._process_document()` is called directly or via a thin helper that persists uploaded/synced bytes to a temporary file when syncing text/markdown content.
