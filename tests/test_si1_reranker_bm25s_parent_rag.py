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
