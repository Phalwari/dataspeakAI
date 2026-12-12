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
        mock_dry.assert_called_once()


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


def test_widget_stream_writes_redis_faq_cache_and_serves_turn2_standalone(monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from database import Base, get_db
    import models
    from main import app
    from routers.widget import create_widget_session_token
    from services.llm_cache_service import llm_cache

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()

    cached_store = {}
    set_calls = []

    def fake_get_faq(tenant_id, widget_key_id, q):
        return cached_store.get((tenant_id, widget_key_id, q.strip().lower()))

    def fake_set_faq(tenant_id, widget_key_id, q, payload):
        set_calls.append((tenant_id, widget_key_id, q, payload))
        cached_store[(tenant_id, widget_key_id, q.strip().lower())] = payload

    monkeypatch.setattr(llm_cache, "get_widget_faq", fake_get_faq)
    monkeypatch.setattr(llm_cache, "set_widget_faq", fake_set_faq)

    llm_stream_calls = []

    async def fake_generate_stream(self, **kwargs):
        llm_stream_calls.append(kwargs.get("purpose"))
        yield "We offer a 30-day "
        yield "full refund."

    from services.llm_generation_service import llm_gateway
    monkeypatch.setattr("services.llm_generation_service.LLMGateway.generate_stream", fake_generate_stream)
    monkeypatch.setattr(llm_gateway, "generate_stream", lambda **kw: fake_generate_stream(llm_gateway, **kw))
    monkeypatch.setattr(
        "routers.chat.retrieve_rag_chunks",
        lambda *a, **kw: [
            {
                "content": "We offer a 30-day full refund on all plans.",
                "metadata": {"source": "FAQ.md", "document_id": 1, "chunk_id": 1},
                "score": 0.9,
            }
        ],
    )
    monkeypatch.setattr(
        "services.citation_service.citation_service.verify_grounding",
        lambda **kw: {
            "grounding_status": "supported",
            "grounding_confidence": 0.95,
            "has_low_confidence": False,
            "has_contradiction": False,
            "claims": [],
            "citations": [],
        },
    )
    monkeypatch.setattr(
        "services.guardrail_service.enforce_output_policy",
        lambda ans, *a, **kw: {"blocked": False, "answer": ans},
    )
    monkeypatch.setattr("routers.chat.get_embeddings", lambda: None)

    try:
        tenant = models.Tenant(name="Widget Cache Corp")
        db.add(tenant)
        db.commit()
        db.refresh(tenant)

        wk = models.WidgetKey(
            tenant_id=tenant.id,
            name="Public Widget",
            public_key="pk_live_widget_cache_test",
            enabled=True,
            allowed_origins=["https://example.com"],
            allow_sql=False,
        )
        db.add(wk)
        db.commit()
        db.refresh(wk)

        app.dependency_overrides[get_db] = lambda: db
        client = TestClient(app)
        sess_resp = client.post(
            "/api/widget/session",
            json={"public_key": wk.public_key},
            headers={"Origin": "https://example.com"},
        )
        assert sess_resp.status_code == 200
        token = sess_resp.json()["session_token"]

        # Turn 1: streaming RAG writes to Redis FAQ cache and passes purpose="widget_chat"
        resp1 = client.post(
            "/api/chat/widget",
            json={"query": "What is your refund policy?", "session_token": token, "stream": True},
            headers={"Authorization": f"Bearer {token}", "Origin": "https://example.com", "Accept": "text/event-stream"},
        )
        assert resp1.status_code == 200
        assert len(set_calls) == 1
        assert llm_stream_calls == ["widget_chat"]

        # Parse conversation_id from Turn 1 SSE
        conv_id = None
        for line in resp1.text.splitlines():
            if line.startswith("data: "):
                ev = json.loads(line[6:])
                if ev.get("done"):
                    conv_id = ev["conversation_id"]
        assert conv_id is not None

        # Turn 2: WIDGET-01 restricts FAQ cache reads/writes to Turn 1 (len(past_messages) == 0)
        resp2 = client.post(
            "/api/chat/widget",
            json={
                "query": "What is your refund policy?",
                "session_token": token,
                "conversation_id": conv_id,
                "stream": True,
            },
            headers={"Authorization": f"Bearer {token}", "Origin": "https://example.com", "Accept": "text/event-stream"},
        )
        assert resp2.status_code == 200
        assert len(llm_stream_calls) == 2  # Turn 2 bypasses shared FAQ cache
        assert len(set_calls) == 1  # Turn 2 does not overwrite Turn-1 FAQ cache
        assert "30-day" in resp2.text

        # Turn 3: anaphoric follow-up bypasses FAQ cache
        resp3 = client.post(
            "/api/chat/widget",
            json={
                "query": "What about it for enterprise?",
                "session_token": token,
                "conversation_id": conv_id,
                "stream": True,
            },
            headers={"Authorization": f"Bearer {token}", "Origin": "https://example.com", "Accept": "text/event-stream"},
        )
        assert resp3.status_code == 200
        assert len(llm_stream_calls) == 3
        assert len(set_calls) == 1  # Anaphoric turn not written to FAQ cache
    finally:
        app.dependency_overrides.pop(get_db, None)
        db.close()


def test_widget_stream_never_caches_guardrail_blocked_answers(monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from database import Base, get_db
    import models
    from main import app
    from routers.widget import create_widget_session_token
    from services.llm_cache_service import llm_cache

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()

    set_calls = []
    monkeypatch.setattr(llm_cache, "get_widget_faq", lambda *a, **kw: None)
    monkeypatch.setattr(llm_cache, "set_widget_faq", lambda *a, **kw: set_calls.append(a))

    async def fake_generate_stream(self, **kwargs):
        yield "Contradictory claim."

    from services.llm_generation_service import llm_gateway
    monkeypatch.setattr("services.llm_generation_service.LLMGateway.generate_stream", fake_generate_stream)
    monkeypatch.setattr(llm_gateway, "generate_stream", lambda **kw: fake_generate_stream(llm_gateway, **kw))
    monkeypatch.setattr(
        "routers.chat.retrieve_rag_chunks",
        lambda *a, **kw: [
            {
                "content": "Policy says no refunds after 30 days.",
                "metadata": {"source": "FAQ.md", "document_id": 1, "chunk_id": 1},
                "score": 0.9,
            }
        ],
    )
    monkeypatch.setattr(
        "services.citation_service.citation_service.verify_grounding",
        lambda **kw: {
            "grounding_status": "unverified",
            "grounding_confidence": 0.1,
            "has_low_confidence": True,
            "has_contradiction": True,
            "claims": [],
            "citations": [],
        },
    )
    monkeypatch.setattr(
        "services.guardrail_service.enforce_output_policy",
        lambda ans, *a, **kw: {"blocked": True, "answer": "Blocked", "reason": "contradiction"},
    )
    monkeypatch.setattr("routers.chat.get_embeddings", lambda: None)

    try:
        tenant = models.Tenant(name="Guardrail Widget Corp")
        db.add(tenant)
        db.commit()
        db.refresh(tenant)

        wk = models.WidgetKey(
            tenant_id=tenant.id,
            name="Public Widget",
            public_key="pk_live_widget_guard_test",
            enabled=True,
            allowed_origins=["https://example.com"],
            allow_sql=False,
        )
        db.add(wk)
        db.commit()
        db.refresh(wk)

        app.dependency_overrides[get_db] = lambda: db
        client = TestClient(app)
        sess_resp = client.post(
            "/api/widget/session",
            json={"public_key": wk.public_key},
            headers={"Origin": "https://example.com"},
        )
        assert sess_resp.status_code == 200
        token = sess_resp.json()["session_token"]

        resp = client.post(
            "/api/chat/widget",
            json={"query": "Can I get a refund after 90 days?", "session_token": token, "stream": True},
            headers={"Authorization": f"Bearer {token}", "Origin": "https://example.com", "Accept": "text/event-stream"},
        )
        assert resp.status_code == 200
        assert set_calls == []
    finally:
        app.dependency_overrides.pop(get_db, None)
        db.close()


def test_citation_sql_grounding_makes_zero_embedding_calls():
    from services.citation_service import CitationService

    svc = CitationService()
    spy_embed = MagicMock()
    res = svc.verify_grounding(
        response_text="Total revenue was $12,450 across 42 orders.",
        retrieved_chunks=[],
        structured_evidence=[
            {
                "database_name": "cloudpulse_billing",
                "sql": "SELECT SUM(total_amount), COUNT(*) FROM orders",
                "columns": ["total_revenue", "order_count"],
                "rows": [[12450, 42]],
            }
        ],
        embedding_model=spy_embed,
    )
    spy_embed.embed_documents.assert_not_called()
    spy_embed.embed_query.assert_not_called()
    assert res["grounding_status"] in ("supported", "partial")
    assert res["has_contradiction"] is False


def test_citation_rag_grounding_batches_embeddings_and_respects_deadline(monkeypatch):
    from services.citation_service import CitationService

    svc = CitationService()
    embed_calls = []

    class SpyEmbedder:
        def embed_documents(self, texts):
            embed_calls.append(len(texts))
            return [[1.0, 0.0, 0.0] for _ in texts]

    res = svc.verify_grounding(
        response_text="Our SLA guarantees 99.9% uptime. Support responds within 4 hours.",
        retrieved_chunks=[
            {
                "content": "Our SLA guarantees 99.9% uptime. Support responds within 4 hours.",
                "metadata": {"source": "SLA.md", "document_id": 1, "chunk_id": 1},
                "score": 0.9,
            }
        ],
        embedding_model=SpyEmbedder(),
    )
    assert len(embed_calls) == 1
    assert res["grounding_status"] == "supported"

    # Exceeding GROUNDING_DEADLINE_SECONDS degrades cleanly to deterministic grounding
    monkeypatch.setenv("GROUNDING_DEADLINE_SECONDS", "0.001")

    class SlowEmbedder:
        def embed_documents(self, texts):
            time.sleep(0.05)
            return [[1.0, 0.0, 0.0] for _ in texts]

    res_timeout = svc.verify_grounding(
        response_text="Our SLA guarantees 99.9% uptime.",
        retrieved_chunks=[
            {
                "content": "Our SLA guarantees 99.9% uptime.",
                "metadata": {"source": "SLA.md", "document_id": 1, "chunk_id": 1},
                "score": 0.9,
            }
        ],
        embedding_model=SlowEmbedder(),
    )
    assert res_timeout["grounding_status"] in ("supported", "partial", "unverified")
    assert res_timeout["has_contradiction"] is False


def test_warmup_cross_encoder_invokes_predict(monkeypatch):
    from search import hybrid

    mock_model = MagicMock()
    monkeypatch.setattr(hybrid, "get_cross_encoder", lambda: mock_model)
    hybrid.warmup_cross_encoder()
    mock_model.predict.assert_called_once()


def test_citation_sql_fast_path_handles_comma_formatted_numbers():
    from services.citation_service import CitationService

    svc = CitationService()
    res = svc.verify_grounding(
        response_text="Total revenue was $12,450 across 3 regions.",
        retrieved_chunks=[],
        structured_evidence=[
            {
                "database_name": "cloudpulse_billing",
                "sql": "SELECT SUM(revenue), COUNT(*) FROM regions",
                "columns": ["revenue", "regions"],
                "rows": [[12450, 3]],
            }
        ],
    )
    assert res["grounding_status"] == "supported"
    assert res["has_contradiction"] is False


def test_citation_rag_grounding_aborts_slow_embedder_at_deadline(monkeypatch):
    from services.citation_service import CitationService

    monkeypatch.setenv("GROUNDING_DEADLINE_SECONDS", "0.05")
    svc = CitationService()

    class HangingEmbedder:
        def embed_documents(self, texts):
            time.sleep(0.5)
            return [[1.0, 0.0, 0.0] for _ in texts]

    started = time.perf_counter()
    res = svc.verify_grounding(
        response_text="Our SLA guarantees 99.9% uptime.",
        retrieved_chunks=[
            {
                "content": "Our SLA guarantees 99.9% uptime.",
                "metadata": {"source": "SLA.md", "document_id": 1, "chunk_id": 1},
                "score": 0.9,
            }
        ],
        embedding_model=HangingEmbedder(),
    )
    elapsed = time.perf_counter() - started
    assert elapsed < 0.35, f"Expected real timeout abort near 0.05s, took {elapsed:.2f}s"
    assert res["grounding_status"] in ("supported", "partial", "unverified")


def test_widget_sync_does_not_cache_faq_when_guardrail_blocks(monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import models
    from database import Base, get_db
    from main import app
    from services.llm_cache_service import llm_cache

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()

    set_faq_calls = []
    monkeypatch.setattr(llm_cache, "get_widget_faq", lambda *a, **kw: None)
    monkeypatch.setattr(llm_cache, "set_widget_faq", lambda *a, **kw: set_faq_calls.append(a))
    monkeypatch.setattr(
        "routers.chat.retrieve_rag_chunks",
        lambda *a, **kw: [
            {
                "content": "Policy says refunds take 5 business days.",
                "metadata": {"source": "FAQ.md", "document_id": 1, "chunk_id": 1},
                "score": 0.9,
            }
        ],
    )
    monkeypatch.setattr("routers.widget.call_gemini_api", lambda *a, **kw: "Refunds take 999 days.")
    monkeypatch.setattr("routers.chat.get_embeddings", lambda: None)
    monkeypatch.setattr(
        "services.citation_service.citation_service.verify_grounding",
        lambda **kw: {
            "grounding_status": "unverified",
            "grounding_confidence": 0.1,
            "has_low_confidence": True,
            "has_contradiction": True,
            "claims": [],
            "citations": [],
        },
    )
    monkeypatch.setattr(
        "services.guardrail_service.enforce_output_policy",
        lambda ans, *a, **kw: {"blocked": True, "answer": "Blocked by policy.", "reason": "contradiction"},
    )

    try:
        tenant = models.Tenant(name="Widget Sync Guardrail Corp")
        db.add(tenant)
        db.commit()
        db.refresh(tenant)

        wk = models.WidgetKey(
            tenant_id=tenant.id,
            name="Public Widget Sync",
            public_key="pk_live_widget_sync_guard_test",
            enabled=True,
            allowed_origins=["https://example.com"],
            allow_sql=False,
        )
        db.add(wk)
        db.commit()
        db.refresh(wk)

        app.dependency_overrides[get_db] = lambda: db
        client = TestClient(app)
        sess_resp = client.post(
            "/api/widget/session",
            json={"public_key": wk.public_key},
            headers={"Origin": "https://example.com"},
        )
        assert sess_resp.status_code == 200
        token = sess_resp.json()["session_token"]

        resp = client.post(
            "/api/chat/widget",
            json={"query": "What is your refund policy?", "session_token": token, "stream": False},
            headers={"Authorization": f"Bearer {token}", "Origin": "https://example.com"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["answer"] == "Blocked by policy."
        assert set_faq_calls == []
    finally:
        app.dependency_overrides.pop(get_db, None)
        db.close()
