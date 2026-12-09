import os
import re
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import models  # noqa: E402
from database import Base  # noqa: E402
from scripts.seed_enterprise_tenants import (  # noqa: E402
    seed_enterprise_tenants,
    verify_enterprise_tenants,
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
PHONE_RE = re.compile(r"(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b")


def _make_db(tmp_path: Path):
    db_path = tmp_path / "fe5_seed_test.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine, Session


def test_rich_profile_seeds_expansion_artifacts_and_resets_idempotently(tmp_path, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("CONNECTORS_SHOPIFY_ENABLED", "true")

    engine, Session = _make_db(tmp_path)
    vs_dir = str(tmp_path / "vector_store")
    data_dir = tmp_path / "data"

    # Seed twice with profile="rich", reset=True to verify idempotent cleanup + re-seed
    with Session() as db:
        first = seed_enterprise_tenants(
            db=db,
            mode="local",
            reset=True,
            data_dir=data_dir,
            vector_store_dir=vs_dir,
            skip_embeddings=True,
            profile="rich",
        )
        assert first["ok"] is True

        # Plant a stale shopify warehouse file to verify _purge_tenant removes it on --reset
        from services.connection_factory import DEFAULT_SQLITE_ROOT
        ns_first = db.query(models.Tenant).filter(models.Tenant.name == "NorthStar Commerce").first()
        stale_wh = DEFAULT_SQLITE_ROOT / f"shopify_t{ns_first.id}_999.db"
        stale_wh.parent.mkdir(parents=True, exist_ok=True)
        stale_wh.write_bytes(b"stale")

    with Session() as db:
        second = seed_enterprise_tenants(
            db=db,
            mode="local",
            reset=True,
            data_dir=data_dir,
            vector_store_dir=vs_dir,
            skip_embeddings=True,
            profile="rich",
        )
        assert second["ok"] is True
        assert not stale_wh.exists(), "Stale shopify warehouse file was not purged on --reset"

        verification = verify_enterprise_tenants(db, profile="rich")
        assert verification["ok"] is True, f"Verification errors: {verification['errors']}"

        # MedVista strict_privacy_mode must be enabled in TenantSettings
        medvista = db.query(models.Tenant).filter(models.Tenant.name == "MedVista Clinical Group").first()
        assert medvista is not None
        mv_settings = db.query(models.TenantSettings).filter(models.TenantSettings.tenant_id == medvista.id).first()
        assert mv_settings is not None and mv_settings.strict_privacy_mode is True

        # NorthStar Shopify connector & allow_connector_tools
        northstar = db.query(models.Tenant).filter(models.Tenant.name == "NorthStar Commerce").first()
        assert northstar is not None
        wk_ns = db.query(models.WidgetKey).filter(models.WidgetKey.tenant_id == northstar.id).first()
        assert wk_ns is not None and wk_ns.allow_connector_tools is True
        inst = (
            db.query(models.ConnectorInstallation)
            .filter(
                models.ConnectorInstallation.tenant_id == northstar.id,
                models.ConnectorInstallation.provider == "shopify",
                models.ConnectorInstallation.status == "active",
            )
            .first()
        )
        assert inst is not None
        assert inst.database_connection_id is not None

        # All 3 widgets have VoiceConfig enabled for web voice
        for tenant_name in ("CloudPulse B2B SaaS", "NorthStar Commerce", "MedVista Clinical Group"):
            t = db.query(models.Tenant).filter(models.Tenant.name == tenant_name).first()
            assert t is not None
            vc = db.query(models.VoiceConfig).filter(models.VoiceConfig.tenant_id == t.id).first()
            assert vc is not None and vc.enabled is True and vc.web_voice_enabled is True

        # Expansion sample rows exist and contain zero raw PII
        gaps = db.query(models.KnowledgeGap).all()
        turns = db.query(models.VoiceCallTurn).all()
        escalations = db.query(models.SupportEscalation).all()
        esc_msgs = db.query(models.SupportEscalationMessage).all()
        audit_logs = db.query(models.PlatformAuditLog).all()

        assert len(gaps) >= 2
        assert len(turns) >= 2
        assert len(escalations) >= 1
        assert len(esc_msgs) >= 1
        assert len(audit_logs) >= 1

        texts = (
            [g.scrubbed_question for g in gaps]
            + [t.transcript_masked for t in turns]
            + [e.summary_text for e in escalations]
            + [m.content_masked for m in esc_msgs]
        )
        for text in texts:
            assert not EMAIL_RE.search(text or ""), f"Raw email leaked in seeded row: {text}"
            assert not SSN_RE.search(text or ""), f"Raw SSN leaked in seeded row: {text}"
            assert not PHONE_RE.search(text or ""), f"Raw phone leaked in seeded row: {text}"


def test_ci_profile_skips_expansion_artifacts(tmp_path, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("STORAGE_BACKEND", "local")

    engine, Session = _make_db(tmp_path)
    vs_dir = str(tmp_path / "vector_store")
    data_dir = tmp_path / "data"

    with Session() as db:
        res = seed_enterprise_tenants(
            db=db,
            mode="local",
            reset=True,
            data_dir=data_dir,
            vector_store_dir=vs_dir,
            skip_embeddings=True,
            profile="ci",
        )
        assert res["ok"] is True
        assert db.query(models.ConnectorInstallation).count() == 0
        assert db.query(models.VoiceConfig).count() == 0
        assert db.query(models.KnowledgeGap).count() == 0
