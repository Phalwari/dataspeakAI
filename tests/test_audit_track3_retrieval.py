"""Track 3 (RAG-03) tests: post-filter top-K, CrossEncoder floor, BM25 & comparison splitting."""

from typing import List

from langchain_core.embeddings import Embeddings

import models
from database import SessionLocal


class DeterministicTestEmbeddings(Embeddings):
    """Lightweight deterministic 16-dim embeddings for offline FAISS tests."""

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


def test_bm25_tokenize_strips_punctuation():
    from search.bm25_index import BM25IndexManager

    assert BM25IndexManager.tokenize("uptime? (SOC2) 99.9%.") == [
        "uptime",
        "soc2",
        "99.9%",
    ]


def test_decompose_comparison_query_preserves_shared_context():
    from search.hybrid import decompose_comparison_query

    sub = decompose_comparison_query(
        "Compare SLA uptime targets between NorthStar and CloudPulse"
    )
    assert len(sub) == 2
    assert "sla uptime targets" in sub[0].lower() and "northstar" in sub[0].lower()
    assert "sla uptime targets" in sub[1].lower() and "cloudpulse" in sub[1].lower()


def test_cross_encoder_failure_applies_abstention_floor_and_no_top40_starvation(
    tmp_path, monkeypatch
):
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
        tenant = models.Tenant(name="RAG03_Track3_Tenant")
        db.add(tenant)
        db.flush()

        noise_doc = models.Document(
            tenant_id=tenant.id,
            name="Noise.pdf",
            file_type="PDF",
            size=100,
            status="Completed",
            version=1,
            embedding_model="all-MiniLM-L6-v2",
            is_deleted=False,
        )
        target_doc = models.Document(
            tenant_id=tenant.id,
            name="Target_SLA.pdf",
            file_type="PDF",
            size=100,
            status="Completed",
            version=1,
            embedding_model="all-MiniLM-L6-v2",
            is_deleted=False,
        )
        db.add_all([noise_doc, target_doc])
        db.flush()

        texts: List[str] = []
        metadatas: List[dict] = []
        bm25_chunks: List[dict] = []

        # 55 noise chunks that match the query much more closely than the target doc
        for idx in range(55):
            content = f"alpha beta gamma delta noise item {idx}"
            chunk = models.DocumentChunk(
                document_id=noise_doc.id,
                content=content,
                chunk_index=idx,
                page_number=1,
                content_type="text",
                hierarchy_level=1,
            )
            db.add(chunk)
            db.flush()
            meta = {
                "chunk_id": chunk.id,
                "document_id": noise_doc.id,
                "version": 1,
                "raw_content": content,
            }
            texts.append(content)
            metadatas.append(meta)
            bm25_chunks.append({"id": chunk.id, "content": content, "metadata": meta})

        # 1 target chunk with orthogonal text so it ranks past top-40 in dense search
        target_content = "quantum zebra orchid glacier"
        target_chunk = models.DocumentChunk(
            document_id=target_doc.id,
            content=target_content,
            chunk_index=0,
            page_number=1,
            content_type="text",
            hierarchy_level=1,
        )
        db.add(target_chunk)
        db.commit()

        target_meta = {
            "chunk_id": target_chunk.id,
            "document_id": target_doc.id,
            "version": 1,
            "raw_content": target_content,
        }
        texts.append(target_content)
        metadatas.append(target_meta)
        bm25_chunks.append(
            {"id": target_chunk.id, "content": target_content, "metadata": target_meta}
        )

        mgr = IndexGenerationManager(tenant.id, "all-MiniLM-L6-v2", base_dir="vector_store")
        mgr.build_and_publish_generation(emb, texts, metadatas, bm25_chunks)

        # 1. CrossEncoder failure must filter out low-RRF irrelevant chunks (no lexical overlap)
        class BrokenCE:
            def predict(self, pairs):
                raise RuntimeError("CrossEncoder unavailable")

        monkeypatch.setattr(hybrid, "get_cross_encoder", lambda: BrokenCE())
        irrelevant_hits = chat_router.retrieve_rag_chunks(
            "unrelated spaceship banana query",
            tenant.id,
            db,
            top_k=5,
        )
        assert irrelevant_hits == []

        # 2. Subset filter (allowed_document_ids) must over-fetch past 40 to find target_doc
        monkeypatch.setattr(
            chat_router,
            "cross_encoder_rerank",
            lambda q, cands, top_k=5, min_score=None: cands[:top_k],
        )
        subset_hits = chat_router.retrieve_rag_chunks(
            "alpha beta gamma delta",
            tenant.id,
            db,
            top_k=5,
            allowed_document_ids={target_doc.id},
        )
        assert len(subset_hits) == 1
        assert subset_hits[0]["metadata"]["document_id"] == target_doc.id
    finally:
        db.close()


