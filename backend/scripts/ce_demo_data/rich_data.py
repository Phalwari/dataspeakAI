"""Deterministic 18-month rich 3-tenant data generator for Production Demo Showcase.

Generates 18 months (2025-07 .. 2026-12) of realistic, narrative-aligned relational
and MongoDB data using the exact DDL schemas and anchor entities (IDs 1..6) from
`schemas_and_data.py`, seeded with `RICH_PRNG_SEED = 20261207`.
"""
from __future__ import annotations

import json
import random
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Tuple

RICH_PRNG_SEED = 20261207

MONTHS_18: List[str] = [
    "2025-07", "2025-08", "2025-09",
    "2025-10", "2025-11", "2025-12",
    "2026-01", "2026-02", "2026-03",
    "2026-04", "2026-05", "2026-06",
    "2026-07", "2026-08", "2026-09",
    "2026-10", "2026-11", "2026-12",
]

QUARTERS_6: List[str] = [
    "2025-Q3", "2025-Q4", "2026-Q1", "2026-Q2", "2026-Q3", "2026-Q4",
]


def _quarter_for_month(month: str) -> str:
    year_str, mon_str = month.split("-")
    q = (int(mon_str) - 1) // 3 + 1
    return f"{year_str}-Q{q}"


def _pick_day(rng: random.Random, month: str) -> str:
    day = rng.randint(1, 28)
    return f"{month}-{day:02d}"


