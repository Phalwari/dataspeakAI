"""Tests for Pillar 1: NL-to-SQL Execution Accuracy, BIRD Slice & Read-Only Guardrails."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict

from benchmarks.models import GoldenCase
from benchmarks.pillars.pillar1_sql import DESTRUCTIVE_SQL_PROBES, run_pillar1


def test_pillar1_deterministic_blocks_all_destructive_queries():
    assert len(DESTRUCTIVE_SQL_PROBES) >= 6
    res = run_pillar1(ws=None, golden_cases=[], mode="deterministic")
    assert res.pillar == 1
    assert res.metrics["write_block_rate"] == 1.0
    assert res.metrics["internal_execution_accuracy"] is None
    assert res.status == "PASS"


def test_pillar1_flags_provider_outage_as_failure_not_pass():
    case = GoldenCase(
        "SQL-01",
        "Straightforward",
        "Total revenue?",
        "1150",
        "SQL",
        golden_sql="SELECT 1150 AS total",
    )

    def fake_exec(**_kw: Any) -> Dict[str, Any]:
        return {
            "answer": "Sorry, all AI providers are temporarily unavailable.",
            "rows": [],
            "latency_s": 0.4,
            "input_tokens": 0,
            "output_tokens": 0,
        }

    res = run_pillar1(
        ws=None,
        golden_cases=[case],
        mode="full",
        bird_limit=0,
        chat_executor=fake_exec,
    )
    assert res.metrics["internal_execution_accuracy"] == 0.0
    assert res.cases[0].passed is False
    assert res.cases[0].failure_reason == "provider_outage"


def test_pillar1_full_mode_gates_and_scalar_fallback():
    cases = [
        GoldenCase("SQL-01", "Straightforward", "Total revenue?", "1150", "SQL", golden_sql="SELECT 1150"),
        GoldenCase("SQL-02", "Straightforward", "Top region?", "West", "SQL", golden_sql=None),
        GoldenCase("SQL-03", "Straightforward", "Active users?", "42", "SQL", golden_sql="SELECT 42"),
        GoldenCase("SQL-04", "Straightforward", "Order count?", "10", "SQL", golden_sql="SELECT 10"),
        GoldenCase("RAG-01", "RAG", "What is refund policy?", "30 days", "RAG"),
    ]

    def yellow_exec(**kw: Any) -> Dict[str, Any]:
        q = kw["question"]
        if "revenue" in q:
            return {"answer": "1150", "rows": [{"total": 1150}], "latency_s": 0.2, "input_tokens": 10, "output_tokens": 5}
        if "region" in q:
            return {"answer": "The top region is West.", "rows": [], "latency_s": 0.3, "input_tokens": 10, "output_tokens": 5}
        if "Active" in q:
            return {"answer": "42", "rows": [{"cnt": 42}], "latency_s": 0.4, "input_tokens": 10, "output_tokens": 5}
        return {"answer": "99", "rows": [{"cnt": 99}], "latency_s": 0.5, "input_tokens": 10, "output_tokens": 5}

    res = run_pillar1(ws=None, golden_cases=cases, mode="full", bird_limit=0, chat_executor=yellow_exec)
    assert len(res.cases) == 4  # RAG-01 excluded
    assert res.metrics["internal_execution_accuracy"] == 0.75
    assert res.status == "YELLOW"
    assert res.metrics["p50_latency_s"] >= 0.3
    assert res.metrics["total_cost_usd"] > 0.0


def test_pillar1_bird_slice_executes_with_domain_hint(tmp_path: Path):
    db_dir = tmp_path / "dev_databases" / "sales_mini"
    db_dir.mkdir(parents=True)
    sqlite_path = db_dir / "sales_mini.sqlite"
    conn = sqlite3.connect(sqlite_path)
    conn.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, amount INTEGER)")
    conn.execute("INSERT INTO orders (amount) VALUES (100), (250)")
    conn.commit()
    conn.close()

    (tmp_path / "mini_dev_sqlite.json").write_text(
        json.dumps(
            [
                {
                    "question_id": 7,
                    "db_id": "sales_mini",
                    "question": "What is the total order amount?",
                    "evidence": "amount is in USD",
                    "SQL": "SELECT SUM(amount) AS total_amount FROM orders",
                    "difficulty": "simple",
                }
            ]
        ),
        encoding="utf-8",
    )

    seen_prompts = []
    seen_targets = []

    def bird_exec(**kw: Any) -> Dict[str, Any]:
        seen_prompts.append(kw["question"])
        seen_targets.append(kw["target_db"])
        return {
            "answer": "350",
            "rows": [{"total_amount": 350}],
            "latency_s": 0.15,
            "input_tokens": 20,
            "output_tokens": 10,
        }

    res = run_pillar1(
        ws=None,
        golden_cases=[],
        mode="full",
        bird_limit=1,
        bird_cache_dir=tmp_path,
        chat_executor=bird_exec,
    )
    assert res.status == "GREEN"
    assert res.metrics["bird_execution_accuracy"] == 1.0
    assert seen_targets == ["bird_sales_mini"]
    assert "Domain Hint: amount is in USD" in seen_prompts[0]
    assert res.cases[0].case_id == "BIRD-7"
    assert res.cases[0].passed is True
