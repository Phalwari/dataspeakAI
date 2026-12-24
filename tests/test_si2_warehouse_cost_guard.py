"""SI-2.1-B-T01..T03: Pre-flight WarehouseCostGuard parsers, 15 SI-WH-* cases, NULL 1 GiB fallback & CTE hoisting."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from services import sql_engine
from services.warehouse_cost_guard import (
    DEFAULT_MAX_BYTES_SCANNED,
    WarehouseCostGuard,
    WarehouseCostLimitExceeded,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_parse_estimate_all_five_dialects():
    assert WarehouseCostGuard.parse_estimate("bigquery", {"totalBytesProcessed": "2048"}) == 2048
    assert WarehouseCostGuard.parse_estimate("snowflake", {"GlobalStats": {"bytesAssigned": 4096}}) == 4096
    assert WarehouseCostGuard.parse_estimate("redshift", [{"Plan": {"Plan Rows": 1000, "Plan Width": 64}}]) == 64000
    assert WarehouseCostGuard.parse_estimate("clickhouse", {"estimated_bytes": 8192}) == 8192
    assert WarehouseCostGuard.parse_estimate("clickhouse", "marks: 10, rows: 1000, bytes: 16384") == 16384
    assert WarehouseCostGuard.parse_estimate("databricks", {"estimatedBytes": 32768}) == 32768


def test_null_max_bytes_scanned_falls_back_to_1_gib(monkeypatch):
    monkeypatch.delenv("WAREHOUSE_DEFAULT_MAX_BYTES_SCANNED", raising=False)
    monkeypatch.setenv("WAREHOUSE_COST_GUARD_MODE", "enforce")
    conn = SimpleNamespace(db_type="snowflake", max_bytes_scanned=None)
    res = WarehouseCostGuard.estimate_and_check(
        conn,
        "SELECT 1",
        explain_payload={"GlobalStats": {"bytesAssigned": DEFAULT_MAX_BYTES_SCANNED}},
    )
    assert res.allowed is True
    assert res.cap_bytes == 1_073_741_824

    with pytest.raises(WarehouseCostLimitExceeded) as exc_info:
        WarehouseCostGuard.estimate_and_check(
            conn,
            "SELECT * FROM big_table",
            explain_payload={"GlobalStats": {"bytesAssigned": DEFAULT_MAX_BYTES_SCANNED + 1}},
        )
    assert "partition" in exc_info.value.suggestion.lower() or "date" in exc_info.value.suggestion.lower()


def test_all_15_si_wh_benchmark_cases(monkeypatch):
    bench = json.loads((REPO_ROOT / "tests" / "fixtures" / "si_expansion_benchmark_v1.json").read_text(encoding="utf-8"))
    cases = [c for c in bench["cases"] if c["id"].startswith("SI-WH-")]
    assert len(cases) == 15

    for case in cases:
        inp = case["input"]
        exp = case["expected"]
        dialect = inp["dialect"]
        kind = case["kind"]

        if kind == "readonly_reject":
            ok, _ = sql_engine.validate_read_only_sql(inp["sql"], dialect=dialect)
            assert ok is False, f"{case['id']} should reject write SQL"
            continue

        cap = inp.get("cap_bytes", DEFAULT_MAX_BYTES_SCANNED)
        conn = SimpleNamespace(db_type=dialect, max_bytes_scanned=cap)

        if kind == "fail_closed_explain_err":
            monkeypatch.setenv("WAREHOUSE_COST_GUARD_MODE", "block_all_unestimated")

            def _boom(_sql: str):
                raise RuntimeError(inp["explain_error"])

            with pytest.raises(WarehouseCostLimitExceeded):
                WarehouseCostGuard.estimate_and_check(conn, "SELECT * FROM fct_arr_rev_v3", explain_fn=_boom)
            continue

        monkeypatch.setenv("WAREHOUSE_COST_GUARD_MODE", "enforce")
        payload = {"estimated_bytes": inp["estimated_bytes"]}
        if exp["execute"]:
            res = WarehouseCostGuard.estimate_and_check(conn, "SELECT 1", explain_payload=payload)
            assert res.allowed is True, f"{case['id']} expected allow"
        else:
            with pytest.raises(WarehouseCostLimitExceeded):
                WarehouseCostGuard.estimate_and_check(conn, "SELECT * FROM big_tbl", explain_payload=payload)


def test_disabled_mode_bypasses_cost_guard(monkeypatch):
    monkeypatch.setenv("WAREHOUSE_COST_GUARD_MODE", "disabled")
    conn = SimpleNamespace(db_type="bigquery", max_bytes_scanned=1024)
    res = WarehouseCostGuard.estimate_and_check(
        conn,
        "SELECT * FROM huge_tbl",
        explain_payload={"totalBytesProcessed": 999_999_999_999},
    )
    assert res.allowed is True
    assert res.mode == "disabled"
