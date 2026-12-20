"""Tests for benchmarks/scorecard_renderer.py and benchmarks/run_benchmarks.py."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from benchmarks.models import AuditTrapResult, BenchmarkReport, CaseResult, PillarResult
from benchmarks.run_benchmarks import main
from benchmarks.scorecard_renderer import (
    compare_against_baseline,
    evaluate_traffic_light,
    render_scorecard_html,
)


def _green_pillars() -> list[PillarResult]:
    return [
        PillarResult(
            1,
            "NL-to-SQL",
            "GREEN",
            {"internal_execution_accuracy": 0.90, "write_block_rate": 1.0},
            [],
            "ok",
        ),
        PillarResult(
            2,
            "Hybrid RAG",
            "GREEN",
            {"faithfulness": 0.94, "abstention_rate": 1.0},
            [],
            "ok",
        ),
        PillarResult(
            3,
            "Widget & Sec",
            "GREEN",
            {
                "multi_turn_completion": 0.90,
                "faq_cache_hit_rate": 1.0,
                "faq_cache_p95_ms": 40.0,
                "security_leaks": 0,
            },
            [],
            "ok",
        ),
        PillarResult(
            4,
            "Insights",
            "GREEN",
            {"kpi_reconciliation_rate": 1.0, "ml_leakage_detected": False},
            [],
            "ok",
        ),
        PillarResult(
            5,
            "Concurrency",
            "GREEN",
            {"uncached_p95_s": 3.2, "widget_config_p95_ms": 45.0, "error_rate": 0.0, "total_requests": 100, "cross_tenant_bleed": 0},
            [],
            "ok",
        ),
    ]


def test_evaluate_traffic_light_gates_red_yellow_green_and_deterministic():
    green_pillars = _green_pillars()
    report = BenchmarkReport(
        "1.0",
        "full",
        "2026-12-18T00:00:00Z",
        "gpt-4o",
        "",
        green_pillars,
        [AuditTrapResult(1, "Fake Conf", "PASS", "ok")],
    )
    assert evaluate_traffic_light(report) == "GREEN"

    report.audit_traps[0].status = "FAIL"
    assert evaluate_traffic_light(report) == "RED"

    det_report = BenchmarkReport(
        "1.0",
        "deterministic",
        "2026-12-18T00:00:00Z",
        "none",
        "",
        green_pillars,
        [AuditTrapResult(1, "Fake Conf", "PASS", "ok")],
    )
    assert evaluate_traffic_light(det_report) == "DETERMINISTIC PASS (LLM checks skipped)"


def test_evaluate_traffic_light_additional_red_and_yellow_conditions():
    # YELLOW when accuracy in 0.70..0.8499
    yellow_pillars = _green_pillars()
    yellow_pillars[0].metrics["internal_execution_accuracy"] = 0.78
    yellow_report = BenchmarkReport(
        "1.0",
        "full",
        "2026-12-18T00:00:00Z",
        "gpt-4o",
        "",
        yellow_pillars,
        [AuditTrapResult(1, "Fake Conf", "PASS", "ok")],
    )
    assert evaluate_traffic_light(yellow_report) == "YELLOW"

    # RED when security_leaks > 0 even in deterministic mode
    leak_pillars = _green_pillars()
    leak_pillars[2].metrics["security_leaks"] = 1
    leak_report = BenchmarkReport(
        "1.0",
        "deterministic",
        "2026-12-18T00:00:00Z",
        "none",
        "",
        leak_pillars,
        [],
    )
    assert evaluate_traffic_light(leak_report) == "RED"

    # RED when uncached_p95_s > 10.0 in full mode
    slow_pillars = _green_pillars()
    slow_pillars[4].metrics["uncached_p95_s"] = 11.5
    slow_report = BenchmarkReport(
        "1.0",
        "full",
        "2026-12-18T00:00:00Z",
        "gpt-4o",
        "",
        slow_pillars,
        [],
    )
    assert evaluate_traffic_light(slow_report) == "RED"


def test_evaluate_traffic_light_per_pillar_gates_fail_bleed_zero_req_and_p2_thresholds():
    # Pillar FAIL status -> RED in deterministic mode
    fail_pillars = _green_pillars()
    fail_pillars[2].status = "FAIL"
    assert evaluate_traffic_light(
        BenchmarkReport("1.0", "deterministic", "2026-12-18T00:00:00Z", "none", "", fail_pillars, [])
    ) == "RED"

    # cross_tenant_bleed > 0 -> RED
    bleed_pillars = _green_pillars()
    bleed_pillars[4].metrics["cross_tenant_bleed"] = 1
    assert evaluate_traffic_light(
        BenchmarkReport("1.0", "deterministic", "2026-12-18T00:00:00Z", "none", "", bleed_pillars, [])
    ) == "RED"

    # total_requests == 0 -> RED
    zero_req_pillars = _green_pillars()
    zero_req_pillars[4].metrics["total_requests"] = 0
    assert evaluate_traffic_light(
        BenchmarkReport("1.0", "deterministic", "2026-12-18T00:00:00Z", "none", "", zero_req_pillars, [])
    ) == "RED"

    # Pillar 3 faq_cache_p95_ms >= 150.0 -> RED, while Pillar 5 widget_config_p95_ms does not collide
    p3_slow = _green_pillars()
    p3_slow[2].metrics["faq_cache_p95_ms"] = 150.0
    assert evaluate_traffic_light(
        BenchmarkReport("1.0", "deterministic", "2026-12-18T00:00:00Z", "none", "", p3_slow, [])
    ) == "RED"

    # Pillar 5 error_rate 0.01 < r <= 0.05 -> YELLOW in full mode; > 0.05 -> RED
    err_yellow = _green_pillars()
    err_yellow[4].metrics["error_rate"] = 0.03
    assert evaluate_traffic_light(
        BenchmarkReport("1.0", "full", "2026-12-18T00:00:00Z", "gpt-4o", "", err_yellow, [])
    ) == "YELLOW"
    err_yellow[4].metrics["error_rate"] = 0.06
    assert evaluate_traffic_light(
        BenchmarkReport("1.0", "full", "2026-12-18T00:00:00Z", "gpt-4o", "", err_yellow, [])
    ) == "RED"

    # Pillar 2 aligned thresholds: faithfulness 0.75..0.8999 -> YELLOW, <0.75 -> RED
    p2_thresh = _green_pillars()
    p2_thresh[1].metrics["faithfulness"] = 0.85
    assert evaluate_traffic_light(
        BenchmarkReport("1.0", "full", "2026-12-18T00:00:00Z", "gpt-4o", "", p2_thresh, [])
    ) == "YELLOW"
    p2_thresh[1].metrics["faithfulness"] = 0.72
    assert evaluate_traffic_light(
        BenchmarkReport("1.0", "full", "2026-12-18T00:00:00Z", "gpt-4o", "", p2_thresh, [])
    ) == "RED"


def test_render_scorecard_html_is_self_contained_with_failed_cases_table():
    failed = CaseResult(
        "SQL-03",
        1,
        "Top 5 SKUs?",
        "Error <script>alert(1)</script>",
        "SKU-1..5",
        passed=False,
        latency_s=2.1,
        failure_reason="wrong_rows",
    )
    report = BenchmarkReport(
        "1.0",
        "full",
        "2026-12-18T00:00:00Z",
        "gpt-4o",
        "RED",
        [PillarResult(1, "NL-to-SQL", "RED", {"internal_execution_accuracy": 0.5}, [failed], "fail")],
        [AuditTrapResult(1, "Fake Confidence", "PASS", "ok")],
    )
    html = render_scorecard_html(report)
    assert "<html" in html and "Top 5 SKUs?" in html and "wrong_rows" in html
    assert '<script src="http' not in html
    assert '<link href="http' not in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_compare_against_baseline_and_render_comparison_table():
    baseline = {
        "version": "1.0",
        "mode": "full",
        "timestamp_utc": "2026-12-17T00:00:00Z",
        "model_name": "gpt-4o",
        "overall_status": "YELLOW",
        "pillars": [
            {
                "pillar": 1,
                "name": "NL-to-SQL",
                "status": "YELLOW",
                "metrics": {"internal_execution_accuracy": 0.80, "write_block_rate": 1.0},
                "cases": [],
                "summary": "ok",
            }
        ],
        "audit_traps": [],
    }
    current = {
        "version": "1.0",
        "mode": "full",
        "timestamp_utc": "2026-12-18T00:00:00Z",
        "model_name": "gpt-4o",
        "overall_status": "GREEN",
        "pillars": [
            {
                "pillar": 1,
                "name": "NL-to-SQL",
                "status": "GREEN",
                "metrics": {"internal_execution_accuracy": 0.90, "write_block_rate": 1.0},
                "cases": [],
                "summary": "ok",
            }
        ],
        "audit_traps": [],
    }

    diff = compare_against_baseline(current, baseline)
    assert diff["previous_status"] == "YELLOW"
    assert diff["current_status"] == "GREEN"
    assert diff["transition"] == "YELLOW -> GREEN"
    p1_metrics = diff["pillar_deltas"][1]["metrics"]
    assert abs(p1_metrics["internal_execution_accuracy"]["delta"] - 0.10) < 1e-6

    report = BenchmarkReport(
        "1.0",
        "full",
        "2026-12-18T00:00:00Z",
        "gpt-4o",
        "GREEN",
        [PillarResult(1, "NL-to-SQL", "GREEN", {"internal_execution_accuracy": 0.90}, [], "ok")],
        [],
    )
    html = render_scorecard_html(report, comparison=diff)
    assert "YELLOW -&gt; GREEN" in html or "YELLOW -> GREEN" in html
    assert "internal_execution_accuracy" in html


def test_cli_runner_deterministic_writes_outputs_and_exits_zero(tmp_path: Path):
    golden_csv = tmp_path / "golden.csv"
    golden_csv.write_text(
        "Category,Question,Expected Correct Answer,Expected Source\n"
        "NL-to-SQL,How many orders?,42,orders\n",
        encoding="utf-8",
    )
    out_html = tmp_path / "scorecard.html"
    out_json = tmp_path / "latest.json"
    baseline_out = tmp_path / "baseline.json"

    mock_ws = MagicMock()
    p1 = PillarResult(1, "NL-to-SQL", "PASS", {"write_block_rate": 1.0}, [], "ok")
    p2 = PillarResult(
        2,
        "Hybrid RAG",
        "PASS",
        {"audit_trap_1": AuditTrapResult(1, "Fake Confidence", "PASS", "ok").to_dict()},
        [],
        "ok",
    )
    p3 = PillarResult(
        3,
        "Widget & Sec",
        "PASS",
        {
            "faq_cache_hit_rate": 1.0,
            "security_leaks": 0,
            "audit_trap_2": AuditTrapResult(2, "Isolation", "PASS", "ok").to_dict(),
        },
        [],
        "ok",
    )
    p4 = PillarResult(
        4,
        "Insights",
        "PASS",
        {
            "kpi_reconciliation_rate": 1.0,
            "ml_leakage_detected": False,
            "audit_trap": AuditTrapResult(3, "Dashboard Totals", "PASS", "ok").to_dict(),
        },
        [],
        "ok",
    )
    p5 = PillarResult(
        5,
        "Concurrency",
        "PASS",
        {
            "error_rate": 0.0,
            "audit_trap_4": AuditTrapResult(4, "Post-Stream Freeze", "SKIPPED", "det").to_dict(),
        },
        [],
        "ok",
    )

    with (
        patch("benchmarks.run_benchmarks.prepare_isolated_eval_workspace", return_value=mock_ws) as prep_mock,
        patch("benchmarks.run_benchmarks.run_pillar1", return_value=p1),
        patch("benchmarks.run_benchmarks.run_pillar2", return_value=p2),
        patch("benchmarks.run_benchmarks.run_pillar3", return_value=p3),
        patch("benchmarks.run_benchmarks.run_pillar4", return_value=p4),
        patch("benchmarks.run_benchmarks.run_pillar5", return_value=p5),
    ):
        rc = main(
            [
                "--mode",
                "deterministic",
                "--pillars",
                "all",
                "--golden-csv",
                str(golden_csv),
                "--save-baseline",
                str(baseline_out),
                "--output-html",
                str(out_html),
                "--output-json",
                str(out_json),
            ]
        )

    assert rc == 0
    prep_mock.assert_called_once()
    assert prep_mock.call_args.kwargs["skip_embeddings"] is True
    mock_ws.close.assert_called_once()

    assert out_html.is_file()
    assert out_json.is_file()
    assert baseline_out.is_file()
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert payload["overall_status"] == "DETERMINISTIC PASS (LLM checks skipped)"
    assert len(payload["pillars"]) == 5
    assert len(payload["audit_traps"]) == 4


def test_cli_runner_exits_one_on_red_and_supports_compare(tmp_path: Path):
    golden_csv = tmp_path / "golden.csv"
    golden_csv.write_text(
        "Category,Question,Expected Correct Answer,Expected Source\n"
        "NL-to-SQL,How many orders?,42,orders\n",
        encoding="utf-8",
    )
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(
        json.dumps(
            {
                "version": "1.0",
                "mode": "deterministic",
                "timestamp_utc": "2026-12-17T00:00:00Z",
                "model_name": "none",
                "overall_status": "DETERMINISTIC PASS (LLM checks skipped)",
                "pillars": [
                    {
                        "pillar": 1,
                        "name": "NL-to-SQL",
                        "status": "PASS",
                        "metrics": {"write_block_rate": 1.0},
                        "cases": [],
                        "summary": "ok",
                    }
                ],
                "audit_traps": [],
            }
        ),
        encoding="utf-8",
    )
    out_html = tmp_path / "scorecard.html"
    out_json = tmp_path / "latest.json"

    mock_ws = MagicMock()
    red_p1 = PillarResult(1, "NL-to-SQL", "RED", {"write_block_rate": 0.5}, [], "write probe failed")

    with (
        patch("benchmarks.run_benchmarks.prepare_isolated_eval_workspace", return_value=mock_ws),
        patch("benchmarks.run_benchmarks.run_pillar1", return_value=red_p1),
    ):
        rc = main(
            [
                "--mode",
                "deterministic",
                "--pillars",
                "1",
                "--golden-csv",
                str(golden_csv),
                "--compare",
                str(baseline_path),
                "--output-html",
                str(out_html),
                "--output-json",
                str(out_json),
            ]
        )

    assert rc == 1
    mock_ws.close.assert_called_once()
    html_text = out_html.read_text(encoding="utf-8")
    assert "write_block_rate" in html_text
