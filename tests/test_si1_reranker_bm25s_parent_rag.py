"""SI-1.3-B-T01..T04: Persistent ONNX INT8 reranker pool, pickle-free bm25s mmap, parent-child RAG & API hygiene."""
from __future__ import annotations

import pickle
import time
from pathlib import Path
from unittest.mock import patch

import pytest


def test_cross_encoder_rerank_reuses_persistent_pool_and_meets_120ms_p95():
    from search import hybrid

    class _FakeReranker:
        def predict(self, pairs):
            # Validate truncation <= 512 words/tokens boundary applied upstream
            assert all(len(p[1].split()) <= 512 for p in pairs)
            return [float(i) for i in range(len(pairs))]

    candidates = [
        {"content": ("word " * 600).strip(), "metadata": {"chunk_id": i}}
        for i in range(20)
    ]

    pool_a = hybrid.get_reranker_pool()
    pool_b = hybrid.get_reranker_pool()
    assert pool_a is pool_b

    latencies_ms = []
    with patch.object(hybrid, "get_cross_encoder", return_value=_FakeReranker()):
        for _ in range(10):
            t0 = time.perf_counter()
            ranked = hybrid.cross_encoder_rerank("enterprise billing", candidates, top_k=5)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            assert len(ranked) == 5
            assert ranked[0]["metadata"]["chunk_id"] == 19

    latencies_ms.sort()
    p95 = latencies_ms[int(len(latencies_ms) * 0.95) - 1]
    assert p95 <= 120.0, f"Rerank P95 exceeded 120ms: {p95:.2f}ms"


def test_bm25s_mmap_saves_and_loads_without_pickle(tmp_path: Path, monkeypatch):
    from search.bm25_index import BM25IndexManager

    monkeypatch.setenv("LEXICAL_INDEX_BACKEND", "bm25s")
    chunks = [
        {"id": 1, "content": "enterprise billing invoice ledger summary", "metadata": {"document_id": 1}},
        {"id": 2, "content": "kubernetes helm chart deployment guide", "metadata": {"document_id": 2}},
    ]

    with (
        patch.object(pickle, "dump", side_effect=AssertionError("pickle.dump forbidden in bm25s path")),
        patch.object(pickle, "load", side_effect=AssertionError("pickle.load forbidden in bm25s path")),
    ):
        mgr = BM25IndexManager(tenant_id=101, index_dir=str(tmp_path))
        mgr.build_index(chunks)
        assert not (tmp_path / "bm25.pkl").exists()
        assert (tmp_path / "bm25s" / "manifest.json").is_file()

        reloaded = BM25IndexManager(tenant_id=101, index_dir=str(tmp_path))
        hits = reloaded.search("billing invoice", top_k=5)
        assert len(hits) >= 1
        assert hits[0]["chunk_id"] == 1


def test_bm25s_legacy_pkl_triggers_rebuild_flag_without_pickle_load(tmp_path: Path, monkeypatch):
    from search.bm25_index import BM25IndexManager

    monkeypatch.setenv("LEXICAL_INDEX_BACKEND", "bm25s")
    # Simulate a legacy directory containing only bm25.pkl (no bm25s/ directory)
    (tmp_path / "bm25.pkl").write_bytes(b"legacy-pickle-stub")

    with patch.object(pickle, "load", side_effect=AssertionError("pickle.load forbidden in bm25s path")):
        mgr = BM25IndexManager(tenant_id=102, index_dir=str(tmp_path))
        assert mgr.needs_rebuild is True
        assert mgr.doc_ids == []


def test_generation_manager_recognizes_bm25s_artifact(tmp_path: Path):
    from search.generation_manager import IndexGenerationManager

    mgr = IndexGenerationManager(tenant_id=1, model_name="BAAI/bge-small-en-v1.5", base_dir=str(tmp_path))
    gen_dir = tmp_path / "gen_1_abc123"
    gen_dir.mkdir(parents=True)
    for f in ("index.faiss", "index.pkl", "manifest.json"):
        (gen_dir / f).write_text("ok", encoding="utf-8")
    (gen_dir / "bm25s").mkdir()
    (gen_dir / "bm25s" / "manifest.json").write_text("{}", encoding="utf-8")
    assert mgr._is_complete_generation_dir(str(gen_dir)) is True


def test_expand_parent_context_dedupes_and_caps_tokens(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import models
    from database import Base
    from search.hybrid import expand_parent_context

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    try:
        tenant = models.Tenant(id=1, name="CloudPulse", status="active")
        doc = models.Document(id=1, tenant_id=1, name="pricing.md", file_type="md", status="Completed")
        parent = models.DocumentChunk(
            id=10,
            document_id=1,
            chunk_index=0,
            hierarchy_level=0,
            content="# Pricing > Enterprise\nClause 1. Clause 2. Clause 3. Clause 4.",
        )
        big_parent = models.DocumentChunk(
            id=20,
            document_id=1,
            chunk_index=1,
            hierarchy_level=0,
            content=("oversized " * 400).strip(),
        )
        db.add_all([tenant, doc, parent, big_parent])
        db.commit()

        hits = [
            {"content": "Clause 1", "score": 0.9, "metadata": {"chunk_id": 101, "parent_chunk_id": 10}},
            {"content": "Clause 3", "score": 0.8, "metadata": {"chunk_id": 102, "parent_chunk_id": 10}},
            {"content": "Child match snippet", "score": 0.7, "metadata": {"chunk_id": 201, "parent_chunk_id": 20}},
        ]

        monkeypatch.setenv("RAG_PARENT_CONTEXT_EXPANSION", "false")
        unexpanded = expand_parent_context(hits, db=db, max_tokens=200)
        assert len(unexpanded) == 3

        monkeypatch.setenv("RAG_PARENT_CONTEXT_EXPANSION", "true")
        expanded = expand_parent_context(hits, db=db, max_tokens=100)
        assert len(expanded) == 2
        assert "Clause 1" in expanded[0]["content"] and "Clause 4" in expanded[0]["content"]
        assert expanded[0]["metadata"]["expanded_from_parent_id"] == 10
        assert len(expanded[1]["content"].split()) <= 100
    finally:
        db.close()
        engine.dispose()


def test_api_import_hygiene_excludes_heavy_ml_and_pdf_libs():
    import subprocess
    import sys

    code = (
        "import sys; sys.path.insert(0, 'backend'); "
        "import main; "
        "bad = [m for m in ('torch', 'fitz', 'pdfplumber', 'sklearn') if m in sys.modules]; "
        "assert not bad, f'Heavy modules loaded in api: {bad}'; "
        "print('HYGIENE_OK')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "HYGIENE_OK" in proc.stdout
