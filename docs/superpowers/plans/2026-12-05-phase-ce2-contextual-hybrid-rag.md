# Phase CE-2 — Contextual Hybrid RAG & High-Speed Index Runtime Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Harden DataSpeakAI's Hybrid RAG indexing and retrieval runtime across all 7 tasks of Phase `CE-2` (`CE-2.1-A` and `CE-2.1-B`) with contextual breadcrumb headers, header-preserved split tables, pluggable `EmbeddingProvider`, a thread-safe generation-keyed `TenantIndexCache`, gated multi-turn query rewriting, multi-document comparison fan-out, and a calibrated CrossEncoder abstention floor.

**Architecture:** Modular services with zero Alembic migrations: `semantic_chunker.py` produces clean `content` alongside breadcrumb-prefixed `indexed_content` and row-wise header-preserved table slices; `embedding_provider.py` abstracts `LocalMiniLMProvider` (`$0` `4 GB` RAM default) and optional cloud providers (`Gemini`, `OpenAI`); `index_cache.py` caches FAISS+BM25 per `(tenant_id, model_name, active_generation_id)`; and `hybrid.py` houses Gated Hybrid query rewriting, N-way comparison fan-out, and `RAG_RERANK_MIN_SCORE` abstention, wired thinly into `documents.py`, `chat.py`, and `widget.py`.

**Tech Stack:** Python 3.10+, FastAPI, SQLAlchemy 2.0, FAISS (`faiss-cpu`), `rank_bm25`, `sentence-transformers`, `pytest`

**Spec:** [2026-12-05-phase-ce2-contextual-hybrid-rag-design.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/merge_latest_main_trail/docs/superpowers/specs/2026-12-05-phase-ce2-contextual-hybrid-rag-design.md)

## Global Constraints

- Zero new Alembic migrations (`DocumentChunk.content` remains clean raw text).
- Never leak `[Document: ... | Section: ... | Page: ...]` breadcrumb prefixes into UI snippets (`DocumentChunk.content`, `get_document_chunks`, `citations[].snippet`).
- Preserve `$0` `4 GB` RAM default (`LocalMiniLMProvider` / `all-MiniLM-L6-v2`) and backward compatibility for all 7 tests monkeypatching `routers.chat.get_embeddings` and `routers.documents.embeddings_model`.
- Zero cross-tenant cache bleed or stale deleted-document chunks after generation swap/deletion in `TenantIndexCache`.
- Zero LLM latency/cost on standalone (non-anaphoric) RAG queries (Option A: Gated Hybrid).
- All Phase `CE-2` verification runs `$0` offline via `pytest` against the 3-tenant `CE-0` fixtures; run `trail.cmd check` before final commit.

## Review Focus

- Contextual breadcrumb headers must never appear in returned `retrieve_rag_chunks()` `content` or `DocumentChunk.content`, even when dense FAISS vectors lack `raw_content` metadata (pinned in Task 1).
- A markdown table with a single data row exceeding `target_chunk_size` must still emit that row with the preserved header + separator without infinite-looping or dropping the row (pinned in Task 2).
- Selecting `EMBEDDING_PROVIDER=gemini` or `openai` without the required API key must fail closed with `RuntimeError`, and switching `EMBEDDING_MODEL` must resolve separate `tenant_{id}_{model_slug}` index directories without cross-model dimension collision (pinned in Task 3).
- Publishing a new generation or deleting a document for Tenant A must immediately invalidate Tenant A's `TenantIndexCache` entry without evicting Tenant B, and legacy unversioned index directories must not serve stale caches after on-disk updates (pinned in Task 4).
- When `CrossEncoder` scores all candidates below `RAG_RERANK_MIN_SCORE`, `retrieve_rag_chunks()` must return `[]` (never silently slicing unfiltered RRF results), while rollback `RAG_RERANK_MIN_SCORE=-999.0` restores unfiltered top-K behavior (pinned in Task 7).

## File Structure

