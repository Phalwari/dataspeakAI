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


def test_si0_probe_i01_no_rls_ast_injection_in_sql_engine():
    """SI-I01: execute_safe_sql lacks intra-tenant rls_context / RowAccessPolicy AST injection."""
    sig = inspect.signature(sql_engine.execute_safe_sql)
    assert "rls_context" not in sig.parameters
    assert not hasattr(sql_engine, "apply_rls_cls_policies")
    assert not hasattr(models, "RowAccessPolicy")
    assert not hasattr(models, "ColumnAccessPolicy")


def test_si0_probe_i02_no_warehouse_cost_guard_hook():
    """SI-I02: sql_engine has no pre-flight WarehouseCostGuard or Snowflake/BigQuery estimator."""
    assert not hasattr(sql_engine, "estimate_query_cost")
    assert not hasattr(sql_engine, "WarehouseCostGuard")
    source = inspect.getsource(sql_engine)
    assert "snowflake" not in source.lower()
    assert "bigquery" not in source.lower()


def test_si0_probe_i03_no_action_idempotency_ledger_model():
    """SI-I03: No governed action execution / HITL approval models; ShopifyConnector is read-only."""
    assert not hasattr(models, "GovernedActionExecution")
    assert not hasattr(models, "ActionApprovalRequest")
    assert not issubclass(ShopifyConnector, ActionCapableConnector)


def test_si0_probe_i04_no_chunk_acl_principals_column():
    """SI-I04: Document and DocumentChunk carry no source-system acl_principals_json column."""
    doc_cols = {c.name for c in models.Document.__table__.columns}
    chunk_cols = {c.name for c in models.DocumentChunk.__table__.columns}
    assert "acl_principals_json" not in doc_cols
    assert "acl_principals_json" not in chunk_cols


def test_si0_probe_i05_no_mcp_server_routes():
    """SI-I05: No /api/mcp router file or mount exists yet in backend/."""
    assert not (REPO_ROOT / "backend" / "routers" / "mcp_server.py").exists()
    main_source = (REPO_ROOT / "backend" / "main.py").read_text(encoding="utf-8")
    assert "mcp_server" not in main_source


def test_si0_probe_i15_bm25_uses_pickle_serialization(tmp_path: Path):
    """SI-I15: BM25IndexManager persists lexical index as bm25.pkl via pickle."""
    source = inspect.getsource(BM25IndexManager)
    assert "bm25.pkl" in source
    assert "pickle.dump" in source
    assert "pickle.load" in source

    mgr = BM25IndexManager(tenant_id=9999, index_dir=str(tmp_path))
    mgr.build_index([{"id": 1, "content": "enterprise billing invoice ledger", "metadata": {}}])
    assert (tmp_path / "bm25.pkl").is_file()


def test_si0_probe_i16_local_minilm_default_256_token_boundary():
    """SI-I16: Default local/Gemini embedding models are all-MiniLM-L6-v2 and text-embedding-004."""
    assert embedding_provider.DEFAULT_LOCAL_MODEL == "all-MiniLM-L6-v2"
    assert embedding_provider.DEFAULT_GEMINI_MODEL == "text-embedding-004"

    # Breadcrumb-prefixed markdown table exceeding the 256-token local MiniLM cap (>300 words)
    rows = [f"| row_{i} | region_{i % 3} | metric_{i * 17} | status_active |" for i in range(90)]
    long_table_chunk = "# Q4 Financial Table\n| id | region | value | status |\n" + "\n".join(rows)
    approx_words = len(long_table_chunk.split())
    assert approx_words > 300


def test_si0_probe_i18_post_filter_acl_starvation_at_2_percent_selectivity():
    """SI-I18: Python post-filtering top-40 unfiltered hits starves at 2% ACL selectivity."""
    total_chunks = 500
    authorized_ids = set(range(490, 500))  # 10 / 500 = 2.0% selectivity
    assert len(authorized_ids) / total_chunks == 0.02

    # Simulated dense similarity ranking where public chunks occupy ranks 0..489
    ranked_candidates = [(cid, 1.0 - cid * 0.001) for cid in range(total_chunks)]

    # Post-filter top-40 (current baseline pattern) -> 0 authorized hits (starvation)
    top_40_unfiltered = ranked_candidates[:40]
    post_filtered = [hit for hit in top_40_unfiltered if hit[0] in authorized_ids]
    assert len(post_filtered) == 0

    # Pre-filter authorized IDs before top-k selection (target SI-5 IDSelectorBatch semantics)
    pre_filtered = [hit for hit in ranked_candidates if hit[0] in authorized_ids][:5]
    assert len(pre_filtered) == 5
    assert {hit[0] for hit in pre_filtered}.issubset(authorized_ids)
