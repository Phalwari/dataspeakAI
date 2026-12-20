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


def test_pillar1_bird_registers_on_northstar_and_pins_conns_by_tenant_and_name(tmp_path: Path, monkeypatch):
    from types import SimpleNamespace
    import benchmarks.pillars.pillar1_sql as p1

    db_dir = tmp_path / "dev_databases" / "sales_mini"
    db_dir.mkdir(parents=True)
    sqlite_path = db_dir / "sales_mini.sqlite"
    conn = sqlite3.connect(sqlite_path)
    conn.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, amount INTEGER)")
    conn.execute("INSERT INTO orders (amount) VALUES (42)")
    conn.commit()
    conn.close()

    (tmp_path / "mini_dev_sqlite.json").write_text(
        json.dumps(
            [
                {
                    "question_id": 11,
                    "db_id": "sales_mini",
                    "question": "Total?",
                    "evidence": "",
                    "SQL": "SELECT SUM(amount) FROM orders",
                    "difficulty": "simple",
                }
            ]
        ),
        encoding="utf-8",
    )

    class _DummySessionCtx:
        def __enter__(self):
            return object()

        def __exit__(self, *_args):
            return False

    other_tenant = SimpleNamespace(id=1, slug="acme")
    northstar_tenant = SimpleNamespace(id=2, slug="northstar")
    fake_ws = SimpleNamespace(
        tenants_by_slug={"acme": other_tenant, "northstar": northstar_tenant},
        conns_by_tenant_and_name={},
        session_factory=lambda: _DummySessionCtx(),
    )

    registered_calls = []

    def fake_register(_db, tenant_id, questions):
        registered_calls.append(tenant_id)
        return {q.db_id: SimpleNamespace(id=777, name=f"bird_{q.db_id}") for q in questions}

    monkeypatch.setattr(p1, "register_bird_connections", fake_register)

    seen = []
    seen_conn_ids = []

    def fake_exec(**kw: Any) -> Dict[str, Any]:
        seen.append((kw["tenant_slug"], kw["target_db"]))
        seen_conn_ids.append(fake_ws.conns_by_tenant_and_name[(2, "bird_sales_mini")].id)
        return {"answer": "42", "rows": [{"total": 42}], "latency_s": 0.1, "input_tokens": 5, "output_tokens": 5}

    res = run_pillar1(
        ws=fake_ws,
        golden_cases=[],
        mode="full",
        bird_limit=1,
        bird_cache_dir=tmp_path,
        chat_executor=fake_exec,
    )
    assert res.status == "GREEN"
    assert registered_calls == [2]
    assert seen == [("northstar", "bird_sales_mini")]
    assert seen_conn_ids == [777]
    assert (2, "bird_sales_mini") not in fake_ws.conns_by_tenant_and_name


