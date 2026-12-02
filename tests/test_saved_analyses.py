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
