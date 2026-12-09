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


@pytest.fixture(autouse=True)
def _isolate_connector_storage(tmp_path, monkeypatch):
    from services import storage as storage_mod
    from services.connectors.lookup_guard import default_lookup_guard

    isolated_store = storage_mod.LocalStorageAdapter(base_dir=str(tmp_path / "obj_storage"))
    monkeypatch.setattr(storage_mod, "_storage_instance", isolated_store)
    monkeypatch.setattr(storage_mod, "get_storage_service", lambda reset=False: isolated_store)
    with default_lookup_guard._lock:
        default_lookup_guard._counts.clear()


def test_migration_026_roundtrip_and_models(tmp_path):
    db_file = tmp_path / "alembic_026.db"
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file}")

    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1
    assert script.get_revision("026_pluggable_connectors_and_shopify") is not None

    command.upgrade(cfg, "026_pluggable_connectors_and_shopify")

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


def test_warehouse_registration_erd_pii_joins_and_kpi_parity(isolated_db, tmp_path, monkeypatch):
    from services.connectors.warehouse import ConnectorWarehouseManager
    from services import connection_factory as cf
    from services.storage import LocalStorageAdapter
    from services.domain_templates import ECOMMERCE_TEMPLATE
    from services.sql_engine import execute_safe_sql

    sqlite_root = tmp_path / "sqlite_dbs"
    sqlite_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cf, "DEFAULT_SQLITE_ROOT", sqlite_root)

    tenant = models.Tenant(name="NorthStar Commerce")
    isolated_db.add(tenant)
    isolated_db.commit()
    isolated_db.refresh(tenant)

    inst = models.ConnectorInstallation(
        tenant_id=tenant.id,
        provider="shopify",
        external_account_id="northstar.myshopify.com",
        status="active",
    )
    isolated_db.add(inst)
    isolated_db.commit()
    isolated_db.refresh(inst)

    mgr = ConnectorWarehouseManager(storage=LocalStorageAdapter(base_dir=str(tmp_path / "storage")))
    wh_path = mgr.ensure_local_warehouse(tenant_id=tenant.id, installation_id=inst.id)
    mgr.upsert_bundle(
        wh_path,
        {
            "customers": [
                {"id": "c1", "email": "a@example.com", "phone": "+15550001111", "shipping_address": "1 Main", "first_name": "A", "last_name": "B"},
                {"id": "c2", "email": "b@example.com", "phone": "+15550002222", "shipping_address": "2 Main", "first_name": "C", "last_name": "D"},
            ],
            "products": [
                {"id": "p1", "title": "Jacket", "category": "Apparel", "status": "ACTIVE"},
            ],
            "product_variants": [
                {"id": "v1", "product_id": "p1", "sku": "JK-1", "title": "M", "price": 100.0, "inventory_item_id": "i1"},
            ],
            "inventory_levels": [
                {"id": "il1", "variant_id": "v1", "location_name": "HQ", "available": 5},
            ],
            "orders": [
                {"id": "o1", "order_number": "1001", "customer_id": "c1", "total_amount": 100.0, "order_status": "completed", "order_date": "2026-11-01T00:00:00Z"},
                {"id": "o2", "order_number": "1002", "customer_id": "c2", "total_amount": 200.0, "order_status": "completed", "order_date": "2026-11-02T00:00:00Z"},
                {"id": "o3", "order_number": "1003", "customer_id": "c1", "total_amount": 300.0, "order_status": "completed", "order_date": "2026-11-03T00:00:00Z"},
            ],
            "order_line_items": [
                {"id": "li1", "order_id": "o1", "product_id": "p1", "variant_id": "v1", "title": "Jacket", "category": "Apparel", "quantity": 1, "unit_price": 100.0, "line_total": 100.0},
            ],
            "refunds": [],
        },
    )

    db_conn = mgr.register_database_connection(
        isolated_db,
        tenant_id=tenant.id,
        installation=inst,
        shop_domain="northstar.myshopify.com",
    )
    assert db_conn.id is not None
    assert inst.database_connection_id == db_conn.id

    pii_cols = (
        isolated_db.query(models.ColumnMetadata)
        .join(models.TableMetadata, models.ColumnMetadata.table_id == models.TableMetadata.id)
        .join(models.DatabaseSchema, models.TableMetadata.schema_id == models.DatabaseSchema.id)
        .filter(models.DatabaseSchema.connection_id == db_conn.id, models.ColumnMetadata.is_pii.is_(True))
        .all()
    )
    pii_names = {c.column_name for c in pii_cols}
    assert {"email", "phone", "shipping_address"}.issubset(pii_names)

    joins = isolated_db.query(models.ApprovedJoin).filter(models.ApprovedJoin.connection_id == db_conn.id).all()
    join_pairs = {(j.source_table, j.target_table, j.source_kind, j.status) for j in joins}
    assert ("order_line_items", "orders", "foreign_key", "approved") in join_pairs or ("orders", "order_line_items", "foreign_key", "approved") in join_pairs
    assert ("orders", "customers", "foreign_key", "approved") in join_pairs
    assert ("product_variants", "products", "foreign_key", "approved") in join_pairs or ("products", "product_variants", "foreign_key", "approved") in join_pairs

    # Verify ECOMMERCE_TEMPLATE KPI parity directly on the registered warehouse
    assert {k.id for k in ECOMMERCE_TEMPLATE.kpis} == {"total_revenue", "total_orders", "aov", "unique_customers"}
    res = execute_safe_sql(
        db_conn,
        "SELECT SUM(total_amount) AS total_revenue, COUNT(DISTINCT order_number) AS total_orders, AVG(total_amount) AS aov, COUNT(DISTINCT customer_id) AS unique_customers FROM orders",
    )
    row = res["rows"][0]
    assert row["total_revenue"] == pytest.approx(600.0)
    assert row["total_orders"] == 3
    assert row["aov"] == pytest.approx(200.0)
    assert row["unique_customers"] == 2


