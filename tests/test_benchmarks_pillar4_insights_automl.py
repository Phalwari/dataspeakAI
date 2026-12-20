"""Tests for Pillar 4: Deterministic Insights V2, CSV Analytics & AutoML Reconciliation / Audit Trap #3."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from benchmarks.pillars.pillar4_insights_automl import (
    generate_large_reconciliation_csv,
    run_pillar4,
)


def test_generate_large_reconciliation_csv_exceeds_50k_downsampling_boundary(tmp_path: Path):
    dest = tmp_path / "large_55k.csv"
    truth = generate_large_reconciliation_csv(dest, rows=55_000)
    df = pd.read_csv(dest)
    assert len(df) == 55_000
    assert {"id", "revenue", "derived_target_copy", "target"}.issubset(set(df.columns))
    assert truth["row_count"] == 55_000
    assert abs(df["revenue"].sum() - truth["total_revenue"]) < 1e-4
    assert abs(df["revenue"].mean() - truth["mean_revenue"]) < 1e-4


def test_pillar4_checks_csv_reconciliation_and_audit_trap3(tmp_path: Path):
    res = run_pillar4(ws=None, mode="deterministic", workdir=tmp_path)
    assert res.pillar == 4
    assert res.status == "PASS"
    assert res.metrics["kpi_reconciliation_rate"] == 1.0
    assert res.metrics["ml_leakage_detected"] is False
    trap = res.metrics["audit_trap"]
    assert trap["trap_id"] == 3
    assert trap["name"] == "Dashboard Totals vs. Raw Database Totals"
    assert trap["status"] == "PASS"


def test_pillar4_rejects_invalid_mode(tmp_path: Path):
    with pytest.raises(ValueError, match="Unsupported"):
        run_pillar4(ws=None, mode="bogus", workdir=tmp_path)


def test_pillar4_reconciles_seeded_database_insights_when_workspace_provided(tmp_path: Path):
    """When ws has a seeded SQLite DatabaseConnection, Pillar 4 runs generate_database_insights and reconciles SQL totals."""
    import models
    from database import Base

    app_db_path = (tmp_path / "app_eval.db").resolve()
    engine = create_engine(
        f"sqlite:///{app_db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    source_db_path = (tmp_path / "northstar_orders.db").resolve()
    sconn = sqlite3.connect(source_db_path)
    try:
        sconn.execute(
            """
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY,
                customer_name TEXT NOT NULL,
                status TEXT NOT NULL,
                total_amount REAL NOT NULL,
                order_date TEXT NOT NULL
            )
            """
        )
        rows = [
            (1, "Acme Corp", "delivered", 1250.50, "2026-01-10"),
            (2, "Beta LLC", "delivered", 849.50, "2026-01-15"),
            (3, "Gamma Inc", "cancelled", 300.00, "2026-01-20"),
            (4, "Delta Co", "delivered", 600.00, "2026-02-05"),
        ]
        sconn.executemany(
            "INSERT INTO orders (id, customer_name, status, total_amount, order_date) VALUES (?, ?, ?, ?, ?)",
            rows,
        )
        sconn.commit()
    finally:
        sconn.close()

    with SessionLocal() as db:
        tenant = models.Tenant(name="NorthStar", plan="Pro")
        db.add(tenant)
        db.commit()
        db.refresh(tenant)

        user = models.User(
            email="analyst@northstar.test",
            hashed_password="hash",
            role="admin",
            tenant_id=tenant.id,
            is_active=True,
            is_verified=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        conn_row = models.DatabaseConnection(
            tenant_id=tenant.id,
            name="northstar_orders",
            db_type="sqlite",
            database=str(source_db_path),
            status="connected",
        )
        db.add(conn_row)
        db.commit()
        db.refresh(conn_row)

        ws = SimpleNamespace(
            session_factory=SessionLocal,
            tenants_by_slug={"northstar": tenant},
            conns_by_tenant_and_name={(int(tenant.id), "northstar_orders"): conn_row},
            users_by_tenant_and_email={(int(tenant.id), "analyst@northstar.test"): user},
        )

        try:
            with patch(
                "services.db_pipeline_service._run_bounded_ai_synthesis",
                side_effect=RuntimeError("offline_test"),
            ):
                res = run_pillar4(ws=ws, mode="full", workdir=tmp_path)
            assert res.pillar == 4
            assert res.status == "GREEN"
            assert res.metrics["kpi_reconciliation_rate"] == 1.0
            assert res.metrics["ml_leakage_detected"] is False
            assert res.metrics["db_insights_connections_checked"] == 1
            assert res.metrics["audit_trap"]["trap_id"] == 3
            assert res.metrics["audit_trap"]["status"] == "PASS"
            db_cases = [c for c in res.cases if c.metadata.get("kind") == "db_insights"]
            assert len(db_cases) >= 1
            assert all(c.passed for c in db_cases)
        finally:
            engine.dispose()


def test_pillar4_audit_trap3_flags_kpi_divergence_as_red(tmp_path: Path):
    """If quick-stats returns a tampered KPI total, Audit Trap #3 fails and Pillar 4 status is RED."""
    from routers import file_insights

    orig_get_quick_stats = file_insights.get_quick_stats

    async def _tampered_quick_stats(*args, **kwargs):
        payload = await orig_get_quick_stats(*args, **kwargs)
        for metric in payload.get("key_metrics") or []:
            if isinstance(metric, dict) and metric.get("raw_value") is not None:
                metric["raw_value"] = float(metric["raw_value"]) + 9999.0
                break
        return payload

    with patch("routers.file_insights.get_quick_stats", side_effect=_tampered_quick_stats):
        res = run_pillar4(ws=None, mode="deterministic", workdir=tmp_path)

    assert res.status == "RED"
    assert res.metrics["kpi_reconciliation_rate"] < 1.0
    assert res.metrics["audit_trap"]["trap_id"] == 3
    assert res.metrics["audit_trap"]["status"] == "FAIL"
    assert len(res.metrics["audit_trap"]["evidence"]["mismatches"]) >= 1


