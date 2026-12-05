"""Phase CE-1 Sprint CE-1.2-A deterministic offline MongoDB hardening tests."""
from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.orm import Session

import models
from services.crypto_service import encrypt_secret
from tests.fixtures.ce_tenants.schemas_and_data import (
    build_mongo_fixture,
    build_sqlite_databases,
    get_sqlite_schema_metadata,
)


def _create_cloudpulse_dual_db(db: Session, tmp_path: Path):
    sql_paths = build_sqlite_databases(tmp_path / "sql")
    mongo_path = build_mongo_fixture(tmp_path / "mongo")

    tenant = models.Tenant(name="CloudPulse_CE1")
    db.add(tenant)
    db.flush()

    pg_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="cloudpulse | cloudpulse_billing | postgres",
        db_type="sqlite",
        host="localhost",
        port=0,
        database=str(sql_paths["cloudpulse_billing"]),
        connection_string=encrypt_secret(f"sqlite:///{sql_paths['cloudpulse_billing'].as_posix()}"),
        status="active",
    )
    db.add(pg_conn)
    db.flush()
    schema = models.DatabaseSchema(connection_id=pg_conn.id, schema_name="main")
    db.add(schema)
    db.flush()
    for t_spec in get_sqlite_schema_metadata(sql_paths["cloudpulse_billing"], "cloudpulse_billing"):
        tbl = models.TableMetadata(schema_id=schema.id, table_name=t_spec["table_name"], row_count_estimate=t_spec["row_count_estimate"])
        db.add(tbl)
        db.flush()
        for c_spec in t_spec["columns"]:
            db.add(models.ColumnMetadata(
                table_id=tbl.id, column_name=c_spec["column_name"], data_type=c_spec["data_type"],
                is_pii=c_spec["is_pii"], is_primary_key=c_spec["is_primary_key"],
                is_foreign_key=c_spec["is_foreign_key"], foreign_key_target=c_spec["foreign_key_target"],
            ))

    mongo_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="cloudpulse | cloudpulse_telemetry | mongodb",
        db_type="mongodb",
        host="localhost",
        port=27017,
        database="cloudpulse_telemetry",
        connection_string=encrypt_secret(f"localmongo://{mongo_path.as_posix()}/cloudpulse_telemetry"),
        status="active",
    )
    db.add(mongo_conn)
    db.commit()
    return tenant, pg_conn, mongo_conn


def test_catalog_cache_single_discovery_and_eviction(isolated_db: Session, tmp_path: Path, monkeypatch):
    import services.mongo_query as mq
    from services.mongo_query import evict_mongo_catalog_cache, get_cached_mongo_catalog

    evict_mongo_catalog_cache()
    _, _, mongo_conn = _create_cloudpulse_dual_db(isolated_db, tmp_path)

    calls = []
    orig_discover = mq.discover_catalog

    def spy_discover(database):
        calls.append(1)
        return orig_discover(database)

    monkeypatch.setattr("services.mongo_query.discover_catalog", spy_discover)

    cat1 = get_cached_mongo_catalog(mongo_conn)
    cat2 = get_cached_mongo_catalog(mongo_conn)
    assert cat1 == cat2
    assert "product_events" in cat1
    assert len(calls) == 1

    evict_mongo_catalog_cache(mongo_conn.id)
    get_cached_mongo_catalog(mongo_conn)
    assert len(calls) == 2
