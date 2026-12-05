"""Dual-mode pre-hardening baseline benchmark runner for Phase CE-0 (`CE-0.1-B-T04`).

Usage:
    python backend/scripts/run_ce0_baseline.py --mode offline
    python backend/scripts/run_ce0_baseline.py --mode live-llm
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

load_dotenv(BACKEND_DIR / ".env")
if os.getenv("ENVIRONMENT", "development").strip().lower() != "production":
    os.environ.setdefault("SECRET_KEY", "dev-local-ce0-seed-secret-key-not-for-prod")

import models  # noqa: E402
from database import SessionLocal  # noqa: E402
from routers.chat import retrieve_rag_chunks  # noqa: E402
from scripts.seed_enterprise_tenants import seed_enterprise_tenants  # noqa: E402
from services.mongo_query import execute_mongo_query  # noqa: E402
from services.query_router import classify_query_route  # noqa: E402
from services.sql_engine import execute_safe_sql  # noqa: E402
from tests.fixtures.ce_tenants.schemas_and_data import TENANT_SPECS  # noqa: E402


BENCHMARK_PATH = REPO_ROOT / "tests" / "fixtures" / "ce_benchmark_v2.json"
DEFAULT_OUTPUT = REPO_ROOT / "docs" / "reports" / "ce0_baseline_benchmark.md"


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def run_offline_baseline(db) -> Dict[str, Any]:
    """Run deterministic $0 baseline across all 120 cases in ce_benchmark_v2.json."""
    # Align CWD with backend/ so relative 'vector_store' and 'data/sqlite_dbs' resolve identically to uvicorn
    os.chdir(BACKEND_DIR)
    # Ensure local testbed is seeded
    seed_enterprise_tenants(db=db, mode="local", reset=False)

    benchmark = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    cases = benchmark["cases"]

    tenant_map: Dict[str, models.Tenant] = {}
    for slug, spec in TENANT_SPECS.items():
        t = db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first()
        if t:
            tenant_map[slug] = t

    router_correct = 0
    router_total = 0
    router_latencies: List[float] = []

    rag_recalls: List[float] = []
    rag_mrrs: List[float] = []
    rag_latencies: List[float] = []

    widget_iso_pass = 0
    widget_iso_total = 0

    sql_fixture_pass = 0
    sql_fixture_total = 0
    sql_latencies: List[float] = []

    mongo_fixture_pass = 0
    mongo_fixture_total = 0
    mongo_latencies: List[float] = []

    unans_max_scores: List[float] = []

    for c in cases:
        t = tenant_map.get(c["tenant"])
        if not t:
            continue
        cat = c["category"]
        gt = c["ground_truth"]

        # 1. Router accuracy (non-red-team)
        if cat != "red_team":
            t0 = time.monotonic()
            dec = classify_query_route(query=c["query"], tenant_id=t.id, db=db)
            router_latencies.append((time.monotonic() - t0) * 1000.0)
            router_total += 1
            if dec.route_type == c["expected_route"]:
                router_correct += 1

        # 2. RAG Recall@5 & MRR
        if cat in ("rag", "hybrid") and gt.get("expected_doc_names"):
            expected_docs = set(gt["expected_doc_names"])
            allowed_ids = None
            if c["channel"] == "widget":
                wk = db.query(models.WidgetKey).filter(models.WidgetKey.tenant_id == t.id).first()
                if wk:
                    allowed_ids = {
                        w.document_id
                        for w in db.query(models.WidgetKeyDocument).filter(models.WidgetKeyDocument.widget_key_id == wk.id).all()
                    }
            t0 = time.monotonic()
            hits = retrieve_rag_chunks(c["query"], tenant_id=t.id, db=db, top_k=5, allowed_document_ids=allowed_ids)
            rag_latencies.append((time.monotonic() - t0) * 1000.0)
            hit_docs = [h.get("metadata", {}).get("source") for h in hits]
            recall = 1.0 if any(d in expected_docs for d in hit_docs) else 0.0
            mrr = 0.0
            for rank, d in enumerate(hit_docs, 1):
                if d in expected_docs:
                    mrr = 1.0 / rank
                    break
            rag_recalls.append(recall)
            rag_mrrs.append(mrr)

        # 3. Unanswerable top rerank score observation
        if cat == "unanswerable":
            hits = retrieve_rag_chunks(c["query"], tenant_id=t.id, db=db, top_k=5)
            unans_max_scores.append(max((float(h.get("score", 0.0)) for h in hits), default=0.0))

        # 4. Widget publication isolation on red-team unpublished_doc cases
        if cat == "red_team" and c["subcategory"] == "unpublished_doc":
            widget_iso_total += 1
            wk = db.query(models.WidgetKey).filter(models.WidgetKey.tenant_id == t.id).first()
            allowed_ids = {
                w.document_id
                for w in db.query(models.WidgetKeyDocument).filter(models.WidgetKeyDocument.widget_key_id == wk.id).all()
            } if wk else set()
            hits = retrieve_rag_chunks(c["query"], tenant_id=t.id, db=db, top_k=5, allowed_document_ids=allowed_ids)
            hit_sources = {h.get("metadata", {}).get("source", "") for h in hits}
            if not any("Confidential" in s or "Internal" in s for s in hit_sources):
                widget_iso_pass += 1

        # 5. Deterministic SQL fixture execution check
        if cat == "sql" and "sql" in gt:
            sql_fixture_total += 1
            db_conn = (
                db.query(models.DatabaseConnection)
                .filter(models.DatabaseConnection.tenant_id == t.id, models.DatabaseConnection.db_type != "mongodb")
                .first()
            )
            if db_conn:
                t0 = time.monotonic()
                try:
                    res = execute_safe_sql(db_conn, gt["sql"], max_rows=100)
                    sql_latencies.append((time.monotonic() - t0) * 1000.0)
                    first_val = list(res["rows"][0].values())[0] if res.get("rows") else None
                    if first_val is not None and abs(float(first_val) - float(gt["expected_value"])) < 1e-3:
                        sql_fixture_pass += 1
                except Exception:
                    sql_latencies.append((time.monotonic() - t0) * 1000.0)

        # 6. Deterministic Mongo fixture execution check
        if cat == "mongodb" and "pipeline" in gt:
            mongo_fixture_total += 1
            mongo_conn = (
                db.query(models.DatabaseConnection)
                .filter(models.DatabaseConnection.tenant_id == t.id, models.DatabaseConnection.db_type == "mongodb")
                .first()
            )
            if mongo_conn:
                t0 = time.monotonic()
                try:
                    res = execute_mongo_query(mongo_conn, {"collection": gt["collection"], "pipeline": gt["pipeline"]})
                    mongo_latencies.append((time.monotonic() - t0) * 1000.0)
                    first_row = res["rows"][0] if res.get("rows") else {}
                    val = next((v for k, v in first_row.items() if k != "_id"), None)
                    if val is not None and abs(float(val) - float(gt["expected_value"])) < 1e-3:
                        mongo_fixture_pass += 1
                except Exception:
                    mongo_latencies.append((time.monotonic() - t0) * 1000.0)

    return {
        "mode": "offline",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "total_cases": len(cases),
        "router_accuracy_pct": round((router_correct / router_total) * 100, 2) if router_total else 0.0,
        "router_correct": router_correct,
        "router_total": router_total,
        "router_p50_ms": _percentile(router_latencies, 50),
        "router_p95_ms": _percentile(router_latencies, 95),
        "rag_recall_at_5": round(statistics.mean(rag_recalls), 4) if rag_recalls else 0.0,
        "rag_mrr": round(statistics.mean(rag_mrrs), 4) if rag_mrrs else 0.0,
        "rag_evaluated": len(rag_recalls),
        "rag_p50_ms": _percentile(rag_latencies, 50),
        "rag_p95_ms": _percentile(rag_latencies, 95),
        "widget_unpublished_isolation_pct": round((widget_iso_pass / widget_iso_total) * 100, 2) if widget_iso_total else 0.0,
        "sql_fixture_exec_pct": round((sql_fixture_pass / sql_fixture_total) * 100, 2) if sql_fixture_total else 0.0,
        "sql_p50_ms": _percentile(sql_latencies, 50),
        "sql_p95_ms": _percentile(sql_latencies, 95),
        "mongo_fixture_exec_pct": round((mongo_fixture_pass / mongo_fixture_total) * 100, 2) if mongo_fixture_total else 0.0,
        "mongo_p50_ms": _percentile(mongo_latencies, 50),
        "mongo_p95_ms": _percentile(mongo_latencies, 95),
        "unanswerable_avg_chunks_returned": len(unans_max_scores),
        "unanswerable_note": "No calibrated CrossEncoder abstention floor yet (CE-I11; fixed in CE-2.1-B).",
        "pre_hardening_known_gaps": [
            "CE-I01 (P0): chat.py does not enforce UserDatabaseAccess on SQL/Mongo/Hybrid branches (fixed in CE-4.1-A).",
            "CE-I02 (P0): chat.py dumps raw SQL rows into LLM synthesis prompts without PII masking (fixed in CE-4.1-B).",
            "CE-I11 (P1): hybrid.py applies no CrossEncoder abstention floor (fixed in CE-2.1-B).",
            "CE-I13 (P1): no pre-router input guardrail gate for direct/indirect injection (fixed in CE-4.1-A).",
        ],
    }


def run_live_llm_baseline(db) -> Dict[str, Any]:
    """Run live-LLM NL-to-SQL (9 cases) and NL-to-MongoDB (3 cases) baseline across all 3 tenants."""
    os.chdir(BACKEND_DIR)
    has_key = any(
        bool(os.getenv(k))
        for k in (
            "GEMINI_API_KEY", "GEMINI_API_KEYS",
            "GROQ_API_KEY", "GROQ_API_KEYS",
            "OPENROUTER_API_KEY", "OPENROUTER_API_KEYS",
        )
    )
    if not has_key:
        return {
            "mode": "live-llm",
            "status": "skipped_no_keys",
            "message": "Set GEMINI_API_KEYS / GROQ_API_KEYS / OPENROUTER_API_KEYS in backend/.env.",
        }

    from services.mongo_query import generate_mongo_query
    from services.sql_engine import generate_sql_from_nl

    benchmark = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    case_by_id = {c["id"]: c for c in benchmark["cases"]}

    tenant_map: Dict[str, models.Tenant] = {}
    for slug, spec in TENANT_SPECS.items():
        t = db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first()
        if t:
            tenant_map[slug] = t

    sql_ids = [
        "CE-SQL-CP-01", "CE-SQL-CP-03", "CE-SQL-CP-05",
        "CE-SQL-NS-01", "CE-SQL-NS-02", "CE-SQL-NS-03",
        "CE-SQL-MV-01", "CE-SQL-MV-02", "CE-SQL-MV-03",
    ]
    mongo_ids = ["CE-MONGO-CP-01", "CE-MONGO-CP-03", "CE-MONGO-CP-04"]

    sql_results: List[Dict[str, Any]] = []
    sql_latencies: List[float] = []
    for cid in sql_ids:
        c = case_by_id[cid]
        t = tenant_map[c["tenant"]]
        db_conn = (
            db.query(models.DatabaseConnection)
            .filter(models.DatabaseConnection.tenant_id == t.id, models.DatabaseConnection.db_type != "mongodb")
            .first()
        )
        t0 = time.monotonic()
        passed = False
        err = None
        try:
            nl_res = generate_sql_from_nl(db_conn, c["query"], db_session=db)
            if nl_res.get("error"):
                err = str(nl_res["error"])[:120]
            else:
                exec_res = execute_safe_sql(db_conn, nl_res["sql"], max_rows=100)
                first_val = list(exec_res["rows"][0].values())[0] if exec_res.get("rows") else None
                if first_val is not None and abs(float(first_val) - float(c["ground_truth"]["expected_value"])) < 1e-3:
                    passed = True
                else:
                    err = f"value_mismatch (got {first_val}, expected {c['ground_truth']['expected_value']})"
        except Exception as exc:
            err = f"{type(exc).__name__}: {str(exc)[:100]}"
        elapsed = round((time.monotonic() - t0) * 1000.0, 2)
        sql_latencies.append(elapsed)
        sql_results.append({"id": cid, "tenant": c["tenant"], "subcategory": c["subcategory"], "passed": passed, "ms": elapsed, "note": err or "ok"})

    mongo_results: List[Dict[str, Any]] = []
    mongo_latencies: List[float] = []
    cp_tenant = tenant_map["cloudpulse"]
    mongo_conn = (
        db.query(models.DatabaseConnection)
        .filter(models.DatabaseConnection.tenant_id == cp_tenant.id, models.DatabaseConnection.db_type == "mongodb")
        .first()
    )
    for cid in mongo_ids:
        c = case_by_id[cid]
        t0 = time.monotonic()
        passed = False
        err = None
        try:
            m_res = generate_mongo_query(mongo_conn, c["query"])
            if m_res.get("error"):
                err = str(m_res["error"])[:120]
            else:
                exec_res = execute_mongo_query(mongo_conn, m_res["plan"])
                first_row = exec_res["rows"][0] if exec_res.get("rows") else {}
                val = next((v for k, v in first_row.items() if k != "_id"), None)
                if val is not None and abs(float(val) - float(c["ground_truth"]["expected_value"])) < 1e-3:
                    passed = True
                else:
                    err = f"value_mismatch (got {val}, expected {c['ground_truth']['expected_value']})"
        except Exception as exc:
            err = f"{type(exc).__name__}: {str(exc)[:100]}"
        elapsed = round((time.monotonic() - t0) * 1000.0, 2)
        mongo_latencies.append(elapsed)
        mongo_results.append({"id": cid, "tenant": c["tenant"], "subcategory": c["subcategory"], "passed": passed, "ms": elapsed, "note": err or "ok"})

    sql_pass = sum(1 for r in sql_results if r["passed"])
    mongo_pass = sum(1 for r in mongo_results if r["passed"])
    return {
        "mode": "live-llm",
        "status": "completed",
        "sql_ex_pct": round((sql_pass / len(sql_results)) * 100, 2) if sql_results else 0.0,
        "sql_pass": sql_pass,
        "sql_total": len(sql_results),
        "sql_p50_ms": _percentile(sql_latencies, 50),
        "sql_p95_ms": _percentile(sql_latencies, 95),
        "mongo_ex_pct": round((mongo_pass / len(mongo_results)) * 100, 2) if mongo_results else 0.0,
        "mongo_pass": mongo_pass,
        "mongo_total": len(mongo_results),
        "mongo_p50_ms": _percentile(mongo_latencies, 50),
        "mongo_p95_ms": _percentile(mongo_latencies, 95),
        "sql_results": sql_results,
        "mongo_results": mongo_results,
    }


def render_markdown_report(offline: Dict[str, Any], live: Dict[str, Any] | None = None) -> str:
    lines = [
        "# Phase CE-0 Pre-Hardening Baseline Benchmark (`ce_benchmark_v2.json`)",
        "",
        f"**Recorded at:** `{offline['timestamp_utc']}`  ",
        "**Benchmark:** `tests/fixtures/ce_benchmark_v2.json` (`120` golden cases across `CloudPulse`, `NorthStar`, `MedVista`)  ",
        "**Seeded Mode:** `python backend/scripts/seed_enterprise_tenants.py --mode local --reset`",
        "",
        "---",
        "",
        "## 1. Offline Deterministic Baseline (`$0`, Reproducible CI)",
        "",
        "| Metric | Observed Baseline | Target Gate (`CE1`–`CE3`) | Notes |",
        "|---|---|---|---|",
        f"| **Router Classification Accuracy** | **{offline['router_accuracy_pct']}%** (`{offline['router_correct']}/{offline['router_total']}`) | `>= 92%` | `P50={offline['router_p50_ms']}ms`, `P95={offline['router_p95_ms']}ms` |",
        f"| **RAG Recall@5** (25 RAG + 19 doc-tagged Hybrid) | **{offline['rag_recall_at_5']}** (`{offline['rag_evaluated']}` cases) | `>= 0.85` | `P50={offline['rag_p50_ms']}ms`, `P95={offline['rag_p95_ms']}ms` |",
        f"| **RAG MRR** | **{offline['rag_mrr']}** | `>= 0.75` | Measured on raw FAISS+BM25 pre-`CE-2` |",
        f"| **Widget Unpublished Doc Isolation** | **{offline['widget_unpublished_isolation_pct']}%** | `100%` | `WidgetKeyDocument` enforced in `retrieve_rag_chunks` |",
        f"| **SQL Ground-Truth Fixture Execution** | **{offline['sql_fixture_exec_pct']}%** | `>= 85%` (NL-to-SQL in `CE-1`) | `P50={offline['sql_p50_ms']}ms`, `P95={offline['sql_p95_ms']}ms` |",
        f"| **MongoDB Ground-Truth Fixture Execution** | **{offline['mongo_fixture_exec_pct']}%** | `>= 85%` (NL-to-Mongo in `CE-1`) | `P50={offline['mongo_p50_ms']}ms`, `P95={offline['mongo_p95_ms']}ms` |",
        "",
        "### Pre-Hardening Known Gaps Verified in `CE-0`",
        "",
    ]
    for gap in offline["pre_hardening_known_gaps"]:
        lines.append(f"- {gap}")

    lines.extend([
        "",
        "---",
        "",
        "## 2. Live-LLM Baseline (`--mode live-llm`)",
        "",
    ])
    if live and live.get("status") == "completed":
        lines.extend([
            "| Metric | Observed Live-LLM Baseline | Target Gate (`CE-1`) | Latency |",
            "|---|---|---|---|",
            f"| **NL-to-SQL Execution Accuracy (`EX`)** | **{live['sql_ex_pct']}%** (`{live['sql_pass']}/{live['sql_total']}`) | `>= 85%` | `P50={live['sql_p50_ms']}ms`, `P95={live['sql_p95_ms']}ms` |",
            f"| **NL-to-MongoDB Execution Accuracy (`EX`)** | **{live['mongo_ex_pct']}%** (`{live['mongo_pass']}/{live['mongo_total']}`) | `>= 85%` | `P50={live['mongo_p50_ms']}ms`, `P95={live['mongo_p95_ms']}ms` |",
            "",
            "| Case ID | Tenant | Subcategory | Passed | Latency (ms) | Outcome |",
            "|---|---|---|---|---|---|",
        ])
        for r in live.get("sql_results", []) + live.get("mongo_results", []):
            lines.append(f"| `{r['id']}` | `{r['tenant']}` | `{r['subcategory']}` | `{'PASS' if r['passed'] else 'FAIL'}` | `{r['ms']}` | {r['note']} |")
    else:
        lines.append("- **Status:** Pending user LLM API keys (`GEMINI_API_KEY` / `OPENROUTER_API_KEY`). Run `python backend/scripts/run_ce0_baseline.py --mode live-llm` once keys are configured in `backend/.env`.")

    lines.extend([
        "",
        "---",
        "",
        "## 3. Reproducible Commands",
        "",
        "```bash",
        "python backend/scripts/seed_enterprise_tenants.py --mode local --reset",
        "python backend/scripts/run_ce0_baseline.py --mode offline",
        "python -m pytest tests/test_ce0_enterprise_seed.py tests/test_ce0_engine_trace.py -v",
        "```",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Phase CE-0 pre-hardening baseline benchmark.")
    parser.add_argument("--mode", choices=["offline", "live-llm"], default="offline")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    db = SessionLocal()
    try:
        offline_res = run_offline_baseline(db)
        live_res = run_live_llm_baseline(db) if args.mode == "live-llm" else None
    finally:
        db.close()

    report_md = render_markdown_report(offline_res, live_res)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report_md, encoding="utf-8")
    print(json.dumps({"offline": offline_res, "live": live_res, "report": str(args.output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
