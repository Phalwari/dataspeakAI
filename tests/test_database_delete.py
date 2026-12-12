"""Deleting a database connection that other rows still point at.

The baseline migration builds the schema from models.py, where five tables reference
database_connections without an ON DELETE rule. Postgres refuses the delete while any of
those rows exist (it used to surface as "Failed to delete database", for example on a
Shopify database that had been queried). SQLite only enforces foreign keys with
PRAGMA foreign_keys=ON, so these tests switch it on to behave like production.
"""
import os
import sys

import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import models  # noqa: E402


def _fk_enforcing_session(tmp_path):
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'db_delete.db'}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    models.Base.metadata.create_all(bind=engine)
    return engine, sessionmaker(bind=engine, autocommit=False, autoflush=False)


def _client_for(Session):
    from fastapi.testclient import TestClient
    from database import get_db
    from main import app

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return app, TestClient(app)


def _seed(Session):
    db = Session()
    tenant = models.Tenant(name="ShopCo", status="active")
    db.add(tenant)
    db.flush()
    admin = models.User(tenant_id=tenant.id, email="admin@shop.io", hashed_password="x", role="Admin", is_active=True, is_verified=True, token_version=0)
    analyst = models.User(tenant_id=tenant.id, email="analyst@shop.io", hashed_password="x", role="Analyst", is_active=True, is_verified=True, token_version=0)
    conn = models.DatabaseConnection(tenant_id=tenant.id, name="Shopify (shop.myshopify.com)", db_type="sqlite", database="/nonexistent/shopify.db")
    other = models.DatabaseConnection(tenant_id=tenant.id, name="Warehouse", db_type="sqlite", database="/nonexistent/other.db")
    db.add_all([admin, analyst, conn, other])
    db.flush()
    inst = models.ConnectorInstallation(tenant_id=tenant.id, provider="shopify", external_account_id="shop.myshopify.com", status="active", database_connection_id=conn.id, encrypted_credentials="enc-token", encrypted_webhook_secret="enc-secret")
    kpi = models.KpiDefinition(tenant_id=tenant.id, connection_id=conn.id, kpi_title="Revenue", target_column="total_price")
    db.add_all([
        inst,
        kpi,
        models.QueryLog(tenant_id=tenant.id, user_id=admin.id, database_id=conn.id),
        models.QueryLog(tenant_id=tenant.id, user_id=admin.id, database_id=other.id),
        models.UserDatabaseAccess(user_id=analyst.id, database_id=conn.id),
        models.UserDatabaseAccess(user_id=analyst.id, database_id=other.id),
        models.SchemaRegistry(connection_id=conn.id, table_name="orders", column_name="id", data_type="INTEGER"),
        models.DashboardLayout(tenant_id=tenant.id, connection_id=conn.id),
    ])
    db.flush()
    rule = models.AlertRule(tenant_id=tenant.id, name="Revenue drop", kpi_id=kpi.id, connection_id=conn.id)
    db.add(rule)
    db.commit()
    ids = {"tenant": tenant.id, "admin": admin.email, "conn": conn.id, "other": other.id, "inst": inst.id, "kpi": kpi.id, "rule": rule.id}
    db.close()
    return ids