def _make_tenant_user(db, *, tenant_name: str, email: str, role: str = "Admin"):
    from auth import create_access_token, get_password_hash

    tenant = models.Tenant(name=tenant_name)
    db.add(tenant)
    db.commit()
    db.refresh(tenant)

    user = models.User(
        tenant_id=tenant.id,
        email=email,
        hashed_password=get_password_hash("TestPass123!"),
        role=role,
        is_verified=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token({"sub": user.email, "tenant_id": tenant.id, "role": role})
    return tenant, user, {"Authorization": f"Bearer {token}"}


def test_shopify_oauth_start_and_callback(isolated_app, isolated_db, tmp_path, monkeypatch):
    import hashlib
    import hmac
    from urllib.parse import parse_qs, urlparse
    from services import connection_factory as cf

    sqlite_root = tmp_path / "sqlite_dbs"
    sqlite_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cf, "DEFAULT_SQLITE_ROOT", sqlite_root)
    monkeypatch.setenv("SHOPIFY_API_KEY", "test_api_key")
    monkeypatch.setenv("SHOPIFY_API_SECRET", "test_api_secret")
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

    tenant, _, admin_hdrs = _make_tenant_user(isolated_db, tenant_name="NorthStar", email="admin@ns.test", role="Admin")
    _, _, viewer_hdrs = _make_tenant_user(isolated_db, tenant_name="ViewerTenant", email="viewer@ns.test", role="Viewer")

    # Viewer blocked
    r_view = isolated_app.get("/api/connectors/shopify/oauth/start?shop=northstar.myshopify.com", headers=viewer_hdrs)
    assert r_view.status_code == 403

    # Invalid shop domain rejected
    r_bad = isolated_app.get("/api/connectors/shopify/oauth/start?shop=evil.com", headers=admin_hdrs)
    assert r_bad.status_code == 400

    # Valid start returns authorize URL with signed state
    r_ok = isolated_app.get("/api/connectors/shopify/oauth/start?shop=northstar.myshopify.com", headers=admin_hdrs)
    assert r_ok.status_code == 200
    auth_url = r_ok.json()["authorize_url"]
    parsed = urlparse(auth_url)
    qs = parse_qs(parsed.query)
    state = qs["state"][0]
    assert "read_orders" in qs["scope"][0]

    # Forged HMAC rejected
    r_hmac = isolated_app.get(
        f"/api/connectors/shopify/oauth/callback?shop=northstar.myshopify.com&code=abc&state={state}&hmac=deadbeef",
        follow_redirects=False,
    )
    assert r_hmac.status_code == 401

    # Valid callback exchanges token (mocked transport) and 302-redirects
    from routers import connectors as connectors_router
    monkeypatch.setattr(
        connectors_router,
        "_exchange_shopify_oauth_code",
        lambda shop, code: ("shpat_oauth_secret_1234", "NorthStar Shop"),
    )
    params = {"code": "code123", "shop": "northstar.myshopify.com", "state": state}
    msg = "&".join(f"{k}={v}" for k, v in sorted(params.items())).encode("utf-8")
    sig = hmac.new(b"test_api_secret", msg, hashlib.sha256).hexdigest()
    r_cb = isolated_app.get(
        f"/api/connectors/shopify/oauth/callback?code=code123&shop=northstar.myshopify.com&state={state}&hmac={sig}",
        follow_redirects=False,
    )
    assert r_cb.status_code == 302
    assert r_cb.headers["location"].startswith("http://localhost:5173/dashboard/databases?shopify=connected")


