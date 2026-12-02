"""Tests for NR-4.2-A: Saved Analyses & Scheduled Reports."""

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-saved-analyses")

from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402
import models  # noqa: E402
import auth  # noqa: E402


TEST_DB_PATH = ROOT_DIR / "test_saved_analyses.db"
SQLALCHEMY_DATABASE_URL = f"sqlite:///{TEST_DB_PATH}"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module", autouse=True)
def setup_test_db():
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = override_get_db
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()


@pytest.fixture()
def db_session():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


def _create_tenant_and_user(
    db,
    *,
    company: str = "Acme Analytics",
    email: str = "analyst@acme.test",
    role: str = "member",
    is_verified: bool = True,
):
    tenant = models.Tenant(name=company)
    db.add(tenant)
    db.commit()
    db.refresh(tenant)

    user = models.User(
        email=email,
        hashed_password=auth.get_password_hash("StrongPass123!"),
        tenant_id=tenant.id,
        role=role,
        is_active=True,
        is_verified=is_verified,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = auth.create_access_token(data={"sub": user.email})
    return tenant, user, {"Authorization": f"Bearer {token}"}


def test_saved_analysis_model_defaults_and_unique_run_key(db_session):
    tenant, user, _ = _create_tenant_and_user(
        db_session, company="Model Corp", email="model@acme.test"
    )
    analysis = models.SavedAnalysis(
        tenant_id=tenant.id,
        owner_id=user.id,
        title="Weekly Revenue",
        analysis_type="query_template",
        source_id=1,
        parameters_json={"period": "7d"},
    )
    db_session.add(analysis)
    db_session.commit()
    db_session.refresh(analysis)

    assert analysis.version == 1
    assert analysis.visibility == "private"
    assert analysis.is_archived is False

    run1 = models.AnalysisRun(
        analysis_id=analysis.id,
        tenant_id=tenant.id,
        run_key="sched-1-2026-12-02T00:00:00Z",
        status="completed",
    )
    db_session.add(run1)
    db_session.commit()

    run2 = models.AnalysisRun(
        analysis_id=analysis.id,
        tenant_id=tenant.id,
        run_key="sched-1-2026-12-02T00:00:00Z",
        status="pending",
    )
    db_session.add(run2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_saved_analysis_crud_versioning_and_isolation(db_session):
    tenant_a, user_a1, headers_a1 = _create_tenant_and_user(
        db_session, company="Tenant A", email="a1@tenanta.test"
    )
    _, user_a2, headers_a2 = _create_tenant_and_user(
        db_session, company="Tenant A2", email="a2@tenanta.test"
    )
    # Put user_a2 in tenant_a
    user_a2.tenant_id = tenant_a.id
    db_session.commit()

    _, _, headers_b = _create_tenant_and_user(
        db_session, company="Tenant B", email="b1@tenantb.test"
    )

    client = TestClient(app)

    # Create private analysis
    res = client.post(
        "/api/analyses",
        json={
            "title": "Monthly Churn",
            "description": "Churn by cohort",
            "analysis_type": "metric_recipe",
            "source_id": 10,
            "parameters_json": {"window": "30d"},
        },
        headers=headers_a1,
    )
    assert res.status_code == 201, res.text
    data = res.json()
    analysis_id = data["id"]
    assert data["version"] == 1
    assert data["visibility"] == "private"

    # Private analysis hidden from other user in same tenant and from other tenant
    assert client.get(f"/api/analyses/{analysis_id}", headers=headers_a2).status_code == 404
    assert client.get(f"/api/analyses/{analysis_id}", headers=headers_b).status_code == 404

    # Update increments version and shares with user_a2
    res_upd = client.put(
        f"/api/analyses/{analysis_id}",
        json={
            "title": "Monthly Churn v2",
            "visibility": "shared",
            "shared_with_user_ids_json": [user_a2.id],
        },
        headers=headers_a1,
    )
    assert res_upd.status_code == 200
    assert res_upd.json()["version"] == 2
    assert client.get(f"/api/analyses/{analysis_id}", headers=headers_a2).status_code == 200

    # Manual rerun creates snapshot
    res_run = client.post(f"/api/analyses/{analysis_id}/rerun", headers=headers_a1)
    assert res_run.status_code == 200, res_run.text
    run_data = res_run.json()
    assert run_data["status"] == "completed"
    assert run_data["snapshot_json"]["analysis_version"] == 2
    assert "evidence_links" in run_data["snapshot_json"]

    # Snapshot retrieval
    res_snap = client.get(f"/api/analyses/runs/{run_data['id']}/snapshot", headers=headers_a1)
    assert res_snap.status_code == 200
    assert client.get(f"/api/analyses/runs/{run_data['id']}/snapshot", headers=headers_b).status_code == 404


def test_schedule_timezone_preview_and_recipient_validation(db_session):
    tenant, user, headers = _create_tenant_and_user(
        db_session, company="Sched Corp", email="sched@acme.test"
    )
    _, unverified, _ = _create_tenant_and_user(
        db_session, company="Sched Corp2", email="unverified@acme.test", is_verified=False
    )
    unverified.tenant_id = tenant.id
    db_session.commit()

    client = TestClient(app)
    res = client.post(
        "/api/analyses",
        json={"title": "Daily KPI", "analysis_type": "query_template", "source_id": 1},
        headers=headers,
    )
    analysis_id = res.json()["id"]

    # Invalid timezone -> 422
    bad_tz = client.put(
        f"/api/analyses/{analysis_id}/schedule",
        json={"timezone": "Mars/Olympus", "recurrence": "daily", "recipients_json": [user.email]},
        headers=headers,
    )
    assert bad_tz.status_code == 422

    # Unverified recipient -> 422
    bad_rec = client.put(
        f"/api/analyses/{analysis_id}/schedule",
        json={"timezone": "America/New_York", "recurrence": "daily", "recipients_json": [unverified.email]},
        headers=headers,
    )
    assert bad_rec.status_code == 422

    # Valid schedule
    ok_sched = client.put(
        f"/api/analyses/{analysis_id}/schedule",
        json={"timezone": "America/New_York", "recurrence": "daily", "recipients_json": [user.email]},
        headers=headers,
    )
    assert ok_sched.status_code == 200, ok_sched.text
    assert ok_sched.json()["next_run_at"] is not None

    # Preview next 5 runs
    preview = client.get(f"/api/analyses/{analysis_id}/schedule/preview", headers=headers)
    assert preview.status_code == 200
    assert len(preview.json()["next_runs"]) == 5


def test_celery_idempotent_execution_auto_pause_cancel_and_retention(db_session):
    from services.analysis_scheduler import execute_scheduled_run, purge_expired_runs

    tenant, user, headers = _create_tenant_and_user(
        db_session, company="Exec Corp", email="exec@acme.test"
    )
    analysis = models.SavedAnalysis(
        tenant_id=tenant.id,
        owner_id=user.id,
        title="Invalid Source Analysis",
        analysis_type="query_template",
        source_id=999999,  # non-existent connection
    )
    db_session.add(analysis)
    db_session.commit()
    db_session.refresh(analysis)

    schedule = models.AnalysisSchedule(
        analysis_id=analysis.id,
        tenant_id=tenant.id,
        owner_id=user.id,
        timezone="UTC",
        recurrence="daily",
        recipients_json=[user.email],
        retention_days=30,
    )
    db_session.add(schedule)
    db_session.commit()
    db_session.refresh(schedule)

    # Invalid source -> fails & auto-pauses schedule
    run = execute_scheduled_run(db_session, schedule.id, "sched-invalid-1")
    assert run is not None
    assert run.status == "failed"
    db_session.refresh(schedule)
    assert schedule.is_paused is True
    assert "Invalid source" in (schedule.pause_reason or "")

    # Idempotent on same run_key
    run_dup = execute_scheduled_run(db_session, schedule.id, "sched-invalid-1")
    assert run_dup.id == run.id

    # Cancel pending run
    pending_run = models.AnalysisRun(
        analysis_id=analysis.id,
        tenant_id=tenant.id,
        run_key="manual-pending-1",
        status="pending",
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    db_session.add(pending_run)
    db_session.commit()
    db_session.refresh(pending_run)

    client = TestClient(app)
    cancel_res = client.post(f"/api/analyses/runs/{pending_run.id}/cancel", headers=headers)
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"

    # Retention cleanup
    deleted = purge_expired_runs(db_session)
    assert deleted >= 1


