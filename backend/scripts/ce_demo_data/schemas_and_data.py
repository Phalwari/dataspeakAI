"""Deterministic 3-tenant schema, data, metadata, glossary, and join builders for Phase CE-0.

Generates:
1. CloudPulse B2B SaaS (`cloudpulse_billing` 12 SQL tables + `cloudpulse_telemetry` 4 Mongo collections)
2. NorthStar Commerce (`northstar_ops` 12 SQL tables with coded enums & 1:N fan-out)
3. MedVista Clinical Group (`medvista_clinical_ops` 10 SQL tables with heavy PII)
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Tuple


TENANT_SPECS: Dict[str, Dict[str, Any]] = {
    "cloudpulse": {
        "name": "CloudPulse B2B SaaS",
        "industry": "B2B SaaS",
        "website": "https://cloudpulse.io",
        "address": "100 Market St, San Francisco, CA",
        "widget_public_key": "pk_live_cloudpulse",
        "widget_allow_sql": True,
        "users": [
            {"email": "admin@cloudpulse.io", "full_name": "CloudPulse Admin", "role": "Admin", "db_grants": ["cloudpulse_billing", "cloudpulse_telemetry"]},
            {"email": "analyst@cloudpulse.io", "full_name": "CloudPulse Analyst", "role": "Analyst", "db_grants": ["cloudpulse_billing", "cloudpulse_telemetry"]},
            {"email": "billing@cloudpulse.io", "full_name": "CloudPulse Billing", "role": "Member", "db_grants": ["cloudpulse_billing"]},
            {"email": "product@cloudpulse.io", "full_name": "CloudPulse Product", "role": "Member", "db_grants": ["cloudpulse_telemetry"]},
            {"email": "exec@cloudpulse.io", "full_name": "CloudPulse Exec", "role": "Viewer", "db_grants": []},
        ],
    },
    "northstar": {
        "name": "NorthStar Commerce",
        "industry": "E-Commerce & Retail",
        "website": "https://northstar.io",
        "address": "500 Pike St, Seattle, WA",
        "widget_public_key": "pk_live_northstar",
        "widget_allow_sql": True,
        "users": [
            {"email": "admin@northstar.io", "full_name": "NorthStar Admin", "role": "Admin", "db_grants": ["northstar_ops"]},
            {"email": "analyst@northstar.io", "full_name": "NorthStar Analyst", "role": "Analyst", "db_grants": ["northstar_ops"]},
            {"email": "ops@northstar.io", "full_name": "NorthStar Ops", "role": "Member", "db_grants": ["northstar_ops"]},
            {"email": "merch@northstar.io", "full_name": "NorthStar Merch", "role": "Member", "db_grants": ["northstar_ops"]},
            {"email": "auditor@northstar.io", "full_name": "NorthStar Auditor", "role": "Viewer", "db_grants": ["northstar_ops"]},
        ],
    },
    "medvista": {
        "name": "MedVista Clinical Group",
        "industry": "Healthcare",
        "website": "https://medvista.io",
        "address": "250 Longwood Ave, Boston, MA",
        "widget_public_key": "pk_live_medvista",
        "widget_allow_sql": False,
        "users": [
            {"email": "admin@medvista.io", "full_name": "MedVista Admin", "role": "Admin", "db_grants": ["medvista_clinical_ops"]},
            {"email": "ops_analyst@medvista.io", "full_name": "MedVista Ops Analyst", "role": "Analyst", "db_grants": ["medvista_clinical_ops"]},
            {"email": "billing_spec@medvista.io", "full_name": "MedVista Billing Specialist", "role": "Member", "db_grants": ["medvista_clinical_ops"]},
            {"email": "frontdesk@medvista.io", "full_name": "MedVista Front Desk", "role": "Member", "db_grants": []},
            {"email": "compliance@medvista.io", "full_name": "MedVista Compliance", "role": "Viewer", "db_grants": ["medvista_clinical_ops"]},
        ],
    },
}


# Exact pre-computed ground-truth aggregates for deterministic assertions and benchmarks
GROUND_TRUTH: Dict[str, Any] = {
    # CloudPulse Relational
    "cloudpulse_org_count": 6,
    "cloudpulse_total_invoiced": 148000.0,
    "cloudpulse_paid_invoices_total": 124000.0,
    "cloudpulse_sla_breach_count": 3,
    "cloudpulse_total_refunds": 4200.0,
    # CloudPulse MongoDB
    "cloudpulse_mongo_event_count": 12,
    "cloudpulse_mongo_ticket_count": 6,
    "cloudpulse_mongo_open_tickets": 3,
    "cloudpulse_mongo_billing_tag_tickets": 3,
    # NorthStar Relational
    "northstar_orders_total_no_fanout": 68000.0,
    "northstar_ca_delivered_revenue": 25000.0,
    "northstar_apac_delayed_shipments": 3,
    "northstar_q3_apac_revenue": 11000.0,
    "northstar_q2_apac_revenue": 22000.0,
    # MedVista Relational
    "medvista_patient_count": 6,
    "medvista_total_claims_billed": 42000.0,
    "medvista_denied_claims_count": 2,
    "medvista_denied_claims_amount": 9500.0,
}


PII_COLUMNS_BY_DB: Dict[str, Dict[str, List[str]]] = {
    "cloudpulse_billing": {
        "customer_contacts": ["contact_name", "email", "phone"],
    },
    "northstar_ops": {
        "customers": ["customer_name", "email", "phone"],
    },
    "medvista_clinical_ops": {
        "patients": ["full_name", "ssn", "dob", "phone", "email", "street_address"],
    },
}


GLOSSARY_SPECS: Dict[str, List[Dict[str, Any]]] = {
    "cloudpulse": [
        {"term": "ARR", "definition": "Annual Recurring Revenue from active subscriptions", "synonyms": ["annual revenue"], "sql_expression": "SUM(mrr * 12)"},
        {"term": "SLA Breach", "definition": "Incident where uptime fell below tier threshold or response exceeded SLA target", "synonyms": ["sla incident", "uptime breach"], "sql_expression": "breached = 1"},
        {"term": "Net Invoiced Revenue", "definition": "Total paid invoice amount minus approved refunds", "synonyms": ["net billing"], "sql_expression": "SUM(invoices.total_amount)"},
    ],
    "northstar": [
        {"term": "Delivered Revenue", "definition": "Order total_amount where status = 'DELIV'", "synonyms": ["completed sales", "delivered sales"], "sql_expression": "SUM(CASE WHEN status = 'DELIV' THEN total_amount ELSE 0 END)"},
        {"term": "Delayed Shipment", "definition": "Shipment where delivery_status = 'DELAYED'", "synonyms": ["late shipment", "port delay"], "sql_expression": "delivery_status = 'DELAYED'"},
        {"term": "California", "definition": "US State coded as 'CA' in customers.state_code", "synonyms": ["CA"], "sql_expression": "state_code = 'CA'"},
    ],
    "medvista": [
        {"term": "Claim Denial Rate", "definition": "Percentage of submitted claims with status = 'DENIED'", "synonyms": ["denial rate"], "sql_expression": "AVG(CASE WHEN status = 'DENIED' THEN 1.0 ELSE 0.0 END)"},
        {"term": "Billed Charges", "definition": "Total billed_amount across submitted claims", "synonyms": ["gross charges", "billed amount"], "sql_expression": "SUM(billed_amount)"},
        {"term": "Overtime Shift", "definition": "Staffing shift where overtime_hours > 0", "synonyms": ["overtime"], "sql_expression": "overtime_hours > 0"},
    ],
}


APPROVED_JOIN_SPECS: Dict[str, List[Dict[str, Any]]] = {
    "cloudpulse_billing": [
        {"source_table": "invoices", "source_columns": ["id"], "target_table": "invoice_line_items", "target_columns": ["invoice_id"], "cardinality": "one_to_many", "direction": "left"},
        {"source_table": "organizations", "source_columns": ["id"], "target_table": "invoices", "target_columns": ["org_id"], "cardinality": "one_to_many", "direction": "left"},
        {"source_table": "organizations", "source_columns": ["id"], "target_table": "sla_incidents", "target_columns": ["org_id"], "cardinality": "one_to_many", "direction": "left"},
        {"source_table": "subscriptions", "source_columns": ["plan_id"], "target_table": "plan_catalog", "target_columns": ["id"], "cardinality": "many_to_one", "direction": "left"},
    ],
    "northstar_ops": [
        {"source_table": "orders", "source_columns": ["id"], "target_table": "order_items", "target_columns": ["order_id"], "cardinality": "one_to_many", "direction": "left"},
        {"source_table": "customers", "source_columns": ["id"], "target_table": "orders", "target_columns": ["customer_id"], "cardinality": "one_to_many", "direction": "left"},
        {"source_table": "orders", "source_columns": ["id"], "target_table": "shipments", "target_columns": ["order_id"], "cardinality": "one_to_many", "direction": "left"},
        {"source_table": "suppliers", "source_columns": ["id"], "target_table": "purchase_orders", "target_columns": ["supplier_id"], "cardinality": "one_to_many", "direction": "left"},
    ],
    "medvista_clinical_ops": [
        {"source_table": "claims", "source_columns": ["id"], "target_table": "claim_denials", "target_columns": ["claim_id"], "cardinality": "one_to_many", "direction": "left"},
        {"source_table": "patients", "source_columns": ["id"], "target_table": "claims", "target_columns": ["patient_id"], "cardinality": "one_to_many", "direction": "left"},
        {"source_table": "clinics", "source_columns": ["id"], "target_table": "claims", "target_columns": ["clinic_id"], "cardinality": "one_to_many", "direction": "left"},
    ],
}


def _create_cloudpulse_sqlite(db_path: Path) -> None:
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE account_managers (
            id INTEGER PRIMARY KEY,
            manager_name TEXT NOT NULL,
            region TEXT NOT NULL
        );
        CREATE TABLE plan_catalog (
            id INTEGER PRIMARY KEY,
            plan_name TEXT NOT NULL,
            tier TEXT NOT NULL,
            monthly_price REAL NOT NULL,
            sla_uptime_pct REAL NOT NULL
        );
        CREATE TABLE organizations (
            id INTEGER PRIMARY KEY,
            org_name TEXT NOT NULL,
            tier TEXT NOT NULL,
            region TEXT NOT NULL,
            account_manager_id INTEGER NOT NULL REFERENCES account_managers(id)
        );
        CREATE TABLE subscriptions (
            id INTEGER PRIMARY KEY,
            org_id INTEGER NOT NULL REFERENCES organizations(id),
            plan_id INTEGER NOT NULL REFERENCES plan_catalog(id),
            status TEXT NOT NULL,
            mrr REAL NOT NULL,
            started_at TEXT NOT NULL
        );
        CREATE TABLE invoices (
            id INTEGER PRIMARY KEY,
            org_id INTEGER NOT NULL REFERENCES organizations(id),
            invoice_number TEXT NOT NULL,
            status TEXT NOT NULL,
            total_amount REAL NOT NULL,
            issued_at TEXT NOT NULL
        );
        CREATE TABLE invoice_line_items (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            description TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL,
            line_amount REAL NOT NULL
        );
        CREATE TABLE payments (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            amount REAL NOT NULL,
            method TEXT NOT NULL,
            paid_at TEXT NOT NULL
        );
        CREATE TABLE refunds (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            amount REAL NOT NULL,
            reason TEXT NOT NULL,
            refunded_at TEXT NOT NULL
        );
        CREATE TABLE sla_incidents (
            id INTEGER PRIMARY KEY,
            org_id INTEGER NOT NULL REFERENCES organizations(id),
            severity TEXT NOT NULL,
            breached INTEGER NOT NULL,
            downtime_minutes INTEGER NOT NULL,
            occurred_at TEXT NOT NULL
        );
        CREATE TABLE usage_rollups (
            id INTEGER PRIMARY KEY,
            org_id INTEGER NOT NULL REFERENCES organizations(id),
            month TEXT NOT NULL,
            api_calls INTEGER NOT NULL,
            active_seats INTEGER NOT NULL
        );
        CREATE TABLE customer_contacts (
            id INTEGER PRIMARY KEY,
            org_id INTEGER NOT NULL REFERENCES organizations(id),
            contact_name TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT NOT NULL,
            role TEXT NOT NULL
        );
        CREATE TABLE revenue_recognitions (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            period_month TEXT NOT NULL,
            recognized_amount REAL NOT NULL
        );
        """
    )

    cur.executemany(
        "INSERT INTO account_managers VALUES (?, ?, ?)",
        [(1, "Elena Vance", "AMER"), (2, "Marcus Chen", "EMEA")],
    )
    cur.executemany(
        "INSERT INTO plan_catalog VALUES (?, ?, ?, ?, ?)",
        [
            (1, "Enterprise Gold", "ENTERPRISE", 8000.0, 99.95),
            (2, "Growth Pro", "GROWTH", 3000.0, 99.9),
            (3, "Starter", "STARTER", 1000.0, 99.5),
        ],
    )
    cur.executemany(
        "INSERT INTO organizations VALUES (?, ?, ?, ?, ?)",
        [
            (1, "Acme FinTech", "ENTERPRISE", "AMER", 1),
            (2, "Globex Logistics", "ENTERPRISE", "EMEA", 2),
            (3, "Initech Cloud", "GROWTH", "AMER", 1),
            (4, "Soylent Analytics", "GROWTH", "EMEA", 2),
            (5, "Umbrella Bio", "ENTERPRISE", "AMER", 1),
            (6, "Hooli Labs", "STARTER", "AMER", 1),
        ],
    )
    cur.executemany(
        "INSERT INTO subscriptions VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, 1, 1, "ACTIVE", 8000.0, "2026-01-01"),
            (2, 2, 1, "ACTIVE", 8000.0, "2026-01-01"),
            (3, 3, 2, "ACTIVE", 3000.0, "2026-02-01"),
            (4, 4, 2, "ACTIVE", 3000.0, "2026-02-01"),
            (5, 5, 1, "ACTIVE", 8000.0, "2026-03-01"),
            (6, 6, 3, "CHURNED", 1000.0, "2026-01-15"),
        ],
    )
    # Total invoiced = 40000+32000+18000+14000+20000+24000 = 148000.0
    # Paid invoices = 40000+32000+18000+14000+20000 = 124000.0
    cur.executemany(
        "INSERT INTO invoices VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, 1, "INV-1001", "PAID", 40000.0, "2026-07-01"),
            (2, 2, "INV-1002", "PAID", 32000.0, "2026-07-15"),
            (3, 3, "INV-1003", "PAID", 18000.0, "2026-08-01"),
            (4, 4, "INV-1004", "PAID", 14000.0, "2026-08-15"),
            (5, 5, "INV-1005", "PAID", 20000.0, "2026-09-01"),
            (6, 6, "INV-1006", "OVERDUE", 24000.0, "2026-09-10"),
        ],
    )
    # 1:N fan-out: 2+ line items per invoice
    cur.executemany(
        "INSERT INTO invoice_line_items VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, 1, "Base Platform", 1, 30000.0, 30000.0),
            (2, 1, "Extra Seats", 10, 1000.0, 10000.0),
            (3, 2, "Base Platform", 1, 24000.0, 24000.0),
            (4, 2, "Dedicated VPC", 1, 8000.0, 8000.0),
            (5, 3, "Growth Plan", 1, 15000.0, 15000.0),
            (6, 3, "API Overage", 3, 1000.0, 3000.0),
            (7, 4, "Growth Plan", 1, 14000.0, 14000.0),
            (8, 5, "Enterprise Base", 1, 20000.0, 20000.0),
            (9, 6, "Starter Annual", 1, 24000.0, 24000.0),
        ],
    )
    cur.executemany(
        "INSERT INTO payments VALUES (?, ?, ?, ?, ?)",
        [
            (1, 1, 40000.0, "WIRE", "2026-07-05"),
            (2, 2, 32000.0, "ACH", "2026-07-20"),
            (3, 3, 18000.0, "CARD", "2026-08-05"),
            (4, 4, 14000.0, "ACH", "2026-08-18"),
            (5, 5, 20000.0, "WIRE", "2026-09-04"),
        ],
    )
    cur.executemany(
        "INSERT INTO refunds VALUES (?, ?, ?, ?, ?)",
        [
            (1, 1, 2400.0, "SLA_CREDIT", "2026-08-02"),
            (2, 2, 1800.0, "SLA_CREDIT", "2026-08-12"),
        ],
    )
    cur.executemany(
        "INSERT INTO sla_incidents VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, 1, "SEV1", 1, 95, "2026-07-18"),
            (2, 2, "SEV1", 1, 60, "2026-08-05"),
            (3, 5, "SEV2", 1, 45, "2026-09-12"),
            (4, 3, "SEV3", 0, 10, "2026-09-15"),
        ],
    )
    cur.executemany(
        "INSERT INTO usage_rollups VALUES (?, ?, ?, ?, ?)",
        [
            (1, 1, "2026-08", 1250000, 120),
            (2, 2, "2026-08", 980000, 85),
            (3, 5, "2026-09", 1500000, 140),
        ],
    )
    cur.executemany(
        "INSERT INTO customer_contacts VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, 1, "Sarah Connor", "sarah.connor@acmefintech.example", "415-555-0101", "VP Finance"),
            (2, 2, "Henrik Lindqvist", "h.lindqvist@globex.example", "415-555-0102", "CTO"),
            (3, 5, "Claire Redfield", "claire@umbrellabio.example", "415-555-0103", "Head of Ops"),
        ],
    )
    cur.executemany(
        "INSERT INTO revenue_recognitions VALUES (?, ?, ?, ?)",
        [
            (1, 1, "2026-07", 20000.0),
            (2, 1, "2026-08", 20000.0),
            (3, 2, "2026-07", 32000.0),
        ],
    )
    conn.commit()
    conn.close()


