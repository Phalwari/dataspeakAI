"""Phase CE-1 Sprint CE-1.1-A & CE-1.1-B deterministic offline SQL hardening tests."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Dict

import pytest
from sqlalchemy.orm import Session

import models
from services.crypto_service import encrypt_secret
from services.query_router import (
    _get_catalog_table_and_column_names,
    auto_select_database,
    classify_query_route,
)
from tests.fixtures.ce_tenants.schemas_and_data import (
    APPROVED_JOIN_SPECS,
    build_sqlite_databases,
    get_sqlite_schema_metadata,
)


def _create_ce_tenant_with_catalog(
    db: Session,
    tmp_path: Path,
    slug: str = "northstar",
    db_key: str = "northstar_ops",
    with_catalog: bool = True,
) -> tuple[models.Tenant, models.DatabaseConnection, Path]:
    db_paths = build_sqlite_databases(tmp_path / "sql")
    sqlite_path = db_paths[db_key]

    tenant = models.Tenant(name=f"Tenant_{slug}")
    db.add(tenant)
    db.flush()

    conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name=f"{slug} | {db_key}",
        db_type="sqlite",
        host="localhost",
        port=0,
        database=str(sqlite_path),
        username="",
        password="",
        connection_string=encrypt_secret(f"sqlite:///{sqlite_path.as_posix()}"),
        status="active",
    )
    db.add(conn)
    db.flush()

    if with_catalog:
        schema = models.DatabaseSchema(connection_id=conn.id, schema_name="main")
        db.add(schema)
        db.flush()
        for t_spec in get_sqlite_schema_metadata(sqlite_path, db_key):
            tbl = models.TableMetadata(
                schema_id=schema.id,
                table_name=t_spec["table_name"],
                row_count_estimate=t_spec["row_count_estimate"],
            )
            db.add(tbl)
            db.flush()
            for c_spec in t_spec["columns"]:
                db.add(
                    models.ColumnMetadata(
                        table_id=tbl.id,
                        column_name=c_spec["column_name"],
                        data_type=c_spec["data_type"],
                        is_pii=c_spec["is_pii"],
                        is_primary_key=c_spec["is_primary_key"],
                        is_foreign_key=c_spec["is_foreign_key"],
                        foreign_key_target=c_spec["foreign_key_target"],
                        is_nullable=c_spec["is_nullable"],
                    )
                )
        for j_spec in APPROVED_JOIN_SPECS.get(db_key, []):
            db.add(
                models.ApprovedJoin(
                    tenant_id=tenant.id,
                    connection_id=conn.id,
                    schema_id=schema.id,
                    source_table=j_spec["source_table"],
                    source_columns=j_spec["source_columns"],
                    target_table=j_spec["target_table"],
                    target_columns=j_spec["target_columns"],
                    cardinality=j_spec["cardinality"],
                    direction=j_spec["direction"],
                    source_kind="foreign_key",
                    status="approved",
                )
            )
    db.commit()
    return tenant, conn, sqlite_path


def test_router_no_reflection_on_cataloged_db(isolated_db: Session, tmp_path: Path, monkeypatch):
    tenant, conn, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path, "northstar", "northstar_ops", True)

    def fail_create_engine(*args, **kwargs):
        raise AssertionError("Live create_engine must not run on cataloged DB")

    monkeypatch.setattr("sqlalchemy.create_engine", fail_create_engine)
    decision = classify_query_route("Show total orders by state_code", tenant.id, isolated_db)
    assert decision.route_type in {"sql", "hybrid"}
    assert decision.database_id == conn.id

    # Also ensure auto_select_database with multiple cataloged DBs performs 0 live connections
    _, conn2, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path / "c2", "cloudpulse", "cloudpulse_billing", True)
    conn2.tenant_id = tenant.id
    isolated_db.commit()
    selected = auto_select_database("Show total orders", tenant.id, isolated_db)
    assert selected is not None and selected.id == conn.id


def test_router_lazy_sync_once_on_empty_catalog(isolated_db: Session, tmp_path: Path, monkeypatch):
    tenant, conn, _ = _create_ce_tenant_with_catalog(isolated_db, tmp_path, "northstar_empty", "northstar_ops", False)

    import services.sql_engine as sql_engine_mod
    orig_sync = sql_engine_mod.sync_database_catalog
    sync_calls = []

    def spy_sync(c, db):
        sync_calls.append(c.id)
        return orig_sync(c, db)

    monkeypatch.setattr("services.sql_engine.sync_database_catalog", spy_sync)

    tables_1, cols_1 = _get_catalog_table_and_column_names(conn, isolated_db)
    assert len(sync_calls) == 1
    assert "orders" in tables_1
    assert "state_code" in cols_1

    # Second call reads persisted catalog with 0 additional syncs
    tables_2, _ = _get_catalog_table_and_column_names(conn, isolated_db)
    assert len(sync_calls) == 1
    assert "orders" in tables_2
