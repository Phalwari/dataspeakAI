"""Tests for $0 production demo seeding (Option A: Neon + MySQL + MongoDB Atlas + R2)."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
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
    populate_remote_mongodb,
)
from scripts.ce_demo_data.schemas_and_data import (
    build_mongo_fixture,
    build_sqlite_databases,
)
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
    mock_storage.store_dataset_file.side_effect = (
        lambda tenant_id, safe_filename, source_path: f"datasets/{tenant_id}/{safe_filename}"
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
            enable_vision=False,
        )

    assert res["ok"] is True
    assert res["mode"] == "prod-cloud"
    assert mock_rel.call_count == 3
    assert mock_mongo.call_count == 1
    assert mock_storage.store_file.call_count == 24

    conns = db.query(models.DatabaseConnection).all()
    assert {c.db_type for c in conns} == {"postgresql", "mysql", "mongodb", "sqlite"}
    schemas = {s.schema_name for s in db.query(models.DatabaseSchema).all()}
    assert {"public", "northstar_ops"}.issubset(schemas)
    # SQLite catalogs live under "main" (erd_service.default_schema_for), the same name the
    # ERD and SQL schema lookups read; they used to be stored under the file path and missed.
    shopify_conn = next(c for c in conns if c.db_type == "sqlite" and (c.database or "").endswith("shopify_t2_1.db"))
    shopify_schemas = {
        s.schema_name
        for s in db.query(models.DatabaseSchema).filter(models.DatabaseSchema.connection_id == shopify_conn.id)
    }
    assert shopify_schemas == {"main"}

    widgets = db.query(models.WidgetKey).all()
    assert len(widgets) == 3
    assert all(w.allowed_origins == ["https://dataspeak-ai.vercel.app"] for w in widgets)

    docs = db.query(models.Document).all()
    assert len(docs) == 24
    assert all(d.storage_key and d.storage_key.startswith("documents/") for d in docs)

    verify_res = seed_enterprise_tenants(
        db=db,
        mode="prod-cloud",
        verify_only=True,
        allow_production_demo_seed=True,
    )
    assert verify_res["ok"] is True


class _FakeMongoCollection:
    def __init__(self) -> None:
        self.dropped = False
        self.docs = []

    def drop(self) -> None:
        self.dropped = True
        self.docs.clear()

    def count_documents(self, _query) -> int:
        return len(self.docs)

    def insert_many(self, docs, ordered: bool = True) -> None:
        self.docs.extend(docs)


class _FakeMongoDatabase:
    def __init__(self) -> None:
        self.collections: dict[str, _FakeMongoCollection] = {}

    def __getitem__(self, name: str) -> _FakeMongoCollection:
        return self.collections.setdefault(name, _FakeMongoCollection())


class _FakeMongoClient:
    def __init__(self) -> None:
        self.databases: dict[str, _FakeMongoDatabase] = {}
        self.closed = False

    def __getitem__(self, name: str) -> _FakeMongoDatabase:
        return self.databases.setdefault(name, _FakeMongoDatabase())

    def close(self) -> None:
        self.closed = True


def test_populate_remote_mongodb_unwraps_databases_fixture(tmp_path: Path):
    fixture_path = build_mongo_fixture(tmp_path)
    fake_client = _FakeMongoClient()
    fake_pymongo = SimpleNamespace(MongoClient=MagicMock(return_value=fake_client))

    with patch.dict(sys.modules, {"pymongo": fake_pymongo}):
        counts = populate_remote_mongodb(
            fixture_path,
            "mongodb+srv://u:p@cluster0.mongodb.net/cloudpulse_telemetry",
            "cloudpulse_telemetry",
            reset=True,
        )

    assert "databases" not in counts
    assert counts == {
        "product_events": 12,
        "support_ticket_threads": 6,
        "feature_flag_evaluations": 3,
        "webhook_delivery_logs": 3,
    }
    assert fake_client.closed is True

    fake_db = fake_client.databases["cloudpulse_telemetry"]
    assert set(fake_db.collections.keys()) == set(counts.keys())
    assert all(coll.dropped for coll in fake_db.collections.values())

    first_event = fake_db.collections["product_events"].docs[0]
    assert isinstance(first_event["created_at"], datetime)
    assert first_event["created_at"].tzinfo == timezone.utc

    first_webhook = fake_db.collections["webhook_delivery_logs"].docs[0]
    assert isinstance(first_webhook["delivered_at"], datetime)
    assert first_webhook["delivered_at"].tzinfo == timezone.utc

    # Flat {coll_name: [docs]} fixture format remains supported
    flat_path = tmp_path / "flat_mongo.json"
    flat_path.write_text(json.dumps({"events": [{"_id": "1", "ts": "2026-09-01T00:00:00Z"}]}), encoding="utf-8")
    flat_client = _FakeMongoClient()
    fake_pymongo_flat = SimpleNamespace(MongoClient=MagicMock(return_value=flat_client))
    with patch.dict(sys.modules, {"pymongo": fake_pymongo_flat}):
        flat_counts = populate_remote_mongodb(
            flat_path,
            "mongodb+srv://u:p@cluster0.mongodb.net/custom_db",
            "custom_db",
            reset=True,
        )
    assert flat_counts == {"events": 1}

    # Multi-database fixture without matching db_name raises ValueError
    multi_path = tmp_path / "multi_mongo.json"
    multi_path.write_text(json.dumps({"databases": {"db_a": {}, "db_b": {}}}), encoding="utf-8")
    with patch.dict(sys.modules, {"pymongo": fake_pymongo_flat}):
        with pytest.raises(ValueError, match="missing database 'missing_db'"):
            populate_remote_mongodb(
                multi_path,
                "mongodb+srv://u:p@cluster0.mongodb.net/missing_db",
                "missing_db",
                reset=True,
            )
