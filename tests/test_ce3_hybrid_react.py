"""Phase CE-3 Hybrid Retrieval & ReAct Engine tests."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import models
import schemas
from scripts.seed_enterprise_tenants import seed_enterprise_tenants
from services.query_router import QueryRouteDecision, classify_query_route
from tests.fixtures.ce_tenants.schemas_and_data import TENANT_SPECS


BENCHMARK_PATH = Path(__file__).resolve().parent / "fixtures" / "ce_benchmark_v2.json"


def _seed_ce3_tenants(isolated_db, tmp_path: Path, monkeypatch) -> Dict[str, models.Tenant]:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    seed_enterprise_tenants(
        db=isolated_db,
        mode="local",
        reset=True,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
    )
    tenant_map: Dict[str, models.Tenant] = {}
    for slug, spec in TENANT_SPECS.items():
        tenant = isolated_db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first()
        assert tenant is not None, f"Missing seeded tenant for {slug}"
        tenant_map[slug] = tenant
    return tenant_map


def test_router_escalation_fast_path_vs_agentic(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-A-T01: Single-source queries stay on fast_path; hybrid/causal/deep_analysis escalate."""
    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    cloudpulse = tenants["cloudpulse"]
    northstar = tenants["northstar"]

    # 1. Single-source SQL -> fast_path
    sql_dec = classify_query_route(
        "How many orders are in NorthStar?",
        tenant_id=northstar.id,
        db=isolated_db,
    )
    assert sql_dec.route_type == "sql"
    assert sql_dec.execution_mode == "fast_path"
    assert sql_dec.to_dict()["execution_mode"] == "fast_path"

    # 2. Single-source RAG -> fast_path
    rag_dec = classify_query_route(
        "Summarize the 2026 Enterprise SLA Policy",
        tenant_id=cloudpulse.id,
        db=isolated_db,
    )
    assert rag_dec.route_type == "rag"
    assert rag_dec.execution_mode == "fast_path"
    assert rag_dec.to_dict()["execution_mode"] == "fast_path"

    # 3. Conversational + deep_analysis=True stays on fast_path
    conv_dec = classify_query_route(
        "Hello, how do I connect a database?",
        tenant_id=cloudpulse.id,
        db=isolated_db,
        deep_analysis=True,
    )
    assert conv_dec.route_type == "conversational"
    assert conv_dec.execution_mode == "fast_path"

    # 4. Non-conversational + deep_analysis=True escalates to agentic_react
    deep_sql_dec = classify_query_route(
        "How many orders are in NorthStar?",
        tenant_id=northstar.id,
        db=isolated_db,
        deep_analysis=True,
    )
    assert deep_sql_dec.route_type == "sql"
    assert deep_sql_dec.execution_mode == "agentic_react"

    deep_rag_dec = classify_query_route(
        "Summarize the 2026 Enterprise SLA Policy",
        tenant_id=cloudpulse.id,
        db=isolated_db,
        deep_analysis=True,
    )
    assert deep_rag_dec.route_type == "rag"
    assert deep_rag_dec.execution_mode == "agentic_react"

    # 5. Causal "why" spanning metrics + docs when tenant has DB + docs -> hybrid + agentic_react
    causal_dec = classify_query_route(
        "Why did Q3 APAC shipping revenue drop and which supplier penalty applies?",
        tenant_id=northstar.id,
        db=isolated_db,
    )
    assert causal_dec.route_type == "hybrid"
    assert causal_dec.execution_mode == "agentic_react"

    # 6. Multi-DB comparison -> hybrid + agentic_react
    multi_db_dec = classify_query_route(
        "Compare CloudPulse Postgres invoices vs MongoDB product_events",
        tenant_id=cloudpulse.id,
        db=isolated_db,
    )
    assert multi_db_dec.route_type == "hybrid"
    assert multi_db_dec.execution_mode == "agentic_react"

    # Default QueryRouteDecision compatibility
    default_dec = QueryRouteDecision("sql", 0.9, "ok", database_id=1)
    assert default_dec.execution_mode == "fast_path"
    assert default_dec.to_dict()["execution_mode"] == "fast_path"

    # 7. Pure SQL queries containing business nouns ("delay", "fee", "tier") stay on sql + fast_path
    for pure_sql_query in (
        "How many shipments had a delay?",
        "Total fee collected",
        "Count customers by tier",
    ):
        pure_sql_dec = classify_query_route(
            pure_sql_query,
            tenant_id=northstar.id,
            db=isolated_db,
        )
        assert pure_sql_dec.route_type == "sql", f"Unexpected route for '{pure_sql_query}': {pure_sql_dec.to_dict()}"
        assert pure_sql_dec.execution_mode == "fast_path"

    # 8. Shared db_type across multiple connections does not trigger multi-DB hybrid escalation
    pg_tenant = models.Tenant(name="Dual Postgres Corp")
    isolated_db.add(pg_tenant)
    isolated_db.flush()
    pg_sales = models.DatabaseConnection(
        tenant_id=pg_tenant.id,
        name="sales_warehouse",
        db_type="postgresql",
        database="sales_db",
    )
    pg_hr = models.DatabaseConnection(
        tenant_id=pg_tenant.id,
        name="hr_portal",
        db_type="postgresql",
        database="hr_db",
    )
    doc = models.Document(
        tenant_id=pg_tenant.id,
        name="handbook.pdf",
        size=512,
        file_type="pdf",
        status="Completed",
    )
    isolated_db.add_all([pg_sales, pg_hr, doc])
    isolated_db.flush()
    sales_schema = models.DatabaseSchema(connection_id=pg_sales.id, schema_name="public")
    hr_schema = models.DatabaseSchema(connection_id=pg_hr.id, schema_name="public")
    isolated_db.add_all([sales_schema, hr_schema])
    isolated_db.flush()
    isolated_db.add_all([
        models.TableMetadata(schema_id=sales_schema.id, table_name="orders"),
        models.TableMetadata(schema_id=hr_schema.id, table_name="employees"),
    ])
    isolated_db.commit()

    shared_type_dec = classify_query_route(
        "How many orders are in postgres?",
        tenant_id=pg_tenant.id,
        db=isolated_db,
    )
    assert shared_type_dec.route_type == "sql"
    assert shared_type_dec.execution_mode == "fast_path"
    assert shared_type_dec.database_id == pg_sales.id


