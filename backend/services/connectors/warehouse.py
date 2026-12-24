"""Isolated per-tenant SQLite warehouse manager for external connectors (FE-3)."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from sqlalchemy.orm import Session

import models
from dependencies import assert_database_capacity
from services import connection_factory as cf
from services.storage import StorageAdapter, get_storage_service


WAREHOUSE_DDL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS customers (
    id TEXT PRIMARY KEY,
    email TEXT,
    phone TEXT,
    shipping_address TEXT,
    first_name TEXT,
    last_name TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT,
    status TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS product_variants (
    id TEXT PRIMARY KEY,
    product_id TEXT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    sku TEXT,
    title TEXT,
    price REAL,
    inventory_item_id TEXT
);

CREATE TABLE IF NOT EXISTS inventory_levels (
    id TEXT PRIMARY KEY,
    variant_id TEXT NOT NULL REFERENCES product_variants(id) ON DELETE CASCADE,
    location_name TEXT,
    available INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    order_number TEXT NOT NULL UNIQUE,
    customer_id TEXT REFERENCES customers(id) ON DELETE SET NULL,
    total_amount REAL NOT NULL DEFAULT 0.0,
    currency TEXT,
    order_status TEXT,
    fulfillment_status TEXT,
    tracking_url TEXT,
    estimated_delivery TEXT,
    order_date TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS order_line_items (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id TEXT REFERENCES products(id) ON DELETE SET NULL,
    variant_id TEXT REFERENCES product_variants(id) ON DELETE SET NULL,
    title TEXT,
    category TEXT,
    quantity INTEGER NOT NULL DEFAULT 1,
    unit_price REAL NOT NULL DEFAULT 0.0,
    line_total REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS refunds (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    amount REAL NOT NULL DEFAULT 0.0,
    reason TEXT,
    created_at TEXT
);
"""