| File | Responsibility |
|---|---|
| `backend/ingestion/semantic_chunker.py` | `format_contextual_header`, `strip_contextual_header`, `SemanticChunkSpec.indexed_content`, `_split_markdown_table` |
| `backend/search/bm25_index.py` | Tokenize `indexed_content` (fallback `content`) in `BM25IndexManager.build_index()` |
| `backend/search/generation_manager.py` | Hash `raw_content` in `manifest.json`, store `provider_name` in `active_generation.json`, expose `get_active_generation_id()`, invalidate `TenantIndexCache` on publish |
| `backend/scripts/reconcile_indexes.py` | Preserve contextual headers on `--fix` index rebuilds |
| `backend/services/embedding_provider.py` | `EmbeddingProvider` interface, `LocalMiniLMProvider`, `GeminiEmbeddingProvider`, `OpenAIEmbeddingProvider`, `get_embedding_provider`, `get_active_embedding_model_name` |
| `backend/search/index_cache.py` | Thread-safe LRU `TenantIndexCache` keyed by `(tenant_id, model_name, active_generation_id)` |
| `backend/search/hybrid.py` | `needs_query_rewrite`, `rewrite_rag_query`, `decompose_comparison_query`, `fuse_multi_query_results`, `get_rag_rerank_min_score`, `min_score` in `cross_encoder_rerank` |
| `backend/routers/documents.py` | Index `indexed_content` with `raw_content` metadata, record active `embedding_model`, use `TenantIndexCache` in `search_documents`, invalidate on delete |
| `backend/routers/chat.py` | Use `TenantIndexCache`, comparison fan-out, `min_score` abstention, clean `content` re-hydration, and `rewrite_rag_query` in RAG/Hybrid branches |
| `backend/routers/widget.py` | Invoke gated `rewrite_rag_query` in `process_widget_chat()` before `retrieve_rag_chunks` |
| `tests/test_ce2_rag_retrieval.py` | `$0` offline deterministic test suite covering all 7 Phase `CE-2` tasks and Review Focus cases |

---

### Task 1 (`CE-2.1-A-T01`): Contextual Breadcrumb Headers & Clean Display Hydration

**Files:**
- Modify: `backend/ingestion/semantic_chunker.py:15-349`
- Modify: `backend/search/bm25_index.py:72-88`
- Modify: `backend/search/generation_manager.py:316-333`
- Modify: `backend/scripts/reconcile_indexes.py:36-108`
- Modify: `backend/routers/documents.py:255-315,358-461`
- Modify: `backend/routers/chat.py:193-281`
- Test: `tests/test_ce2_rag_retrieval.py`

**Interfaces:**
- Consumes: `SemanticChunkSpec` (`backend/ingestion/semantic_chunker.py`), `models.DocumentChunk`, `models.Document`
- Produces:
  - `format_contextual_header(doc_name: str, section_heading: Optional[str], page_number: Optional[int]) -> str`
  - `strip_contextual_header(text: str) -> str`
  - `SemanticChunkSpec.indexed_content: Optional[str] = None`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ce2_rag_retrieval.py
from ingestion.semantic_chunker import (
    SemanticHierarchicalChunker,
    format_contextual_header,
    strip_contextual_header,
)

def test_contextual_headers_indexed_but_display_clean():
    chunker = SemanticHierarchicalChunker(target_chunk_size=200, chunk_overlap=20)
    raw = "# SLA Credits\nEnterprise tier receives 25% service credit when uptime drops below 99.5%."
    parents, children = chunker.chunk_raw_text(
        raw_text=raw,
        document_id=7,
        document_name="2026_Enterprise_SLA_Policy.pdf",
        page_number=3,
    )
    assert len(children) >= 1
    c = children[0]
    assert not c.content.startswith("[Document:")
    assert c.indexed_content is not None
    assert c.indexed_content.startswith("[Document: 2026_Enterprise_SLA_Policy.pdf | Section: SLA Credits | Page: 3]\n")
    assert c.content in c.indexed_content

def test_contextual_headers_strip_fallback_without_raw_content():
    header = format_contextual_header("Policy.pdf", "Billing", None)
    assert header == "[Document: Policy.pdf | Section: Billing]"
    assert strip_contextual_header(f"{header}\nNet 30 payment terms.") == "Net 30 payment terms."
    assert strip_contextual_header("Plain text without header") == "Plain text without header"

