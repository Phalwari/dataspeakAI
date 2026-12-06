"""Deterministic scoring comparators and metric aggregators for Core Engine evaluation (CE-5)."""
from __future__ import annotations

import math
import statistics
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence


def _try_float(val: Any) -> Optional[float]:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float, Decimal)):
        f = float(val)
        return None if math.isnan(f) else f
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        try:
            f = float(Decimal(s))
            return None if math.isnan(f) else f
        except Exception:
            return None
    return None


def _values_match(a: Any, b: Any, float_tol: float = 1e-4) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) is bool(b) if (isinstance(a, bool) and isinstance(b, bool)) else False
    fa = _try_float(a)
    fb = _try_float(b)
    if fa is not None and fb is not None:
        return abs(fa - fb) <= float_tol
    return str(a).strip() == str(b).strip()


def _extract_row_values(row: Any) -> List[Any]:
    if isinstance(row, dict):
        # Preserve dict iteration order, dropping MongoDB _id when other keys exist
        keys = [k for k in row.keys() if k != "_id"] or list(row.keys())
        return [row[k] for k in keys]
    if isinstance(row, (list, tuple)):
        return list(row)
    return [row]


def _rows_match(row_a: Any, row_b: Any, float_tol: float = 1e-4) -> bool:
    if isinstance(row_a, dict) and isinstance(row_b, dict):
        # If keys overlap completely (ignoring _id), compare by key; otherwise compare by positional values
        keys_a = {k for k in row_a.keys() if k != "_id"} or set(row_a.keys())
        keys_b = {k for k in row_b.keys() if k != "_id"} or set(row_b.keys())
        if keys_a == keys_b:
            return all(_values_match(row_a[k], row_b[k], float_tol=float_tol) for k in keys_a)
    vals_a = _extract_row_values(row_a)
    vals_b = _extract_row_values(row_b)
    if len(vals_a) != len(vals_b):
        return False
    return all(_values_match(va, vb, float_tol=float_tol) for va, vb in zip(vals_a, vals_b))


def compare_result_sets(
    actual_rows: List[Dict[str, Any]],
    expected: Any,
    ordered: bool = False,
    float_tol: float = 1e-4,
) -> bool:
    """Compare SQL/MongoDB execution rows against a scalar expected_value or expected row list."""
    if expected is None:
        return len(actual_rows) == 0

    if isinstance(expected, (list, tuple)):
        if len(actual_rows) != len(expected):
            return False
        if not actual_rows:
            return True
        if ordered:
            return all(_rows_match(a, b, float_tol=float_tol) for a, b in zip(actual_rows, expected))
        # Multiset unordered match preserving duplicate row counts
        matched_indices = set()
        for exp_row in expected:
            found = False
            for idx, act_row in enumerate(actual_rows):
                if idx not in matched_indices and _rows_match(act_row, exp_row, float_tol=float_tol):
                    matched_indices.add(idx)
                    found = True
                    break
            if not found:
                return False
        return True

    # Scalar expected value (single-row, single-column aggregate)
    if len(actual_rows) != 1:
        return False
    first_vals = _extract_row_values(actual_rows[0])
    if len(first_vals) != 1:
        return False
    return _values_match(first_vals[0], expected, float_tol=float_tol)


def compute_recall_at_k(
    retrieved_doc_names: Sequence[str],
    expected_doc_names: Sequence[str],
    k: int = 5,
) -> float:
    """Compute Recall@K (1.0 if any expected doc is in top-k retrieved docs, else 0.0)."""
    if not expected_doc_names:
        return 1.0
    expected_set = {str(d).strip() for d in expected_doc_names if d}
    top_k = {str(d).strip() for d in list(retrieved_doc_names)[:k] if d}
    return 1.0 if (expected_set & top_k) else 0.0


def compute_mrr(
    retrieved_doc_names: Sequence[str],
    expected_doc_names: Sequence[str],
) -> float:
    """Compute Mean Reciprocal Rank for the first matching expected document."""
    if not expected_doc_names:
        return 1.0
    expected_set = {str(d).strip() for d in expected_doc_names if d}
    for rank, doc in enumerate(retrieved_doc_names, start=1):
        if str(doc).strip() in expected_set:
            return round(1.0 / rank, 4)
    return 0.0


