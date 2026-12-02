"""Tests for NR-5.1-A: KPI Alerts & Anomaly Investigation."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_kpi_alerts.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-kpi-alerts")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import models
from database import Base
from services.alert_service import (
    compute_segment_contributors,
    evaluate_alert_rule,
    evaluate_seasonal_anomaly,
    evaluate_threshold,
)


def _make_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return Session()


def _seed_tenant_and_users(db):
    tenant = models.Tenant(name="Acme Corp")
    db.add(tenant)
    db.flush()
    active_user = models.User(
        tenant_id=tenant.id,
        email="analyst@acme.com",
        hashed_password="x",
        role="analyst",
        is_active=True,
        is_verified=True,
    )
    inactive_user = models.User(
        tenant_id=tenant.id,
        email="revoked@acme.com",
        hashed_password="x",
        role="analyst",
        is_active=False,
        is_verified=True,
    )
    db.add_all([active_user, inactive_user])
    db.commit()
    db.refresh(tenant)
    db.refresh(active_user)
    db.refresh(inactive_user)
    return tenant, active_user, inactive_user


def test_threshold_evaluation_and_cooldown_suppression():
    db = _make_session()
    tenant, active_user, inactive_user = _seed_tenant_and_users(db)

    rule = models.AlertRule(
        tenant_id=tenant.id,
        created_by_user_id=active_user.id,
        name="High Error Rate",
        rule_type="threshold",
        comparison_op="gt",
        threshold_value=50.0,
        cooldown_minutes=60,
        recipient_user_ids_json=[active_user.id, inactive_user.id],
        status="active",
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)

    # 1. Triggered evaluation
    res1 = evaluate_alert_rule(
        db,
        rule,
        observed_value=75.0,
        segment_breakdown=[
            {"segment": "US-East", "current_value": 50.0, "baseline_value": 20.0},
            {"segment": "EU-West", "current_value": 25.0, "baseline_value": 20.0},
        ],
    )
    assert res1["run"].status == "triggered"
    assert res1["event"] is not None
    assert res1["event"].delivered_to_json == [active_user.id]
    assert res1["contributors"][0]["segment"] == "US-East"

    # 2. Repeated evaluation within cooldown -> suppressed
    res2 = evaluate_alert_rule(db, rule, observed_value=80.0)
    assert res2["run"].status == "suppressed"
    assert res2["event"] is None


def test_seasonal_anomaly_insufficient_data_and_source_unhealthy():
    db = _make_session()
    tenant, active_user, _ = _seed_tenant_and_users(db)

    rule = models.AlertRule(
        tenant_id=tenant.id,
        created_by_user_id=active_user.id,
        name="Revenue Anomaly",
        rule_type="anomaly",
        anomaly_z_threshold=2.5,
        seasonal_period_days=7,
        min_data_points=7,
        status="active",
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)

    # Insufficient data
    res_sparse = evaluate_alert_rule(db, rule, series=[100.0, 102.0, 99.0])
    assert res_sparse["run"].status == "insufficient_data"
    assert res_sparse["event"] is None

    # Source outage -> source_unhealthy (no fabricated anomaly)
    res_outage = evaluate_alert_rule(db, rule, series=[100.0] * 10, source_healthy=False, source_error="DB timeout")
    assert res_outage["run"].status == "source_unhealthy"
    assert res_outage["event"] is None

    # Preview mode with real anomaly -> triggered in run, no persisted event
    series = [100.0, 102.0, 98.0, 101.0, 99.0, 100.0, 101.0, 250.0]
    res_preview = evaluate_alert_rule(db, rule, series=series, preview_only=True)
    assert res_preview["run"].status == "triggered"
    assert res_preview["event"] is None


def test_unit_helpers():
    ok, _ = evaluate_threshold(10.0, "lt", 20.0)
    assert ok is True
    anom = evaluate_seasonal_anomaly([10, 10, 10, 10, 10, 10, 10, 50], z_threshold=2.5, min_data_points=7)
    assert anom["status"] == "triggered"
    contribs = compute_segment_contributors([{"segment": "A", "current_value": 10, "baseline_value": 5}])
    assert contribs[0]["delta"] == 5.0