def test_contextual_headers_reconcile_no_drift(tmp_path, db_session, ce0_seeded_db):
    # Verify generation_manager hashes raw_content in manifest.json so reconcile_indexes reports zero sql_index_drift
    from search.generation_manager import IndexGenerationManager
    from scripts.reconcile_indexes import _reconcile_generation
    ...
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k contextual_headers -v`
Expected: FAIL (`ImportError: cannot import name 'format_contextual_header'`).

- [ ] **Step 3: Implement contextual headers across chunker, indexer, reconciler, and retrieval**

1. In `backend/ingestion/semantic_chunker.py`:
   - Add `format_contextual_header(doc_name: str, section_heading: Optional[str], page_number: Optional[int]) -> str`: returns `f"[Document: {doc_name} | Section: {section_heading or 'Overview'} | Page: {page_number}]"` when `page_number is not None`, else `f"[Document: {doc_name} | Section: {section_heading or 'Overview'}]"`.
   - Add `strip_contextual_header(text: str) -> str`: strips a leading `^\[Document: [^\n]+\]\n` prefix if present.
   - Add `indexed_content: Optional[str] = None` to `SemanticChunkSpec` and populate `indexed_content = f"{format_contextual_header(doc_name, section, page)}\n{content}"` on all child chunks in `chunk_extracted_content()` and `chunk_raw_text()`, leaving `content` clean.
2. In `backend/search/bm25_index.py`:
   - In `build_index(chunks)`, tokenize `c.get("indexed_content") or c["content"]`.
3. In `backend/routers/documents.py`:
   - In `_process_document()`: keep `db_c.content = c.content` clean, set `all_chunks = [s.indexed_content or s.content for s in target_specs]`, set `meta["raw_content"] = s.content`, and add `"indexed_content": format_contextual_header(...) + "\n" + c.content` on `bm25_input` entries.
   - In `_reembed_stored_chunks()`: compute `indexed_content` deterministically from `(doc.name, c.section_heading, c.page_number, c.content)` for both `all_chunks` (with `meta["raw_content"] = c.content`) and `bm25_input`.
4. In `backend/search/generation_manager.py`:
   - In `build_and_publish_generation()`: compute `manifest` `sha256` from `chunk["metadata"].get("raw_content") or chunk["content"]` so `reconcile_indexes.py` compares against `DocumentChunk.content` without false `sql_index_drift`.
5. In `backend/scripts/reconcile_indexes.py`:
   - Update `_reconcile_generation()` `--fix` rebuild path (keeping `_source_snapshot` raw `texts` for manifest comparison, and passing `indexed_content` + `raw_content` metadata when calling `manager.build_and_publish_generation()`).
6. In `backend/routers/chat.py`:
   - In `retrieve_rag_chunks()`: for dense hits, set `"content": meta.get("raw_content") or strip_contextual_header(content_str)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k contextual_headers -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/ingestion/semantic_chunker.py backend/search/bm25_index.py backend/search/generation_manager.py backend/scripts/reconcile_indexes.py backend/routers/documents.py backend/routers/chat.py tests/test_ce2_rag_retrieval.py
git commit -m "feat(ce-2): add contextual breadcrumb headers for FAISS/BM25 indexing (CE-2.1-A-T01)"
```

---

### Task 2 (`CE-2.1-A-T02`): Preserve Markdown Table Header Rows Across Split Child Chunks

**Files:**
- Modify: `backend/ingestion/semantic_chunker.py:146-192,260-301`
- Test: `tests/test_ce2_rag_retrieval.py`

**Interfaces:**
- Consumes: `format_contextual_header` (Task 1)
- Produces: `SemanticHierarchicalChunker._split_markdown_table(self, table_text: str, max_chunk_size: int) -> List[str]`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ce2_rag_retrieval.py
def test_table_headers_preserved_across_split_children():
    chunker = SemanticHierarchicalChunker(target_chunk_size=140, chunk_overlap=20)
    table_md = "\n".join([
        "| CPT Code | Procedure | Reimbursement Rate |",
        "| --- | --- | --- |",
        "| 99213 | Office Visit Level 3 | $110.00 |",
        "| 99214 | Office Visit Level 4 | $165.00 |",
        "| 99215 | Office Visit Level 5 | $225.00 |",
        "| 99205 | New Patient Complex | $260.00 |",
    ])
    parents, children = chunker.chunk_raw_text(
        raw_text=f"# 2026 Payer Schedule\n{table_md}",
        document_id=9,
        document_name="2026_Payer_Reimbursement_Schedule.pdf",
        page_number=2,
    )
    table_parents = [p for p in parents if p.content_type == "table"]
    table_children = [c for c in children if c.content_type == "table"]
    assert len(table_parents) == 1
    assert "99205" in table_parents[0].content
    assert len(table_children) >= 2
    for tc in table_children:
        lines = tc.content.splitlines()
        assert lines[0] == "| CPT Code | Procedure | Reimbursement Rate |"
        assert lines[1] == "| --- | --- | --- |"
        assert len(lines) >= 3
        assert tc.indexed_content.startswith("[Document: 2026_Payer_Reimbursement_Schedule.pdf |")

def test_table_headers_single_oversized_row_no_drop():
    chunker = SemanticHierarchicalChunker(target_chunk_size=60, chunk_overlap=10)
    table_md = "\n".join([
        "| Code | Description |",
        "| --- | --- |",
        "| X100 | " + ("VeryLongProcedureDescription" * 4) + " |",
    ])
    _, children = chunker.chunk_raw_text(raw_text=table_md, document_id=10, document_name="BigRow.pdf")
    table_children = [c for c in children if c.content_type == "table"]
    assert len(table_children) == 1
    assert "| Code | Description |" in table_children[0].content
    assert "VeryLongProcedureDescription" in table_children[0].content
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k table_headers -v`
Expected: FAIL (`len(table_children) == 1`, table not split).

- [ ] **Step 3: Implement `_split_markdown_table(self, table_text: str, max_chunk_size: int) -> List[str]` in `backend/ingestion/semantic_chunker.py`**

