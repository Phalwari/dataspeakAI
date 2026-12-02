"""Tests for Schema & Data-Quality Monitoring (NR-5.1-C)."""

import os
import sys

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import models  # noqa: E402
from database import Base  # noqa: E402
from services import monitoring_service  # noqa: E402


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    tenant = models.Tenant(name="Acme")
    db.add(tenant)
    db.commit()
    db.refresh(tenant)
    user = models.User(email="owner@acme.com", hashed_password="x", tenant_id=tenant.id, role="admin", is_verified=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="Warehouse",
        db_type="postgresql",
        host="db.acme.internal",
        port=5432,
        database="analytics",
        username="readonly",
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)
    try:
        yield db, tenant, user, conn
    finally:
        db.close()


def test_snapshot_versioning_and_drift_detection(db_session):
    db, tenant, user, conn = db_session

    dep = models.SourceDependency(
        tenant_id=tenant.id,
        connection_id=conn.id,
        dependent_type="metric_definition",
        dependent_id=1,
        dependent_name="Total Revenue",
        table_name="orders",
        column_name="amount",
        health_status="healthy",
    )
    db.add(dep)
    db.commit()

    tables_v1 = {
        "orders": {
            "columns": [
                {"name": "id", "type": "integer"},
                {"name": "amount", "type": "numeric"},
                {"name": "status", "type": "varchar"},
            ],
            "fks": [{"columns": ["customer_id"], "referred_table": "customers"}],
        }
    }
    profile_v1 = {"orders": {"row_count": 1000, "null_rates": {"amount": 0.01}, "freshness_age_hours": 1.0}}
    s1 = monitoring_service.record_snapshot(db, tenant.id, conn.id, tables_v1, profile_v1)
    assert s1.version == 1

    # v2: harmless column_added + breaking column_removed (amount) + type_changed (status) + relationship_changed + null_spike + freshness_gap
    tables_v2 = {
        "orders": {
            "columns": [
                {"name": "id", "type": "integer"},
                {"name": "total_amount", "type": "numeric"},
                {"name": "status", "type": "integer"},
                {"name": "notes", "type": "text"},
            ],
            "fks": [],
        }
    }
    profile_v2 = {"orders": {"row_count": 1000, "null_rates": {"total_amount": 0.45}, "freshness_age_hours": 36.0}}
    s2 = monitoring_service.record_snapshot(db, tenant.id, conn.id, tables_v2, profile_v2)
    assert s2.version == 2

    events = monitoring_service.detect_drift_events(db, tenant.id, conn.id, s2)
    types = {e.event_type for e in events}
    assert {"column_added", "column_removed", "type_changed", "relationship_changed", "null_spike", "freshness_gap"}.issubset(types)

    # Impact evaluation marks 'amount' dependency invalid, does NOT auto-rename to 'total_amount'
    monitoring_service.evaluate_impact(db, tenant.id, conn.id, events)
    db.refresh(dep)
    assert dep.health_status == "invalid"
    assert dep.column_name == "amount"

    # Preview & apply reviewed repair, then revalidate
    removed_ev = next(e for e in events if e.event_type == "column_removed" and e.target_column == "amount")
    preview = monitoring_service.preview_repair(db, tenant.id, removed_ev.id, "total_amount")
    assert len(preview["affected_dependents"]) == 1

    repaired_ev = monitoring_service.apply_repair(db, tenant.id, removed_ev.id, user.id, "total_amount")
    assert repaired_ev.status == "repaired"

    reval = monitoring_service.revalidate_dependents(db, tenant.id, conn.id)
    assert reval["healthy_count"] == 1
    assert reval["invalid_count"] == 0
    db.refresh(dep)
    assert dep.health_status == "healthy"
    assert dep.column_name == "total_amount"


def test_quality_rule_breach(db_session):
    db, tenant, user, conn = db_session
    rule = models.QualityRule(
        tenant_id=tenant.id,
        connection_id=conn.id,
        table_name="orders",
        column_name="email",
        rule_type="max_null_rate",
        threshold=0.05,
        created_by_user_id=user.id,
    )
    db.add(rule)
    db.commit()

    snap = monitoring_service.record_snapshot(
        db,
        tenant.id,
        conn.id,
        {"orders": {"columns": [{"name": "email", "type": "varchar"}], "fks": []}},
        {"orders": {"row_count": 500, "null_rates": {"email": 0.12}, "freshness_age_hours": 1.0}},
    )
    events = monitoring_service.detect_drift_events(db, tenant.id, conn.id, snap)
    assert any(e.event_type == "quality_rule_breach" for e in events)