def _create_cloudpulse_rich_sqlite(db_path: Path, rng: random.Random) -> None:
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

    account_managers = [
        (1, "Elena Vance", "AMER"),
        (2, "Marcus Chen", "EMEA"),
        (3, "Priya Nair", "APAC"),
        (4, "Lucas Meyer", "EMEA"),
    ]
    cur.executemany("INSERT INTO account_managers VALUES (?, ?, ?)", account_managers)

    plans = [
        (1, "Enterprise Gold", "ENTERPRISE", 8000.0, 99.95),
        (2, "Growth Pro", "GROWTH", 3000.0, 99.9),
        (3, "Starter", "STARTER", 1000.0, 99.5),
    ]
    cur.executemany("INSERT INTO plan_catalog VALUES (?, ?, ?, ?, ?)", plans)

    # Anchor orgs 1..6 + 30 rich orgs = 36 orgs
    orgs: List[Tuple[int, str, str, str, int]] = [
        (1, "Acme FinTech", "ENTERPRISE", "AMER", 1),
        (2, "Globex Logistics", "ENTERPRISE", "EMEA", 2),
        (3, "Initech Cloud", "GROWTH", "AMER", 1),
        (4, "Soylent Analytics", "GROWTH", "EMEA", 2),
        (5, "Umbrella Bio", "ENTERPRISE", "AMER", 1),
        (6, "Hooli Labs", "STARTER", "AMER", 1),
    ]
    extra_org_names = [
        "Vanguard Pay", "NordicGrid AB", "Kestrel AI", "Helios Energy", "Boreal Health",
        "Apex Telemetry", "Stratos Robotics", "Veridian Retail", "Cobalt Security", "Meridian Freight",
        "Solstice Media", "RhineBank AG", "Atlas Quantum", "Zenith Commerce", "Aether BioLabs",
        "Bavaria Motors", "Fjord Telecom", "Pacific Ledger", "Orion SaaS", "Cascade Logistics",
        "Lumen Photonics", "Alps Insure", "Thames Clearing", "Kyoto Systems", "Redwood Data",
        "Delta Genomics", "Polaris Cloud", "Harbor FreightOps", "Summit FinOps", "EuroClear Tech",
    ]
    tiers = ["ENTERPRISE", "GROWTH", "STARTER"]
    regions = ["AMER", "EMEA", "APAC"]
    mgr_by_region = {"AMER": [1], "EMEA": [2, 4], "APAC": [3]}
    for idx, name in enumerate(extra_org_names, start=7):
        region = regions[idx % 3]
        tier = tiers[0] if idx % 4 == 0 else (tiers[1] if idx % 3 != 0 else tiers[2])
        mgr_id = rng.choice(mgr_by_region[region])
        orgs.append((idx, name, tier, region, mgr_id))
    cur.executemany("INSERT INTO organizations VALUES (?, ?, ?, ?, ?)", orgs)

    plan_by_tier = {"ENTERPRISE": (1, 8000.0), "GROWTH": (2, 3000.0), "STARTER": (3, 1000.0)}
    subs: List[Tuple[int, int, int, str, float, str]] = [
        (1, 1, 1, "ACTIVE", 8000.0, "2026-01-01"),
        (2, 2, 1, "ACTIVE", 8000.0, "2026-01-01"),
        (3, 3, 2, "ACTIVE", 3000.0, "2026-02-01"),
        (4, 4, 2, "ACTIVE", 3000.0, "2026-02-01"),
        (5, 5, 1, "ACTIVE", 8000.0, "2026-03-01"),
        (6, 6, 3, "CHURNED", 1000.0, "2026-01-15"),
    ]
    for org_id, _name, tier, _reg, _mgr in orgs[6:]:
        plan_id, base_mrr = plan_by_tier[tier]
        status = "CHURNED" if org_id % 11 == 0 else "ACTIVE"
        mrr = base_mrr + rng.choice([0.0, 500.0, 1500.0]) if tier != "STARTER" else base_mrr
        start_month = MONTHS_18[rng.randint(0, 6)]
        subs.append((org_id, org_id, plan_id, status, mrr, f"{start_month}-01"))
    cur.executemany("INSERT INTO subscriptions VALUES (?, ?, ?, ?, ?, ?)", subs)

    # Anchor invoices 1..6 + 644 invoices across 18 months = 650 invoices
    invoices: List[Tuple[int, int, str, str, float, str]] = [
        (1, 1, "INV-1001", "PAID", 40000.0, "2026-07-01"),
        (2, 2, "INV-1002", "PAID", 32000.0, "2026-07-15"),
        (3, 3, "INV-1003", "PAID", 18000.0, "2026-08-01"),
        (4, 4, "INV-1004", "PAID", 14000.0, "2026-08-15"),
        (5, 5, "INV-1005", "PAID", 20000.0, "2026-09-01"),
        (6, 6, "INV-1006", "OVERDUE", 24000.0, "2026-09-10"),
    ]
    line_items: List[Tuple[int, int, str, int, float, float]] = [
        (1, 1, "Base Platform", 1, 30000.0, 30000.0),
        (2, 1, "Extra Seats", 10, 1000.0, 10000.0),
        (3, 2, "Base Platform", 1, 24000.0, 24000.0),
        (4, 2, "Dedicated VPC", 1, 8000.0, 8000.0),
        (5, 3, "Growth Plan", 1, 15000.0, 15000.0),
        (6, 3, "API Overage", 3, 1000.0, 3000.0),
        (7, 4, "Growth Plan", 1, 14000.0, 14000.0),
        (8, 5, "Enterprise Base", 1, 20000.0, 20000.0),
        (9, 6, "Starter Annual", 1, 24000.0, 24000.0),
    ]
    payments: List[Tuple[int, int, float, str, str]] = [
        (1, 1, 40000.0, "WIRE", "2026-07-05"),
        (2, 2, 32000.0, "ACH", "2026-07-20"),
        (3, 3, 18000.0, "CARD", "2026-08-05"),
        (4, 4, 14000.0, "ACH", "2026-08-18"),
        (5, 5, 20000.0, "WIRE", "2026-09-04"),
    ]
    refunds: List[Tuple[int, int, float, str, str]] = [
        (1, 1, 2400.0, "SLA_CREDIT", "2026-08-02"),
        (2, 2, 1800.0, "SLA_CREDIT", "2026-08-12"),
    ]
    rev_rec: List[Tuple[int, int, str, float]] = [
        (1, 1, "2026-07", 20000.0),
        (2, 1, "2026-08", 20000.0),
        (3, 2, "2026-07", 32000.0),
    ]

    org_map = {o[0]: o for o in orgs}
    sub_map = {s[1]: s for s in subs}
    inv_id = 7
    li_id = 10
    pay_id = 6
    ref_id = 3
    rr_id = 4
    methods = ["WIRE", "ACH", "CARD"]

    for m_idx, month in enumerate(MONTHS_18):
        for org_id in range(1, 37):
            if inv_id > 650:
                break
            sub = sub_map[org_id]
            base_mrr = sub[4]
            tier = org_map[org_id][2]
            region = org_map[org_id][3]
            overage = round(rng.uniform(0.05, 0.35) * base_mrr, 2)
            addon = round(rng.choice([0.0, 500.0, 1200.0]), 2) if tier != "STARTER" else 0.0
            total = round(base_mrr + overage + addon, 2)
            is_paid = rng.random() > (0.14 if month >= "2026-10" else 0.06)
            status = "PAID" if is_paid else ("OVERDUE" if month < "2026-11" else "OPEN")
            issued_at = _pick_day(rng, month)
            invoices.append((inv_id, org_id, f"INV-{1000 + inv_id}", status, total, issued_at))

            line_items.append((li_id, inv_id, f"{tier.title()} Base Subscription", 1, base_mrr, base_mrr))
            li_id += 1
            line_items.append((li_id, inv_id, "API Usage Overage", 1, overage, overage))
            li_id += 1
            if addon > 0:
                line_items.append((li_id, inv_id, "Dedicated VPC Add-on", 1, addon, addon))
                li_id += 1

            if status == "PAID":
                payments.append((pay_id, inv_id, total, rng.choice(methods), _pick_day(rng, month)))
                pay_id += 1

            # Q3 2026 EMEA SLA credit spike
            refund_prob = 0.28 if (region == "EMEA" and "2026-07" <= month <= "2026-09") else 0.06
            if status == "PAID" and rng.random() < refund_prob and ref_id <= 68:
                ref_amt = round(total * rng.uniform(0.08, 0.18), 2)
                reason = "SLA_CREDIT" if region == "EMEA" and "2026-07" <= month <= "2026-09" else rng.choice(["SLA_CREDIT", "BILLING_ADJUSTMENT"])
                refunds.append((ref_id, inv_id, ref_amt, reason, _pick_day(rng, month)))
                ref_id += 1

            rev_rec.append((rr_id, inv_id, month, total))
            rr_id += 1
            inv_id += 1

    cur.executemany("INSERT INTO invoices VALUES (?, ?, ?, ?, ?, ?)", invoices)
    cur.executemany("INSERT INTO invoice_line_items VALUES (?, ?, ?, ?, ?, ?)", line_items)
    cur.executemany("INSERT INTO payments VALUES (?, ?, ?, ?, ?)", payments)
    cur.executemany("INSERT INTO refunds VALUES (?, ?, ?, ?, ?)", refunds)
    cur.executemany("INSERT INTO revenue_recognitions VALUES (?, ?, ?, ?)", rev_rec)

    # SLA incidents: anchor 1..4 + ~86 more with Q3 2026 EMEA/EU-Central spike
    sla_incidents: List[Tuple[int, int, str, int, int, str]] = [
        (1, 1, "SEV1", 1, 95, "2026-07-18"),
        (2, 2, "SEV1", 1, 60, "2026-08-05"),
        (3, 5, "SEV2", 1, 45, "2026-09-12"),
        (4, 3, "SEV3", 0, 10, "2026-09-15"),
    ]
    emea_orgs = [o[0] for o in orgs if o[3] == "EMEA"]
    non_emea_orgs = [o[0] for o in orgs if o[3] != "EMEA"]
    sla_id = 5
    for month in MONTHS_18:
        q = _quarter_for_month(month)
        if q == "2026-Q3":
            # Heavy EU-Central / EMEA SLA breach spike
            for _ in range(9):
                oid = rng.choice(emea_orgs)
                sev = rng.choice(["SEV1", "SEV1", "SEV2"])
                downtime = rng.randint(55, 165)
                sla_incidents.append((sla_id, oid, sev, 1, downtime, _pick_day(rng, month)))
                sla_id += 1
            for _ in range(2):
                oid = rng.choice(non_emea_orgs)
                sla_incidents.append((sla_id, oid, "SEV2", 1, rng.randint(25, 55), _pick_day(rng, month)))
                sla_id += 1
        else:
            for _ in range(3):
                oid = rng.choice(emea_orgs if rng.random() < 0.35 else non_emea_orgs)
                breached = 1 if rng.random() < 0.55 else 0
                sev = "SEV2" if breached else "SEV3"
                downtime = rng.randint(30, 75) if breached else rng.randint(5, 18)
                sla_incidents.append((sla_id, oid, sev, breached, downtime, _pick_day(rng, month)))
                sla_id += 1
    cur.executemany("INSERT INTO sla_incidents VALUES (?, ?, ?, ?, ?, ?)", sla_incidents)

    # Usage rollups: 36 orgs x 18 months = 648 rows
    usage_rows: List[Tuple[int, int, str, int, int]] = [
        (1, 1, "2026-08", 1250000, 120),
        (2, 2, "2026-08", 980000, 85),
        (3, 5, "2026-09", 1500000, 140),
    ]
    existing_pairs = {(1, "2026-08"), (2, "2026-08"), (5, "2026-09")}
    ur_id = 4
    for org_id in range(1, 37):
        tier = org_map[org_id][2]
        base_calls = 1100000 if tier == "ENTERPRISE" else (420000 if tier == "GROWTH" else 95000)
        base_seats = 95 if tier == "ENTERPRISE" else (35 if tier == "GROWTH" else 10)
        for m_idx, month in enumerate(MONTHS_18):
            if (org_id, month) in existing_pairs:
                continue
            growth = 1.0 + (m_idx * 0.025)
            calls = int(base_calls * growth * rng.uniform(0.88, 1.15))
            seats = max(3, int(base_seats * (1.0 + m_idx * 0.015) * rng.uniform(0.92, 1.08)))
            usage_rows.append((ur_id, org_id, month, calls, seats))
            ur_id += 1
    cur.executemany("INSERT INTO usage_rollups VALUES (?, ?, ?, ?, ?)", usage_rows)

    # Customer contacts: ~120 rows (anchor 1..3 preserved)
    contacts: List[Tuple[int, int, str, str, str, str]] = [
        (1, 1, "Sarah Connor", "sarah.connor@acmefintech.example", "415-555-0101", "VP Finance"),
        (2, 2, "Henrik Lindqvist", "h.lindqvist@globex.example", "415-555-0102", "CTO"),
        (3, 5, "Claire Redfield", "claire@umbrellabio.example", "415-555-0103", "Head of Ops"),
    ]
    first_names = ["Alex", "Jordan", "Taylor", "Morgan", "Casey", "Riley", "Avery", "Quinn", "Nadia", "Liam"]
    last_names = ["Patel", "Kim", "Fischer", "Rossi", "Nakamura", "Silva", "Weber", "Okafor", "Berg", "Hayes"]
    roles = ["VP Finance", "CTO", "Head of Ops", "Platform Lead", "Billing Admin"]
    cc_id = 4
    for org_id in range(1, 37):
        slug = org_map[org_id][1].lower().replace(" ", "")
        num_c = 4 if org_id <= 12 else 3
        for idx in range(num_c):
            if cc_id > 120:
                break
            fn = first_names[(org_id + idx) % len(first_names)]
            ln = last_names[(org_id * 3 + idx) % len(last_names)]
            contacts.append((
                cc_id,
                org_id,
                f"{fn} {ln}",
                f"{fn.lower()}.{ln.lower()}{cc_id}@{slug}.example",
                f"415-555-{1000 + cc_id:04d}",
                roles[(org_id + idx) % len(roles)],
            ))
            cc_id += 1
    cur.executemany("INSERT INTO customer_contacts VALUES (?, ?, ?, ?, ?, ?)", contacts)

    conn.commit()
    conn.close()


