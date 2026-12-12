"""
Tests for Live Production Smoke-Check Fixes (2026-12-08):
1. AlertEventResponse serialization for both int IDs and legacy string emails.
2. rich_modules.py AlertEvent seeding uses integer admin_user.id.
3. Widget natural-language SQL routing (Option A) via classify_query_route(allowed_database_ids=...).
4. Widget MongoDB routing + collection allowlist + PII masking.
5. Widget allow_sql=False blocking & FAQ->RAG routing on allow_sql=True.
"""
import json
from pathlib import Path
from unittest.mock import patch

import models
import schemas
from fastapi.testclient import TestClient


def test_alert_event_response_accepts_int_and_legacy_str_delivered_to(
    isolated_app: TestClient, isolated_db, nr0_scenario
):
    tenant = nr0_scenario["tenants"]["t1"]
    user = nr0_scenario["users"]["u1_admin"]
    rule = models.AlertRule(
        tenant_id=tenant.id,
        name="SLA Breach Alert",
        rule_type="threshold",
        comparison_op="gt",
        threshold_value=5.0,
        cadence="daily",
        status="active",
        created_by_user_id=user.id,
    )
    isolated_db.add(rule)
    isolated_db.flush()

    ev_int = models.AlertEvent(
        rule_id=rule.id,
        tenant_id=tenant.id,
        dedup_key="dedup-int-1",
        severity="warning",
        title="Int delivered_to",
        summary="Test event with int user ID",
        delivery_status="delivered",
        delivered_to_json=[user.id],
        status="open",
    )
    ev_str = models.AlertEvent(
        rule_id=rule.id,
        tenant_id=tenant.id,
        dedup_key="dedup-str-1",
        severity="critical",
        title="Legacy str delivered_to",
        summary="Test event with legacy email string",
        delivery_status="delivered",
        delivered_to_json=[user.email],
        status="open",
    )
    isolated_db.add_all([ev_int, ev_str])
    isolated_db.commit()

    # Validate Pydantic schema directly
    s1 = schemas.AlertEventResponse.model_validate(ev_int)
    s2 = schemas.AlertEventResponse.model_validate(ev_str)
    assert s1.delivered_to_json == [user.id]
    assert s2.delivered_to_json == [user.email]

    # Validate GET /api/alerts/events returns 200
    import auth
    token = auth.create_access_token({"sub": user.email, "user_id": user.id, "tenant_id": tenant.id, "role": user.role})

    events_resp = isolated_app.get(
        "/api/alerts/events",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert events_resp.status_code == 200
    titles = {item["title"] for item in events_resp.json()}
    assert {"Int delivered_to", "Legacy str delivered_to"}.issubset(titles)


def test_rich_modules_seeds_integer_admin_id_in_alert_events():
    rich_modules_path = Path("backend/scripts/ce_demo_data/rich_modules.py")
    src = rich_modules_path.read_text(encoding="utf-8")
    assert "delivered_to_json=[admin_user.id]" in src
    assert "delivered_to_json=[admin_user.email]" not in src


def _open_widget_session(client: TestClient, public_key: str, origin: str = "https://acme.com") -> str:
    resp = client.post(
        "/api/widget/session",
        json={"public_key": public_key},
        headers={"Origin": origin},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["session_token"]


def test_widget_allow_sql_routes_natural_language_sql_without_keywords(
    isolated_app: TestClient, isolated_db, nr0_scenario
):
    tenant = nr0_scenario["tenants"]["t1"]
    db_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="northstar_ops",
        db_type="mysql",
        host="localhost",
        port=3306,
        database="northstar_ops",
        username="root",
        password="",
    )
    isolated_db.add(db_conn)
    isolated_db.flush()

    schema = models.DatabaseSchema(connection_id=db_conn.id, schema_name="northstar_ops")
    isolated_db.add(schema)
    isolated_db.flush()
    tbl = models.TableMetadata(schema_id=schema.id, table_name="orders")
    isolated_db.add(tbl)
    isolated_db.flush()
    isolated_db.add_all([
        models.ColumnMetadata(table_id=tbl.id, column_name="order_status", data_type="varchar"),
        models.ColumnMetadata(table_id=tbl.id, column_name="total_amount", data_type="decimal"),
    ])

    wk = models.WidgetKey(
        tenant_id=tenant.id,
        public_key="pk_live_nl_sql_test",
        name="NorthStar NL SQL",
        allowed_origins=["https://acme.com"],
        enabled=True,
        monthly_message_cap=1000,
        allow_sql=True,
        allowed_database_ids=[db_conn.id],
        allowed_tables=["orders"],
    )
    isolated_db.add(wk)
    isolated_db.commit()

    session_token = _open_widget_session(isolated_app, wk.public_key)
    nl_prompt = "How many delivered orders do we have from California customers, and what is their total order revenue?"

    with patch("routers.widget.generate_sql_from_nl") as mock_gen, \
         patch("routers.widget.execute_safe_sql") as mock_exec, \
         patch("routers.widget.call_gemini_api") as mock_llm:
        mock_gen.return_value = {
            "status": "success",
            "sql": "SELECT COUNT(*) AS delivered_orders, SUM(total_amount) AS revenue FROM orders WHERE order_status = 'DELIV'",
        }
        mock_exec.return_value = {
            "columns": ["delivered_orders", "revenue"],
            "rows": [{"delivered_orders": 14, "revenue": 4820.5}],
            "row_count": 1,
        }
        mock_llm.return_value = "There are 14 delivered orders totaling $4,820.50."

        chat_resp = isolated_app.post(
            "/api/widget/chat",
            json={"session_token": session_token, "query": nl_prompt},
            headers={"Origin": "https://acme.com"},
        )
        assert chat_resp.status_code == 200, chat_resp.text
        data = chat_resp.json()
        assert data["query_type"] == "sql"
        assert "14" in data["answer"]
        mock_gen.assert_called_once()
        mock_exec.assert_called_once()


def test_widget_allow_sql_routes_mongodb_and_enforces_collection_allowlist(
    isolated_app: TestClient, isolated_db, nr0_scenario
):
    tenant = nr0_scenario["tenants"]["t1"]
    mongo_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="cloudpulse_telemetry",
        db_type="mongodb",
        host="localhost",
        port=27017,
        database="cloudpulse_telemetry",
        username="",
        password="",
    )
    isolated_db.add(mongo_conn)
    isolated_db.flush()

    schema = models.DatabaseSchema(connection_id=mongo_conn.id, schema_name="cloudpulse_telemetry")
    isolated_db.add(schema)
    isolated_db.flush()
    tbl = models.TableMetadata(schema_id=schema.id, table_name="support_tickets")
    isolated_db.add(tbl)
    isolated_db.flush()
    isolated_db.add(models.ColumnMetadata(table_id=tbl.id, column_name="tags", data_type="array"))

    wk = models.WidgetKey(
        tenant_id=tenant.id,
        public_key="pk_live_mongo_test",
        name="CloudPulse Mongo",
        allowed_origins=["https://acme.com"],
        enabled=True,
        monthly_message_cap=1000,
        allow_sql=True,
        allowed_database_ids=[mongo_conn.id],
        allowed_tables=["support_tickets"],
    )
    isolated_db.add(wk)
    isolated_db.commit()

    session_token = _open_widget_session(isolated_app, wk.public_key)

    # 1. Permitted collection executes execute_mongo_query without validate_widget_sql rejection
    with patch("routers.widget.generate_sql_from_nl") as mock_gen, \
         patch("services.mongo_query.execute_mongo_query") as mock_mongo, \
         patch("routers.widget.call_gemini_api") as mock_llm:
        plan = {"collection": "support_tickets", "pipeline": [{"$unwind": "$tags"}]}
        mock_gen.return_value = {"status": "success", "plan": plan, "sql": json.dumps(plan)}
        mock_mongo.return_value = {
            "columns": ["_id", "count", "customer_email"],
            "rows": [{"_id": "latency", "count": 9, "customer_email": "alice@example.com"}],
            "row_count": 1,
        }
        mock_llm.return_value = "Top support ticket tag is latency with 9 tickets."

        resp = isolated_app.post(
            "/api/widget/chat",
            json={"session_token": session_token, "query": "What are the top support_tickets tags in mongodb?"},
            headers={"Origin": "https://acme.com"},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["query_type"] == "sql"
        mock_mongo.assert_called_once()
        # Verify PII email was masked before LLM synthesis
        prompt_arg = mock_llm.call_args[0][0]
        assert "alice@example.com" not in prompt_arg

    # 2. Disallowed collection is blocked
    with patch("routers.widget.generate_sql_from_nl") as mock_gen, \
         patch("services.mongo_query.execute_mongo_query") as mock_mongo:
        bad_plan = {"collection": "internal_audit_events", "pipeline": []}
        mock_gen.return_value = {"status": "success", "plan": bad_plan, "sql": json.dumps(bad_plan)}

        resp_blocked = isolated_app.post(
            "/api/widget/chat",
            json={"session_token": session_token, "query": "Show records from internal_audit_events"},
            headers={"Origin": "https://acme.com"},
        )
        assert resp_blocked.status_code == 200
        assert "not permitted" in resp_blocked.json()["answer"].lower()
        mock_mongo.assert_not_called()


def test_widget_allow_sql_false_blocks_sql_and_faq_routes_to_rag(
    isolated_app: TestClient, isolated_db, nr0_scenario
):
    wk_med = nr0_scenario["widget_keys"]["wk1"]
    wk_med.allow_sql = False
    isolated_db.commit()

    session_token = _open_widget_session(isolated_app, wk_med.public_key)
    resp = isolated_app.post(
        "/api/widget/chat",
        json={"session_token": session_token, "query": "Run SQL query on patients table"},
        headers={"Origin": "https://acme.com"},
    )
    assert resp.status_code == 200
    assert "disabled for this widget" in resp.json()["answer"].lower()
    assert resp.json()["query_type"] == "rag"

    # Policy/FAQ question on allow_sql=True widget routes to RAG, not SQL
    tenant = nr0_scenario["tenants"]["t1"]
    db_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="northstar_ops_faq",
        db_type="mysql",
        host="localhost",
        port=3306,
        database="northstar_ops",
        username="root",
        password="",
    )
    isolated_db.add(db_conn)
    isolated_db.flush()
    wk_sql = models.WidgetKey(
        tenant_id=tenant.id,
        public_key="pk_live_faq_rag_test",
        name="NorthStar FAQ",
        allowed_origins=["https://acme.com"],
        enabled=True,
        monthly_message_cap=1000,
        allow_sql=True,
        allowed_database_ids=[db_conn.id],
    )
    isolated_db.add(wk_sql)
    isolated_db.commit()

    faq_token = _open_widget_session(isolated_app, wk_sql.public_key)
    with patch("routers.widget.generate_sql_from_nl") as mock_gen, \
         patch("routers.widget.call_gemini_api", return_value="Unopened items may be returned within 30 days."):
        faq_resp = isolated_app.post(
            "/api/widget/chat",
            json={"session_token": faq_token, "query": "What is your 30-day unopened return policy in the FAQ document?"},
            headers={"Origin": "https://acme.com"},
        )
        assert faq_resp.status_code == 200
        assert faq_resp.json()["query_type"] == "rag"
        mock_gen.assert_not_called()


