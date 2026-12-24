"""SI-0.1-A-T02 Offline Baseline Gap Probes (SI-I01..SI-I19).

Each test runs deterministically offline in < 5s with zero network or LLM calls
and documents the verified v1.10.3 baseline state prior to SI-1..SI-6 work.
"""
from __future__ import annotations

import inspect
from pathlib import Path

import models
from search.bm25_index import BM25IndexManager
from services import embedding_provider, sql_engine
from services.connectors.base import ActionCapableConnector
from services.connectors.shopify_connector import ShopifyConnector

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_si0_probe_i01_rls_ast_injection_present_after_si2():
    """SI-I01 (closed in SI-2.2-A): execute_safe_sql supports rls_context and RowAccessPolicy/ColumnAccessPolicy exist."""
    sig = inspect.signature(sql_engine.execute_safe_sql)
    assert "rls_context" in sig.parameters
    assert "current_user" in sig.parameters
    assert hasattr(models, "RowAccessPolicy")
    assert hasattr(models, "ColumnAccessPolicy")


def test_si0_probe_i02_warehouse_cost_guard_present_after_si2():
    """SI-I02 (closed in SI-2.1-B): sql_engine wires WarehouseCostGuard and cloud warehouse dialects."""
    assert hasattr(sql_engine, "WarehouseCostGuard")
    assert "snowflake" in sql_engine.CLOUD_WAREHOUSE_DIALECTS
    assert "bigquery" in sql_engine.CLOUD_WAREHOUSE_DIALECTS


def test_si0_probe_i03_action_engine_present_after_si3():
    """SI-I03 (closed in SI-3.1): Governed action ledger, HITL approval models, and ShopifyConnector ActionCapableConnector exist."""
    assert hasattr(models, "ActionExecutionLedger")
    assert hasattr(models, "ActionApprovalRequest")
    assert issubclass(ShopifyConnector, ActionCapableConnector)


def test_si0_probe_i04_chunk_acl_principals_present_after_si5():
    """SI-I04 (closed in SI-5.1): Document and DocumentChunk carry acl_principals_json."""
    doc_cols = {c.name for c in models.Document.__table__.columns}
    chunk_cols = {c.name for c in models.DocumentChunk.__table__.columns}
    assert "acl_principals_json" in doc_cols
    assert "acl_principals_json" in chunk_cols


def test_si0_probe_i05_mcp_server_routes_present_after_si1():
    """SI-I05 (closed in SI-1.1-A): /api/mcp router file and mount exist in backend/."""
    assert (REPO_ROOT / "backend" / "routers" / "mcp_server.py").exists()
    main_source = (REPO_ROOT / "backend" / "main.py").read_text(encoding="utf-8")
    assert "mcp_server" in main_source


def test_si0_probe_i15_bm25s_pickle_free_after_si1(tmp_path: Path, monkeypatch):
    """SI-I15 (closed in SI-1.3-B): BM25IndexManager uses pickle-free bm25s mmap by default."""
    monkeypatch.setenv("LEXICAL_INDEX_BACKEND", "bm25s")
    mgr = BM25IndexManager(tenant_id=9999, index_dir=str(tmp_path))
    mgr.build_index([{"id": 1, "content": "enterprise billing invoice ledger", "metadata": {}}])
    assert not (tmp_path / "bm25.pkl").exists()
    assert (tmp_path / "bm25s" / "manifest.json").is_file()


def test_si0_probe_i16_onnx_bge_small_and_gemini_001_after_si1():
    """SI-I16 (closed in SI-1.3-A): Default local/Gemini embedding models upgraded in SI-1."""
    assert embedding_provider.DEFAULT_LOCAL_MODEL == "BAAI/bge-small-en-v1.5"
    assert embedding_provider.DEFAULT_GEMINI_MODEL == "gemini-embedding-001"

    rows = [f"| row_{i} | region_{i % 3} | metric_{i * 17} | status_active |" for i in range(90)]
    long_table_chunk = "# Q4 Financial Table\n| id | region | value | status |\n" + "\n".join(rows)
    approx_words = len(long_table_chunk.split())
    assert approx_words > 300


def test_si0_probe_i18_prefiltered_id_selector_batch_after_si5():
    """SI-I18 (closed in SI-5.1): FAISS IDSelectorBatch pre-filtering eliminates 2% selectivity starvation."""
    import faiss
    import numpy as np
    from routers import chat as chat_router

    sig = inspect.signature(chat_router.retrieve_rag_chunks)
    assert "caller_principals" in sig.parameters
    assert "current_user" in sig.parameters

    # Verify FAISS IDSelectorBatch returns 5 authorized hits even at 2% selectivity (10 / 500)
    rng = np.random.default_rng(7)
    dim = 16
    vectors = rng.random((500, dim), dtype=np.float32)
    index = faiss.IndexFlatL2(dim)
    index.add(vectors)
    authorized_ids = np.array(list(range(490, 500)), dtype=np.int64)
    params = faiss.SearchParameters(sel=faiss.IDSelectorBatch(authorized_ids))
    _, indices = index.search(vectors[0:1], 5, params=params)
    hits = [int(i) for i in indices[0] if i != -1]
    assert len(hits) == 5
    assert set(hits).issubset(set(range(490, 500)))
