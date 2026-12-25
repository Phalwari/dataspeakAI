"""Security and regression tests for POST /api/public/tools/sql-safety-check (SEO-4.1-A)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("ENVIRONMENT", "development")

import database  # noqa: E402
from main import app  # noqa: E402
from routers.public_tools import (  # noqa: E402
    MAX_SQL_LENGTH,
    RATE_LIMIT_MAX_REQUESTS,
    reset_public_tool_rate_limits,
)

ENDPOINT = "/api/public/tools/sql-safety-check"


@pytest.fixture(autouse=True)
def _clear_rate_limits() -> None:
    reset_public_tool_rate_limits()


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("TRUSTED_PROXIES", "testclient")
    return TestClient(app)


@pytest.mark.parametrize("dialect", ["postgres", "mysql", "sqlite"])
def test_safe_cte_select_passes_across_dialects(client: TestClient, dialect: str) -> None:
    sql = (
        "WITH monthly_orders AS ("
        "SELECT customer_id, total_amount FROM orders WHERE status = 'paid'"
        ") SELECT customer_id, SUM(total_amount) AS revenue FROM monthly_orders "
        "GROUP BY customer_id ORDER BY revenue DESC LIMIT 10"
    )
    resp = client.post(ENDPOINT, json={"sql": sql, "dialect": dialect}, headers={"X-Forwarded-For": "198.51.100.1"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_read_only"] is True
    assert body["dialect"] == dialect
    assert body["statement_types"] == ["SELECT"]
    assert body["referenced_tables"] == ["orders"]
    assert body["blocked_reasons"] == []
    assert body["warnings"] == []


def test_select_star_missing_limit_and_comment_emit_warnings(client: TestClient) -> None:
    sql = "-- inspect all orders\nSELECT * FROM orders"
    resp = client.post(ENDPOINT, json={"sql": sql, "dialect": "postgres"}, headers={"X-Forwarded-For": "198.51.100.2"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_read_only"] is True
    assert body["blocked_reasons"] == []
    joined_warnings = " ".join(body["warnings"]).lower()
    assert "comment" in joined_warnings
    assert "select *" in joined_warnings
    assert "limit" in joined_warnings


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE users",
        "DELETE FROM orders WHERE id = 1",
        "INSERT INTO users (name) VALUES ('alice')",
        "UPDATE users SET role = 'admin' WHERE id = 1",
        "ALTER TABLE users ADD COLUMN phone TEXT",
        "CREATE TABLE hacked (id INT)",
        "SELECT id INTO backup_users FROM users",
    ],
)
def test_write_and_ddl_statements_are_blocked(client: TestClient, sql: str) -> None:
    resp = client.post(ENDPOINT, json={"sql": sql, "dialect": "postgres"}, headers={"X-Forwarded-For": "198.51.100.3"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_read_only"] is False
    assert len(body["blocked_reasons"]) >= 1


def test_stacked_multi_statements_are_blocked(client: TestClient) -> None:
    sql = "SELECT id FROM users LIMIT 1; DROP TABLE users;"
    resp = client.post(ENDPOINT, json={"sql": sql, "dialect": "postgres"}, headers={"X-Forwarded-For": "198.51.100.4"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_read_only"] is False
    assert any("multiple" in r.lower() or "semicolon" in r.lower() for r in body["blocked_reasons"])


def test_malformed_sql_fails_closed(client: TestClient) -> None:
    resp = client.post(
        ENDPOINT,
        json={"sql": "SELECT FROM WHERE ??? )))", "dialect": "postgres"},
        headers={"X-Forwarded-For": "198.51.100.5"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_read_only"] is False
    assert len(body["blocked_reasons"]) >= 1


def test_oversized_payload_is_rejected(client: TestClient) -> None:
    oversized = "SELECT 1 -- " + ("a" * MAX_SQL_LENGTH)
    assert len(oversized) > MAX_SQL_LENGTH
    resp = client.post(
        ENDPOINT,
        json={"sql": oversized, "dialect": "postgres"},
        headers={"X-Forwarded-For": "198.51.100.6"},
    )
    assert resp.status_code in (413, 422)


def test_rate_limit_enforces_20_requests_per_minute_per_ip(client: TestClient) -> None:
    payload = {"sql": "SELECT id FROM users LIMIT 5", "dialect": "postgres"}
    for idx in range(RATE_LIMIT_MAX_REQUESTS):
        resp = client.post(ENDPOINT, json=payload, headers={"X-Forwarded-For": "203.0.113.10"})
        assert resp.status_code == 200, f"Request {idx + 1} unexpectedly failed: {resp.status_code}"

    blocked = client.post(ENDPOINT, json=payload, headers={"X-Forwarded-For": "203.0.113.10"})
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers

    other_ip = client.post(ENDPOINT, json=payload, headers={"X-Forwarded-For": "203.0.113.11"})
    assert other_ip.status_code == 200


def test_zero_database_connections_opened(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def _fail_db(*args, **kwargs):
        raise AssertionError("DB must not be touched by stateless sql-safety-check endpoint")

    monkeypatch.setattr(database, "SessionLocal", _fail_db)
    monkeypatch.setattr(database.engine, "connect", _fail_db)

    resp = client.post(
        ENDPOINT,
        json={"sql": "SELECT id, email FROM customers LIMIT 5", "dialect": "postgres"},
        headers={"X-Forwarded-For": "198.51.100.9"},
    )
    assert resp.status_code == 200
    assert resp.json()["is_read_only"] is True