def test_shopify_connect_route_reconnect_and_delete(isolated_app, isolated_db, tmp_path, monkeypatch):
    from services import connection_factory as cf

    sqlite_root = tmp_path / "sqlite_dbs"
    sqlite_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cf, "DEFAULT_SQLITE_ROOT", sqlite_root)
    monkeypatch.setenv("SHOPIFY_FIXTURE_MODE", "true")

    t1, _, h1 = _make_tenant_user(isolated_db, tenant_name="NS1", email="a@ns1.test", role="Admin")
    t2, _, h2 = _make_tenant_user(isolated_db, tenant_name="NS2", email="a@ns2.test", role="Admin")

    r1 = isolated_app.post(
        "/api/connectors/shopify/connect",
        json={
            "shop_domain": "northstar.myshopify.com",
            "access_token": "shpat_1234567890abcdef",
            "webhook_secret": "whsec_abcdef",
            "use_fixture": True,
        },
        headers=h1,
    )
    assert r1.status_code == 200, r1.text
    body = r1.json()
    assert "shpat_1234567890abcdef" not in str(body)
    assert body["token_suffix"] == "cdef"
    inst_id = body["id"]
    db_conn_id = body["database_connection_id"]
    assert db_conn_id is not None

    # Cross-tenant access returns 404
    assert isolated_app.delete(f"/api/connectors/{inst_id}", headers=h2).status_code == 404

    # Delete wipes secrets, preserves DatabaseConnection
    r_del = isolated_app.delete(f"/api/connectors/{inst_id}", headers=h1)
    assert r_del.status_code == 200
    inst_row = isolated_db.query(models.ConnectorInstallation).filter_by(id=inst_id).first()
    assert inst_row.status == "disconnected"
    assert inst_row.encrypted_credentials is None
    assert isolated_db.query(models.DatabaseConnection).filter_by(id=db_conn_id).first() is not None

    # Reconnect reactivates same installation row & reuses database_connection_id
    r2 = isolated_app.post(
        "/api/connectors/shopify/connect",
        json={
            "shop_domain": "northstar.myshopify.com",
            "access_token": "shpat_newtoken_9999",
            "use_fixture": True,
        },
        headers=h1,
    )
    assert r2.status_code == 200
    assert r2.json()["id"] == inst_id
    assert r2.json()["database_connection_id"] == db_conn_id
    assert r2.json()["status"] == "active"

    # Feature flag off blocks new installs
    monkeypatch.setenv("CONNECTORS_SHOPIFY_ENABLED", "false")
    r_off = isolated_app.post(
        "/api/connectors/shopify/connect",
        json={"shop_domain": "other.myshopify.com", "access_token": "shpat_xxx", "use_fixture": True},
        headers=h1,
    )
    assert r_off.status_code == 503


