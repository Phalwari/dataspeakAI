"""Regression tests for v1.1.1 production QA remediation fixes."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from crypto import encrypt_password
from database import Base
import models
from services.connection_factory import DatabaseConnectionFactory
from services.erd_service import build_erd_connection_url
import services.sql_agent as sql_agent_mod
import services.sql_engine as sql_engine_mod


@pytest.fixture()
def in_memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Task 1: Neon PostgreSQL ERD SSL & Transaction-Scoped statement_timeout
# ---------------------------------------------------------------------------


def test_build_erd_connection_url_decrypts_connection_string_and_preserves_sslmode(monkeypatch):
    monkeypatch.setattr("services.erd_service.validate_db_host_security", lambda host, allow_private=False: None)
    enc = encrypt_password(
        "postgresql://neondb_owner:sec!ret@ep-cool-sky-123.us-east-2.aws.neon.tech/cloudpulse_billing?sslmode=require"
    )
    conn = models.DatabaseConnection(
        db_type="postgresql",
        host="ep-cool-sky-123.us-east-2.aws.neon.tech",
        port=5432,
        database="cloudpulse_billing",
        connection_string=enc,
    )
    built = build_erd_connection_url(conn)
    assert "sslmode=require" in built
    assert "ep-cool-sky-123.us-east-2.aws.neon.tech" in built
    assert "sec%21ret" in built or "sec!ret" in built


def test_build_erd_connection_url_adds_sslmode_for_discrete_neon_host(monkeypatch):
    monkeypatch.setattr("services.erd_service.validate_db_host_security", lambda host, allow_private=False: None)
    conn = models.DatabaseConnection(
        db_type="postgresql",
        host="ep-cool-sky-123.us-east-2.aws.neon.tech",
        port=5432,
        database="cloudpulse_billing",
        username="neondb_owner",
        password=encrypt_password("sec!ret"),
    )
    built = build_erd_connection_url(conn)
    assert "sslmode=require" in built


def test_build_erd_connection_url_blocks_loopback_inside_connection_string(monkeypatch):
    monkeypatch.setenv("ALLOW_PRIVATE_DB_HOSTS", "false")
    monkeypatch.setattr("services.erd_service.ALLOW_PRIVATE_DB_HOSTS", False)
    enc = encrypt_password("postgresql://u:p@127.0.0.1:5432/secret_db?sslmode=require")
    conn = models.DatabaseConnection(db_type="postgresql", host="8.8.8.8", connection_string=enc)
    with pytest.raises(ValueError, match="loopback|private|not permitted"):
        build_erd_connection_url(conn)


def test_postgres_engines_never_pass_startup_statement_timeout_options(monkeypatch):
    captured_factory_kwargs = []
    real_create_engine = sql_engine_mod.create_engine

    def _spy_factory_create_engine(url, **kwargs):
        captured_factory_kwargs.append(kwargs)
        return real_create_engine("sqlite:///:memory:")

    monkeypatch.setattr("services.connection_factory.create_engine", _spy_factory_create_engine)
    monkeypatch.setattr(
        DatabaseConnectionFactory,
        "validate_host_ssrf",
        classmethod(lambda cls, host, port=None: host),
    )
    DatabaseConnectionFactory.create_engine_instance(
        db_type="postgresql",
        host="ep-cool-sky-123.aws.neon.tech",
        port=5432,
        database="cloudpulse_billing",
        username="u",
        password="p",
        statement_timeout_ms=5000,
    )
    assert captured_factory_kwargs
    assert "options" not in captured_factory_kwargs[0].get("connect_args", {})

    # Verify SQLAgent.execute_dry_run_rollback never passes startup options
    captured_dryrun_kwargs = []
    executed_sql_statements = []

    class _FakeNested:
        def rollback(self):
            pass

    class _FakeConn:
        def begin_nested(self):
            return _FakeNested()

        def execute(self, stmt, *a, **kw):
            executed_sql_statements.append(str(stmt))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _FakeEngine:
        def connect(self):
            return _FakeConn()

        def dispose(self):
            pass

    monkeypatch.setattr(
        "services.sql_agent.DatabaseConnectionFactory.get_connection_url",
        lambda db_conn: "postgresql://u:p@ep-cool-sky-123.aws.neon.tech/cloudpulse_billing?sslmode=require",
    )
    monkeypatch.setattr(
        "services.sql_engine.get_pooled_engine",
        lambda url, connect_args=None, connection_id=None: (
            captured_dryrun_kwargs.append(connect_args or {}) or _FakeEngine()
        ),
    )

    pg_conn = models.DatabaseConnection(
        id=2,
        db_type="postgresql",
        host="ep-cool-sky-123.aws.neon.tech",
        database="cloudpulse_billing",
    )
    ok, err = sql_agent_mod.SQLAgent().execute_dry_run_rollback(pg_conn, "SELECT 1")
    assert ok is True, err
    assert captured_dryrun_kwargs
    assert "options" not in captured_dryrun_kwargs[0]
    assert any("SET LOCAL statement_timeout" in s for s in executed_sql_statements)

    # Verify execute_safe_sql never passes startup options and runs SET LOCAL statement_timeout
    captured_safe_kwargs = []
    executed_safe_statements = []

    class _FakeSafeResult:
        returns_rows = True

        def keys(self):
            return ["one"]

        def fetchmany(self, n):
            return [(1,)]

    class _FakeSafeConn:
        connection = SimpleNamespace(dbapi_connection=None)

        def execute(self, stmt, *a, **kw):
            executed_safe_statements.append(str(stmt))
            return _FakeSafeResult()

        def rollback(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _FakeSafeEngine:
        def connect(self):
            return _FakeSafeConn()

        def dispose(self):
            pass

    monkeypatch.setattr(
        "services.sql_engine.DatabaseConnectionFactory.get_connection_url",
        lambda db_conn: "postgresql://u:p@ep-cool-sky-123.aws.neon.tech/cloudpulse_billing?sslmode=require",
    )
    monkeypatch.setattr(
        "services.sql_engine.get_pooled_engine",
        lambda url, connect_args=None, connection_id=None: (
            captured_safe_kwargs.append(connect_args or {}) or _FakeSafeEngine()
        ),
    )
    res = sql_engine_mod.execute_safe_sql(pg_conn, "SELECT 1 AS one", max_rows=5)
    assert res["row_count"] == 1
    assert captured_safe_kwargs
    assert "options" not in captured_safe_kwargs[0]
    assert any("SET LOCAL statement_timeout" in s for s in executed_safe_statements)
