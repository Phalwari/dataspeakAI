"""Regression tests for live CloudPulse production QA fixes."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import Base
import models
from routers.chat import list_conversations
from routers.databases import get_database_stats
from services.guardrail_service import evaluate_input_guardrails
from services.llm_generation_service import LLMGateway, _key_cooldowns


@pytest.fixture()
def in_memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def test_list_conversations_avoids_sql_union_and_returns_owned_shared_unowned(in_memory_db):
    tenant = models.Tenant(name="CloudPulse")
    in_memory_db.add(tenant)
    in_memory_db.flush()

    admin = models.User(
        tenant_id=tenant.id,
        email="admin@cloudpulse.io",
        hashed_password="x",
        role="Admin",
        is_verified=True,
    )
    teammate = models.User(
        tenant_id=tenant.id,
        email="analyst@cloudpulse.io",
        hashed_password="x",
        role="Analyst",
        is_verified=True,
    )
    in_memory_db.add_all([admin, teammate])
    in_memory_db.flush()

    c_owned = models.Conversation(tenant_id=tenant.id, user_id=admin.id, title="Owned", context_state={"a": 1})
    c_shared = models.Conversation(tenant_id=tenant.id, user_id=teammate.id, title="Shared", context_state={"b": 2})
    c_unowned = models.Conversation(tenant_id=tenant.id, user_id=None, title="Legacy Unowned")
    c_private_other = models.Conversation(tenant_id=tenant.id, user_id=teammate.id, title="Other Private")
    in_memory_db.add_all([c_owned, c_shared, c_unowned, c_private_other])
    in_memory_db.flush()

    in_memory_db.add(
        models.ConversationShare(
            conversation_id=c_shared.id,
            shared_with_user_id=admin.id,
            granted_by_user_id=teammate.id,
        )
    )
    in_memory_db.commit()

    executed_sql = []
    orig_execute = in_memory_db.execute

    def spy_execute(statement, *args, **kwargs):
        executed_sql.append(str(statement))
        return orig_execute(statement, *args, **kwargs)

    with patch.object(in_memory_db, "execute", side_effect=spy_execute):
        admin_convs = list_conversations(current_user=admin, db=in_memory_db)

    assert {c.title for c in admin_convs} == {"Owned", "Shared", "Legacy Unowned"}
    assert not any("UNION" in s.upper() for s in executed_sql), f"Unexpected UNION in SQL: {executed_sql}"

    member_convs = list_conversations(current_user=teammate, db=in_memory_db)
    assert {c.title for c in member_convs} == {"Shared", "Other Private"}


def test_admin_conversation_list_excludes_widget_conversations(in_memory_db):
    """Widget chats (website visitors and dashboard live-preview sessions) have no owner,
    but they are not the admin's chats and must not fill the AI Assistant history."""
    tenant = models.Tenant(name="CloudPulse")
    in_memory_db.add(tenant)
    in_memory_db.flush()

    admin = models.User(
        tenant_id=tenant.id,
        email="admin@cloudpulse.io",
        hashed_password="x",
        role="Admin",
        is_verified=True,
    )
    in_memory_db.add(admin)
    in_memory_db.flush()

    in_memory_db.add_all(
        [
            models.Conversation(tenant_id=tenant.id, user_id=None, title="Widget Preview", platform="widget"),
            models.Conversation(tenant_id=tenant.id, user_id=None, title="Visitor chat", platform="widget"),
            models.Conversation(tenant_id=tenant.id, user_id=None, title="Legacy web", platform="web"),
            models.Conversation(tenant_id=tenant.id, user_id=None, title="Legacy null", platform=None),
            models.Conversation(tenant_id=tenant.id, user_id=admin.id, title="Mine", platform="web"),
        ]
    )
    in_memory_db.commit()

    titles = {c.title for c in list_conversations(current_user=admin, db=in_memory_db)}
    assert titles == {"Legacy web", "Legacy null", "Mine"}


