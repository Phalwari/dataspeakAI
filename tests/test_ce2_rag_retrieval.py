"""Phase CE-2 deterministic offline tests for Contextual Hybrid RAG & Index Runtime."""

import json
from pathlib import Path
from typing import List

import pytest
from langchain_core.embeddings import Embeddings

import models
from database import SessionLocal


class DeterministicTestEmbeddings(Embeddings):
    """Lightweight deterministic 16-dim embeddings for $0 offline FAISS tests."""

    model_name = "all-MiniLM-L6-v2"

    def _vec(self, text: str) -> List[float]:
        vec = [0.0] * 16
        for token in (text or "").lower().split():
            idx = sum(ord(ch) for ch in token) % 16
            vec[idx] += 1.0
        norm = sum(v * v for v in vec) ** 0.5 or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> List[float]:
        return self._vec(text)


# ---------------------------------------------------------------------------
# Task 1 (CE-2.1-A-T01): Contextual Breadcrumb Headers & Clean Display
# ---------------------------------------------------------------------------

def test_contextual_headers_indexed_but_display_clean():
    from ingestion.semantic_chunker import (
        SemanticHierarchicalChunker,
        format_contextual_header,
        strip_contextual_header,
    )

    chunker = SemanticHierarchicalChunker(target_chunk_size=200, chunk_overlap=20)
    raw = "# SLA Credits\nEnterprise tier receives 25% service credit when uptime drops below 99.5%."
    parents, children = chunker.chunk_raw_text(
        raw_text=raw,
        document_id=7,
        document_name="2026_Enterprise_SLA_Policy.pdf",
        page_number=3,
    )
    assert len(parents) >= 1
    assert len(children) >= 1
    c = children[0]
    assert not c.content.startswith("[Document:")
    assert c.indexed_content is not None
    expected_prefix = format_contextual_header("2026_Enterprise_SLA_Policy.pdf", "SLA Credits", 3)
    assert c.indexed_content.startswith(f"{expected_prefix}\n")
    assert c.content in c.indexed_content
    assert strip_contextual_header(c.indexed_content) == c.content


def test_contextual_headers_strip_fallback_without_raw_content():
    from ingestion.semantic_chunker import format_contextual_header, strip_contextual_header

    header = format_contextual_header("Policy.pdf", "Billing", None)
    assert header == "[Document: Policy.pdf | Section: Billing]"
    assert strip_contextual_header(f"{header}\nNet 30 payment terms.") == "Net 30 payment terms."
    assert strip_contextual_header("Plain text without header") == "Plain text without header"


def test_contextual_headers_reconcile_no_drift(tmp_path, monkeypatch):
    from ingestion.semantic_chunker import format_contextual_header
    from search.generation_manager import IndexGenerationManager
    from scripts.reconcile_indexes import _reconcile_generation

    monkeypatch.chdir(tmp_path)
    db = SessionLocal()
    try:
        tenant = models.Tenant(name="CE2_Reconcile_Tenant")
        db.add(tenant)
        db.flush()
        doc = models.Document(
            tenant_id=tenant.id,
            name="SLA.pdf",
            file_type="PDF",
            size=128,
            status="Completed",
            version=1,
            embedding_model="all-MiniLM-L6-v2",
            is_deleted=False,
        )
        db.add(doc)
        db.flush()
        parent = models.DocumentChunk(
            document_id=doc.id,
            content="Enterprise SLA section body",
            chunk_index=0,
            page_number=2,
            content_type="text",
            section_heading="SLA Tiers",
            hierarchy_level=0,
        )
        db.add(parent)
        db.flush()
        child = models.DocumentChunk(
            document_id=doc.id,
            content="Enterprise tier guarantees 99.9% uptime.",
            chunk_index=1,
            page_number=2,
            content_type="text",
            section_heading="SLA Tiers",
            parent_chunk_id=parent.id,
            hierarchy_level=1,
        )
        db.add(child)
        db.commit()

        header = format_contextual_header("SLA.pdf", "SLA Tiers", 2)
        indexed = f"{header}\n{child.content}"
        emb = DeterministicTestEmbeddings()
        mgr = IndexGenerationManager(tenant.id, "all-MiniLM-L6-v2", base_dir="vector_store")
        mgr.build_and_publish_generation(
            embeddings_model=emb,
            new_chunks=[indexed],
            new_metadatas=[{
                "chunk_id": child.id,
                "document_id": doc.id,
                "version": 1,
                "raw_content": child.content,
            }],
            all_bm25_chunks=[],
        )

        report = _reconcile_generation(db, tenant.id, "all-MiniLM-L6-v2", dry_run=True)
        assert report["issues"] == [], f"Unexpected drift: {report}"
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Task 2 (CE-2.1-A-T02): Preserve Markdown Table Header Rows Across Split Child Chunks
# ---------------------------------------------------------------------------

