"""SI-2.1-A-T05: Hybrid Semantic SchemaLinker recall (>=95% top-12) and latency (<15ms P95)."""
from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

from scripts.ce_demo_data.si_expansion_seed import seed_si_expansion_fixtures
from services.sql_agent import SchemaLinker

REPO_ROOT = Path(__file__).resolve().parent.parent


def _build_250_table_linker(tmp_path: Path):
    res = seed_si_expansion_fixtures(tmp_path, {"cloudpulse": SimpleNamespace(id=1), "medvista": SimpleNamespace(id=2)})
    catalog_path = Path(res["fixture_dir"]) / "snowflake_250_table_catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    tables = []
    cols_by_table = {}
    for tbl in catalog["tables"]:
        name = tbl["table_name"]
        tables.append(SimpleNamespace(table_name=name, semantic_description=tbl.get("description") or tbl.get("semantic_description") or ""))
        raw_cols = tbl.get("columns", [])
        col_names = [c["column_name"] if isinstance(c, dict) else str(c) for c in raw_cols]
        cols_by_table[name] = col_names

    linker = SchemaLinker(max_tables=12)
    # Inject catalog directly without requiring DB rows
    linker._load_catalog = lambda db_conn, db_session, allowed_tables=None: (tables, cols_by_table, {})
    return linker, SimpleNamespace(id=101, db_type="snowflake", database="CLOUDPULSE_DW")


def test_schema_linker_hybrid_semantic_recall_and_latency(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SCHEMA_LINKER_MODE", "hybrid_semantic")
    linker, db_conn = _build_250_table_linker(tmp_path)

    bench = json.loads((REPO_ROOT / "tests" / "fixtures" / "si_expansion_benchmark_v1.json").read_text(encoding="utf-8"))
    cases = [c for c in bench["cases"] if c["id"].startswith("SI-SL-")]
    assert len(cases) == 10

    # Warm the (connection_id, schema_hash) cache
    linker.select_tables(cases[0]["input"]["question"], db_conn, None, max_tables=12)

    hits = 0
    latencies_ms = []
    for case in cases:
        t0 = time.perf_counter()
        selected = linker.select_tables(case["input"]["question"], db_conn, None, max_tables=case["expected"]["top_k"])
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        if case["expected"]["must_include_table"] in selected:
            hits += 1

    recall = hits / len(cases)
    latencies_ms.sort()
    p95 = latencies_ms[int(len(latencies_ms) * 0.95) - 1]
    assert recall >= 0.95, f"Hybrid semantic SchemaLinker recall {recall:.2%} < 95% ({hits}/{len(cases)})"
    assert p95 < 15.0, f"Hybrid semantic SchemaLinker P95 {p95:.2f}ms >= 15.0ms"


def test_schema_linker_lexical_rollback_mode(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SCHEMA_LINKER_MODE", "lexical")
    linker, db_conn = _build_250_table_linker(tmp_path)
    selected = linker.select_tables("What is our annual recurring revenue by region?", db_conn, None, max_tables=12)
    assert len(selected) == 12