def test_search_documents_single_modality_fallback_keeps_rank1(tmp_path, monkeypatch):
    import schemas
    import routers.documents as documents_router
    from search import hybrid
    from search.generation_manager import IndexGenerationManager
    from search.index_cache import get_tenant_index_cache

    monkeypatch.chdir(tmp_path)
    get_tenant_index_cache().clear()
    emb = DeterministicTestEmbeddings()
    monkeypatch.setattr(documents_router, "_document_embeddings", lambda model_name=None: emb)
    monkeypatch.setattr(
        documents_router,
        "resolve_tenant_vector_index_path",
        lambda tenant_id, model_name: IndexGenerationManager(
            tenant_id, model_name, base_dir="vector_store"
        ).get_active_generation()[::2],
    )

    db = SessionLocal()
    try:
        tenant = models.Tenant(name="RAG03_SingleModality_Tenant")
        db.add(tenant)
        db.flush()
        user = models.User(
            email="rag03_single@example.com",
            hashed_password="x",
            role="admin",
            tenant_id=tenant.id,
            is_verified=True,
        )
        db.add(user)
        doc = models.Document(
            tenant_id=tenant.id,
            name="SLA_Policy.pdf",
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
            content="Enterprise SLA guarantees 99.9% uptime.",
            chunk_index=0,
            page_number=1,
            content_type="text",
            hierarchy_level=1,
        )
        db.add(chunk)
        db.commit()

        mgr = IndexGenerationManager(tenant.id, "all-MiniLM-L6-v2", base_dir="vector_store")
        meta = {
            "chunk_id": chunk.id,
            "document_id": doc.id,
            "version": 1,
            "raw_content": chunk.content,
            "source": doc.name,
        }
        mgr.build_and_publish_generation(
            emb,
            [chunk.content],
            [meta],
            [{"id": chunk.id, "content": chunk.content, "metadata": meta}],
        )

        class BrokenCE:
            def predict(self, pairs):
                raise RuntimeError("CrossEncoder unavailable")

        monkeypatch.setattr(hybrid, "get_cross_encoder", lambda: BrokenCE())
        req = schemas.SearchQuery(
            query="Enterprise SLA guarantees 99.9% uptime.",
            top_k=5,
            search_mode="semantic",
            re_rank=True,
            synthesize=False,
        )
        res = documents_router.search_documents(req, current_user=user, db=db)
        assert len(res["results"]) == 1
        assert res["results"][0]["metadata"]["document_id"] == doc.id

        # In hybrid mode, 0 BM25 overlap + failing CrossEncoder must still abstain
        req_hybrid = schemas.SearchQuery(
            query="unrelated spaceship banana query",
            top_k=5,
            search_mode="hybrid",
            re_rank=True,
            synthesize=False,
        )
        res_hybrid = documents_router.search_documents(req_hybrid, current_user=user, db=db)
        assert res_hybrid["results"] == []
    finally:
        db.close()
