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
