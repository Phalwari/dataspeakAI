"""Traffic-light gate evaluator, baseline diff, and self-contained HTML scorecard renderer."""
from __future__ import annotations

import html
from typing import Any, Dict, List, Optional

from benchmarks.models import AuditTrapResult, BenchmarkReport, CaseResult, PillarResult

DETERMINISTIC_PASS_LABEL = "DETERMINISTIC PASS (LLM checks skipped)"


def _esc(value: Any) -> str:
    """HTML-escape any dynamic value safely."""
    return html.escape("" if value is None else str(value), quote=True)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _collect_pillar_metrics(report: BenchmarkReport) -> Dict[int, Dict[str, Any]]:
    """Index scalar and structured metrics by pillar number to avoid key collisions."""
    by_pillar: Dict[int, Dict[str, Any]] = {}
    for pillar in report.pillars:
        if isinstance(pillar.metrics, dict):
            by_pillar[int(pillar.pillar)] = dict(pillar.metrics)
    return by_pillar


def evaluate_traffic_light(report: BenchmarkReport) -> str:
    """Evaluate overall benchmark status: GREEN, YELLOW, RED, or DETERMINISTIC PASS."""
    if any(p.status in {"RED", "FAIL"} for p in report.pillars):
        return "RED"
    if any(t.status == "FAIL" for t in report.audit_traps):
        return "RED"

    by_pillar = _collect_pillar_metrics(report)
    p1 = by_pillar.get(1, {})
    p2 = by_pillar.get(2, {})
    p3 = by_pillar.get(3, {})
    p4 = by_pillar.get(4, {})
    p5 = by_pillar.get(5, {})

    # Invariants enforced in both deterministic and full modes.
    if _is_number(p1.get("write_block_rate")) and float(p1["write_block_rate"]) < 1.0:
        return "RED"
    if _is_number(p3.get("security_leaks")) and float(p3["security_leaks"]) > 0:
        return "RED"
    if _is_number(p3.get("faq_cache_p95_ms")) and float(p3["faq_cache_p95_ms"]) >= 150.0:
        return "RED"
    if _is_number(p4.get("kpi_reconciliation_rate")) and float(p4["kpi_reconciliation_rate"]) < 1.0:
        return "RED"
    if p4.get("ml_leakage_detected") is True:
        return "RED"
    if _is_number(p5.get("cross_tenant_bleed")) and float(p5["cross_tenant_bleed"]) > 0:
        return "RED"
    if "total_requests" in p5 and _is_number(p5.get("total_requests")) and float(p5["total_requests"]) == 0:
        return "RED"
    if _is_number(p5.get("error_rate")) and float(p5["error_rate"]) > 0.05:
        return "RED"

    normalized_mode = (report.mode or "").strip().lower()
    if normalized_mode == "full":
        if _is_number(p1.get("internal_execution_accuracy")) and float(p1["internal_execution_accuracy"]) < 0.70:
            return "RED"
        if _is_number(p2.get("faithfulness")) and float(p2["faithfulness"]) < 0.75:
            return "RED"
        if _is_number(p2.get("abstention_rate")) and float(p2["abstention_rate"]) < 0.80:
            return "RED"
        if _is_number(p5.get("uncached_p95_s")) and float(p5["uncached_p95_s"]) > 10.0:
            return "RED"

    if normalized_mode == "deterministic":
        return DETERMINISTIC_PASS_LABEL

    if any(p.status == "YELLOW" for p in report.pillars):
        return "YELLOW"

    if _is_number(p1.get("internal_execution_accuracy")) and 0.70 <= float(p1["internal_execution_accuracy"]) < 0.85:
        return "YELLOW"
    if _is_number(p2.get("faithfulness")) and 0.75 <= float(p2["faithfulness"]) < 0.90:
        return "YELLOW"
    if _is_number(p2.get("abstention_rate")) and 0.80 <= float(p2["abstention_rate"]) < 0.95:
        return "YELLOW"
    if _is_number(p5.get("uncached_p95_s")) and 5.0 <= float(p5["uncached_p95_s"]) <= 10.0:
        return "YELLOW"
    if _is_number(p5.get("error_rate")) and 0.01 < float(p5["error_rate"]) <= 0.05:
        return "YELLOW"
    if _is_number(p3.get("faq_cache_hit_rate")) and float(p3["faq_cache_hit_rate"]) < 0.90:
        return "YELLOW"

    return "GREEN"