Split markdown tables with a header + separator (`| --- |`) into contiguous row batches fitting `max_chunk_size` (always at least 1 data row per slice), prepending `header + "\n" + separator` to each slice. Wire into both `chunk_extracted_content()` (for table blocks) and `chunk_raw_text()` (for inline markdown tables), keeping the full unsplit table as Level 0 parent and emitting 1..N Level 1 child chunks.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k table_headers -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/ingestion/semantic_chunker.py tests/test_ce2_rag_retrieval.py
git commit -m "feat(ce-2): preserve markdown table headers across split child chunks (CE-2.1-A-T02)"
```

---

### Task 3 (`CE-2.1-A-T03`): Pluggable `EmbeddingProvider` Interface & Active Model Resolution

**Files:**
- Create: `backend/services/embedding_provider.py`
- Modify: `backend/search/generation_manager.py:120-132,346-354`
- Modify: `backend/routers/documents.py:24-36,270-273,540-565`
- Modify: `backend/routers/chat.py:60-69,161-168`
- Test: `tests/test_ce2_rag_retrieval.py`

**Interfaces:**
- Consumes: `HuggingFaceEmbeddings` (lazy import)
- Produces:
  - `EmbeddingProvider` (ABC with `provider_name: str`, `model_name: str`, `embed_documents(texts: List[str]) -> List[List[float]]`, `embed_query(text: str) -> List[float]`)
  - `LocalMiniLMProvider`, `GeminiEmbeddingProvider`, `OpenAIEmbeddingProvider`
  - `get_embedding_provider(provider_name: Optional[str] = None, model_name: Optional[str] = None) -> EmbeddingProvider`
  - `get_active_embedding_model_name() -> str`
  - `IndexGenerationManager(tenant_id: int, model_name: str = "all-MiniLM-L6-v2", base_dir: str = "vector_store", provider_name: Optional[str] = None)`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ce2_rag_retrieval.py
import pytest

def test_embedding_provider_default_local_minilm(monkeypatch):
    from services.embedding_provider import get_embedding_provider, LocalMiniLMProvider
    monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    provider = get_embedding_provider()
    assert isinstance(provider, LocalMiniLMProvider)
    assert provider.provider_name == "local_minilm"
    assert provider.model_name == "all-MiniLM-L6-v2"

def test_embedding_provider_cloud_fail_closed_without_key(monkeypatch):
    from services.embedding_provider import get_embedding_provider
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        get_embedding_provider(provider_name="gemini").embed_query("test")
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        get_embedding_provider(provider_name="openai").embed_query("test")

def test_embedding_provider_generation_manager_persists_provider_name_and_model_slug(tmp_path):
    from search.generation_manager import IndexGenerationManager
    from langchain_core.embeddings import FakeEmbeddings
    import json
    mgr = IndexGenerationManager(
        tenant_id=42,
        model_name="text-embedding-004",
        base_dir=str(tmp_path),
        provider_name="gemini",
    )
    gen_id = mgr.build_and_publish_generation(
        embeddings_model=FakeEmbeddings(size=16),
        new_chunks=["hello world"],
        new_metadatas=[{"chunk_id": 1, "document_id": 1, "version": 1, "raw_content": "hello world"}],
        all_bm25_chunks=[],
    )
    pointer = json.loads((tmp_path / "tenant_42_text-embedding-004" / "active_generation.json").read_text())
    assert pointer["active_generation"] == gen_id
    assert pointer["model_name"] == "text-embedding-004"
    assert pointer["provider_name"] == "gemini"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k embedding_provider -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'services.embedding_provider'`).

- [ ] **Step 3: Implement `backend/services/embedding_provider.py` and wire into `generation_manager.py`, `documents.py`, and `chat.py`**

