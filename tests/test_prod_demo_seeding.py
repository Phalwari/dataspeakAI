"""Tests for $0 production demo seeding (Option A: Neon + MySQL + MongoDB Atlas + R2)."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base
import models
from scripts.ce_demo_data.remote_loaders import (
    _build_create_table_sql,
    _convert_iso_dates,
    _read_sqlite_fixture,
    normalize_cloud_db_url,
)
from scripts.ce_demo_data.schemas_and_data import build_sqlite_databases
from scripts.seed_enterprise_tenants import (
    DEFAULT_SEED_PASSWORD,
    _resolve_widget_origins,
    seed_enterprise_tenants,
)
from services.db_pool import _normalize_mysql_tls_options


def _make_memory_db():
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    Session = sessionmaker(bind=eng)
    return Session()


def test_prod_gate_blocks_without_explicit_flag(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(RuntimeError, match="strictly disabled"):
        seed_enterprise_tenants(db=_make_memory_db(), mode="local")

    with pytest.raises(RuntimeError, match="strictly disabled"):
        seed_enterprise_tenants(db=_make_memory_db(), mode="prod-cloud", allow_production_demo_seed=False)


def test_prod_cloud_requires_strong_password_and_all_urls(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("FRONTEND_URL", "https://dataspeak-ai.vercel.app")
    monkeypatch.setenv("DEMO_PG_CLOUDPULSE_URL", "postgresql://u:p@ep-1.neon.tech/cloudpulse_billing")
    monkeypatch.setenv("DEMO_PG_MEDVISTA_URL", "postgresql://u:p@ep-1.neon.tech/medvista_clinical_ops")
    monkeypatch.setenv("DEMO_MYSQL_NORTHSTAR_URL", "mysql://u:p@tidb.example.com:4000/northstar_ops")
    monkeypatch.setenv("DEMO_MONGO_CLOUDPULSE_URL", "mongodb+srv://u:p@cluster0.mongodb.net/cloudpulse_telemetry")

    # Missing password
    monkeypatch.delenv("DEMO_SEED_PASSWORD", raising=False)
    with pytest.raises(ValueError, match="DEMO_SEED_PASSWORD"):
        seed_enterprise_tenants(
            db=_make_memory_db(),
            mode="prod-cloud",
            allow_production_demo_seed=True,
            skip_embeddings=True,
        )

    # Default dev password rejected
    monkeypatch.setenv("DEMO_SEED_PASSWORD", DEFAULT_SEED_PASSWORD)
    with pytest.raises(ValueError, match="DEMO_SEED_PASSWORD"):
        seed_enterprise_tenants(
            db=_make_memory_db(),
            mode="prod-cloud",
            allow_production_demo_seed=True,
            skip_embeddings=True,
        )

    # Missing one DB URL
    monkeypatch.setenv("DEMO_SEED_PASSWORD", "ProdDemoStrongPass#2026")
    monkeypatch.delenv("DEMO_MYSQL_NORTHSTAR_URL", raising=False)
    with pytest.raises(ValueError, match="DEMO_MYSQL_NORTHSTAR_URL"):
        seed_enterprise_tenants(
            db=_make_memory_db(),
            mode="prod-cloud",
            allow_production_demo_seed=True,
            skip_embeddings=True,
        )


def test_resolve_widget_origins_prod_cloud(monkeypatch):
    monkeypatch.delenv("DEMO_WIDGET_ORIGINS", raising=False)
    monkeypatch.setenv("FRONTEND_URL", "https://dataspeak-ai.vercel.app/")
    monkeypatch.setenv("CORS_ORIGINS", "https://other.example.com, *")
    origins = _resolve_widget_origins("prod-cloud")
    assert origins == ["https://dataspeak-ai.vercel.app"]

    monkeypatch.setenv("DEMO_WIDGET_ORIGINS", "https://demo.dataspeak.ai/, https://dataspeak-ai.vercel.app, *")
    origins2 = _resolve_widget_origins("prod-cloud")
    assert origins2 == ["https://demo.dataspeak.ai", "https://dataspeak-ai.vercel.app"]


def test_normalize_cloud_db_url_and_runtime_mysql_tls():
    pg_url, pg_args = normalize_cloud_db_url("postgres://u:p@ep-1.neon.tech/cloudpulse_billing", "postgresql")
    assert pg_url.startswith("postgresql+psycopg2://")
    assert "sslmode=require" in pg_url
    assert pg_args == {}

    my_url, my_args = normalize_cloud_db_url(
        "mysql://u:p@gateway01.tidbcloud.com:4000/northstar_ops?ssl-mode=REQUIRED",
        "mysql",
    )
    assert my_url.startswith("mysql+pymysql://")
    assert "ssl-mode" not in my_url
    assert "ssl" in my_args
    assert "init_command" not in my_args

    # Runtime db_pool normalization
    norm_rt, rt_args = _normalize_mysql_tls_options(
        "mysql+pymysql://u:p@gateway01.tidbcloud.com:4000/northstar_ops?ssl=true",
        {},
    )
    assert "ssl=" not in norm_rt
    assert "ssl" in rt_args


def test_sqlite_ddl_translation_and_mongo_iso_dates(tmp_path: Path):
    sqlite_paths = build_sqlite_databases(tmp_path)
    ordered, cols_by_tbl, fks_by_tbl, rows_by_tbl = _read_sqlite_fixture(sqlite_paths["northstar_ops"])
    assert "orders" in ordered
    assert ordered.index("orders") < ordered.index("order_items")
    assert len(rows_by_tbl["orders"]) > 0

    mysql_ddl = _build_create_table_sql("orders", cols_by_tbl["orders"], fks_by_tbl["orders"], "mysql")
    assert "`orders`" in mysql_ddl
    assert "DOUBLE" in mysql_ddl

    pg_ddl = _build_create_table_sql("orders", cols_by_tbl["orders"], fks_by_tbl["orders"], "postgresql")
    assert '"orders"' in pg_ddl
    assert "DOUBLE PRECISION" in pg_ddl

    converted = _convert_iso_dates({
        "created_at": "2026-09-15T10:00:00Z",
        "nested": [{"ts": "2026-09-16T12:30:00+00:00"}],
        "note": "not a date",
    })
    assert isinstance(converted["created_at"], datetime)
    assert converted["created_at"].tzinfo == timezone.utc
    assert isinstance(converted["nested"][0]["ts"], datetime)
    assert converted["note"] == "not a date"


def test_seed_enterprise_tenants_prod_cloud_end_to_end(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DEMO_SEED_PASSWORD", "ProdDemoStrongPass#2026")
    monkeypatch.setenv("FRONTEND_URL", "https://dataspeak-ai.vercel.app")
    monkeypatch.setenv("DEMO_PG_CLOUDPULSE_URL", "postgresql://u:p@ep-1.neon.tech/cloudpulse_billing?sslmode=require")
    monkeypatch.setenv("DEMO_PG_MEDVISTA_URL", "postgresql://u:p@ep-1.neon.tech/medvista_clinical_ops?sslmode=require")
    monkeypatch.setenv("DEMO_MYSQL_NORTHSTAR_URL", "mysql://u:p@gateway01.tidbcloud.com:4000/northstar_ops?ssl-mode=REQUIRED")
    monkeypatch.setenv("DEMO_MONGO_CLOUDPULSE_URL", "mongodb+srv://u:p@cluster0.mongodb.net/cloudpulse_telemetry")
    monkeypatch.setenv("STORAGE_BACKEND", "s3")

    db = _make_memory_db()
    mock_storage = MagicMock()
    mock_storage.store_file.side_effect = lambda tenant_id, doc_id, source_path, sha256_hash, filename=None: (
        f"documents/{tenant_id}/{doc_id}_{sha256_hash}.bin"
    )

    with (
        patch("scripts.seed_enterprise_tenants.populate_remote_relational_db", return_value={"ok": 1}) as mock_rel,
        patch("scripts.seed_enterprise_tenants.populate_remote_mongodb", return_value={"ok": 1}) as mock_mongo,
        patch("services.storage.get_storage_service", return_value=mock_storage),
    ):
        res = seed_enterprise_tenants(
            db=db,
            mode="prod-cloud",
            reset=True,
            data_dir=tmp_path / "data",
            vector_store_dir=str(tmp_path / "vs"),
            skip_embeddings=True,
            allow_production_demo_seed=True,
        )

    assert res["ok"] is True
    assert res["mode"] == "prod-cloud"
    assert mock_rel.call_count == 3
    assert mock_mongo.call_count == 1
    assert mock_storage.store_file.call_count == 18

    conns = db.query(models.DatabaseConnection).all()
    assert {c.db_type for c in conns} == {"postgresql", "mysql", "mongodb"}
    schemas = {s.schema_name for s in db.query(models.DatabaseSchema).all()}
    assert schemas == {"public", "northstar_ops"}

    widgets = db.query(models.WidgetKey).all()
    assert len(widgets) == 3
    assert all(w.allowed_origins == ["https://dataspeak-ai.vercel.app"] for w in widgets)

    docs = db.query(models.Document).all()
    assert len(docs) == 18
    assert all(d.storage_key and d.storage_key.startswith("documents/") for d in docs)

    verify_res = seed_enterprise_tenants(
        db=db,
        mode="prod-cloud",
        verify_only=True,
        allow_production_demo_seed=True,
    )
    assert verify_res["ok"] is True