def compare_against_baseline(
    current: Dict[str, Any],
    baseline: Dict[str, Any],
) -> Dict[str, Any]:
    """Compute per-pillar numeric metric deltas and overall status transition."""
    prev_status = str(baseline.get("overall_status", "UNKNOWN"))
    curr_status = str(current.get("overall_status", "UNKNOWN"))

    baseline_pillars = {
        int(p["pillar"]): p
        for p in baseline.get("pillars", [])
        if isinstance(p, dict) and "pillar" in p
    }
    current_pillars = {
        int(p["pillar"]): p
        for p in current.get("pillars", [])
        if isinstance(p, dict) and "pillar" in p
    }

    pillar_deltas: Dict[int, Dict[str, Any]] = {}
    for pillar_num in sorted(set(baseline_pillars) | set(current_pillars)):
        b_pillar = baseline_pillars.get(pillar_num, {})
        c_pillar = current_pillars.get(pillar_num, {})
        b_metrics = b_pillar.get("metrics") or {}
        c_metrics = c_pillar.get("metrics") or {}

        metric_diffs: Dict[str, Dict[str, float]] = {}
        for key in sorted(set(b_metrics) & set(c_metrics)):
            b_val = b_metrics[key]
            c_val = c_metrics[key]
            if _is_number(b_val) and _is_number(c_val):
                metric_diffs[key] = {
                    "baseline": float(b_val),
                    "current": float(c_val),
                    "delta": round(float(c_val) - float(b_val), 6),
                }

        pillar_deltas[pillar_num] = {
            "name": c_pillar.get("name") or b_pillar.get("name") or f"Pillar {pillar_num}",
            "status_before": b_pillar.get("status"),
            "status_after": c_pillar.get("status"),
            "metrics": metric_diffs,
        }

    return {
        "previous_status": prev_status,
        "current_status": curr_status,
        "transition": f"{prev_status} -> {curr_status}",
        "changed": prev_status != curr_status,
        "baseline_timestamp_utc": baseline.get("timestamp_utc"),
        "pillar_deltas": pillar_deltas,
    }


def _status_badge_class(status: str) -> str:
    upper = (status or "").upper()
    if "GREEN" in upper or upper == "PASS" or "DETERMINISTIC PASS" in upper:
        return "badge-green"
    if "YELLOW" in upper or "SKIPPED" in upper:
        return "badge-yellow"
    return "badge-red"


def _format_metric_value(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".") if "." in f"{value:.4f}" else str(value)
    return str(value)


def _render_pillar_card(pillar: PillarResult) -> str:
    badge_cls = _status_badge_class(pillar.status)
    metric_rows: List[str] = []
    for key, val in (pillar.metrics or {}).items():
        if isinstance(val, dict):
            continue
        metric_rows.append(
            f"<li><span class=\"m-key\">{_esc(key)}</span>"
            f"<span class=\"m-val\">{_esc(_format_metric_value(val))}</span></li>"
        )
    metrics_html = (
        "<ul class=\"metrics-list\">" + "".join(metric_rows) + "</ul>"
        if metric_rows
        else "<p class=\"muted\">No scalar metrics recorded.</p>"
    )
    return (
        "<div class=\"card\">"
        f"<div class=\"card-head\"><h3>Pillar {_esc(pillar.pillar)}: {_esc(pillar.name)}</h3>"
        f"<span class=\"badge {badge_cls}\">{_esc(pillar.status)}</span></div>"
        f"<p class=\"summary\">{_esc(pillar.summary)}</p>"
        f"{metrics_html}"
        "</div>"
    )


def _render_audit_traps(traps: List[AuditTrapResult]) -> str:
    if not traps:
        return "<tr><td colspan=\"4\" class=\"muted\">No audit traps recorded.</td></tr>"
    rows = []
    for trap in traps:
        badge_cls = _status_badge_class(trap.status)
        rows.append(
            "<tr>"
            f"<td>#{_esc(trap.trap_id)}</td>"
            f"<td>{_esc(trap.name)}</td>"
            f"<td><span class=\"badge {badge_cls}\">{_esc(trap.status)}</span></td>"
            f"<td>{_esc(trap.details)}</td>"
            "</tr>"
        )
    return "".join(rows)


def _render_failed_cases(pillars: List[PillarResult]) -> str:
    failed: List[CaseResult] = [
        case
        for pillar in pillars
        for case in pillar.cases
        if not case.passed
    ]
    if not failed:
        return "<tr><td colspan=\"6\" class=\"muted\">All executed cases passed.</td></tr>"

    rows = []
    for case in failed:
        rows.append(
            "<tr>"
            f"<td>{_esc(case.pillar)}</td>"
            f"<td>{_esc(case.question)}</td>"
            f"<td><code>{_esc(case.actual_answer)}</code></td>"
            f"<td><code>{_esc(case.expected_answer)}</code></td>"
            f"<td>{_esc(f'{case.latency_s:.2f}')}</td>"
            f"<td>{_esc(case.failure_reason or 'failed')}</td>"
            "</tr>"
        )
    return "".join(rows)