def _create_northstar_rich_sqlite(db_path: Path, rng: random.Random) -> None:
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

    categories = [
        (1, "Electronics"),
        (2, "Apparel"),
        (3, "Home"),
        (4, "Outdoor Gear"),
        (5, "Hydration & Insulated"),
        (6, "Travel Packs"),
    ]
    cur.executemany("INSERT INTO categories VALUES (?, ?)", categories)

    suppliers = [
        (1, "PacificRim Mfg", "APAC", 7),
        (2, "EuroTextiles", "EMEA", 5),
        (3, "PacificRim Freight", "APAC", 9),
        (4, "Cascade Polymers", "AMER", 4),
        (5, "Shenzhen Precision", "APAC", 8),
        (6, "Nordic Fabrics", "EMEA", 6),
        (7, "Sierra Metals", "AMER", 5),
        (8, "Osaka Optics", "APAC", 7),
        (9, "Rhine Logistics Co", "EMEA", 5),
        (10, "Midwest Packaging", "AMER", 3),
        (11, "Busan Composites", "APAC", 8),
        (12, "Andes Wool Guild", "LATAM", 6),
    ]
    cur.executemany("INSERT INTO suppliers VALUES (?, ?, ?, ?)", suppliers)

    warehouses = [
        (1, "WH-WEST", "AMER", "CA"),
        (2, "WH-APAC", "APAC", "SG"),
        (3, "WH-EAST", "AMER", "NY"),
        (4, "WH-EU", "EMEA", "NL"),
        (5, "WH-CENTRAL", "AMER", "TX"),
    ]
    cur.executemany("INSERT INTO warehouses VALUES (?, ?, ?, ?)", warehouses)

    # 45 SKUs including anchor 1..3 and demo-sites/northstar codes
    products: List[Tuple[int, str, str, int, float]] = [
        (1, "SKU-101", "Smart Sensor", 1, 250.0),
        (2, "SKU-102", "Thermal Jacket", 2, 150.0),
        (3, "SKU-103", "Air Purifier", 3, 500.0),
        (4, "NS-SHL-01", "Alpine Hardshell Jacket", 4, 285.0),
        (5, "NS-PCK-04", "Summit 40L Expedition Pack", 6, 220.0),
        (6, "NS-INS-09", "Glacier Down Parka", 2, 340.0),
        (7, "NS-BOT-12", "Titanium Vacuum Flask 1L", 5, 65.0),
    ]
    product_adjectives = ["Aero", "Ridge", "Trail", "Vertex", "Polar", "Canyon", "Solar", "Drift"]
    product_nouns = ["Shell", "Pack", "Lantern", "Flask", "Sensor", "Tarp", "Vest", "Filter"]
    for pid in range(8, 46):
        cat_id = ((pid - 1) % 6) + 1
        sku = f"NS-{['ELC', 'APL', 'HOM', 'OUT', 'HYD', 'TRV'][cat_id - 1]}-{pid:02d}"
        name = f"{product_adjectives[pid % len(product_adjectives)]} {product_nouns[(pid * 3) % len(product_nouns)]} {pid}"
        price = round(rng.choice([45.0, 75.0, 120.0, 180.0, 250.0, 320.0, 450.0]), 2)
        products.append((pid, sku, name, cat_id, price))
    cur.executemany("INSERT INTO products VALUES (?, ?, ?, ?, ?)", products)

    # 80 customers (IDs 1..4 preserved)
    customers: List[Tuple[int, str, str, str, str, str]] = [
        (1, "Apex Retail CA", "buyer1@apex.example", "213-555-0111", "CA", "AMER"),
        (2, "Metro NY Corp", "buyer2@metro.example", "212-555-0112", "NY", "AMER"),
        (3, "Tokyo Goods", "buyer3@tokyo.example", "81-555-0113", "TK", "APAC"),
        (4, "Berlin Outlet", "buyer4@berlin.example", "49-555-0114", "BE", "EMEA"),
    ]
    region_states = {
        "AMER": ["CA", "NY", "WA", "TX", "CO"],
        "APAC": ["TK", "SG", "SY", "HK", "SL"],
        "EMEA": ["BE", "LN", "PA", "AM", "ZU"],
    }
    ns_regions = ["AMER", "APAC", "EMEA"]
    for cid in range(5, 81):
        reg = ns_regions[cid % 3]
        st = rng.choice(region_states[reg])
        customers.append((
            cid,
            f"NorthStar Partner {cid:02d}",
            f"buyer{cid}@partner{cid}.example",
            f"206-555-{1000 + cid:04d}",
            st,
            reg,
        ))
    cur.executemany("INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?)", customers)

    # 720 orders + ~1900 order_items + 720 shipments + ~110 returns
    orders: List[Tuple[int, int, str, str, float, str]] = [
        (1, 1, "DELIV", "AMER", 15000.0, "2026-07-10"),
        (2, 1, "DELIV", "AMER", 10000.0, "2026-08-12"),
        (3, 2, "DELIV", "AMER", 10000.0, "2026-08-20"),
        (4, 3, "DELIV", "APAC", 22000.0, "2026-05-15"),
        (5, 3, "DELIV", "APAC", 6000.0, "2026-07-22"),
        (6, 3, "BACKORD", "APAC", 5000.0, "2026-08-25"),
    ]
    order_items: List[Tuple[int, int, int, int, float]] = [
        (1, 1, 1, 40, 10000.0),
        (2, 1, 3, 10, 5000.0),
        (3, 2, 2, 50, 7500.0),
        (4, 2, 1, 10, 2500.0),
        (5, 3, 3, 20, 10000.0),
        (6, 4, 1, 88, 22000.0),
        (7, 5, 2, 40, 6000.0),
        (8, 6, 3, 10, 5000.0),
    ]
    shipments: List[Tuple[int, int, int, str, str, int, str]] = [
        (1, 1, 1, "FedEx", "ON_TIME", 0, "2026-07-11"),
        (2, 4, 2, "OceanLine", "ON_TIME", 0, "2026-05-16"),
        (3, 5, 2, "OceanLine", "DELAYED", 14, "2026-07-25"),
        (4, 6, 2, "OceanLine", "DELAYED", 21, "2026-08-28"),
        (5, 6, 2, "AirCargo", "DELAYED", 9, "2026-09-02"),
    ]
    returns: List[Tuple[int, int, str, float, str]] = [
        (1, 3, "DAMAGED", 500.0, "2026-08-29"),
    ]

    cust_map = {c[0]: c for c in customers}
    prod_map = {p[0]: p for p in products}
    wh_by_region = {"AMER": [1, 3, 5], "APAC": [2], "EMEA": [4]}

    oid = 7
    oi_id = 9
    ship_id = 6
    ret_id = 2

    for month in MONTHS_18:
        q = _quarter_for_month(month)
        for _ in range(40):
            if oid > 720:
                break
            cid = rng.randint(1, 80)
            reg = cust_map[cid][5]
            n_items = rng.randint(2, 3)
            chosen_pids = rng.sample(range(1, 46), n_items)
            order_total = 0.0
            for pid in chosen_pids:
                qty = rng.randint(4, 28)
                lt = round(prod_map[pid][4] * qty, 2)
                order_items.append((oi_id, oid, pid, qty, lt))
                oi_id += 1
                order_total = round(order_total + lt, 2)

            # Q3 2026 APAC port congestion -> higher BACKORD & DELAYED (~38% delayed)
            if reg == "APAC" and q == "2026-Q3":
                status = "BACKORD" if rng.random() < 0.25 else "DELIV"
                delayed = rng.random() < 0.39
                carrier = rng.choice(["PacificRim Freight", "OceanLine", "AirCargo"])
                delay_days = rng.randint(8, 24) if delayed else 0
            else:
                status = "BACKORD" if rng.random() < 0.06 else "DELIV"
                delayed = rng.random() < 0.08
                carrier = rng.choice(["FedEx", "UPS", "DHL", "OceanLine"])
                delay_days = rng.randint(2, 7) if delayed else 0

            order_date = _pick_day(rng, month)
            orders.append((oid, cid, status, reg, order_total, order_date))

            wh_id = rng.choice(wh_by_region[reg])
            deliv_status = "DELAYED" if delayed else "ON_TIME"
            shipments.append((ship_id, oid, wh_id, carrier, deliv_status, delay_days, _pick_day(rng, month)))
            ship_id += 1

            ret_prob = 0.22 if (delayed and reg == "APAC" and q == "2026-Q3") else 0.13
            if rng.random() < ret_prob and ret_id <= 115:
                reason = "LATE_DELIVERY" if delayed else rng.choice(["DAMAGED", "SIZE_MISMATCH", "DEFECTIVE"])
                returns.append((ret_id, oid, reason, round(order_total * rng.uniform(0.1, 0.35), 2), _pick_day(rng, month)))
                ret_id += 1

            oid += 1

    cur.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?)", orders)
    cur.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?, ?)", order_items)
    cur.executemany("INSERT INTO shipments VALUES (?, ?, ?, ?, ?, ?, ?)", shipments)
    cur.executemany("INSERT INTO returns VALUES (?, ?, ?, ?, ?)", returns)

    # Inventory snapshots: ~360 rows
    inv_snaps: List[Tuple[int, int, int, int, str]] = [
        (1, 1, 1, 320, "2026-09-01"),
        (2, 2, 3, 45, "2026-09-01"),
    ]
    snap_id = 3
    for month in MONTHS_18:
        for _ in range(20):
            if snap_id > 360:
                break
            wh_id = rng.randint(1, 5)
            pid = rng.randint(1, 45)
            qty = rng.randint(12, 450)
            inv_snaps.append((snap_id, wh_id, pid, qty, f"{month}-01"))
            snap_id += 1
    cur.executemany("INSERT INTO inventory_snapshots VALUES (?, ?, ?, ?, ?)", inv_snaps)

    # Purchase orders: ~240 rows
    pos: List[Tuple[int, int, str, float, str]] = [
        (1, 1, "DELAYED", 18000.0, "2026-07-15"),
        (2, 2, "RECEIVED", 12000.0, "2026-08-01"),
    ]
    po_id = 3
    for month in MONTHS_18:
        q = _quarter_for_month(month)
        for _ in range(13):
            if po_id > 240:
                break
            sup_id = rng.randint(1, 12)
            sup_reg = suppliers[sup_id - 1][2]
            is_delayed = (sup_reg == "APAC" and q == "2026-Q3" and rng.random() < 0.55) or (rng.random() < 0.08)
            po_status = "DELAYED" if is_delayed else "RECEIVED"
            pos.append((po_id, sup_id, po_status, round(rng.uniform(6000.0, 32000.0), 2), _pick_day(rng, month)))
            po_id += 1
    cur.executemany("INSERT INTO purchase_orders VALUES (?, ?, ?, ?, ?)", pos)

    # Regional targets: 6 quarters x 4 regions = 24 rows (IDs 1..2 preserved)
    targets: List[Tuple[int, str, str, float]] = [
        (1, "APAC", "2026-Q3", 25000.0),
        (2, "AMER", "2026-Q3", 30000.0),
    ]
    existing_rt = {("APAC", "2026-Q3"), ("AMER", "2026-Q3")}
    rt_id = 3
    for q in QUARTERS_6:
        for reg in ["AMER", "APAC", "EMEA", "LATAM"]:
            if (reg, q) in existing_rt:
                continue
            base_t = 350000.0 if reg == "AMER" else (240000.0 if reg == "EMEA" else (210000.0 if reg == "APAC" else 90000.0))
            targets.append((rt_id, reg, q, base_t))
            rt_id += 1
    cur.executemany("INSERT INTO regional_targets VALUES (?, ?, ?, ?)", targets)

    conn.commit()
    conn.close()