1. Create `backend/services/embedding_provider.py` with `EmbeddingProvider` (subclassing `langchain_core.embeddings.Embeddings` or duck-typing `embed_documents` / `embed_query` / `__call__`), `LocalMiniLMProvider` (lazy-loaded singleton), `GeminiEmbeddingProvider` (REST `embedContent`/`batchEmbedContents` failing closed when `GEMINI_API_KEY` missing), `OpenAIEmbeddingProvider` (REST `/v1/embeddings` failing closed when `OPENAI_API_KEY` missing), `get_embedding_provider()`, and `get_active_embedding_model_name()`.
2. Update `IndexGenerationManager.__init__()` to accept `provider_name: Optional[str] = None` (defaulting to `os.getenv("EMBEDDING_PROVIDER", "local_minilm")`) and persist `"provider_name"` in `active_generation.json` (`pointer_data`).
3. Update `backend/routers/documents.py`: `_document_embeddings(model_name)` delegates to `get_embedding_provider(model_name=model_name)` while still honoring module-level `embeddings_model` test doubles; new uploads set `embedding_model=get_active_embedding_model_name()` on `models.Document`; `search_documents()` resolves index path using `get_active_embedding_model_name()`.
4. Update `backend/routers/chat.py`: `get_embeddings()` delegates to `get_embedding_provider()` (caching in module `embeddings_model` for existing test compatibility); `retrieve_rag_chunks()` resolves index path using `getattr(emb_model, "model_name", None) or get_active_embedding_model_name()`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k embedding_provider -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/embedding_provider.py backend/search/generation_manager.py backend/routers/documents.py backend/routers/chat.py tests/test_ce2_rag_retrieval.py
git commit -m "feat(ce-2): extract pluggable EmbeddingProvider interface (CE-2.1-A-T03)"
```

---

### Task 4 (`CE-2.1-B-T01`): Thread-Safe Generation-Keyed `TenantIndexCache`

**Files:**
- Create: `backend/search/index_cache.py`
- Modify: `backend/search/generation_manager.py:215-232,380-392`
- Modify: `backend/routers/documents.py:669-713,773-825`
- Modify: `backend/routers/chat.py:135-281`
- Test: `tests/test_ce2_rag_retrieval.py`

**Interfaces:**
- Consumes: `IndexGenerationManager`, `BM25IndexManager`, `FAISS`
- Produces:
  - `CachedTenantIndex` dataclass (`vectorstore`, `bm25_manager`, `index_path`, `generation_id`, `loaded_at`)
  - `TenantIndexCache` (`get_or_load(...) -> Tuple[CachedTenantIndex, bool]`, `invalidate_tenant(tenant_id: int, model_name: Optional[str] = None) -> int`, `clear() -> None`, `stats() -> Dict[str, Any]`)
  - `get_tenant_index_cache() -> TenantIndexCache`
  - `IndexGenerationManager.get_active_generation_id() -> str`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ce2_rag_retrieval.py
def test_index_cache_warm_hit_avoids_disk_reload(tmp_path, monkeypatch):
    from langchain_community.vectorstores import FAISS
    from langchain_core.embeddings import FakeEmbeddings
    from search.generation_manager import IndexGenerationManager
    from search.index_cache import TenantIndexCache

    emb = FakeEmbeddings(size=16)
    mgr = IndexGenerationManager(tenant_id=101, model_name="all-MiniLM-L6-v2", base_dir=str(tmp_path))
    gen_id = mgr.build_and_publish_generation(
        emb, ["SLA uptime 99.9%"], [{"chunk_id": 1, "document_id": 1, "version": 1}], []
    )
    index_path, _ = mgr.get_active_generation_path()
    cache = TenantIndexCache(max_entries=16, enabled=True)

    load_calls = []
    orig_load = FAISS.load_local
    def counted_load(*args, **kwargs):
        load_calls.append(args[0])
        return orig_load(*args, **kwargs)
    monkeypatch.setattr(FAISS, "load_local", counted_load)

    entry1, hit1 = cache.get_or_load(101, "all-MiniLM-L6-v2", gen_id, index_path, emb)
    entry2, hit2 = cache.get_or_load(101, "all-MiniLM-L6-v2", gen_id, index_path, emb)
    assert hit1 is False
    assert hit2 is True
    assert entry1 is entry2
    assert len(load_calls) == 1

def test_index_cache_tenant_isolation_and_invalidation_on_publish_delete(tmp_path):
    from langchain_core.embeddings import FakeEmbeddings
    from search.generation_manager import IndexGenerationManager
    from search.index_cache import get_tenant_index_cache

    emb = FakeEmbeddings(size=16)
    cache = get_tenant_index_cache()
    cache.clear()
    mgr_a = IndexGenerationManager(101, "all-MiniLM-L6-v2", base_dir=str(tmp_path))
    mgr_b = IndexGenerationManager(202, "all-MiniLM-L6-v2", base_dir=str(tmp_path))
    gen_a1 = mgr_a.build_and_publish_generation(emb, ["Tenant A doc"], [{"chunk_id": 1, "document_id": 1, "version": 1}], [])
    gen_b1 = mgr_b.build_and_publish_generation(emb, ["Tenant B doc"], [{"chunk_id": 2, "document_id": 2, "version": 1}], [])
    path_a, _ = mgr_a.get_active_generation_path()
    path_b, _ = mgr_b.get_active_generation_path()

    cache.get_or_load(101, "all-MiniLM-L6-v2", gen_a1, path_a, emb)
    cache.get_or_load(202, "all-MiniLM-L6-v2", gen_b1, path_b, emb)

    # Publishing new generation for Tenant A invalidates Tenant A only
    gen_a2 = mgr_a.build_and_publish_generation(emb, ["Tenant A doc v2"], [{"chunk_id": 3, "document_id": 1, "version": 2}], [])
    assert (101, "all-MiniLM-L6-v2", gen_a1) not in cache._entries
    assert (202, "all-MiniLM-L6-v2", gen_b1) in cache._entries
    assert gen_a2 != gen_a1

def test_index_cache_legacy_dir_mtime_invalidation(tmp_path):
    from langchain_community.vectorstores import FAISS
    from langchain_core.embeddings import FakeEmbeddings
    from search.generation_manager import IndexGenerationManager
    emb = FakeEmbeddings(size=16)
    legacy_dir = tmp_path / "tenant_303_all-MiniLM-L6-v2"
    FAISS.from_texts(["v1"], emb).save_local(str(legacy_dir))
    mgr = IndexGenerationManager(303, "all-MiniLM-L6-v2", base_dir=str(tmp_path))
    fp1 = mgr.get_active_generation_id()
    import os
    os.utime(legacy_dir / "index.faiss", (9999999999, 9999999999))
    fp2 = mgr.get_active_generation_id()
    assert fp1 != fp2
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k index_cache -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'search.index_cache'`).