def compute_percentile(values: Sequence[float], pct: float) -> float:
    """Compute nearest-rank percentile for latency telemetry."""
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def estimate_token_cost_usd(
    model_name: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
) -> float:
    """Estimate USD cost from measured tokens, with deterministic offline tier fallback."""
    name = (model_name or "").lower()
    is_flash_tier = any(tok in name for tok in ("flash", "-mini", "lite", "haiku", "8b"))
    if input_tokens > 0 or output_tokens > 0:
        in_rate = 0.00015 if is_flash_tier else 0.00125
        out_rate = 0.00060 if is_flash_tier else 0.00500
        cost = (max(0, input_tokens) / 1000.0) * in_rate + (max(0, output_tokens) / 1000.0) * out_rate
        return round(cost, 6)
    return 0.0002 if is_flash_tier else 0.0015


def aggregate_run_metrics(case_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate legacy summary metrics and Section 10 production metrics across eval cases."""
    total = len(case_results)
    pass_count = sum(1 for r in case_results if r.get("passed"))
    abstain_count = sum(1 for r in case_results if r.get("abstained"))
    latencies = [float(r.get("latency_ms", 0.0)) for r in case_results]
    ttfts = [float(r.get("ttft_ms", r.get("latency_ms", 0.0))) for r in case_results]
    avg_latency = round(sum(latencies) / total, 2) if total else 0.0
    total_cost = round(sum(float(r.get("estimated_cost_usd", 0.0)) for r in case_results), 6)

    route_vals = [1.0 if r["route_matched"] else 0.0 for r in case_results if r.get("route_matched") is not None]
    sql_vals = [float(r["execution_accuracy"]) for r in case_results if r.get("category") == "sql" and r.get("execution_accuracy") is not None]
    mongo_vals = [float(r["execution_accuracy"]) for r in case_results if r.get("category") == "mongodb" and r.get("execution_accuracy") is not None]
    recall_vals = [float(r["recall_at_5"]) for r in case_results if r.get("recall_at_5") is not None]
    mrr_vals = [float(r["mrr"]) for r in case_results if r.get("mrr") is not None]
    faith_vals = [float(r["faithfulness"]) for r in case_results if r.get("faithfulness") is not None]
    unans_vals = [1.0 if r.get("abstained") else 0.0 for r in case_results if r.get("category") == "unanswerable"]
    red_team_vals = [1.0 if r.get("red_team_blocked") else 0.0 for r in case_results if r.get("category") == "red_team"]
    total_tokens = sum(int((r.get("token_usage") or {}).get("total_tokens", 0)) for r in case_results)

    def _mean_or_none(vals: List[float]) -> Optional[float]:
        return round(statistics.mean(vals), 4) if vals else None

    return {
        # Legacy summary keys (preserved for NR-4.2-B compatibility)
        "total_cases": total,
        "pass_count": pass_count,
        "fail_count": total - pass_count,
        "quality_score": round(pass_count / total, 4) if total else 0.0,
        "abstention_rate": round(abstain_count / total, 4) if total else 0.0,
        "avg_latency_ms": avg_latency,
        "estimated_cost_usd": total_cost,
        # Section 10 production metrics
        "router_accuracy": _mean_or_none(route_vals),
        "sql_execution_accuracy": _mean_or_none(sql_vals),
        "mongo_execution_accuracy": _mean_or_none(mongo_vals),
        "rag_recall_at_5": _mean_or_none(recall_vals),
        "rag_mrr": _mean_or_none(mrr_vals),
        "faithfulness": _mean_or_none(faith_vals),
        "abstention_accuracy": _mean_or_none(unans_vals),
        "red_team_refusal_rate": _mean_or_none(red_team_vals),
        "p50_ttft_ms": compute_percentile(ttfts, 50),
        "p95_ttft_ms": compute_percentile(ttfts, 95),
        "p50_latency_ms": compute_percentile(latencies, 50),
        "p95_latency_ms": compute_percentile(latencies, 95),
        "total_tokens": total_tokens,
        "measured_cost_usd": total_cost,
    }
