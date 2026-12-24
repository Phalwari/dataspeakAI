"""SI-2.1-A-T02 & T03: Cloud warehouse dialect adapters, Fernet auth, write-SQL rejection & metadata-only profiling."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
import sqlglot

from services import connection_factory, schema_profiler, sql_engine


EXPECTED_WAREHOUSES = {"snowflake", "bigquery", "databricks", "redshift", "clickhouse"}


def test_cloud_warehouse_dialects_and_sqlglot_mapping():
    assert connection_factory.CLOUD_WAREHOUSE_DIALECTS == EXPECTED_WAREHOUSES
    assert sql_engine.CLOUD_WAREHOUSE_DIALECTS == EXPECTED_WAREHOUSES
    for name in EXPECTED_WAREHOUSES:
        mapped = connection_factory.SQLGLOT_WAREHOUSE_DIALECT_MAP[name]
        # Verify sqlglot accepts the mapped dialect
        parsed = sqlglot.parse_one("SELECT 1 AS ok", read=mapped)
        assert parsed is not None


def test_warehouse_auth_fernet_roundtrip():
    auth_payload = {
        "account": "xy12345.us-east-1",
        "private_key": "-----BEGIN PRIVATE KEY-----\nSUPERSECRET\n-----END PRIVATE KEY-----",
        "warehouse": "COMPUTE_WH",
    }
    token = connection_factory.encrypt_warehouse_auth(auth_payload)
    assert isinstance(token, str) and token
    assert "SUPERSECRET" not in token
    assert "xy12345" not in token

    restored = connection_factory.decrypt_warehouse_auth(token)
    assert restored == auth_payload


@pytest.mark.parametrize("dialect", sorted(EXPECTED_WAREHOUSES))
def test_validate_read_only_sql_allows_select_and_blocks_writes(dialect: str):
    ok, reason = sql_engine.validate_read_only_sql(
        "WITH cte AS (SELECT id, region FROM orders) SELECT region, COUNT(*) FROM cte GROUP BY region",
        dialect=dialect,
    )
    assert ok is True, f"{dialect} rejected valid CTE SELECT: {reason}"

    for bad_sql in (
        "INSERT INTO orders VALUES (1, 'NA')",
        "UPDATE orders SET region = 'EU' WHERE id = 1",
        "DELETE FROM orders WHERE id = 1",
        "MERGE INTO orders USING src ON orders.id = src.id WHEN MATCHED THEN DELETE",
        "CREATE TABLE tmp_x (id INT)",
        "ALTER TABLE orders ADD COLUMN foo INT",
        "DROP TABLE orders",
        "TRUNCATE TABLE orders",
        "COPY INTO orders FROM @my_stage",
        "PUT file:///tmp/a.csv @my_stage",
        "GET @my_stage file:///tmp/",
        "EXPORT DATA OPTIONS(uri='gs://b/*.csv') AS SELECT 1",
        "GRANT SELECT ON orders TO ROLE analyst",
        "REVOKE SELECT ON orders FROM ROLE analyst",
        "CALL sp_do_work()",
    ):
        is_ok, _ = sql_engine.validate_read_only_sql(bad_sql, dialect=dialect)
        assert is_ok is False, f"{dialect} should reject write/admin SQL: {bad_sql}"


def test_build_warehouse_connection_url_reports_missing_driver_or_builds_url():
    conn = SimpleNamespace(
        db_type="snowflake",
        host="xy12345.snowflakecomputing.com",
        port=443,
        username="svc_reader",
        password=None,
        database="ANALYTICS",
        connection_string=None,
        warehouse_auth_json_encrypted=connection_factory.encrypt_warehouse_auth(
            {"account": "xy12345", "warehouse": "COMPUTE_WH"}
        ),
    )
    url = connection_factory.build_warehouse_connection_url(conn)
    assert url is not None and "snowflake" in url.lower()


@pytest.mark.parametrize("dialect", ["snowflake", "bigquery", "databricks", "redshift"])
def test_build_warehouse_metadata_query_uses_information_schema(dialect: str):
    sql = schema_profiler.build_warehouse_metadata_query(dialect, schema_name="analytics")
    assert "INFORMATION_SCHEMA" in sql.upper()
    assert "COUNT(" not in sql.upper()
    assert "DISTINCT" not in sql.upper()


def test_build_warehouse_metadata_query_clickhouse_uses_system_columns():
    sql = schema_profiler.build_warehouse_metadata_query("clickhouse", schema_name="analytics")
    assert "SYSTEM.COLUMNS" in sql.upper()
    assert "COUNT(" not in sql.upper()
    assert "DISTINCT" not in sql.upper()


def test_is_cloud_warehouse_skips_full_table_scans():
    for dialect in EXPECTED_WAREHOUSES:
        assert schema_profiler.is_cloud_warehouse_dialect(dialect) is True
    assert schema_profiler.is_cloud_warehouse_dialect("sqlite") is False
    assert schema_profiler.is_cloud_warehouse_dialect("postgresql") is False