- [ ] **Step 3: Implement `backend/search/index_cache.py` and wire into `generation_manager.py`, `documents.py`, and `chat.py`**

1. Create `backend/search/index_cache.py` using `OrderedDict` + `threading.RLock`, reading `RAG_INDEX_CACHE_ENABLED` (default `"true"`) and `RAG_INDEX_CACHE_MAX_TENANTS` (default `16`). Load both `FAISS.load_local(...)` and `BM25IndexManager(...)` on cache miss; return `(entry, cache_hit)`.
2. Add `IndexGenerationManager.get_active_generation_id()` returning the active generation ID from `active_generation.json` (or `f"legacy:{os.path.basename(path)}:{mtime_ns}"` for unversioned dirs).
3. In `IndexGenerationManager.build_and_publish_generation()` (after `os.replace(temp_pointer, self.pointer_file)`) and `documents.py:delete_document()`, call `get_tenant_index_cache().invalidate_tenant(tenant_id, model_name)`.
4. Wire `get_tenant_index_cache().get_or_load(...)` into `chat.py:retrieve_rag_chunks()` (adding optional `trace_builder=None` parameter or cache-hit recording via `trace_builder.set_cache_hit(cache_hit)`) and `documents.py:search_documents()`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k index_cache -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/search/index_cache.py backend/search/generation_manager.py backend/routers/documents.py backend/routers/chat.py tests/test_ce2_rag_retrieval.py
git commit -m "feat(ce-2): add generation-keyed LRU TenantIndexCache (CE-2.1-B-T01)"
```

---

### Task 5 (`CE-2.1-B-T02`): Multi-Turn Query De-Contextualization (Option A: Gated Hybrid)

**Files:**
- Modify: `backend/search/hybrid.py`
- Modify: `backend/routers/chat.py:1517-1615`
- Modify: `backend/routers/widget.py:654-670`
- Test: `tests/test_ce2_rag_retrieval.py`

**Interfaces:**
- Consumes: `services.llm_generation_service.llm_gateway` (lazy import)
- Produces:
  - `needs_query_rewrite(query: str) -> bool`
  - `rewrite_rag_query(query: str, structured_context_text: str = "", recent_turns: Optional[List[Dict[str, str]]] = None, tenant_id: Optional[int] = None, use_llm: bool = True) -> Tuple[str, bool]`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ce2_rag_retrieval.py
def test_query_rewrite_skips_standalone_queries(monkeypatch):
    from search.hybrid import needs_query_rewrite, rewrite_rag_query
    assert needs_query_rewrite("What is the Enterprise SLA uptime target?") is False
    rewritten, did_rewrite = rewrite_rag_query(
        "What is the Enterprise SLA uptime target?",
        structured_context_text="topic: billing",
        recent_turns=[{"role": "user", "content": "Tell me about invoices"}],
        use_llm=True,
    )
    assert did_rewrite is False
    assert rewritten == "What is the Enterprise SLA uptime target?"

def test_query_rewrite_deterministic_fallback_resolves_pronouns():
    from search.hybrid import needs_query_rewrite, rewrite_rag_query
    assert needs_query_rewrite("What about its penalty?") is True
    rewritten, did_rewrite = rewrite_rag_query(
        "What about its penalty?",
        structured_context_text="Active topic: APAC Port Disruption Notice",
        recent_turns=[{"role": "user", "content": "Summarize the APAC Port Disruption Notice supplier SLA."}],
        use_llm=False,
    )
    assert did_rewrite is True
    assert "APAC" in rewritten or "Port Disruption" in rewritten
    assert "penalty" in rewritten.lower()

def test_query_rewrite_uses_llm_when_available_and_falls_back_on_error(monkeypatch):
    from search.hybrid import rewrite_rag_query
    from services import llm_generation_service
    monkeypatch.setattr(
        llm_generation_service.llm_gateway,
        "generate_sync",
        lambda **kwargs: "What is the APAC Port Disruption supplier penalty?",
    )
    rewritten, did_rewrite = rewrite_rag_query(
        "What about its penalty?",
        recent_turns=[{"role": "user", "content": "Tell me about APAC Port Disruption"}],
        tenant_id=1,
        use_llm=True,
    )
    assert did_rewrite is True
    assert rewritten == "What is the APAC Port Disruption supplier penalty?"

    monkeypatch.setattr(
        llm_generation_service.llm_gateway,
        "generate_sync",
        lambda **kwargs: "Sorry, all AI providers are temporarily unavailable.",
    )
    rewritten_fb, did_fb = rewrite_rag_query(
        "What about its penalty?",
        recent_turns=[{"role": "user", "content": "Tell me about APAC Port Disruption"}],
        tenant_id=1,
        use_llm=True,
    )
    assert did_fb is True
    assert "APAC" in rewritten_fb
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k query_rewrite -v`
Expected: FAIL (`ImportError: cannot import name 'needs_query_rewrite'`).

