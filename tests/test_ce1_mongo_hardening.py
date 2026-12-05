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


def test_context_parity_glossary_and_plan_key(isolated_db: Session, tmp_path: Path, monkeypatch):
    from services.sql_engine import generate_sql_from_nl

    tenant, _, mongo_conn = _create_cloudpulse_dual_db(isolated_db, tmp_path)
    isolated_db.add(models.GlossaryTerm(
        tenant_id=tenant.id,
        term="Active Event",
        definition="event_type = 'feature_used'",
        status="approved",
    ))
    isolated_db.commit()

    captured = {}

    def fake_gen(**kw):
        captured["prompt"] = kw["prompt"]
        return '{"collection": "product_events", "pipeline": [{"$count": "total"}]}'

    monkeypatch.setattr("services.llm_generation_service.llm_gateway.generate_sync", fake_gen)
    res = generate_sql_from_nl(
        mongo_conn,
        "Count product events",
        db_session=isolated_db,
        tenant_id=tenant.id,
        structured_context_text="Active filter: plan_tier=enterprise",
    )
    assert "plan" in res and res["plan"]["collection"] == "product_events"
    assert "Active filter: plan_tier=enterprise" in captured["prompt"]
    assert "Active Event" in captured["prompt"]


def test_repair_loop_fixes_invalid_plan_in_two_attempts(isolated_db: Session, tmp_path: Path, monkeypatch):
    from services.mongo_query import generate_mongo_query

    _, _, mongo_conn = _create_cloudpulse_dual_db(isolated_db, tmp_path)
    prompts = []
    responses = [
        '{"collection": "product_events", "pipeline": [{"$where": "1==1"}]}',
        '{"collection": "product_events", "pipeline": [{"$count": "total"}]}',
    ]

    def fake_gen(**kw):
        prompts.append(kw["prompt"])
        return responses.pop(0)

    monkeypatch.setattr("services.llm_generation_service.llm_gateway.generate_sync", fake_gen)
    res = generate_mongo_query(mongo_conn, "How many product events?")
    assert res["attempts"] == 2
    assert res["corrections_made"] is True
    assert res["plan"]["collection"] == "product_events"
    assert "not read-only or is unsupported" in prompts[1]


def test_unwind_validation_and_cloudpulse_multidb_routing(isolated_db: Session, tmp_path: Path):
    from services.mongo_query import execute_mongo_query, get_cached_mongo_catalog, validate_plan
    from services.query_router import auto_select_database

    tenant, pg_conn, mongo_conn = _create_cloudpulse_dual_db(isolated_db, tmp_path)
    cat = get_cached_mongo_catalog(mongo_conn)

    # 1. Valid $unwind on array field 'tags' passes & executes
    plan = validate_plan(
        {
            "collection": "support_ticket_threads",
            "pipeline": [
                {"$unwind": "$tags"},
                {"$group": {"_id": "$tags", "cnt": {"$sum": 1}}},
            ],
        },
        cat,
    )
    assert plan.collection == "support_ticket_threads"
    exec_res = execute_mongo_query(mongo_conn, plan.model_dump())
    assert exec_res["row_count"] >= 1

    # 2. Object form $unwind works too
    plan_obj = validate_plan(
        {
            "collection": "support_ticket_threads",
            "pipeline": [{"$unwind": {"path": "$tags", "preserveNullAndEmptyArrays": False}}, {"$count": "total"}],
        },
        cat,
    )
    assert plan_obj.collection == "support_ticket_threads"

    # 3. Reject $$ system var, PRIVATE field, and non-array field
    for bad_unwind in ("$$ROOT", "$user_email", "$status", {"path": "$status", "includeArrayIndex": "idx"}):
        with pytest.raises(ValueError):
            validate_plan({"collection": "support_ticket_threads", "pipeline": [{"$unwind": bad_unwind}]}, cat)

    # 4. CloudPulse multi-DB disambiguation: product_events -> MongoDB, invoices -> Postgres
    assert auto_select_database("Count product_events by event_type", tenant.id, isolated_db).id == mongo_conn.id
    assert auto_select_database("Sum invoices total_amount", tenant.id, isolated_db).id == pg_conn.id


def test_review_fixes_mongo_allowed_tables_and_unwind_subfields(isolated_db: Session, tmp_path: Path, monkeypatch):
    from services.mongo_query import generate_mongo_query, validate_plan

    _, _, mongo_conn = _create_cloudpulse_dual_db(isolated_db, tmp_path)

    # Important #3: Fallback during provider outage must respect allowed_tables
    monkeypatch.setattr(
        "services.llm_generation_service.llm_gateway.generate_sync",
        lambda **kw: "Sorry, all AI providers are in cooldown",
    )
    res = generate_mongo_query(
        mongo_conn,
        "Count product_events",
        allowed_tables=["feature_flag_evaluations"],
    )
    assert res.get("sql") == "" or "product_events" not in res.get("sql", "")

    # Important #7: $unwind registers sub-fields of array-of-objects (items[].sku -> $items.sku)
    cat_with_subdocs = {
        "order_docs": {
            "columns": {
                "_id": ["string"],
                "items[].sku": ["string"],
                "items[].qty": ["number"],
            }
        }
    }
    plan = validate_plan(
        {
            "collection": "order_docs",
            "pipeline": [
                {"$unwind": "$items"},
                {"$group": {"_id": "$items.sku", "total_qty": {"$sum": "$items.qty"}}},
            ],
        },
        cat_with_subdocs,
    )
    assert plan.collection == "order_docs"
