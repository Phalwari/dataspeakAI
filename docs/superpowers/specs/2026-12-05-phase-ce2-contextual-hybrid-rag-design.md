# Phase CE-2 Design — Contextual Hybrid RAG & High-Speed Index Runtime

**Date:** 2026-12-05  
**Release / Phase:** Release `CE1` / Phase `CE-2` ([Core Hybrid Engine Hardening Pathway](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/merge_latest_main_trail/docs/core_engine_hardening_pathway.md))  
**Task Tracker:** [todo.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/merge_latest_main_trail/todo.md) (`CE-2.1-A`, `CE-2.1-B` — 7 tasks)  
**Baseline Revision:** `84a3691` (`main`, Alembic head `022_structured_conversation_context`)  
**Status:** Approved

---

## 1. Intent & Why

Phase `CE-0` established the 3-tenant enterprise testbed (`CloudPulse`, `NorthStar`, `MedVista`), `EngineTrace` telemetry, and the 120-case `ce_benchmark_v2.json` baseline. That baseline and code inspection confirmed four concrete gaps in the Hybrid RAG indexing and retrieval pipeline:

- `backend/ingestion/semantic_chunker.py` indexes isolated child chunks and unsplit tables without `[Document | Section | Page]` breadcrumb headers (`CE-I12`). Multi-row tables are emitted as a single monolithic chunk rather than header-preserved child slices.
- `backend/routers/chat.py:retrieve_rag_chunks()` reloads `FAISS.load_local` and `bm25.pkl` from disk on every RAG turn (`P50=94.84ms` in the `CE-0` offline baseline; `CE-I09`), and `backend/routers/documents.py:search_documents()` also loads FAISS directly from disk.
- `backend/routers/chat.py` embeds raw anaphoric multi-turn queries (`"What about its penalty?"`) and multi-document comparison queries (`"Compare A vs B"`) unchanged without query de-contextualization or per-entity sub-query fan-out (`CE-I10`).
- `backend/search/hybrid.py:cross_encoder_rerank()` applies no calibrated relevance floor, allowing negative-logit irrelevant chunks into LLM synthesis instead of returning empty evidence for honest abstention (`CE-I11`).

Phase `CE-2` hardens the Hybrid RAG indexing and retrieval runtime so chunks carry contextual breadcrumbs without polluting UI snippets, split tables preserve header rows, embeddings are pluggable behind `EmbeddingProvider` while keeping the `$0` `4 GB` RAM local default, warm tenants serve from a generation-keyed LRU `TenantIndexCache`, multi-turn and comparison queries resolve accurately, and out-of-domain queries abstain cleanly.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- Complete all 7 Phase `CE-2` tasks across `CE-2.1-A` (3 tasks) and `CE-2.1-B` (4 tasks).
- Verify every invariant with `$0` offline deterministic tests (`tests/test_ce2_rag_retrieval.py`) against the 3-tenant `CE-0` corpora (`CloudPulse`, `NorthStar`, `MedVista`), with zero regressions on existing backend and frontend suites.

### Non-Goals
- **Zero Alembic schema migrations:** Keep `DocumentChunk.content` clean raw text; derive contextual breadcrumb headers deterministically from `(doc.name, section_heading, page_number)`.
- **Preserve `$0` `4 GB` RAM default:** Do not swap default local embeddings away from `all-MiniLM-L6-v2` or replace FAISS with an external vector database.
- **No out-of-phase work:** Do not implement `CE-3` ReAct loop, `CE-4` PII egress/RBAC input shield, or `CE-5` live-LLM E2E evaluation runs.

### Anti-Goals
- Never leak `[Document: ... | Section: ... | Page: ...]` breadcrumb prefixes into UI citation snippets (`DocumentChunk.content`, `get_document_chunks`, or `citations[].snippet`).
- Never allow cross-tenant cache bleed or stale deleted-document chunks after generation swap or document deletion in `TenantIndexCache`.
- Never break existing tests that monkeypatch `routers.chat.get_embeddings` or `routers.documents.embeddings_model`.
- Never add LLM latency or token cost to standalone (non-anaphoric) RAG queries.

---

## 3. Approaches Considered & Selected