def test_delete_database_with_history_and_grants_succeeds(tmp_path):
    from auth import create_access_token

    engine, Session = _fk_enforcing_session(tmp_path)
    ids = _seed(Session)
    app, client = _client_for(Session)
    token = create_access_token({"sub": ids["admin"], "tenant_id": ids["tenant"], "role": "Admin", "tv": 0})
    try:
        with client:
            res = client.delete(f"/api/databases/{ids['conn']}", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["message"] == "Database deleted successfully"
        # Shopify fed this database, so it is disconnected too: no later sync brings it back.
        assert body["connector_disconnected"] is True

        db = Session()
        assert db.get(models.DatabaseConnection, ids["conn"]) is None
        # Query history is kept (monthly quota counts it), unlinked from the deleted source.
        logs = db.query(models.QueryLog).order_by(models.QueryLog.id).all()
        assert [log.database_id for log in logs] == [None, ids["other"]]
        # Grants, the column registry and KPIs only existed for this source.
        assert [a.database_id for a in db.query(models.UserDatabaseAccess).all()] == [ids["other"]]
        assert db.query(models.SchemaRegistry).count() == 0
        assert db.query(models.KpiDefinition).count() == 0
        assert db.query(models.DashboardLayout).one().connection_id is None
        rule = db.get(models.AlertRule, ids["rule"])
        assert rule.kpi_id is None and rule.connection_id is None
        inst = db.get(models.ConnectorInstallation, ids["inst"])
        assert inst.database_connection_id is None
        assert inst.status == "disconnected"
        assert inst.encrypted_credentials is None and inst.encrypted_webhook_secret is None
        # The other database is untouched.
        assert db.get(models.DatabaseConnection, ids["other"]) is not None
        db.close()
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_delete_database_cross_tenant_is_404(tmp_path):
    from auth import create_access_token

    engine, Session = _fk_enforcing_session(tmp_path)
    ids = _seed(Session)
    db = Session()
    other_tenant = models.Tenant(name="Other", status="active")
    db.add(other_tenant)
    db.flush()
    outsider = models.User(tenant_id=other_tenant.id, email="admin@other.io", hashed_password="x", role="Admin", is_active=True, is_verified=True, token_version=0)
    db.add(outsider)
    db.commit()
    token = create_access_token({"sub": outsider.email, "tenant_id": other_tenant.id, "role": "Admin", "tv": 0})
    db.close()
    app, client = _client_for(Session)
    try:
        with client:
            res = client.delete(f"/api/databases/{ids['conn']}", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 404
        db = Session()
        assert db.get(models.DatabaseConnection, ids["conn"]) is not None
        assert db.query(models.QueryLog).filter(models.QueryLog.database_id == ids["conn"]).count() == 1
        db.close()
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_delete_via_connections_route_also_succeeds(tmp_path):
    """DELETE /api/connections/{id} shares the same cleanup."""
    from auth import create_access_token

    engine, Session = _fk_enforcing_session(tmp_path)
    ids = _seed(Session)
    app, client = _client_for(Session)
    token = create_access_token({"sub": ids["admin"], "tenant_id": ids["tenant"], "role": "Admin", "tv": 0})
    try:
        with client:
            res = client.delete(f"/api/connections/{ids['conn']}", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200, res.text
        assert res.json()["connector_disconnected"] is True
        db = Session()
        assert db.get(models.DatabaseConnection, ids["conn"]) is None
        assert db.query(models.QueryLog).filter(models.QueryLog.database_id.is_(None)).count() == 1
        db.close()
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_disconnect_keeps_the_database_and_sync_stops(tmp_path):
    """Disconnect is the opposite choice: Shopify stops syncing, the database stays."""
    from auth import create_access_token

    engine, Session = _fk_enforcing_session(tmp_path)
    ids = _seed(Session)
    app, client = _client_for(Session)
    token = create_access_token({"sub": ids["admin"], "tenant_id": ids["tenant"], "role": "Admin", "tv": 0})
    try:
        with client:
            res = client.delete(f"/api/connectors/{ids['inst']}", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "disconnected"

        from services.connectors.shopify_connector import sync_connector_installation

        db = Session()
        inst = db.get(models.ConnectorInstallation, ids["inst"])
        assert inst.status == "disconnected"
        assert inst.database_connection_id == ids["conn"]
        assert db.get(models.DatabaseConnection, ids["conn"]) is not None
        result = sync_connector_installation(db, ids["inst"], sync_type="incremental", override_bundle={})
        assert result["status"] == "skipped"
        assert db.get(models.DatabaseConnection, ids["conn"]) is not None
        db.close()
    finally:
        app.dependency_overrides.clear()