class ConnectorWarehouseManager:
    """Manages physically isolated per-tenant SQLite warehouses and storage snapshots."""

    def __init__(self, storage: Optional[StorageAdapter] = None) -> None:
        self._storage = storage

    @property
    def storage(self) -> StorageAdapter:
        if self._storage is None:
            self._storage = get_storage_service()
        return self._storage

    @staticmethod
    def validate_filename(filename: str) -> Path:
        """Validate a relative SQLite filename against the NR-1.2-A sandbox root."""
        return Path(cf.DatabaseConnectionFactory.validate_sqlite_path(filename))

    @classmethod
    def warehouse_filename(cls, tenant_id: int, installation_id: int, provider: str = "shopify") -> str:
        safe_provider = "".join(ch for ch in provider.lower() if ch.isalnum() or ch == "_") or "connector"
        return f"{safe_provider}_t{int(tenant_id)}_{int(installation_id)}.db"

    @classmethod
    def warehouse_path(cls, tenant_id: int, installation_id: int, provider: str = "shopify") -> Path:
        return cls.validate_filename(cls.warehouse_filename(tenant_id, installation_id, provider))

    @staticmethod
    def storage_key(tenant_id: int, installation_id: int) -> str:
        return f"connectors/{int(tenant_id)}/{int(installation_id)}/warehouse.db"

    def ensure_local_warehouse(
        self, tenant_id: int, installation_id: int, provider: str = "shopify"
    ) -> Path:
        """Ensure the local SQLite warehouse exists, restoring from object storage if missing."""
        path = self.warehouse_path(tenant_id, installation_id, provider)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            raw = self.storage.get_bytes(self.storage_key(tenant_id, installation_id))
            if raw:
                path.write_bytes(raw)
        if (provider or "shopify").strip().lower() == "shopify":
            with closing(sqlite3.connect(path)) as conn:
                conn.executescript(WAREHOUSE_DDL)
                conn.commit()
        return path

    def snapshot_warehouse(
        self, tenant_id: int, installation_id: int, provider: str = "shopify"
    ) -> str:
        """Upload the current local SQLite warehouse bytes to object storage."""
        path = self.warehouse_path(tenant_id, installation_id, provider)
        key = self.storage_key(tenant_id, installation_id)
        if path.exists():
            self.storage.put_bytes(key, path.read_bytes(), content_type="application/x-sqlite3")
        return key

    @staticmethod
    def _upsert_rows(
        conn: sqlite3.Connection,
        sql: str,
        rows: Iterable[tuple[Any, ...]],
    ) -> int:
        batch = list(rows)
        if not batch:
            return 0
        conn.executemany(sql, batch)
        return len(batch)

    def upsert_bundle(self, path: Path, bundle: Dict[str, list[Dict[str, Any]]]) -> int:
        """Idempotently upsert normalized Shopify entities into the isolated SQLite warehouse."""
        count = 0
        with closing(sqlite3.connect(path)) as conn:
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.executescript(WAREHOUSE_DDL)

            count += self._upsert_rows(
                conn,
                """
                INSERT INTO customers (id, email, phone, shipping_address, first_name, last_name, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    email=COALESCE(excluded.email, customers.email),
                    phone=COALESCE(excluded.phone, customers.phone),
                    shipping_address=COALESCE(excluded.shipping_address, customers.shipping_address),
                    first_name=COALESCE(excluded.first_name, customers.first_name),
                    last_name=COALESCE(excluded.last_name, customers.last_name),
                    updated_at=COALESCE(excluded.updated_at, customers.updated_at)
                """,
                [
                    (
                        r["id"],
                        r.get("email"),
                        r.get("phone"),
                        r.get("shipping_address"),
                        r.get("first_name"),
                        r.get("last_name"),
                        r.get("created_at"),
                        r.get("updated_at"),
                    )
                    for r in bundle.get("customers", [])
                ],
            )

            count += self._upsert_rows(
                conn,
                """
                INSERT INTO products (id, title, category, status, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title=excluded.title,
                    category=excluded.category,
                    status=excluded.status,
                    updated_at=excluded.updated_at
                """,
                [
                    (r["id"], r["title"], r.get("category"), r.get("status"), r.get("updated_at"))
                    for r in bundle.get("products", [])
                ],
            )

            count += self._upsert_rows(
                conn,
                """
                INSERT INTO product_variants (id, product_id, sku, title, price, inventory_item_id)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    product_id=excluded.product_id,
                    sku=excluded.sku,
                    title=excluded.title,
                    price=excluded.price,
                    inventory_item_id=excluded.inventory_item_id
                """,
                [
                    (
                        r["id"],
                        r["product_id"],
                        r.get("sku"),
                        r.get("title"),
                        float(r.get("price") or 0.0),
                        r.get("inventory_item_id"),
                    )
                    for r in bundle.get("product_variants", [])
                ],
            )

            count += self._upsert_rows(
                conn,
                """
                INSERT INTO inventory_levels (id, variant_id, location_name, available, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    variant_id=excluded.variant_id,
                    location_name=excluded.location_name,
                    available=excluded.available,
                    updated_at=excluded.updated_at
                """,
                [
                    (
                        r["id"],
                        r["variant_id"],
                        r.get("location_name"),
                        int(r.get("available") or 0),
                        r.get("updated_at"),
                    )
                    for r in bundle.get("inventory_levels", [])
                ],
            )

            count += self._upsert_rows(
                conn,
                """
                INSERT INTO orders (
                    id, order_number, customer_id, total_amount, currency,
                    order_status, fulfillment_status, tracking_url, estimated_delivery,
                    order_date, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    order_number=excluded.order_number,
                    customer_id=COALESCE(excluded.customer_id, orders.customer_id),
                    total_amount=excluded.total_amount,
                    currency=excluded.currency,
                    order_status=COALESCE(excluded.order_status, orders.order_status),
                    fulfillment_status=COALESCE(excluded.fulfillment_status, orders.fulfillment_status),
                    tracking_url=COALESCE(excluded.tracking_url, orders.tracking_url),
                    estimated_delivery=COALESCE(excluded.estimated_delivery, orders.estimated_delivery),
                    order_date=COALESCE(excluded.order_date, orders.order_date),
                    updated_at=COALESCE(excluded.updated_at, orders.updated_at)
                """,
                [
                    (
                        r["id"],
                        str(r["order_number"]).lstrip("#"),
                        r.get("customer_id"),
                        float(r.get("total_amount") or 0.0),
                        r.get("currency") or "USD",
                        r.get("order_status"),
                        r.get("fulfillment_status"),
                        r.get("tracking_url"),
                        r.get("estimated_delivery"),
                        r.get("order_date"),
                        r.get("updated_at"),
                    )
                    for r in bundle.get("orders", [])
                ],
            )

            count += self._upsert_rows(
                conn,
                """
                INSERT INTO order_line_items (
                    id, order_id, product_id, variant_id, title, category, quantity, unit_price, line_total
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    order_id=excluded.order_id,
                    product_id=excluded.product_id,
                    variant_id=excluded.variant_id,
                    title=excluded.title,
                    category=excluded.category,
                    quantity=excluded.quantity,
                    unit_price=excluded.unit_price,
                    line_total=excluded.line_total
                """,
                [
                    (
                        r["id"],
                        r["order_id"],
                        r.get("product_id"),
                        r.get("variant_id"),
                        r.get("title"),
                        r.get("category"),
                        int(r.get("quantity") or 1),
                        float(r.get("unit_price") or 0.0),
                        float(r.get("line_total") or 0.0),
                    )
                    for r in bundle.get("order_line_items", [])
                ],
            )

            count += self._upsert_rows(
                conn,
                """
                INSERT INTO refunds (id, order_id, amount, reason, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    order_id=excluded.order_id,
                    amount=excluded.amount,
                    reason=excluded.reason,
                    created_at=excluded.created_at
                """,
                [
                    (r["id"], r["order_id"], float(r.get("amount") or 0.0), r.get("reason"), r.get("created_at"))
                    for r in bundle.get("refunds", [])
                ],
            )
            conn.commit()
        return count

    def upsert_provider_bundle(
        self,
        provider: str,
        path: Path,
        bundle: Dict[str, list[Dict[str, Any]]],
    ) -> int:
        """Create provider-specific SQLite tables and upsert normalized records (SI-3.1-B)."""
        prov = (provider or "").strip().lower()
        if prov == "shopify":
            return self.upsert_bundle(path, bundle)

        count = 0
        with sqlite3.connect(str(path)) as conn:
            if prov == "zendesk":
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS tickets (
                        id TEXT PRIMARY KEY,
                        subject TEXT,
                        status TEXT,
                        priority TEXT,
                        requester_id TEXT,
                        organization_id TEXT,
                        created_at TEXT,
                        updated_at TEXT
                    );
                    CREATE TABLE IF NOT EXISTS users (
                        id TEXT PRIMARY KEY,
                        name TEXT,
                        email TEXT,
                        phone TEXT,
                        role TEXT,
                        organization_id TEXT
                    );
                    CREATE TABLE IF NOT EXISTS organizations (
                        id TEXT PRIMARY KEY,
                        name TEXT,
                        domain TEXT
                    );
                    """
                )
                count += self._upsert_rows(
                    conn,
                    "INSERT OR REPLACE INTO tickets (id, subject, status, priority, requester_id, organization_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (
                            str(r.get("id")),
                            r.get("subject"),
                            r.get("status"),
                            r.get("priority"),
                            str(r.get("requester_id") or ""),
                            str(r.get("organization_id") or ""),
                            r.get("created_at"),
                            r.get("updated_at"),
                        )
                        for r in (bundle.get("tickets") or [])
                    ],
                )
                count += self._upsert_rows(
                    conn,
                    "INSERT OR REPLACE INTO users (id, name, email, phone, role, organization_id) VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (
                            str(r.get("id")),
                            r.get("name"),
                            r.get("email"),
                            r.get("phone"),
                            r.get("role"),
                            str(r.get("organization_id") or ""),
                        )
                        for r in (bundle.get("users") or [])
                    ],
                )
                count += self._upsert_rows(
                    conn,
                    "INSERT OR REPLACE INTO organizations (id, name, domain) VALUES (?, ?, ?)",
                    [
                        (str(r.get("id")), r.get("name"), r.get("domain"))
                        for r in (bundle.get("organizations") or [])
                    ],
                )
            elif prov == "jira":
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS issues (
                        id TEXT PRIMARY KEY,
                        issue_key TEXT,
                        project_key TEXT,
                        summary TEXT,
                        status TEXT,
                        issue_type TEXT,
                        assignee TEXT,
                        created_at TEXT,
                        updated_at TEXT
                    );
                    CREATE TABLE IF NOT EXISTS projects (
                        id TEXT PRIMARY KEY,
                        project_key TEXT,
                        name TEXT
                    );
                    """
                )
                count += self._upsert_rows(
                    conn,
                    "INSERT OR REPLACE INTO issues (id, issue_key, project_key, summary, status, issue_type, assignee, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (
                            str(r.get("id") or r.get("key")),
                            r.get("key") or r.get("issue_key"),
                            r.get("project_key") or r.get("project"),
                            r.get("summary"),
                            r.get("status"),
                            r.get("issue_type"),
                            r.get("assignee"),
                            r.get("created_at"),
                            r.get("updated_at"),
                        )
                        for r in (bundle.get("issues") or [])
                    ],
                )
                count += self._upsert_rows(
                    conn,
                    "INSERT OR REPLACE INTO projects (id, project_key, name) VALUES (?, ?, ?)",
                    [
                        (str(r.get("id") or r.get("key")), r.get("key") or r.get("project_key"), r.get("name"))
                        for r in (bundle.get("projects") or [])
                    ],
                )
            elif prov == "hubspot":
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS contacts (
                        id TEXT PRIMARY KEY,
                        first_name TEXT,
                        last_name TEXT,
                        email TEXT,
                        phone TEXT,
                        company_id TEXT
                    );
                    CREATE TABLE IF NOT EXISTS companies (
                        id TEXT PRIMARY KEY,
                        name TEXT,
                        domain TEXT,
                        industry TEXT
                    );
                    CREATE TABLE IF NOT EXISTS deals (
                        id TEXT PRIMARY KEY,
                        deal_name TEXT,
                        stage TEXT,
                        amount REAL,
                        company_id TEXT,
                        close_date TEXT
                    );
                    """
                )
                count += self._upsert_rows(
                    conn,
                    "INSERT OR REPLACE INTO contacts (id, first_name, last_name, email, phone, company_id) VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (
                            str(r.get("id")),
                            r.get("first_name"),
                            r.get("last_name"),
                            r.get("email"),
                            r.get("phone"),
                            str(r.get("company_id") or ""),
                        )
                        for r in (bundle.get("contacts") or [])
                    ],
                )
                count += self._upsert_rows(
                    conn,
                    "INSERT OR REPLACE INTO companies (id, name, domain, industry) VALUES (?, ?, ?, ?)",
                    [
                        (str(r.get("id")), r.get("name"), r.get("domain"), r.get("industry"))
                        for r in (bundle.get("companies") or [])
                    ],
                )
                count += self._upsert_rows(
                    conn,
                    "INSERT OR REPLACE INTO deals (id, deal_name, stage, amount, company_id, close_date) VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (
                            str(r.get("id")),
                            r.get("deal_name") or r.get("name"),
                            r.get("stage"),
                            float(r.get("amount") or 0.0),
                            str(r.get("company_id") or ""),
                            r.get("close_date"),
                        )
                        for r in (bundle.get("deals") or [])
                    ],
                )
            elif prov == "salesforce":
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS accounts (
                        id TEXT PRIMARY KEY,
                        name TEXT,
                        domain TEXT,
                        industry TEXT,
                        annual_revenue REAL
                    );
                    CREATE TABLE IF NOT EXISTS contacts (
                        id TEXT PRIMARY KEY,
                        name TEXT,
                        email TEXT,
                        phone TEXT,
                        mobile_phone TEXT,
                        account_id TEXT
                    );
                    CREATE TABLE IF NOT EXISTS opportunities (
                        id TEXT PRIMARY KEY,
                        name TEXT,
                        stage TEXT,
                        amount REAL,
                        account_id TEXT,
                        close_date TEXT
                    );
                    CREATE TABLE IF NOT EXISTS cases (
                        id TEXT PRIMARY KEY,
                        case_number TEXT,
                        subject TEXT,
                        status TEXT,
                        account_id TEXT
                    );
                    """
                )
                count += self._upsert_rows(
                    conn,
                    "INSERT OR REPLACE INTO accounts (id, name, domain, industry, annual_revenue) VALUES (?, ?, ?, ?, ?)",
                    [
                        (
                            str(r.get("id")),
                            r.get("name"),
                            r.get("domain"),
                            r.get("industry"),
                            float(r.get("annual_revenue") or 0.0),
                        )
                        for r in (bundle.get("accounts") or [])
                    ],
                )
                count += self._upsert_rows(
                    conn,
                    "INSERT OR REPLACE INTO contacts (id, name, email, phone, mobile_phone, account_id) VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (
                            str(r.get("id")),
                            r.get("name"),
                            r.get("email"),
                            r.get("phone"),
                            r.get("mobile_phone"),
                            str(r.get("account_id") or ""),
                        )
                        for r in (bundle.get("contacts") or [])
                    ],
                )
                count += self._upsert_rows(
                    conn,
                    "INSERT OR REPLACE INTO opportunities (id, name, stage, amount, account_id, close_date) VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (
                            str(r.get("id")),
                            r.get("name"),
                            r.get("stage"),
                            float(r.get("amount") or 0.0),
                            str(r.get("account_id") or ""),
                            r.get("close_date"),
                        )
                        for r in (bundle.get("opportunities") or [])
                    ],
                )
                count += self._upsert_rows(
                    conn,
                    "INSERT OR REPLACE INTO cases (id, case_number, subject, status, account_id) VALUES (?, ?, ?, ?, ?)",
                    [
                        (
                            str(r.get("id")),
                            r.get("case_number"),
                            r.get("subject"),
                            r.get("status"),
                            str(r.get("account_id") or ""),
                        )
                        for r in (bundle.get("cases") or [])
                    ],
                )
            else:
                raise ValueError(f"Unsupported connector warehouse provider: '{provider}'")
            conn.commit()
        return count

    def register_database_connection(
        self,
        db: Session,
        *,
        tenant_id: int,
        installation: models.ConnectorInstallation,
        shop_domain: str,
        display_label: Optional[str] = None,
    ) -> models.DatabaseConnection:
        """Register or refresh the isolated SQLite warehouse as a DatabaseConnection with ERD, joins, and PII."""
        provider = (installation.provider or "shopify").strip().lower()
        wh_path = self.ensure_local_warehouse(
            tenant_id=tenant_id,
            installation_id=installation.id,
            provider=provider,
        )
        db_conn = None
        if installation.database_connection_id:
            db_conn = (
                db.query(models.DatabaseConnection)
                .filter(
                    models.DatabaseConnection.id == installation.database_connection_id,
                    models.DatabaseConnection.tenant_id == tenant_id,
                )
                .first()
            )
        if db_conn is None:
            assert_database_capacity(db, tenant_id)
            label = display_label or f"{provider.capitalize()} ({shop_domain})"
            db_conn = models.DatabaseConnection(
                tenant_id=tenant_id,
                name=label,
                db_type="sqlite",
                database=str(wh_path),
            )
            db.add(db_conn)
            db.commit()
            db.refresh(db_conn)
            installation.database_connection_id = db_conn.id
            db.commit()
        else:
            db_conn.database = str(wh_path)
            db_conn.insights_cache_version = int(db_conn.insights_cache_version or 0) + 1
            db.commit()

        from services.erd_service import (
            build_erd_connection_url,
            create_erd_engine,
            reflect_schema,
            sync_schema_catalog,
        )
        from services.join_service import sync_joins_from_catalog
        from services.schema_profiler import profile_database_schema

        erd_url = build_erd_connection_url(db_conn)
        erd_engine = create_erd_engine(erd_url, "sqlite")
        try:
            reflected = reflect_schema(erd_engine, schema=None)
        finally:
            erd_engine.dispose()

        db_schema = sync_schema_catalog(db, db_conn, None, reflected)
        profile_database_schema(db_conn, db)
        sync_joins_from_catalog(db, connection_id=db_conn.id, tenant_id=tenant_id)

        # Force PII flags on sensitive customer/contact/user columns across all providers
        pii_tables_by_provider = {
            "shopify": ("customers",),
            "zendesk": ("users",),
            "hubspot": ("contacts",),
            "salesforce": ("contacts",),
        }
        pii_tables = pii_tables_by_provider.get(provider, ())
        pii_targets = {"email", "phone", "mobile_phone", "shipping_address", "ssn"}
        if pii_tables:
            cols = (
                db.query(models.ColumnMetadata)
                .join(models.TableMetadata, models.ColumnMetadata.table_id == models.TableMetadata.id)
                .filter(
                    models.TableMetadata.schema_id == db_schema.id,
                    models.TableMetadata.table_name.in_(pii_tables),
                    models.ColumnMetadata.column_name.in_(pii_targets),
                )
                .all()
            )
            for col in cols:
                col.is_pii = True
        db.commit()
        return db_conn
