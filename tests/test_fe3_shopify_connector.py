"""
tests/test_fe3_shopify_connector.py
-----------------------------------
Phase FE-3 — Pluggable BaseConnector & Shopify Integration (BI Sync + Live Support Tools).
All tests run $0 and 100% offline.
"""
from __future__ import annotations

from pathlib import Path
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

import models


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_migration_026_roundtrip_and_models(tmp_path):
    db_file = tmp_path / "alembic_026.db"
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file}")

    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert heads == ["026_pluggable_connectors_and_shopify"]

    command.upgrade(cfg, "head")

    engine = sa.create_engine(f"sqlite:///{db_file}")
    insp = sa.inspect(engine)
    tables = set(insp.get_table_names())
    assert "connector_installations" in tables
    assert "connector_sync_runs" in tables
    assert "connector_webhook_events" in tables

    wk_cols = {c["name"] for c in insp.get_columns("widget_keys")}
    assert "allow_connector_tools" in wk_cols

    command.downgrade(cfg, "-1")
    insp_down = sa.inspect(engine)
    tables_down = set(insp_down.get_table_names())
    assert "connector_installations" not in tables_down
    assert "connector_sync_runs" not in tables_down
    assert "connector_webhook_events" not in tables_down
    assert "allow_connector_tools" not in {c["name"] for c in insp_down.get_columns("widget_keys")}

    command.upgrade(cfg, "head")
    insp_up = sa.inspect(engine)
    assert "connector_installations" in set(insp_up.get_table_names())
    engine.dispose()

    assert hasattr(models, "ConnectorInstallation")
    assert hasattr(models, "ConnectorSyncRun")
    assert hasattr(models, "ConnectorWebhookEvent")
    assert hasattr(models.WidgetKey, "allow_connector_tools")


def test_base_connector_abc_and_registry():
    from services.connectors.base import BaseConnector, SyncResult, ToolResult
    from services.connectors.registry import ConnectorRegistry

    class IncompleteConnector(BaseConnector):
        provider_name = "incomplete"

    with pytest.raises(TypeError):
        IncompleteConnector()  # type: ignore[abstract]

    class DummyConnector(BaseConnector):
        provider_name = "dummy"

        def authorize(self, **kwargs):
            return {"ok": True}

        def sync_initial(self, **kwargs):
            return SyncResult(records_synced=1, cursor={"c": "1"})

        def sync_incremental(self, **kwargs):
            return SyncResult(records_synced=0, cursor={"c": "1"})

        def handle_webhook(self, topic: str, payload: dict):
            return {"topic": topic}

        def get_agent_tools(self):
            return {"ping": lambda: ToolResult(ok=True, data={}, message="pong")}

        def health_check(self):
            return {"ok": True}

    reg = ConnectorRegistry()
    reg.register("dummy", DummyConnector)
    assert "dummy" in reg.list_providers()
    assert reg.get("DUMMY") is DummyConnector
    with pytest.raises(KeyError):
        reg.get("unknown_provider")
