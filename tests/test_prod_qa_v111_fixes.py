"""Regression tests for v1.1.1 production QA remediation fixes."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from crypto import encrypt_password
from database import Base
import models
from services.connection_factory import DatabaseConnectionFactory
from services.erd_service import build_erd_connection_url
import services.sql_agent as sql_agent_mod
import services.sql_engine as sql_engine_mod


@pytest.fixture()
def in_memory_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Task 1: Neon PostgreSQL ERD SSL & Transaction-Scoped statement_timeout
# ---------------------------------------------------------------------------


def test_build_erd_connection_url_decrypts_connection_string_and_preserves_sslmode(monkeypatch):
    monkeypatch.setattr("services.erd_service.validate_db_host_security", lambda host, allow_private=False: None)
    enc = encrypt_password(
        "postgresql://neondb_owner:sec!ret@ep-cool-sky-123.us-east-2.aws.neon.tech/cloudpulse_billing?sslmode=require"
    )
    conn = models.DatabaseConnection(
        db_type="postgresql",
        host="ep-cool-sky-123.us-east-2.aws.neon.tech",
        port=5432,
        database="cloudpulse_billing",
        connection_string=enc,
    )
    built = build_erd_connection_url(conn)
    assert "sslmode=require" in built
    assert "ep-cool-sky-123.us-east-2.aws.neon.tech" in built
    assert "sec%21ret" in built or "sec!ret" in built


def test_build_erd_connection_url_adds_sslmode_for_discrete_neon_host(monkeypatch):
    monkeypatch.setattr("services.erd_service.validate_db_host_security", lambda host, allow_private=False: None)
    conn = models.DatabaseConnection(
        db_type="postgresql",
        host="ep-cool-sky-123.us-east-2.aws.neon.tech",
        port=5432,
        database="cloudpulse_billing",
        username="neondb_owner",
        password=encrypt_password("sec!ret"),
    )
    built = build_erd_connection_url(conn)
    assert "sslmode=require" in built


def test_build_erd_connection_url_blocks_loopback_inside_connection_string(monkeypatch):
    monkeypatch.setenv("ALLOW_PRIVATE_DB_HOSTS", "false")
    monkeypatch.setattr("services.erd_service.ALLOW_PRIVATE_DB_HOSTS", False)
    enc = encrypt_password("postgresql://u:p@127.0.0.1:5432/secret_db?sslmode=require")
    conn = models.DatabaseConnection(db_type="postgresql", host="8.8.8.8", connection_string=enc)
    with pytest.raises(ValueError, match="loopback|private|not permitted"):
        build_erd_connection_url(conn)


def test_postgres_engines_never_pass_startup_statement_timeout_options(monkeypatch):
    captured_factory_kwargs = []
    real_create_engine = sql_engine_mod.create_engine

    def _spy_factory_create_engine(url, **kwargs):
        captured_factory_kwargs.append(kwargs)
        return real_create_engine("sqlite:///:memory:")

    monkeypatch.setattr("services.connection_factory.create_engine", _spy_factory_create_engine)
    monkeypatch.setattr(
        DatabaseConnectionFactory,
        "validate_host_ssrf",
        classmethod(lambda cls, host, port=None: host),
    )
    DatabaseConnectionFactory.create_engine_instance(
        db_type="postgresql",
        host="ep-cool-sky-123.aws.neon.tech",
        port=5432,
        database="cloudpulse_billing",
        username="u",
        password="p",
        statement_timeout_ms=5000,
    )
    assert captured_factory_kwargs
    assert "options" not in captured_factory_kwargs[0].get("connect_args", {})

    # Verify SQLAgent.execute_dry_run_rollback never passes startup options
    captured_dryrun_kwargs = []
    executed_sql_statements = []

    class _FakeNested:
        def rollback(self):
            pass

    class _FakeConn:
        def begin_nested(self):
            return _FakeNested()

        def execute(self, stmt, *a, **kw):
            executed_sql_statements.append(str(stmt))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _FakeEngine:
        def connect(self):
            return _FakeConn()

        def dispose(self):
            pass

    monkeypatch.setattr(
        "services.sql_agent.DatabaseConnectionFactory.get_connection_url",
        lambda db_conn: "postgresql://u:p@ep-cool-sky-123.aws.neon.tech/cloudpulse_billing?sslmode=require",
    )
    monkeypatch.setattr(
        "services.sql_engine.get_pooled_engine",
        lambda url, connect_args=None, connection_id=None: (
            captured_dryrun_kwargs.append(connect_args or {}) or _FakeEngine()
        ),
    )

    pg_conn = models.DatabaseConnection(
        id=2,
        db_type="postgresql",
        host="ep-cool-sky-123.aws.neon.tech",
        database="cloudpulse_billing",
    )
    ok, err = sql_agent_mod.SQLAgent().execute_dry_run_rollback(pg_conn, "SELECT 1")
    assert ok is True, err
    assert captured_dryrun_kwargs
    assert "options" not in captured_dryrun_kwargs[0]
    assert any("SET LOCAL statement_timeout" in s for s in executed_sql_statements)

    # Verify execute_safe_sql never passes startup options and runs SET LOCAL statement_timeout
    captured_safe_kwargs = []
    executed_safe_statements = []

    class _FakeSafeResult:
        returns_rows = True

        def keys(self):
            return ["one"]

        def fetchmany(self, n):
            return [(1,)]

    class _FakeSafeConn:
        connection = SimpleNamespace(dbapi_connection=None)

        def execute(self, stmt, *a, **kw):
            executed_safe_statements.append(str(stmt))
            return _FakeSafeResult()

        def rollback(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _FakeSafeEngine:
        def connect(self):
            return _FakeSafeConn()

        def dispose(self):
            pass

    monkeypatch.setattr(
        "services.sql_engine.DatabaseConnectionFactory.get_connection_url",
        lambda db_conn: "postgresql://u:p@ep-cool-sky-123.aws.neon.tech/cloudpulse_billing?sslmode=require",
    )
    monkeypatch.setattr(
        "services.sql_engine.get_pooled_engine",
        lambda url, connect_args=None, connection_id=None: (
            captured_safe_kwargs.append(connect_args or {}) or _FakeSafeEngine()
        ),
    )
    res = sql_engine_mod.execute_safe_sql(pg_conn, "SELECT 1 AS one", max_rows=5)
    assert res["row_count"] == 1
    assert captured_safe_kwargs
    assert "options" not in captured_safe_kwargs[0]
    assert any("SET LOCAL statement_timeout" in s for s in executed_safe_statements)


# ---------------------------------------------------------------------------
# Task 2: LLM Stream Failover, Error/Trace Persistence & Breakdown Routing
# ---------------------------------------------------------------------------


def test_generate_and_stream_break_outer_provider_key_loop_on_first_timeout(monkeypatch):
    from services.llm_generation_service import LLMGateway, _key_cooldowns

    _key_cooldowns.clear()
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "gemini,groq")
    monkeypatch.setenv("GEMINI_API_KEYS", "gem_k1,gem_k2,gem_k3")
    monkeypatch.setenv("GROQ_API_KEY", "groq_k1")
    monkeypatch.setenv("LLM_STREAM_TOTAL_TIMEOUT_SECONDS", "35")

    gemini_stream_attempts = []

    class _FakeStreamCtx:
        def __init__(self, url):
            self.url = url
            self.status_code = 200

        async def __aenter__(self):
            if "generativelanguage.googleapis.com" in self.url:
                gemini_stream_attempts.append(self.url)
                raise httpx.ReadTimeout("Gemini stream hung")
            return self

        async def __aexit__(self, *args):
            return False

        async def aiter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"Groq "}}]}'
            yield 'data: {"choices":[{"delta":{"content":"stream ok"}}]}'
            yield "data: [DONE]"

    monkeypatch.setattr(
        httpx.AsyncClient,
        "stream",
        lambda self, method, url, **kwargs: _FakeStreamCtx(url),
    )

    gw = LLMGateway()
    assert gw.request_timeout == 10.0

    async def _collect_stream():
        out = []
        async for tok in gw.generate_stream(prompt="SLA policy?", provider="auto"):
            out.append(tok)
        return "".join(out)

    text_streamed = asyncio.run(_collect_stream())
    assert text_streamed == "Groq stream ok"
    assert len(gemini_stream_attempts) == 1

    # Also verify non-streaming generate() breaks outer Gemini key loop on Timeout
    _key_cooldowns.clear()
    gemini_post_attempts = []

    async def _fake_post(self, url, **kwargs):
        if "generativelanguage.googleapis.com" in url:
            gemini_post_attempts.append(url)
            raise httpx.ReadTimeout("Gemini sync hung")
        return SimpleNamespace(
            status_code=200,
            json=lambda: {"choices": [{"message": {"content": "Groq sync ok"}}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)
    text_sync = asyncio.run(gw.generate(prompt="SLA policy?", provider="auto"))
    assert text_sync == "Groq sync ok"
    assert len(gemini_post_attempts) == 1


def test_stream_sql_error_persists_assistant_message_and_emits_engine_trace():
    from services.chat_stream import stream_chat_response

    completed_texts = []

    def _on_complete(final_text: str):
        completed_texts.append(final_text)
        return {
            "message_id": 99,
            "engine_trace": {"route_type": "sql", "fast_path": True},
        }

    class _FakeReq:
        async def is_disconnected(self):
            return False

    async def _collect():
        events = []
        async for ev in stream_chat_response(
            request=_FakeReq(),
            conversation_id=42,
            user_query="Show contacts",
            prompt="ignored",
            tenant_id=1,
            sql_data={"status": "failed", "sql_query": "SELECT 1"},
            query_type="sql",
            on_complete=_on_complete,
        ):
            events.append(ev)
        return events

    raw_events = asyncio.run(_collect())
    assert len(completed_texts) == 1
    assert "Unable to execute query on the database" in completed_texts[0]
    assert len(raw_events) == 1
    payload = json.loads(raw_events[0].removeprefix("data: ").strip())
    assert payload["done"] is True
    assert "Unable to execute query on the database" in payload["error"]
    assert payload["message_id"] == 99
    assert payload["engine_trace"] == {"route_type": "sql", "fast_path": True}


def test_breakdown_followup_matches_underscore_catalog_table_without_llm(in_memory_db):
    from services.query_router import classify_query_route

    tenant = models.Tenant(name="RouterCo")
    in_memory_db.add(tenant)
    in_memory_db.flush()

    doc = models.Document(tenant_id=tenant.id, name="SLA.pdf", file_type="pdf", status="Completed")
    db_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="cloudpulse_billing",
        db_type="postgresql",
        host="ep-test.aws.neon.tech",
        database="cloudpulse_billing",
        status="connected",
    )
    in_memory_db.add_all([doc, db_conn])
    in_memory_db.flush()

    schema_row = models.DatabaseSchema(connection_id=db_conn.id, schema_name="public")
    in_memory_db.add(schema_row)
    in_memory_db.flush()

    tbl_row = models.TableMetadata(schema_id=schema_row.id, table_name="account_managers")
    in_memory_db.add(tbl_row)
    in_memory_db.commit()

    decision = classify_query_route(
        query="Break that down by account manager",
        tenant_id=tenant.id,
        db=in_memory_db,
        source_preference="auto",
        allow_llm_fallback=False,
    )
    assert decision.route_type == "sql"
    assert decision.database_id == db_conn.id


def test_chat_streaming_static_fallback_emits_engine_trace_in_done_event(in_memory_db, monkeypatch):
    from routers.chat import chat_endpoint
    import schemas

    tenant = models.Tenant(name="TraceCo")
    in_memory_db.add(tenant)
    in_memory_db.flush()
    user = models.User(
        tenant_id=tenant.id,
        email="admin@traceco.io",
        hashed_password="x",
        role="Admin",
        is_verified=True,
    )
    doc = models.Document(tenant_id=tenant.id, name="SLA.pdf", file_type="pdf", status="Completed")
    in_memory_db.add_all([user, doc])
    in_memory_db.commit()

    monkeypatch.setattr(
        "routers.chat.retrieve_rag_chunks",
        lambda *a, **kw: [{"content": "Enterprise SLA uptime target is 99.95%.", "metadata": {"source": "SLA.pdf"}}],
    )
    monkeypatch.setattr("routers.chat.get_embeddings", lambda: None)

    async def _fail_stream(*a, **kw):
        if False:
            yield ""
        raise RuntimeError("All LLM providers timed out")

    monkeypatch.setattr("services.llm_generation_service.llm_gateway.generate_stream", _fail_stream)

    class _FakeReq:
        headers = {"accept": "text/event-stream"}
        client = SimpleNamespace(host="127.0.0.1")

        async def is_disconnected(self):
            return False

    resp = chat_endpoint(
        req=schemas.ChatRequest(query="What is the Enterprise SLA uptime target?", source_preference="documents", stream=True),
        background_tasks=MagicMock(),
        request=_FakeReq(),
        current_user=user,
        db=in_memory_db,
    )

    async def _read_body():
        out = []
        async for chunk in resp.body_iterator:
            out.append(chunk if isinstance(chunk, str) else chunk.decode("utf-8"))
        return "".join(out)

    raw_sse = asyncio.run(_read_body())
    frames = [json.loads(line[5:].strip()) for line in raw_sse.splitlines() if line.startswith("data:")]
    done_frames = [f for f in frames if f.get("done") is True]
    assert done_frames
    assert done_frames[-1].get("engine_trace") is not None
    assert done_frames[-1]["engine_trace"]["route_type"] == "rag"


# ---------------------------------------------------------------------------
# Task 3: Multi-Stage Docker Widget Bundle & Proxy-Aware HTTPS /embed
# ---------------------------------------------------------------------------


def test_widget_embed_page_uses_https_from_forwarded_proto_chain(in_memory_db, monkeypatch):
    from fastapi import Request
    from routers.widget import get_widget_embed_page

    monkeypatch.delenv("PUBLIC_API_URL", raising=False)
    tenant = models.Tenant(name="EmbedCo")
    in_memory_db.add(tenant)
    in_memory_db.flush()
    wk = models.WidgetKey(
        tenant_id=tenant.id,
        name="Embed Key",
        public_key="pk_live_embed_test_12345",
        allowed_origins=["https://dataspeak-ai.vercel.app"],
        enabled=True,
    )
    in_memory_db.add(wk)
    in_memory_db.commit()

    scope = {
        "type": "http",
        "scheme": "http",
        "server": ("13.237.205.10.sslip.io", 8000),
        "path": "/embed/pk_live_embed_test_12345",
        "headers": [
            (b"host", b"13.237.205.10.sslip.io"),
            (b"x-forwarded-proto", b"https, http"),
            (b"x-forwarded-host", b"13.237.205.10.sslip.io"),
        ],
    }
    req = Request(scope)
    resp = get_widget_embed_page("pk_live_embed_test_12345", req, in_memory_db)
    body = resp.body.decode("utf-8")
    assert 'src="https://13.237.205.10.sslip.io/widget.js"' in body
    assert 'data-api="https://13.237.205.10.sslip.io"' in body
    assert "http://13.237.205.10.sslip.io/widget.js" not in body

    # Production environment without X-Forwarded-Proto on non-localhost host also upgrades to https
    monkeypatch.setenv("ENVIRONMENT", "production")
    scope_no_hdr = {
        "type": "http",
        "scheme": "http",
        "server": ("13.237.205.10.sslip.io", 8000),
        "path": "/embed/pk_live_embed_test_12345",
        "headers": [(b"host", b"13.237.205.10.sslip.io")],
    }
    resp_prod = get_widget_embed_page("pk_live_embed_test_12345", Request(scope_no_hdr), in_memory_db)
    body_prod = resp_prod.body.decode("utf-8")
    assert 'src="https://13.237.205.10.sslip.io/widget.js"' in body_prod


# ---------------------------------------------------------------------------
# Task 4: Viewer Read-Only RAG Capability, PUT /api/chatbot-config & Overview
# ---------------------------------------------------------------------------


def test_viewer_rbac_allows_rag_and_kb_search_while_blocking_db_execution_and_chatbot_config(in_memory_db, monkeypatch):
    from fastapi import HTTPException
    from fastapi.testclient import TestClient
    import auth
    from main import app
    from database import get_db
    import schemas
    from routers.chat import chat_endpoint

    tenant = models.Tenant(name="RbacCo")
    in_memory_db.add(tenant)
    in_memory_db.flush()

    admin_user = models.User(tenant_id=tenant.id, email="admin@rbacco.io", hashed_password="x", role="Admin", is_verified=True)
    billing_user = models.User(tenant_id=tenant.id, email="billing@rbacco.io", hashed_password="x", role="Member", is_verified=True)
    exec_viewer = models.User(tenant_id=tenant.id, email="exec@rbacco.io", hashed_password="x", role="Viewer", is_verified=True)
    compliance_viewer = models.User(tenant_id=tenant.id, email="compliance@rbacco.io", hashed_password="x", role="Viewer", is_verified=True)
    in_memory_db.add_all([admin_user, billing_user, exec_viewer, compliance_viewer])
    in_memory_db.flush()

    pg_db = models.DatabaseConnection(
        tenant_id=tenant.id, name="billing_pg", db_type="postgresql", host="ep-1.aws.neon.tech", database="b", status="connected"
    )
    mg_db = models.DatabaseConnection(
        tenant_id=tenant.id, name="telemetry_mg", db_type="mongodb", host="cluster0.mongodb.net", database="t", status="connected"
    )
    doc = models.Document(tenant_id=tenant.id, name="SLA_Policy.pdf", file_type="pdf", status="Completed")
    in_memory_db.add_all([pg_db, mg_db, doc])
    in_memory_db.flush()

    # billing_user has 1 DB grant; compliance_viewer ALSO has 1 DB grant (like MedVista/NorthStar seed data)
    in_memory_db.add_all([
        models.UserDatabaseAccess(user_id=billing_user.id, database_id=pg_db.id),
        models.UserDatabaseAccess(user_id=compliance_viewer.id, database_id=pg_db.id),
        models.QueryLog(tenant_id=tenant.id, user_id=admin_user.id, database_id=mg_db.id, natural_query="Admin secret telemetry query", status="success"),
        models.QueryLog(tenant_id=tenant.id, user_id=billing_user.id, database_id=pg_db.id, natural_query="Billing invoice total", status="success"),
    ])
    in_memory_db.commit()

    # 1. Capability contract: can_read_rag True for Viewer, can_execute_queries False for Viewer
    assert auth.can_read_rag(exec_viewer) is True
    assert auth.can_read_rag(compliance_viewer) is True
    assert auth.can_execute_queries(exec_viewer) is False
    assert auth.can_execute_queries(compliance_viewer) is False

    # 2. Explicit database mode for Viewer (even with DB grant!) fails closed with 403 and creates 0 conversations
    class _FakeReq:
        headers = {}
        client = SimpleNamespace(host="127.0.0.1")

        async def is_disconnected(self):
            return False

    with pytest.raises(HTTPException) as exc_info:
        chat_endpoint(
            req=schemas.ChatRequest(query="SELECT * FROM invoices", source_preference="database", stream=False),
            background_tasks=MagicMock(),
            request=_FakeReq(),
            current_user=compliance_viewer,
            db=in_memory_db,
        )
    assert exc_info.value.status_code == 403
    assert in_memory_db.query(models.Conversation).filter_by(user_id=compliance_viewer.id).count() == 0

    # 3. Auto mode for Viewer (even with DB grant and SQL-looking text) never touches SQL — routes safely to RAG (HTTP 200)
    monkeypatch.setattr(
        "routers.chat.retrieve_rag_chunks",
        lambda *a, **kw: [{"content": "Enterprise SLA uptime target is 99.95%.", "metadata": {"source": "SLA_Policy.pdf"}}],
    )
    monkeypatch.setattr("routers.chat.get_embeddings", lambda: None)
    monkeypatch.setattr(
        "services.llm_generation_service.llm_gateway.generate_sync",
        lambda *a, **kw: "The Enterprise SLA uptime target is 99.95% [Source: SLA_Policy.pdf].",
    )
    sql_called = []
    monkeypatch.setattr("services.sql_engine.execute_safe_sql", lambda *a, **kw: sql_called.append(True))

    rag_resp = chat_endpoint(
        req=schemas.ChatRequest(query="How many invoices were paid under the SLA policy?", source_preference="auto", stream=False),
        background_tasks=MagicMock(),
        request=_FakeReq(),
        current_user=compliance_viewer,
        db=in_memory_db,
    )
    assert rag_resp.query_type == "rag"
    assert "99.95%" in rag_resp.answer
    assert sql_called == []

    # 4. Test FastAPI HTTP routes (POST /api/documents/search, PUT /api/chatbot-config, GET /api/overview) via TestClient
    def _override_db():
        yield in_memory_db

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        exec_token = auth.create_access_token({"sub": exec_viewer.email, "tenant_id": tenant.id, "role": exec_viewer.role})
        billing_token = auth.create_access_token({"sub": billing_user.email, "tenant_id": tenant.id, "role": billing_user.role})
        admin_token = auth.create_access_token({"sub": admin_user.email, "tenant_id": tenant.id, "role": admin_user.role})

        # POST /api/documents/search allows Viewer (no 403)
        monkeypatch.setattr("routers.documents.resolve_tenant_vector_index_path", lambda t_id, m: ("", False))
        kb_res = client.post(
            "/api/documents/search",
            json={"query": "SLA credit", "top_k": 3},
            headers={"Authorization": f"Bearer {exec_token}"},
        )
        assert kb_res.status_code != 403

        # PUT /api/chatbot-config blocks Viewer and Member with 403, allows Admin
        put_viewer = client.put(
            "/api/chatbot-config",
            json={"theme_color": "#000000", "greeting_message": "Hacked", "position": "bottom-right", "welcome_delay": 3, "max_history": 10},
            headers={"Authorization": f"Bearer {exec_token}"},
        )
        assert put_viewer.status_code == 403

        put_member = client.put(
            "/api/chatbot-config",
            json={"theme_color": "#000000", "greeting_message": "Hacked", "position": "bottom-right", "welcome_delay": 3, "max_history": 10},
            headers={"Authorization": f"Bearer {billing_token}"},
        )
        assert put_member.status_code == 403

        # GET /api/overview scopes connected_databases & recent_queries by role/user
        ov_exec = client.get("/api/overview", headers={"Authorization": f"Bearer {exec_token}"}).json()
        assert ov_exec["connected_databases"] == 0
        assert ov_exec["recent_queries"] == []

        ov_billing = client.get("/api/overview", headers={"Authorization": f"Bearer {billing_token}"}).json()
        assert ov_billing["connected_databases"] == 1
        assert [q["question"] for q in ov_billing["recent_queries"]] == ["Billing invoice total"]

        ov_admin = client.get("/api/overview", headers={"Authorization": f"Bearer {admin_token}"}).json()
        assert ov_admin["connected_databases"] == 2
        # The 2 seeded SQL queries plus the compliance viewer's RAG chat above:
        # every dashboard chat now writes one QueryLog (QA 2026-12-10, M4),
        # labelled by its source instead of a fake "Database".
        assert len(ov_admin["recent_queries"]) == 3
        rag_rows = [q for q in ov_admin["recent_queries"] if q["question"] == "How many invoices were paid under the SLA policy?"]
        assert rag_rows and rag_rows[0]["database"] == "Knowledge Base"
    finally:
        app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Final Review Fix Pass: Critical #1 (Widget Origin) & Important #2 (ERD SSRF)
# ---------------------------------------------------------------------------


def test_widget_embed_rejects_untrusted_x_forwarded_host_and_malicious_host(in_memory_db, monkeypatch):
    from fastapi import Request
    from routers.widget import get_widget_embed_page

    monkeypatch.delenv("PUBLIC_API_URL", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("TRUSTED_PROXIES", "10.0.0.1")

    tenant = models.Tenant(name="SecEmbedCo")
    in_memory_db.add(tenant)
    in_memory_db.flush()
    wk = models.WidgetKey(
        tenant_id=tenant.id,
        name="Sec Embed Key",
        public_key="pk_live_sec_embed_12345",
        allowed_origins=["https://dataspeak-ai.vercel.app"],
        enabled=True,
    )
    in_memory_db.add(wk)
    in_memory_db.commit()

    # 1. Untrusted client spoofing X-Forwarded-Host must be ignored
    scope_spoof = {
        "type": "http",
        "scheme": "http",
        "client": ("198.51.100.44", 54321),
        "server": ("13.237.205.10.sslip.io", 8000),
        "path": "/embed/pk_live_sec_embed_12345",
        "headers": [
            (b"host", b"13.237.205.10.sslip.io"),
            (b"x-forwarded-host", b"attacker.example"),
            (b"x-forwarded-proto", b"https"),
        ],
    }
    resp = get_widget_embed_page("pk_live_sec_embed_12345", Request(scope_spoof), in_memory_db)
    body = resp.body.decode("utf-8")
    assert "attacker.example" not in body
    assert 'src="https://13.237.205.10.sslip.io/widget.js"' in body

    # 2. Malicious Host header with quotes/script injection must not be reflected
    scope_xss = {
        "type": "http",
        "scheme": "http",
        "client": ("10.0.0.1", 54321),
        "server": ("13.237.205.10.sslip.io", 8000),
        "path": "/embed/pk_live_sec_embed_12345",
        "headers": [
            (b"host", b'evil.com"><script>alert(1)</script>'),
        ],
    }
    resp_xss = get_widget_embed_page("pk_live_sec_embed_12345", Request(scope_xss), in_memory_db)
    body_xss = resp_xss.body.decode("utf-8")
    assert "evil.com" not in body_xss
    assert "<script>alert(1)</script>" not in body_xss


def test_build_erd_connection_url_blocks_query_param_ssrf_and_dialect_mismatch(monkeypatch):
    monkeypatch.setenv("ALLOW_PRIVATE_DB_HOSTS", "false")
    monkeypatch.setattr("services.erd_service.ALLOW_PRIVATE_DB_HOSTS", False)
    monkeypatch.setattr("services.erd_service.validate_db_host_security", lambda host, allow_private=False: None)

    # 1. hostaddr=169.254.169.254 in query params with empty/public host must raise ValueError
    enc_hostaddr = encrypt_password("postgresql://u:p@public.example.com/db?hostaddr=169.254.169.254")
    conn_hostaddr = models.DatabaseConnection(
        db_type="postgresql", host="public.example.com", connection_string=enc_hostaddr
    )
    with pytest.raises(ValueError):
        build_erd_connection_url(conn_hostaddr)

    # 2. Dialect mismatch (sqlite URI inside postgresql connection_string) must raise ValueError
    enc_sqlite = encrypt_password("sqlite:///tmp/other.db")
    conn_mismatch = models.DatabaseConnection(
        db_type="postgresql", host="public.example.com", connection_string=enc_sqlite
    )
    with pytest.raises(ValueError, match="mismatch|dialect|Invalid"):
        build_erd_connection_url(conn_mismatch)

    # 3. Malformed URI must raise ValueError (not sqlalchemy.exc.ArgumentError)
    enc_bad = encrypt_password("not-a-valid-uri")
    conn_bad = models.DatabaseConnection(
        db_type="postgresql", host="public.example.com", connection_string=enc_bad
    )
    with pytest.raises(ValueError):
        build_erd_connection_url(conn_bad)
