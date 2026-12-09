import asyncio
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def test_sql_agent_skips_attempt1_dry_run_on_clean_ast_select():
    from services.sql_agent import SQLAgent

    agent = SQLAgent(max_attempts=2)
    db_conn = SimpleNamespace(id=1, tenant_id=1, db_type="postgresql", name="demo")

    with patch.object(agent, "validate_ast_identifiers", return_value=(True, None)), \
         patch.object(agent, "execute_dry_run_rollback", return_value=(True, None)) as mock_dry, \
         patch("services.sql_agent.get_db_schema_context", return_value="Table: orders (id, total)"), \
         patch("services.sql_agent.llm_gateway.generate_sync", return_value="```sql\nSELECT id, total FROM orders\n```\nExplanation: Lists orders."):
        res = agent.run(db_conn, "Show orders", deadline_ts=time.monotonic() + 10.0)
        assert res["status"] == "success"
        assert "SELECT id, total FROM orders" in res["sql"]
        mock_dry.assert_not_called()


def test_sql_agent_and_hybrid_propagate_deadline_ts_and_abort_when_expired():
    from services.sql_agent import SQLAgent
    from services.hybrid_agent_service import HybridAgentOrchestrator

    agent = SQLAgent(max_attempts=3)
    db_conn = SimpleNamespace(id=1, tenant_id=1, db_type="postgresql", name="demo")
    seen_deadlines = []

    def fake_gen(*args, **kwargs):
        seen_deadlines.append(kwargs.get("deadline"))
        return "```sql\nSELECT bad_col FROM orders\n```\nExplanation: bad"

    # Expired deadline (< 1.5s remaining) aborts after attempt 1 without burning 3 retries
    expired_deadline = time.monotonic() + 0.5
    with patch.object(agent, "validate_ast_identifiers", return_value=(False, "unknown column bad_col")), \
         patch("services.sql_agent.get_db_schema_context", return_value="Table: orders (id, total)"), \
         patch("services.sql_agent.llm_gateway.generate_sync", side_effect=fake_gen):
        res = agent.run(db_conn, "Show bad col", deadline_ts=expired_deadline)
        assert res["status"] == "failed"
        assert res["attempts"] == 1
        assert seen_deadlines[0] == pytest.approx(expired_deadline, abs=0.01)

    # HybridAgentOrchestrator propagates deadline_ts to _exec_query_structured_source
    orch = HybridAgentOrchestrator(max_steps=2, deadline_seconds=18.0)
    assert "deadline_ts" in orch.run.__code__.co_varnames


def test_stream_chat_response_emits_query_type_and_forwards_purpose():
    from services.chat_stream import stream_chat_response

    recorded_purposes = []

    class FakeGateway:
        async def generate_stream(self, **kwargs):
            recorded_purposes.append(kwargs.get("purpose"))
            yield "42 "
            yield "orders."

    class FakeRequest:
        async def is_disconnected(self):
            return False

    async def _collect():
        events = []
        async for ev in stream_chat_response(
            request=FakeRequest(),
            conversation_id=7,
            user_query="How many orders?",
            prompt="Prompt",
            tenant_id=1,
            gateway=FakeGateway(),
            query_type="sql",
            purpose="widget_chat",
        ):
            if ev.startswith("data: "):
                events.append(json.loads(ev[6:]))
        return events

    events = asyncio.run(_collect())
    assert recorded_purposes == ["widget_chat"]
    done_ev = [e for e in events if e.get("done") is True][-1]
    assert done_ev["query_type"] == "sql"