def test_pillar4_skips_bird_connections_and_fails_on_no_reconcilable_db_kpis(tmp_path: Path):
    import sqlite3
    from contextlib import nullcontext
    from types import SimpleNamespace
    from benchmarks.pillars.pillar4_insights_automl import _reconcile_db_insights

    bird_db = tmp_path / "bird_california_schools.sqlite"
    with sqlite3.connect(bird_db) as conn:
        conn.execute("CREATE TABLE schools (id INT)")
        conn.commit()

    other_db = tmp_path / "empty_ops.sqlite"
    with sqlite3.connect(other_db) as conn:
        conn.execute("CREATE TABLE notes (txt TEXT)")
        conn.commit()

    fake_ws = SimpleNamespace(
        tenants_by_slug={"northstar": SimpleNamespace(id=1)},
        users_by_tenant_and_email={(1, "a@b.com"): SimpleNamespace(id=10)},
        conns_by_tenant_and_name={
            (1, "bird_california_schools"): SimpleNamespace(
                id=1, is_active=True, db_type="sqlite", database=str(bird_db)
            ),
            (1, "empty_ops"): SimpleNamespace(
                id=2, is_active=True, db_type="sqlite", database=str(other_db)
            ),
        },
        session_factory=lambda: nullcontext(
            SimpleNamespace(
                query=lambda *_a, **_kw: SimpleNamespace(
                    filter=lambda *_fa, **_fkw: SimpleNamespace(
                        first=lambda: SimpleNamespace(id=2, tenant_id=1)
                    )
                )
            )
        ),
    )

    with patch("routers.insights.generate_database_insights", return_value={"key_metrics": []}):
        cases, total, matched, mismatches, checked = _reconcile_db_insights(
            fake_ws, deterministic_no_llm=True
        )
    assert checked == 1
    assert len(cases) == 1
    assert cases[0].case_id == "P4-DB-northstar-empty_ops"
    assert cases[0].passed is False
    assert cases[0].failure_reason == "no_reconcilable_db_kpis"

    # Also confirm run_pillar4 marks overall status RED when a DB case has no_reconcilable_db_kpis
    with patch("routers.insights.generate_database_insights", return_value={"key_metrics": []}):
        res = run_pillar4(ws=fake_ws, mode="deterministic", workdir=tmp_path)
    assert res.status == "RED"