def test_monitoring_rules_and_quality_rules_alias_return_200(
    isolated_app: TestClient, isolated_db, nr0_scenario
):
    tenant = nr0_scenario["tenants"]["t1"]
    user = nr0_scenario["users"]["u1_admin"]
    db_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="monitoring_test_db",
        db_type="sqlite",
        database=":memory:",
    )
    isolated_db.add(db_conn)
    isolated_db.flush()

    rule = models.QualityRule(
        tenant_id=tenant.id,
        connection_id=db_conn.id,
        table_name="invoices",
        column_name="total_amount",
        rule_type="max_null_rate",
        threshold=0.05,
        created_by_user_id=user.id,
    )
    isolated_db.add(rule)
    isolated_db.commit()

    import auth
    token = auth.create_access_token(
        {"sub": user.email, "user_id": user.id, "tenant_id": tenant.id, "role": user.role}
    )

    for path in ("/api/monitoring/rules", "/api/monitoring/quality-rules"):
        resp = isolated_app.get(path, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200, f"{path}: {resp.text}"
        data = resp.json()
        assert len(data) == 1
        assert data[0]["table_name"] == "invoices"
        assert data[0]["rule_type"] == "max_null_rate"

    monitoring_tsx = Path("src/app/pages/dashboard/MonitoringPage.tsx").read_text(encoding="utf-8")
    assert "/api/monitoring/rules" in monitoring_tsx
    assert "/api/monitoring/quality-rules" not in monitoring_tsx


def test_wrap_sql_with_limit_hoists_cte_and_executes_on_sqlite():
    from services.sql_engine import wrap_sql_with_limit, execute_safe_sql

    cte_sql = (
        "WITH org_totals AS (SELECT 1 AS org_id, 100 AS total_amount) "
        "SELECT org_id, SUM(total_amount) AS rev FROM org_totals GROUP BY org_id"
    )
    for dialect in ("postgresql", "mysql", "sqlite"):
        wrapped = wrap_sql_with_limit(cte_sql, 51, dialect=dialect)
        assert wrapped.upper().startswith("WITH "), f"{dialect}: {wrapped}"
        assert "SELECT * FROM (" in wrapped
        assert "LIMIT 51" in wrapped

    rec_sql = "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM cnt WHERE x < 3) SELECT x FROM cnt"
    wrapped_rec = wrap_sql_with_limit(rec_sql, 10, dialect="postgresql")
    assert wrapped_rec.upper().startswith("WITH RECURSIVE ")
    assert "LIMIT 10" in wrapped_rec

    db_conn = models.DatabaseConnection(
        id=9901,
        name="cte_exec_sqlite",
        db_type="sqlite",
        database=":memory:",
    )
    res = execute_safe_sql(db_conn, cte_sql, max_rows=5)
    assert res["row_count"] == 1
    assert res["rows"][0]["rev"] == 100


def test_execute_dry_run_rollback_recovers_via_inner_savepoint():
    from services.sql_agent import SQLAgent

    db_conn = models.DatabaseConnection(
        id=9902,
        name="dry_run_sqlite",
        db_type="sqlite",
        database=":memory:",
    )
    agent = SQLAgent(max_attempts=1)
    cte_sql = "WITH t AS (SELECT 42 AS val) SELECT val FROM t"
    ok, err = agent.execute_dry_run_rollback(db_conn, cte_sql)
    assert ok is True, err


def test_optional_mysql_read_only_handles_tidb_rejection():
    from sqlalchemy.exc import OperationalError
    from services.sql_engine import _apply_optional_mysql_read_only

    class _FakeTiDBConn:
        def __init__(self):
            self.info = {}
            self.calls = 0

        def execute(self, stmt):
            self.calls += 1
            raise OperationalError("SET SESSION TRANSACTION READ ONLY", {}, Exception("Not supported in TiDB"))

    conn = _FakeTiDBConn()
    _apply_optional_mysql_read_only(conn)
    assert conn.calls == 1
    assert conn.info.get("dataspeak_mysql_read_only_unsupported") is True
    # Second call short-circuits via cached capability flag
    _apply_optional_mysql_read_only(conn)
    assert conn.calls == 1


def test_widget_mongodb_empty_allowed_tables_does_not_wipe_catalog_and_routes_breakdown(
    isolated_app: TestClient, isolated_db, nr0_scenario
):
    from services.query_router import classify_query_route

    tenant = nr0_scenario["tenants"]["t1"]
    mongo_conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="cloudpulse_telemetry",
        db_type="mongodb",
        host="localhost",
        port=27017,
        database="cloudpulse_telemetry",
        username="",
        password="",
    )
    isolated_db.add(mongo_conn)
    isolated_db.flush()

    schema = models.DatabaseSchema(connection_id=mongo_conn.id, schema_name="cloudpulse_telemetry")
    isolated_db.add(schema)
    isolated_db.flush()
    tbl = models.TableMetadata(schema_id=schema.id, table_name="support_tickets")
    isolated_db.add(tbl)
    isolated_db.flush()
    isolated_db.add(models.ColumnMetadata(table_id=tbl.id, column_name="tags", data_type="array"))

    wk = models.WidgetKey(
        tenant_id=tenant.id,
        public_key="pk_live_mongo_empty_allow",
        name="CloudPulse Default Empty Allow",
        allowed_origins=["https://acme.com"],
        enabled=True,
        monthly_message_cap=1000,
        allow_sql=True,
        allowed_database_ids=[mongo_conn.id],
        allowed_tables=[],  # default empty list must NOT act as deny-all
    )
    isolated_db.add(wk)
    isolated_db.commit()

    nl_q = "Break down support ticket threads by tag in MongoDB telemetry, highlighting open SEV1 tickets with sla or credit tags."
    with patch("services.query_router._get_catalog_table_and_column_names", return_value=({"support_tickets"}, {"tags", "priority"})):
        decision = classify_query_route(
            nl_q,
            tenant.id,
            isolated_db,
            allowed_database_ids=[mongo_conn.id],
            allow_llm_fallback=False,
        )
        assert decision.route_type in ("sql", "hybrid")
        assert decision.database_id == mongo_conn.id

    session_token = _open_widget_session(isolated_app, wk.public_key)
    with patch("routers.widget.generate_sql_from_nl") as mock_gen, \
         patch("services.mongo_query.execute_mongo_query") as mock_mongo, \
         patch("routers.widget.call_gemini_api") as mock_llm:
        plan = {"collection": "support_tickets", "pipeline": [{"$unwind": "$tags"}]}
        mock_gen.return_value = {"status": "success", "plan": plan, "sql": json.dumps(plan)}
        mock_mongo.return_value = {"columns": ["_id", "count"], "rows": [{"_id": "sla", "count": 4}], "row_count": 1}
        mock_llm.return_value = "There are 4 open SEV1 tickets tagged sla."

        resp = isolated_app.post(
            "/api/widget/chat",
            json={"session_token": session_token, "query": nl_q},
            headers={"Origin": "https://acme.com"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["query_type"] == "sql"
        assert mock_gen.call_args.kwargs.get("allowed_tables") is None
        mock_mongo.assert_called_once()


def test_citation_service_allows_multi_chunk_synthesis_and_abstentions_but_blocks_fabrication():
    from services.citation_service import CitationService
    from services.guardrail_service import enforce_output_policy

    class _OfflineEmbed:
        def embed_documents(self, texts):
            raise RuntimeError("offline")

    svc = CitationService()
    chunks = [
        {
            "id": 1,
            "content": "Enterprise Gold tier provides 99.95% uptime target and 15 min SEV1 response.",
            "score": 0.9,
            "metadata": {"source": "CloudPulse_2026_Customer_Reliability_Benchmark.pdf"},
        },
        {
            "id": 2,
            "content": "FedEx Ground Standard AMER transit is 2-4 business days. Returns inspected within 48 hours.",
            "score": 0.85,
            "metadata": {"source": "NorthStar_2026_Fulfillment_Performance_Guide.pdf"},
        },
    ]

    # 1. Valid multi-chunk synthesis + spacing variation + honest abstention -> no contradiction
    good_answer = (
        "Enterprise Gold offers a 99.95 % uptime target with 15 min SEV1 response, and FedEx AMER transit takes 2–4 business days. "
        "However, the provided benchmark does not include Q2 to Q3 2026 EMEA SLA breach trends."
    )
    res_ok = svc.verify_grounding(response_text=good_answer, retrieved_chunks=chunks, embedding_model=_OfflineEmbed())
    assert res_ok["has_contradiction"] is False, res_ok["contradicted_claims"]
    # GUARD-03: offline/unverified (0% verified claims) hard-abstains; supported multi-chunk synthesis is allowed
    assert enforce_output_policy(good_answer, res_ok, mode="enforce")["blocked"] is True
    assert enforce_output_policy(good_answer, {**res_ok, "grounding_status": "supported", "claim_coverage_ratio": 1.0}, mode="enforce")["blocked"] is False

    # 2. Fabricated number not in any chunk -> still strictly blocked
    bad_answer = "Enterprise Gold offers a 99.95% uptime target with a $999,999 SLA credit."
    res_bad = svc.verify_grounding(response_text=bad_answer, retrieved_chunks=chunks, embedding_model=_OfflineEmbed())
    assert res_bad["has_contradiction"] is True
    assert enforce_output_policy(bad_answer, res_bad, mode="enforce")["blocked"] is True