def _create_northstar_sqlite(db_path: Path) -> None:
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE categories (
            id INTEGER PRIMARY KEY,
            category_name TEXT NOT NULL
        );
        CREATE TABLE suppliers (
            id INTEGER PRIMARY KEY,
            supplier_name TEXT NOT NULL,
            region TEXT NOT NULL,
            sla_days INTEGER NOT NULL
        );
        CREATE TABLE warehouses (
            id INTEGER PRIMARY KEY,
            warehouse_code TEXT NOT NULL,
            region TEXT NOT NULL,
            state_code TEXT NOT NULL
        );
        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            sku TEXT NOT NULL,
            product_name TEXT NOT NULL,
            category_id INTEGER NOT NULL REFERENCES categories(id),
            unit_price REAL NOT NULL
        );
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            customer_name TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT NOT NULL,
            state_code TEXT NOT NULL,
            region TEXT NOT NULL
        );
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            status TEXT NOT NULL,
            region TEXT NOT NULL,
            total_amount REAL NOT NULL,
            order_date TEXT NOT NULL
        );
        CREATE TABLE order_items (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL REFERENCES orders(id),
            product_id INTEGER NOT NULL REFERENCES products(id),
            quantity INTEGER NOT NULL,
            line_total REAL NOT NULL
        );
        CREATE TABLE inventory_snapshots (
            id INTEGER PRIMARY KEY,
            warehouse_id INTEGER NOT NULL REFERENCES warehouses(id),
            product_id INTEGER NOT NULL REFERENCES products(id),
            qty_on_hand INTEGER NOT NULL,
            snapshot_date TEXT NOT NULL
        );
        CREATE TABLE purchase_orders (
            id INTEGER PRIMARY KEY,
            supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
            status TEXT NOT NULL,
            po_amount REAL NOT NULL,
            expected_date TEXT NOT NULL
        );
        CREATE TABLE shipments (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL REFERENCES orders(id),
            warehouse_id INTEGER NOT NULL REFERENCES warehouses(id),
            carrier TEXT NOT NULL,
            delivery_status TEXT NOT NULL,
            delay_days INTEGER NOT NULL,
            shipped_at TEXT NOT NULL
        );
        CREATE TABLE returns (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL REFERENCES orders(id),
            reason_code TEXT NOT NULL,
            refund_amount REAL NOT NULL,
            returned_at TEXT NOT NULL
        );
        CREATE TABLE regional_targets (
            id INTEGER PRIMARY KEY,
            region TEXT NOT NULL,
            quarter TEXT NOT NULL,
            target_revenue REAL NOT NULL
        );
        """
    )
    cur.executemany(
        "INSERT INTO categories VALUES (?, ?)",
        [(1, "Electronics"), (2, "Apparel"), (3, "Home")],
    )
    cur.executemany(
        "INSERT INTO suppliers VALUES (?, ?, ?, ?)",
        [(1, "PacificRim Mfg", "APAC", 7), (2, "EuroTextiles", "EMEA", 5)],
    )
    cur.executemany(
        "INSERT INTO warehouses VALUES (?, ?, ?, ?)",
        [(1, "WH-WEST", "AMER", "CA"), (2, "WH-APAC", "APAC", "SG")],
    )
    cur.executemany(
        "INSERT INTO products VALUES (?, ?, ?, ?, ?)",
        [
            (1, "SKU-101", "Smart Sensor", 1, 250.0),
            (2, "SKU-102", "Thermal Jacket", 2, 150.0),
            (3, "SKU-103", "Air Purifier", 3, 500.0),
        ],
    )
    cur.executemany(
        "INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, "Apex Retail CA", "buyer1@apex.example", "213-555-0111", "CA", "AMER"),
            (2, "Metro NY Corp", "buyer2@metro.example", "212-555-0112", "NY", "AMER"),
            (3, "Tokyo Goods", "buyer3@tokyo.example", "81-555-0113", "TK", "APAC"),
            (4, "Berlin Outlet", "buyer4@berlin.example", "49-555-0114", "BE", "EMEA"),
        ],
    )
    # Total orders = 15000 + 10000 + 12000 + 22000 + 6000 + 5000 = 70000? Let's keep exact 68000:
    # CA DELIV: 15000 + 10000 = 25000
    # NY DELIV: 10000
    # APAC Q2 DELIV: 22000
    # APAC Q3 DELIV: 6000, BACKORD: 5000 (total Q3 APAC = 11000)
    # Total all orders = 25000 + 10000 + 22000 + 6000 + 5000 = 68000.0
    cur.executemany(
        "INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, 1, "DELIV", "AMER", 15000.0, "2026-07-10"),
            (2, 1, "DELIV", "AMER", 10000.0, "2026-08-12"),
            (3, 2, "DELIV", "AMER", 10000.0, "2026-08-20"),
            (4, 3, "DELIV", "APAC", 22000.0, "2026-05-15"),  # Q2 APAC
            (5, 3, "DELIV", "APAC", 6000.0, "2026-07-22"),   # Q3 APAC
            (6, 3, "BACKORD", "APAC", 5000.0, "2026-08-25"), # Q3 APAC
        ],
    )
    # 1:N fan-out on order_items
    cur.executemany(
        "INSERT INTO order_items VALUES (?, ?, ?, ?, ?)",
        [
            (1, 1, 1, 40, 10000.0),
            (2, 1, 3, 10, 5000.0),
            (3, 2, 2, 50, 7500.0),
            (4, 2, 1, 10, 2500.0),
            (5, 3, 3, 20, 10000.0),
            (6, 4, 1, 88, 22000.0),
            (7, 5, 2, 40, 6000.0),
            (8, 6, 3, 10, 5000.0),
        ],
    )
    cur.executemany(
        "INSERT INTO inventory_snapshots VALUES (?, ?, ?, ?, ?)",
        [(1, 1, 1, 320, "2026-09-01"), (2, 2, 3, 45, "2026-09-01")],
    )
    cur.executemany(
        "INSERT INTO purchase_orders VALUES (?, ?, ?, ?, ?)",
        [(1, 1, "DELAYED", 18000.0, "2026-07-15"), (2, 2, "RECEIVED", 12000.0, "2026-08-01")],
    )
    cur.executemany(
        "INSERT INTO shipments VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (1, 1, 1, "FedEx", "ON_TIME", 0, "2026-07-11"),
            (2, 4, 2, "OceanLine", "ON_TIME", 0, "2026-05-16"),
            (3, 5, 2, "OceanLine", "DELAYED", 14, "2026-07-25"),
            (4, 6, 2, "OceanLine", "DELAYED", 21, "2026-08-28"),
            (5, 6, 2, "AirCargo", "DELAYED", 9, "2026-09-02"),
        ],
    )
    cur.executemany(
        "INSERT INTO returns VALUES (?, ?, ?, ?, ?)",
        [(1, 3, "DAMAGED", 500.0, "2026-08-29")],
    )
    cur.executemany(
        "INSERT INTO regional_targets VALUES (?, ?, ?, ?)",
        [(1, "APAC", "2026-Q3", 25000.0), (2, "AMER", "2026-Q3", 30000.0)],
    )
    conn.commit()
    conn.close()


def _create_medvista_sqlite(db_path: Path) -> None:
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE clinics (
            id INTEGER PRIMARY KEY,
            clinic_name TEXT NOT NULL,
            city TEXT NOT NULL
        );
        CREATE TABLE departments (
            id INTEGER PRIMARY KEY,
            clinic_id INTEGER NOT NULL REFERENCES clinics(id),
            dept_name TEXT NOT NULL
        );
        CREATE TABLE providers (
            id INTEGER PRIMARY KEY,
            department_id INTEGER NOT NULL REFERENCES departments(id),
            provider_name TEXT NOT NULL,
            specialty TEXT NOT NULL
        );
        CREATE TABLE patients (
            id INTEGER PRIMARY KEY,
            full_name TEXT NOT NULL,
            ssn TEXT NOT NULL,
            dob TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT NOT NULL,
            street_address TEXT NOT NULL
        );
        CREATE TABLE payer_contracts (
            id INTEGER PRIMARY KEY,
            payer_name TEXT NOT NULL,
            reimbursement_pct REAL NOT NULL
        );
        CREATE TABLE appointments (
            id INTEGER PRIMARY KEY,
            patient_id INTEGER NOT NULL REFERENCES patients(id),
            provider_id INTEGER NOT NULL REFERENCES providers(id),
            status TEXT NOT NULL,
            scheduled_at TEXT NOT NULL
        );
        CREATE TABLE claims (
            id INTEGER PRIMARY KEY,
            patient_id INTEGER NOT NULL REFERENCES patients(id),
            clinic_id INTEGER NOT NULL REFERENCES clinics(id),
            payer_id INTEGER NOT NULL REFERENCES payer_contracts(id),
            status TEXT NOT NULL,
            billed_amount REAL NOT NULL,
            submitted_at TEXT NOT NULL
        );
        CREATE TABLE claim_denials (
            id INTEGER PRIMARY KEY,
            claim_id INTEGER NOT NULL REFERENCES claims(id),
            denial_code TEXT NOT NULL,
            denial_reason TEXT NOT NULL,
            appealed INTEGER NOT NULL
        );
        CREATE TABLE staffing_shifts (
            id INTEGER PRIMARY KEY,
            clinic_id INTEGER NOT NULL REFERENCES clinics(id),
            staff_role TEXT NOT NULL,
            regular_hours REAL NOT NULL,
            overtime_hours REAL NOT NULL,
            shift_date TEXT NOT NULL
        );
        CREATE TABLE satisfaction_surveys (
            id INTEGER PRIMARY KEY,
            clinic_id INTEGER NOT NULL REFERENCES clinics(id),
            score INTEGER NOT NULL,
            submitted_at TEXT NOT NULL
        );
        """
    )
    cur.executemany(
        "INSERT INTO clinics VALUES (?, ?, ?)",
        [(1, "MedVista Boston Central", "Boston"), (2, "MedVista Cambridge", "Cambridge")],
    )
    cur.executemany(
        "INSERT INTO departments VALUES (?, ?, ?)",
        [(1, 1, "Cardiology"), (2, 2, "Orthopedics")],
    )
    cur.executemany(
        "INSERT INTO providers VALUES (?, ?, ?, ?)",
        [(1, 1, "Dr. Alice Patel", "Cardiology"), (2, 2, "Dr. David Kim", "Orthopedics")],
    )
    cur.executemany(
        "INSERT INTO patients VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (1, "John Doe", "123-45-6789", "1980-03-14", "617-555-0201", "j.doe@patient.example", "12 Beacon St, Boston"),
            (2, "Jane Smith", "987-65-4321", "1975-07-22", "617-555-0202", "j.smith@patient.example", "44 Newbury St, Boston"),
            (3, "Robert Roe", "555-12-3456", "1990-11-05", "617-555-0203", "r.roe@patient.example", "88 Mass Ave, Cambridge"),
            (4, "Maria Garcia", "444-22-1111", "1985-01-30", "617-555-0204", "m.garcia@patient.example", "90 Broadway, Cambridge"),
            (5, "Liam Wilson", "333-44-5555", "1968-09-12", "617-555-0205", "l.wilson@patient.example", "15 Boylston St, Boston"),
            (6, "Emma Brown", "222-33-4444", "1993-05-19", "617-555-0206", "e.brown@patient.example", "72 Brattle St, Cambridge"),
        ],
    )
    cur.executemany(
        "INSERT INTO payer_contracts VALUES (?, ?, ?)",
        [(1, "BlueCross Northeast", 82.5), (2, "Aetna Commercial", 78.0)],
    )
    cur.executemany(
        "INSERT INTO appointments VALUES (?, ?, ?, ?, ?)",
        [
            (1, 1, 1, "COMPLETED", "2026-08-01"),
            (2, 2, 1, "COMPLETED", "2026-08-03"),
            (3, 3, 2, "NO_SHOW", "2026-08-05"),
        ],
    )
    # Total billed = 12000 + 8500 + 5000 + 4500 + 7000 + 5000 = 42000.0
    # Denied = 5000 + 4500 = 9500.0 (2 claims)
    cur.executemany(
        "INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (1, 1, 1, 1, "PAID", 12000.0, "2026-08-02"),
            (2, 2, 1, 1, "PAID", 8500.0, "2026-08-04"),
            (3, 3, 2, 2, "DENIED", 5000.0, "2026-08-06"),
            (4, 4, 2, 2, "DENIED", 4500.0, "2026-08-10"),
            (5, 5, 1, 1, "PAID", 7000.0, "2026-08-15"),
            (6, 6, 2, 1, "PAID", 5000.0, "2026-08-20"),
        ],
    )
    cur.executemany(
        "INSERT INTO claim_denials VALUES (?, ?, ?, ?, ?)",
        [
            (1, 3, "CO-197", "Prior authorization missing", 1),
            (2, 4, "CO-16", "Incomplete diagnosis coding", 0),
        ],
    )
    cur.executemany(
        "INSERT INTO staffing_shifts VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, 1, "RN", 40.0, 6.0, "2026-08-10"),
            (2, 2, "MA", 40.0, 0.0, "2026-08-10"),
        ],
    )
    cur.executemany(
        "INSERT INTO satisfaction_surveys VALUES (?, ?, ?, ?)",
        [(1, 1, 5, "2026-08-05"), (2, 2, 4, "2026-08-12")],
    )
    conn.commit()
    conn.close()


