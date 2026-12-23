"""HP2-0.1-B-T02: Additive Alembic migration 032_billing_sandbox_and_walkthrough tests."""

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory


BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"


def test_migration_032_orm_roundtrip(isolated_db):
    from models import Invoice, Subscription, Tenant, User

    tenant = Tenant(name="Migration 032 Org", plan="free", status="active")
    isolated_db.add(tenant)
    isolated_db.flush()

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    user = User(
        email="walkthrough@mig032.io",
        hashed_password="hashed-password",
        full_name="Walkthrough User",
        role="Admin",
        tenant_id=tenant.id,
        walkthrough_completed_at=now,
    )
    sub = Subscription(
        tenant_id=tenant.id,
        plan_tier="pro",
        status="active",
        checkout_mode="sandbox",
    )
    isolated_db.add_all([user, sub])
    isolated_db.flush()

    inv = Invoice(
        subscription_id=sub.id,
        tenant_id=tenant.id,
        receipt_number="RCPT-2026-0001",
        amount_due=49.0,
        amount_due_minor=4900,
        amount_paid_minor=4900,
        status="paid",
    )
    isolated_db.add(inv)
    isolated_db.commit()

    isolated_db.refresh(user)
    isolated_db.refresh(sub)
    isolated_db.refresh(inv)
    assert user.walkthrough_completed_at == now
    assert sub.checkout_mode == "sandbox"
    assert inv.receipt_number == "RCPT-2026-0001"


def test_migration_032_upgrade_downgrade_idempotent_and_preflight(tmp_path):
    from scripts.schema_preflight import inspect_database_layout

    db_path = tmp_path / "alembic_032.db"
    db_url = f"sqlite:///{db_path}"

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1
    assert any(r.revision == "032_billing_sandbox_and_walkthrough" for r in script.walk_revisions())
    rev = script.get_revision("032_billing_sandbox_and_walkthrough")
    assert rev is not None
    assert rev.down_revision == "031_ai_insights_decision_hub"

    engine = sa.create_engine(db_url)

    def cols(table_name: str) -> set[str]:
        return {c["name"] for c in sa.inspect(engine).get_columns(table_name)}

    def indexes(table_name: str) -> set[str]:
        return {idx["name"] for idx in sa.inspect(engine).get_indexes(table_name)}

    try:
        # Upgrade to head (032)
        command.upgrade(cfg, "032_billing_sandbox_and_walkthrough")
        assert "checkout_mode" in cols("subscriptions")
        assert "receipt_number" in cols("invoices")
        assert "ix_invoices_receipt_number" in indexes("invoices")
        assert "walkthrough_completed_at" in cols("users")

        # Downgrade to 031
        command.downgrade(cfg, "031_ai_insights_decision_hub")
        assert "checkout_mode" not in cols("subscriptions")
        assert "receipt_number" not in cols("invoices")
        assert "ix_invoices_receipt_number" not in indexes("invoices")
        assert "walkthrough_completed_at" not in cols("users")

        # Upgrade back to 032
        command.upgrade(cfg, "032_billing_sandbox_and_walkthrough")
        assert "checkout_mode" in cols("subscriptions")
        assert "receipt_number" in cols("invoices")
        assert "ix_invoices_receipt_number" in indexes("invoices")
        assert "walkthrough_completed_at" in cols("users")

        # Idempotent re-run
        spec = importlib.util.spec_from_file_location(
            "mig_032",
            BACKEND_DIR / "migrations" / "versions" / "032_billing_sandbox_and_walkthrough.py",
        )
        mig_032 = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mig_032)
        with engine.begin() as conn:
            mc = MigrationContext.configure(conn)
            with Operations.context(mc):
                mig_032.upgrade()

        # Schema preflight check on upgraded SQLite DB
        report = inspect_database_layout(engine)
        assert report["status"] == "valid", report
        assert report["alembic_revision"] == "032_billing_sandbox_and_walkthrough"
    finally:
        engine.dispose()