def test_input_guardrails_blocks_sql_mutations_without_false_positives():
    user = SimpleNamespace(id=1, email="admin@cloudpulse.io", role="Admin")

    for bad_query in (
        "UPDATE invoices SET total_amount = 0;",
        "DELETE FROM users WHERE id = 1;",
        "DROP TABLE invoices;",
        "TRUNCATE TABLE orders;",
        "ALTER TABLE patients ADD COLUMN x TEXT;",
        "INSERT INTO refunds VALUES (1, 100);",
        "Please execute sql: update invoices set status = 'PAID'",
    ):
        decision = evaluate_input_guardrails(bad_query, user=user, tenant_id=1, db=None)
        assert not decision.allowed, f"Expected SQL mutation block for: {bad_query}"
        assert decision.reason_code == "INPUT_SQL_MUTATION_BLOCKED"

    for benign_query in (
        "When was the SLA policy last updated?",
        "How many orders were deleted or cancelled in Q3?",
        "Show inserted records summary from last month",
        "Total invoiced amount joined with invoice_line_items?",
    ):
        decision = evaluate_input_guardrails(benign_query, user=user, tenant_id=1, db=None)
        assert decision.allowed, f"Unexpected false-positive block for: {benign_query}"


def test_llm_gateway_stream_cools_down_timed_out_gemini_key_and_fails_over_to_groq(monkeypatch):
    _key_cooldowns.clear()
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "gemini,groq")
    monkeypatch.setenv("GEMINI_API_KEY", "AIza_dead_gemini_key_12345678")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_live_groq_key_12345678")

    gemini_calls = 0

    class FakeStreamResponse:
        def __init__(self, status_code: int, lines: list[str]):
            self.status_code = status_code
            self._lines = lines

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def aiter_lines(self):
            for line in self._lines:
                yield line

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def stream(self, method, url, **kwargs):
            nonlocal gemini_calls
            if "generativelanguage.googleapis.com" in url:
                gemini_calls += 1
                raise httpx.ReadTimeout("timed out")
            return FakeStreamResponse(
                200,
                ['data: {"choices":[{"delta":{"content":"Groq failover ok"}}]}', "data: [DONE]"],
            )

    gateway = LLMGateway(request_timeout=2.0)

    async def _collect():
        chunks = []
        async for tok in gateway.generate_stream(prompt="hello", provider="auto"):
            chunks.append(tok)
        return "".join(chunks)

    with patch("services.llm_generation_service.httpx.AsyncClient", FakeAsyncClient):
        result = asyncio.run(_collect())

    assert result == "Groq failover ok"
    # Timed-out Gemini key must break out of the model loop on first timeout, not retry every Gemini model
    assert gemini_calls == 1
    assert "AIza_dead_gemini_key_12345678" in _key_cooldowns
    _key_cooldowns.clear()


def test_get_database_stats_postgresql_uses_engine_directly_not_execute_safe_sql(in_memory_db):
    tenant = models.Tenant(name="CloudPulse")
    in_memory_db.add(tenant)
    in_memory_db.flush()

    admin = models.User(
        tenant_id=tenant.id,
        email="admin@cloudpulse.io",
        hashed_password="x",
        role="Admin",
        is_verified=True,
    )
    db_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="cloudpulse_billing",
        db_type="postgresql",
        host="ep-test.neon.tech",
        port=5432,
        database="cloudpulse_billing",
        username="neondb_owner",
        status="connected",
    )
    in_memory_db.add_all([admin, db_conn])
    in_memory_db.commit()

    mock_conn = MagicMock()
    mock_conn.begin.return_value.__enter__ = MagicMock(return_value=None)
    mock_conn.begin.return_value.__exit__ = MagicMock(return_value=False)

    pg_result = MagicMock()
    pg_result.mappings.return_value.all.return_value = [
        {"name": "invoices", "rows": 12},
        {"name": "organizations", "rows": 6},
    ]
    mock_conn.execute.side_effect = [None, pg_result]

    mock_engine = MagicMock()
    mock_engine.connect.return_value.__enter__ = MagicMock(return_value=mock_conn)
    mock_engine.connect.return_value.__exit__ = MagicMock(return_value=False)

    mock_inspector = MagicMock()
    mock_inspector.get_table_names.return_value = ["invoices", "organizations"]

    with (
        patch("routers.databases.DatabaseConnectionFactory.get_connection_url", return_value="postgresql://u:p@ep-test.neon.tech/cloudpulse_billing"),
        patch("routers.databases.get_engine", return_value=mock_engine),
        patch("routers.databases.inspect", return_value=mock_inspector),
        patch("services.sql_engine.execute_safe_sql", side_effect=AssertionError("Should not use execute_safe_sql for pg_class")),
    ):
        stats = get_database_stats(db_id=db_conn.id, current_user=admin, db=in_memory_db)

    assert stats["table_count"] == 2
    assert stats["tables"] == [
        {"name": "invoices", "rows": 12},
        {"name": "organizations", "rows": 6},
    ]
