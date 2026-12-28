"""Task GR-1.1-A-T01: Alembic migration 040_marketing_attribution_and_telemetry roundtrip."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

TARGET_REV = "040_marketing_attribution_and_telemetry"
PREV_REV = "039_platform_announcements"

TENANT_ACQ_COLS = {
    "acquisition_source",
    "acquisition_medium",
    "acquisition_campaign",
    "acquisition_referrer",
    "acquisition_landing_path",
}

EVENT_COLS = {
    "id",
    "event_type",
    "path",
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_content",
    "utm_term",
    "referrer_host",
    "visitor_day_hash",
    "tenant_id",
    "metadata_json",
    "created_at",
}

EVENT_INDEXES = {
    "ix_marketing_telemetry_events_id",
    "ix_marketing_telemetry_events_visitor_day_hash",
    "ix_marketing_telemetry_events_tenant_id",
    "ix_marketing_telemetry_created_event",
}


def _alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_migration_040_single_linear_head_and_roundtrip(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "gr1_mig_040.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = _alembic_config(db_url)
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == [TARGET_REV]

    command.upgrade(cfg, TARGET_REV)
    engine = sa.create_engine(db_url)
    try:
        insp = sa.inspect(engine)
        assert "marketing_telemetry_events" in insp.get_table_names()
        event_cols = {c["name"] for c in insp.get_columns("marketing_telemetry_events")}
        assert EVENT_COLS.issubset(event_cols)
        event_indexes = {ix["name"] for ix in insp.get_indexes("marketing_telemetry_events")}
        assert EVENT_INDEXES.issubset(event_indexes)

        tenant_cols = {c["name"] for c in insp.get_columns("tenants")}
        assert TENANT_ACQ_COLS.issubset(tenant_cols)
    finally:
        engine.dispose()

    command.downgrade(cfg, PREV_REV)
    engine = sa.create_engine(db_url)
    try:
        insp = sa.inspect(engine)
        assert "marketing_telemetry_events" not in insp.get_table_names()
        tenant_cols = {c["name"] for c in insp.get_columns("tenants")}
        assert TENANT_ACQ_COLS.isdisjoint(tenant_cols)
    finally:
        engine.dispose()

    command.upgrade(cfg, TARGET_REV)
    engine = sa.create_engine(db_url)
    try:
        insp = sa.inspect(engine)
        assert "marketing_telemetry_events" in insp.get_table_names()
        tenant_cols = {c["name"] for c in insp.get_columns("tenants")}
        assert TENANT_ACQ_COLS.issubset(tenant_cols)
    finally:
        engine.dispose()
