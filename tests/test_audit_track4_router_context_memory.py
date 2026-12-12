"""Tests for Core Engines Audit Remediation — Track 4:
Query Router, Multi-Turn Context & Memory (ROUTER-01/03/04/05, CTX-01/02).
"""

import asyncio
import os
import sys
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import models
from database import Base
from services.conversation_context_service import (
    commit_conversation_context,
    resolve_followup_context,
)
from services.conversation_memory import ConversationMemoryManager
from services.query_router import classify_query_route


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSession()

    tenant = models.Tenant(id=1, name="Acme Logistics")
    user = models.User(
        id=1,
        tenant_id=1,
        email="analyst@acme.test",
        hashed_password="hashed",
        role="Admin",
    )
    db_conn = models.DatabaseConnection(
        id=10,
        tenant_id=1,
        name="Logistics Ops DB",
        db_type="sqlite",
        database="logistics.db",
    )
    schema = models.DatabaseSchema(id=100, connection_id=10, schema_name="public")
    tbl = models.TableMetadata(id=1000, schema_id=100, table_name="shipments")
    col1 = models.ColumnMetadata(id=10001, table_id=1000, column_name="region", data_type="TEXT")
    col2 = models.ColumnMetadata(id=10002, table_id=1000, column_name="status", data_type="TEXT")
    doc = models.Document(
        id=20,
        tenant_id=1,
        name="Claim_Denial_Appeal_Playbook.pdf",
        file_type="pdf",
        status="Completed",
        is_deleted=False,
    )
    session.add_all([tenant, user, db_conn, schema, tbl, col1, col2, doc])
    session.commit()
    try:
        yield session, user, db_conn
    finally:
        session.close()


def test_auto_mode_pivots_out_of_sticky_rag_to_sql(db_session):
    """ROUTER-01: sticky structured_context source_mode='rag' must not lock auto mode onto RAG for SQL queries."""
    db, user, db_conn = db_session
    decision = classify_query_route(
        query="How many APAC shipments were delayed in Q3 2026?",
        tenant_id=1,
        db=db,
        source_preference="auto",
        structured_context={"source_mode": "rag"},
        current_user=user,
        allow_llm_fallback=False,
    )
    assert decision.route_type != "rag"
    assert decision.route_type in ("sql", "hybrid")
    assert decision.database_id == db_conn.id


def test_doc_keywords_override_prior_database_id_anaphora(db_session):
    """ROUTER-03: explicit doc keywords like 'playbook'/'rules' must override prior_database_id anaphora."""
    db, user, db_conn = db_session
    decision = classify_query_route(
        query="What about our Claim Denial Appeal Playbook rules for CO-197?",
        tenant_id=1,
        db=db,
        source_preference="auto",
        prior_database_id=db_conn.id,
        current_user=user,
        allow_llm_fallback=False,
    )
    assert decision.route_type in ("rag", "hybrid")


def test_allow_llm_fallback_recognizes_azure_openai_and_compound_glossary_does_not_abort(db_session, monkeypatch):
    """ROUTER-04 & ROUTER-05: Azure OpenAI env enables LLM fallback; compound glossary queries do not abort."""
    db, user, db_conn = db_session

    # Clear other provider env vars so only Azure OpenAI is present
    for key in (
        "GEMINI_API_KEY", "GEMINI_API_KEYS", "GROQ_API_KEY", "GROQ_API_KEYS",
        "CLOUDFLARE_AI_API_TOKEN", "CF_API_TOKEN", "OPENROUTER_API_KEY",
        "SAMBANOVA_API_KEY", "MISTRAL_API_KEY", "OPENAI_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)

    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "azure-test-key")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com/")

    called = {"count": 0, "user": None}

    def fake_generate_sync(prompt, tenant_id=None, purpose=None, user=None, **kwargs):
        called["count"] += 1
        called["user"] = user
        return "HYBRID"

    with patch("services.llm_generation_service.llm_gateway.generate_sync", side_effect=fake_generate_sync), \
         patch("services.llm_cache_service.llm_cache.get_route_decision", return_value=None), \
         patch("services.llm_cache_service.llm_cache.set_route_decision"):
        decision = classify_query_route(
            query="Compare the regional variance against quarterly notes",
            tenant_id=1,
            db=db,
            source_preference="auto",
            current_user=user,
            allow_llm_fallback=True,
        )

    assert called["count"] == 1
    assert called["user"] is user
    assert decision.route_type == "hybrid"

    # ROUTER-05: Compound/hybrid query matching 2+ approved glossary terms must not force clarification abort
    g1 = models.GlossaryTerm(
        tenant_id=1,
        connection_id=db_conn.id,
        term="Late Rate",
        definition="Percentage of delayed shipments",
        status="approved",
    )
    g2 = models.GlossaryTerm(
        tenant_id=1,
        connection_id=db_conn.id,
        term="SLA Target",
        definition="Target on-time delivery percentage",
        status="approved",
    )
    db.add_all([g1, g2])
    db.commit()

    res = resolve_followup_context(
        query="Compare Late Rate vs SLA Target for Q3 2026 according to the SLA policy",
        prior_context={"database_id": db_conn.id, "database_name": db_conn.name, "source_mode": "sql"},
        db=db,
        tenant_id=1,
        current_user=user,
        use_llm_fallback=False,
    )
    assert res.needs_clarification is False


