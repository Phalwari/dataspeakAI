"""
Audit Track 2 — SQL-01: Attempt-1 dry-run verification, JOIN/CTE column validation,
and removal of simulated schema fallback.
"""

import os
import sys
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import Column, ForeignKey, Integer, String, create_engine, text
from sqlalchemy.orm import declarative_base

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import models
from services.sql_agent import SQLAgent
from services.sql_engine import get_db_schema_context


AuditBase = declarative_base()


class AuditUser(AuditBase):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String)
    email = Column(String)


class AuditOrder(AuditBase):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    total_amount = Column(Integer)
    status = Column(String)


@pytest.fixture
def sqlite_conn(tmp_path):
    """Temporary SQLite database with users and orders tables."""
    db_file = tmp_path / "audit_sql01.db"
    db_url = f"sqlite:///{db_file}"

    engine = create_engine(db_url)
    AuditBase.metadata.create_all(engine)
    with engine.connect() as conn:
        conn.execute(text("INSERT INTO users (id, username, email) VALUES (1, 'alice', 'alice@example.com')"))
        conn.execute(text("INSERT INTO orders (id, user_id, total_amount, status) VALUES (10, 1, 250, 'paid')"))
        conn.commit()
    engine.dispose()

    conn_model = MagicMock(spec=models.DatabaseConnection)
    conn_model.id = 101
    conn_model.tenant_id = 1
    conn_model.database = str(db_file).replace("\\", "/")
    conn_model.db_type = "sqlite"
    conn_model.connection_string = db_url
    conn_model.host = ""
    conn_model.port = None
    conn_model.username = ""
    conn_model.password = ""
    return conn_model


def test_validate_ast_identifiers_catches_unqualified_bad_column_in_join_and_cte(sqlite_conn):
    """
    - Multi-table JOIN with nonexistent unqualified column fails validation.
    - CTE referencing nonexistent column from physical table fails validation.
    """
    agent = SQLAgent()

    # Multi-table JOIN with nonexistent unqualified column
    bad_join_sql = (
        "SELECT users.id, nonexistent_metric "
        "FROM users "
        "JOIN orders ON users.id = orders.user_id"
    )
    ok_join, err_join = agent.validate_ast_identifiers(bad_join_sql, sqlite_conn)
    assert ok_join is False
    assert err_join is not None
    assert "nonexistent_metric" in err_join

    # Valid multi-table JOIN with unqualified columns present in joined tables should still pass
    good_join_sql = (
        "SELECT username, total_amount "
        "FROM users "
        "JOIN orders ON users.id = orders.user_id"
    )
    ok_good_join, err_good_join = agent.validate_ast_identifiers(good_join_sql, sqlite_conn)
    assert ok_good_join is True
    assert err_good_join is None

    # CTE referencing nonexistent column from physical table
    bad_cte_sql = (
        "WITH recent_orders AS ("
        "  SELECT id, ghost_column FROM orders"
        ") SELECT * FROM recent_orders"
    )
    ok_cte, err_cte = agent.validate_ast_identifiers(bad_cte_sql, sqlite_conn)
    assert ok_cte is False
    assert err_cte is not None
    assert "ghost_column" in err_cte

    # Valid CTE referencing real columns from physical table should pass
    good_cte_sql = (
        "WITH recent_orders AS ("
        "  SELECT id, total_amount AS amount_sum FROM orders"
        ") SELECT id, amount_sum FROM recent_orders"
    )
    ok_good_cte, err_good_cte = agent.validate_ast_identifiers(good_cte_sql, sqlite_conn)
    assert ok_good_cte is True
    assert err_good_cte is None


def test_attempt_1_runs_dry_run_and_no_simulated_schema_fallback(sqlite_conn):
    """
    - SQLAgent.run invokes execute_dry_run_rollback on attempt == 1.
    - get_db_schema_context returns explicit unavailable marker (NOT users/orders/products
      simulated schema) when connection_url is missing and DB schema metadata is absent.
    """
    agent = SQLAgent(max_attempts=1)
    dry_run_calls = []

    original_dry_run = agent.execute_dry_run_rollback

    def spy_dry_run(db_conn, sql_query, allowed_tables=None):
        dry_run_calls.append(sql_query)
        return original_dry_run(db_conn, sql_query, allowed_tables=allowed_tables)

    with (
        patch.object(agent, "execute_dry_run_rollback", side_effect=spy_dry_run),
        patch(
            "services.sql_agent.llm_gateway.generate_sync",
            return_value="```sql\nSELECT id, username FROM users\n```\nExplanation: List users.",
        ),
    ):
        res = agent.run(sqlite_conn, "List users")

    assert res["status"] == "success"
    assert res["attempts"] == 1
    assert len(dry_run_calls) == 1, "SQLAgent.run must invoke execute_dry_run_rollback on attempt 1"

    # Missing connection_url + no DB schema metadata -> explicit unavailable marker, NOT simulated schema
    unconfigured_conn = MagicMock(spec=models.DatabaseConnection)
    unconfigured_conn.id = 999
    unconfigured_conn.tenant_id = 1
    unconfigured_conn.database = "missing_db"
    unconfigured_conn.db_type = "postgresql"
    unconfigured_conn.connection_string = None
    unconfigured_conn.host = None
    unconfigured_conn.port = None
    unconfigured_conn.username = None
    unconfigured_conn.password = None

    with patch("services.sql_engine.get_connection_url", return_value=None):
        ctx = get_db_schema_context(unconfigured_conn, db_session=None)

    assert "SIMULATED" not in ctx.upper()
    assert "Table: users" not in ctx
    assert "Table: orders" not in ctx
    assert "Table: products" not in ctx
    assert "UNAVAILABLE" in ctx.upper()