- [ ] **Step 3: Implement `needs_query_rewrite` and `rewrite_rag_query` in `backend/search/hybrid.py` and wire into `chat.py` & `widget.py`**

1. In `backend/search/hybrid.py`: implement `needs_query_rewrite(query)` checking anaphoric pronouns/referential phrases (`it`, `its`, `they`, `them`, `their`, `this`, `that`, `these`, `those`, `that policy`, `those tiers`, `the same`, `what about`, `how about`, `and for`) and `rewrite_rag_query(...)` following Option A (skip when standalone or no prior context; try `llm_gateway.generate_sync(..., purpose="rag_query_rewrite")` when `use_llm=True`; fall back deterministically to combining key context/prior-turn terms with `query` on error/offline).
2. In `backend/routers/chat.py` (RAG and Hybrid branches) and `backend/routers/widget.py` (`process_widget_chat()`): pass `rag_query, _ = rewrite_rag_query(user_query, structured_context_text=..., recent_turns=...)` into `retrieve_rag_chunks()`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k query_rewrite -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/search/hybrid.py backend/routers/chat.py backend/routers/widget.py tests/test_ce2_rag_retrieval.py
git commit -m "feat(ce-2): add gated hybrid multi-turn RAG query rewriting (CE-2.1-B-T02)"
```

---

### Task 6 (`CE-2.1-B-T03`): Multi-Document Sub-Query Fan-Out for Comparisons

**Files:**
- Modify: `backend/search/hybrid.py`
- Modify: `backend/routers/chat.py:160-256`
- Test: `tests/test_ce2_rag_retrieval.py`

**Interfaces:**
- Consumes: `_chunk_key` (`backend/search/hybrid.py`), `TenantIndexCache` (Task 4)
- Produces:
  - `decompose_comparison_query(query: str, max_subqueries: int = 3) -> List[str]`
  - `fuse_multi_query_results(per_query_results: List[List[Dict[str, Any]]], k: int = 60, top_k: int = 10) -> List[Dict[str, Any]]`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ce2_rag_retrieval.py
def test_multi_doc_fanout_decomposes_comparisons():
    from search.hybrid import decompose_comparison_query
    sub = decompose_comparison_query("Compare Enterprise SLA Policy vs Customer Refund Playbook")
    assert len(sub) == 2
    assert "Enterprise SLA Policy" in sub[0]
    assert "Customer Refund Playbook" in sub[1]

    single = decompose_comparison_query("What is the Enterprise SLA uptime target?")
    assert single == ["What is the Enterprise SLA uptime target?"]

def test_multi_doc_fanout_balanced_retrieval_prevents_crowding():
    from search.hybrid import fuse_multi_query_results
    doc_a_hits = [
        {"content": f"Doc A chunk {i}", "metadata": {"document_id": 1, "chunk_id": 100 + i}, "score": 0.9 - i * 0.05}
        for i in range(5)
    ]
    doc_b_hits = [
        {"content": f"Doc B chunk {i}", "metadata": {"document_id": 2, "chunk_id": 200 + i}, "score": 0.85 - i * 0.05}
        for i in range(5)
    ]
    fused = fuse_multi_query_results([doc_a_hits, doc_b_hits], k=60, top_k=6)
    doc_ids = {r["metadata"]["document_id"] for r in fused}
    assert doc_ids == {1, 2}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k multi_doc_fanout -v`
Expected: FAIL (`ImportError: cannot import name 'decompose_comparison_query'`).

