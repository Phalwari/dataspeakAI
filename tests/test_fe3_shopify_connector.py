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


def test_warehouse_isolation_and_snapshot_restore(tmp_path, monkeypatch):
    import sqlite3
    from contextlib import closing
    from services.connectors.warehouse import ConnectorWarehouseManager
    from services import connection_factory as cf
    from services.storage import LocalStorageAdapter

    sqlite_root = tmp_path / "sqlite_dbs"
    sqlite_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cf, "DEFAULT_SQLITE_ROOT", sqlite_root)

    storage = LocalStorageAdapter(base_dir=str(tmp_path / "obj_storage"))
    mgr = ConnectorWarehouseManager(storage=storage)

    p1 = mgr.ensure_local_warehouse(tenant_id=1, installation_id=10)
    p2 = mgr.ensure_local_warehouse(tenant_id=2, installation_id=10)
    assert p1 != p2
    assert p1.parent == sqlite_root

    bundle = {
        "customers": [
            {
                "id": "gid://shopify/Customer/1",
                "email": "alice@example.com",
                "phone": "+15551234821",
                "shipping_address": "123 Pine St",
                "first_name": "Alice",
                "last_name": "Smith",
                "created_at": "2026-11-01T10:00:00Z",
                "updated_at": "2026-11-01T10:00:00Z",
            }
        ],
        "products": [
            {
                "id": "gid://shopify/Product/1",
                "title": "Trail Backpack",
                "category": "Gear",
                "status": "ACTIVE",
                "updated_at": "2026-11-01T10:00:00Z",
            }
        ],
        "product_variants": [
            {
                "id": "gid://shopify/ProductVariant/1",
                "product_id": "gid://shopify/Product/1",
                "sku": "TB-BLK",
                "title": "Black",
                "price": 120.0,
                "inventory_item_id": "gid://shopify/InventoryItem/1",
            }
        ],
        "inventory_levels": [
            {
                "id": "gid://shopify/InventoryLevel/1",
                "variant_id": "gid://shopify/ProductVariant/1",
                "location_name": "Main Warehouse",
                "available": 14,
                "updated_at": "2026-11-01T10:00:00Z",
            }
        ],
        "orders": [
            {
                "id": "gid://shopify/Order/1",
                "order_number": "1001",
                "customer_id": "gid://shopify/Customer/1",
                "total_amount": 120.0,
                "currency": "USD",
                "order_status": "completed",
                "fulfillment_status": "fulfilled",
                "tracking_url": "https://track.example/1001",
                "estimated_delivery": "2026-11-05",
                "order_date": "2026-11-02T12:00:00Z",
                "updated_at": "2026-11-02T12:00:00Z",
            }
        ],
        "order_line_items": [
            {
                "id": "gid://shopify/LineItem/1",
                "order_id": "gid://shopify/Order/1",
                "product_id": "gid://shopify/Product/1",
                "variant_id": "gid://shopify/ProductVariant/1",
                "title": "Trail Backpack",
                "category": "Gear",
                "quantity": 1,
                "unit_price": 120.0,
                "line_total": 120.0,
            }
        ],
        "refunds": [],
    }
    n1 = mgr.upsert_bundle(p1, bundle)
    n2 = mgr.upsert_bundle(p1, bundle)
    assert n1 == 6
    assert n2 == 6

    with closing(sqlite3.connect(p1)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 1
    with closing(sqlite3.connect(p2)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0

    mgr.snapshot_warehouse(tenant_id=1, installation_id=10)
    p1.unlink()
    assert not p1.exists()

    restored = mgr.ensure_local_warehouse(tenant_id=1, installation_id=10)
    assert restored.exists()
    with closing(sqlite3.connect(restored)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 1


def test_warehouse_rejects_path_traversal():
    from services.connectors.warehouse import ConnectorWarehouseManager
    from services.connection_factory import InvalidDatabasePathError

    mgr = ConnectorWarehouseManager()
    with pytest.raises((InvalidDatabasePathError, ValueError)):
        mgr.validate_filename("../escape.db")
