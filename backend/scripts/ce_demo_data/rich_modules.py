"""
Full-Platform Dashboard Modules Seeder for `--profile rich`.

Seeds per tenant using deterministic PRNG (`random.Random(20261207)`):
- GlossaryTerm (6-8 approved terms per tenant, dialect-aware SQL expressions)
- SavedAnalysis (3 shared analyses) + 2 completed AnalysisRun rows each
- AlertRule (3 active rules) + 2 AlertEvaluationRun rows each + 1-2 AlertEvent rows
- SourceSchemaSnapshot (v1 + v2 per relational DatabaseConnection),
  QualityRule (3 per tenant), SchemaDriftEvent (1 per tenant), SourceDependency
- Dataset (~400-row de-identified AutoML CSV persisted via storage_svc.store_dataset_file)
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import random
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import models
from services.alert_service import compute_segment_contributors


RELATIONAL_DB_TYPES = {"sqlite", "postgresql", "mysql", "mariadb"}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _pick_admin_user(user_map: Dict[str, Any]) -> Any:
    for user in user_map.values():
        if str(getattr(user, "role", "")).lower() in ("admin", "superadmin"):
            return user
    return next(iter(user_map.values()))


def _pick_relational_conns(conn_map: Dict[str, Any]) -> List[Tuple[str, Any]]:
    return [
        (name, conn)
        for name, conn in conn_map.items()
        if str(getattr(conn, "db_type", "")).lower() in RELATIONAL_DB_TYPES
    ]


def _dialect_month_expr(col: str, db_type: str) -> str:
    dt = (db_type or "sqlite").lower()
    if dt in ("mysql", "mariadb"):
        return f"DATE_FORMAT({col}, '%Y-%m')"
    if dt == "postgresql":
        return f"TO_CHAR({col}::date, 'YYYY-MM')"
    return f"substr({col}, 1, 7)"


def _pg_numeric_round(sql: str, db_type: str) -> str:
    """Rewrite ``ROUND(x, n)`` to ``ROUND(CAST(x AS NUMERIC), n)`` for PostgreSQL.

    PostgreSQL has no ``ROUND(double precision, integer)``; SUM/AVG over REAL
    columns are double precision there, so the two-argument form fails. Other
    dialects are returned unchanged.
    """
    if (db_type or "").lower() not in ("postgresql", "postgres"):
        return sql
    out: List[str] = []
    i = 0
    upper = sql.upper()
    while True:
        j = upper.find("ROUND(", i)
        if j < 0:
            out.append(sql[i:])
            break
        if j > 0 and (sql[j - 1].isalnum() or sql[j - 1] == "_"):
            out.append(sql[i:j + 6])
            i = j + 6
            continue
        start = j + 6
        depth = 1
        k = start
        last_top_comma = -1
        while k < len(sql) and depth:
            ch = sql[k]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif ch == "," and depth == 1:
                last_top_comma = k
            k += 1
        if depth or last_top_comma < 0:
            out.append(sql[i:k])
            i = k
            continue
        arg = sql[start:last_top_comma].strip()
        places = sql[last_top_comma + 1:k - 1].strip()
        arg = _pg_numeric_round(arg, db_type)
        if not arg.upper().startswith("CAST("):
            arg = f"CAST({arg} AS NUMERIC)"
        out.append(sql[i:j] + f"ROUND({arg}, {places})")
        i = k
    return "".join(out)


def _sql_table_column_refs(sql: Optional[str], db_type: str = "sqlite") -> List[Tuple[str, Optional[str]]]:
    """Return ``(table, column)`` pairs a SELECT reads, in measure-first order.

    Columns inside aggregate functions come first, then the rest; table aliases
    are resolved and SELECT-list aliases (``ORDER BY month``) are ignored. A
    query without column references yields ``(table, None)``. Fragments or
    unparsable SQL yield ``[]``.
    """
    if not sql or not str(sql).strip():
        return []
    try:
        import sqlglot
        from sqlglot import exp
    except Exception:
        return []
    dialect = {"postgresql": "postgres", "mysql": "mysql", "mariadb": "mysql"}.get((db_type or "").lower(), "sqlite")
    try:
        tree = sqlglot.parse_one(str(sql), read=dialect)
    except Exception:
        return []
    if tree is None or not isinstance(tree, (exp.Select, exp.Union, exp.Subquery)) and tree.find(exp.Select) is None:
        return []
    tables = [t for t in tree.find_all(exp.Table) if t.name]
    if not tables:
        return []
    alias_map: Dict[str, str] = {}
    for t in tables:
        alias_map[t.alias_or_name] = t.name
        alias_map[t.name] = t.name
    select_aliases = {a.alias for a in tree.find_all(exp.Alias) if a.alias}

    def _resolve(col: Any, inside_aggregate: bool = False) -> Optional[Tuple[str, str]]:
        name = col.name
        if not name or name == "*":
            return None
        if col.table:
            tbl = alias_map.get(col.table)
            return (tbl, name) if tbl else None
        # ``ORDER BY month`` names a SELECT alias, not a column; inside an
        # aggregate (``SUM(mrr) AS mrr``) the name is the real column.
        if name in select_aliases and not inside_aggregate:
            return None
        distinct_tables = {t.name for t in tables}
        if len(distinct_tables) == 1:
            return (next(iter(distinct_tables)), name)
        return None

    ordered: List[Tuple[str, Optional[str]]] = []
    seen = set()
    agg_cols = [c for agg in tree.find_all(exp.AggFunc) for c in agg.find_all(exp.Column)]
    agg_ids = {id(c) for c in agg_cols}
    for col in agg_cols + list(tree.find_all(exp.Column)):
        ref = _resolve(col, inside_aggregate=id(col) in agg_ids)
        if ref and ref not in seen:
            seen.add(ref)
            ordered.append(ref)
    if not ordered:
        ordered.append((tables[0].name, None))
    return ordered


def _glossary_specs(slug: str, db_type: str, summary: Dict[str, Any]) -> List[Dict[str, Any]]:
    specs = _raw_glossary_specs(slug, db_type, summary)
    for spec in specs:
        spec["sql_expression"] = _pg_numeric_round(spec["sql_expression"], db_type)
    return specs


def _raw_glossary_specs(slug: str, db_type: str, summary: Dict[str, Any]) -> List[Dict[str, Any]]:
    if slug == "cloudpulse":
        m_inv = _dialect_month_expr("issued_at", db_type)
        return [
            {
                "term": "Monthly Recurring Revenue (MRR)",
                "definition": "Total active subscription recurring revenue across all paying CloudPulse organizations.",
                "synonyms": ["MRR", "recurring revenue", "active subscription run rate"],
                "sql_expression": "SELECT COALESCE(SUM(mrr), 0) AS mrr FROM subscriptions WHERE UPPER(status) = 'ACTIVE'",
            },
            {
                "term": "Net Collected Revenue",
                "definition": "Total settled customer payments minus issued refunds across billing periods.",
                "synonyms": ["net revenue", "collected revenue", "net cash"],
                "sql_expression": "SELECT (SELECT COALESCE(SUM(amount), 0) FROM payments) - (SELECT COALESCE(SUM(amount), 0) FROM refunds) AS net_collected_revenue",
            },
            {
                "term": "SLA Breach Count",
                "definition": "Number of recorded SLA incidents where contracted uptime or latency thresholds were breached.",
                "synonyms": ["SLA breaches", "uptime breaches", "latency incidents"],
                "sql_expression": "SELECT COUNT(*) AS sla_breaches FROM sla_incidents WHERE breached = 1",
            },
            {
                "term": "EU SLA Breach Count",
                "definition": "Count of breached SLA incidents for organizations in the EMEA region (the region code used for EU customers).",
                "synonyms": ["EU breaches", "EMEA SLA breaches", "European SLA incidents"],
                "sql_expression": "SELECT COUNT(*) AS eu_breaches FROM sla_incidents s JOIN organizations o ON s.org_id = o.id WHERE s.breached = 1 AND o.region = 'EMEA'",
            },
            {
                "term": "Invoice Collection Rate",
                "definition": "Share of total invoiced dollars that have been settled via payments.",
                "synonyms": ["collection efficiency", "paid invoice ratio"],
                "sql_expression": "SELECT ROUND(SUM(CASE WHEN status = 'PAID' THEN total_amount ELSE 0 END) * 1.0 / NULLIF(SUM(total_amount), 0), 4) AS collection_rate FROM invoices",
            },
            {
                "term": "Monthly Invoiced Revenue",
                "definition": "Total gross invoice amount grouped by calendar month.",
                "synonyms": ["monthly billing", "gross invoiced"],
                "sql_expression": f"SELECT {m_inv} AS month, ROUND(SUM(total_amount), 2) AS invoiced FROM invoices GROUP BY {m_inv} ORDER BY month",
            },
            {
                "term": "Active Seat Utilization",
                "definition": "Average active seats per organization from monthly usage rollups.",
                "synonyms": ["seat adoption", "active seats"],
                "sql_expression": "SELECT ROUND(AVG(active_seats), 2) AS avg_active_seats FROM usage_rollups",
            },
        ]

    if slug == "northstar":
        m_ord = _dialect_month_expr("order_date", db_type)
        return [
            {
                "term": "Gross Merchandise Revenue",
                "definition": "Total order revenue across all completed and shipped NorthStar retail orders.",
                "synonyms": ["GMV", "total order revenue", "gross sales"],
                "sql_expression": "SELECT ROUND(COALESCE(SUM(total_amount), 0), 2) AS total_order_revenue FROM orders",
            },
            {
                "term": "APAC Shipment Delay Rate",
                "definition": "Proportion of APAC-region shipments marked DELAYED out of total APAC shipments.",
                "synonyms": ["APAC delay rate", "late delivery rate APAC"],
                "sql_expression": "SELECT ROUND(SUM(CASE WHEN s.delivery_status = 'DELAYED' THEN 1 ELSE 0 END) * 1.0 / NULLIF(COUNT(*), 0), 4) AS apac_delay_rate FROM shipments s JOIN orders o ON s.order_id = o.id WHERE o.region = 'APAC'",
            },
            {
                "term": "Average Order Value (AOV)",
                "definition": "Mean total_amount across all NorthStar customer orders.",
                "synonyms": ["AOV", "basket size", "mean order value"],
                "sql_expression": "SELECT ROUND(AVG(total_amount), 2) AS avg_order_value FROM orders",
            },
            {
                "term": "Return Refund Exposure",
                "definition": "Total dollar value of customer returns refunded across order history.",
                "synonyms": ["refunds", "return exposure", "return cost"],
                "sql_expression": "SELECT ROUND(COALESCE(SUM(refund_amount), 0), 2) AS total_return_refunds FROM returns",
            },
            {
                "term": "On-Time Delivery Rate",
                "definition": "Percentage of shipments delivered without delay.",
                "synonyms": ["OTD", "on-time rate"],
                "sql_expression": "SELECT ROUND(SUM(CASE WHEN delivery_status != 'DELAYED' THEN 1 ELSE 0 END) * 1.0 / NULLIF(COUNT(*), 0), 4) AS on_time_rate FROM shipments",
            },
            {
                "term": "Monthly Order Volume",
                "definition": "Monthly count of orders and gross revenue.",
                "synonyms": ["monthly orders", "order cadence"],
                "sql_expression": f"SELECT {m_ord} AS month, COUNT(*) AS order_count, ROUND(SUM(total_amount), 2) AS revenue FROM orders GROUP BY {m_ord} ORDER BY month",
            },
            {
                "term": "Warehouse Stock On Hand",
                "definition": "Total units available across NorthStar regional warehouses.",
                "synonyms": ["inventory on hand", "stock units"],
                "sql_expression": "SELECT COALESCE(SUM(qty_on_hand), 0) AS total_qty_on_hand FROM inventory_snapshots",
            },
        ]

    # Default / medvista
    m_clm = _dialect_month_expr("submitted_at", db_type)
    return [
        {
            "term": "Claim Denial Rate",
            "definition": "Proportion of submitted clinical claims resulting in DENIED status.",
            "synonyms": ["denial rate", "rejected claim ratio"],
            "sql_expression": "SELECT ROUND(SUM(CASE WHEN status = 'DENIED' THEN 1 ELSE 0 END) * 1.0 / NULLIF(COUNT(*), 0), 4) AS denial_rate FROM claims",
        },
        {
            "term": "Total Billed Claims Amount",
            "definition": "Sum of billed_amount across all submitted MedVista claims.",
            "synonyms": ["gross billed", "total billed"],
            "sql_expression": "SELECT ROUND(COALESCE(SUM(billed_amount), 0), 2) AS total_billed FROM claims",
        },
        {
            "term": "Denied Claim Dollars",
            "definition": "Total billed dollars associated with denied insurance claims.",
            "synonyms": ["denied revenue", "denied amount"],
            "sql_expression": "SELECT ROUND(COALESCE(SUM(billed_amount), 0), 2) AS denied_amount FROM claims WHERE status = 'DENIED'",
        },
        {
            "term": "Boston & Cambridge Overtime Hours",
            "definition": "Total clinical staffing overtime hours logged across Boston and Cambridge clinics.",
            "synonyms": ["overtime hours", "Boston overtime", "staffing strain"],
            "sql_expression": "SELECT ROUND(COALESCE(SUM(overtime_hours), 0), 2) AS overtime_hours FROM staffing_shifts WHERE clinic_id IN (1, 2)",
        },
        {
            "term": "Appealable Denial Count",
            "definition": "Number of denied claims eligible for payer appeal.",
            "synonyms": ["appealable denials", "appeal volume"],
            "sql_expression": "SELECT COUNT(*) AS appealable_denials FROM claim_denials WHERE appealed = 1",
        },
        {
            "term": "Monthly Billed vs Denied Claims",
            "definition": "Monthly breakdown of total billed and denied claim amounts.",
            "synonyms": ["monthly claims", "denial trend"],
            "sql_expression": f"SELECT {m_clm} AS month, ROUND(SUM(billed_amount), 2) AS billed, ROUND(SUM(CASE WHEN status = 'DENIED' THEN billed_amount ELSE 0 END), 2) AS denied FROM claims GROUP BY {m_clm} ORDER BY month",
        },
        {
            "term": "Patient Satisfaction Index",
            "definition": "Average post-visit patient satisfaction survey score (1-5 scale).",
            "synonyms": ["CSAT", "patient satisfaction", "survey score"],
            "sql_expression": "SELECT ROUND(AVG(score), 2) AS avg_satisfaction_score FROM satisfaction_surveys",
        },
    ]


def _analysis_specs(slug: str, summary: Dict[str, Any], db_type: str = "sqlite") -> List[Dict[str, Any]]:
    """Saved analyses store *definitions* in ``parameters_json`` (executed on run):

    * ``query_template`` / ``dashboard`` -> ``{"sql": "<SELECT ...>"}``
    * ``metric_recipe`` -> ``{"metrics": [{"name", "target_ref": "table.col", "aggregation", "unit"}]}``

    ``database_id`` is filled in with the primary connection id at seed time.
    ``snapshot_json`` is only the seeded historical run output.
    """
    t_sum = summary.get(slug, {})
    if slug == "cloudpulse":
        m_sla = _dialect_month_expr("s.occurred_at", db_type)
        m_inv = _dialect_month_expr("issued_at", db_type)
        return [
            {
                "title": "Q3 EU SLA Breach & Latency Root-Cause",
                "description": "Compares Q2 vs Q3 EU (EMEA) SLA breaches by month.",
                "analysis_type": "query_template",
                "parameters_json": {
                    "sql": (
                        f"SELECT {m_sla} AS month, COUNT(*) AS emea_breaches FROM sla_incidents s "
                        "JOIN organizations o ON s.org_id = o.id "
                        f"WHERE s.breached = 1 AND o.region = 'EMEA' AND {m_sla} BETWEEN '2026-04' AND '2026-09' "
                        f"GROUP BY {m_sla} ORDER BY month"
                    ),
                },
                "snapshot_json": {"metric": "eu_sla_breaches", "q2": t_sum.get("q2_eu_sla_breach_count", 0), "q3": t_sum.get("q3_eu_sla_breach_count", 0)},
            },
            {
                "title": "Enterprise Subscription MRR & Collection Health",
                "description": "Tracks invoiced totals, settled payments, and refund leakage across tiers.",
                "analysis_type": "metric_recipe",
                "parameters_json": {
                    "metrics": [
                        {"name": "Total invoiced", "target_ref": "invoices.total_amount", "aggregation": "SUM", "unit": "USD"},
                        {"name": "Total payments", "target_ref": "payments.amount", "aggregation": "SUM", "unit": "USD"},
                        {"name": "Total refunds", "target_ref": "refunds.amount", "aggregation": "SUM", "unit": "USD"},
                    ],
                },
                "snapshot_json": {"total_invoiced": t_sum.get("total_invoiced", 0), "total_refunds": t_sum.get("total_refunds", 0)},
            },
            {
                "title": "Executive CloudPulse Revenue & Reliability Brief",
                "description": "Board-ready synthesis of monthly recurring revenue and SLA incident trends.",
                "analysis_type": "dashboard",
                "parameters_json": {
                    "sql": _pg_numeric_round(
                        f"SELECT {m_inv} AS month, ROUND(SUM(total_amount), 2) AS invoiced FROM invoices GROUP BY {m_inv} ORDER BY month",
                        db_type,
                    ),
                },
                "snapshot_json": {"monthly_points": len(t_sum.get("monthly_revenue", []))},
            },
        ]
    if slug == "northstar":
        m_ship = _dialect_month_expr("s.shipped_at", db_type)
        m_ord = _dialect_month_expr("order_date", db_type)
        return [
            {
                "title": "Q3 APAC Carrier Delay Spike Investigation",
                "description": "Quantifies Q2 vs Q3 APAC shipment delay rate escalation by carrier.",
                "analysis_type": "query_template",
                "parameters_json": {
                    "sql": _pg_numeric_round(
                        f"SELECT {m_ship} AS month, s.carrier AS carrier, COUNT(*) AS shipments, "
                        "ROUND(SUM(CASE WHEN s.delivery_status = 'DELAYED' THEN 1 ELSE 0 END) * 1.0 / NULLIF(COUNT(*), 0), 4) AS delay_rate "
                        "FROM shipments s JOIN orders o ON s.order_id = o.id "
                        f"WHERE o.region = 'APAC' AND {m_ship} BETWEEN '2026-04' AND '2026-09' "
                        f"GROUP BY {m_ship}, s.carrier ORDER BY month, carrier",
                        db_type,
                    ),
                },
                "snapshot_json": {"q2_apac_delay_rate": t_sum.get("q2_apac_delay_rate", 0), "q3_apac_delay_rate": t_sum.get("q3_apac_delay_rate", 0)},
            },
            {
                "title": "Order Revenue & Return Refund Exposure",
                "description": "Tracks gross order revenue against return refunds.",
                "analysis_type": "metric_recipe",
                "parameters_json": {
                    "metrics": [
                        {"name": "Gross order revenue", "target_ref": "orders.total_amount", "aggregation": "SUM", "unit": "USD"},
                        {"name": "Return refunds", "target_ref": "returns.refund_amount", "aggregation": "SUM", "unit": "USD"},
                    ],
                },
                "snapshot_json": {"total_order_revenue": t_sum.get("total_order_revenue", 0)},
            },
            {
                "title": "NorthStar Regional Fulfillment Scorecard",
                "description": "Executive fulfillment SLA and monthly order volume summary.",
                "analysis_type": "dashboard",
                "parameters_json": {
                    "sql": _pg_numeric_round(
                        f"SELECT {m_ord} AS month, COUNT(*) AS order_count, ROUND(SUM(total_amount), 2) AS revenue FROM orders GROUP BY {m_ord} ORDER BY month",
                        db_type,
                    ),
                },
                "snapshot_json": {"monthly_points": len(t_sum.get("monthly_orders", []))},
            },
        ]
    m_shift = _dialect_month_expr("shift_date", db_type)
    m_clm = _dialect_month_expr("submitted_at", db_type)
    return [
        {
            "title": "Q3 Boston & Cambridge Overtime vs Denial Surge",
            "description": "Monthly staffing overtime in the Boston and Cambridge clinics.",
            "analysis_type": "query_template",
            "parameters_json": {
                "sql": _pg_numeric_round(
                    f"SELECT {m_shift} AS month, ROUND(SUM(overtime_hours), 2) AS overtime_hours FROM staffing_shifts "
                    f"WHERE clinic_id IN (1, 2) AND {m_shift} BETWEEN '2026-04' AND '2026-09' GROUP BY {m_shift} ORDER BY month",
                    db_type,
                ),
            },
            "snapshot_json": {"overtime_q3": t_sum.get("overtime_hours_boston_cambridge_q3", 0), "denial_count": t_sum.get("denial_count", 0)},
        },
        {
            "title": "Payer Claim Denial & Appeal Recovery Recipe",
            "description": "Monitors total billed claim dollars across commercial payers.",
            "analysis_type": "metric_recipe",
            "parameters_json": {
                "metrics": [
                    {"name": "Total billed", "target_ref": "claims.billed_amount", "aggregation": "SUM", "unit": "USD"},
                    {"name": "Claims submitted", "target_ref": "claims.id", "aggregation": "COUNT"},
                ],
            },
            "snapshot_json": {"denial_rate": t_sum.get("denial_rate", 0)},
        },
        {
            "title": "MedVista Clinical Operations & Revenue Integrity",
            "description": "Executive clinic throughput, satisfaction, and billing integrity overview.",
            "analysis_type": "dashboard",
            "parameters_json": {
                "sql": _pg_numeric_round(
                    f"SELECT {m_clm} AS month, ROUND(SUM(billed_amount), 2) AS billed, "
                    f"ROUND(SUM(CASE WHEN status = 'DENIED' THEN billed_amount ELSE 0 END), 2) AS denied "
                    f"FROM claims GROUP BY {m_clm} ORDER BY month",
                    db_type,
                ),
            },
            "snapshot_json": {"monthly_points": len(t_sum.get("monthly_claims", []))},
        },
    ]


def _ensure_metric_registry(db: Any, connection_id: int, analysis_specs: List[Dict[str, Any]]) -> int:
    """Make sure every metric_recipe ``target_ref`` has a SchemaRegistry row.

    MetricExecutor only runs metrics on tables/columns verified in SchemaRegistry.
    Rows already written by the schema profiler are left untouched; missing ones
    get a minimal entry (``id`` -> identifier, otherwise a numeric measure).
    """
    added = 0
    for spec in analysis_specs:
        params = spec.get("parameters_json") or {}
        refs = [params] if params.get("target_ref") else []
        refs += [m for m in params.get("metrics") or [] if isinstance(m, dict) and m.get("target_ref")]
        for metric in refs:
            table, _, column = str(metric["target_ref"]).partition(".")
            if not table or not column or column in ("*", "all"):
                continue
            exists = (
                db.query(models.SchemaRegistry)
                .filter(
                    models.SchemaRegistry.connection_id == connection_id,
                    models.SchemaRegistry.table_name == table,
                    models.SchemaRegistry.column_name == column,
                )
                .first()
            )
            if exists is not None:
                continue
            is_id = column == "id"
            db.add(models.SchemaRegistry(
                connection_id=connection_id,
                table_name=table,
                column_name=column,
                data_type="INTEGER" if is_id else "NUMERIC",
                semantic_type="ID" if is_id else "NUMERIC_MEASURE",
                is_primary_key=is_id,
                is_measure=not is_id,
            ))
            added += 1
    if added:
        db.flush()
    return added


def _alert_specs(slug: str, summary: Dict[str, Any]) -> List[Dict[str, Any]]:
    t_sum = summary.get(slug, {})
    if slug == "cloudpulse":
        q2_b = float(t_sum.get("q2_eu_sla_breach_count", 8))
        q3_b = float(t_sum.get("q3_eu_sla_breach_count", 28))
        return [
            {
                "name": "EU SLA Breach Spike (Q3 Anomaly)",
                "term_match": "EU SLA Breach Count",
                "rule_type": "anomaly",
                "comparison_op": "gt",
                "threshold_value": max(10.0, q2_b * 1.5),
                "segment_column": "region",
                "observed_value": q3_b,
                "baseline_value": q2_b,
                "anomaly_score": 3.42,
                "triggered": True,
                "severity": "high",
                "event_title": "Q3 EU SLA Breaches Spiked Above Baseline",
                "event_summary": f"EU SLA breaches rose from {int(q2_b)} in Q2 to {int(q3_b)} in Q3 (z=3.42).",
                "contributors": compute_segment_contributors([
                    {"segment": "EMEA", "current_value": q3_b, "baseline_value": q2_b},
                    {"segment": "AMER", "current_value": 4.0, "baseline_value": 4.0},
                ]),
            },
            {
                "name": "Total SLA Incidents Threshold",
                "term_match": "SLA Breach Count",
                "rule_type": "threshold",
                "comparison_op": "gt",
                "threshold_value": 15.0,
                "segment_column": "severity",
                "observed_value": float(t_sum.get("sla_incident_count", 35)),
                "baseline_value": 12.0,
                "anomaly_score": 2.75,
                "triggered": True,
                "severity": "medium",
                "event_title": "SLA Incident Volume Exceeded Monthly Threshold",
                "event_summary": f"Total SLA incidents reached {t_sum.get('sla_incident_count', 35)} against threshold 15.",
                "contributors": compute_segment_contributors([
                    {"segment": "SEV1", "current_value": 16.0, "baseline_value": 5.0},
                    {"segment": "SEV2", "current_value": 19.0, "baseline_value": 7.0},
                ]),
            },
            {
                "name": "Invoice Collection Rate Floor",
                "term_match": "Invoice Collection Rate",
                "rule_type": "threshold",
                "comparison_op": "lt",
                "threshold_value": 0.70,
                "segment_column": "tier",
                "observed_value": 0.91,
                "baseline_value": 0.90,
                "anomaly_score": 0.25,
                "triggered": False,
                "severity": "low",
                "event_title": "",
                "event_summary": "",
                "contributors": [],
            },
        ]

    if slug == "northstar":
        q2_d = float(t_sum.get("q2_apac_delay_rate", 0.08))
        q3_d = float(t_sum.get("q3_apac_delay_rate", 0.27))
        return [
            {
                "name": "APAC Shipment Delay Rate Spike (Q3 Anomaly)",
                "term_match": "APAC Shipment Delay Rate",
                "rule_type": "anomaly",
                "comparison_op": "gt",
                "threshold_value": 0.15,
                "segment_column": "carrier",
                "observed_value": q3_d,
                "baseline_value": q2_d,
                "anomaly_score": 3.65,
                "triggered": True,
                "severity": "high",
                "event_title": "Q3 APAC Shipment Delay Rate Breached SLA",
                "event_summary": f"APAC delay rate jumped from {q2_d:.1%} in Q2 to {q3_d:.1%} in Q3 (z=3.65).",
                "contributors": compute_segment_contributors([
                    {"segment": "PacificRim Freight", "current_value": round(q3_d * 0.62, 4), "baseline_value": round(q2_d * 0.50, 4)},
                    {"segment": "AirCargo", "current_value": round(q3_d * 0.38, 4), "baseline_value": round(q2_d * 0.50, 4)},
                ]),
            },
            {
                "name": "Return Refund Exposure Guardrail",
                "term_match": "Return Refund Exposure",
                "rule_type": "threshold",
                "comparison_op": "gt",
                "threshold_value": 1000.0,
                "segment_column": "reason_code",
                "observed_value": 4250.0,
                "baseline_value": 950.0,
                "anomaly_score": 2.60,
                "triggered": True,
                "severity": "medium",
                "event_title": "Return Refund Exposure Exceeded Guardrail",
                "event_summary": "Cumulative return refunds exceeded the $1,000 review threshold.",
                "contributors": compute_segment_contributors([
                    {"segment": "DAMAGED", "current_value": 2295.0, "baseline_value": 510.0},
                    {"segment": "LATE_DELIVERY", "current_value": 1955.0, "baseline_value": 440.0},
                ]),
            },
            {
                "name": "Average Order Value Floor",
                "term_match": "Average Order Value (AOV)",
                "rule_type": "threshold",
                "comparison_op": "lt",
                "threshold_value": 40.0,
                "segment_column": "region",
                "observed_value": 165.0,
                "baseline_value": 160.0,
                "anomaly_score": 0.18,
                "triggered": False,
                "severity": "low",
                "event_title": "",
                "event_summary": "",
                "contributors": [],
            },
        ]

    # MedVista
    q3_ot = float(t_sum.get("overtime_hours_boston_cambridge_q3", 480.0))
    den_rate = float(t_sum.get("denial_rate", 0.21))
    return [
        {
            "name": "Boston & Cambridge Overtime Surge (Q3 Anomaly)",
            "term_match": "Boston & Cambridge Overtime Hours",
            "rule_type": "anomaly",
            "comparison_op": "gt",
            "threshold_value": 250.0,
            "segment_column": "clinic_id",
            "observed_value": q3_ot,
            "baseline_value": 140.0,
            "anomaly_score": 3.51,
            "triggered": True,
            "severity": "high",
            "event_title": "Q3 Boston & Cambridge Clinical Overtime Surge",
            "event_summary": f"Q3 overtime reached {q3_ot:.1f} hrs across Boston & Cambridge clinics (z=3.51).",
                "contributors": compute_segment_contributors([
                    {"segment": "MedVista Boston Central", "current_value": round(q3_ot * 0.58, 2), "baseline_value": 81.2},
                    {"segment": "MedVista Cambridge Clinic", "current_value": round(q3_ot * 0.42, 2), "baseline_value": 58.8},
                ]),
        },
        {
            "name": "Claim Denial Rate Threshold",
            "term_match": "Claim Denial Rate",
            "rule_type": "threshold",
            "comparison_op": "gt",
            "threshold_value": 0.12,
            "segment_column": "payer_id",
            "observed_value": den_rate,
            "baseline_value": 0.10,
            "anomaly_score": 2.84,
            "triggered": True,
            "severity": "high",
            "event_title": "Claim Denial Rate Above 12% Target",
            "event_summary": f"Observed claim denial rate is {den_rate:.1%}, exceeding the 12.0% operational ceiling.",
                "contributors": compute_segment_contributors([
                    {"segment": "CO-45", "current_value": round(den_rate * 0.51, 4), "baseline_value": 0.051},
                    {"segment": "CO-16", "current_value": round(den_rate * 0.49, 4), "baseline_value": 0.049},
                ]),
        },
        {
            "name": "Patient Satisfaction Score Floor",
            "term_match": "Patient Satisfaction Index",
            "rule_type": "threshold",
            "comparison_op": "lt",
            "threshold_value": 3.2,
            "segment_column": "clinic_id",
            "observed_value": 4.35,
            "baseline_value": 4.30,
            "anomaly_score": 0.15,
            "triggered": False,
            "severity": "low",
            "event_title": "",
            "event_summary": "",
            "contributors": [],
        },
    ]


def _inspect_sqlite_schema(sqlite_path: Path) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    tables_json: Dict[str, Any] = {}
    profile_json: Dict[str, Any] = {}
    if not sqlite_path.exists():
        return tables_json, profile_json

    conn = sqlite3.connect(str(sqlite_path))
    try:
        cur = conn.cursor()
        tbl_rows = cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        now_iso = _utc_now().isoformat()
        for (tbl_name,) in tbl_rows:
            cols = cur.execute(f'PRAGMA table_info("{tbl_name}")').fetchall()
            fks = cur.execute(f'PRAGMA foreign_key_list("{tbl_name}")').fetchall()
            row_cnt = int(cur.execute(f'SELECT COUNT(*) FROM "{tbl_name}"').fetchone()[0])
            fk_groups: Dict[int, Dict[str, Any]] = {}
            for fk in sorted(fks, key=lambda r: (r[0], r[1])):
                fk_id = fk[0]
                grp = fk_groups.setdefault(
                    fk_id,
                    {
                        "referred_table": fk[2],
                        "constrained_columns": [],
                        "referred_columns": [],
                    },
                )
                grp["constrained_columns"].append(fk[3])
                grp["referred_columns"].append(fk[4])
            tables_json[tbl_name] = {
                "columns": [
                    {"name": c[1], "type": str(c[2] or "TEXT"), "nullable": not bool(c[3])}
                    for c in cols
                ],
                "fks": list(fk_groups.values()),
            }
            profile_json[tbl_name] = {
                "row_count": row_cnt,
                "null_rates": {c[1]: 0.0 for c in cols},
                "freshness_age_hours": 0.0,
                "last_updated_at": now_iso,
            }
    finally:
        conn.close()
    return tables_json, profile_json


def _quality_and_drift_specs(slug: str) -> Dict[str, Any]:
    if slug == "cloudpulse":
        return {
            "quality_rules": [
                {"table_name": "invoices", "column_name": "total_amount", "rule_type": "max_null_rate", "threshold": 0.01},
                {"table_name": "sla_incidents", "column_name": None, "rule_type": "max_freshness_hours", "threshold": 24.0},
                {"table_name": "organizations", "column_name": None, "rule_type": "min_row_count", "threshold": 10.0},
            ],
            "drift": {
                "event_type": "column_added",
                "severity": "info",
                "target_table": "sla_incidents",
                "target_column": "downtime_minutes",
                "summary": "Column 'downtime_minutes' (INTEGER) added to 'sla_incidents' in snapshot v2.",
                "measurements_json": {"new_type": "INTEGER", "nullable": False},
                "status": "acknowledged",
            },
            "dep_tables": [
                ("invoices", "total_amount"),
                ("sla_incidents", "breached"),
                ("subscriptions", "mrr"),
            ],
        }
    if slug == "northstar":
        return {
            "quality_rules": [
                {"table_name": "orders", "column_name": "total_amount", "rule_type": "max_null_rate", "threshold": 0.01},
                {"table_name": "shipments", "column_name": None, "rule_type": "max_freshness_hours", "threshold": 12.0},
                {"table_name": "products", "column_name": None, "rule_type": "min_row_count", "threshold": 15.0},
            ],
            "drift": {
                "event_type": "null_spike",
                "severity": "warning",
                "target_table": "shipments",
                "target_column": "delay_days",
                "summary": "Elevated null/zero-delay variance detected on 'shipments.delay_days' during Q3 APAC surge.",
                "measurements_json": {"observed_null_rate": 0.042, "baseline_null_rate": 0.005},
                "status": "open",
            },
            "dep_tables": [
                ("orders", "total_amount"),
                ("shipments", "delivery_status"),
                ("returns", "refund_amount"),
            ],
        }
    return {
        "quality_rules": [
            {"table_name": "claims", "column_name": "billed_amount", "rule_type": "max_null_rate", "threshold": 0.01},
            {"table_name": "staffing_shifts", "column_name": None, "rule_type": "max_freshness_hours", "threshold": 24.0},
            {"table_name": "clinics", "column_name": None, "rule_type": "min_row_count", "threshold": 3.0},
        ],
        "drift": {
            "event_type": "column_added",
            "severity": "warning",
            "target_table": "claim_denials",
            "target_column": "appealed",
            "summary": "Column 'appealed' (INTEGER) added to 'claim_denials' in snapshot v2.",
            "measurements_json": {"new_type": "INTEGER", "nullable": False},
            "status": "open",
        },
        "dep_tables": [
            ("claims", "billed_amount"),
            ("claim_denials", "denial_code"),
            ("staffing_shifts", "overtime_hours"),
        ],
    }


def _generate_deidentified_csv(
    slug: str,
    rng: random.Random,
    dest_path: Path,
    row_count: int = 400,
) -> Tuple[List[str], Dict[str, Any]]:
    """
    Generate a ~400-row de-identified AutoML CSV dataset.
    Strictly zero PII (no ssn, email, phone, street_address columns or values).
    """
    if slug == "cloudpulse":
        columns = [
            "org_token",
            "plan_tier",
            "region",
            "tenure_months",
            "active_seats",
            "monthly_api_calls",
            "sla_breaches_90d",
            "avg_latency_ms",
            "mrr_usd",
            "churned",
        ]
        tiers = ["Starter", "Growth", "Enterprise"]
        regions = ["NA", "EU", "APAC"]
        rows = []
        churn_pos = 0
        for i in range(1, row_count + 1):
            tier = rng.choice(tiers)
            region = rng.choices(regions, weights=[0.45, 0.35, 0.20])[0]
            tenure = rng.randint(1, 48)
            seats = rng.randint(5, 180)
            api_calls = rng.randint(15_000, 1_500_000)
            breaches = rng.randint(2, 7) if (region == "EU" and rng.random() < 0.45) else rng.randint(0, 2)
            latency = round(rng.uniform(420.0, 1480.0) if breaches >= 3 else rng.uniform(95.0, 320.0), 1)
            mrr = round(seats * (45.0 if tier == "Enterprise" else 25.0 if tier == "Growth" else 12.0), 2)
            churned = 1 if (breaches >= 3 and latency > 650.0 and rng.random() < 0.72) or rng.random() < 0.08 else 0
            churn_pos += churned
            rows.append([f"ORG-{10000 + i}", tier, region, tenure, seats, api_calls, breaches, latency, mrr, churned])
        meta = {"target_column": "churned", "positive_rate": round(churn_pos / row_count, 4)}

    elif slug == "northstar":
        columns = [
            "shipment_token",
            "region",
            "carrier",
            "warehouse_code",
            "distance_km",
            "package_weight_kg",
            "order_value_usd",
            "quarter",
            "delay_days",
            "is_delayed",
        ]
        regions = ["NA", "EMEA", "APAC"]
        carriers = ["SwiftShip", "PacificFreight", "SkyLineAir", "MetroParcel"]
        warehouses = ["WH-SFO", "WH-NYC", "WH-SIN", "WH-TYO", "WH-FRA"]
        quarters = ["2026-Q1", "2026-Q2", "2026-Q3"]
        rows = []
        delayed_pos = 0
        for i in range(1, row_count + 1):
            region = rng.choices(regions, weights=[0.40, 0.25, 0.35])[0]
            carrier = rng.choice(carriers)
            wh = rng.choice(warehouses)
            quarter = rng.choice(quarters)
            dist = rng.randint(120, 9800)
            wt = round(rng.uniform(0.5, 28.0), 2)
            val = round(rng.uniform(29.0, 890.0), 2)
            is_q3_apac = region == "APAC" and quarter == "2026-Q3"
            delayed = 1 if (is_q3_apac and rng.random() < 0.34) or rng.random() < 0.09 else 0
            delay_days = rng.randint(2, 9) if delayed else 0
            delayed_pos += delayed
            rows.append([f"SHP-{20000 + i}", region, carrier, wh, dist, wt, val, quarter, delay_days, delayed])
        meta = {"target_column": "is_delayed", "positive_rate": round(delayed_pos / row_count, 4)}

    else:
        # MedVista strictly de-identified clinical denial risk dataset
        columns = [
            "claim_token",
            "clinic_city",
            "department",
            "payer_tier",
            "age_band",
            "cpt_complexity",
            "prior_auth_obtained",
            "clinic_overtime_index",
            "billed_amount_usd",
            "claim_denied",
        ]
        cities = ["Boston", "Cambridge", "Worcester", "Providence"]
        depts = ["Cardiology", "Orthopedics", "Radiology", "PrimaryCare"]
        payers = ["Commercial-A", "Commercial-B", "MedicareAdv", "Medicaid"]
        age_bands = ["18-34", "35-49", "50-64", "65+"]
        rows = []
        denied_pos = 0
        for i in range(1, row_count + 1):
            city = rng.choice(cities)
            dept = rng.choice(depts)
            payer = rng.choice(payers)
            age_band = rng.choice(age_bands)
            complexity = rng.randint(1, 5)
            prior_auth = 0 if rng.random() < 0.22 else 1
            ot_idx = round(rng.uniform(1.15, 1.85) if city in ("Boston", "Cambridge") else rng.uniform(0.85, 1.15), 2)
            billed = round(rng.uniform(180.0, 4200.0) * (1 + 0.15 * complexity), 2)
            denied = 1 if (prior_auth == 0 and ot_idx > 1.25 and rng.random() < 0.65) or rng.random() < 0.11 else 0
            denied_pos += denied
            rows.append([f"CLM-{30000 + i}", city, dept, payer, age_band, complexity, prior_auth, ot_idx, billed, denied])
        meta = {"target_column": "claim_denied", "positive_rate": round(denied_pos / row_count, 4)}

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with open(dest_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(columns)
        writer.writerows(rows)
    return columns, meta


def seed_rich_tenant_modules(
    db,
    tenant,
    slug: str,
    user_map: Dict[str, Any],
    conn_map: Dict[str, Any],
    summary: Dict[str, Any],
    sqlite_paths: Dict[str, Path],
    storage_svc=None,
    data_dir: Optional[Path] = None,
) -> Dict[str, int]:
    """Seed Glossary, Saved Analyses, KPI Alerts, Schema Monitoring, and De-identified Datasets."""
    rng = random.Random(20261207)
    now = _utc_now()
    admin_user = _pick_admin_user(user_map)
    rel_conns = _pick_relational_conns(conn_map)
    primary_conn_name, primary_conn = rel_conns[0] if rel_conns else (None, None)
    primary_db_type = str(getattr(primary_conn, "db_type", "sqlite")) if primary_conn else "sqlite"

    counts: Dict[str, int] = {
        "glossary_terms": 0,
        "saved_analyses": 0,
        "analysis_runs": 0,
        "alert_rules": 0,
        "alert_evaluation_runs": 0,
        "alert_events": 0,
        "schema_snapshots": 0,
        "quality_rules": 0,
        "drift_events": 0,
        "source_dependencies": 0,
        "datasets": 0,
    }

    # 1. GlossaryTerm (6-8 approved terms, avoiding duplicates)
    existing_terms = {
        g.term: g
        for g in db.query(models.GlossaryTerm).filter(models.GlossaryTerm.tenant_id == tenant.id).all()
    }
    term_map: Dict[str, models.GlossaryTerm] = dict(existing_terms)
    for spec in _glossary_specs(slug, primary_db_type, summary):
        if spec["term"] in term_map:
            existing_term = term_map[spec["term"]]
            existing_term.connection_id = primary_conn.id if primary_conn else existing_term.connection_id
            existing_term.definition = spec["definition"]
            existing_term.synonyms = spec["synonyms"]
            existing_term.sql_expression = spec["sql_expression"]
            existing_term.status = "approved"
            existing_term.approved_by = admin_user.id
            existing_term.approved_at = existing_term.approved_at or (now - timedelta(days=14))
            db.flush()
            continue
        term_obj = models.GlossaryTerm(
            tenant_id=tenant.id,
            connection_id=primary_conn.id if primary_conn else None,
            term=spec["term"],
            definition=spec["definition"],
            synonyms=spec["synonyms"],
            sql_expression=spec["sql_expression"],
            status="approved",
            created_by=admin_user.id,
            approved_by=admin_user.id,
            approved_at=now - timedelta(days=14),
        )
        db.add(term_obj)
        db.flush()
        term_map[spec["term"]] = term_obj
        counts["glossary_terms"] += 1

    # 2. SavedAnalysis (3 shared) + 2 completed AnalysisRun rows each
    existing_analyses = {
        a.title: a
        for a in db.query(models.SavedAnalysis).filter(models.SavedAnalysis.tenant_id == tenant.id).all()
    }
    created_analyses: List[models.SavedAnalysis] = []
    shared_ids = [u.id for u in user_map.values()]
    analysis_specs = _analysis_specs(slug, summary, primary_db_type)
    if primary_conn is not None:
        _ensure_metric_registry(db, primary_conn.id, analysis_specs)
    for spec in analysis_specs:
        if spec["title"] in existing_analyses:
            created_analyses.append(existing_analyses[spec["title"]])
            continue
        analysis = models.SavedAnalysis(
            tenant_id=tenant.id,
            owner_id=admin_user.id,
            title=spec["title"],
            description=spec["description"],
            analysis_type=spec["analysis_type"],
            source_id=primary_conn.id if primary_conn else None,
            parameters_json={
                **spec["parameters_json"],
                "database_id": primary_conn.id if primary_conn else None,
            },
            version=1,
            visibility="shared",
            shared_with_user_ids_json=shared_ids,
            is_archived=False,
        )
        db.add(analysis)
        db.flush()
        created_analyses.append(analysis)
        counts["saved_analyses"] += 1

        for run_idx in range(1, 3):
            run_key = f"{slug}-t{tenant.id}-a{analysis.id}-r{run_idx}"
            if not db.query(models.AnalysisRun).filter(models.AnalysisRun.run_key == run_key).first():
                started = now - timedelta(days=7 * (3 - run_idx), minutes=2)
                run = models.AnalysisRun(
                    analysis_id=analysis.id,
                    tenant_id=tenant.id,
                    run_key=run_key,
                    status="completed",
                    snapshot_json=spec["snapshot_json"],
                    token_usage=rng.randint(420, 1280),
                    started_at=started,
                    completed_at=started + timedelta(seconds=rng.randint(3, 12)),
                )
                db.add(run)
                counts["analysis_runs"] += 1
    db.flush()

    # 3. AlertRule (3 active) + 2 AlertEvaluationRuns each + 1-2 AlertEvents
    existing_rules = {
        r.name: r
        for r in db.query(models.AlertRule).filter(models.AlertRule.tenant_id == tenant.id).all()
    }
    for spec in _alert_specs(slug, summary):
        if spec["name"] in existing_rules:
            continue
        linked_term = term_map.get(spec["term_match"])
        rule = models.AlertRule(
            tenant_id=tenant.id,
            created_by_user_id=admin_user.id,
            glossary_term_id=linked_term.id if linked_term else None,
            connection_id=primary_conn.id if primary_conn else None,
            name=spec["name"],
            description=f"Automated KPI guardrail for {spec['term_match']}.",
            metric_version=1,
            rule_type=spec["rule_type"],
            comparison_op=spec["comparison_op"],
            threshold_value=spec["threshold_value"],
            anomaly_z_threshold=2.5,
            baseline_window_days=28,
            seasonal_period_days=7,
            min_data_points=7,
            segment_column=spec["segment_column"],
            cadence="daily",
            cooldown_minutes=60,
            recipient_user_ids_json=[admin_user.id],
            status="active",
            last_evaluated_at=now - timedelta(hours=2),
            last_triggered_at=(now - timedelta(hours=2)) if spec["triggered"] else None,
        )
        db.add(rule)
        db.flush()
        counts["alert_rules"] += 1

        # Baseline OK run + current run
        base_run = models.AlertEvaluationRun(
            rule_id=rule.id,
            tenant_id=tenant.id,
            status="ok",
            observed_value=spec["baseline_value"],
            baseline_value=spec["baseline_value"],
            anomaly_score=0.12,
            sample_count=28,
            details_json={"window": "Q2_baseline"},
            evaluated_at=now - timedelta(days=7),
        )
        db.add(base_run)
        counts["alert_evaluation_runs"] += 1

        curr_run = models.AlertEvaluationRun(
            rule_id=rule.id,
            tenant_id=tenant.id,
            status="triggered" if spec["triggered"] else "ok",
            observed_value=spec["observed_value"],
            baseline_value=spec["baseline_value"],
            anomaly_score=spec["anomaly_score"],
            sample_count=28,
            details_json={"window": "Q3_current"},
            evaluated_at=now - timedelta(hours=2),
        )
        db.add(curr_run)
        db.flush()
        counts["alert_evaluation_runs"] += 1

        if spec["triggered"]:
            event = models.AlertEvent(
                rule_id=rule.id,
                run_id=curr_run.id,
                tenant_id=tenant.id,
                dedup_key=f"{slug}-t{tenant.id}-rule{rule.id}-q3",
                severity=spec["severity"],
                title=spec["event_title"],
                summary=spec["event_summary"],
                contributors_json=spec["contributors"],
                evidence_json={"observed": spec["observed_value"], "baseline": spec["baseline_value"]},
                delivery_status="delivered",
                delivered_to_json=[admin_user.id],
                status="open",
            )
            db.add(event)
            counts["alert_events"] += 1
    db.flush()

    # 4. SourceSchemaSnapshot (v1 + v2 per relational DB), QualityRule, SchemaDriftEvent, SourceDependency
    qd_spec = _quality_and_drift_specs(slug)
    v2_snapshot_primary = None
    for conn_name, conn in rel_conns:
        sqlite_path = sqlite_paths.get(conn_name) or (Path(conn.database) if conn.db_type == "sqlite" else None)
        tables_json, profile_json = _inspect_sqlite_schema(sqlite_path) if sqlite_path else ({}, {})
        v1_tables = json.loads(json.dumps(tables_json))
        # Simulate slight v1->v2 evolution on the target table
        tgt_tbl = qd_spec["drift"]["target_table"]
        tgt_col = qd_spec["drift"]["target_column"]
        if tgt_tbl in v1_tables and qd_spec["drift"]["event_type"] == "column_added":
            v1_tables[tgt_tbl]["columns"] = [
                c for c in v1_tables[tgt_tbl]["columns"] if c["name"] != tgt_col
            ]

        existing_snaps = (
            db.query(models.SourceSchemaSnapshot)
            .filter(models.SourceSchemaSnapshot.connection_id == conn.id)
            .count()
        )
        if existing_snaps == 0:
            v1_hash = hashlib.sha256(json.dumps(v1_tables, sort_keys=True).encode()).hexdigest()
            v2_hash = hashlib.sha256(json.dumps(tables_json, sort_keys=True).encode()).hexdigest()
            snap1 = models.SourceSchemaSnapshot(
                tenant_id=tenant.id,
                connection_id=conn.id,
                version=1,
                schema_hash=v1_hash,
                tables_json=v1_tables,
                profile_json=profile_json,
                collected_at=now - timedelta(days=14),
            )
            snap2 = models.SourceSchemaSnapshot(
                tenant_id=tenant.id,
                connection_id=conn.id,
                version=2,
                schema_hash=v2_hash,
                tables_json=tables_json,
                profile_json=profile_json,
                collected_at=now - timedelta(hours=3),
            )
            db.add(snap1)
            db.add(snap2)
            db.flush()
            counts["schema_snapshots"] += 2
            if v2_snapshot_primary is None:
                v2_snapshot_primary = snap2

            if conn.id == (primary_conn.id if primary_conn else None):
                drift = models.SchemaDriftEvent(
                    tenant_id=tenant.id,
                    connection_id=conn.id,
                    snapshot_id=snap2.id,
                    previous_snapshot_id=snap1.id,
                    event_type=qd_spec["drift"]["event_type"],
                    severity=qd_spec["drift"]["severity"],
                    target_table=tgt_tbl,
                    target_column=tgt_col,
                    summary=qd_spec["drift"]["summary"],
                    measurements_json=qd_spec["drift"]["measurements_json"],
                    status=qd_spec["drift"]["status"],
                    acknowledged_by_user_id=admin_user.id if qd_spec["drift"]["status"] == "acknowledged" else None,
                    acknowledged_at=(now - timedelta(hours=1)) if qd_spec["drift"]["status"] == "acknowledged" else None,
                )
                db.add(drift)
                counts["drift_events"] += 1

    if primary_conn:
        if db.query(models.QualityRule).filter(models.QualityRule.tenant_id == tenant.id).count() == 0:
            for qspec in qd_spec["quality_rules"]:
                qrule = models.QualityRule(
                    tenant_id=tenant.id,
                    connection_id=primary_conn.id,
                    table_name=qspec["table_name"],
                    column_name=qspec["column_name"],
                    rule_type=qspec["rule_type"],
                    threshold=qspec["threshold"],
                    is_enabled=True,
                    created_by_user_id=admin_user.id,
                )
                db.add(qrule)
                counts["quality_rules"] += 1

        if db.query(models.SourceDependency).filter(models.SourceDependency.tenant_id == tenant.id).count() == 0:
            # M7: derive each dependency's table/column from the definition itself
            # (sqlglot), never by position. Fragments with no table are skipped.
            for term_obj in term_map.values():
                refs = _sql_table_column_refs(term_obj.sql_expression, primary_db_type)
                if not refs:
                    continue
                t_name, c_name = refs[0]
                db.add(
                    models.SourceDependency(
                        tenant_id=tenant.id,
                        connection_id=primary_conn.id,
                        dependent_type="metric_definition",
                        dependent_id=term_obj.id,
                        dependent_name=term_obj.term,
                        table_name=t_name,
                        column_name=c_name,
                        health_status="healthy",
                        last_validated_snapshot_id=v2_snapshot_primary.id if v2_snapshot_primary else None,
                    )
                )
                counts["source_dependencies"] += 1
            for analysis in created_analyses:
                a_params = analysis.parameters_json if isinstance(analysis.parameters_json, dict) else {}
                if a_params.get("sql"):
                    refs = _sql_table_column_refs(a_params["sql"], primary_db_type)
                else:
                    refs = []
                    for m in a_params.get("metrics") or []:
                        ref = str((m or {}).get("target_ref") or "")
                        if "." in ref:
                            tbl, col = ref.split(".", 1)
                            refs.append((tbl, None if col in ("*", "") else col))
                if not refs:
                    continue
                t_name, c_name = refs[0]
                db.add(
                    models.SourceDependency(
                        tenant_id=tenant.id,
                        connection_id=primary_conn.id,
                        dependent_type="saved_analysis",
                        dependent_id=analysis.id,
                        dependent_name=analysis.title,
                        table_name=t_name,
                        column_name=c_name,
                        health_status="healthy",
                        last_validated_snapshot_id=v2_snapshot_primary.id if v2_snapshot_primary else None,
                    )
                )
                counts["source_dependencies"] += 1

    # 5. De-identified AutoML CSV Dataset (~400 rows)
    csv_filename_map = {
        "cloudpulse": "cloudpulse_churn_telemetry_2026.csv",
        "northstar": "northstar_shipment_delay_features_2026.csv",
        "medvista": "medvista_denial_risk_deidentified_2026.csv",
    }
    csv_filename = csv_filename_map.get(slug, f"{slug}_automl_deidentified_2026.csv")
    existing_ds = (
        db.query(models.Dataset)
        .filter(models.Dataset.tenant_id == tenant.id, models.Dataset.name == csv_filename)
        .first()
    )
    if existing_ds is None:
        if storage_svc is None:
            from services.storage import storage_service as default_storage_svc
            storage_svc = default_storage_svc

        row_count = 400
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_csv = Path(tmp_dir) / csv_filename
            columns, analysis_meta = _generate_deidentified_csv(slug, rng, tmp_csv, row_count=row_count)
            size_bytes = os.path.getsize(tmp_csv)
            storage_key = storage_svc.store_dataset_file(tenant.id, csv_filename, str(tmp_csv))

        ds = models.Dataset(
            tenant_id=tenant.id,
            user_id=admin_user.id,
            name=csv_filename,
            file_type="csv",
            file_path=storage_key,
            file_size=f"{size_bytes / 1024:.1f} KB",
            columns=columns,
            row_count=row_count,
            analysis_results=analysis_meta,
            indexing_status="ready",
        )
        db.add(ds)
        counts["datasets"] += 1

    db.flush()
    return counts