- [ ] **Step 3: Implement `decompose_comparison_query` and `fuse_multi_query_results` in `backend/search/hybrid.py` and wire into `chat.py:retrieve_rag_chunks()`**

In `retrieve_rag_chunks()`: call `sub_queries = decompose_comparison_query(query)`. When `len(sub_queries) > 1`, run dense + BM25 search for each sub-query (keeping balanced per-sub-query candidate lists), fuse via `fuse_multi_query_results(..., top_k=top_k * 2)`, and then run `cross_encoder_rerank(query, ...)` against the original comparison query.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k multi_doc_fanout -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/search/hybrid.py backend/routers/chat.py tests/test_ce2_rag_retrieval.py
git commit -m "feat(ce-2): add multi-doc comparison sub-query fan-out and N-way RRF (CE-2.1-B-T03)"
```

---

### Task 7 (`CE-2.1-B-T04`): Calibrated CrossEncoder Relevance Floor (`RAG_RERANK_MIN_SCORE`)

**Files:**
- Modify: `backend/search/hybrid.py:61-70`
- Modify: `backend/routers/chat.py:250-256`
- Test: `tests/test_ce2_rag_retrieval.py`

**Interfaces:**
- Consumes: `get_cross_encoder` (`backend/search/hybrid.py`)
- Produces:
  - `get_rag_rerank_min_score() -> float`
  - `cross_encoder_rerank(query: str, candidates: list, top_k: int = 5, min_score: Optional[float] = None) -> list`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ce2_rag_retrieval.py
def test_rerank_floor_abstains_on_irrelevant_query(monkeypatch):
    from search import hybrid
    class FakeCrossEncoder:
        def predict(self, pairs):
            return [-8.5 for _ in pairs]
    monkeypatch.setattr(hybrid, "get_cross_encoder", lambda: FakeCrossEncoder())
    monkeypatch.delenv("RAG_RERANK_MIN_SCORE", raising=False)

    candidates = [{"content": "Unrelated SLA text", "metadata": {"document_id": 1}}]
    res = hybrid.cross_encoder_rerank("Who won the 1998 World Cup?", candidates, top_k=5, min_score=hybrid.get_rag_rerank_min_score())
    assert res == []

def test_rerank_floor_rollback_allows_candidates(monkeypatch):
    from search import hybrid
    class FakeCrossEncoder:
        def predict(self, pairs):
            return [-8.5 for _ in pairs]
    monkeypatch.setattr(hybrid, "get_cross_encoder", lambda: FakeCrossEncoder())
    monkeypatch.setenv("RAG_RERANK_MIN_SCORE", "-999.0")

    candidates = [{"content": "Unrelated SLA text", "metadata": {"document_id": 1}}]
    res = hybrid.cross_encoder_rerank("Who won the 1998 World Cup?", candidates, top_k=5, min_score=hybrid.get_rag_rerank_min_score())
    assert len(res) == 1

def test_ce2_end_to_end_corpus_recall_and_abstention(ce0_seeded_db, monkeypatch):
    # Verify Recall@5 >= 0.85 on CE-0 corpora and 0 results on out-of-domain query
    ...
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ce2_rag_retrieval.py -k rerank_floor -v`
Expected: FAIL (`AttributeError: module 'search.hybrid' has no attribute 'get_rag_rerank_min_score'`).

- [ ] **Step 3: Implement `get_rag_rerank_min_score` and `min_score` filtering in `cross_encoder_rerank` (`backend/search/hybrid.py`) and pass `min_score=get_rag_rerank_min_score()` in `backend/routers/chat.py:retrieve_rag_chunks()`**

Read `RAG_RERANK_MIN_SCORE` (default `-4.0`). In `cross_encoder_rerank()`, compute `rerank_score` for all candidates, sort descending, and filter `[c for c in sorted_candidates if c["rerank_score"] >= min_score][:top_k]` when `min_score is not None`.

- [ ] **Step 4: Run full Phase CE-2 & regression verification**

Run:
1. `python -m pytest tests/test_ce2_rag_retrieval.py -v`
2. `python -m pytest tests/test_ce0_enterprise_seed.py tests/test_ce0_engine_trace.py tests/test_phase7_2_2_hierarchical_chunking.py tests/test_phase7_2_4_vector_versioning.py tests/test_nr1_widget_isolation.py tests/test_nr2_2_b_ingestion_lifecycle.py -v`
3. `python -m pytest tests -q --ignore=tests/manual`
4. `trail.cmd check`
Expected: All pass with 0 failures.

- [ ] **Step 5: Commit**

```bash
git add backend/search/hybrid.py backend/routers/chat.py tests/test_ce2_rag_retrieval.py
git commit -m "feat(ce-2): add calibrated CrossEncoder abstention floor (CE-2.1-B-T04)"
```