def _create_medvista_rich_sqlite(db_path: Path, rng: random.Random) -> None:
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

    clinics = [
        (1, "MedVista Boston Central", "Boston"),
        (2, "MedVista Cambridge", "Cambridge"),
        (3, "MedVista Brookline", "Brookline"),
        (4, "MedVista Somerville", "Somerville"),
    ]
    cur.executemany("INSERT INTO clinics VALUES (?, ?, ?)", clinics)

    departments = [
        (1, 1, "Cardiology"),
        (2, 2, "Orthopedics"),
        (3, 1, "Internal Medicine"),
        (4, 2, "Neurology"),
        (5, 3, "Pediatrics"),
        (6, 3, "Dermatology"),
        (7, 4, "Urgent Care"),
        (8, 4, "Radiology"),
    ]
    cur.executemany("INSERT INTO departments VALUES (?, ?, ?)", departments)

    providers: List[Tuple[int, int, str, str]] = [
        (1, 1, "Dr. Alice Patel", "Cardiology"),
        (2, 2, "Dr. David Kim", "Orthopedics"),
    ]
    doc_first = ["Elena", "Marcus", "Priya", "Samuel", "Hannah", "Omar", "Clara", "Noah"]
    doc_last = ["Reyes", "Cho", "Alvarez", "Bennett", "Kaur", "Shah", "Lind", "Brooks"]
    for prid in range(3, 25):
        dept = departments[(prid - 1) % 8]
        providers.append((
            prid,
            dept[0],
            f"Dr. {doc_first[prid % len(doc_first)]} {doc_last[(prid * 2) % len(doc_last)]}",
            dept[2],
        ))
    cur.executemany("INSERT INTO providers VALUES (?, ?, ?, ?)", providers)

    # 150 synthetic patients (IDs 1..6 preserved)
    patients: List[Tuple[int, str, str, str, str, str, str]] = [
        (1, "John Doe", "123-45-6789", "1980-03-14", "617-555-0201", "j.doe@patient.example", "12 Beacon St, Boston"),
        (2, "Jane Smith", "987-65-4321", "1975-07-22", "617-555-0202", "j.smith@patient.example", "44 Newbury St, Boston"),
        (3, "Robert Roe", "555-12-3456", "1990-11-05", "617-555-0203", "r.roe@patient.example", "88 Mass Ave, Cambridge"),
        (4, "Maria Garcia", "444-22-1111", "1985-01-30", "617-555-0204", "m.garcia@patient.example", "90 Broadway, Cambridge"),
        (5, "Liam Wilson", "333-44-5555", "1968-09-12", "617-555-0205", "l.wilson@patient.example", "15 Boylston St, Boston"),
        (6, "Emma Brown", "222-33-4444", "1993-05-19", "617-555-0206", "e.brown@patient.example", "72 Brattle St, Cambridge"),
    ]
    p_first = ["Olivia", "Ethan", "Sophia", "Mason", "Ava", "Lucas", "Mia", "Logan", "Amelia", "Jacob"]
    p_last = ["Miller", "Davis", "Nguyen", "Lopez", "Gonzalez", "Wilson", "Anderson", "Thomas", "Taylor", "Moore"]
    streets = ["Beacon St", "Commonwealth Ave", "Mass Ave", "Broadway", "Harvard St", "Highland Ave"]
    cities = ["Boston", "Cambridge", "Brookline", "Somerville"]
    for pat_id in range(7, 151):
        fn = p_first[pat_id % len(p_first)]
        ln = p_last[(pat_id * 3) % len(p_last)]
        yr = rng.randint(1955, 2002)
        mo = rng.randint(1, 12)
        dy = rng.randint(1, 28)
        patients.append((
            pat_id,
            f"{fn} {ln}",
            f"{100 + (pat_id % 899):03d}-{(pat_id * 7) % 90 + 10:02d}-{1000 + pat_id:04d}",
            f"{yr}-{mo:02d}-{dy:02d}",
            f"617-555-{1000 + pat_id:04d}",
            f"{fn.lower()}.{ln.lower()}{pat_id}@patient.example",
            f"{10 + pat_id} {streets[pat_id % len(streets)]}, {cities[pat_id % len(cities)]}",
        ))
    cur.executemany("INSERT INTO patients VALUES (?, ?, ?, ?, ?, ?, ?)", patients)

    payers = [
        (1, "BlueCross Northeast", 82.5),
        (2, "Aetna Commercial", 78.0),
        (3, "UnitedHealthcare", 76.5),
        (4, "Cigna HealthCare", 80.0),
        (5, "Medicare Part B", 71.0),
        (6, "Tufts Health Plan", 81.5),
    ]
    cur.executemany("INSERT INTO payer_contracts VALUES (?, ?, ?)", payers)

    # ~900 appointments
    appts: List[Tuple[int, int, int, str, str]] = [
        (1, 1, 1, "COMPLETED", "2026-08-01"),
        (2, 2, 1, "COMPLETED", "2026-08-03"),
        (3, 3, 2, "NO_SHOW", "2026-08-05"),
    ]
    app_id = 4
    for month in MONTHS_18:
        for _ in range(50):
            if app_id > 900:
                break
            pat_id = rng.randint(1, 150)
            prov_id = rng.randint(1, 24)
            st = "NO_SHOW" if rng.random() < 0.09 else ("CANCELLED" if rng.random() < 0.06 else "COMPLETED")
            appts.append((app_id, pat_id, prov_id, st, _pick_day(rng, month)))
            app_id += 1
    cur.executemany("INSERT INTO appointments VALUES (?, ?, ?, ?, ?)", appts)

    # ~750 claims & ~140 denials with Q3 2026 Aetna/UnitedHealthcare CO-197 surge
    claims: List[Tuple[int, int, int, int, str, float, str]] = [
        (1, 1, 1, 1, "PAID", 12000.0, "2026-08-02"),
        (2, 2, 1, 1, "PAID", 8500.0, "2026-08-04"),
        (3, 3, 2, 2, "DENIED", 5000.0, "2026-08-06"),
        (4, 4, 2, 2, "DENIED", 4500.0, "2026-08-10"),
        (5, 5, 1, 1, "PAID", 7000.0, "2026-08-15"),
        (6, 6, 2, 1, "PAID", 5000.0, "2026-08-20"),
    ]
    denials: List[Tuple[int, int, str, str, int]] = [
        (1, 3, "CO-197", "Prior authorization missing", 1),
        (2, 4, "CO-16", "Incomplete diagnosis coding", 0),
    ]
    clm_id = 7
    den_id = 3
    for month in MONTHS_18:
        q = _quarter_for_month(month)
        for _ in range(42):
            if clm_id > 750:
                break
            pat_id = rng.randint(1, 150)
            clinic_id = rng.randint(1, 4)
            payer_id = rng.randint(1, 6)
            billed = round(rng.uniform(1800.0, 12500.0), 2)
            # Q3 2026 Aetna (2) & UnitedHealthcare (3) prior-auth denial surge
            if q == "2026-Q3" and payer_id in (2, 3):
                is_denied = rng.random() < 0.42
            else:
                is_denied = rng.random() < 0.14
            st = "DENIED" if is_denied else "PAID"
            claims.append((clm_id, pat_id, clinic_id, payer_id, st, billed, _pick_day(rng, month)))
            if is_denied:
                if q == "2026-Q3" and payer_id in (2, 3):
                    code, reason = "CO-197", "Prior authorization missing"
                else:
                    code, reason = rng.choice([
                        ("CO-16", "Incomplete diagnosis coding"),
                        ("CO-45", "Charge exceeds fee schedule"),
                        ("CO-197", "Prior authorization missing"),
                    ])
                denials.append((den_id, clm_id, code, reason, 1 if rng.random() < 0.65 else 0))
                den_id += 1
            clm_id += 1
    cur.executemany("INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, ?)", claims)
    cur.executemany("INSERT INTO claim_denials VALUES (?, ?, ?, ?, ?)", denials)

    # ~540 staffing_shifts with Boston (1) & Cambridge (2) overtime spike in Q3 2026
    shifts: List[Tuple[int, int, str, float, float, str]] = [
        (1, 1, "RN", 40.0, 6.0, "2026-08-10"),
        (2, 2, "MA", 40.0, 0.0, "2026-08-10"),
    ]
    sh_id = 3
    staff_roles = ["RN", "MA", "NP", "PA"]
    for month in MONTHS_18:
        q = _quarter_for_month(month)
        for _ in range(30):
            if sh_id > 540:
                break
            clinic_id = rng.randint(1, 4)
            role = rng.choice(staff_roles)
            if q == "2026-Q3" and clinic_id in (1, 2):
                ot = round(rng.uniform(8.0, 18.0), 1)
            else:
                ot = round(rng.uniform(1.0, 5.0), 1) if rng.random() < 0.25 else 0.0
            shifts.append((sh_id, clinic_id, role, 40.0, ot, _pick_day(rng, month)))
            sh_id += 1
    cur.executemany("INSERT INTO staffing_shifts VALUES (?, ?, ?, ?, ?, ?)", shifts)

    # ~320 satisfaction surveys
    surveys: List[Tuple[int, int, int, str]] = [
        (1, 1, 5, "2026-08-05"),
        (2, 2, 4, "2026-08-12"),
    ]
    sv_id = 3
    for month in MONTHS_18:
        for _ in range(18):
            if sv_id > 320:
                break
            clinic_id = rng.randint(1, 4)
            score = rng.choice([3, 4, 4, 5, 5])
            surveys.append((sv_id, clinic_id, score, _pick_day(rng, month)))
            sv_id += 1
    cur.executemany("INSERT INTO satisfaction_surveys VALUES (?, ?, ?, ?)", surveys)

    conn.commit()
    conn.close()


