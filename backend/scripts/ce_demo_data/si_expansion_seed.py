"""Deterministic SI-0 3-vertical expansion fixture writer & verifier (no DB migrations)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

SI_EXPANSION_DIRNAME = "si_expansion"

SI_FIXTURE_FILES = (
    "rls_subject_attributes.json",
    "warehouse_explain_plans.json",
    "snowflake_250_table_catalog.json",
    "crm_ticketing_mock_stores.json",
    "knowledge_acl_fixtures.json",
    "embed_analytics_keys.json",
)


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def _build_snowflake_250_catalog() -> List[Dict[str, Any]]:
    """Build a deterministic 250-table abbreviated Snowflake catalog for CloudPulse."""
    anchor_tables = [
        ("fct_arr_rev_v3", "revenue", ["acct_id", "arr_usd", "mrr_usd", "rec_dt", "rgn_cd"]),
        ("dim_cust_acct", "customer", ["acct_id", "cust_nm", "seg_cd", "rgn_cd", "tier_cd"]),
        ("fct_chrg_inv_dtl", "billing", ["inv_id", "acct_id", "chrg_amt", "stat_cd", "due_dt"]),
        ("dim_sub_pln_tier", "subscriptions", ["pln_id", "tier_cd", "seat_prc", "bil_cyc"]),
        ("fct_usg_mtr_dly", "telemetry", ["mtr_id", "acct_id", "evt_cnt", "api_cnt", "dt"]),
        ("fct_sla_inc_log", "reliability", ["inc_id", "acct_id", "sev_cd", "brch_flg", "dur_sec"]),
        ("fct_rfnd_adj_trn", "billing", ["rfnd_id", "inv_id", "amt_usd", "rsn_cd", "crtd_dt"]),
        ("dim_usr_role_map", "identity", ["usr_id", "acct_id", "role_cd", "sso_flg", "actv_flg"]),
        ("fct_churn_evt_qtr", "retention", ["ch_id", "acct_id", "mrr_lost", "rsn_cd", "qtr_cd"]),
        ("dim_mkt_camp_atr", "growth", ["cmp_id", "chnl_cd", "cac_usd", "lead_cnt", "dt"]),
    ]

    domains = [
        ("rev", "revenue", ["acct_id", "amt_usd", "rec_dt", "rgn_cd"]),
        ("bil", "billing", ["inv_id", "acct_id", "chrg_amt", "stat_cd"]),
        ("usg", "telemetry", ["evt_id", "acct_id", "qty", "evt_ts"]),
        ("sup", "support", ["tkt_id", "acct_id", "prio_cd", "sla_min"]),
        ("crm", "crm", ["opp_id", "acct_id", "stg_cd", "val_usd"]),
        ("sec", "security", ["aud_id", "usr_id", "act_cd", "ip_hash"]),
        ("mkt", "growth", ["cmp_id", "seg_cd", "clk_cnt", "conv_cnt"]),
        ("prd", "product", ["feat_id", "acct_id", "sess_cnt", "err_cnt"]),
        ("fin", "finance", ["gl_id", "cost_ctr", "dr_amt", "cr_amt"]),
        ("hr", "internal", ["emp_id", "dept_cd", "band_cd", "hire_dt"]),
    ]
    prefixes = ("fct", "dim", "agg", "stg", "mrt")

    tables: List[Dict[str, Any]] = []
    for name, domain, cols in anchor_tables:
        tables.append({
            "schema": "ANALYTICS",
            "table_name": name,
            "domain": domain,
            "row_estimate": 250_000,
            "columns": cols,
        })

    idx = 1
    while len(tables) < 250:
        abbr, domain, cols = domains[(idx - 1) % len(domains)]
        prefix = prefixes[(idx - 1) % len(prefixes)]
        name = f"{prefix}_{abbr}_tbl_{idx:03d}"
        tables.append({
            "schema": "ANALYTICS" if prefix in ("fct", "dim", "mrt") else "STAGING",
            "table_name": name,
            "domain": domain,
            "row_estimate": 10_000 + (idx * 1_337) % 900_000,
            "columns": cols,
        })
        idx += 1

    return tables


def _build_knowledge_acl_payload() -> Dict[str, Any]:
    """Build 500 synthetic Drive/Notion chunks with exact 2.0% (10/500) executive selectivity."""
    chunks: List[Dict[str, Any]] = []
    for i in range(490):
        group = "group:engineering" if i % 2 == 0 else "group:sales"
        chunks.append({
            "chunk_id": f"cp-acl-chunk-{i:04d}",
            "doc_id": f"cp-doc-{(i // 10):03d}",
            "source": "notion" if i % 3 == 0 else "google_drive",
            "acl_principals": [group],
            "revoked": False,
        })
    for i in range(490, 500):
        chunks.append({
            "chunk_id": f"cp-acl-chunk-{i:04d}",
            "doc_id": "cp-doc-exec-board",
            "source": "google_drive",
            "acl_principals": ["group:executive"],
            "revoked": False,
        })

    return {
        "cloudpulse": {
            "total_chunks": len(chunks),
            "restricted_group": "group:executive",
            "restricted_chunk_count": 10,
            "selectivity_pct": round((10 / len(chunks)) * 100.0, 2),
            "chunks": chunks,
        },
        "medvista": {
            "hipaa_policy_docs": [
                {
                    "doc_id": "mv-hipaa-001",
                    "source": "sharepoint",
                    "acl_principals": ["group:clinical_directors"],
                    "contains_phi": False,
                },
                {
                    "doc_id": "mv-hipaa-002",
                    "source": "sharepoint",
                    "acl_principals": ["group:clinic_north", "group:compliance"],
                    "contains_phi": True,
                },
            ]
        },
    }


def seed_si_expansion_fixtures(
    data_dir: Path,
    tenants_by_slug: Dict[str, Any],
) -> Dict[str, Any]:
    """Write deterministic SI-0 3-vertical JSON fixtures under <data_dir>/si_expansion/."""
    out_dir = Path(data_dir) / SI_EXPANSION_DIRNAME
    out_dir.mkdir(parents=True, exist_ok=True)

    rls_payload = {
        "version": "si0",
        "cloudpulse": {
            "tenant_id": getattr(tenants_by_slug.get("cloudpulse"), "id", None),
            "rls_column": "region",
            "subjects": {
                "admin@cloudpulse.test": {"role": "Admin", "region": ["NA", "EMEA", "APAC"]},
                "dev@cloudpulse.test": {"role": "Developer", "region": ["NA", "EMEA"]},
                "owner@cloudpulse.test": {"role": "Business Owner", "region": ["NA"]},
                "analyst@cloudpulse.test": {"role": "Analyst", "region": ["EMEA"]},
                "viewer@cloudpulse.test": {"role": "Viewer", "region": ["APAC"]},
            },
        },
        "medvista": {
            "tenant_id": getattr(tenants_by_slug.get("medvista"), "id", None),
            "rls_column": "clinic_id",
            "cls_restricted_columns": ["compensation", "ssn"],
            "subjects": {
                "admin@medvista.test": {"role": "Admin", "clinic_id": ["clinic_north", "clinic_south", "clinic_west"]},
                "dev@medvista.test": {"role": "Developer", "clinic_id": ["clinic_north"]},
                "owner@medvista.test": {"role": "Business Owner", "clinic_id": ["clinic_north", "clinic_south"]},
                "analyst@medvista.test": {"role": "Analyst", "clinic_id": ["clinic_south"]},
                "viewer@medvista.test": {"role": "Viewer", "clinic_id": ["clinic_west"]},
            },
        },
    }

    explain_payload = {
        "version": "si0",
        "default_max_bytes_cap": 1_073_741_824,
        "plans": [
            {
                "id": "sf-safe-01",
                "dialect": "snowflake",
                "sql": "SELECT rgn_cd, SUM(arr_usd) FROM fct_arr_rev_v3 WHERE rec_dt >= '2026-01-01' GROUP BY rgn_cd LIMIT 50",
                "estimated_bytes_scanned": 52_428_800,
                "estimated_cost_usd": 0.01,
                "within_cap": True,
            },
            {
                "id": "sf-overcap-01",
                "dialect": "snowflake",
                "sql": "SELECT * FROM fct_usg_mtr_dly",
                "estimated_bytes_scanned": 85_899_345_920,
                "estimated_cost_usd": 12.80,
                "within_cap": False,
            },
            {
                "id": "bq-safe-01",
                "dialect": "bigquery",
                "sql": "SELECT acct_id, SUM(chrg_amt) FROM `cloudpulse.analytics.fct_chrg_inv_dtl` WHERE stat_cd = 'PAID' GROUP BY acct_id LIMIT 100",
                "estimated_bytes_scanned": 16_777_216,
                "estimated_cost_usd": 0.0001,
                "within_cap": True,
            },
            {
                "id": "bq-overcap-01",
                "dialect": "bigquery",
                "sql": "SELECT * FROM `cloudpulse.analytics.fct_usg_mtr_dly` CROSS JOIN `cloudpulse.analytics.dim_cust_acct`",
                "estimated_bytes_scanned": 128_849_018_880,
                "estimated_cost_usd": 0.80,
                "within_cap": False,
            },
            {
                "id": "ch-safe-01",
                "dialect": "clickhouse",
                "sql": "SELECT dt, count() FROM fct_usg_mtr_dly WHERE dt >= today() - 7 GROUP BY dt LIMIT 7",
                "estimated_bytes_scanned": 8_388_608,
                "estimated_cost_usd": 0.0005,
                "within_cap": True,
            },
        ],
    }

    catalog_tables = _build_snowflake_250_catalog()
    catalog_payload = {
        "version": "si0",
        "tenant_slug": "cloudpulse",
        "dialect": "snowflake",
        "table_count": len(catalog_tables),
        "tables": catalog_tables,
    }

    crm_payload = {
        "version": "si0",
        "tenant_slug": "northstar",
        "zendesk_tickets": [
            {"id": "ZD-1001", "subject": "Damaged Trail Backpack zipper", "order_id": "1001", "status": "open"},
            {"id": "ZD-1002", "subject": "Express shipping refund request", "order_id": "1004", "status": "pending"},
        ],
        "jira_issues": [
            {"key": "NS-412", "summary": "Carrier API delay webhook retry", "priority": "High", "status": "In Progress"},
        ],
        "hubspot_deals": [
            {"id": "HS-8801", "name": "Summit Outfitters Wholesale Q1", "amount_usd": 24500.0, "stage": "qualifiedtobuy"},
        ],
    }

    acl_payload = _build_knowledge_acl_payload()

    embed_payload = {
        "version": "si0",
        "tenant_slug": "cloudpulse",
        "sample_keys": [
            {
                "public_key": "ek_live_cloudpulse_acme_demo",
                "label": "Acme Corp Customer Portal Embed",
                "allowed_origins": ["https://portal.acme.example"],
                "rls_context": {"customer_org_id": "acme_corp"},
                "scopes": ["kpi:read", "ask:read"],
                "note": "Non-secret SI-0 fixture metadata only; no signing secret stored.",
            }
        ],
    }

    _write_json(out_dir / "rls_subject_attributes.json", rls_payload)
    _write_json(out_dir / "warehouse_explain_plans.json", explain_payload)
    _write_json(out_dir / "snowflake_250_table_catalog.json", catalog_payload)
    _write_json(out_dir / "crm_ticketing_mock_stores.json", crm_payload)
    _write_json(out_dir / "knowledge_acl_fixtures.json", acl_payload)
    _write_json(out_dir / "embed_analytics_keys.json", embed_payload)

    return {
        "fixture_dir": str(out_dir),
        "files_written": list(SI_FIXTURE_FILES),
        "tenants": ["cloudpulse", "northstar", "medvista"],
        "snowflake_catalog_tables": len(catalog_tables),
        "acl_total_chunks": acl_payload["cloudpulse"]["total_chunks"],
        "acl_restricted_chunks": acl_payload["cloudpulse"]["restricted_chunk_count"],
        "acl_selectivity_pct": acl_payload["cloudpulse"]["selectivity_pct"],
    }


def verify_si_expansion_fixtures(data_dir: Path) -> Dict[str, Any]:
    """Verify SI-0 sidecar JSON fixture completeness and key invariants."""
    out_dir = Path(data_dir) / SI_EXPANSION_DIRNAME
    errors: List[str] = []

    for filename in SI_FIXTURE_FILES:
        if not (out_dir / filename).is_file():
            errors.append(f"Missing SI expansion fixture: {filename}")

    catalog_tables = 0
    acl_total = 0
    acl_restricted = 0
    acl_selectivity = 0.0

    cat_path = out_dir / "snowflake_250_table_catalog.json"
    if cat_path.is_file():
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
        tables = cat.get("tables", [])
        catalog_tables = len(tables)
        unique_names = {t["table_name"] for t in tables}
        if catalog_tables != 250 or len(unique_names) != 250:
            errors.append(f"Expected 250 unique Snowflake tables, got {catalog_tables} ({len(unique_names)} unique)")

    acl_path = out_dir / "knowledge_acl_fixtures.json"
    if acl_path.is_file():
        acl = json.loads(acl_path.read_text(encoding="utf-8"))
        cp = acl.get("cloudpulse", {})
        acl_total = len(cp.get("chunks", []))
        acl_restricted = sum(1 for c in cp.get("chunks", []) if "group:executive" in c.get("acl_principals", []))
        acl_selectivity = round((acl_restricted / acl_total) * 100.0, 2) if acl_total else 0.0
        if acl_total != 500 or acl_restricted != 10:
            errors.append(f"Expected 10/500 (2.0%) ACL chunks, got {acl_restricted}/{acl_total}")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "fixture_dir": str(out_dir),
        "snowflake_catalog_tables": catalog_tables,
        "acl_total_chunks": acl_total,
        "acl_restricted_chunks": acl_restricted,
        "acl_selectivity_pct": acl_selectivity,
    }
