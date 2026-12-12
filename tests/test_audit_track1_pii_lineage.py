"""Tests for Track 1 SQL-02 & SQL-06 remediation:
1. SQL AST PII lineage tracking across aliases and function transforms.
2. Narrowed `credit` regex so SLA credit columns are not falsely redacted while card numbers are.
3. Egress masking of aliased PII columns alongside unredacted SLA credit metrics.
4. MongoDB value-level redaction of embedded PII, /api/query RBAC & display masking,
   and validate_read_only_sql blocking system catalogs.
"""
from unittest.mock import MagicMock, patch

import models
from fastapi.testclient import TestClient


def test_extract_pii_output_columns_tracks_aliases_and_transforms():
    from services.pii_service import extract_pii_output_columns

    sql = (
        "SELECT full_name AS person_label, "
        "REPLACE(ssn, '-', '') AS raw_code, "
        "COUNT(*) AS sla_credit_count "
        "FROM patients"
    )
    flagged = extract_pii_output_columns(sql, known_pii_columns={"full_name", "ssn"})
    assert "person_label" in flagged
    assert "raw_code" in flagged
    assert "sla_credit_count" not in flagged

    cte_star_sql = "WITH c AS (SELECT REPLACE(ssn, '-', '') AS raw_code FROM patients) SELECT * FROM c"
    cte_flagged = extract_pii_output_columns(cte_star_sql, known_pii_columns={"ssn"})
    assert "raw_code" in cte_flagged


def test_sla_credit_not_redacted_while_credit_card_is():
    from services.pii_service import is_pii_field_name

    assert is_pii_field_name("sla_credit_refund_count") is False
    assert is_pii_field_name("total_sla_credit_amount") is False
    assert is_pii_field_name("credit_card_number") is True
    assert is_pii_field_name("card_number") is True


def test_aliased_pii_masked_alongside_unredacted_sla_credit():
    from services.pii_service import mask_for_llm_egress

    rows = [{"person_label": "John Doe", "raw_code": "123456789", "sla_credit_count": 23}]
    masked = mask_for_llm_egress(rows, pii_columns={"person_label", "raw_code"})
    assert masked[0]["person_label"] == "[REDACTED]"
    assert masked[0]["raw_code"] == "[REDACTED]"
    assert masked[0]["sla_credit_count"] == 23


def test_mongo_redacts_embedded_pii_values_and_query_endpoint_enforces_rbac(
    isolated_app: TestClient, isolated_db, nr0_scenario
):
    from services import mongo_query
    from services.sql_engine import validate_read_only_sql

    # 1. validate_read_only_sql blocks system catalogs
    for sys_sql in [
        "SELECT name FROM sqlite_master WHERE type='table'",
        "SELECT table_name FROM information_schema.tables",
        "SELECT relname FROM pg_catalog.pg_class",
    ]:
        ok, reason = validate_read_only_sql(sys_sql)
        assert ok is False, f"Expected system catalog query to be blocked: {sys_sql}"
        assert "system" in reason.lower() or "catalog" in reason.lower()

    # 2. MongoDB redacts embedded SSN/email values inside non-PII string fields
    fake_cursor = MagicMock()
    fake_cursor.__iter__.return_value = iter([
        {
            "ticket_id": "T-1",
            "notes": "Customer SSN 123-45-6789 reached out from alice@example.com",
            "sla_credit_count": 2,
        }
    ])
    fake_collection = MagicMock()
    fake_collection.aggregate.return_value = fake_cursor
    fake_db = MagicMock()
    fake_db.__getitem__.return_value = fake_collection
    fake_client = MagicMock()

    fake_conn = MagicMock(spec=models.DatabaseConnection)
    fake_conn.id = 999
    fake_conn.tenant_id = 1
    fake_conn.db_type = "mongodb"
    fake_conn.connection_string = "localmongo://test"
    fake_conn.database = "testdb"

    fake_catalog = {
        "tickets": {
            "columns": {
                "ticket_id": ["string"],
                "notes": ["string"],
                "sla_credit_count": ["number"],
            }
        }
    }
    plan_json = '{"collection": "tickets", "pipeline": [{"$limit": 10}]}'
    with (
        patch.object(mongo_query, "get_cached_mongo_catalog", return_value=fake_catalog),
        patch.object(mongo_query, "open_database", return_value=(fake_client, fake_db)),
    ):
        res = mongo_query.execute_mongo_query(fake_conn, plan_json)
    assert res["row_count"] == 1
    notes = res["rows"][0]["notes"]
    assert "123-45-6789" not in notes
    assert "alice@example.com" not in notes
    assert "[REDACTED_SSN]" in notes
    assert "[REDACTED_EMAIL]" in notes
    assert res["rows"][0]["sla_credit_count"] == 2

    # 3. POST /api/query enforces auth.can_execute_queries (403 for Viewer)
    tenant = nr0_scenario["tenants"]["t1"]
    admin_user = nr0_scenario["users"]["u1_admin"]
    db_conn = isolated_db.query(models.DatabaseConnection).filter(
        models.DatabaseConnection.tenant_id == tenant.id
    ).first()
    assert db_conn is not None

    from auth import create_access_token

    viewer_user = models.User(
        tenant_id=tenant.id,
        full_name="Test Viewer",
        email="track1-viewer@example.com",
        hashed_password=admin_user.hashed_password,
        role="Viewer",
        is_verified=True,
    )
    isolated_db.add(viewer_user)
    isolated_db.commit()
    isolated_db.refresh(viewer_user)

    viewer_token = create_access_token({"sub": viewer_user.email, "user_id": viewer_user.id, "tenant_id": tenant.id})
    admin_token = create_access_token({"sub": admin_user.email, "user_id": admin_user.id, "tenant_id": tenant.id})

    viewer_resp = isolated_app.post(
        "/api/query",
        json={"database_id": db_conn.id, "query": "Show all customers"},
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert viewer_resp.status_code == 403

    # 4. POST /api/query masks display rows via mask_for_display (including aliased PII)
    generated_sql = "SELECT full_name AS person_label, COUNT(*) AS sla_credit_count FROM patients"
    fake_exec = {
        "columns": ["person_label", "sla_credit_count"],
        "rows": [{"person_label": "Jane Roe", "sla_credit_count": 7}],
        "row_count": 1,
        "is_truncated": False,
        "execution_time_ms": 1.2,
    }
    with (
        patch("routers.query.sql_engine.generate_sql_from_nl", return_value={"sql": generated_sql, "explanation": "ok"}),
        patch("routers.query.sql_engine.execute_safe_sql", return_value=fake_exec),
        patch("routers.query.get_pii_columns_for_database", return_value={"full_name"}),
    ):
        admin_resp = isolated_app.post(
            "/api/query",
            json={"database_id": db_conn.id, "query": "Show patients"},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
    assert admin_resp.status_code == 200
    body = admin_resp.json()
    assert body["status"] == "success"
    assert body["rows"][0]["person_label"] == "[REDACTED]"
    assert body["rows"][0]["sla_credit_count"] == 7