### Approach 1 (Selected) — Modular Services, Zero Schema Migration
- **Contextual Chunking & Split-Table Headers (`semantic_chunker.py`):** Add `indexed_content` (with `[Document: {doc_name} | Section: {section} | Page: {page}]`) alongside clean `content`, plus row-wise markdown table splitting that repeats the header and separator row on every child chunk. Keep `DocumentChunk.content` clean in SQL; derive breadcrumbs deterministically from `(doc.name, section_heading, page_number)` during both `_process_document` and `_reembed_stored_chunks` for FAISS/BM25 indexing, and re-hydrate clean text from `metadata["raw_content"]` / `DocumentChunk.content` on retrieval.
- **Pluggable Embeddings (`backend/services/embedding_provider.py`):** Define `EmbeddingProvider` (`LocalMiniLMProvider` default `$0`, optional `GeminiEmbeddingProvider` / `OpenAIEmbeddingProvider`) resolved by `EMBEDDING_PROVIDER` + `model_name`, wired into `IndexGenerationManager` while keeping `routers.chat.get_embeddings()` and `documents._document_embeddings()` backward-compatible for existing tests.
- **Cache & Retrieval (`backend/search/index_cache.py` + `backend/search/hybrid.py`):** Thread-safe LRU `TenantIndexCache` keyed by `(tenant_id, model_name, active_generation_id)` with automatic invalidation on generation publish/delete; implement Gated Hybrid query rewriting, comparison fan-out (`"Compare A vs B"`), and calibrated `RAG_RERANK_MIN_SCORE` (default `-4.0`, rollback `-999.0`) in `hybrid.py`, wired cleanly into `retrieve_rag_chunks()` in `chat.py`.
- **Trade-off:** Zero Alembic migrations, keeps `chat.py` (2,119 lines) and `documents.py` (953 lines) lean, matches the exact module boundaries in `todo.md`, and makes every component independently unit-testable at `$0`.

### Approach 2 (Rejected) — Persist `indexed_content` via Alembic Migration `023`
- Add an `indexed_content` column on `DocumentChunk` so SQL stores both raw and breadcrumb-prefixed text.
- **Trade-off:** Doubles chunk text storage and adds a schema migration + backfill to maintain, even though the breadcrumb is deterministically computable from existing columns (`doc.name`, `section_heading`, `page_number`).

### Approach 3 (Rejected) — Inline Everything into `chat.py` and `documents.py`
- Implement caching, query rewriting, comparison fan-out, and provider switching inline inside `chat.py` and `documents.py`.
- **Trade-off:** Bloats already large router files, couples HTTP routing with retrieval primitives, and violates `todo.md` module ownership.

### Owner Decision for `CE-2.1-B-T02` — Option A (Gated Hybrid Query Rewriting)
- Only rewrite when anaphoric or elliptical follow-up cues (`"it"`, `"its"`, `"that policy"`, `"those tiers"`, `"the same"`, etc.) appear with prior conversation context.
- Attempt a fast `llm_gateway.generate_sync(..., purpose="rag_query_rewrite")` rewrite when available, falling back to deterministic entity/topic expansion from `StructuredConversationContext` + the last 2 turns when offline or on provider error.
- Adds `0ms` and `$0` to standalone RAG queries and remains 100% deterministic in offline CI.

---

## 4. Component Design (7 Tasks Across 2 Sprints)

### Milestone `CE-2.1` — Contextual Indexing, Caching & Retrieval Precision

#### Sprint `CE-2.1-A` — Contextual Chunk & Table Headers & Pluggable Embeddings