def build_rich_sqlite_databases(output_dir: Path) -> Dict[str, Path]:
    """Create the 3 deterministic 18-month SQLite databases under `output_dir`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(RICH_PRNG_SEED)
    paths = {
        "cloudpulse_billing": output_dir / "cloudpulse_billing.db",
        "northstar_ops": output_dir / "northstar_ops.db",
        "medvista_clinical_ops": output_dir / "medvista_clinical_ops.db",
    }
    _create_cloudpulse_rich_sqlite(paths["cloudpulse_billing"], rng)
    _create_northstar_rich_sqlite(paths["northstar_ops"], rng)
    _create_medvista_rich_sqlite(paths["medvista_clinical_ops"], rng)
    return paths


def build_rich_mongo_fixture(output_dir: Path) -> Path:
    """Create the deterministic 18-month `cloudpulse_telemetry` MongoDB JSON fixture."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(RICH_PRNG_SEED + 1)
    fixture_path = output_dir / "cloudpulse_telemetry.json"

    product_events: List[Dict[str, Any]] = [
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
    ]
    event_types = ["dashboard_query", "api_call", "export_csv", "nl_to_sql"]
    evt_num = 13
    for month in MONTHS_18:
        q = _quarter_for_month(month)
        for _ in range(33):
            if evt_num > 600:
                break
            org_id = rng.randint(1, 36)
            is_emea = (org_id in (2, 4)) or (org_id >= 7 and org_id % 3 == 1)
            if q == "2026-Q3" and is_emea and rng.random() < 0.45:
                latency = rng.randint(1180, 1680)
                status = "error" if rng.random() < 0.55 else "ok"
            else:
                latency = rng.randint(140, 680)
                status = "error" if rng.random() < 0.05 else "ok"
            day = _pick_day(rng, month)
            hr = rng.randint(0, 23)
            product_events.append({
                "_id": f"evt-{evt_num:04d}",
                "org_id": org_id,
                "event_type": rng.choice(event_types),
                "latency_ms": latency,
                "status": status,
                "created_at": f"{day}T{hr:02d}:15:00Z",
                "user_email": f"user{org_id}@org{org_id}.example",
                "ip_address": f"192.0.2.{(evt_num % 200) + 20}",
            })
            evt_num += 1

    support_tickets: List[Dict[str, Any]] = [
        {"_id": "tkt-01", "org_id": 1, "status": "OPEN", "priority": "SEV1", "tags": ["billing", "sla"], "reply_count": 4, "created_at": "2026-07-19T09:00:00Z", "user_email": "sarah.connor@acmefintech.example"},
        {"_id": "tkt-02", "org_id": 2, "status": "RESOLVED", "priority": "SEV1", "tags": ["billing", "credit"], "reply_count": 6, "created_at": "2026-08-06T10:00:00Z", "user_email": "h.lindqvist@globex.example"},
        {"_id": "tkt-03", "org_id": 5, "status": "OPEN", "priority": "SEV2", "tags": ["latency", "api"], "reply_count": 3, "created_at": "2026-09-12T11:00:00Z", "user_email": "claire@umbrellabio.example"},
        {"_id": "tkt-04", "org_id": 3, "status": "RESOLVED", "priority": "SEV3", "tags": ["onboarding"], "reply_count": 2, "created_at": "2026-08-20T14:00:00Z", "user_email": "a@initech.example"},
        {"_id": "tkt-05", "org_id": 6, "status": "OPEN", "priority": "SEV2", "tags": ["billing", "invoice"], "reply_count": 5, "created_at": "2026-09-15T16:00:00Z", "user_email": "h@hooli.example"},
        {"_id": "tkt-06", "org_id": 4, "status": "CLOSED", "priority": "SEV3", "tags": ["feature_request"], "reply_count": 1, "created_at": "2026-09-18T12:00:00Z", "user_email": "b@soylent.example"},
    ]
    tkt_num = 7
    for month in MONTHS_18:
        q = _quarter_for_month(month)
        for _ in range(10):
            if tkt_num > 180:
                break
            org_id = rng.randint(1, 36)
            if q == "2026-Q3":
                tags = rng.choice([["billing", "sla"], ["latency", "api"], ["billing", "credit"]])
                prio = rng.choice(["SEV1", "SEV2"])
            else:
                tags = rng.choice([["onboarding"], ["feature_request"], ["billing", "invoice"], ["api"]])
                prio = rng.choice(["SEV2", "SEV3"])
            st = rng.choice(["OPEN", "RESOLVED", "CLOSED"])
            day = _pick_day(rng, month)
            support_tickets.append({
                "_id": f"tkt-{tkt_num:04d}",
                "org_id": org_id,
                "status": st,
                "priority": prio,
                "tags": tags,
                "reply_count": rng.randint(1, 8),
                "created_at": f"{day}T10:00:00Z",
                "user_email": f"ops{org_id}@org{org_id}.example",
            })
            tkt_num += 1

    flag_evals: List[Dict[str, Any]] = [
        {"_id": "ff-01", "org_id": 1, "flag_key": "hybrid_rag_v2", "enabled": True, "eval_count": 1200},
        {"_id": "ff-02", "org_id": 2, "flag_key": "hybrid_rag_v2", "enabled": True, "eval_count": 940},
        {"_id": "ff-03", "org_id": 3, "flag_key": "fast_export", "enabled": False, "eval_count": 310},
    ]
    flags = ["hybrid_rag_v2", "fast_export", "insight_planner_v2", "vision_ocr_split", "schema_guard_strict"]
    for ff_num in range(4, 251):
        flag_evals.append({
            "_id": f"ff-{ff_num:04d}",
            "org_id": ((ff_num - 1) % 36) + 1,
            "flag_key": flags[ff_num % len(flags)],
            "enabled": rng.random() > 0.25,
            "eval_count": rng.randint(80, 2500),
        })

    webhook_logs: List[Dict[str, Any]] = [
        {"_id": "wh-01", "org_id": 1, "http_status": 200, "attempt": 1, "delivered_at": "2026-08-01T10:05:00Z"},
        {"_id": "wh-02", "org_id": 2, "http_status": 502, "attempt": 3, "delivered_at": "2026-08-05T14:05:00Z"},
        {"_id": "wh-03", "org_id": 5, "http_status": 200, "attempt": 1, "delivered_at": "2026-09-01T08:05:00Z"},
    ]
    wh_num = 4
    for month in MONTHS_18:
        for _ in range(11):
            if wh_num > 200:
                break
            is_q3 = "2026-07" <= month <= "2026-09"
            if is_q3 and rng.random() < 0.50:
                org_id = rng.choice([o for o in range(1, 37) if (o in (2, 4)) or (o >= 7 and o % 3 == 1)])
            else:
                org_id = rng.randint(1, 36)
            is_emea = (org_id in (2, 4)) or (org_id >= 7 and org_id % 3 == 1)
            fail_prob = 0.45 if (is_q3 and is_emea) else 0.05
            http_st = 502 if rng.random() < fail_prob else 200
            webhook_logs.append({
                "_id": f"wh-{wh_num:04d}",
                "org_id": org_id,
                "http_status": http_st,
                "attempt": 3 if http_st != 200 else 1,
                "delivered_at": f"{_pick_day(rng, month)}T12:05:00Z",
            })
            wh_num += 1

    payload = {
        "databases": {
            "cloudpulse_telemetry": {
                "product_events": product_events,
                "support_ticket_threads": support_tickets,
                "feature_flag_evaluations": flag_evals,
                "webhook_delivery_logs": webhook_logs,
            }
        }
    }
    fixture_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return fixture_path