def test_shopify_initial_and_incremental_sync_and_suspended_skip(isolated_app, isolated_db, tmp_path, monkeypatch):
    import sqlite3
    from contextlib import closing
    from services import connection_factory as cf
    from services.connectors.shopify_connector import sync_connector_installation
    from services.connectors.warehouse import ConnectorWarehouseManager

    sqlite_root = tmp_path / "sqlite_dbs"
    sqlite_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cf, "DEFAULT_SQLITE_ROOT", sqlite_root)
    monkeypatch.setenv("SHOPIFY_FIXTURE_MODE", "true")

    tenant, _, h1 = _make_tenant_user(isolated_db, tenant_name="NS_Sync", email="sync@ns.test", role="Admin")
    r = isolated_app.post(
        "/api/connectors/shopify/connect",
        json={"shop_domain": "northstar.myshopify.com", "access_token": "shpat_sync_1234", "use_fixture": True},
        headers=h1,
    )
    assert r.status_code == 200
    inst_id = r.json()["id"]
    db_conn_id = r.json()["database_connection_id"]
    v_before = isolated_db.query(models.DatabaseConnection).filter_by(id=db_conn_id).first().insights_cache_version

    # Initial sync via fixture
    res_init = sync_connector_installation(isolated_db, inst_id, sync_type="initial")
    assert res_init["status"] == "succeeded"
    assert res_init["records_synced"] == 37  # 6+4+6+6+6+8+1

    wh_path = ConnectorWarehouseManager.warehouse_path(tenant.id, inst_id)
    with closing(sqlite3.connect(wh_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 6
        assert conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 6
        assert conn.execute("SELECT COUNT(*) FROM order_line_items").fetchone()[0] == 8

    v_after = isolated_db.query(models.DatabaseConnection).filter_by(id=db_conn_id).first().insights_cache_version
    assert v_after > v_before

    # Incremental sync with 1 updated order
    inc_bundle = {
        "orders": [
            {
                "id": "gid://shopify/Order/1",
                "order_number": "1001",
                "customer_id": "gid://shopify/Customer/1",
                "total_amount": 175.0,
                "currency": "USD",
                "order_status": "delivered",
                "fulfillment_status": "delivered",
                "tracking_url": "https://track.northstar.example/NS1001",
                "estimated_delivery": "2026-12-10",
                "order_date": "2026-11-10T10:00:00Z",
                "updated_at": "2026-12-09T12:00:00Z",
            }
        ]
    }
    res_inc = sync_connector_installation(isolated_db, inst_id, sync_type="incremental", override_bundle=inc_bundle)
    assert res_inc["status"] == "succeeded"
    assert res_inc["records_synced"] == 1
    with closing(sqlite3.connect(wh_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 6
        assert conn.execute("SELECT order_status FROM orders WHERE order_number='1001'").fetchone()[0] == "delivered"

    # Runs endpoint
    r_runs = isolated_app.get(f"/api/connectors/{inst_id}/runs", headers=h1)
    assert r_runs.status_code == 200
    assert len(r_runs.json()) >= 2

    # Suspended tenant skips sync cleanly
    tenant.status = "suspended"
    isolated_db.commit()
    res_skip = sync_connector_installation(isolated_db, inst_id, sync_type="incremental")
    assert res_skip["status"] == "skipped"

    # Transient failure records failed run without disabling installation
    tenant.status = "active"
    isolated_db.commit()
    def _boom(*args, **kwargs):
        raise RuntimeError("GraphQL 502")
    res_err = sync_connector_installation(isolated_db, inst_id, sync_type="incremental", graphql_transport=_boom)
    assert res_err["status"] == "failed"
    inst_row = isolated_db.query(models.ConnectorInstallation).filter_by(id=inst_id).first()
    assert inst_row.status == "active"


def _sign_webhook(raw_body: bytes, secret: str) -> str:
    import base64
    import hashlib
    import hmac

    return base64.b64encode(hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).digest()).decode("ascii")


def test_shopify_webhooks_hmac_replay_suspended_and_uninstall(isolated_app, isolated_db, tmp_path, monkeypatch):
    import json
    import sqlite3
    from contextlib import closing
    from services import connection_factory as cf
    from services.connectors.warehouse import ConnectorWarehouseManager

    sqlite_root = tmp_path / "sqlite_dbs"
    sqlite_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cf, "DEFAULT_SQLITE_ROOT", sqlite_root)
    monkeypatch.setenv("SHOPIFY_FIXTURE_MODE", "true")
    monkeypatch.delenv("SHOPIFY_API_SECRET", raising=False)

    tenant, _, h1 = _make_tenant_user(isolated_db, tenant_name="NS_WH", email="wh@ns.test", role="Admin")
    # Connect without webhook_secret first -> missing secret must fail closed with 401
    r_no_sec = isolated_app.post(
        "/api/connectors/shopify/connect",
        json={"shop_domain": "whshop.myshopify.com", "access_token": "shpat_wh_1", "use_fixture": True},
        headers=h1,
    )
    assert r_no_sec.status_code == 200
    payload_bytes = json.dumps({"id": 9001, "order_number": 9001, "total_price": "50.00"}).encode("utf-8")
    r_401_no_sec = isolated_app.post(
        "/api/connectors/shopify/webhooks",
        content=payload_bytes,
        headers={
            "X-Shopify-Shop-Domain": "whshop.myshopify.com",
            "X-Shopify-Topic": "orders/create",
            "X-Shopify-Webhook-Id": "evt-no-sec",
            "X-Shopify-Hmac-Sha256": _sign_webhook(payload_bytes, "any"),
        },
    )
    assert r_401_no_sec.status_code == 401

    # Reconnect with webhook_secret
    r_sec = isolated_app.post(
        "/api/connectors/shopify/connect",
        json={
            "shop_domain": "whshop.myshopify.com",
            "access_token": "shpat_wh_1",
            "webhook_secret": "wh_secret_123",
            "use_fixture": True,
        },
        headers=h1,
    )
    assert r_sec.status_code == 200
    inst_id = r_sec.json()["id"]
    db_conn_id = r_sec.json()["database_connection_id"]

    # Unknown shop -> 401
    assert (
        isolated_app.post(
            "/api/connectors/shopify/webhooks",
            content=payload_bytes,
            headers={
                "X-Shopify-Shop-Domain": "unknown.myshopify.com",
                "X-Shopify-Topic": "orders/create",
                "X-Shopify-Webhook-Id": "evt-unk",
                "X-Shopify-Hmac-Sha256": _sign_webhook(payload_bytes, "wh_secret_123"),
            },
        ).status_code
        == 401
    )

    # Bad HMAC -> 401
    assert (
        isolated_app.post(
            "/api/connectors/shopify/webhooks",
            content=payload_bytes,
            headers={
                "X-Shopify-Shop-Domain": "whshop.myshopify.com",
                "X-Shopify-Topic": "orders/create",
                "X-Shopify-Webhook-Id": "evt-bad",
                "X-Shopify-Hmac-Sha256": "invalid_sig",
            },
        ).status_code
        == 401
    )

    # Valid orders/create
    order_payload = json.dumps(
        {
            "id": 9001,
            "order_number": 9001,
            "total_price": "88.50",
            "currency": "USD",
            "financial_status": "paid",
            "fulfillment_status": "unfulfilled",
            "created_at": "2026-12-09T10:00:00Z",
            "updated_at": "2026-12-09T10:00:00Z",
            "customer": {"id": 501, "email": "buyer@wh.test", "phone": "+15551112222", "first_name": "Buyer", "last_name": "One"},
        }
    ).encode("utf-8")
    sig = _sign_webhook(order_payload, "wh_secret_123")
    r_ok = isolated_app.post(
        "/api/connectors/shopify/webhooks",
        content=order_payload,
        headers={
            "X-Shopify-Shop-Domain": "whshop.myshopify.com",
            "X-Shopify-Topic": "orders/create",
            "X-Shopify-Webhook-Id": "evt-9001",
            "X-Shopify-Hmac-Sha256": sig,
        },
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["status"] == "processed"

    wh_path = ConnectorWarehouseManager.warehouse_path(tenant.id, inst_id)
    with closing(sqlite3.connect(wh_path)) as conn:
        assert conn.execute("SELECT total_amount FROM orders WHERE order_number='9001'").fetchone()[0] == pytest.approx(88.50)

    # Replay same X-Shopify-Webhook-Id -> 200 duplicate_ignored (does not overwrite manual change)
    with closing(sqlite3.connect(wh_path)) as conn:
        conn.execute("UPDATE orders SET total_amount = 99.0 WHERE order_number='9001'")
        conn.commit()
    r_replay = isolated_app.post(
        "/api/connectors/shopify/webhooks",
        content=order_payload,
        headers={
            "X-Shopify-Shop-Domain": "whshop.myshopify.com",
            "X-Shopify-Topic": "orders/create",
            "X-Shopify-Webhook-Id": "evt-9001",
            "X-Shopify-Hmac-Sha256": sig,
        },
    )
    assert r_replay.status_code == 200
    assert r_replay.json()["status"] == "duplicate_ignored"
    with closing(sqlite3.connect(wh_path)) as conn:
        assert conn.execute("SELECT total_amount FROM orders WHERE order_number='9001'").fetchone()[0] == pytest.approx(99.0)

    # Suspended tenant -> 403 TENANT_SUSPENDED
    tenant.status = "suspended"
    isolated_db.commit()
    r_susp = isolated_app.post(
        "/api/connectors/shopify/webhooks",
        content=order_payload,
        headers={
            "X-Shopify-Shop-Domain": "whshop.myshopify.com",
            "X-Shopify-Topic": "orders/updated",
            "X-Shopify-Webhook-Id": "evt-9002",
            "X-Shopify-Hmac-Sha256": sig,
        },
    )
    assert r_susp.status_code == 403

    # Reactivate tenant and send app/uninstalled
    tenant.status = "active"
    isolated_db.commit()
    uninst_bytes = json.dumps({"id": 1}).encode("utf-8")
    r_uninst = isolated_app.post(
        "/api/connectors/shopify/webhooks",
        content=uninst_bytes,
        headers={
            "X-Shopify-Shop-Domain": "whshop.myshopify.com",
            "X-Shopify-Topic": "app/uninstalled",
            "X-Shopify-Webhook-Id": "evt-uninst",
            "X-Shopify-Hmac-Sha256": _sign_webhook(uninst_bytes, "wh_secret_123"),
        },
    )
    assert r_uninst.status_code == 200
    inst_row = isolated_db.query(models.ConnectorInstallation).filter_by(id=inst_id).first()
    assert inst_row.status == "uninstalled"
    assert inst_row.encrypted_credentials is None
    assert isolated_db.query(models.DatabaseConnection).filter_by(id=db_conn_id).first() is not None


def test_shopify_lookup_order_and_product_stock(isolated_db, tmp_path, monkeypatch):
    from services import connection_factory as cf
    from services.connectors.shopify_connector import ShopifyConnector, load_northstar_fixture
    from services.connectors.warehouse import ConnectorWarehouseManager
    from services.storage import LocalStorageAdapter

    sqlite_root = tmp_path / "sqlite_dbs"
    sqlite_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cf, "DEFAULT_SQLITE_ROOT", sqlite_root)

    mgr = ConnectorWarehouseManager(storage=LocalStorageAdapter(base_dir=str(tmp_path / "storage")))
    wh_path = mgr.ensure_local_warehouse(tenant_id=1, installation_id=42)
    mgr.upsert_bundle(wh_path, load_northstar_fixture())

    connector = ShopifyConnector(
        shop_domain="northstar.myshopify.com",
        warehouse_manager=mgr,
        tenant_id=1,
        installation_id=42,
    )
    tools = connector.get_agent_tools()
    assert "lookup_order" in tools
    assert "check_product_stock" in tools

    # Valid email (case-insensitive)
    r_email = tools["lookup_order"]("#1001", "ALICE@northstar.example")
    assert r_email.ok is True
    assert r_email.data["order_status"] == "shipped"
    assert r_email.data["tracking_url"] == "https://track.northstar.example/NS1001"
    assert "alice@northstar.example" not in r_email.message.lower()
    assert "101 alpine" not in r_email.message.lower()
    assert "walker" not in r_email.message.lower()

    # Valid phone last-4
    r_phone = tools["lookup_order"]("1001", "4821")
    assert r_phone.ok is True

    # Valid verified_caller_phone (for FE-4 Voice)
    r_caller = tools["lookup_order"]("1001", verified_caller_phone="+15551234821")
    assert r_caller.ok is True

    # Uniform failure message for wrong verifier vs unknown order
    r_wrong = tools["lookup_order"]("1001", "wrong@example.com")
    r_missing = tools["lookup_order"]("99999", "wrong@example.com")
    assert r_wrong.ok is False
    assert r_missing.ok is False
    assert r_wrong.message == r_missing.message
    assert r_wrong.error_code == r_missing.error_code

    # Product stock check
    r_stock = tools["check_product_stock"]("Trail Backpack")
    assert r_stock.ok is True
    assert len(r_stock.data["matches"]) >= 1
    assert any(m["in_stock"] for m in r_stock.data["matches"])

    r_oos = tools["check_product_stock"]("Nonexistent Item XYZ")
    assert r_oos.ok is False


def test_lookup_guard_three_strike_lockout_and_audit(isolated_db):
    from services.connectors.lookup_guard import LookupGuard

    tenant = models.Tenant(name="GuardTenant")
    isolated_db.add(tenant)
    isolated_db.commit()
    isolated_db.refresh(tenant)

    guard = LookupGuard(max_attempts=3, lockout_seconds=900)
    assert guard.is_locked(tenant_id=tenant.id, widget_key_id=1, client_ip="1.2.3.4", session_id="s1", order_number="#1001") is False

    # Strike 1 & 2
    assert guard.record_failure(isolated_db, tenant_id=tenant.id, widget_key_id=1, client_ip="1.2.3.4", session_id="s1", order_number="#1001") is False
    assert guard.record_failure(isolated_db, tenant_id=tenant.id, widget_key_id=1, client_ip="1.2.3.4", session_id="s1", order_number="#1001") is False
    # Strike 3 triggers lockout
    assert guard.record_failure(isolated_db, tenant_id=tenant.id, widget_key_id=1, client_ip="1.2.3.4", session_id="s1", order_number="#1001") is True

    # Fresh session from same IP is still locked
    assert guard.is_locked(tenant_id=tenant.id, widget_key_id=1, client_ip="1.2.3.4", session_id="s2_fresh", order_number="#2002") is True
    # Different IP targeting same order is still locked
    assert guard.is_locked(tenant_id=tenant.id, widget_key_id=1, client_ip="9.9.9.9", session_id="s3", order_number="1001") is True

    audits = isolated_db.query(models.AuditLog).filter(models.AuditLog.tenant_id == tenant.id).all()
    actions = [a.action for a in audits]
    assert "connector.lookup_failed" in actions
    assert "connector.lookup_locked" in actions
    for a in audits:
        assert "1001" not in str(a.details or "")


def test_widget_connector_tools_two_turn_and_toggle(isolated_app, isolated_db, tmp_path, monkeypatch):
    from services import connection_factory as cf
    from services.connectors.shopify_connector import sync_connector_installation

    sqlite_root = tmp_path / "sqlite_dbs"
    sqlite_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cf, "DEFAULT_SQLITE_ROOT", sqlite_root)
    monkeypatch.setenv("SHOPIFY_FIXTURE_MODE", "true")

    tenant, _, admin_hdrs = _make_tenant_user(isolated_db, tenant_name="NS_Widget", email="w@ns.test", role="Admin")
    r_conn = isolated_app.post(
        "/api/connectors/shopify/connect",
        json={"shop_domain": "northstar.myshopify.com", "access_token": "shpat_w_1", "use_fixture": True},
        headers=admin_hdrs,
    )
    assert r_conn.status_code == 200
    inst_id = r_conn.json()["id"]
    assert sync_connector_installation(isolated_db, inst_id, sync_type="initial")["status"] == "succeeded"

    # Create widget key with allow_connector_tools=False (default)
    r_wk = isolated_app.post(
        "/api/keys/widget",
        json={"name": "Shop Widget", "allowed_origins": ["http://localhost:5173"]},
        headers=admin_hdrs,
    )
    assert r_wk.status_code == 200
    assert r_wk.json()["allow_connector_tools"] is False
    wk_id = r_wk.json()["id"]
    pub_key = r_wk.json()["public_key"]

    # Enable allow_connector_tools via PUT
    r_upd = isolated_app.put(
        f"/api/keys/widget/{wk_id}",
        json={"allow_connector_tools": True},
        headers=admin_hdrs,
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["allow_connector_tools"] is True

    origin_hdr = {"Origin": "http://localhost:5173"}
    r_sess = isolated_app.post("/api/widget/session", json={"public_key": pub_key}, headers=origin_hdr)
    assert r_sess.status_code == 200
    sess_token = r_sess.json()["session_token"]

    # 1-turn verified lookup
    r_1turn = isolated_app.post(
        "/api/widget/chat",
        json={"session_token": sess_token, "query": "Where is order #1001 for alice@northstar.example?", "stream": False},
        headers=origin_hdr,
    )
    assert r_1turn.status_code == 200, r_1turn.text
    ans1 = r_1turn.json()["answer"]
    assert "shipped" in ans1.lower() or "1001" in ans1
    assert "alice@northstar.example" not in ans1.lower()

    # 2-turn pending lookup: Turn 1 asks for verifier
    r_t1 = isolated_app.post(
        "/api/widget/chat",
        json={"session_token": sess_token, "query": "Can you check order #1002?", "stream": False},
        headers=origin_hdr,
    )
    assert r_t1.status_code == 200
    assert "email" in r_t1.json()["answer"].lower() or "last 4" in r_t1.json()["answer"].lower()

    # Turn 2: topic switch clears pending_order_lookup without counting a strike
    r_switch = isolated_app.post(
        "/api/widget/chat",
        json={"session_token": sess_token, "query": "What is your return policy?", "stream": False},
        headers=origin_hdr,
    )
    assert r_switch.status_code == 200
    # Re-ask order #1002, then complete Turn 2 with phone last 4 ("6543")
    r_t1b = isolated_app.post(
        "/api/widget/chat",
        json={"session_token": sess_token, "query": "Where is order #1002?", "stream": False},
        headers=origin_hdr,
    )
    assert r_t1b.status_code == 200
    r_t2 = isolated_app.post(
        "/api/widget/chat",
        json={"session_token": sess_token, "query": "6543", "stream": False},
        headers=origin_hdr,
    )
    assert r_t2.status_code == 200
    assert "completed" in r_t2.json()["answer"].lower() or "delivered" in r_t2.json()["answer"].lower()

    # Stock check
    r_stock = isolated_app.post(
        "/api/widget/chat",
        json={"session_token": sess_token, "query": "Is Trail Backpack in stock?", "stream": False},
        headers=origin_hdr,
    )
    assert r_stock.status_code == 200
    assert "in stock" in r_stock.json()["answer"].lower() or "trail backpack" in r_stock.json()["answer"].lower()

    # 3-strike lockout on wrong verifiers
    for _ in range(3):
        r_bad = isolated_app.post(
            "/api/widget/chat",
            json={"session_token": sess_token, "query": "Track order #1003 for wrong@example.com", "stream": False},
            headers=origin_hdr,
        )
        assert r_bad.status_code == 200
    r_locked = isolated_app.post(
        "/api/widget/chat",
        json={"session_token": sess_token, "query": "Track order #1003 for carol@northstar.example", "stream": False},
        headers=origin_hdr,
    )
    assert r_locked.status_code == 200
    assert "too many" in r_locked.json()["answer"].lower() or "locked" in r_locked.json()["answer"].lower() or "later" in r_locked.json()["answer"].lower()


def test_fe3_review_fixes_critical_and_important(isolated_app, isolated_db, tmp_path, monkeypatch):
    import json
    import sqlite3
    from contextlib import closing
    from services import connection_factory as cf
    from services.connectors.shopify_connector import ShopifyConnector, load_northstar_fixture
    from services.connectors.warehouse import ConnectorWarehouseManager
    from services.connectors.widget_tools import maybe_handle_widget_connector_tool
    from services.storage import LocalStorageAdapter

    sqlite_root = tmp_path / "sqlite_dbs"
    sqlite_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cf, "DEFAULT_SQLITE_ROOT", sqlite_root)
    monkeypatch.setenv("SHOPIFY_FIXTURE_MODE", "true")

    # 1. Email-with-digits must NEVER fall through to phone-last-4 when customer.email is empty
    mgr = ConnectorWarehouseManager(storage=LocalStorageAdapter(base_dir=str(tmp_path / "s1")))
    wh = mgr.ensure_local_warehouse(tenant_id=99, installation_id=1)
    mgr.upsert_bundle(
        wh,
        {
            "customers": [{"id": "c_no_email", "email": None, "phone": "+15551234821"}],
            "orders": [{"id": "o_ne", "order_number": "777", "customer_id": "c_no_email", "total_amount": 10.0}],
        },
    )
    conn_tool = ShopifyConnector(shop_domain="t.myshopify.com", warehouse_manager=mgr, tenant_id=99, installation_id=1)
    res_bad_email = conn_tool.get_agent_tools()["lookup_order"]("777", "attacker4821@evil.com")
    assert res_bad_email.ok is False

    # 2. General shipping/payment FAQs must NOT be hijacked by ORDER_INTENT_RE / STOCK_INTENT_RE
    tenant, _, admin_hdrs = _make_tenant_user(isolated_db, tenant_name="NS_Fix", email="fix@ns.test", role="Admin")
    r_conn = isolated_app.post(
        "/api/connectors/shopify/connect",
        json={"shop_domain": "fixshop.myshopify.com", "access_token": "shpat_fix_1", "webhook_secret": "wh_fix", "use_fixture": True},
        headers=admin_hdrs,
    )
    assert r_conn.status_code == 200
    inst_id = r_conn.json()["id"]

    wk = models.WidgetKey(
        tenant_id=tenant.id,
        public_key="pk_live_fix_test_123",
        allowed_origins=["http://localhost:5173"],
        allow_connector_tools=True,
    )
    isolated_db.add(wk)
    conv = models.Conversation(tenant_id=tenant.id, title="W", platform="widget", context_state={"pending_order_lookup": {"order_number": "1001", "created_at": 9999999999.0}})
    isolated_db.add(conv)
    isolated_db.commit()

    # Topic switch with a 4-digit year ("2025") must NOT count a strike or fail lookup
    out_year = maybe_handle_widget_connector_tool(
        isolated_db,
        tenant_id=tenant.id,
        widget_key=wk,
        conv=conv,
        user_query="What is your 2025 return policy?",
        client_ip="1.2.3.4",
        session_id="sess_fix",
    )
    assert out_year is None
    assert "pending_order_lookup" not in (conv.context_state or {})

    # General shipping/payment questions must return None (fall through to RAG)
    assert maybe_handle_widget_connector_tool(isolated_db, tenant_id=tenant.id, widget_key=wk, conv=conv, user_query="What is your shipping policy?", client_ip="1.2.3.4", session_id="sess_fix") is None
    assert maybe_handle_widget_connector_tool(isolated_db, tenant_id=tenant.id, widget_key=wk, conv=conv, user_query="What payment methods are available?", client_ip="1.2.3.4", session_id="sess_fix") is None

    # 3. inventory_levels/update must update existing row (no double-counting) and orders/updated must preserve tracking_url
    wh2 = mgr.ensure_local_warehouse(tenant_id=tenant.id, installation_id=inst_id)
    mgr.upsert_bundle(wh2, load_northstar_fixture())
    sc = ShopifyConnector(shop_domain="fixshop.myshopify.com", warehouse_manager=mgr, tenant_id=tenant.id, installation_id=inst_id)
    sc.handle_webhook("inventory_levels/update", {"inventory_item_id": "gid://shopify/InventoryItem/1", "available": 3})
    with closing(sqlite3.connect(wh2)) as c:
        rows = c.execute("SELECT available FROM inventory_levels WHERE variant_id='gid://shopify/ProductVariant/1'").fetchall()
        assert len(rows) == 1
        assert rows[0][0] == 3

    sc.handle_webhook("orders/updated", {"id": 1, "order_number": 1001, "total_price": "175.00", "financial_status": "paid", "fulfillment_status": "fulfilled"})
    with closing(sqlite3.connect(wh2)) as c:
        t_url = c.execute("SELECT tracking_url FROM orders WHERE order_number='1001'").fetchone()[0]
        assert t_url == "https://track.northstar.example/NS1001"

    # 4. Disconnected installation must reject webhooks with 401
    isolated_app.delete(f"/api/connectors/{inst_id}", headers=admin_hdrs)
    monkeypatch.setenv("SHOPIFY_API_SECRET", "wh_fix")
    wh_body = json.dumps({"id": 1, "order_number": 1001}).encode("utf-8")
    r_wh_disc = isolated_app.post(
        "/api/connectors/shopify/webhooks",
        content=wh_body,
        headers={
            "X-Shopify-Shop-Domain": "fixshop.myshopify.com",
            "X-Shopify-Topic": "orders/updated",
            "X-Shopify-Webhook-Id": "evt-disc-1",
            "X-Shopify-Hmac-Sha256": _sign_webhook(wh_body, "wh_fix"),
        },
    )
    assert r_wh_disc.status_code == 401

    # 5. SSE stream + UsageReservation settled as 'settled' (not stuck in 'reserved')
    r_conn2 = isolated_app.post(
        "/api/connectors/shopify/connect",
        json={"shop_domain": "fixshop.myshopify.com", "access_token": "shpat_fix_2", "use_fixture": True},
        headers=admin_hdrs,
    )
    assert r_conn2.status_code == 200
    r_sess = isolated_app.post("/api/widget/session", json={"public_key": wk.public_key}, headers={"Origin": "http://localhost:5173"})
    assert r_sess.status_code == 200
    r_sse = isolated_app.post(
        "/api/widget/chat",
        json={"session_token": r_sess.json()["session_token"], "query": "Where is order #1001 for alice@northstar.example?", "stream": True},
        headers={"Origin": "http://localhost:5173"},
    )
    assert r_sse.status_code == 200
    assert '"done": true' in r_sse.text
    res_rows = isolated_db.query(models.UsageReservation).filter(models.UsageReservation.tenant_id == tenant.id).all()
    assert all(r.status == "settled" for r in res_rows)
