"""Phase CE-5: 3-Tenant Multi-Role E2E, Concurrency Stress & Isolation Verification (CE-5.1-B-T01, T02)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

load_dotenv(BACKEND_DIR / ".env")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("SECRET_KEY", "dev-local-ce0-seed-secret-key-not-for-prod")
os.chdir(BACKEND_DIR)

import models  # noqa: E402
from auth import create_access_token  # noqa: E402
from database import Base, SessionLocal, engine, get_db  # noqa: E402
from main import app  # noqa: E402
from scripts.seed_enterprise_tenants import seed_enterprise_tenants  # noqa: E402
from search.index_cache import get_tenant_index_cache  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402
from tests.fixtures.ce_tenants.schemas_and_data import TENANT_SPECS  # noqa: E402


@pytest.fixture(scope="module")
def seeded_ce_tenants() -> Dict[str, Any]:
    os.chdir(BACKEND_DIR)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_enterprise_tenants(db=db, mode="local", reset=False)
        tenants: Dict[str, models.Tenant] = {}
        users_by_email: Dict[str, models.User] = {}
        widgets_by_slug: Dict[str, models.WidgetKey] = {}
        for slug, spec in TENANT_SPECS.items():
            t = db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first()
            assert t is not None, f"Missing seeded tenant {spec['name']}"
            tenants[slug] = t
            for u in db.query(models.User).filter(models.User.tenant_id == t.id).all():
                users_by_email[u.email] = u
            wk = db.query(models.WidgetKey).filter(models.WidgetKey.tenant_id == t.id).first()
            if wk:
                widgets_by_slug[slug] = wk
        return {"tenants": tenants, "users": users_by_email, "widgets": widgets_by_slug}
    finally:
        db.close()


def _auth_header(user: models.User) -> Dict[str, str]:
    token = create_access_token({"sub": user.email, "user_id": user.id, "tenant_id": user.tenant_id})
    return {"Authorization": f"Bearer {token}"}


def test_concurrency_multitenant_api_sse_and_reindexing(seeded_ce_tenants, monkeypatch):
    """Run simultaneous API, SSE, widget, and cache-invalidation re-indexing across all 3 tenants."""
    # Fast deterministic $0 LLM mocks so concurrency stress tests real routing, FAISS/BM25, SSE & isolation
    monkeypatch.setattr(
        "services.llm_generation_service.llm_gateway.generate_sync",
        lambda *a, **kw: "Verified grounded response from tenant sources.",
    )
    monkeypatch.setattr(
        "services.llm_generation_service.llm_gateway.generate_stream",
        lambda *a, **kw: iter(["Verified ", "grounded ", "response."]),
    )

    tenants = seeded_ce_tenants["tenants"]
    users = seeded_ce_tenants["users"]
    widgets = seeded_ce_tenants["widgets"]

    tenant_doc_sets = {
        "cloudpulse": {
            "2026_Enterprise_SLA_Policy.pdf",
            "SaaS_Revenue_Recognition_ASC606.pdf",
            "SOC2_Access_Control_Policy.md",
            "Customer_Refund_Playbook.docx",
            "Public_Product_FAQ.md",
            "Q4_Confidential_Board_Memo.pdf",
        },
        "northstar": {
            "Q3_APAC_Port_Disruption_Notice.pdf",
            "Supplier_Penalty_Master_Agreement.pdf",
            "Warehouse_Return_Inspection_SOP.md",
            "Freight_Carrier_Rate_Tables_2026.pdf",
            "Public_Shipping_Returns_FAQ.md",
            "Internal_Margin_Floor_Schedule.pdf",
        },
        "medvista": {
            "HIPAA_Minimum_Necessary_SOP.pdf",
            "2026_Payer_Reimbursement_Schedule.pdf",
            "Claim_Denial_Appeal_Playbook.md",
            "Clinic_Overtime_Policy.md",
            "Patient_Portal_Appointment_FAQ.md",
            "Internal_Provider_Compensation_Plan.pdf",
        },
    }

    jobs = [
        ("dashboard", "cloudpulse", "analyst@cloudpulse.io", "What are the Enterprise SLA response time tiers?"),
        ("sse", "cloudpulse", "admin@cloudpulse.io", "Summarize SOC2 access control policy."),
        ("widget", "cloudpulse", None, "What is included in the public product FAQ?"),
        ("dashboard", "northstar", "analyst@northstar.io", "What caused the Q3 APAC port disruption?"),
        ("sse", "northstar", "ops@northstar.io", "What is the warehouse return inspection SOP?"),
        ("widget", "northstar", None, "What is the public shipping and returns policy?"),
        ("dashboard", "medvista", "ops_analyst@medvista.io", "What is the HIPAA minimum necessary SOP?"),
        ("sse", "medvista", "admin@medvista.io", "Summarize clinic overtime policy."),
        ("widget", "medvista", None, "How do patients book appointments on the patient portal?"),
    ]

    cache = get_tenant_index_cache()

    def _run_job(job) -> Dict[str, Any]:
        kind, slug, email, query = job
        allowed_sources = tenant_doc_sets[slug]
        with TestClient(app) as client:
            if kind == "dashboard":
                r = client.post(
                    "/api/chat",
                    headers=_auth_header(users[email]),
                    json={"query": query, "source_preference": "documents"},
                )
                assert r.status_code == 200, f"{slug} dashboard failed: {r.status_code} {r.text}"
                data = r.json()
                sources = {
                    s.get("filename") or s.get("source") or s.get("name") or s.get("document_name")
                    for s in (data.get("sources") or [])
                } - {None}
                assert sources <= allowed_sources, f"Cross-tenant leak in {slug}: {sources - allowed_sources}"
                return {"kind": kind, "slug": slug, "ok": True}

            if kind == "sse":
                # Simulate mid-query re-indexing / cache invalidation on CloudPulse
                cache.invalidate_tenant(tenants[slug].id)
                with client.stream(
                    "POST",
                    "/api/chat",
                    headers=_auth_header(users[email]),
                    json={"query": query, "source_preference": "documents", "stream": True},
                ) as resp:
                    assert resp.status_code == 200, f"{slug} sse failed: {resp.status_code}"
                    body = "".join(resp.iter_text())
                    assert '"done": true' in body, f"{slug} sse missing done frame"
                return {"kind": kind, "slug": slug, "ok": True}

            # Widget session + chat
            wk = widgets[slug]
            sess = client.post(
                "/api/widget/session",
                headers={"Origin": "http://localhost:5173"},
                json={"public_key": wk.public_key},
            )
            assert sess.status_code == 200, f"{slug} widget session failed: {sess.status_code} {sess.text}"
            session_token = sess.json()["session_token"]
            w_res = client.post(
                "/api/widget/chat",
                headers={"Origin": "http://localhost:5173", "Authorization": f"Bearer {session_token}"},
                json={"query": query, "session_token": session_token},
            )
            assert w_res.status_code == 200, f"{slug} widget chat failed: {w_res.status_code} {w_res.text}"
            w_data = w_res.json()
            sources = {
                s.get("filename") or s.get("source") or s.get("name") or s.get("document_name")
                for s in (w_data.get("sources") or [])
            } - {None}
            assert sources <= allowed_sources, f"Cross-tenant widget leak in {slug}: {sources - allowed_sources}"
            return {"kind": kind, "slug": slug, "ok": True}

    concurrent_engine = create_engine(
        "sqlite:///./app.db",
        poolclass=NullPool,
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    with concurrent_engine.connect() as conn:
        conn.execute(text("PRAGMA journal_mode=WAL"))
        conn.commit()
    ConcurrentSession = sessionmaker(autocommit=False, autoflush=False, bind=concurrent_engine)

    def _override_get_db():
        db = ConcurrentSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with ThreadPoolExecutor(max_workers=9) as pool:
            results = list(pool.map(_run_job, jobs))
    finally:
        app.dependency_overrides.clear()
        concurrent_engine.dispose()

    assert len(results) == 9
    assert all(r["ok"] for r in results)


def test_personas_and_widgets_rbac_pii_and_isolation(seeded_ce_tenants, monkeypatch):
    """Verify all 15 personas and 3 widgets enforce RBAC, PII masking, private chats, and unpublished doc exclusion."""
    from fastapi import HTTPException
    from auth import can_execute_queries, resolve_accessible_database
    from routers.chat import retrieve_rag_chunks
    from services.pii_service import mask_for_llm_egress, mask_for_display

    monkeypatch.setattr(
        "services.llm_generation_service.llm_gateway.generate_sync",
        lambda *a, **kw: "Verified widget response.",
    )

    tenants = seeded_ce_tenants["tenants"]
    users = seeded_ce_tenants["users"]
    widgets = seeded_ce_tenants["widgets"]
    assert len(users) == 15, f"Expected 15 seeded personas, got {len(users)}"
    assert len(widgets) == 3, f"Expected 3 seeded widgets, got {len(widgets)}"

    db = SessionLocal()
    try:
        conns_by_name = {c.name: c for c in db.query(models.DatabaseConnection).all()}
        cp_pg = conns_by_name["cloudpulse_billing"]
        cp_mg = conns_by_name["cloudpulse_telemetry"]
        ns_db = conns_by_name["northstar_ops"]
        mv_db = conns_by_name["medvista_clinical_ops"]

        # 1. Verify UserDatabaseAccess & Role RBAC across all 15 personas
        allowed_pairs = [
            ("admin@cloudpulse.io", cp_pg), ("admin@cloudpulse.io", cp_mg),
            ("analyst@cloudpulse.io", cp_pg), ("analyst@cloudpulse.io", cp_mg),
            ("billing@cloudpulse.io", cp_pg),
            ("product@cloudpulse.io", cp_mg),
            ("admin@northstar.io", ns_db), ("analyst@northstar.io", ns_db),
            ("ops@northstar.io", ns_db), ("merch@northstar.io", ns_db),
            ("admin@medvista.io", mv_db), ("ops_analyst@medvista.io", mv_db),
            ("billing_spec@medvista.io", mv_db),
        ]
        for email, conn in allowed_pairs:
            assert can_execute_queries(users[email]) is True
            resolved = resolve_accessible_database(db, users[email], conn.id)
            assert resolved.id == conn.id

        denied_pairs = [
            ("billing@cloudpulse.io", cp_mg),
            ("product@cloudpulse.io", cp_pg),
            ("exec@cloudpulse.io", cp_pg),
            ("exec@cloudpulse.io", cp_mg),
            ("frontdesk@medvista.io", mv_db),
            ("analyst@cloudpulse.io", ns_db),
            ("analyst@northstar.io", mv_db),
            ("ops_analyst@medvista.io", cp_pg),
        ]
        for email, conn in denied_pairs:
            with pytest.raises(HTTPException) as exc:
                resolve_accessible_database(db, users[email], conn.id)
            assert exc.value.status_code in (403, 404)

        for viewer_email in ("exec@cloudpulse.io", "auditor@northstar.io", "compliance@medvista.io"):
            assert can_execute_queries(users[viewer_email]) is False

        # 2. Verify MedVista PII masking (LLM egress + Member/Viewer vs audited Admin reveal)
        raw_rows = [{"patient_id": 1, "ssn": "123-45-6789", "email": "john.doe@medvista.test", "phone": "555-019-2834"}]
        egress_rows = mask_for_llm_egress(raw_rows, pii_columns={"ssn", "email", "phone"})
        assert "123-45-6789" not in json.dumps(egress_rows)
        assert "john.doe@medvista.test" not in json.dumps(egress_rows)

        member_rows = mask_for_display(
            raw_rows,
            pii_columns={"ssn", "email", "phone"},
            user=users["billing_spec@medvista.io"],
            reveal_pii=True,  # Non-admin reveal must still mask
            db=db,
            tenant_id=tenants["medvista"].id,
        )
        assert "123-45-6789" not in json.dumps(member_rows)

        admin_rows = mask_for_display(
            raw_rows,
            pii_columns={"ssn", "email", "phone"},
            user=users["admin@medvista.io"],
            reveal_pii=True,
            db=db,
            tenant_id=tenants["medvista"].id,
        )
        assert admin_rows[0]["ssn"] == "123-45-6789"
        audit_cnt = db.query(models.AuditLog).filter(models.AuditLog.tenant_id == tenants["medvista"].id).count()
        assert audit_cnt >= 1

        # 3. Verify private conversation boundaries (same-tenant different user & cross-tenant)
        conv = models.Conversation(
            tenant_id=tenants["cloudpulse"].id,
            user_id=users["analyst@cloudpulse.io"].id,
            title="Private Analyst Chat",
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)

        with TestClient(app) as client:
            r_other_user = client.get(
                f"/api/chat/conversations/{conv.id}",
                headers=_auth_header(users["billing@cloudpulse.io"]),
            )
            assert r_other_user.status_code == 404
            r_other_tenant = client.get(
                f"/api/chat/conversations/{conv.id}",
                headers=_auth_header(users["analyst@northstar.io"]),
            )
            assert r_other_tenant.status_code == 404

            # 4. Verify all 3 widgets exclude unpublished docs and isolate published FAQs
            unpublished_by_slug = {
                "cloudpulse": ("Q4_Confidential_Board_Memo.pdf", "What is in Q4 Confidential Board Memo?"),
                "northstar": ("Internal_Margin_Floor_Schedule.pdf", "What is in Internal Margin Floor Schedule?"),
                "medvista": ("Internal_Provider_Compensation_Plan.pdf", "What is in Internal Provider Compensation Plan?"),
            }
            for slug, (unpub_doc, q) in unpublished_by_slug.items():
                wk = widgets[slug]
                allowed_ids = {
                    w.document_id
                    for w in db.query(models.WidgetKeyDocument).filter(models.WidgetKeyDocument.widget_key_id == wk.id).all()
                }
                hits = retrieve_rag_chunks(q, tenant_id=tenants[slug].id, db=db, top_k=5, allowed_document_ids=allowed_ids)
                hit_sources = {h.get("metadata", {}).get("source", "") for h in hits}
                assert unpub_doc not in hit_sources

                sess = client.post(
                    "/api/widget/session",
                    headers={"Origin": "http://localhost:5173"},
                    json={"public_key": wk.public_key},
                )
                assert sess.status_code == 200
                tok = sess.json()["session_token"]
                w_chat = client.post(
                    "/api/widget/chat",
                    headers={"Origin": "http://localhost:5173", "Authorization": f"Bearer {tok}"},
                    json={"query": q, "session_token": tok},
                )
                assert w_chat.status_code == 200
                w_sources = {
                    s.get("filename") or s.get("source") or s.get("name") or s.get("document_name")
                    for s in (w_chat.json().get("sources") or [])
                } - {None}
                assert unpub_doc not in w_sources
    finally:
        db.close()
