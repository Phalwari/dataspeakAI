import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import Base  # noqa: E402


def _make_db(tmp_path: Path):
    db_path = tmp_path / "fe5_e2e.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine, Session


def test_run_expansion_evals_offline_gate_and_cwd_independence(tmp_path, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("CONNECTORS_SHOPIFY_ENABLED", "true")
    monkeypatch.setenv("VOICE_AGENT_ENABLED", "true")
    monkeypatch.setenv("KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED", "true")
    monkeypatch.setenv("SUPERADMIN_WRITE_ACTIONS_ENABLED", "true")

    # Verify CWD independence (chdir BEFORE importing run_expansion_evals)
    monkeypatch.chdir(BACKEND_DIR)
    from scripts.run_expansion_evals import evaluate_expansion_gates, run_ci_offline
    _, Session = _make_db(tmp_path)
    with Session() as db:
        summary = run_ci_offline(db)

    assert summary["tier"] == "ci-offline"
    assert summary["total_cases"] >= 40
    assert summary["gate_failures"] == []

    # Verify fail-closed behavior when a Section 10 gate drops below threshold
    bad_summary = dict(summary)
    bad_summary["metrics"] = dict(summary["metrics"])
    bad_summary["metrics"]["superadmin_rbac_block_rate"] = 0.5
    failures = evaluate_expansion_gates(bad_summary, tier="ci-offline")
    assert len(failures) >= 1


def test_concurrent_three_tenant_isolation_and_selective_suspension(tmp_path, monkeypatch):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timezone

    from fastapi import HTTPException

    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("CONNECTORS_SHOPIFY_ENABLED", "true")
    monkeypatch.setenv("VOICE_AGENT_ENABLED", "true")
    monkeypatch.setenv("KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED", "true")

    import models
    from dependencies import assert_tenant_active
    from scripts.seed_enterprise_tenants import seed_enterprise_tenants
    from services import knowledge_gap_service
    from services.connectors.shopify_connector import ShopifyConnector
    from services.voice.providers import CascadedZeroCostVoiceProvider, VoiceProviderRouter

    _, Session = _make_db(tmp_path)
    with Session() as db:
        seed_res = seed_enterprise_tenants(
            db=db,
            mode="local",
            reset=True,
            data_dir=tmp_path / "data",
            vector_store_dir=str(tmp_path / "vector_store"),
            skip_embeddings=True,
            profile="rich",
        )
        assert seed_res["ok"] is True

        cp = db.query(models.Tenant).filter(models.Tenant.name == "CloudPulse B2B SaaS").first()
        ns = db.query(models.Tenant).filter(models.Tenant.name == "NorthStar Commerce").first()
        mv = db.query(models.Tenant).filter(models.Tenant.name == "MedVista Clinical Group").first()
        ns_inst = db.query(models.ConnectorInstallation).filter(models.ConnectorInstallation.tenant_id == ns.id).first()
        assert cp is not None and ns is not None and mv is not None and ns_inst is not None

        # Suspend CloudPulse mid-run; NorthStar & MedVista remain active
        cp.status = "suspended"
        cp.suspended_at = datetime.now(timezone.utc)
        db.commit()
        cp_id, ns_id, mv_id, ns_inst_id = cp.id, ns.id, mv.id, ns_inst.id

    def _run_northstar():
        with Session() as s:
            assert_tenant_active(s, ns_id)
            conn = ShopifyConnector(shop_domain="northstar.myshopify.com", tenant_id=ns_id, installation_id=ns_inst_id)
            tools = conn.get_agent_tools()
            order = tools["lookup_order"](order_number="1001", verifier="alice@northstar.example")
            stock = tools["check_product_stock"](query="Trail Backpack")
            return order.ok and stock.ok and "1001" in str(order.data)

    def _run_medvista():
        with Session() as s:
            assert_tenant_active(s, mv_id)
            mv_settings = (
                s.query(models.TenantSettings)
                .filter(models.TenantSettings.tenant_id == mv_id)
                .first()
            )
            assert mv_settings is not None and mv_settings.strict_privacy_mode is True
            prov = asyncio.run(
                VoiceProviderRouter().open_session(
                    tenant_id=mv_id,
                    strict_privacy_mode=bool(mv_settings.strict_privacy_mode),
                    system_prompt="Clinical intake",
                    tools=[],
                    voice_name="en-US-JennyNeural",
                )
            )
            gap = knowledge_gap_service.capture_knowledge_gap(
                s, mv_id, "Can patient.x@medvista.example SSN 123-45-6789 get labs?", "voice", "abstained"
            )
            s.commit()
            return (
                isinstance(prov, CascadedZeroCostVoiceProvider)
                and gap is not None
                and "patient.x@medvista.example" not in gap.scrubbed_question
                and "123-45-6789" not in gap.scrubbed_question
            )

    def _run_cloudpulse_suspended():
        with Session() as s:
            try:
                assert_tenant_active(s, cp_id)
                return False
            except HTTPException as exc:
                return exc.status_code == 403 and exc.detail.get("code") == "TENANT_SUSPENDED"

    with ThreadPoolExecutor(max_workers=3) as pool:
        f_ns = pool.submit(_run_northstar)
        f_mv = pool.submit(_run_medvista)
        f_cp = pool.submit(_run_cloudpulse_suspended)
        assert f_ns.result(timeout=15) is True
        assert f_mv.result(timeout=15) is True
        assert f_cp.result(timeout=15) is True

    # Verify zero cross-tenant KnowledgeGap bleed
    with Session() as db:
        ns_gaps = db.query(models.KnowledgeGap).filter(models.KnowledgeGap.tenant_id == ns_id).all()
        assert all("medvista" not in g.scrubbed_question.lower() for g in ns_gaps)
