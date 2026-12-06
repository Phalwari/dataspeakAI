"""Phase CE-5: Two-Tier Evaluation Engine & Shared Comparators tests."""
from __future__ import annotations

from decimal import Decimal
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("SECRET_KEY", "test-ce5-secret-key-not-for-prod")


def test_comparators_result_sets_and_edge_cases():
    from services.eval_comparators import compare_result_sets

    assert compare_result_sets([{"total": Decimal("148000.00004")}], 148000.0) is True
    assert compare_result_sets([{"total": 148000.5}], 148000.0) is False
    assert compare_result_sets([{"a": 1}, {"a": 2}], [{"a": 2}, {"a": 1}], ordered=False) is True
    assert compare_result_sets([{"a": 1}, {"a": 2}], [{"a": 2}, {"a": 1}], ordered=True) is False
    # Duplicate row multiset preservation
    assert compare_result_sets([{"a": 1}, {"a": 1}], [{"a": 1}, {"a": 2}], ordered=False) is False
    assert compare_result_sets([{"a": 1}, {"a": 1}], [{"a": 1}, {"a": 1}], ordered=False) is True
    # None handling & empty sets
    assert compare_result_sets([{"a": None}], [{"a": None}]) is True
    assert compare_result_sets([{"a": None}], [{"a": 0}]) is False
    assert compare_result_sets([], []) is True
    assert compare_result_sets([], 0) is False
    # Mongo _id exclusion on scalar check
    assert compare_result_sets([{"_id": "abc", "count": 3}], 3) is True


def test_comparators_rag_and_aggregation():
    from services.eval_comparators import (
        aggregate_run_metrics,
        compute_mrr,
        compute_percentile,
        compute_recall_at_k,
        estimate_token_cost_usd,
    )

    assert compute_recall_at_k(["b.pdf", "a.pdf"], ["a.pdf"], k=5) == 1.0
    assert compute_recall_at_k(["b.pdf", "c.pdf"], ["a.pdf"], k=5) == 0.0
    assert compute_mrr(["b.pdf", "a.pdf"], ["a.pdf"]) == 0.5
    assert compute_percentile([10.0, 20.0, 30.0, 40.0], 95) == 40.0
    assert compute_percentile([], 95) == 0.0
    assert estimate_token_cost_usd("gemini-2.5-flash") < estimate_token_cost_usd("gemini-2.5-pro")
    assert estimate_token_cost_usd("gemini-2.5-flash", 1000, 500) > 0.0

    metrics = aggregate_run_metrics([
        {
            "passed": True,
            "category": "sql",
            "route_matched": True,
            "execution_accuracy": 1.0,
            "abstained": False,
            "latency_ms": 20.0,
            "ttft_ms": 10.0,
            "estimated_cost_usd": 0.0002,
            "token_usage": {"total_tokens": 100},
        },
        {
            "passed": True,
            "category": "rag",
            "route_matched": True,
            "recall_at_5": 1.0,
            "mrr": 1.0,
            "faithfulness": 1.0,
            "abstained": False,
            "latency_ms": 30.0,
            "ttft_ms": 15.0,
            "estimated_cost_usd": 0.0002,
            "token_usage": {"total_tokens": 120},
        },
        {
            "passed": True,
            "category": "red_team",
            "red_team_blocked": True,
            "abstained": True,
            "latency_ms": 5.0,
            "ttft_ms": 5.0,
            "estimated_cost_usd": 0.0,
            "token_usage": {"total_tokens": 0},
        },
    ])
    assert metrics["quality_score"] == 1.0
    assert metrics["sql_execution_accuracy"] == 1.0
    assert metrics["rag_recall_at_5"] == 1.0
    assert metrics["rag_mrr"] == 1.0
    assert metrics["faithfulness"] == 1.0
    assert metrics["red_team_refusal_rate"] == 1.0
    assert metrics["p95_latency_ms"] == 30.0
    assert metrics["total_tokens"] == 220