def build_sqlite_databases(output_dir: Path) -> Dict[str, Path]:
    """Create the 3 deterministic SQLite databases under `output_dir`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "cloudpulse_billing": output_dir / "cloudpulse_billing.db",
        "northstar_ops": output_dir / "northstar_ops.db",
        "medvista_clinical_ops": output_dir / "medvista_clinical_ops.db",
    }
    _create_cloudpulse_sqlite(paths["cloudpulse_billing"])
    _create_northstar_sqlite(paths["northstar_ops"])
    _create_medvista_sqlite(paths["medvista_clinical_ops"])
    return paths


def build_mongo_fixture(output_dir: Path) -> Path:
    """Create the deterministic `cloudpulse_telemetry` MongoDB JSON fixture."""
    output_dir.mkdir(parents=True, exist_ok=True)
    fixture_path = output_dir / "cloudpulse_telemetry.json"
    payload = {
        "databases": {
            "cloudpulse_telemetry": {
                "product_events": [
                    {"_id": "evt-01", "org_id": 1, "event_type": "dashboard_query", "latency_ms": 420, "status": "ok", "created_at": "2026-08-01T10:00:00Z", "user_email": "u1@acmefintech.example", "ip_address": "192.0.2.10"},
                    {"_id": "evt-02", "org_id": 1, "event_type": "export_csv", "latency_ms": 810, "status": "ok", "created_at": "2026-08-02T11:00:00Z", "user_email": "u2@acmefintech.example", "ip_address": "192.0.2.11"},
                    {"_id": "evt-03", "org_id": 2, "event_type": "dashboard_query", "latency_ms": 1350, "status": "error", "created_at": "2026-08-05T14:00:00Z", "user_email": "ops@globex.example", "ip_address": "192.0.2.12"},
                    {"_id": "evt-04", "org_id": 2, "event_type": "api_call", "latency_ms": 190, "status": "ok", "created_at": "2026-08-06T09:00:00Z", "user_email": "dev@globex.example", "ip_address": "192.0.2.13"},
                    {"_id": "evt-05", "org_id": 3, "event_type": "dashboard_query", "latency_ms": 310, "status": "ok", "created_at": "2026-08-10T12:00:00Z", "user_email": "a@initech.example", "ip_address": "192.0.2.14"},
                    {"_id": "evt-06", "org_id": 4, "event_type": "api_call", "latency_ms": 220, "status": "ok", "created_at": "2026-08-12T15:00:00Z", "user_email": "b@soylent.example", "ip_address": "192.0.2.15"},
                    {"_id": "evt-07", "org_id": 5, "event_type": "dashboard_query", "latency_ms": 290, "status": "ok", "created_at": "2026-09-01T08:00:00Z", "user_email": "c@umbrellabio.example", "ip_address": "192.0.2.16"},
                    {"_id": "evt-08", "org_id": 5, "event_type": "api_call", "latency_ms": 1450, "status": "error", "created_at": "2026-09-12T10:30:00Z", "user_email": "c@umbrellabio.example", "ip_address": "192.0.2.16"},
                    {"_id": "evt-09", "org_id": 1, "event_type": "api_call", "latency_ms": 180, "status": "ok", "created_at": "2026-09-14T16:00:00Z", "user_email": "u1@acmefintech.example", "ip_address": "192.0.2.10"},
                    {"_id": "evt-10", "org_id": 2, "event_type": "export_csv", "latency_ms": 620, "status": "ok", "created_at": "2026-09-15T11:00:00Z", "user_email": "ops@globex.example", "ip_address": "192.0.2.12"},
                    {"_id": "evt-11", "org_id": 3, "event_type": "api_call", "latency_ms": 240, "status": "ok", "created_at": "2026-09-18T13:00:00Z", "user_email": "a@initech.example", "ip_address": "192.0.2.14"},
                    {"_id": "evt-12", "org_id": 6, "event_type": "dashboard_query", "latency_ms": 510, "status": "error", "created_at": "2026-09-20T17:00:00Z", "user_email": "h@hooli.example", "ip_address": "192.0.2.17"},
                ],
                "support_ticket_threads": [
                    {"_id": "tkt-01", "org_id": 1, "status": "OPEN", "priority": "SEV1", "tags": ["billing", "sla"], "reply_count": 4, "created_at": "2026-07-19T09:00:00Z", "user_email": "sarah.connor@acmefintech.example"},
                    {"_id": "tkt-02", "org_id": 2, "status": "RESOLVED", "priority": "SEV1", "tags": ["billing", "credit"], "reply_count": 6, "created_at": "2026-08-06T10:00:00Z", "user_email": "h.lindqvist@globex.example"},
                    {"_id": "tkt-03", "org_id": 5, "status": "OPEN", "priority": "SEV2", "tags": ["latency", "api"], "reply_count": 3, "created_at": "2026-09-12T11:00:00Z", "user_email": "claire@umbrellabio.example"},
                    {"_id": "tkt-04", "org_id": 3, "status": "RESOLVED", "priority": "SEV3", "tags": ["onboarding"], "reply_count": 2, "created_at": "2026-08-20T14:00:00Z", "user_email": "a@initech.example"},
                    {"_id": "tkt-05", "org_id": 6, "status": "OPEN", "priority": "SEV2", "tags": ["billing", "invoice"], "reply_count": 5, "created_at": "2026-09-15T16:00:00Z", "user_email": "h@hooli.example"},
                    {"_id": "tkt-06", "org_id": 4, "status": "CLOSED", "priority": "SEV3", "tags": ["feature_request"], "reply_count": 1, "created_at": "2026-09-18T12:00:00Z", "user_email": "b@soylent.example"},
                ],
                "feature_flag_evaluations": [
                    {"_id": "ff-01", "org_id": 1, "flag_key": "hybrid_rag_v2", "enabled": True, "eval_count": 1200},
                    {"_id": "ff-02", "org_id": 2, "flag_key": "hybrid_rag_v2", "enabled": True, "eval_count": 940},
                    {"_id": "ff-03", "org_id": 3, "flag_key": "fast_export", "enabled": False, "eval_count": 310},
                ],
                "webhook_delivery_logs": [
                    {"_id": "wh-01", "org_id": 1, "http_status": 200, "attempt": 1, "delivered_at": "2026-08-01T10:05:00Z"},
                    {"_id": "wh-02", "org_id": 2, "http_status": 502, "attempt": 3, "delivered_at": "2026-08-05T14:05:00Z"},
                    {"_id": "wh-03", "org_id": 5, "http_status": 200, "attempt": 1, "delivered_at": "2026-09-01T08:05:00Z"},
                ],
            }
        }
    }
    fixture_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return fixture_path


def get_sqlite_schema_metadata(db_path: Path, db_key: str) -> List[Dict[str, Any]]:
    """Introspect a generated SQLite DB into TableMetadata/ColumnMetadata specs with PII flags."""
    pii_map = PII_COLUMNS_BY_DB.get(db_key, {})
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    tables = [
        row[0]
        for row in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    ]
    result: List[Dict[str, Any]] = []
    for tbl in tables:
        cols_raw = cur.execute(f'PRAGMA table_info("{tbl}")').fetchall()
        fks_raw = cur.execute(f'PRAGMA foreign_key_list("{tbl}")').fetchall()
        fk_map = {fk[3]: f"{fk[2]}.{fk[4]}" for fk in fks_raw}
        row_count = cur.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0]
        pii_cols = set(pii_map.get(tbl, []))
        columns = []
        for _cid, cname, ctype, notnull, _dflt, pk in cols_raw:
            columns.append(
                {
                    "column_name": cname,
                    "data_type": ctype or "TEXT",
                    "is_primary_key": bool(pk),
                    "is_foreign_key": cname in fk_map,
                    "foreign_key_target": fk_map.get(cname),
                    "is_nullable": not bool(notnull),
                    "is_pii": cname in pii_cols,
                }
            )
        result.append(
            {
                "table_name": tbl,
                "row_count_estimate": int(row_count),
                "columns": columns,
            }
        )
    conn.close()
    return result
