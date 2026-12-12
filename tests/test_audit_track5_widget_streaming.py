"""Track 5 Audit Remediation Tests: ROUTER-02, WIDGET-01, WIDGET-02, WIDGET-03."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

import models
from database import get_db


def _make_fake_redis():
    store: dict[str, str] = {}

    class FakeRedis:
        def get(self, key: str):
            return store.get(key)

        def setex(self, key: str, _ttl: int, value: str):
            store[key] = value

        def incr(self, key: str):
            val = int(store.get(key, 0)) + 1
            store[key] = str(val)
            return val

    return FakeRedis(), store


def _create_widget_tenant(db, *, name: str, allow_sql: bool = False, allowed_db_ids=None):
    tenant = models.Tenant(name=name)
    db.add(tenant)
    db.commit()
    db.refresh(tenant)

    wk = models.WidgetKey(
        tenant_id=tenant.id,
        public_key=f"pk_live_track5_{tenant.id}_{'sql' if allow_sql else 'rag'}",
        allowed_origins=["https://example.com"],
        enabled=True,
        allow_sql=allow_sql,
        allowed_database_ids=allowed_db_ids or [],
        monthly_message_cap=100,
    )
    db.add(wk)
    db.commit()
    db.refresh(wk)
    return tenant, wk


def test_widget_rag_with_word_table_not_hijacked_to_sql(isolated_app, isolated_db, monkeypatch):
    """'What does the freight rate table say?' must NOT be hijacked to SQL via substring 'table'."""
    import routers.widget as widget_router
    import routers.chat as chat_router
    import services.query_router as qr_mod
    from services.guardrail_service import GuardrailDecision

    tenant, wk = _create_widget_tenant(isolated_db, name="Track5TableRAG", allow_sql=False)

    monkeypatch.setattr(
        "services.guardrail_service.evaluate_input_guardrails",
        lambda **kwargs: GuardrailDecision(allowed=True),
    )
    monkeypatch.setattr(widget_router, "call_gemini_api", lambda *a, **kw: "The freight rate table lists $15 flat shipping.")
    monkeypatch.setattr(
        chat_router,
        "retrieve_rag_chunks",
        lambda *a, **kw: [
            {
                "content": "Freight rate table: standard flat shipping is $15.",
                "metadata": {"source": "shipping.md", "document_id": 1, "chunk_index": 0},
                "score": 0.92,
            }
        ],
    )
    monkeypatch.setattr(
        chat_router,
        "build_grounded_rag_context",
        lambda hits, db: (
            "<document_evidence>Freight rate table: standard flat shipping is $15.</document_evidence>",
            [SimpleNamespace(document_name="shipping.md", chunk_index=0, snippet="Freight rate table", score=0.92, model_dump=lambda: {"document_name": "shipping.md", "chunk_index": 0, "snippet": "Freight rate table", "score": 0.92})],
        ),
    )

    sess = isolated_app.post(
        "/api/widget/session",
        json={"public_key": wk.public_key},
        headers={"Origin": "https://example.com"},
    )
    assert sess.status_code == 200
    token = sess.json()["session_token"]

    resp = isolated_app.post(
        "/api/widget/chat",
        json={
            "session_token": token,
            "query": "What does the freight rate table say?",
            "stream": False,
        },
        headers={"Origin": "https://example.com"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["query_type"] == "rag"
    assert "disabled for this widget" not in body["answer"].lower()


def test_widget_faq_cache_restricted_to_turn_1_and_stores_citations(isolated_app, isolated_db, monkeypatch):
    """Turn 2+ must not read or write FAQ cache; cached entry preserves sources and grounding."""
    from services.llm_cache_service import LLMCacheService
    import services.llm_cache_service as cache_mod
    import routers.widget as widget_router
    import routers.chat as chat_router
    from services.guardrail_service import GuardrailDecision

    fake_redis, _store = _make_fake_redis()
    cache = LLMCacheService(redis_client=fake_redis)

    # 1. Unit check: set_widget_faq / get_widget_faq preserve sources and grounding
    cache.set_widget_faq(
        1,
        10,
        "What is the return policy?",
        {
            "answer": "Returns are accepted within 30 days.",
            "sources": [{"document_name": "returns.md", "chunk_index": 0, "snippet": "30 days", "score": 0.95}],
            "grounding": {"status": "verified", "confidence": 0.95},
        },
    )
    hit = cache.get_widget_faq(1, 10, "What is the return policy?")
    assert hit is not None
    assert hit["answer"] == "Returns are accepted within 30 days."
    assert len(hit["sources"]) == 1
    assert hit["sources"][0]["document_name"] == "returns.md"
    assert hit["grounding"] == {"status": "verified", "confidence": 0.95}

    # Backward compatibility with older dict payload containing only "answer"
    cache.set_widget_faq(1, 10, "Legacy FAQ?", {"answer": "Legacy answer."})
    legacy_hit = cache.get_widget_faq(1, 10, "Legacy FAQ?")
    assert legacy_hit is not None
    assert legacy_hit["answer"] == "Legacy answer."
    assert (legacy_hit.get("sources") or []) == []
    assert legacy_hit.get("grounding") is None

    # 2. Integration check: Turn 1 writes/reads cache with citations, Turn 2+ skips cache read & write
    tenant, wk = _create_widget_tenant(isolated_db, name="Track5FAQCache", allow_sql=False)

    monkeypatch.setattr(cache_mod, "llm_cache", cache)
    get_calls: list[str] = []
    set_calls: list[tuple[str, dict]] = []
    orig_get = cache.get_widget_faq
    orig_set = cache.set_widget_faq

    def spy_get(t_id, w_id, q):
        get_calls.append(q)
        return orig_get(t_id, w_id, q)

    def spy_set(t_id, w_id, q, payload, ttl=None):
        set_calls.append((q, payload))
        return orig_set(t_id, w_id, q, payload, ttl=ttl)

    monkeypatch.setattr(cache, "get_widget_faq", spy_get)
    monkeypatch.setattr(cache, "set_widget_faq", spy_set)
    monkeypatch.setattr(
        "services.guardrail_service.evaluate_input_guardrails",
        lambda **kwargs: GuardrailDecision(allowed=True),
    )
    monkeypatch.setattr(widget_router, "call_gemini_api", lambda *a, **kw: "Our return window is 30 days.")
    monkeypatch.setattr(
        chat_router,
        "retrieve_rag_chunks",
        lambda *a, **kw: [
            {
                "content": "Our return window is 30 days from purchase.",
                "metadata": {"source": "returns.md", "document_id": 2, "chunk_index": 0},
                "score": 0.94,
            }
        ],
    )
    monkeypatch.setattr(
        "services.citation_service.citation_service.verify_grounding",
        lambda **kw: {
            "grounding_status": "verified",
            "grounding_confidence": 0.95,
            "citations": [
                models.schemas.SourceCitation(document_name="returns.md", chunk_index=0, snippet="30 days", score=0.94)
                if hasattr(models, "schemas")
                else __import__("schemas").SourceCitation(
                    document_name="returns.md", chunk_index=0, snippet="30 days", score=0.94
                )
            ],
            "claims": [],
        },
    )
    monkeypatch.setattr(
        "services.guardrail_service.enforce_output_policy",
        lambda answer, *a, **kw: {"blocked": False, "answer": answer},
    )

    sess = isolated_app.post(
        "/api/widget/session",
        json={"public_key": wk.public_key},
        headers={"Origin": "https://example.com"},
    )
    assert sess.status_code == 200
    token = sess.json()["session_token"]
    conv_id = sess.json()["conversation_id"]

    # Turn 1: reads (miss) and writes cache WITH sources and grounding
    r1 = isolated_app.post(
        "/api/widget/chat",
        json={"session_token": token, "conversation_id": conv_id, "query": "What is the return policy?", "stream": False},
        headers={"Origin": "https://example.com"},
    )
    assert r1.status_code == 200
    assert len(get_calls) == 1
    assert len(set_calls) == 1
    assert len(set_calls[0][1].get("sources") or []) >= 1
    assert isinstance(set_calls[0][1].get("grounding"), dict)

    # Turn 2 in same conversation: MUST NOT read or write widget FAQ cache
    r2 = isolated_app.post(
        "/api/widget/chat",
        json={"session_token": token, "conversation_id": conv_id, "query": "What is the return policy?", "stream": False},
        headers={"Origin": "https://example.com"},
    )
    assert r2.status_code == 200
    assert len(get_calls) == 1  # No Turn 2 read
    assert len(set_calls) == 1  # No Turn 2 write


def test_shopify_polite_turn2_verifier_and_orderless_turn1_and_stock_not_found(isolated_db, tmp_path, monkeypatch):
    """Polite Turn 2 extracts 4-digit verifier, orderless Turn 1 persists pending state, missing SKU returns explicit not-found."""
    from services import connection_factory as cf
    from services.connectors.lookup_guard import LookupGuard
    from services.connectors.shopify_connector import ShopifyConnector, load_northstar_fixture
    from services.connectors.warehouse import ConnectorWarehouseManager
    from services.connectors.widget_tools import (
        STOCK_INTENT_RE,
        _extract_verifier,
        maybe_handle_widget_connector_tool,
    )
    from services.storage import LocalStorageAdapter

    sqlite_root = tmp_path / "sqlite_dbs"
    sqlite_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cf, "DEFAULT_SQLITE_ROOT", sqlite_root)
    monkeypatch.setenv("SHOPIFY_FIXTURE_MODE", "true")

    # 1. Polite Turn 2 verifier extraction
    assert _extract_verifier("Sure, it is 4821, thanks!", exclude_order_number="1001", pending_turn=True) == "4821"
    # Year topic switch must remain rejected
    assert _extract_verifier("What is your 2025 return policy?", exclude_order_number="1001", pending_turn=True) is None

    # 2. STOCK_INTENT_RE matches stock queries
    assert STOCK_INTENT_RE.search("Is the Titanium Ice Axe available in stock?") is not None

    # 3. Order-number-less Turn 1 persists pending_order_lookup marker & unknown SKU returns explicit not-found
    tenant, wk = _create_widget_tenant(isolated_db, name="Track5Shopify", allow_sql=False)
    wk.allow_connector_tools = True
    inst = models.ConnectorInstallation(
        tenant_id=tenant.id,
        provider="shopify",
        external_account_id="track5.myshopify.com",
        status="active",
    )
    isolated_db.add(inst)
    conv = models.Conversation(tenant_id=tenant.id, title="Widget", platform="widget", context_state={})
    isolated_db.add(conv)
    isolated_db.commit()
    isolated_db.refresh(inst)
    isolated_db.refresh(conv)

    # Seed fixture warehouse
    mgr = ConnectorWarehouseManager()
    wh = mgr.ensure_local_warehouse(tenant_id=tenant.id, installation_id=inst.id)
    mgr.upsert_bundle(wh, load_northstar_fixture())

    # Orderless Turn 1
    out1 = maybe_handle_widget_connector_tool(
        isolated_db,
        tenant_id=tenant.id,
        widget_key=wk,
        conv=conv,
        user_query="Where is my order?",
        client_ip="127.0.0.1",
        session_id="sess_t5",
        guard=LookupGuard(max_attempts=3, lockout_seconds=900),
    )
    assert out1 is not None and out1.handled is True
    assert "pending_order_lookup" in (conv.context_state or {})

    # Clear pending state before testing stock not-found
    conv.context_state = {}
    isolated_db.commit()

    out_stock = maybe_handle_widget_connector_tool(
        isolated_db,
        tenant_id=tenant.id,
        widget_key=wk,
        conv=conv,
        user_query="Is the Titanium Ice Axe available in stock?",
        client_ip="127.0.0.1",
        session_id="sess_t5",
        guard=LookupGuard(max_attempts=3, lockout_seconds=900),
    )
    assert out_stock is not None
    assert out_stock.handled is True
    assert out_stock.ok is False
    assert "couldn't find" in out_stock.answer.lower() or "not found" in out_stock.answer.lower()


def test_stream_on_abort_accepts_reason_and_static_fallback_preserved():
    """on_abort('cancelled') must not raise TypeError, and SQL error static_fallback is preserved on stream."""
    from services.chat_stream import stream_chat_response

    abort_reasons: list[str] = []

    class _DisconnectedRequest:
        async def is_disconnected(self):
            return True

    class _FakeGateway:
        async def generate_stream(self, **kwargs):
            yield "hello"

    async def _run_abort():
        events = []
        async for ev in stream_chat_response(
            request=_DisconnectedRequest(),
            conversation_id=1,
            user_query="hi",
            prompt="hello",
            tenant_id=1,
            gateway=_FakeGateway(),
            on_abort=lambda reason="cancelled": abort_reasons.append(reason),
        ):
            events.append(ev)
        return events

    asyncio.run(_run_abort())
    assert abort_reasons == ["cancelled"]

    # Also verify widget.py connector_tool streaming on_abort lambda accepts a reason argument
    import inspect
    from pathlib import Path

    widget_src = Path("backend/routers/widget.py").read_text(encoding="utf-8")
    assert 'on_abort=lambda:' not in widget_src

    # Verify SQL error static_fallback guidance is preserved in stream_chat_response
    class _ConnectedRequest:
        async def is_disconnected(self):
            return False

    guidance = "Could not run SQL because column 'foo' does not exist. Try 'bar' instead."

    async def _run_sql_error():
        events = []
        async for ev in stream_chat_response(
            request=_ConnectedRequest(),
            conversation_id=2,
            user_query="show foo",
            prompt="",
            tenant_id=1,
            gateway=_FakeGateway(),
            sql_data={"status": "failed", "query": "show foo"},
            query_type="sql",
            static_fallback=guidance,
        ):
            if ev.startswith("data: "):
                events.append(json.loads(ev[6:].strip()))
        return events

    sql_events = asyncio.run(_run_sql_error())
    combined_chunks = "".join(e.get("chunk", "") for e in sql_events)
    final_ev = sql_events[-1]
    assert final_ev["done"] is True
    assert guidance in combined_chunks or guidance in str(final_ev.get("error", "")) or guidance in str(final_ev.get("replaced_answer", ""))