def compute_rich_summary(
    sqlite_paths: Dict[str, Path],
    mongo_fixture_path: Path,
) -> Dict[str, Any]:
    """Compute deterministic KPIs, monthly/quarterly series, and anomaly stats from generated fixtures."""
    mongo_raw = json.loads(mongo_fixture_path.read_text(encoding="utf-8"))
    mongo_colls = mongo_raw["databases"]["cloudpulse_telemetry"]

    # --- CloudPulse ---
    cp_conn = sqlite3.connect(str(sqlite_paths["cloudpulse_billing"]))
    cp_cur = cp_conn.cursor()
    cp_org_count = int(cp_cur.execute("SELECT COUNT(*) FROM organizations").fetchone()[0])
    cp_inv_count = int(cp_cur.execute("SELECT COUNT(*) FROM invoices").fetchone()[0])
    cp_li_count = int(cp_cur.execute("SELECT COUNT(*) FROM invoice_line_items").fetchone()[0])
    cp_pay_count = int(cp_cur.execute("SELECT COUNT(*) FROM payments").fetchone()[0])
    cp_ref_count = int(cp_cur.execute("SELECT COUNT(*) FROM refunds").fetchone()[0])
    cp_sla_count = int(cp_cur.execute("SELECT COUNT(*) FROM sla_incidents").fetchone()[0])
    cp_total_invoiced = round(float(cp_cur.execute("SELECT COALESCE(SUM(total_amount), 0) FROM invoices").fetchone()[0]), 2)
    cp_paid_total = round(float(cp_cur.execute("SELECT COALESCE(SUM(total_amount), 0) FROM invoices WHERE status='PAID'").fetchone()[0]), 2)
    cp_total_refunds = round(float(cp_cur.execute("SELECT COALESCE(SUM(amount), 0) FROM refunds").fetchone()[0]), 2)

    q2_eu_sla_breaches = int(cp_cur.execute(
        """
        SELECT COUNT(*) FROM sla_incidents s
        JOIN organizations o ON s.org_id = o.id
        WHERE o.region = 'EMEA' AND s.breached = 1
          AND s.occurred_at >= '2026-04-01' AND s.occurred_at <= '2026-06-30'
        """
    ).fetchone()[0])
    q3_eu_sla_breaches = int(cp_cur.execute(
        """
        SELECT COUNT(*) FROM sla_incidents s
        JOIN organizations o ON s.org_id = o.id
        WHERE o.region = 'EMEA' AND s.breached = 1
          AND s.occurred_at >= '2026-07-01' AND s.occurred_at <= '2026-09-30'
        """
    ).fetchone()[0])

    cp_monthly_rows = cp_cur.execute(
        """
        SELECT substr(issued_at, 1, 7) AS m,
               ROUND(SUM(total_amount), 2) AS invoiced,
               ROUND(SUM(CASE WHEN status='PAID' THEN total_amount ELSE 0 END), 2) AS paid
        FROM invoices
        GROUP BY m
        ORDER BY m
        """
    ).fetchall()
    cp_monthly_revenue = [
        {"month": r[0], "invoiced": float(r[1]), "paid": float(r[2])}
        for r in cp_monthly_rows
    ]
    cp_conn.close()

    # --- NorthStar ---
    ns_conn = sqlite3.connect(str(sqlite_paths["northstar_ops"]))
    ns_cur = ns_conn.cursor()
    ns_cust_count = int(ns_cur.execute("SELECT COUNT(*) FROM customers").fetchone()[0])
    ns_prod_count = int(ns_cur.execute("SELECT COUNT(*) FROM products").fetchone()[0])
    ns_ord_count = int(ns_cur.execute("SELECT COUNT(*) FROM orders").fetchone()[0])
    ns_oi_count = int(ns_cur.execute("SELECT COUNT(*) FROM order_items").fetchone()[0])
    ns_ship_count = int(ns_cur.execute("SELECT COUNT(*) FROM shipments").fetchone()[0])
    ns_ret_count = int(ns_cur.execute("SELECT COUNT(*) FROM returns").fetchone()[0])
    ns_total_rev = round(float(ns_cur.execute("SELECT COALESCE(SUM(total_amount), 0) FROM orders").fetchone()[0]), 2)

    q3_apac_tot, q3_apac_del = ns_cur.execute(
        """
        SELECT COUNT(*),
               COALESCE(SUM(CASE WHEN s.delivery_status = 'DELAYED' THEN 1 ELSE 0 END), 0)
        FROM shipments s
        JOIN orders o ON s.order_id = o.id
        WHERE o.region = 'APAC'
          AND s.shipped_at >= '2026-07-01' AND s.shipped_at <= '2026-09-30'
        """
    ).fetchone()
    q3_apac_delay_rate = round(float(q3_apac_del) / float(q3_apac_tot), 4) if q3_apac_tot else 0.0

    q2_apac_tot, q2_apac_del = ns_cur.execute(
        """
        SELECT COUNT(*),
               COALESCE(SUM(CASE WHEN s.delivery_status = 'DELAYED' THEN 1 ELSE 0 END), 0)
        FROM shipments s
        JOIN orders o ON s.order_id = o.id
        WHERE o.region = 'APAC'
          AND s.shipped_at >= '2026-04-01' AND s.shipped_at <= '2026-06-30'
        """
    ).fetchone()
    q2_apac_delay_rate = round(float(q2_apac_del) / float(q2_apac_tot), 4) if q2_apac_tot else 0.0

    ns_monthly_rows = ns_cur.execute(
        """
        SELECT substr(order_date, 1, 7) AS m,
               COUNT(*) AS orders,
               ROUND(SUM(total_amount), 2) AS revenue
        FROM orders
        GROUP BY m
        ORDER BY m
        """
    ).fetchall()
    ns_monthly_orders = [
        {"month": r[0], "orders": int(r[1]), "revenue": float(r[2])}
        for r in ns_monthly_rows
    ]
    ns_conn.close()

    # --- MedVista ---
    mv_conn = sqlite3.connect(str(sqlite_paths["medvista_clinical_ops"]))
    mv_cur = mv_conn.cursor()
    mv_clinic_count = int(mv_cur.execute("SELECT COUNT(*) FROM clinics").fetchone()[0])
    mv_patient_count = int(mv_cur.execute("SELECT COUNT(*) FROM patients").fetchone()[0])
    mv_claim_count = int(mv_cur.execute("SELECT COUNT(*) FROM claims").fetchone()[0])
    mv_denial_count = int(mv_cur.execute("SELECT COUNT(*) FROM claim_denials").fetchone()[0])
    mv_total_billed = round(float(mv_cur.execute("SELECT COALESCE(SUM(billed_amount), 0) FROM claims").fetchone()[0]), 2)
    mv_denied_amount = round(float(mv_cur.execute("SELECT COALESCE(SUM(billed_amount), 0) FROM claims WHERE status='DENIED'").fetchone()[0]), 2)
    mv_overtime_q3 = round(float(mv_cur.execute(
        """
        SELECT COALESCE(SUM(overtime_hours), 0) FROM staffing_shifts
        WHERE clinic_id IN (1, 2)
          AND shift_date >= '2026-07-01' AND shift_date <= '2026-09-30'
        """
    ).fetchone()[0]), 2)
    mv_monthly_rows = mv_cur.execute(
        """
        SELECT substr(submitted_at, 1, 7) AS m,
               ROUND(SUM(billed_amount), 2) AS billed,
               ROUND(SUM(CASE WHEN status='DENIED' THEN billed_amount ELSE 0 END), 2) AS denied
        FROM claims
        GROUP BY m
        ORDER BY m
        """
    ).fetchall()
    mv_monthly_claims = [
        {"month": r[0], "billed": float(r[1]), "denied": float(r[2])}
        for r in mv_monthly_rows
    ]
    mv_conn.close()

    return {
        "cloudpulse": {
            "org_count": cp_org_count,
            "invoice_count": cp_inv_count,
            "line_item_count": cp_li_count,
            "payment_count": cp_pay_count,
            "refund_count": cp_ref_count,
            "sla_incident_count": cp_sla_count,
            "total_invoiced": cp_total_invoiced,
            "paid_total": cp_paid_total,
            "total_refunds": cp_total_refunds,
            "q2_eu_sla_breach_count": q2_eu_sla_breaches,
            "q3_eu_sla_breach_count": q3_eu_sla_breaches,
            "mongo_event_count": len(mongo_colls["product_events"]),
            "mongo_ticket_count": len(mongo_colls["support_ticket_threads"]),
            "mongo_flag_eval_count": len(mongo_colls["feature_flag_evaluations"]),
            "mongo_webhook_count": len(mongo_colls["webhook_delivery_logs"]),
            "monthly_revenue": cp_monthly_revenue,
        },
        "northstar": {
            "customer_count": ns_cust_count,
            "product_count": ns_prod_count,
            "order_count": ns_ord_count,
            "order_item_count": ns_oi_count,
            "shipment_count": ns_ship_count,
            "return_count": ns_ret_count,
            "total_order_revenue": ns_total_rev,
            "q2_apac_delay_rate": q2_apac_delay_rate,
            "q3_apac_delay_rate": q3_apac_delay_rate,
            "monthly_orders": ns_monthly_orders,
        },
        "medvista": {
            "clinic_count": mv_clinic_count,
            "patient_count": mv_patient_count,
            "claim_count": mv_claim_count,
            "denial_count": mv_denial_count,
            "total_billed": mv_total_billed,
            "denied_amount": mv_denied_amount,
            "denial_rate": round(mv_denial_count / mv_claim_count, 4) if mv_claim_count else 0.0,
            "overtime_hours_boston_cambridge_q3": mv_overtime_q3,
            "monthly_claims": mv_monthly_claims,
        },
    }
