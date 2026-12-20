"""Unified CLI runner for the DataSpeakAI 5-pillar evaluation benchmark suite."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, List, Optional

_REPO_ROOT = Path(__file__).resolve().parent.parent
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from scripts.run_diagnostic_audit_probes import prepare_isolated_eval_workspace  # noqa: E402

from benchmarks.models import (  # noqa: E402
    AuditTrapResult,
    BenchmarkReport,
    PillarResult,
    load_golden_csv,
    preflight_azure_env,
)
from benchmarks.pillars.pillar1_sql import run_pillar1  # noqa: E402
from benchmarks.pillars.pillar2_rag import run_pillar2  # noqa: E402
from benchmarks.pillars.pillar3_widget_security import run_pillar3  # noqa: E402
from benchmarks.pillars.pillar4_insights_automl import run_pillar4  # noqa: E402
from benchmarks.pillars.pillar5_concurrency import run_pillar5  # noqa: E402
from benchmarks.scorecard_renderer import (  # noqa: E402
    compare_against_baseline,
    evaluate_traffic_light,
    render_scorecard_html,
)

_PILLAR_TRAP_KEYS: Dict[int, str] = {
    2: "audit_trap_1",
    3: "audit_trap_2",
    4: "audit_trap",
    5: "audit_trap_4",
}


def _parse_pillars(raw: str) -> List[int]:
    cleaned = (raw or "").strip().lower()
    if cleaned == "all":
        return [1, 2, 3, 4, 5]
    selected: List[int] = []
    for part in cleaned.split(","):
        token = part.strip()
        if not token:
            continue
        num = int(token)
        if num not in {1, 2, 3, 4, 5}:
            raise ValueError(f"Invalid pillar number '{num}'. Must be in 1..5.")
        if num not in selected:
            selected.append(num)
    if not selected:
        raise ValueError("No valid pillars selected.")
    return selected


def _coerce_audit_trap(raw: Any) -> Optional[AuditTrapResult]:
    if raw is None:
        return None
    if isinstance(raw, AuditTrapResult):
        return raw
    if isinstance(raw, dict):
        return AuditTrapResult(
            trap_id=int(raw["trap_id"]),
            name=str(raw["name"]),
            status=str(raw["status"]),
            details=str(raw["details"]),
            evidence=dict(raw.get("evidence") or {}),
        )
    return None


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the DataSpeakAI 5-pillar system & AI agent evaluation suite."
    )
    parser.add_argument(
        "--mode",
        choices=("deterministic", "full"),
        default="deterministic",
        help="Execution mode: deterministic ($0 offline) or full (live Azure OpenAI).",
    )
    parser.add_argument(
        "--pillars",
        default="all",
        help="Comma-separated pillar IDs (1..5) or 'all'.",
    )
    parser.add_argument(
        "--golden-csv",
        default="benchmarks/golden_eval_set.csv",
        help="Path to the golden evaluation CSV.",
    )
    parser.add_argument(
        "--bird-limit",
        type=int,
        default=50,
        help="Maximum BIRD-SQL Mini-Dev questions to run in Pillar 1 full mode.",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=10,
        help="Concurrent virtual users for Pillar 5 load harness.",
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=None,
        help="Optional duration in seconds for Pillar 5 load harness.",
    )
    parser.add_argument(
        "--save-baseline",
        default=None,
        help="Optional JSON path to save this run as a baseline.",
    )
    parser.add_argument(
        "--compare",
        default=None,
        help="Optional baseline JSON path to diff against.",
    )
    parser.add_argument(
        "--output-html",
        default="benchmarks/eval_scorecard.html",
        help="Path to write the self-contained HTML scorecard.",
    )
    parser.add_argument(
        "--output-json",
        default="benchmarks/latest_run.json",
        help="Path to write the structured JSON report.",
    )
    return parser


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def main(argv: Optional[List[str]] = None) -> int:
    """Execute selected benchmark pillars, render scorecard, and return exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    mode = args.mode.strip().lower()
    selected_pillars = _parse_pillars(args.pillars)

    resolved_azure = preflight_azure_env(mode)
    if mode == "full":
        for key, val in resolved_azure.items():
            os.environ.setdefault(key, val)
        os.environ["LLM_PROVIDER_ORDER"] = "azure"
        os.environ["LLM_FAST_PROVIDER_ORDER"] = "azure"
        model_name = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "azure")
    else:
        model_name = "none"

    golden_cases = load_golden_csv(Path(args.golden_csv))

    pillar_results: List[PillarResult] = []
    audit_traps: List[AuditTrapResult] = []

    with tempfile.TemporaryDirectory(prefix="dataspeak_eval_") as tmpdir_str:
        tmpdir = Path(tmpdir_str)
        ws: Any = None
        try:
            if any(p in {1, 2, 3, 4} for p in selected_pillars):
                ws = prepare_isolated_eval_workspace(
                    tmpdir / "workspace",
                    skip_embeddings=(mode == "deterministic"),
                )
                if mode == "full":
                    os.environ["LLM_PROVIDER_ORDER"] = "azure"
                    os.environ["LLM_FAST_PROVIDER_ORDER"] = "azure"

            for pillar_num in selected_pillars:
                if pillar_num == 1:
                    res = run_pillar1(
                        ws,
                        golden_cases,
                        mode=mode,
                        bird_limit=args.bird_limit,
                    )
                elif pillar_num == 2:
                    res = run_pillar2(ws, golden_cases, mode=mode)
                elif pillar_num == 3:
                    res = run_pillar3(ws, golden_cases, mode=mode)
                elif pillar_num == 4:
                    res = run_pillar4(ws, mode=mode, workdir=tmpdir / "pillar4")
                elif pillar_num == 5:
                    res = run_pillar5(
                        tmpdir / "pillar5",
                        mode=mode,
                        concurrency=args.concurrency,
                        duration_s=args.duration,
                    )
                else:
                    raise ValueError(f"Unsupported pillar {pillar_num}")

                pillar_results.append(res)
                trap_key = _PILLAR_TRAP_KEYS.get(pillar_num)
                if trap_key and isinstance(res.metrics, dict):
                    trap = _coerce_audit_trap(res.metrics.get(trap_key))
                    if trap is not None:
                        audit_traps.append(trap)
        finally:
            if ws is not None and hasattr(ws, "close"):
                ws.close()

    report = BenchmarkReport(
        version="1.0",
        mode=mode,
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
        model_name=model_name,
        overall_status="",
        pillars=pillar_results,
        audit_traps=audit_traps,
    )
    report.overall_status = evaluate_traffic_light(report)
    report_dict = report.to_dict()

    comparison: Optional[Dict[str, Any]] = None
    if args.compare:
        baseline_payload = json.loads(Path(args.compare).read_text(encoding="utf-8"))
        comparison = compare_against_baseline(report_dict, baseline_payload)

    _write_json(Path(args.output_json), report_dict)
    if args.save_baseline:
        _write_json(Path(args.save_baseline), report_dict)

    html_output = render_scorecard_html(report, comparison=comparison)
    html_path = Path(args.output_html)
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(html_output, encoding="utf-8")

    return 1 if report.overall_status == "RED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
