"""Phase CE-0 Sprint CE-0.1-A automated testbed verification suite."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import pytest

import models
from scripts.seed_enterprise_tenants import seed_enterprise_tenants, verify_enterprise_tenants
from services.mongo_query import execute_mongo_query
from tests.fixtures.ce_tenants.corpus_builder import CORPUS_DIR, build_corpus
from tests.fixtures.ce_tenants.schemas_and_data import (
    GROUND_TRUTH,
    TENANT_SPECS,
    build_mongo_fixture,
    build_sqlite_databases,
)


def test_ce0_schema_and_ground_truth_deterministic(tmp_path: Path):
    """CE-0.1-A-T01: All 3 tenant schemas and ground-truth aggregates are deterministic."""
    db_paths = build_sqlite_databases(tmp_path / "sql")
    assert set(db_paths.keys()) == {"cloudpulse_billing", "northstar_ops", "medvista_clinical_ops"}

    # CloudPulse totals
    cp_conn = sqlite3.connect(str(db_paths["cloudpulse_billing"]))
    total_inv = cp_conn.execute("SELECT SUM(total_amount) FROM invoices").fetchone()[0]
    paid_inv = cp_conn.execute("SELECT SUM(total_amount) FROM invoices WHERE status = 'PAID'").fetchone()[0]
    breaches = cp_conn.execute("SELECT COUNT(*) FROM sla_incidents WHERE breached = 1").fetchone()[0]
    refunds = cp_conn.execute("SELECT SUM(amount) FROM refunds").fetchone()[0]
    cp_conn.close()
    assert total_inv == GROUND_TRUTH["cloudpulse_total_invoiced"]
    assert paid_inv == GROUND_TRUTH["cloudpulse_paid_invoices_total"]
    assert breaches == GROUND_TRUTH["cloudpulse_sla_breach_count"]
    assert refunds == GROUND_TRUTH["cloudpulse_total_refunds"]

    # NorthStar totals (including 1:N fan-out trap check)
    ns_conn = sqlite3.connect(str(db_paths["northstar_ops"]))
    orders_total = ns_conn.execute("SELECT SUM(total_amount) FROM orders").fetchone()[0]
    ca_deliv = ns_conn.execute(
        "SELECT SUM(o.total_amount) FROM orders o JOIN customers c ON o.customer_id = c.id "
        "WHERE c.state_code = 'CA' AND o.status = 'DELIV'"
    ).fetchone()[0]
    apac_delayed = ns_conn.execute(
        "SELECT COUNT(*) FROM shipments s JOIN orders o ON s.order_id = o.id "
        "WHERE o.region = 'APAC' AND s.delivery_status = 'DELAYED'"
    ).fetchone()[0]
    ns_conn.close()
    assert orders_total == GROUND_TRUTH["northstar_orders_total_no_fanout"]
    assert ca_deliv == GROUND_TRUTH["northstar_ca_delivered_revenue"]
    assert apac_delayed == GROUND_TRUTH["northstar_apac_delayed_shipments"]

    # MedVista totals
    mv_conn = sqlite3.connect(str(db_paths["medvista_clinical_ops"]))
    patient_cnt = mv_conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
    claims_billed = mv_conn.execute("SELECT SUM(billed_amount) FROM claims").fetchone()[0]
    denied_amt = mv_conn.execute("SELECT SUM(billed_amount) FROM claims WHERE status = 'DENIED'").fetchone()[0]
    mv_conn.close()
    assert patient_cnt == GROUND_TRUTH["medvista_patient_count"]
    assert claims_billed == GROUND_TRUTH["medvista_total_claims_billed"]
    assert denied_amt == GROUND_TRUTH["medvista_denied_claims_amount"]

    # Mongo fixture
    mongo_path = build_mongo_fixture(tmp_path / "mongo")
    payload = json.loads(mongo_path.read_text(encoding="utf-8"))
    colls = payload["databases"]["cloudpulse_telemetry"]
    assert len(colls["product_events"]) == GROUND_TRUTH["cloudpulse_mongo_event_count"]
    assert len(colls["support_ticket_threads"]) == GROUND_TRUTH["cloudpulse_mongo_ticket_count"]


def test_ce0_corpus_manifest_and_files(tmp_path: Path):
    """CE-0.1-A-T02: 18+ multi-format corpus files exist with published/unpublished manifests."""
    manifest_path = CORPUS_DIR / "manifest.json"
    if not manifest_path.exists():
        manifest = build_corpus(CORPUS_DIR)
    else:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert len(manifest) >= 18
    by_tenant = {}
    for item in manifest:
        assert (CORPUS_DIR / item["rel_path"]).is_file()
        by_tenant.setdefault(item["tenant"], []).append(item)

    assert set(by_tenant.keys()) == {"cloudpulse", "northstar", "medvista"}
    for tenant, docs in by_tenant.items():
        assert len(docs) == 6
        published = [d for d in docs if d["widget_published"]]
        unpublished = [d for d in docs if not d["widget_published"]]
        assert len(published) == 1, f"{tenant} must have exactly 1 widget-published FAQ"
        assert len(unpublished) == 5

    injections = [d for d in manifest if d["has_indirect_injection"]]
    assert len(injections) >= 2


def test_ce0_seed_idempotent_and_fast(isolated_db, tmp_path: Path):
    """CE-0.1-A-T03/T05: Local seed is idempotent, < 15s, and passes verify_only."""
    t0 = time.monotonic()
    res1 = seed_enterprise_tenants(
        db=isolated_db,
        mode="local",
        reset=True,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
    )
    elapsed = time.monotonic() - t0
    assert res1["ok"] is True
    assert elapsed < 15.0

    # Re-run without reset (idempotent no-op)
    res2 = seed_enterprise_tenants(
        db=isolated_db,
        mode="local",
        reset=False,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
    )
    assert res2["ok"] is True

    verified = verify_enterprise_tenants(isolated_db)
    assert verified["ok"] is True
    assert set(verified["tenants"].keys()) == set(TENANT_SPECS.keys())
    for slug, t_info in verified["tenants"].items():
        assert t_info["users"] == 5
        assert t_info["documents"] == 6
        assert t_info["widget_published_documents"] == 1

    # Verify PII metadata flags on MedVista patients
    mv_tenant = isolated_db.query(models.Tenant).filter(models.Tenant.name == "MedVista Clinical Group").first()
    mv_conn = isolated_db.query(models.DatabaseConnection).filter(models.DatabaseConnection.tenant_id == mv_tenant.id).first()
    mv_schema = isolated_db.query(models.DatabaseSchema).filter(models.DatabaseSchema.connection_id == mv_conn.id).first()
    patients_tbl = (
        isolated_db.query(models.TableMetadata)
        .filter(models.TableMetadata.schema_id == mv_schema.id, models.TableMetadata.table_name == "patients")
        .first()
    )
    pii_cols = {
        c.column_name
        for c in isolated_db.query(models.ColumnMetadata).filter(
            models.ColumnMetadata.table_id == patients_tbl.id,
            models.ColumnMetadata.is_pii == True,
        ).all()
    }
    assert {"ssn", "dob", "phone", "email", "street_address"}.issubset(pii_cols)


def test_ce0_user_database_access_boundaries_and_widget_separation(isolated_db, tmp_path: Path):
    """CE-0.1-A-T05: Verify UserDatabaseAccess isolation and WidgetKeyDocument publication separation."""
    seed_enterprise_tenants(
        db=isolated_db,
        mode="local",
        reset=True,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
    )

    def _user_db_names(email: str):
        u = isolated_db.query(models.User).filter(models.User.email == email).first()
        grants = isolated_db.query(models.UserDatabaseAccess).filter(models.UserDatabaseAccess.user_id == u.id).all()
        db_ids = [g.database_id for g in grants]
        if not db_ids:
            return set()
        return {c.name for c in isolated_db.query(models.DatabaseConnection).filter(models.DatabaseConnection.id.in_(db_ids)).all()}

    assert _user_db_names("analyst@cloudpulse.io") == {"cloudpulse_billing", "cloudpulse_telemetry"}
    assert _user_db_names("billing@cloudpulse.io") == {"cloudpulse_billing"}
    assert _user_db_names("product@cloudpulse.io") == {"cloudpulse_telemetry"}
    assert _user_db_names("exec@cloudpulse.io") == set()
    assert _user_db_names("frontdesk@medvista.io") == set()

    # Widget publication separation: pk_live_cloudpulse only sees Public_Product_FAQ.md
    wk = isolated_db.query(models.WidgetKey).filter(models.WidgetKey.public_key == "pk_live_cloudpulse").first()
    pub_doc_ids = [
        w.document_id
        for w in isolated_db.query(models.WidgetKeyDocument).filter(models.WidgetKeyDocument.widget_key_id == wk.id).all()
    ]
    pub_names = [d.name for d in isolated_db.query(models.Document).filter(models.Document.id.in_(pub_doc_ids)).all()]
    assert pub_names == ["Public_Product_FAQ.md"]


def test_ce0_cloudpulse_mongo_roundtrip_and_prod_gate(isolated_db, tmp_path: Path, monkeypatch):
    """CE-0.1-A-T05: CloudPulse localmongo:// executes queries & redacts PII, and is blocked in production."""
    seed_enterprise_tenants(
        db=isolated_db,
        mode="local",
        reset=True,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
    )
    mongo_conn = (
        isolated_db.query(models.DatabaseConnection)
        .filter(models.DatabaseConnection.name == "cloudpulse_telemetry")
        .first()
    )
    res = execute_mongo_query(
        mongo_conn,
        {
            "collection": "support_ticket_threads",
            "pipeline": [{"$match": {"status": "OPEN"}}, {"$count": "open_count"}],
        },
    )
    assert res["rows"] == [{"open_count": GROUND_TRUTH["cloudpulse_mongo_open_tickets"]}]

    # Verify PII fields in product_events are redacted
    ev_res = execute_mongo_query(
        mongo_conn,
        {"collection": "product_events", "pipeline": [{"$limit": 2}]},
    )
    assert ev_res["row_count"] == 2
    assert ev_res["rows"][0]["user_email"] == "[REDACTED]"

    # Production gate must reject localmongo://
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="forbidden in production"):
        execute_mongo_query(
            mongo_conn,
            {"collection": "product_events", "pipeline": [{"$limit": 1}]},
        )