1. **`CE-2.1-A-T01` — Contextual Breadcrumb Headers (`semantic_chunker.py`, `documents.py`, `bm25_index.py`, `chat.py`)**
   - **Owned Files:** `backend/ingestion/semantic_chunker.py`, `backend/routers/documents.py`, `backend/search/bm25_index.py`, `backend/routers/chat.py`
   - **Design:**
     - Add `format_contextual_header(doc_name: str, section_heading: Optional[str], page_number: Optional[int]) -> str` in `semantic_chunker.py` returning `[Document: {doc_name} | Section: {section} | Page: {page}]` when `page_number` is present, or `[Document: {doc_name} | Section: {section}]` when `page_number is None` (defaulting `section` to `"Overview"`) *(author call)*.
     - Add `indexed_content: Optional[str] = None` to `SemanticChunkSpec` (populated for child chunks as `f"{header}\n{content}"`, while `content` stays clean raw text).
     - In `documents.py`:
       - `_process_document()` persists `c.content` (clean raw text) to `DocumentChunk.content`, passes `s.indexed_content or s.content` to FAISS (`all_chunks`) with `meta["raw_content"] = s.content`, and passes `indexed_content` to `bm25_input`.
       - `_reembed_stored_chunks()` and tenant BM25 rebuilds compute `format_contextual_header(doc_name, c.section_heading, c.page_number) + "\n" + c.content` deterministically from `DocumentChunk` + `Document`.
     - In `generation_manager.py` & `backend/scripts/reconcile_indexes.py` *(author call)*: `build_and_publish_generation()` hashes `meta.get("raw_content") or entry.page_content` for `manifest.json` `sha256` entries so `reconcile_indexes.py` does not flag contextualized indexes as `sql_index_drift`, and `reconcile_indexes.py --fix` rebuilds FAISS/BM25 using `format_contextual_header(...)` so repaired indexes preserve contextual headers.
     - In `bm25_index.py`: `build_index()` tokenizes `c.get("indexed_content") or c["content"]` while keeping existing callers compatible.
     - In `chat.py:retrieve_rag_chunks()`: always return clean `content` — for dense hits use `meta.get("raw_content") or content_str` (stripping a leading `[Document: ...]\n` header if a vector lacks `raw_content`), and for sparse hits use `chunk_obj.content` (already clean).

2. **`CE-2.1-A-T02` — Preserve Markdown Table Header Rows Across Split Table Child Chunks (`semantic_chunker.py`)**
   - **Owned File:** `backend/ingestion/semantic_chunker.py`
   - **Design:**
     - Add `_split_markdown_table(table_text: str, max_chunk_size: int) -> List[str]` on `SemanticHierarchicalChunker`:
       - If `len(table_text) <= max_chunk_size` or `table_text` is not a markdown pipe table with a header row and separator row (`| ... |\n| --- |`), return `[table_text]`.
       - Otherwise split data rows into contiguous batches such that `len(header_block) + sum(row lengths) <= max_chunk_size` (always emitting at least 1 data row per child chunk even if a single row exceeds `max_chunk_size`), prepending `header_line + "\n" + separator_line` to every child chunk.
     - Keep the full unsplit table as the Level 0 parent chunk (`hierarchy_level=0`), and emit 1..N Level 1 child chunks (`hierarchy_level=1`, `parent_local_index=p_idx`), each carrying the header-preserved table slice in `content` and the contextual breadcrumb in `indexed_content`.
     - Apply in both `chunk_extracted_content()` (for `table_blocks` with markdown content) and `chunk_raw_text()` (for inline markdown tables).

