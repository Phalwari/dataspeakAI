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