def test_make_workspace_executor_reads_generated_sql_and_llm_request_usage(monkeypatch):
    from types import SimpleNamespace
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    import database
    import main
    import models
    from benchmarks.pillars.pillar1_sql import _make_workspace_executor

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    models.Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with SessionLocal() as db:
        tenant = models.Tenant(name="Northstar")
        db.add(tenant)
        db.flush()
        user = models.User(
            email="eval@northstar.test",
            hashed_password="x",
            tenant_id=tenant.id,
            role="admin",
            is_verified=True,
        )
        db.add(user)
        conn_row = models.DatabaseConnection(
            tenant_id=tenant.id,
            name="northstar_db",
            db_type="sqlite",
            database=":memory:",
            status="connected",
        )
        db.add(conn_row)
        db.commit()
        db.refresh(tenant)
        db.refresh(user)
        db.refresh(conn_row)

    fake_ws = SimpleNamespace(
        engine=engine,
        session_factory=SessionLocal,
        tenants_by_slug={"northstar": tenant},
        conns_by_tenant_and_name={},  # intentionally empty to test DB fallback
        users_by_tenant_and_email={(int(tenant.id), user.email): user},
    )

    class _FakeResp:
        def __init__(self, status_code: int, body: Dict[str, Any]):
            self.status_code = status_code
            self._body = body
            self.text = json.dumps(body)

        def json(self) -> Dict[str, Any]:
            return self._body

    captured_payloads = []

    class _FakeTestClient:
        def __init__(self, _app):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, path: str, json: Dict[str, Any], headers=None):
            if path == "/api/auth/login":
                return _FakeResp(200, {"access_token": "tok-123"})
            captured_payloads.append(json)
            with SessionLocal() as db:
                db.add(
                    models.LlmRequestUsage(
                        request_id="req-1",
                        tenant_id=tenant.id,
                        key_source="system",
                        provider="azure",
                        feature="chat_sql",
                        requested_model="gpt-4o-eval",
                        status="success",
                        input_tokens=120,
                        output_tokens=45,
                        total_tokens=165,
                        latency_ms=80,
                    )
                )
                db.commit()
            return _FakeResp(
                200,
                {
                    "answer": "1150",
                    "sql_data": {"generated_sql": "SELECT 1150 AS total", "rows": [{"total": 1150}]},
                },
            )

    import fastapi.testclient as ftc

    monkeypatch.setattr(ftc, "TestClient", _FakeTestClient)
    prev_engine = main.engine
    prev_overrides = dict(main.app.dependency_overrides)
    try:
        executor = _make_workspace_executor(fake_ws)
        out = executor(question="Total?", tenant_slug="northstar", target_db="northstar_db")
    finally:
        main.engine = prev_engine
        main.app.dependency_overrides = prev_overrides

    assert captured_payloads[0]["database_id"] == conn_row.id
    assert out["generated_sql"] == "SELECT 1150 AS total"
    assert out["input_tokens"] == 120
    assert out["output_tokens"] == 45
    assert out["model_name"] == "gpt-4o-eval"


def test_pillar1_stages_bird_sqlite_into_workspace_sandbox_root(tmp_path: Path, monkeypatch):
    import sqlite3
    from contextlib import nullcontext
    from types import SimpleNamespace
    from services import connection_factory
    from benchmarks.bird_loader import BirdQuestion

    src_db = tmp_path / "external_bird_cache" / "sales_mini.sqlite"
    src_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(src_db) as conn:
        conn.execute("CREATE TABLE t (x INT)")
        conn.execute("INSERT INTO t VALUES (10)")
        conn.commit()

    ws_data_dir = tmp_path / "ws" / "data"
    sandbox_root = (ws_data_dir / "sqlite_dbs").resolve()
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setattr(connection_factory, "DEFAULT_SQLITE_ROOT", sandbox_root)

    bq = BirdQuestion(
        question_id=1,
        db_id="sales_mini",
        question="Count rows",
        evidence="",
        golden_sql="SELECT COUNT(*) AS cnt FROM t",
        difficulty="simple",
        sqlite_path=src_db,
    )
    registered_paths = []

    def fake_register(_db_session, _tenant_id, questions):
        for q in questions:
            connection_factory.DatabaseConnectionFactory.validate_sqlite_path(str(q.sqlite_path))
            registered_paths.append(Path(q.sqlite_path))
        return {q.db_id: SimpleNamespace(id=888) for q in questions}

    monkeypatch.setattr("benchmarks.pillars.pillar1_sql.load_bird_mini_dev", lambda *a, **k: [bq])
    monkeypatch.setattr("benchmarks.pillars.pillar1_sql.register_bird_connections", fake_register)

    fake_ws = SimpleNamespace(
        data_dir=ws_data_dir,
        tenants_by_slug={"northstar": SimpleNamespace(id=1)},
        conns_by_tenant_and_name={},
        session_factory=lambda: nullcontext(SimpleNamespace()),
    )

    res = run_pillar1(
        fake_ws,
        [],
        mode="full",
        bird_limit=1,
        chat_executor=lambda **_kw: {"answer": "1", "rows": [{"cnt": 1}], "latency_s": 0.01},
    )
    assert res.metrics["bird_execution_accuracy"] == 1.0
    expected_staged = (sandbox_root / "bird_mini_dev" / "sales_mini.sqlite").resolve()
    assert registered_paths == [expected_staged]
    assert expected_staged.is_file()