3. **`CE-2.1-A-T03` — Pluggable `EmbeddingProvider` Interface (`embedding_provider.py`, `generation_manager.py`, `chat.py`, `documents.py`)**
   - **Owned Files:** `backend/services/embedding_provider.py`, `backend/search/generation_manager.py`, `backend/routers/chat.py`, `backend/routers/documents.py`
   - **Design:**
     - Create `backend/services/embedding_provider.py` defining `EmbeddingProvider` (compatible with LangChain `Embeddings`: `provider_name: str`, `model_name: str`, `embed_documents(texts: List[str]) -> List[List[float]]`, `embed_query(text: str) -> List[float]`).
     - Implement three providers:
       - `LocalMiniLMProvider` (`provider_name="local_minilm"`, default `model_name="all-MiniLM-L6-v2"`, lazy-loaded singleton wrapping `HuggingFaceEmbeddings`, `$0`, `4 GB` RAM safe).
       - `GeminiEmbeddingProvider` (`provider_name="gemini"`, default `model_name="text-embedding-004"`, uses `GEMINI_API_KEY` via REST `embedContent`/`batchEmbedContents`, failing closed with a clear `RuntimeError` if `GEMINI_API_KEY` is missing).
       - `OpenAIEmbeddingProvider` (`provider_name="openai"`, default `model_name="text-embedding-3-small"`, uses `OPENAI_API_KEY` via `/v1/embeddings`, failing closed with a clear `RuntimeError` if `OPENAI_API_KEY` is missing).
     - Expose factory `get_embedding_provider(provider_name: Optional[str] = None, model_name: Optional[str] = None) -> EmbeddingProvider` reading `EMBEDDING_PROVIDER` (default `"local_minilm"`) and `EMBEDDING_MODEL` (optional override).
     - Update `IndexGenerationManager` to accept optional `provider_name: Optional[str] = None`, normalize `model_name` cleanly, and persist `"provider_name"` alongside `"model_name"` in `active_generation.json` (preserving `manifest.json`'s existing list-of-chunks schema) *(author call)*, while keeping directory slugging keyed by `model_name` (`tenant_{id}_{model_slug}`) for 100% backward compatibility.
     - On upload (`documents.py`), record `doc.embedding_model = active_provider.model_name` when creating `models.Document`, and on query (`chat.py:retrieve_rag_chunks()` and `documents.py:search_documents()`), resolve the active index path using the active provider's `model_name` rather than hardcoding `"all-MiniLM-L6-v2"` *(author call)*.
     - Keep `routers.chat.get_embeddings()` and `routers.documents._document_embeddings(model_name)` delegating to `get_embedding_provider()` while preserving module-level `embeddings_model` test doubles and `patch("routers.chat.get_embeddings", ...)`.

#### Sprint `CE-2.1-B` — Generation-Keyed LRU Cache, Query Rewriting & Abstention Floor

4. **`CE-2.1-B-T01` — Thread-Safe Generation-Keyed `TenantIndexCache` (`index_cache.py`, `generation_manager.py`, `chat.py`, `documents.py`)**
   - **Owned Files:** `backend/search/index_cache.py`, `backend/search/generation_manager.py`, `backend/routers/chat.py`, `backend/routers/documents.py`
   - **Design:**
     - Create `backend/search/index_cache.py` with `CachedTenantIndex(vectorstore, bm25_manager, index_path, generation_id, loaded_at)` and `TenantIndexCache` backed by `collections.OrderedDict` + `threading.RLock`.
     - Key strictly by `(tenant_id: int, model_name: str, active_generation_id: str)`.
     - Configuration: `RAG_INDEX_CACHE_ENABLED` (default `"true"`) and `RAG_INDEX_CACHE_MAX_TENANTS` (default `16`).
     - Methods: `get_or_load(tenant_id, model_name, active_generation_id, index_path, embeddings_model) -> Tuple[CachedTenantIndex, bool]` (returning `(entry, cache_hit)`), `invalidate_tenant(tenant_id, model_name=None)`, `clear()`, and `stats()`.
     - Add `get_active_generation_id()` on `IndexGenerationManager` (reading `active_generation.json`; for unversioned legacy directories without `active_generation.json`, derive a fingerprint from directory basename + `index.faiss` mtime so legacy test fixtures never serve stale caches) *(author call)*.
     - Wire `invalidate_tenant()` into `IndexGenerationManager.build_and_publish_generation()` (after atomic pointer swap) and `documents.py:delete_document()`.
     - Wire `get_or_load()` into `chat.py:retrieve_rag_chunks()` (recording `cache_hit` on `EngineTrace` when a `trace_builder` or cache metadata hook is provided) and `documents.py:search_documents()`.

5. **`CE-2.1-B-T02` — Multi-Turn Query De-Contextualization (`hybrid.py`, `chat.py`, `widget.py`)**
   - **Owned Files:** `backend/search/hybrid.py`, `backend/routers/chat.py`, `backend/routers/widget.py`
   - **Design (Option A — Gated Hybrid):**
     - Add `needs_query_rewrite(query: str) -> bool` detecting anaphoric or elliptical follow-up cues (pronouns `\b(it|its|they|them|their|this|that|these|those)\b`, referential phrases `"that policy"`, `"those tiers"`, `"the same"`, `"above"`, `"previous"`, or short elliptical follow-ups starting with `"what about"`, `"how about"`, `"and for"`).
     - Add `rewrite_rag_query(query: str, structured_context_text: str = "", recent_turns: Optional[List[Dict[str, str]]] = None, tenant_id: Optional[int] = None, use_llm: bool = True) -> Tuple[str, bool]`:
       - If `not needs_query_rewrite(query)` or no prior context (`structured_context_text` and `recent_turns` both empty) → return `(query, False)` immediately (`0ms`, `$0`).
       - When triggered: if `use_llm` is True, attempt a bounded `llm_gateway.generate_sync(..., purpose="rag_query_rewrite")` prompt with `structured_context_text` + last 2 turns to produce a single standalone search query.
       - If `use_llm` is False, LLM fails, or LLM returns an error sentinel (`"Sorry, all AI providers..."`), fall back to deterministic rewrite extracting key topic/entity terms from `structured_context_text` and the last user turn and combining them with `query`.
     - Invoke `rewrite_rag_query()` in `chat.py` (RAG and Hybrid branches) and `widget.py` (`process_widget_chat()`) before `retrieve_rag_chunks()` *(author call)*.

6. **`CE-2.1-B-T03` — Multi-Document Sub-Query Fan-Out for Comparisons (`hybrid.py`, `chat.py`)**
   - **Owned Files:** `backend/search/hybrid.py`, `backend/routers/chat.py`
   - **Design:**
     - Add `decompose_comparison_query(query: str, max_subqueries: int = 3) -> List[str]` in `hybrid.py`:
       - Detects comparison structures (`"compare X vs Y"`, `"compare X and Y"`, `"difference between X and Y"`, `"X vs. Y"`, `"X versus Y"`), extracting per-entity sub-queries (preserving any shared metric/topic prefix/suffix) capped at `max_subqueries`.
       - Returns `[query]` unchanged for non-comparison queries.
     - Add `fuse_multi_query_results(per_query_results: List[List[Dict[str, Any]]], k: int = 60, top_k: int = 10) -> List[Dict[str, Any]]` (generalized N-way RRF keyed by `_chunk_key`) in `hybrid.py`.
     - In `chat.py:retrieve_rag_chunks()`: when `decompose_comparison_query(query)` yields `> 1` sub-queries, run dense + BM25 retrieval per sub-query with balanced candidate quotas, merge via `fuse_multi_query_results()`, and run `cross_encoder_rerank()` against the original query so one document cannot crowd out the other.

7. **`CE-2.1-B-T04` — Calibrated CrossEncoder Relevance Floor (`RAG_RERANK_MIN_SCORE`) (`hybrid.py`, `chat.py`)**
   - **Owned Files:** `backend/search/hybrid.py`, `backend/routers/chat.py`
   - **Design:**
     - Add `get_rag_rerank_min_score() -> float` in `hybrid.py` reading `RAG_RERANK_MIN_SCORE` (default `-4.0`; rollback `-999.0`).
     - Update `cross_encoder_rerank(query: str, candidates: list, top_k: int = 5, min_score: Optional[float] = None) -> list`:
       - Always compute `rerank_score` on each candidate.
       - When `min_score is not None`, filter out candidates with `rerank_score < min_score` before slicing `[:top_k]`.
     - In `chat.py:retrieve_rag_chunks()`: pass `min_score=get_rag_rerank_min_score()` to `cross_encoder_rerank()`. When all candidates fall below the floor, `retrieve_rag_chunks()` returns `[]`, triggering `chat.py`'s existing honest abstention path (`trace_builder.set_abstained(True)`, `0` fabricated citations) and `widget.py`'s empty-evidence abstention path.

---

## 5. What's Left to the Builder

- Exact regex patterns for `needs_query_rewrite()` and `decompose_comparison_query()`.
- Internal helper function/class names beyond the public contracts specified above.
- Exact test fixture organization inside `tests/test_ce2_rag_retrieval.py`.

---

## 6. Verification Plan

1. `python -m pytest tests/test_ce2_rag_retrieval.py -v`
2. `python -m pytest tests/test_ce0_enterprise_seed.py tests/test_ce0_engine_trace.py tests/test_phase7_2_2_hierarchical_chunking.py tests/test_phase7_2_4_vector_versioning.py tests/test_nr1_widget_isolation.py tests/test_nr2_2_b_ingestion_lifecycle.py -v`
3. `python -m pytest tests -q --ignore=tests/manual`
4. `trail.cmd check`