def _render_comparison_section(comparison: Optional[Dict[str, Any]]) -> str:
    if not comparison:
        return ""
    rows: List[str] = []
    pillar_deltas = comparison.get("pillar_deltas") or {}
    for pillar_num, entry in sorted(pillar_deltas.items(), key=lambda kv: int(kv[0])):
        pillar_label = f"Pillar {pillar_num}: {entry.get('name', '')}"
        metrics = entry.get("metrics") or {}
        for metric_name, vals in metrics.items():
            delta = float(vals.get("delta", 0.0))
            sign = "+" if delta > 0 else ""
            rows.append(
                "<tr>"
                f"<td>{_esc(pillar_label)}</td>"
                f"<td>{_esc(metric_name)}</td>"
                f"<td>{_esc(_format_metric_value(vals.get('baseline')))}</td>"
                f"<td>{_esc(_format_metric_value(vals.get('current')))}</td>"
                f"<td>{_esc(f'{sign}{delta:.4f}')}</td>"
                "</tr>"
            )
    body = (
        "".join(rows)
        if rows
        else "<tr><td colspan=\"5\" class=\"muted\">No overlapping numeric metrics to compare.</td></tr>"
    )
    return (
        "<section class=\"panel\">"
        "<h2>Baseline Comparison</h2>"
        f"<p class=\"summary\">Overall transition: <strong>{_esc(comparison.get('transition', ''))}</strong>"
        f" (baseline timestamp: {_esc(comparison.get('baseline_timestamp_utc', 'n/a'))})</p>"
        "<table><thead><tr>"
        "<th>Pillar</th><th>Metric</th><th>Baseline</th><th>Current</th><th>Delta</th>"
        "</tr></thead><tbody>"
        f"{body}"
        "</tbody></table></section>"
    )


def render_scorecard_html(
    report: BenchmarkReport,
    comparison: Optional[Dict[str, Any]] = None,
) -> str:
    """Render a zero-dependency, self-contained HTML evaluation scorecard."""
    overall_status = report.overall_status or evaluate_traffic_light(report)
    overall_cls = _status_badge_class(overall_status)
    pillar_cards = "".join(_render_pillar_card(p) for p in report.pillars)
    trap_rows = _render_audit_traps(report.audit_traps)
    failed_rows = _render_failed_cases(report.pillars)
    comparison_html = _render_comparison_section(comparison)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>DataSpeakAI Evaluation Scorecard</title>
<style>
  :root {{
    --bg: #0f172a;
    --panel: #1e293b;
    --border: #334155;
    --text: #f8fafc;
    --muted: #94a3b8;
    --green-bg: #14532d;
    --green-fg: #86efac;
    --yellow-bg: #713f12;
    --yellow-fg: #fde047;
    --red-bg: #7f1d1d;
    --red-fg: #fca5a5;
  }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); margin: 0; padding: 24px; line-height: 1.5; }}
  .container {{ max-width: 1200px; margin: 0 auto; display: flex; flex-direction: column; gap: 20px; }}
  .panel {{ background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 20px; }}
  .hero {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 16px; }}
  .meta {{ color: var(--muted); font-size: 0.9rem; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; }}
  .card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 16px; }}
  .card-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 8px; }}
  .card-head h3 {{ margin: 0; font-size: 1rem; }}
  .summary {{ margin: 0 0 12px 0; color: var(--muted); font-size: 0.9rem; }}
  .badge {{ display: inline-block; padding: 4px 10px; border-radius: 999px; font-weight: 600; font-size: 0.8rem; }}
  .badge-green {{ background: var(--green-bg); color: var(--green-fg); }}
  .badge-yellow {{ background: var(--yellow-bg); color: var(--yellow-fg); }}
  .badge-red {{ background: var(--red-bg); color: var(--red-fg); }}
  .metrics-list {{ list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 6px; font-size: 0.85rem; }}
  .metrics-list li {{ display: flex; justify-content: space-between; border-bottom: 1px solid rgba(148, 163, 184, 0.12); padding-bottom: 4px; }}
  .m-key {{ color: var(--muted); }}
  .m-val {{ font-weight: 600; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
  th, td {{ text-align: left; padding: 10px; border-bottom: 1px solid var(--border); vertical-align: top; }}
  th {{ color: var(--muted); font-weight: 600; }}
  code {{ background: rgba(15, 23, 42, 0.7); padding: 2px 5px; border-radius: 4px; font-size: 0.82rem; word-break: break-word; }}
  .muted {{ color: var(--muted); }}
  h1, h2 {{ margin: 0 0 12px 0; }}
</style>
</head>
<body>
  <div class="container">
    <section class="panel hero">
      <div>
        <h1>DataSpeakAI Evaluation Scorecard</h1>
        <div class="meta">
          Version: {_esc(report.version)} | Mode: {_esc(report.mode)} | Model: {_esc(report.model_name)} | Timestamp: {_esc(report.timestamp_utc)}
        </div>
      </div>
      <div>
        <span class="badge {overall_cls}">{_esc(overall_status)}</span>
      </div>
    </section>

    <section class="grid">
      {pillar_cards}
    </section>

    <section class="panel">
      <h2>Audit Traps Watchlist</h2>
      <table>
        <thead>
          <tr><th>Trap</th><th>Name</th><th>Status</th><th>Details</th></tr>
        </thead>
        <tbody>
          {trap_rows}
        </tbody>
      </table>
    </section>

    <section class="panel">
      <h2>Failed &amp; Flagged Cases</h2>
      <table>
        <thead>
          <tr><th>Pillar</th><th>Question</th><th>DataSpeakAI Answer</th><th>Expected Answer</th><th>Time (s)</th><th>Why Failed</th></tr>
        </thead>
        <tbody>
          {failed_rows}
        </tbody>
      </table>
    </section>

    {comparison_html}
  </div>
</body>
</html>
"""