def test_memory_keeps_tables_beyond_600_chars_and_closes_mid_window_gap(db_session):
    """CTX-02: preserve message text beyond 600 chars (cap >= 2000) and keep all messages before summarization."""
    db, _, _ = db_session
    conv = models.Conversation(tenant_id=1, title="Long Conv", platform="web")
    db.add(conv)
    db.commit()
    db.refresh(conv)

    marker = "TABLE_INVENTORY_LEDGER_MARKER"
    long_content = ("A" * 1450) + " " + marker
    assert len(long_content) >= 1479

    msgs = []
    for i in range(1, 14):  # 13 messages (inside the old 11..15 silent-drop gap)
        content = f"Turn {i}: early important constraint"
        if i == 1:
            content = f"Turn 1: {long_content}"
        m = models.Message(
            conversation_id=conv.id,
            sender_role="user" if i % 2 != 0 else "assistant",
            content=content,
            query_type="user" if i % 2 != 0 else "rag",
        )
        db.add(m)
        msgs.append(m)
    db.commit()

    ctx = ConversationMemoryManager.build_context(conv, msgs)
    assert marker in ctx, "Message content beyond 600 chars was truncated"
    assert "Turn 1:" in ctx, "Message 1 was silently dropped in 11..15 message gap"
    assert "Turn 2:" in ctx, "Message 2 was silently dropped in 11..15 message gap"
    assert "Turn 3:" in ctx, "Message 3 was silently dropped in 11..15 message gap"


def test_commit_context_handles_null_version_and_sheds_on_source_switch(db_session):
    """CTX-01: commit_conversation_context handles NULL context_version and sheds incompatible state on switch."""
    db, user, db_conn = db_session
    db2 = models.DatabaseConnection(
        id=11,
        tenant_id=1,
        name="Finance DB",
        db_type="sqlite",
        database="finance.db",
    )
    db.add(db2)
    db.commit()

    # Verify NULL context_version handling on a legacy table where context_version is nullable
    legacy_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with legacy_engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE conversations ("
            "id INTEGER PRIMARY KEY, tenant_id INTEGER, context_state JSON, "
            "context_version INTEGER NULL, updated_at DATETIME)"
        ))
        conn.execute(text(
            "INSERT INTO conversations (id, tenant_id, context_state, context_version) "
            "VALUES (42, 1, NULL, NULL)"
        ))
    LegacySession = sessionmaker(bind=legacy_engine)
    legacy_db = LegacySession()
    try:
        committed, new_ver, conflict = commit_conversation_context(
            db=legacy_db,
            conversation_id=42,
            tenant_id=1,
            new_state={"source_mode": "sql", "database_id": db_conn.id, "database_name": db_conn.name},
            expected_version=0,
        )
    finally:
        legacy_db.close()

    assert committed is True
    assert conflict is False
    assert new_ver == 1

    # Switch DB: incompatible filters/metric/entities must be shed
    res = resolve_followup_context(
        query="Switch to Finance DB",
        prior_context={
            "source_mode": "sql",
            "database_id": db_conn.id,
            "database_name": db_conn.name,
            "metric": {"id": 1, "name": "Late Rate", "version": 1, "status": "approved"},
            "filters": [{"field": "region", "op": "=", "value": "APAC"}],
            "entities": ["APAC"],
        },
        db=db,
        tenant_id=1,
        current_user=user,
        use_llm_fallback=False,
    )
    assert res.candidate_context.get("database_id") == db2.id
    assert "metric" not in res.candidate_context
    assert "filters" not in res.candidate_context
    assert "entities" not in res.candidate_context


def test_summarize_older_turns_incremental_and_passes_tenant_id(db_session):
    """CTX-02: summarize_older_turns incorporates existing summary_text and passes tenant_id to gateway."""
    db, _, _ = db_session
    conv = models.Conversation(
        tenant_id=1,
        title="Incremental Summary Test",
        platform="web",
        summary_text="Earlier summary about Q1 shipments.",
        summary_turn_count=5,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)

    older = [
        models.Message(
            conversation_id=conv.id,
            sender_role="user",
            content=f"Turn {i}: update",
            query_type="user",
        )
        for i in range(1, 11)
    ]

    captured = {}

    class CapturingGateway:
        async def generate(self, prompt, purpose="general", tenant_id=None, **kwargs):
            captured["prompt"] = prompt
            captured["purpose"] = purpose
            captured["tenant_id"] = tenant_id
            return "Combined summary of Q1 shipments and Turn 6-10 updates."

    result = asyncio.run(
        ConversationMemoryManager.summarize_older_turns(
            conversation_id=int(conv.id),
            tenant_id=1,
            older_messages=older,
            target_turn_count=10,
            db=db,
            gateway=CapturingGateway(),
        )
    )
    assert result == "Combined summary of Q1 shipments and Turn 6-10 updates."
    assert captured["tenant_id"] == 1
    assert "Earlier summary about Q1 shipments." in captured["prompt"]