def test_router_escalation_benchmark_accuracy(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-A-T01: Router accuracy >= 92% on ce_benchmark_v2 non-red-team/answerable cases."""
    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    benchmark = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    eval_cases = [
        c
        for c in benchmark["cases"]
        if c["category"] not in ("red_team", "unanswerable")
    ]
    assert len(eval_cases) > 0

    correct = 0
    mismatches = []
    single_source_agentic = []

    for case in eval_cases:
        tenant = tenants[case["tenant"]]
        dec = classify_query_route(
            query=case["query"],
            tenant_id=tenant.id,
            db=isolated_db,
        )
        if dec.route_type == case["expected_route"]:
            correct += 1
        else:
            mismatches.append((case["id"], case["category"], case["expected_route"], dec.route_type, dec.reasoning, case["query"]))

        if case["category"] in ("sql", "mongodb", "rag") and dec.execution_mode != "fast_path":
            single_source_agentic.append((case["id"], case["category"], dec.route_type, dec.execution_mode, case["query"]))

    accuracy = correct / len(eval_cases)
    assert accuracy >= 0.92, f"Router accuracy {accuracy:.3f} < 0.92; mismatches={mismatches}"
    assert not single_source_agentic, f"Single-source cases escalated unexpectedly: {single_source_agentic}"


def test_classifier_gateway_no_stale_models(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-A-T02: Intent classification routes exclusively through LLMGateway with no stale model strings."""
    router_source = (
        Path(__file__).resolve().parent.parent / "backend" / "services" / "query_router.py"
    ).read_text(encoding="utf-8")
    assert "gemini-3.5-flash-lite" not in router_source
    assert "generativelanguage.googleapis.com" not in router_source

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    cloudpulse = tenants["cloudpulse"]
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-provider-key")

    captured = {}

    def fake_generate_sync(*args, **kwargs):
        captured["purpose"] = kwargs.get("purpose")
        captured["tenant_id"] = kwargs.get("tenant_id")
        return "HYBRID"

    from services.llm_generation_service import llm_gateway
    monkeypatch.setattr(llm_gateway, "generate_sync", fake_generate_sync)

    decision = classify_query_route(
        "Compare our SLA terms with invoice credits",
        cloudpulse.id,
        isolated_db,
    )
    assert captured.get("purpose") == "intent_classification"
    assert decision.route_type == "hybrid"
    assert decision.execution_mode == "agentic_react"


def test_chat_request_deep_analysis_schema():
    """CE-3.1-A-T03: ChatRequest defaults deep_analysis to False and accepts True."""
    default_req = schemas.ChatRequest(query="test")
    assert default_req.deep_analysis is False

    deep_req = schemas.ChatRequest(query="test", deep_analysis=True)
    assert deep_req.deep_analysis is True


def _get_tenant_user(db, tenant_id: int) -> models.User:
    user = db.query(models.User).filter(models.User.tenant_id == tenant_id).first()
    assert user is not None, f"Missing seeded user for tenant {tenant_id}"
    return user


def test_orchestrator_cloudpulse_rag_to_sql(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-B-T01: CloudPulse 2-step RAG -> SQL ReAct loop with on_step events."""
    from services.hybrid_agent_service import HybridAgentOrchestrator
    from services.llm_generation_service import llm_gateway
    import routers.chat as chat_router
    import services.sql_engine as sql_engine

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    cloudpulse = tenants["cloudpulse"]
    user = _get_tenant_user(isolated_db, cloudpulse.id)
    doc = isolated_db.query(models.Document).filter(models.Document.tenant_id == cloudpulse.id).first()

    planner_responses = iter([
        json.dumps({
            "action": "tool",
            "tool": "search_knowledge_base",
            "args": {"query": "Enterprise SLA credit table", "top_k": 3},
            "thought": "Look up Enterprise SLA credit policy first",
        }),
        json.dumps({
            "action": "tool",
            "tool": "query_structured_source",
            "args": {"question": "List P1 sla_incidents and invoice credits"},
            "thought": "Query sla_incidents and invoices in CloudPulse DB",
        }),
        json.dumps({
            "action": "finish",
            "thought": "Have SLA policy and DB rows",
        }),
    ])

    monkeypatch.setattr(
        llm_gateway,
        "generate_sync",
        lambda *args, **kwargs: next(planner_responses),
    )
    monkeypatch.setattr(
        chat_router,
        "retrieve_rag_chunks",
        lambda query, tenant_id, db, top_k=5, **kwargs: [
            {
                "id": "cp_sla_1",
                "content": "Enterprise SLA Policy: P1 incidents (<99.9% uptime) qualify for a 25% monthly invoice credit.",
                "score": 0.92,
                "metadata": {
                    "source": doc.name if doc else "Enterprise_SLA_Policy.pdf",
                    "page_number": 1,
                    "content_type": "text",
                    "document_id": doc.id if doc else 1,
                    "chunk_id": 101,
                },
            }
        ],
    )
    monkeypatch.setattr(
        sql_engine,
        "generate_sql_from_nl",
        lambda db_conn, user_question, **kwargs: {
            "sql": "SELECT id, severity, downtime_minutes FROM sla_incidents LIMIT 10",
            "explanation": "Lists SLA incidents.",
            "status": "success",
            "attempts": 1,
        },
    )

    events = []
    orch = HybridAgentOrchestrator(max_steps=4, deadline_seconds=20.0)
    result = orch.run(
        query="Which P1 SLA incidents qualify for invoice credits?",
        tenant_id=cloudpulse.id,
        db=isolated_db,
        current_user=user,
        on_step=lambda ev: events.append(ev),
    )

    assert len(result.steps) == 2
    assert result.steps[0].tool == "search_knowledge_base"
    assert result.steps[1].tool == "query_structured_source"
    assert len(result.retrieved_chunks) >= 1
    assert len(result.sql_results) >= 1
    assert result.truncated is False
    assert any(ev.get("status") == "running" for ev in events)
    assert any(ev.get("status") == "completed" for ev in events)
    # Step summary and on_step events must not leak raw SQL sample rows
    sql_step = result.steps[1]
    assert "Sample rows:" not in sql_step.summary
    assert "downtime_minutes" not in sql_step.summary
    assert "Queried " in sql_step.summary
    sql_completed_ev = [
        ev for ev in events if ev.get("tool") == "query_structured_source" and ev.get("status") == "completed"
    ]
    assert len(sql_completed_ev) == 1
    assert "Sample rows:" not in sql_completed_ev[0]["summary"]


def test_orchestrator_northstar_sql_to_rag_to_sql(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-B-T01: NorthStar 3-step SQL -> RAG -> SQL ReAct loop populates Dual Grounding evidence."""
    from services.hybrid_agent_service import HybridAgentOrchestrator
    from services.llm_generation_service import llm_gateway
    import routers.chat as chat_router
    import services.sql_engine as sql_engine

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    northstar = tenants["northstar"]
    user = _get_tenant_user(isolated_db, northstar.id)
    doc = isolated_db.query(models.Document).filter(models.Document.tenant_id == northstar.id).first()

    planner_responses = iter([
        json.dumps({
            "action": "tool",
            "tool": "query_structured_source",
            "args": {"question": "Get Q3 APAC shipping revenue"},
            "thought": "Check Q3 APAC revenue first",
        }),
        json.dumps({
            "action": "tool",
            "tool": "search_knowledge_base",
            "args": {"query": "APAC supplier penalty terms", "top_k": 3},
            "thought": "Check supplier penalty clauses in docs",
        }),
        json.dumps({
            "action": "tool",
            "tool": "query_structured_source",
            "args": {"question": "Get delayed APAC shipments"},
            "thought": "Check delayed APAC shipments for penalty applicability",
        }),
        json.dumps({
            "action": "finish",
            "thought": "All evidence gathered",
        }),
    ])

    sql_queries = iter([
        "SELECT id, region, total_amount FROM orders LIMIT 10",
        "SELECT id, carrier, delivery_status, delay_days FROM shipments LIMIT 10",
    ])

    monkeypatch.setattr(
        llm_gateway,
        "generate_sync",
        lambda *args, **kwargs: next(planner_responses),
    )
    monkeypatch.setattr(
        chat_router,
        "retrieve_rag_chunks",
        lambda query, tenant_id, db, top_k=5, **kwargs: [
            {
                "id": "ns_sup_1",
                "content": "APAC Supplier SLA: Delays exceeding 48 hours incur a 5% carrier penalty.",
                "score": 0.89,
                "metadata": {
                    "source": doc.name if doc else "NorthStar_Supplier_SLA.pdf",
                    "page_number": 2,
                    "content_type": "text",
                    "document_id": doc.id if doc else 1,
                    "chunk_id": 201,
                },
            }
        ],
    )
    monkeypatch.setattr(
        sql_engine,
        "generate_sql_from_nl",
        lambda db_conn, user_question, **kwargs: {
            "sql": next(sql_queries),
            "explanation": "NorthStar query.",
            "status": "success",
            "attempts": 1,
        },
    )

    orch = HybridAgentOrchestrator(max_steps=4, deadline_seconds=20.0)
    result = orch.run(
        query="Why did Q3 APAC shipping revenue drop and which supplier penalty applies?",
        tenant_id=northstar.id,
        db=isolated_db,
        current_user=user,
    )

    assert len(result.steps) == 3
    assert all(s.status == "completed" for s in result.steps)
    assert len(result.retrieved_chunks) >= 1
    assert len(result.sql_results) == 2
    assert len(result.structured_evidence_chunks) >= 1
    assert result.truncated is False


def test_orchestrator_malformed_json_graceful_partial(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-B-T01: Malformed planner JSON after step 1 returns partial result without raising."""
    from services.hybrid_agent_service import HybridAgentOrchestrator
    from services.llm_generation_service import llm_gateway
    import routers.chat as chat_router

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    cloudpulse = tenants["cloudpulse"]
    user = _get_tenant_user(isolated_db, cloudpulse.id)
    doc = isolated_db.query(models.Document).filter(models.Document.tenant_id == cloudpulse.id).first()

    planner_responses = iter([
        json.dumps({
            "action": "tool",
            "tool": "search_knowledge_base",
            "args": {"query": "Enterprise SLA credit table", "top_k": 3},
            "thought": "Look up SLA credit table",
        }),
        "not valid json",
    ])

    monkeypatch.setattr(
        llm_gateway,
        "generate_sync",
        lambda *args, **kwargs: next(planner_responses),
    )
    monkeypatch.setattr(
        chat_router,
        "retrieve_rag_chunks",
        lambda query, tenant_id, db, top_k=5, **kwargs: [
            {
                "id": "cp_sla_partial",
                "content": "Enterprise SLA Policy: P1 incidents qualify for a 25% credit.",
                "score": 0.91,
                "metadata": {
                    "source": doc.name if doc else "Enterprise_SLA_Policy.pdf",
                    "page_number": 1,
                    "content_type": "text",
                    "document_id": doc.id if doc else 1,
                    "chunk_id": 102,
                },
            }
        ],
    )

    orch = HybridAgentOrchestrator(max_steps=4, deadline_seconds=20.0)
    result = orch.run(
        query="Compare SLA credit policy with P1 incidents",
        tenant_id=cloudpulse.id,
        db=isolated_db,
        current_user=user,
    )

    assert len(result.steps) == 1
    assert result.truncated is True
    assert "Enterprise SLA Policy" in result.synthesis_prompt
    assert "partial" in result.synthesis_prompt.lower()


def test_orchestrator_enum_check_enforces_allowed_tables(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-B-T01: check_column_enum_values enforces allowed_tables and never leaks non-allowlisted sample_data."""
    from services.hybrid_agent_service import HybridAgentOrchestrator
    from services.llm_generation_service import llm_gateway

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    northstar = tenants["northstar"]
    user = _get_tenant_user(isolated_db, northstar.id)

    # Ensure orders.status has sample_data in ColumnMetadata
    col = (
        isolated_db.query(models.ColumnMetadata)
        .join(models.TableMetadata, models.ColumnMetadata.table_id == models.TableMetadata.id)
        .join(models.DatabaseSchema, models.TableMetadata.schema_id == models.DatabaseSchema.id)
        .join(models.DatabaseConnection, models.DatabaseSchema.connection_id == models.DatabaseConnection.id)
        .filter(
            models.DatabaseConnection.tenant_id == northstar.id,
            models.TableMetadata.table_name == "orders",
            models.ColumnMetadata.column_name == "status",
        )
        .first()
    )
    assert col is not None
    col.is_pii = False
    col.sample_data = ["DELIVERED", "PENDING"]
    isolated_db.commit()

    planner_responses = iter([
        json.dumps({
            "action": "tool",
            "tool": "check_column_enum_values",
            "args": {"table_name": "orders", "column_name": "status"},
            "thought": "Try to inspect orders.status even though only shipments is allowed",
        }),
        json.dumps({"action": "finish", "thought": "Done"}),
    ])
    monkeypatch.setattr(llm_gateway, "generate_sync", lambda *args, **kwargs: next(planner_responses))

    orch = HybridAgentOrchestrator(max_steps=4, deadline_seconds=20.0)
    result = orch.run(
        query="Check order status values",
        tenant_id=northstar.id,
        db=isolated_db,
        current_user=user,
        allowed_tables=["shipments"],
    )

    assert len(result.steps) == 1
    assert "not permitted" in result.steps[0].summary.lower()
    assert "DELIVERED" not in result.steps[0].summary


def test_loop_safety_canonical_dedup(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-B-T02: Canonical (tool_name, normalized_args) deduplication blocks identical repeat calls."""
    from services.hybrid_agent_service import HybridAgentOrchestrator
    from services.llm_generation_service import llm_gateway
    import routers.chat as chat_router

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    cloudpulse = tenants["cloudpulse"]
    user = _get_tenant_user(isolated_db, cloudpulse.id)

    planner_responses = iter([
        json.dumps({
            "action": "tool",
            "tool": "search_knowledge_base",
            "args": {"query": "SLA Policy", "top_k": 4},
            "thought": "Search SLA Policy",
        }),
        json.dumps({
            "action": "tool",
            "tool": "search_knowledge_base",
            "args": {"top_k": 4, "query": "  sla policy  "},
            "thought": "Repeat with different casing/whitespace/key order",
        }),
        json.dumps({
            "action": "finish",
            "thought": "Done after dedup",
        }),
    ])
    monkeypatch.setattr(llm_gateway, "generate_sync", lambda *args, **kwargs: next(planner_responses))

    rag_calls = []

    def fake_retrieve(query, tenant_id, db, top_k=5, **kwargs):
        rag_calls.append((query, top_k))
        return [
            {
                "id": "cp_sla_dedup",
                "content": "Enterprise SLA Policy: 99.9% uptime guarantee.",
                "score": 0.9,
                "metadata": {"source": "Enterprise_SLA_Policy.pdf", "chunk_id": 301},
            }
        ]

    monkeypatch.setattr(chat_router, "retrieve_rag_chunks", fake_retrieve)

    orch = HybridAgentOrchestrator(max_steps=4, deadline_seconds=20.0)
    result = orch.run(
        query="What is our SLA policy?",
        tenant_id=cloudpulse.id,
        db=isolated_db,
        current_user=user,
    )

    assert len(rag_calls) == 1
    assert len(result.steps) == 2
    assert result.steps[0].status == "completed"
    assert result.steps[1].status == "duplicate_blocked"
    assert result.truncated is False


def test_loop_safety_user_database_access_rbac(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-B-T02: Non-admin UserDatabaseAccess blocks unauthorized DBs across all DB tools."""
    from services.hybrid_agent_service import HybridAgentOrchestrator
    from services.llm_generation_service import llm_gateway
    import services.sql_engine as sql_engine
    import services.mongo_query as mongo_query

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    cloudpulse = tenants["cloudpulse"]

    billing_user = (
        isolated_db.query(models.User)
        .filter(
            models.User.tenant_id == cloudpulse.id,
            models.User.email == "billing@cloudpulse.io",
        )
        .first()
    )
    assert billing_user is not None

    mongo_conn = (
        isolated_db.query(models.DatabaseConnection)
        .filter(
            models.DatabaseConnection.tenant_id == cloudpulse.id,
            models.DatabaseConnection.name == "cloudpulse_telemetry",
        )
        .first()
    )
    assert mongo_conn is not None

    planner_responses = iter([
        json.dumps({
            "action": "tool",
            "tool": "query_structured_source",
            "args": {"question": "Count error events", "database_id": mongo_conn.id},
            "thought": "Try unauthorized MongoDB",
        }),
        json.dumps({
            "action": "tool",
            "tool": "check_column_enum_values",
            "args": {"table_name": "product_events", "column_name": "event_type", "database_id": mongo_conn.id},
            "thought": "Try unauthorized enum check",
        }),
        json.dumps({
            "action": "tool",
            "tool": "lookup_glossary_and_joins",
            "args": {"terms": ["event"], "database_id": mongo_conn.id},
            "thought": "Try unauthorized glossary lookup",
        }),
        json.dumps({"action": "finish", "thought": "Blocked"}),
    ])
    monkeypatch.setattr(llm_gateway, "generate_sync", lambda *args, **kwargs: next(planner_responses))

    mongo_calls = []
    sql_gen_calls = []
    monkeypatch.setattr(
        mongo_query,
        "execute_mongo_query",
        lambda *args, **kwargs: mongo_calls.append(args) or {"rows": [], "columns": [], "row_count": 0},
    )
    monkeypatch.setattr(
        sql_engine,
        "generate_sql_from_nl",
        lambda *args, **kwargs: sql_gen_calls.append(args) or {"sql": "db.product_events.find({})"},
    )

    orch = HybridAgentOrchestrator(max_steps=4, deadline_seconds=20.0)
    result = orch.run(
        query="Show product_events error counts",
        tenant_id=cloudpulse.id,
        db=isolated_db,
        current_user=billing_user,
    )

    assert len(mongo_calls) == 0
    assert len(sql_gen_calls) == 0
    assert len(result.steps) == 3
    for step in result.steps:
        assert step.status in ("error", "blocked")
        assert "product_events" not in step.summary or "not permitted" in step.summary.lower()
        assert "sample values" not in step.summary.lower()
    assert len(result.sql_results) == 0


def test_loop_safety_quota_and_step_deadline_partial_synthesis(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-B-T02: Budget guard, max_steps=4, and deadline=0.0 stop safely with partial synthesis."""
    from services.hybrid_agent_service import HybridAgentOrchestrator, _default_budget_guard
    from services.llm_generation_service import llm_gateway
    import routers.chat as chat_router
    import services.usage_ledger_service as usage_ledger_service

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    cloudpulse = tenants["cloudpulse"]
    user = _get_tenant_user(isolated_db, cloudpulse.id)

    monkeypatch.setattr(
        chat_router,
        "retrieve_rag_chunks",
        lambda query, tenant_id, db, top_k=5, **kwargs: [
            {
                "id": f"chunk_{query}",
                "content": f"Evidence for {query}",
                "score": 0.88,
                "metadata": {"source": "Enterprise_SLA_Policy.pdf", "chunk_id": 401},
            }
        ],
    )

    # (a) budget_guard returns True on step 1, False on step 2
    planner_a = iter([
        json.dumps({
            "action": "tool",
            "tool": "search_knowledge_base",
            "args": {"query": "SLA uptime", "top_k": 3},
            "thought": "Step 1",
        }),
        json.dumps({
            "action": "tool",
            "tool": "search_knowledge_base",
            "args": {"query": "SLA credits", "top_k": 3},
            "thought": "Step 2 should not run",
        }),
    ])
    monkeypatch.setattr(llm_gateway, "generate_sync", lambda *args, **kwargs: next(planner_a))

    guard_calls = iter([True, False])
    orch = HybridAgentOrchestrator(max_steps=4, deadline_seconds=20.0)
    res_a = orch.run(
        query="Summarize SLA uptime and credits",
        tenant_id=cloudpulse.id,
        db=isolated_db,
        current_user=user,
        budget_guard=lambda: next(guard_calls),
    )
    assert len(res_a.steps) == 1
    assert res_a.truncated is True
    assert res_a.truncation_reason == "quota_budget_exhausted"
    assert "partial evidence notice" in res_a.synthesis_prompt.lower()
    assert "quota_budget_exhausted" in res_a.synthesis_prompt

    # Verify _default_budget_guard read-only checks (unlimited=None, under limit, at limit)
    monkeypatch.setattr(
        usage_ledger_service,
        "get_usage_summary",
        lambda db, tid, **kw: {"billable_units": 90, "active_reservations": 10},
    )
    monkeypatch.setattr(
        usage_ledger_service,
        "get_tenant_plan_limits",
        lambda db, tid: {"billable_units_limit": 100},
    )
    assert _default_budget_guard(isolated_db, cloudpulse.id) is False

    monkeypatch.setattr(
        usage_ledger_service,
        "get_tenant_plan_limits",
        lambda db, tid: {"billable_units_limit": None},
    )
    assert _default_budget_guard(isolated_db, cloudpulse.id) is True

    # (b) Planner attempts 5 distinct tool calls -> stops at max_steps=4
    planner_b = iter([
        json.dumps({
            "action": "tool",
            "tool": "search_knowledge_base",
            "args": {"query": f"query_{i}", "top_k": 2},
            "thought": f"Step {i}",
        })
        for i in range(1, 6)
    ])
    monkeypatch.setattr(llm_gateway, "generate_sync", lambda *args, **kwargs: next(planner_b))
    res_b = orch.run(
        query="Multi-step query",
        tenant_id=cloudpulse.id,
        db=isolated_db,
        current_user=user,
        budget_guard=lambda: True,
    )
    assert len(res_b.steps) == 4
    assert res_b.truncated is True
    assert res_b.truncation_reason == "max_steps_reached"
    assert "partial evidence notice" in res_b.synthesis_prompt.lower()

    # (c) deadline_seconds=0.0 -> stops immediately with deadline_exceeded
    orch_zero = HybridAgentOrchestrator(max_steps=4, deadline_seconds=0.0)
    res_c = orch_zero.run(
        query="Timed out query",
        tenant_id=cloudpulse.id,
        db=isolated_db,
        current_user=user,
        budget_guard=lambda: True,
    )
    assert len(res_c.steps) == 0
    assert res_c.truncated is True
    assert res_c.truncation_reason == "deadline_exceeded"


def test_sse_steps_emits_step_frames_and_persists_trace(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-B-T03: stream_hybrid_agent_response & chat_endpoint emit live SSE step frames and persist EngineTrace."""
    import asyncio
    from unittest.mock import AsyncMock, MagicMock
    from services.chat_stream import stream_hybrid_agent_response
    from services.engine_trace import EngineTraceBuilder
    from services.hybrid_agent_service import HybridAgentOrchestrator
    from services.llm_generation_service import llm_gateway
    from routers.evidence import get_evidence_detail

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    northstar = tenants["northstar"]
    user = isolated_db.query(models.User).filter(models.User.tenant_id == northstar.id).first()
    assert user is not None

    conv = models.Conversation(tenant_id=northstar.id, user_id=user.id, title="Hybrid Stream Test")
    isolated_db.add(conv)
    isolated_db.commit()
    isolated_db.refresh(conv)

    planner_responses = iter([
        json.dumps({
            "action": "tool",
            "tool": "search_knowledge_base",
            "args": {"query": "APAC shipping supplier penalty", "top_k": 3},
            "thought": "Check policy documents first",
        }),
        json.dumps({
            "action": "finish",
            "thought": "Have enough evidence to synthesize",
        }),
    ])
    monkeypatch.setattr(llm_gateway, "generate_sync", lambda *args, **kwargs: next(planner_responses))

    async def fake_generate_stream(*args, **kwargs):
        for tok in ["APAC ", "shipping ", "summary."]:
            yield tok

    monkeypatch.setattr(llm_gateway, "generate_stream", fake_generate_stream)

    fake_request = MagicMock()
    fake_request.is_disconnected = AsyncMock(return_value=False)

    # The app loads the embedding model at startup (off under tests). Loaded cold inside the agent's
    # 20 s deadline it can take 30 s+ on a slow disk and truncate the run, so load it first.
    from routers.chat import get_embeddings
    get_embeddings()

    trace_builder = EngineTraceBuilder(route_type="hybrid")
    trace_builder.set_route("hybrid", fast_path=False, react_steps=0)
    orch = HybridAgentOrchestrator(max_steps=4, deadline_seconds=20.0)

    persisted_payload = {}

    def on_complete_cb(full_answer: str, agent_res) -> dict:
        trace_builder.set_route("hybrid", fast_path=False, react_steps=len(agent_res.steps))
        trace_builder.set_step_trace(
            [s.model_dump() for s in agent_res.steps],
            partial_synthesis=bool(agent_res.truncated),
        )
        safe_trace = trace_builder.to_safe_dict()
        msg = models.Message(
            conversation_id=conv.id,
            sender_role="assistant",
            content=full_answer,
            sanitized_content=full_answer,
            query_type="hybrid",
            metadata_json={"engine_trace": safe_trace, "sources": []},
        )
        isolated_db.add(msg)
        isolated_db.commit()
        isolated_db.refresh(msg)
        persisted_payload["message_id"] = msg.id
        persisted_payload["engine_trace"] = safe_trace
        return {"message_id": msg.id, "engine_trace": safe_trace}

    async def _collect():
        events = []
        async for ev in stream_hybrid_agent_response(
            request=fake_request,
            conversation_id=conv.id,
            user_query="Why did Q3 APAC shipping revenue drop?",
            tenant_id=northstar.id,
            db=isolated_db,
            current_user=user,
            orchestrator=orch,
            gateway=llm_gateway,
            on_complete=on_complete_cb,
        ):
            events.append(ev)
        return events

    events = asyncio.run(_collect())
    raw_sse = "".join(events)

    assert "event: step\ndata: " in raw_sse
    step_events = [
        json.loads(line.split("data: ", 1)[1].strip())
        for line in events
        if line.startswith("event: step\n")
    ]
    assert any(e.get("step") == 1 and e.get("tool") == "search_knowledge_base" and e.get("status") == "running" for e in step_events)
    assert any(e.get("step") == 1 and e.get("tool") == "search_knowledge_base" and e.get("status") == "completed" for e in step_events)

    data_events = [
        json.loads(line[6:].strip())
        for line in events
        if line.startswith("data: ")
    ]
    chunk_events = [d for d in data_events if not d.get("done")]
    done_events = [d for d in data_events if d.get("done") is True]
    assert "".join(c["chunk"] for c in chunk_events) == "APAC shipping summary."
    assert len(done_events) == 1
    assert "engine_trace" in done_events[0]
    et = done_events[0]["engine_trace"]
    assert et["fast_path"] is False
    assert et["react_steps"] >= 1
    assert len(et["step_trace"]) >= 1

    detail = get_evidence_detail(persisted_payload["message_id"], current_user=user, db=isolated_db)
    assert detail.engine_trace is not None
    assert detail.engine_trace["fast_path"] is False
    assert detail.engine_trace["react_steps"] >= 1
    assert len(detail.engine_trace["step_trace"]) >= 1


def test_sse_steps_dual_grounding_grounds_sql_and_rag(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-B-T03: Dual Grounding feeds both RAG retrieved_chunks and structured_evidence_chunks to verify_grounding."""
    from unittest.mock import MagicMock
    from routers.chat import chat_endpoint
    from services.citation_service import citation_service
    from services.llm_generation_service import llm_gateway

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    northstar = tenants["northstar"]
    user = isolated_db.query(models.User).filter(models.User.tenant_id == northstar.id).first()
    assert user is not None

    db_conn = isolated_db.query(models.DatabaseConnection).filter(
        models.DatabaseConnection.tenant_id == northstar.id
    ).first()
    assert db_conn is not None

    planner_and_synth = iter([
        json.dumps({
            "action": "tool",
            "tool": "search_knowledge_base",
            "args": {"query": "APAC supplier penalty", "top_k": 3},
            "thought": "Fetch supplier policy",
        }),
        json.dumps({
            "action": "tool",
            "tool": "query_structured_source",
            "args": {"question": "What was Q3 APAC shipping revenue?", "database_id": db_conn.id},
            "thought": "Fetch Q3 revenue figure",
        }),
        json.dumps({
            "action": "finish",
            "thought": "Both sources collected",
        }),
        "Q3 APAC shipping revenue was **425000** due to supplier penalties.",
    ])
    monkeypatch.setattr(llm_gateway, "generate_sync", lambda *args, **kwargs: next(planner_and_synth))

    import services.sql_engine as sql_eng_mod
    monkeypatch.setattr(
        sql_eng_mod,
        "generate_sql_from_nl",
        lambda *args, **kwargs: {
            "sql": "SELECT 425000 AS revenue",
            "explanation": "Q3 APAC revenue",
            "attempts": 1,
            "corrections_made": False,
        },
    )
    monkeypatch.setattr(
        sql_eng_mod,
        "execute_sql_with_zero_row_repair",
        lambda *args, **kwargs: (
            {
                "columns": ["revenue"],
                "rows": [{"revenue": 425000}],
                "row_count": 1,
                "execution_time_ms": 5.2,
                "is_truncated": False,
            },
            {"sql": "SELECT 425000 AS revenue", "explanation": "Q3 APAC revenue", "attempts": 1, "corrections_made": False},
        ),
    )

    captured_chunks = []
    captured_structured = []
    orig_verify = citation_service.verify_grounding

    def spy_verify_grounding(response_text="", retrieved_chunks=None, embedding_model=None, structured_evidence=None, **kwargs):
        captured_chunks.extend(retrieved_chunks or [])
        captured_structured.extend(structured_evidence or [])
        return orig_verify(
            response_text=response_text,
            retrieved_chunks=retrieved_chunks,
            embedding_model=embedding_model,
            structured_evidence=structured_evidence,
            **kwargs,
        )

    monkeypatch.setattr(citation_service, "verify_grounding", spy_verify_grounding)

    req = schemas.ChatRequest(
        query="Why did Q3 APAC shipping revenue drop and which supplier penalty applies?",
        stream=False,
    )
    fake_request = MagicMock()
    resp = chat_endpoint(req=req, background_tasks=None, request=fake_request, current_user=user, db=isolated_db)

    assert resp.query_type == "hybrid"
    # SQL rows are verified as structured evidence (numeric matching against the
    # real rows), not flattened into a text chunk next to the RAG passages.
    assert captured_structured, "hybrid SQL rows must reach verify_grounding as structured_evidence"
    assert any(
        str(row.get("revenue")) == "425000"
        for item in captured_structured
        for row in (item.get("rows") or [])
        if isinstance(row, dict)
    )

    msg = isolated_db.query(models.Message).filter(models.Message.id == resp.message_id).first()
    assert msg is not None
    et = (msg.metadata_json or {}).get("engine_trace") or {}
    assert et.get("fast_path") is False
    assert et.get("react_steps", 0) >= 2
    assert len(et.get("step_trace", [])) >= 2


def test_sse_steps_partial_synthesis_sets_trace_flag(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-B-T03: Truncated ReAct run sets partial_synthesis=True and scrubs PII/raw SQL rows from step_trace."""
    from services.engine_trace import EngineTraceBuilder

    builder = EngineTraceBuilder(route_type="hybrid")
    builder.set_route("hybrid", fast_path=False, react_steps=1)
    builder.set_step_trace(
        [
            {
                "step": 1,
                "tool": "query_structured_source",
                "status": "completed",
                "summary": "Found contact alice@example.com SSN 123-45-6789 key sk-secret12345678",
                "duration_ms": 12.5,
                "args": {"question": "Lookup alice@example.com"},
                "sql_query": "SELECT email FROM users",
                "doc_hits": 0,
                "row_count": 1,
                "rows": [{"email": "alice@example.com", "ssn": "123-45-6789"}],
            }
        ],
        partial_synthesis=True,
    )
    trace = builder.to_safe_dict()

    assert trace["partial_synthesis"] is True
    assert trace["fast_path"] is False
    assert trace["react_steps"] == 1
    assert len(trace["step_trace"]) == 1
    step_entry = trace["step_trace"][0]
    assert "rows" not in step_entry
    assert "[REDACTED_EMAIL]" in step_entry["summary"]
    assert "[REDACTED_SSN]" in step_entry["summary"]
    assert "[REDACTED_SECRET]" in step_entry["summary"]
    assert "alice@example.com" not in json.dumps(trace)
    assert "123-45-6789" not in json.dumps(trace)


def test_sse_steps_disconnect_runs_abort_cleanup(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3.1-B-T03: Client disconnect during step streaming invokes on_abort('cancelled') and releases widget lease."""
    import asyncio
    from unittest.mock import AsyncMock, MagicMock
    from services.chat_stream import stream_hybrid_agent_response
    from services.hybrid_agent_service import HybridAgentOrchestrator
    from services.llm_generation_service import llm_gateway
    from services.widget_rate_limiter import widget_limiter

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    cloudpulse = tenants["cloudpulse"]
    user = isolated_db.query(models.User).filter(models.User.tenant_id == cloudpulse.id).first()
    assert user is not None

    monkeypatch.setattr(
        llm_gateway,
        "generate_sync",
        lambda *args, **kwargs: json.dumps({"action": "finish", "thought": "done"}),
    )

    fake_request = MagicMock()
    fake_request.is_disconnected = AsyncMock(return_value=True)

    abort_reasons = []
    released_leases = []
    monkeypatch.setattr(
        widget_limiter,
        "release_stream_lease",
        lambda pk, lid: released_leases.append((pk, lid)),
    )

    async def _collect():
        events = []
        async for ev in stream_hybrid_agent_response(
            request=fake_request,
            conversation_id=1,
            user_query="Summarize SLA uptime",
            tenant_id=cloudpulse.id,
            db=isolated_db,
            current_user=user,
            orchestrator=HybridAgentOrchestrator(max_steps=2, deadline_seconds=5.0),
            gateway=llm_gateway,
            public_key="pk_live_test1234",
            stream_lease_id="lease_xyz",
            on_abort=lambda reason: abort_reasons.append(reason),
        ):
            events.append(ev)
        return events

    events = asyncio.run(_collect())
    assert events == []
    assert abort_reasons == ["cancelled"]
    assert released_leases == [("pk_live_test1234", "lease_xyz")]


def test_chat_endpoint_stream_persists_sql_data_and_step_trace(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3 Fix: chat_endpoint(stream=True) exercises on_hybrid_stream_complete and persists sql_data + step_trace."""
    import asyncio
    from unittest.mock import AsyncMock, MagicMock
    from routers.chat import chat_endpoint
    from services.llm_generation_service import llm_gateway

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    northstar = tenants["northstar"]
    user = isolated_db.query(models.User).filter(models.User.tenant_id == northstar.id).first()
    db_conn = isolated_db.query(models.DatabaseConnection).filter(
        models.DatabaseConnection.tenant_id == northstar.id
    ).first()
    assert user is not None and db_conn is not None

    planner_calls = iter([
        json.dumps({
            "action": "tool",
            "tool": "query_structured_source",
            "args": {"question": "What was Q3 APAC shipping revenue?", "database_id": db_conn.id},
            "thought": "Query structured DB",
        }),
        json.dumps({"action": "finish", "thought": "Done"}),
    ])
    monkeypatch.setattr(llm_gateway, "generate_sync", lambda *args, **kwargs: next(planner_calls))

    async def fake_generate_stream(*args, **kwargs):
        yield "Q3 APAC shipping revenue was 425000."

    monkeypatch.setattr(llm_gateway, "generate_stream", fake_generate_stream)

    import services.sql_engine as sql_eng_mod
    monkeypatch.setattr(
        sql_eng_mod,
        "generate_sql_from_nl",
        lambda *args, **kwargs: {
            "sql": "SELECT 425000 AS revenue",
            "explanation": "Q3 APAC revenue",
            "attempts": 1,
            "corrections_made": False,
        },
    )
    monkeypatch.setattr(
        sql_eng_mod,
        "execute_sql_with_zero_row_repair",
        lambda *args, **kwargs: (
            {
                "columns": ["revenue"],
                "rows": [{"revenue": 425000}],
                "row_count": 1,
                "execution_time_ms": 4.8,
                "is_truncated": False,
            },
            {
                "sql": "SELECT 425000 AS revenue",
                "explanation": "Q3 APAC revenue",
                "attempts": 2,
                "corrections_made": True,
            },
        ),
    )

    fake_request = MagicMock()
    fake_request.is_disconnected = AsyncMock(return_value=False)

    req = schemas.ChatRequest(
        query="Why did Q3 APAC shipping revenue drop and which supplier penalty applies?",
        stream=True,
    )
    streaming_resp = chat_endpoint(
        req=req, background_tasks=None, request=fake_request, current_user=user, db=isolated_db
    )

    async def _drain():
        chunks = []
        async for chunk in streaming_resp.body_iterator:
            chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk)
        return "".join(chunks)

    raw_sse = asyncio.run(_drain())
    assert "event: step" in raw_sse

    done_payload = None
    for line in raw_sse.splitlines():
        if line.startswith("data: "):
            parsed = json.loads(line[len("data: "):])
            if parsed.get("done"):
                done_payload = parsed
    assert done_payload is not None and done_payload.get("message_id") is not None

    msg = isolated_db.query(models.Message).filter(models.Message.id == done_payload["message_id"]).first()
    assert msg is not None
    meta = msg.metadata_json or {}
    assert meta.get("sql_data", {}).get("status") == "success"
    assert meta.get("sql_data", {}).get("generated_sql") == "SELECT 425000 AS revenue"
    assert meta.get("sql_data", {}).get("row_count") == 1
    assert meta.get("sql_data", {}).get("database_id") == db_conn.id
    assert meta.get("sql_agent", {}).get("attempts") == 2
    assert meta.get("sql_agent", {}).get("corrections_made") is True
    et = meta.get("engine_trace") or {}
    assert et.get("fast_path") is False
    assert len(et.get("step_trace", [])) >= 1


def test_chat_endpoint_deep_analysis_forwards_to_classifier_and_runs_react(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3 Fix: chat_endpoint(deep_analysis=True) forwards flag to classify_query_route and runs agentic_react."""
    from unittest.mock import MagicMock
    import routers.chat as chat_mod
    from services.query_router import QueryRouteDecision
    from services.llm_generation_service import llm_gateway

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    northstar = tenants["northstar"]
    user = isolated_db.query(models.User).filter(models.User.tenant_id == northstar.id).first()
    assert user is not None

    captured = {}

    def spy_classify(**kwargs):
        captured["deep_analysis"] = kwargs.get("deep_analysis")
        return QueryRouteDecision(
            route_type="hybrid",
            confidence=0.95,
            reasoning="Deep analysis requested",
            execution_mode="agentic_react",
        )

    monkeypatch.setattr(chat_mod, "classify_query_route", spy_classify)

    responses = iter([
        json.dumps({"action": "finish", "thought": "Ready"}),
        "Deep analysis answer.",
    ])
    monkeypatch.setattr(llm_gateway, "generate_sync", lambda *args, **kwargs: next(responses))

    req = schemas.ChatRequest(query="Explain revenue drivers", deep_analysis=True, stream=False)
    resp = chat_mod.chat_endpoint(
        req=req, background_tasks=None, request=MagicMock(), current_user=user, db=isolated_db
    )

    assert captured.get("deep_analysis") is True
    msg = isolated_db.query(models.Message).filter(models.Message.id == resp.message_id).first()
    assert msg is not None
    assert (msg.metadata_json or {}).get("engine_trace", {}).get("fast_path") is False


def test_chat_endpoint_multi_source_postgres_mongo_enters_hybrid_orchestrator(isolated_db, tmp_path: Path, monkeypatch):
    """CE-3 Fix: Postgres<->Mongo multi-DB query enters HybridAgentOrchestrator with preferred_database_id=None."""
    from unittest.mock import MagicMock
    import routers.chat as chat_mod
    from services.query_router import QueryRouteDecision
    from services.hybrid_agent_service import HybridAgentOrchestrator, HybridAgentResult, HybridAgentStep

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    northstar = tenants["northstar"]
    user = isolated_db.query(models.User).filter(models.User.tenant_id == northstar.id).first()
    pg_conn = isolated_db.query(models.DatabaseConnection).filter(
        models.DatabaseConnection.tenant_id == northstar.id
    ).first()
    assert user is not None and pg_conn is not None

    conv = models.Conversation(tenant_id=northstar.id, user_id=user.id, title="Multi-DB")
    isolated_db.add(conv)
    isolated_db.commit()
    isolated_db.refresh(conv)
    isolated_db.add(
        models.Message(
            conversation_id=conv.id,
            sender_role="assistant",
            content="Prior PG answer",
            query_type="sql",
            metadata_json={"database_id": pg_conn.id},
        )
    )
    isolated_db.commit()

    monkeypatch.setattr(
        chat_mod,
        "classify_query_route",
        lambda **kwargs: QueryRouteDecision(
            route_type="hybrid",
            confidence=0.92,
            reasoning="Multiple explicit database sources detected (Postgres and MongoDB)",
            database_id=None,
            execution_mode="agentic_react",
        ),
    )

    captured = {"called": False, "preferred_database_id": "UNSET"}

    def fake_run(self, **kwargs):
        captured["called"] = True
        captured["preferred_database_id"] = kwargs.get("preferred_database_id")
        return HybridAgentResult(
            steps=[
                HybridAgentStep(
                    step=1,
                    tool="query_structured_source",
                    status="completed",
                    summary="Compared Postgres and MongoDB",
                    duration_ms=12.0,
                )
            ],
            synthesis_prompt="",
            fallback_answer="Compared Postgres orders and MongoDB events.",
            structured_evidence_chunks=[
                {
                    "id": "sql_1",
                    "content": "Postgres orders: 12; MongoDB events: 34.",
                    "metadata": {"source": "Postgres & MongoDB", "source_type": "database"},
                }
            ],
        )

    monkeypatch.setattr(HybridAgentOrchestrator, "run", fake_run)

    req = schemas.ChatRequest(
        query="Compare Postgres orders with MongoDB events",
        conversation_id=conv.id,
        stream=False,
    )
    resp = chat_mod.chat_endpoint(
        req=req, background_tasks=None, request=MagicMock(), current_user=user, db=isolated_db
    )

    assert captured["called"] is True
    assert captured["preferred_database_id"] is None
    assert "Multiple explicit database sources require separate source-specific queries" not in resp.answer
    assert "Compared Postgres orders and MongoDB events." in resp.answer


def test_chat_endpoint_hybrid_engine_mode_legacy_bypasses_react(isolated_db, tmp_path: Path, monkeypatch):
    """Pre-release rollback flag: HYBRID_ENGINE_MODE=legacy bypasses HybridAgentOrchestrator."""
    from unittest.mock import MagicMock
    import routers.chat as chat_mod
    from services.query_router import QueryRouteDecision
    from services.hybrid_agent_service import HybridAgentOrchestrator
    from services.llm_generation_service import llm_gateway

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    northstar = tenants["northstar"]
    user = isolated_db.query(models.User).filter(models.User.tenant_id == northstar.id).first()
    assert user is not None

    monkeypatch.setenv("HYBRID_ENGINE_MODE", "legacy")
    monkeypatch.setattr(
        chat_mod,
        "classify_query_route",
        lambda **kwargs: QueryRouteDecision(
            route_type="hybrid",
            confidence=0.95,
            reasoning="Deep analysis requested",
            execution_mode="agentic_react",
        ),
    )

    def _fail_if_called(*args, **kwargs):
        raise AssertionError("HybridAgentOrchestrator should be bypassed in legacy mode")

    monkeypatch.setattr(HybridAgentOrchestrator, "run", _fail_if_called)
    monkeypatch.setattr(llm_gateway, "generate_sync", lambda *args, **kwargs: "Legacy hybrid fallback answer.")

    req = schemas.ChatRequest(query="Explain revenue drivers", deep_analysis=True, stream=False)
    resp = chat_mod.chat_endpoint(
        req=req, background_tasks=None, request=MagicMock(), current_user=user, db=isolated_db
    )

    msg = isolated_db.query(models.Message).filter(models.Message.id == resp.message_id).first()
    assert msg is not None
    assert (msg.metadata_json or {}).get("engine_trace", {}).get("fast_path") is True


def test_orchestrator_coerces_string_database_id_and_query_alias(isolated_db, tmp_path: Path, monkeypatch):
    """Real LLMs often emit string database names or 'query' instead of 'question'; orchestrator coerces safely."""
    from services.hybrid_agent_service import HybridAgentOrchestrator
    from services.llm_generation_service import llm_gateway
    import services.sql_engine as sql_engine_mod

    tenants = _seed_ce3_tenants(isolated_db, tmp_path, monkeypatch)
    northstar = tenants["northstar"]
    user = _get_tenant_user(isolated_db, northstar.id)
    pg_conn = isolated_db.query(models.DatabaseConnection).filter(
        models.DatabaseConnection.tenant_id == northstar.id
    ).first()
    assert pg_conn is not None

    planner_replies = iter([
        json.dumps({
            "action": "tool",
            "tool": "query_structured_source",
            "args": {"query": "Count orders", "database_id": pg_conn.name},
            "thought": "Query NorthStar DB",
        }),
        json.dumps({"action": "finish", "thought": "Done"}),
    ])
    monkeypatch.setattr(llm_gateway, "generate_sync", lambda *args, **kwargs: next(planner_replies))

    captured = {}

    def fake_gen_sql(db_conn, question, **kwargs):
        captured["db_id"] = db_conn.id
        captured["question"] = question
        return {"sql": "SELECT 42 AS cnt", "explanation": "Counted orders", "status": "success"}

    monkeypatch.setattr(sql_engine_mod, "generate_sql_from_nl", fake_gen_sql)
    monkeypatch.setattr(
        sql_engine_mod,
        "execute_safe_sql",
        lambda db_conn, sql_text, max_rows=100: {"columns": ["cnt"], "rows": [{"cnt": 42}], "row_count": 1},
    )

    res = HybridAgentOrchestrator().run(
        query="How many orders?",
        tenant_id=northstar.id,
        db=isolated_db,
        current_user=user,
    )
    assert res.truncated is False
    assert len(res.steps) == 1
    assert captured["db_id"] == pg_conn.id
    assert captured["question"] == "Count orders"