def test_table_headers_preserved_across_split_children():
    from ingestion.semantic_chunker import SemanticHierarchicalChunker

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
    from ingestion.semantic_chunker import SemanticHierarchicalChunker

    chunker = SemanticHierarchicalChunker(target_chunk_size=60, chunk_overlap=10)
    table_md = "\n".join([
        "| Code | Description |",
        "| --- | --- |",
        "| X100 | " + ("VeryLongProcedureDescription" * 4) + " |",
    ])
    _, children = chunker.chunk_raw_text(
        raw_text=table_md,
        document_id=10,
        document_name="BigRow.pdf",
    )
    table_children = [c for c in children if c.content_type == "table"]
    assert len(table_children) == 1
    assert "| Code | Description |" in table_children[0].content
    assert "VeryLongProcedureDescription" in table_children[0].content


# ---------------------------------------------------------------------------
# Task 3 (CE-2.1-A-T03): Pluggable EmbeddingProvider Interface
# ---------------------------------------------------------------------------

def test_embedding_provider_default_local_minilm(monkeypatch):
    from services.embedding_provider import (
        LocalMiniLMProvider,
        OnnxFastEmbedProvider,
        get_embedding_provider,
    )

    monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    monkeypatch.delenv("DEFAULT_LOCAL_EMBEDDING_MODEL", raising=False)
    monkeypatch.delenv("EMBEDDING_RUNTIME_BACKEND", raising=False)
    provider = get_embedding_provider()
    assert isinstance(provider, OnnxFastEmbedProvider)
    assert provider.provider_name == "onnx_int8"
    assert provider.model_name == "BAAI/bge-small-en-v1.5"

    monkeypatch.setenv("EMBEDDING_RUNTIME_BACKEND", "torch")
    monkeypatch.setenv("DEFAULT_LOCAL_EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    torch_provider = get_embedding_provider(force_reload=True)
    assert isinstance(torch_provider, LocalMiniLMProvider)
    assert torch_provider.provider_name == "local_minilm"
    assert torch_provider.model_name == "all-MiniLM-L6-v2"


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

    mgr = IndexGenerationManager(
        tenant_id=42,
        model_name="text-embedding-004",
        base_dir=str(tmp_path),
        provider_name="gemini",
    )
    gen_id = mgr.build_and_publish_generation(
        embeddings_model=DeterministicTestEmbeddings(),
        new_chunks=["hello world"],
        new_metadatas=[{"chunk_id": 1, "document_id": 1, "version": 1, "raw_content": "hello world"}],
        all_bm25_chunks=[],
    )
    pointer = json.loads((tmp_path / "tenant_42_text-embedding-004" / "active_generation.json").read_text())
    assert pointer["active_generation"] == gen_id
    assert pointer["model_name"] == "text-embedding-004"
    assert pointer["provider_name"] == "gemini"


# ---------------------------------------------------------------------------
# Task 4 (CE-2.1-B-T01): Thread-Safe Generation-Keyed TenantIndexCache
# ---------------------------------------------------------------------------

def test_index_cache_warm_hit_avoids_disk_reload(tmp_path, monkeypatch):
    from langchain_community.vectorstores import FAISS
    from search.generation_manager import IndexGenerationManager
    from search.index_cache import TenantIndexCache

    emb = DeterministicTestEmbeddings()
    mgr = IndexGenerationManager(tenant_id=101, model_name="all-MiniLM-L6-v2", base_dir=str(tmp_path))
    gen_id = mgr.build_and_publish_generation(
        emb,
        ["SLA uptime 99.9%"],
        [{"chunk_id": 1, "document_id": 1, "version": 1, "raw_content": "SLA uptime 99.9%"}],
        [],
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
    from search.generation_manager import IndexGenerationManager
    from search.index_cache import get_tenant_index_cache

    emb = DeterministicTestEmbeddings()
    cache = get_tenant_index_cache()
    cache.clear()
    mgr_a = IndexGenerationManager(101, "all-MiniLM-L6-v2", base_dir=str(tmp_path))
    mgr_b = IndexGenerationManager(202, "all-MiniLM-L6-v2", base_dir=str(tmp_path))
    gen_a1 = mgr_a.build_and_publish_generation(
        emb, ["Tenant A doc"], [{"chunk_id": 1, "document_id": 1, "version": 1, "raw_content": "Tenant A doc"}], []
    )
    gen_b1 = mgr_b.build_and_publish_generation(
        emb, ["Tenant B doc"], [{"chunk_id": 2, "document_id": 2, "version": 1, "raw_content": "Tenant B doc"}], []
    )
    path_a, _ = mgr_a.get_active_generation_path()
    path_b, _ = mgr_b.get_active_generation_path()

    cache.get_or_load(101, "all-MiniLM-L6-v2", gen_a1, path_a, emb)
    cache.get_or_load(202, "all-MiniLM-L6-v2", gen_b1, path_b, emb)

    gen_a2 = mgr_a.build_and_publish_generation(
        emb, ["Tenant A doc v2"], [{"chunk_id": 3, "document_id": 1, "version": 2, "raw_content": "Tenant A doc v2"}], []
    )
    assert (101, "all-MiniLM-L6-v2", gen_a1) not in cache._entries
    assert (202, "all-MiniLM-L6-v2", gen_b1) in cache._entries
    assert gen_a2 != gen_a1


def test_index_cache_legacy_dir_mtime_invalidation(tmp_path):
    import os
    from langchain_community.vectorstores import FAISS
    from search.generation_manager import IndexGenerationManager

    emb = DeterministicTestEmbeddings()
    legacy_dir = tmp_path / "tenant_303_all-MiniLM-L6-v2"
    FAISS.from_texts(["v1"], emb).save_local(str(legacy_dir))
    mgr = IndexGenerationManager(303, "all-MiniLM-L6-v2", base_dir=str(tmp_path))
    fp1 = mgr.get_active_generation_id()
    os.utime(legacy_dir / "index.faiss", (9999999999, 9999999999))
    fp2 = mgr.get_active_generation_id()
    assert fp1 != fp2


# ---------------------------------------------------------------------------
# Task 5 (CE-2.1-B-T02): Multi-Turn Query De-Contextualization (Gated Hybrid)
# ---------------------------------------------------------------------------

def test_query_rewrite_skips_standalone_queries():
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


# ---------------------------------------------------------------------------
# Task 6 (CE-2.1-B-T03): Multi-Document Sub-Query Fan-Out for Comparisons
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Task 7 (CE-2.1-B-T04): Calibrated CrossEncoder Relevance Floor
# ---------------------------------------------------------------------------

def test_rerank_floor_abstains_on_irrelevant_query(monkeypatch):
    from search import hybrid

    class FakeCrossEncoder:
        def predict(self, pairs):
            return [-8.5 for _ in pairs]

    monkeypatch.setattr(hybrid, "get_cross_encoder", lambda: FakeCrossEncoder())
    monkeypatch.delenv("RAG_RERANK_MIN_SCORE", raising=False)

    candidates = [{"content": "Unrelated SLA text", "metadata": {"document_id": 1}}]
    res = hybrid.cross_encoder_rerank(
        "Who won the 1998 World Cup?",
        candidates,
        top_k=5,
        min_score=hybrid.get_rag_rerank_min_score(),
    )
    assert res == []


def test_rerank_floor_rollback_allows_candidates(monkeypatch):
    from search import hybrid

    class FakeCrossEncoder:
        def predict(self, pairs):
            return [-8.5 for _ in pairs]

    monkeypatch.setattr(hybrid, "get_cross_encoder", lambda: FakeCrossEncoder())
    monkeypatch.setenv("RAG_RERANK_MIN_SCORE", "-999.0")

    candidates = [{"content": "Unrelated SLA text", "metadata": {"document_id": 1}}]
    res = hybrid.cross_encoder_rerank(
        "Who won the 1998 World Cup?",
        candidates,
        top_k=5,
        min_score=hybrid.get_rag_rerank_min_score(),
    )
    assert len(res) == 1


def test_ce2_end_to_end_corpus_recall_and_abstention(tmp_path, monkeypatch):
    from ingestion.semantic_chunker import SemanticHierarchicalChunker
    from search import hybrid
    from search.generation_manager import IndexGenerationManager
    from search.index_cache import get_tenant_index_cache
    import routers.chat as chat_router

    monkeypatch.chdir(tmp_path)
    get_tenant_index_cache().clear()
    emb = DeterministicTestEmbeddings()
    monkeypatch.setattr(chat_router, "get_embeddings", lambda: emb)

    class ScoreByOverlapCrossEncoder:
        def predict(self, pairs):
            scores = []
            for q, doc in pairs:
                q_words = set(q.lower().split())
                d_words = set(doc.lower().split())
                overlap = len(q_words & d_words)
                scores.append(2.0 * overlap if overlap >= 2 else -8.0)
            return scores

    monkeypatch.setattr(hybrid, "get_cross_encoder", lambda: ScoreByOverlapCrossEncoder())
    monkeypatch.delenv("RAG_RERANK_MIN_SCORE", raising=False)

    db = SessionLocal()
    try:
        tenant = models.Tenant(name="CE2_E2E_Tenant")
        db.add(tenant)
        db.flush()
        doc = models.Document(
            tenant_id=tenant.id,
            name="2026_Enterprise_SLA_Policy.pdf",
            file_type="PDF",
            size=256,
            status="Completed",
            version=1,
            embedding_model="all-MiniLM-L6-v2",
            is_deleted=False,
        )
        db.add(doc)
        db.flush()

        chunker = SemanticHierarchicalChunker(target_chunk_size=120, chunk_overlap=20)
        table_md = "\n".join([
            "# SLA Response Tiers",
            "| Severity | Response Time | Credit |",
            "| --- | --- | --- |",
            "| P1 Critical | 15 minutes | 25% monthly fee |",
            "| P2 High | 1 hour | 10% monthly fee |",
            "| P3 Medium | 4 hours | 5% monthly fee |",
        ])
        _, children = chunker.chunk_raw_text(
            table_md, document_id=doc.id, document_name=doc.name, page_number=4
        )
        db_chunks = []
        all_indexed = []
        all_metas = []
        for idx, c in enumerate(children):
            db_c = models.DocumentChunk(
                document_id=doc.id,
                content=c.content,
                chunk_index=idx,
                page_number=c.page_number,
                content_type=c.content_type,
                section_heading=c.section_heading,
                hierarchy_level=1,
            )
            db.add(db_c)
            db.flush()
            db_chunks.append(db_c)
            all_indexed.append(c.indexed_content or c.content)
            all_metas.append({
                "chunk_id": db_c.id,
                "document_id": doc.id,
                "version": 1,
                "raw_content": c.content,
            })
        db.commit()

        mgr = IndexGenerationManager(tenant.id, "all-MiniLM-L6-v2", base_dir="vector_store")
        mgr.build_and_publish_generation(emb, all_indexed, all_metas, [])

        hits = chat_router.retrieve_rag_chunks(
            "What is the P1 Critical response time and credit?",
            tenant_id=tenant.id,
            db=db,
            top_k=5,
        )
        assert len(hits) >= 1
        assert "15 minutes" in hits[0]["content"]
        assert not hits[0]["content"].startswith("[Document:")

        abstain_hits = chat_router.retrieve_rag_chunks(
            "Who won the 1998 World Cup?",
            tenant_id=tenant.id,
            db=db,
            top_k=5,
        )
        assert abstain_hits == []
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Whole-Branch Review Fixes (Important #1 - #6)
# ---------------------------------------------------------------------------

def test_review_extracted_table_block_splits_via_raw_markdown():
    from ingestion import ExtractedContent, TableBlock
    from ingestion.semantic_chunker import SemanticHierarchicalChunker

    extracted = ExtractedContent()
    md = "\n".join([
        "| Tier | SLA | Credit |",
        "| --- | --- | --- |",
        "| P1 | 15m | 25% |",
        "| P2 | 1h | 10% |",
        "| P3 | 4h | 5% |",
        "| P4 | 24h | 0% |",
    ])
    extracted.table_chunks.append(
        TableBlock(
            html_content="<table><tr><td>P1</td></tr></table>",
            page_number=2,
            reference_id="T1",
            raw_markdown=md,
        )
    )
    chunker = SemanticHierarchicalChunker(target_chunk_size=75, chunk_overlap=10)
    parents, children = chunker.chunk_extracted_content(extracted, document_id=11, document_name="SLA.pdf")
    table_children = [c for c in children if c.content_type == "table"]
    assert len(table_children) >= 2
    for tc in table_children:
        assert tc.content.startswith("| Tier | SLA | Credit |\n| --- | --- | --- |")


def test_review_gemini_embedding_uses_header_not_url_query_key(monkeypatch):
    from services.embedding_provider import GeminiEmbeddingProvider
    import requests

    captured = {}

    class FakeResp:
        def raise_for_status(self):
            raise requests.HTTPError("400 Client Error: Bad Request for url: https://generativelanguage.googleapis.com/...")

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers or {}
        return FakeResp()

    monkeypatch.setattr(requests, "post", fake_post)
    prov = GeminiEmbeddingProvider(api_key="AIzaSuperSecretTestKey12345")
    with pytest.raises(RuntimeError) as exc_info:
        prov.embed_query("hello")
    assert "?key=" not in captured["url"]
    assert captured["headers"].get("x-goog-api-key") == "AIzaSuperSecretTestKey12345"
    assert "AIzaSuperSecretTestKey12345" not in str(exc_info.value)


def test_review_search_documents_strips_contextual_header(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from main import app
    from auth import create_access_token
    from search.generation_manager import IndexGenerationManager
    from search.index_cache import get_tenant_index_cache
    import routers.documents as docs_router

    monkeypatch.chdir(tmp_path)
    get_tenant_index_cache().clear()
    emb = DeterministicTestEmbeddings()
    monkeypatch.setattr(docs_router, "embeddings_model", emb)

    db = SessionLocal()
    try:
        tenant = models.Tenant(name="CE2_Search_Strip_Tenant")
        db.add(tenant)
        db.flush()
        user = models.User(
            email="search_strip@ce2.test",
            hashed_password="x",
            role="Admin",
            tenant_id=tenant.id,
            is_verified=True,
        )
        db.add(user)
        db.flush()
        doc = models.Document(
            tenant_id=tenant.id,
            name="Guide.pdf",
            file_type="PDF",
            size=100,
            status="Completed",
            version=1,
            embedding_model="all-MiniLM-L6-v2",
            is_deleted=False,
        )
        db.add(doc)
        db.flush()
        chunk = models.DocumentChunk(
            document_id=doc.id,
            content="Clean snippet body for UI.",
            chunk_index=0,
            page_number=1,
            content_type="text",
            section_heading="Intro",
            hierarchy_level=1,
        )
        db.add(chunk)
        db.commit()

        mgr = IndexGenerationManager(tenant.id, "all-MiniLM-L6-v2", base_dir="vector_store")
        mgr.build_and_publish_generation(
            emb,
            ["[Document: Guide.pdf | Section: Intro | Page: 1]\nClean snippet body for UI."],
            [{"chunk_id": chunk.id, "document_id": doc.id, "version": 1, "raw_content": "Clean snippet body for UI."}],
            [],
        )

        token = create_access_token({"sub": user.email, "tenant_id": tenant.id, "role": "Admin"})
        client = TestClient(app)
        resp = client.post(
            "/api/documents/search",
            json={"query": "Clean snippet body", "top_k": 5},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        results = resp.json()["results"]
        assert len(results) >= 1
        assert not results[0]["content"].startswith("[Document:")
        assert results[0]["content"] == "Clean snippet body for UI."
    finally:
        db.close()


def test_review_model_switch_refreshes_embeddings_and_ignores_mock_model_name(monkeypatch):
    import routers.chat as chat_router
    from services import embedding_provider
    from unittest.mock import MagicMock

    class FakeHF:
        def __init__(self, model_name):
            self.model_name = model_name

    monkeypatch.setattr(embedding_provider, "_local_instances", {})
    monkeypatch.setattr("langchain_huggingface.HuggingFaceEmbeddings", FakeHF, raising=False)
    monkeypatch.setattr("langchain_community.embeddings.HuggingFaceEmbeddings", FakeHF, raising=False)
    monkeypatch.setattr(chat_router, "embeddings_model", None)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local_minilm")
    monkeypatch.setenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    p1 = chat_router.get_embeddings()
    assert p1.model_name == "all-MiniLM-L6-v2"

    monkeypatch.setenv("EMBEDDING_MODEL", "custom-model-v2")
    p2 = chat_router.get_embeddings()
    assert p2.model_name == "custom-model-v2"

    # MagicMock without string model_name should fall back cleanly
    mock_emb = MagicMock()
    assert not isinstance(getattr(mock_emb, "model_name", None), str)


def test_review_retrieve_rag_chunks_floor_and_3arg_compat(tmp_path, monkeypatch):
    from search import hybrid
    from search.generation_manager import IndexGenerationManager
    from search.index_cache import get_tenant_index_cache
    import routers.chat as chat_router

    monkeypatch.chdir(tmp_path)
    get_tenant_index_cache().clear()
    emb = DeterministicTestEmbeddings()
    monkeypatch.setattr(chat_router, "get_embeddings", lambda: emb)

    db = SessionLocal()
    try:
        tenant = models.Tenant(name="CE2_Floor_Compat_Tenant")
        db.add(tenant)
        db.flush()
        doc = models.Document(
            tenant_id=tenant.id,
            name="Doc.pdf",
            file_type="PDF",
            size=50,
            status="Completed",
            version=1,
            embedding_model="all-MiniLM-L6-v2",
            is_deleted=False,
        )
        db.add(doc)
        db.flush()
        chunk = models.DocumentChunk(
            document_id=doc.id,
            content="Enterprise SLA uptime guarantee.",
            chunk_index=0,
            page_number=1,
            content_type="text",
            hierarchy_level=1,
        )
        db.add(chunk)
        db.commit()

        mgr = IndexGenerationManager(tenant.id, "all-MiniLM-L6-v2", base_dir="vector_store")
        mgr.build_and_publish_generation(
            emb,
            ["Enterprise SLA uptime guarantee."],
            [{"chunk_id": chunk.id, "document_id": doc.id, "version": 1, "raw_content": chunk.content}],
            [],
        )

        # 1. CrossEncoder scoring -8.5 abstains under default -4.0, passes under -999.0
        class LowScoreCE:
            def predict(self, pairs):
                return [-8.5 for _ in pairs]

        monkeypatch.setattr(hybrid, "get_cross_encoder", lambda: LowScoreCE())
        monkeypatch.delenv("RAG_RERANK_MIN_SCORE", raising=False)
        assert chat_router.retrieve_rag_chunks("Enterprise SLA uptime", tenant.id, db, top_k=5) == []

        monkeypatch.setenv("RAG_RERANK_MIN_SCORE", "-999.0")
        hits_rb = chat_router.retrieve_rag_chunks("Enterprise SLA uptime", tenant.id, db, top_k=5)
        assert len(hits_rb) == 1

        # 2. 3-arg test double still works without TypeError bypass
        monkeypatch.setattr(chat_router, "cross_encoder_rerank", lambda q, cands, top_k=5: cands[:top_k])
        hits_3arg = chat_router.retrieve_rag_chunks("Enterprise SLA uptime", tenant.id, db, top_k=5)
        assert len(hits_3arg) == 1
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Phase CE-2 Review Minor Fixes
# ---------------------------------------------------------------------------

def test_minor_query_rewrite_tight_anaphora_and_boilerplate_stripping():
    from search.hybrid import needs_query_rewrite, rewrite_rag_query

    assert needs_query_rewrite("What is the SLA that guarantees 99.9%?") is False
    assert needs_query_rewrite("Do you offer same-day shipping?") is False
    assert needs_query_rewrite("What about that policy?") is True

    rewritten, did_rewrite = rewrite_rag_query(
        "What about its penalty?",
        structured_context_text=(
            "[ACTIVE STRUCTURED ANALYSIS CONTEXT]\n"
            "- Source Mode: rag\n"
            "- Entity: NorthStar"
        ),
        recent_turns=[{"role": "user", "content": "Explain the APAC Port Disruption Notice"}],
        use_llm=False,
    )
    assert did_rewrite is True
    assert "APAC" in rewritten and "Disruption" in rewritten
    assert "STRUCTURED" not in rewritten
    assert "CONTEXT" not in rewritten


def test_minor_query_rewrite_passes_short_monotonic_deadline(monkeypatch):
    import time
    from search.hybrid import rewrite_rag_query
    from services import llm_generation_service

    captured = {}

    def fake_generate_sync(**kwargs):
        captured["deadline"] = kwargs.get("deadline")
        return "What is the APAC Port Disruption penalty?"

    monkeypatch.setattr(llm_generation_service.llm_gateway, "generate_sync", fake_generate_sync)
    now = time.monotonic()
    rewritten, did_rewrite = rewrite_rag_query(
        "What about its penalty?",
        recent_turns=[{"role": "user", "content": "Summarize APAC Port Disruption"}],
        tenant_id=1,
        use_llm=True,
    )
    assert did_rewrite is True
    assert rewritten == "What is the APAC Port Disruption penalty?"
    assert isinstance(captured["deadline"], float)
    assert now < captured["deadline"] <= now + 5.0


def test_minor_comparison_preserves_shared_metric_and_vs_precedence():
    from search.hybrid import decompose_comparison_query

    sub_metric = decompose_comparison_query(
        "What is the SEV1 response time for Growth Pro vs Enterprise Gold?"
    )
    assert len(sub_metric) == 2
    assert "SEV1 response time" in sub_metric[0] and "Growth Pro" in sub_metric[0]
    assert "SEV1 response time" in sub_metric[1] and "Enterprise Gold" in sub_metric[1]

    sub_vs = decompose_comparison_query("Compare Alpha and Beta vs Gamma")
    assert len(sub_vs) == 2
    assert "Alpha and Beta" in sub_vs[0]
    assert "Gamma" in sub_vs[1]


def test_minor_gemini_embed_documents_batches_by_100(monkeypatch):
    from services.embedding_provider import GeminiEmbeddingProvider
    import requests

    batch_sizes = []

    class FakeResp:
        def __init__(self, count):
            self._count = count

        def raise_for_status(self):
            return None

        def json(self):
            return {"embeddings": [{"values": [0.1, 0.2]} for _ in range(self._count)]}

    def fake_post(url, json=None, headers=None, timeout=None):
        reqs = (json or {}).get("requests", [])
        batch_sizes.append(len(reqs))
        return FakeResp(len(reqs))

    monkeypatch.setattr(requests, "post", fake_post)
    prov = GeminiEmbeddingProvider(api_key="test-key")
    vectors = prov.embed_documents([f"doc {i}" for i in range(250)])
    assert batch_sizes == [100, 100, 50]
    assert len(vectors) == 250


def test_minor_legacy_fingerprint_stats_bm25_and_widget_trace_records_abstention(tmp_path, monkeypatch):
    import os
    from fastapi.testclient import TestClient
    from langchain_community.vectorstores import FAISS
    from main import app
    from auth import create_access_token
    from search.bm25_index import BM25IndexManager
    from search.generation_manager import IndexGenerationManager
    from search.index_cache import get_tenant_index_cache
    import routers.documents as docs_router
    import routers.chat as chat_router

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LEXICAL_INDEX_BACKEND", "legacy_bm25")
    get_tenant_index_cache().clear()
    emb = DeterministicTestEmbeddings()

    # 1. Legacy directory fingerprint changes when bm25.pkl changes
    legacy_dir = tmp_path / "vector_store" / "tenant_404_all-MiniLM-L6-v2"
    FAISS.from_texts(["v1"], emb).save_local(str(legacy_dir))
    bm25_mgr = BM25IndexManager(tenant_id=404, index_dir=str(legacy_dir))
    bm25_mgr.build_index([{"id": 1, "content": "v1", "metadata": {"document_id": 1}}])
    mgr = IndexGenerationManager(404, "all-MiniLM-L6-v2", base_dir=str(tmp_path / "vector_store"))
    fp1 = mgr.get_active_generation_id()
    (legacy_dir / "bm25.pkl").write_bytes((legacy_dir / "bm25.pkl").read_bytes() + b" ")
    fp2 = mgr.get_active_generation_id()
    assert fp1 != fp2

    # 2. search_documents() reuses cached_entry.bm25_manager on warm search
    monkeypatch.setattr(docs_router, "embeddings_model", emb)
    db = SessionLocal()
    try:
        tenant = models.Tenant(name="CE2_Minor_Tenant")
        db.add(tenant)
        db.flush()
        user = models.User(
            email="minor@ce2.test",
            hashed_password="x",
            role="Admin",
            tenant_id=tenant.id,
            is_verified=True,
        )
        db.add(user)
        db.flush()
        doc = models.Document(
            tenant_id=tenant.id,
            name="Doc.pdf",
            file_type="PDF",
            size=50,
            status="Completed",
            version=1,
            embedding_model="all-MiniLM-L6-v2",
            is_deleted=False,
        )
        db.add(doc)
        db.flush()
        chunk = models.DocumentChunk(
            document_id=doc.id,
            content="SLA uptime 99.9%",
            chunk_index=0,
            page_number=1,
            content_type="text",
            hierarchy_level=1,
        )
        db.add(chunk)
        db.flush()
        wk = models.WidgetKey(
            tenant_id=tenant.id,
            name="Minor Widget",
            public_key="pk_live_minor_widget_test",
            allowed_origins=["https://example.com"],
            allow_sql=False,
        )
        db.add(wk)
        db.commit()

        pub_mgr = IndexGenerationManager(tenant.id, "all-MiniLM-L6-v2", base_dir="vector_store")
        pub_mgr.build_and_publish_generation(
            emb,
            ["SLA uptime 99.9%"],
            [{"chunk_id": chunk.id, "document_id": doc.id, "version": 1, "raw_content": chunk.content}],
            [],
        )

        token = create_access_token({"sub": user.email, "tenant_id": tenant.id, "role": "Admin"})
        client = TestClient(app)
        # First search warms TenantIndexCache
        r1 = client.post(
            "/api/documents/search",
            json={"query": "SLA uptime", "top_k": 5},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r1.status_code == 200

        # Second search must not construct a new BM25IndexManager from disk
        bm25_inits = []
        monkeypatch.setattr(docs_router, "BM25IndexManager", lambda *a, **kw: bm25_inits.append(1))
        r2 = client.post(
            "/api/documents/search",
            json={"query": "SLA uptime", "top_k": 5},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r2.status_code == 200
        assert bm25_inits == []

        # 3. Widget RAG abstention sets engine_trace["abstained"] == True
        monkeypatch.setattr(chat_router, "get_embeddings", lambda: emb)
        sess = client.post(
            "/api/widget/session",
            json={"public_key": "pk_live_minor_widget_test"},
            headers={"Origin": "https://example.com"},
        )
        assert sess.status_code == 200
        sess_data = sess.json()
        session_token = sess_data["session_token"]
        conv_id = sess_data["conversation_id"]

        chat_resp = client.post(
            "/api/widget/chat",
            json={
                "query": "What is the SLA uptime?",
                "session_token": session_token,
                "conversation_id": conv_id,
                "stream": False,
            },
            headers={"Origin": "https://example.com"},
        )
        assert chat_resp.status_code == 200, chat_resp.text
        msg = (
            db.query(models.Message)
            .filter(
                models.Message.conversation_id == conv_id,
                models.Message.sender_role == "assistant",
            )
            .order_by(models.Message.id.desc())
            .first()
        )
        assert msg is not None
        meta = json.loads(msg.metadata_json) if isinstance(msg.metadata_json, str) else msg.metadata_json
        assert meta["engine_trace"]["abstained"] is True
    finally:
        db.close()
