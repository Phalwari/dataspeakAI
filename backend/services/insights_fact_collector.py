"""Bounded Multi-Source FactPacket Collector for the AI Insights Decision Hub.

Collects verified facts from:
1. Connected SQL & MongoDB databases via ``db_pipeline_service.run_db_pipeline`` (Insights V2)
2. 14-day ``Conversation`` / ``Message`` / ``MessageFeedback`` activity
3. Open ``KnowledgeGap`` clusters (with PII scrubbing)
4. Open ``AlertEvent`` and ``SchemaDriftEvent`` (including data-quality events)
5. Anomalous ``QueryLog`` performance (>= 5% failure rate or >= 2000ms avg latency)
6. Cross-source pairings linking database metrics with open knowledge gaps / feedback
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

import models
from services.db_pipeline_service import db_pipeline_service
from services.insights_engine import (
    DOCUMENT_DB_TYPES,
    _count_connection_tables,
    scrub_internal_ids,
)
from services.knowledge_gap_service import scrub_question
from services.sql_engine import validate_read_only_sql

logger = logging.getLogger("dataspeak.insights_fact_collector")

_WINDOW_DAYS = 14
_MAX_CHART_POINTS = 12
_MAX_DB_CONNECTIONS = 6
_PER_CONN_BUDGET_SECONDS = 1.2
_SAFE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_STOP_WORDS = frozenset({
    "the", "and", "for", "are", "with", "from", "this", "that", "what", "how",
    "why", "when", "where", "which", "who", "last", "days", "about", "into",
    "have", "has", "was", "were", "can", "could", "would", "should", "our",
    "your", "their", "there", "here", "does", "did", "not", "all", "any",
})
_FORBIDDEN_SQL_RE = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|replace|grant|revoke|exec|execute|pragma)\b",
    re.IGNORECASE,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _notify(
    progress_cb: Optional[Callable[[str, str], None]],
    stage: str,
    detail: str,
) -> None:
    if progress_cb is None:
        return
    try:
        progress_cb(stage, detail)
    except Exception:
        logger.debug("progress_cb failed for stage=%s", stage, exc_info=True)


def _is_valid_select_sql(sql: Any, dialect: Optional[str] = None) -> bool:
    """Return True only when ``sql`` is a single read-only SELECT statement."""
    if not isinstance(sql, str):
        return False
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned or ";" in cleaned:
        return False
    if not cleaned.lower().startswith("select "):
        return False
    if _FORBIDDEN_SQL_RE.search(cleaned) is not None:
        return False
    try:
        validate_read_only_sql(cleaned, dialect=dialect)
    except Exception:
        return False
    return True


def _synthesize_metric_sql(
    conn: models.DatabaseConnection,
    metric: Dict[str, Any],
) -> Optional[str]:
    """Synthesize a validated read-only SELECT query from a V2 metric's table/measure."""
    db_type = str(conn.db_type or "").lower()
    if db_type in DOCUMENT_DB_TYPES:
        return None
    table = metric.get("table")
    if not isinstance(table, str) or not _SAFE_IDENT_RE.match(table):
        return None
    measure = metric.get("measure")
    kind = str(metric.get("kind") or "").lower()
    if isinstance(measure, str) and _SAFE_IDENT_RE.match(measure):
        if kind in {"average", "avg"}:
            sql = f"SELECT ROUND(AVG({measure}), 2) AS metric_value FROM {table}"
        else:
            sql = f"SELECT SUM({measure}) AS metric_value FROM {table}"
    else:
        sql = f"SELECT COUNT(*) AS metric_value FROM {table}"
    return sql if _is_valid_select_sql(sql, dialect=conn.db_type) else None


def _unit_from_format(fmt: Optional[str]) -> Optional[str]:
    if fmt == "currency":
        return "$"
    if fmt == "percent":
        return "%"
    return None


def _compute_delta_pct(data: List[Dict[str, Any]], y_key: str) -> Optional[float]:
    numeric_vals: List[float] = []
    for point in data:
        val = point.get(y_key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            numeric_vals.append(float(val))
    if len(numeric_vals) < 2:
        return None
    prev, curr = numeric_vals[-2], numeric_vals[-1]
    if prev == 0:
        return None
    return round(((curr - prev) / abs(prev)) * 100.0, 1)


def _normalize_chart_payload(
    chart: Optional[Dict[str, Any]],
    *,
    fallback_title: str,
    fallback_value: Optional[float] = None,
    fallback_unit: Optional[str] = None,
) -> Dict[str, Any]:
    if isinstance(chart, dict) and chart.get("data"):
        raw_kind = str(chart.get("kind") or chart.get("type") or "bar").lower()
        kind = "trend" if raw_kind in {"trend", "line"} else "bar"
        x_key = str(chart.get("x_key") or chart.get("xKey") or "name")
        y_key = str(chart.get("y_key") or chart.get("yKey") or "value")
        raw_data = list(chart.get("data") or [])
        points = raw_data[-_MAX_CHART_POINTS:] if kind == "trend" else raw_data[:_MAX_CHART_POINTS]
        unit = chart.get("unit") or _unit_from_format(chart.get("format")) or fallback_unit
        delta_pct = chart.get("delta_pct")
        if delta_pct is None and kind == "trend":
            delta_pct = _compute_delta_pct(points, y_key)
        return {
            "kind": kind,
            "title": scrub_internal_ids(chart.get("title") or fallback_title),
            "unit": unit,
            "x_key": x_key,
            "y_key": y_key,
            "data": points,
            "delta_pct": delta_pct,
        }

    val = fallback_value if isinstance(fallback_value, (int, float)) else 0
    return {
        "kind": "kpi_delta",
        "title": scrub_internal_ids(fallback_title),
        "unit": fallback_unit,
        "x_key": "label",
        "y_key": "value",
        "data": [{"label": scrub_internal_ids(fallback_title), "value": val}],
        "delta_pct": None,
    }


def _infer_db_category(semantic: Optional[str], label: str) -> str:
    sem = str(semantic or "").lower()
    lbl = label.lower()
    if sem in {"revenue", "net_revenue", "money", "aov"} or any(
        tok in lbl for tok in ("revenue", "sales", "mrr", "arr", "order value")
    ):
        return "Revenue"
    if sem in {"latency", "error", "performance"} or any(
        tok in lbl for tok in ("latency", "error", "failure")
    ):
        return "Performance"
    if sem in {"customer", "churn", "retention"} or any(
        tok in lbl for tok in ("customer", "churn", "support", "ticket")
    ):
        return "Customer Success"
    return "Operational"


def _infer_db_severity(category: str, delta_pct: Optional[float], raw_value: Any) -> str:
    if delta_pct is not None:
        if delta_pct <= -15.0:
            return "warning"
        if delta_pct >= 10.0:
            return "opportunity"
    if raw_value == 0 and category == "Revenue":
        return "warning"
    return "opportunity" if category == "Revenue" else "alert"


def _build_db_actions(
    conn: models.DatabaseConnection,
    metric: Dict[str, Any],
    *,
    sql_text: Optional[str],
    raw_value: Any,
    category: str,
) -> List[Dict[str, Any]]:
    db_type = str(conn.db_type or "").lower()
    is_doc_db = db_type in DOCUMENT_DB_TYPES
    label = scrub_internal_ids(metric.get("label") or metric.get("title") or "Metric")
    actions: List[Dict[str, Any]] = []

    if not is_doc_db and _is_valid_select_sql(sql_text, dialect=conn.db_type):
        numeric_val = float(raw_value) if isinstance(raw_value, (int, float)) else 100.0
        threshold = round(numeric_val * 0.85, 2) if category == "Revenue" else round(numeric_val * 1.15, 2)
        comparison_op = "lt" if category == "Revenue" else "gt"
        actions.append(
            {
                "action_kind": "create_alert",
                "action_step": f"Create KPI alert for {label} on {conn.name}",
                "priority": "high",
                "action_type": "navigate_analytics",
                "action_url": "/dashboard/alerts",
                "action_payload_json": {
                    "action_kind": "create_alert",
                    "connection_id": conn.id,
                    "title": f"{conn.name}: {label} Alert",
                    "glossary_sql": sql_text.strip(),
                    "threshold_value": threshold,
                    "comparison_op": comparison_op,
                    "cadence": "daily",
                },
            }
        )

    metric_recipe = metric.get("metric_recipe")
    recipe_target_ref = None
    if isinstance(metric_recipe, dict):
        recipe_target_ref = metric_recipe.get("target_ref")
        if not recipe_target_ref and metric_recipe.get("table") and metric_recipe.get("measure"):
            recipe_target_ref = f"{metric_recipe['table']}.{metric_recipe['measure']}"
    has_valid_recipe = isinstance(metric_recipe, dict) and bool(recipe_target_ref)
    has_valid_sql = not is_doc_db and _is_valid_select_sql(sql_text, dialect=conn.db_type)
    if (is_doc_db and has_valid_recipe) or (not is_doc_db and (has_valid_recipe or has_valid_sql)):
        analysis_type = "metric_recipe" if isinstance(metric_recipe, dict) else "query_template"
        if isinstance(metric_recipe, dict):
            definition = dict(metric_recipe)
            definition.setdefault("database_id", conn.id)
            if recipe_target_ref and not definition.get("target_ref"):
                definition["target_ref"] = recipe_target_ref
            if has_valid_sql and not definition.get("sql"):
                definition["sql"] = sql_text.strip()
        else:
            table = metric.get("table")
            measure = metric.get("measure")
            kind = str(metric.get("kind") or "").lower()
            definition = {
                "sql": sql_text.strip(),
                "database_id": conn.id,
                "table": table,
                "measure": measure,
            }
            if isinstance(table, str) and table and isinstance(measure, str) and measure:
                definition["target_ref"] = f"{table}.{measure}"
                definition["aggregation"] = "AVG" if kind in {"average", "avg"} else "SUM"
        actions.append(
            {
                "action_kind": "save_analysis",
                "action_step": f"Save {label} analysis for {conn.name}",
                "priority": "medium",
                "action_type": "navigate_analytics",
                "action_url": "/dashboard/saved-analyses",
                "action_payload_json": {
                    "action_kind": "save_analysis",
                    "connection_id": conn.id,
                    "analysis_type": analysis_type,
                    "title": f"{conn.name} — {label}",
                    "definition_json": definition,
                },
            }
        )

    actions.extend(
        [
            {
                "action_kind": "open_db_insights",
                "action_step": f"Explore {conn.name} insights",
                "priority": "low",
                "action_type": "navigate_databases",
                "action_url": f"/dashboard/business-insights?connection_id={conn.id}",
                "action_payload_json": {"connection_id": conn.id},
            },
            {
                "action_kind": "ask_chat",
                "action_step": f"Ask AI about {conn.name} {label}",
                "priority": "low",
                "action_type": "general",
                "action_url": "/dashboard/chat",
                "action_payload_json": {"prompt": f"Analyze {label} for {conn.name}"},
            },
        ]
    )
    return actions


def _match_chart_for_metric(
    metric: Dict[str, Any],
    charts: List[Dict[str, Any]],
    used_chart_ids: set,
) -> Optional[Dict[str, Any]]:
    m_id = metric.get("id")
    for ch in charts:
        if ch.get("id") == m_id and ch.get("id") not in used_chart_ids:
            return ch
    m_sem = metric.get("semantic")
    m_table = metric.get("table")
    for ch in charts:
        if ch.get("id") in used_chart_ids:
            continue
        if m_sem and ch.get("semantic") == m_sem:
            return ch
        if m_table and ch.get("table") == m_table:
            return ch
    return None


def _collect_database_facts(
    db: Session,
    tenant_id: int,
    connections: List[models.DatabaseConnection],
    *,
    deadline: float,
) -> Tuple[List[Dict[str, Any]], List[str], Dict[str, Any]]:
    facts: List[Dict[str, Any]] = []
    warnings: List[str] = []
    conn_summaries: List[Dict[str, Any]] = []
    total_tables = 0

    capped_connections = connections[:_MAX_DB_CONNECTIONS]
    if len(connections) > _MAX_DB_CONNECTIONS:
        warnings.append(
            scrub_internal_ids(
                f"Scanned first {_MAX_DB_CONNECTIONS} of {len(connections)} connected databases within time budget."
            )
        )

    for conn in capped_connections:
        db_type = str(conn.db_type or "").lower()
        table_count: Optional[int] = _count_connection_tables(conn, db)
        if table_count == 0 and db_type in DOCUMENT_DB_TYPES:
            table_count = None
        total_tables += table_count or 0
        conn_summaries.append(
            {
                "name": conn.name,
                "db_type": conn.db_type,
                "status": conn.status,
                "tables_count": table_count,
            }
        )

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            warnings.append(scrub_internal_ids(f"Skipped {conn.name}: collection time budget exceeded."))
            continue
        conn_deadline = time.monotonic() + min(remaining, _PER_CONN_BUDGET_SECONDS)

        try:
            pipeline_res = db_pipeline_service.run_db_pipeline(
                db=db,
                connection_id=conn.id,
                tenant_id=tenant_id,
            )
        except Exception as exc:
            logger.warning(
                "Fact collection pipeline failed for connection %s (%s): %s",
                conn.name,
                db_type,
                type(exc).__name__,
            )
            warnings.append(
                scrub_internal_ids(
                    f"{conn.name} ({conn.db_type}) is currently unreachable or timed out."
                )
            )
            continue

        if time.monotonic() > conn_deadline:
            logger.info("Fact collection for %s exceeded %.1fs soft budget.", conn.name, _PER_CONN_BUDGET_SECONDS)

        if not isinstance(pipeline_res, dict) or pipeline_res.get("success") is False:
            warnings.append(scrub_internal_ids(f"{conn.name} returned an incomplete insights payload."))
            continue

        key_metrics = [
            m
            for m in (pipeline_res.get("key_metrics") or [])
            if isinstance(m, dict) and m.get("status") in {"available", "zero"}
        ]
        charts = [
            c
            for c in (pipeline_res.get("charts") or [])
            if isinstance(c, dict) and c.get("data")
        ]
        used_chart_ids: set = set()

        for idx, metric in enumerate(key_metrics[:4]):
            matched_chart = _match_chart_for_metric(metric, charts, used_chart_ids)
            if matched_chart and matched_chart.get("id"):
                used_chart_ids.add(matched_chart["id"])

            label = scrub_internal_ids(metric.get("label") or metric.get("id") or "Metric")
            display_val = metric.get("value") if metric.get("value") is not None else metric.get("raw_value")
            raw_val = metric.get("raw_value")
            unit = _unit_from_format(metric.get("format"))
            chart_json = _normalize_chart_payload(
                matched_chart,
                fallback_title=label,
                fallback_value=raw_val if isinstance(raw_val, (int, float)) else None,
                fallback_unit=unit,
            )
            category = _infer_db_category(metric.get("semantic"), label)
            severity = _infer_db_severity(category, chart_json.get("delta_pct"), raw_val)
            sql_text = metric.get("glossary_sql") or metric.get("sql")
            if sql_text and not _is_valid_select_sql(sql_text, dialect=conn.db_type):
                sql_text = None
            if sql_text is None:
                sql_text = _synthesize_metric_sql(conn, metric)

            delta_note = (
                f" ({chart_json['delta_pct']:+.1f}% latest period)"
                if chart_json.get("delta_pct") is not None
                else ""
            )
            headline = scrub_internal_ids(f"{conn.name}: {label} at {display_val}{delta_note}")

            facts.append(
                {
                    "fact_id": f"db_{conn.id}_kpi_{idx}",
                    "category": category,
                    "severity": severity,
                    "database_id": conn.id,
                    "db_type": db_type or None,
                    "headline": headline,
                    "summary_facts": {
                        "source": conn.name,
                        "metric_label": label,
                        "value": display_val,
                        "raw_value": raw_val,
                        "delta_pct": chart_json.get("delta_pct"),
                        "table": metric.get("table"),
                    },
                    "chart_json": chart_json,
                    "sources_json": [{"type": "database", "id": conn.id, "name": conn.name}],
                    "evidence_json": {
                        "metrics": [
                            {"label": label, "value": str(display_val), "source": conn.name}
                        ],
                        "sql": sql_text,
                        "time_window": f"Last {_WINDOW_DAYS} days",
                        "chat_samples": [],
                    },
                    "available_actions": _build_db_actions(
                        conn,
                        metric,
                        sql_text=sql_text,
                        raw_value=raw_val,
                        category=category,
                    ),
                }
            )

        # Insights V2 stores series only in charts[]; emit standalone facts for remaining charts.
        for c_idx, chart in enumerate(charts):
            if chart.get("id") in used_chart_ids:
                continue
            chart_json = _normalize_chart_payload(
                chart,
                fallback_title=str(chart.get("title") or "Trend"),
            )
            category = _infer_db_category(chart.get("semantic"), chart_json["title"])
            severity = _infer_db_severity(category, chart_json.get("delta_pct"), None)
            facts.append(
                {
                    "fact_id": f"db_{conn.id}_chart_{c_idx}",
                    "category": category,
                    "severity": severity,
                    "database_id": conn.id,
                    "db_type": db_type or None,
                    "headline": scrub_internal_ids(f"{conn.name}: {chart_json['title']}"),
                    "summary_facts": {
                        "source": conn.name,
                        "chart_title": chart_json["title"],
                        "points": len(chart_json["data"]),
                        "delta_pct": chart_json.get("delta_pct"),
                    },
                    "chart_json": chart_json,
                    "sources_json": [{"type": "database", "id": conn.id, "name": conn.name}],
                    "evidence_json": {
                        "metrics": [
                            {
                                "label": chart_json["title"],
                                "value": f"{len(chart_json['data'])} periods",
                                "source": conn.name,
                            }
                        ],
                        "sql": None,
                        "time_window": f"Last {_WINDOW_DAYS} days",
                        "chat_samples": [],
                    },
                    "available_actions": _build_db_actions(
                        conn,
                        {"label": chart_json["title"], "table": chart.get("table")},
                        sql_text=None,
                        raw_value=None,
                        category=category,
                    ),
                }
            )

    telemetry_dbs = {
        "count": len(connections),
        "total_tables": total_tables,
        "connections": conn_summaries,
    }
    return facts, warnings, telemetry_dbs


def _collect_chat_and_gap_facts(
    db: Session,
    tenant_id: int,
    *,
    cutoff: datetime,
) -> Tuple[List[Dict[str, Any]], List[models.KnowledgeGap], Dict[str, Any]]:
    facts: List[Dict[str, Any]] = []

    platform_rows = (
        db.query(models.Conversation.platform, func.count(models.Conversation.id))
        .filter(
            models.Conversation.tenant_id == tenant_id,
            models.Conversation.created_at >= cutoff,
        )
        .group_by(models.Conversation.platform)
        .all()
    )
    channel_counts = {str(plat or "web"): int(cnt) for plat, cnt in platform_rows}
    total_convs = sum(channel_counts.values())

    msg_count = (
        db.query(func.count(models.Message.id))
        .join(models.Conversation, models.Message.conversation_id == models.Conversation.id)
        .filter(
            models.Conversation.tenant_id == tenant_id,
            models.Message.created_at >= cutoff,
        )
        .scalar()
        or 0
    )

    feedback_rows = (
        db.query(models.MessageFeedback)
        .filter(
            models.MessageFeedback.tenant_id == tenant_id,
            models.MessageFeedback.created_at >= cutoff,
        )
        .order_by(desc(models.MessageFeedback.created_at))
        .limit(10)
        .all()
    )

    chat_samples: List[str] = []
    for fb in feedback_rows[:3]:
        if fb.comment:
            chat_samples.append(scrub_question(fb.comment))

    if total_convs > 0 or feedback_rows:
        chart_data = [
            {"channel": ch, "conversations": cnt}
            for ch, cnt in sorted(channel_counts.items())
        ][:_MAX_CHART_POINTS]
        facts.append(
            {
                "fact_id": "chat_channel_mix",
                "category": "Customer Success",
                "severity": "warning" if feedback_rows else "opportunity",
                "database_id": None,
                "db_type": None,
                "headline": (
                    f"{total_convs} conversations across {len(channel_counts) or 1} channel(s) "
                    f"with {len(feedback_rows)} flagged feedback item(s) in the last {_WINDOW_DAYS} days"
                ),
                "summary_facts": {
                    "conversations_14d": total_convs,
                    "messages_14d": int(msg_count),
                    "channels": channel_counts,
                    "feedback_count_14d": len(feedback_rows),
                },
                "chart_json": _normalize_chart_payload(
                    {
                        "kind": "bar",
                        "title": "14-Day Conversations by Channel",
                        "x_key": "channel",
                        "y_key": "conversations",
                        "data": chart_data or [{"channel": "web", "conversations": 0}],
                    },
                    fallback_title="14-Day Conversations by Channel",
                ),
                "sources_json": [{"type": "chat", "id": None, "name": "Chat Channels"}],
                "evidence_json": {
                    "metrics": [
                        {"label": "Conversations (14d)", "value": str(total_convs), "source": "Chat"},
                        {"label": "Messages (14d)", "value": str(int(msg_count)), "source": "Chat"},
                        {"label": "Flagged Feedback (14d)", "value": str(len(feedback_rows)), "source": "Chat"},
                    ],
                    "sql": None,
                    "time_window": f"Last {_WINDOW_DAYS} days",
                    "chat_samples": chat_samples,
                },
                "available_actions": [
                    {
                        "action_kind": "open_evidence",
                        "action_step": "Review chat evidence and feedback",
                        "priority": "medium",
                        "action_type": "general",
                        "action_url": "/dashboard/evidence",
                        "action_payload_json": {"window_days": _WINDOW_DAYS},
                    },
                    {
                        "action_kind": "ask_chat",
                        "action_step": "Investigate chat trends in AI Chat",
                        "priority": "low",
                        "action_type": "general",
                        "action_url": "/dashboard/chat",
                        "action_payload_json": {"prompt": "Summarize recent customer chat feedback"},
                    },
                ],
            }
        )

    open_gaps = (
        db.query(models.KnowledgeGap)
        .filter(
            models.KnowledgeGap.tenant_id == tenant_id,
            models.KnowledgeGap.status == "open",
        )
        .order_by(
            desc(models.KnowledgeGap.occurrence_count),
            desc(models.KnowledgeGap.last_seen_at),
        )
        .limit(5)
        .all()
    )

    for gap in open_gaps:
        scrubbed_q = scrub_question(gap.scrubbed_question)
        facts.append(
            {
                "fact_id": f"gap_{gap.id}",
                "category": "Customer Success",
                "severity": "warning" if gap.occurrence_count >= 3 else "alert",
                "database_id": None,
                "db_type": None,
                "headline": f"Unanswered {gap.source_channel} question ({gap.occurrence_count}x): {scrubbed_q[:90]}",
                "summary_facts": {
                    "gap_id": gap.id,
                    "question": scrubbed_q,
                    "source_channel": gap.source_channel,
                    "occurrence_count": gap.occurrence_count,
                    "capture_reason": gap.capture_reason,
                },
                "chart_json": _normalize_chart_payload(
                    None,
                    fallback_title="Unanswered Occurrences",
                    fallback_value=float(gap.occurrence_count),
                ),
                "sources_json": [
                    {
                        "type": "knowledge_gap",
                        "id": gap.id,
                        "name": f"Knowledge Gap ({gap.source_channel})",
                    }
                ],
                "evidence_json": {
                    "metrics": [
                        {
                            "label": "Occurrences",
                            "value": str(gap.occurrence_count),
                            "source": gap.source_channel,
                        }
                    ],
                    "sql": None,
                    "time_window": f"Last {_WINDOW_DAYS} days",
                    "chat_samples": [scrubbed_q],
                },
                "available_actions": [
                    {
                        "action_kind": "resolve_knowledge_gap",
                        "action_step": f"Publish FAQ answer for {gap.source_channel} gap",
                        "priority": "high",
                        "action_type": "general",
                        "action_url": "/dashboard/knowledge-base",
                        "action_payload_json": {
                            "action_kind": "resolve_knowledge_gap",
                            "gap_id": gap.id,
                            "question": scrubbed_q,
                            "visibility": gap.visibility,
                            "draft_answer": None,
                        },
                    },
                    {
                        "action_kind": "ask_chat",
                        "action_step": "Draft response in AI Chat",
                        "priority": "low",
                        "action_type": "general",
                        "action_url": "/dashboard/chat",
                        "action_payload_json": {"prompt": scrubbed_q},
                    },
                ],
            }
        )

    chat_tel = {
        "conversations_14d": total_convs,
        "messages_14d": int(msg_count),
        "feedback_14d": len(feedback_rows),
        "open_knowledge_gaps": len(open_gaps),
    }
    return facts, open_gaps, chat_tel


def _collect_alert_and_monitoring_facts(
    db: Session,
    tenant_id: int,
    database_id: Optional[int],
    *,
    cutoff: datetime,
) -> List[Dict[str, Any]]:
    facts: List[Dict[str, Any]] = []

    alert_events = (
        db.query(models.AlertEvent)
        .filter(
            models.AlertEvent.tenant_id == tenant_id,
            models.AlertEvent.status == "open",
            models.AlertEvent.created_at >= cutoff,
        )
        .order_by(desc(models.AlertEvent.created_at))
        .limit(5)
        .all()
    )
    for ev in alert_events:
        title = scrub_internal_ids(ev.title)
        facts.append(
            {
                "fact_id": f"alert_{ev.id}",
                "category": "Operational",
                "severity": "critical" if str(ev.severity).lower() == "critical" else "alert",
                "database_id": None,
                "db_type": None,
                "headline": f"Open KPI Alert: {title}",
                "summary_facts": {
                    "alert_title": title,
                    "summary": scrub_internal_ids(ev.summary),
                    "severity": ev.severity,
                },
                "chart_json": _normalize_chart_payload(None, fallback_title=title, fallback_value=1),
                "sources_json": [{"type": "alert", "id": ev.id, "name": title}],
                "evidence_json": {
                    "metrics": [{"label": "Alert Status", "value": ev.status, "source": title}],
                    "sql": None,
                    "time_window": f"Last {_WINDOW_DAYS} days",
                    "chat_samples": [],
                },
                "available_actions": [
                    {
                        "action_kind": "open_logs",
                        "action_step": "Inspect alert trigger history",
                        "priority": "high",
                        "action_type": "navigate_logs",
                        "action_url": "/dashboard/alerts",
                        "action_payload_json": {"alert_event_id": ev.id},
                    }
                ],
            }
        )

    drift_q = db.query(models.SchemaDriftEvent).filter(
        models.SchemaDriftEvent.tenant_id == tenant_id,
        models.SchemaDriftEvent.status == "open",
        models.SchemaDriftEvent.created_at >= cutoff,
    )
    if database_id is not None:
        drift_q = drift_q.filter(models.SchemaDriftEvent.connection_id == database_id)
    for ev in drift_q.order_by(desc(models.SchemaDriftEvent.created_at)).limit(5).all():
        summary = scrub_internal_ids(ev.summary)
        facts.append(
            {
                "fact_id": f"drift_{ev.id}",
                "category": "Operational",
                "severity": "critical" if ev.severity == "breaking" else "warning",
                "database_id": ev.connection_id,
                "db_type": None,
                "headline": f"Schema/Quality event on {ev.target_table}: {ev.event_type}",
                "summary_facts": {
                    "event_type": ev.event_type,
                    "target_table": ev.target_table,
                    "summary": summary,
                },
                "chart_json": _normalize_chart_payload(
                    None, fallback_title=f"{ev.target_table} ({ev.event_type})", fallback_value=1
                ),
                "sources_json": [{"type": "monitoring", "id": ev.id, "name": ev.target_table}],
                "evidence_json": {
                    "metrics": [{"label": ev.event_type, "value": ev.severity, "source": ev.target_table}],
                    "sql": None,
                    "time_window": f"Last {_WINDOW_DAYS} days",
                    "chat_samples": [],
                },
                "available_actions": [
                    {
                        "action_kind": "open_db_insights",
                        "action_step": f"Review monitoring event on {ev.target_table}",
                        "priority": "medium",
                        "action_type": "navigate_databases",
                        "action_url": "/dashboard/monitoring",
                        "action_payload_json": {"event_id": ev.id},
                    }
                ],
            }
        )

    dq_model = getattr(models, "DataQualityIssue", None)
    if dq_model is not None:
        dq_q = db.query(dq_model).filter(dq_model.tenant_id == tenant_id)
        for issue in dq_q.limit(5).all():
            facts.append(
                {
                    "fact_id": f"dq_{issue.id}",
                    "category": "Operational",
                    "severity": "warning",
                    "database_id": getattr(issue, "connection_id", None),
                    "db_type": None,
                    "headline": scrub_internal_ids(getattr(issue, "summary", "Data quality issue detected")),
                    "summary_facts": {"issue_id": issue.id},
                    "chart_json": _normalize_chart_payload(None, fallback_title="Data Quality Issue", fallback_value=1),
                    "sources_json": [{"type": "monitoring", "id": issue.id, "name": "Data Quality"}],
                    "evidence_json": {"metrics": [], "sql": None, "time_window": f"Last {_WINDOW_DAYS} days", "chat_samples": []},
                    "available_actions": [
                        {
                            "action_kind": "open_db_insights",
                            "action_step": "Review data quality issue",
                            "priority": "medium",
                            "action_type": "navigate_databases",
                            "action_url": "/dashboard/monitoring",
                            "action_payload_json": {"issue_id": issue.id},
                        }
                    ],
                }
            )

    return facts


def _collect_query_log_facts(
    db: Session,
    tenant_id: int,
    database_id: Optional[int],
    *,
    cutoff: datetime,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    q = db.query(models.QueryLog).filter(
        models.QueryLog.tenant_id == tenant_id,
        models.QueryLog.created_at >= cutoff,
    )
    if database_id is not None:
        q = q.filter(models.QueryLog.database_id == database_id)

    total = q.count()
    failed = q.filter(models.QueryLog.status == "failed").count()
    failure_rate = round((failed / total) * 100.0, 2) if total > 0 else 0.0
    avg_latency_row = (
        q.filter(models.QueryLog.execution_time_ms.isnot(None))
        .with_entities(func.avg(models.QueryLog.execution_time_ms))
        .first()
    )
    avg_latency = round(float(avg_latency_row[0] or 0.0), 2) if avg_latency_row else 0.0

    telemetry = {
        "total": total,
        "failed": failed,
        "failure_rate_pct": failure_rate,
        "avg_latency_ms": avg_latency,
    }

    # Only emit a Performance fact when QueryLog is genuinely anomalous.
    if total == 0 or (failure_rate < 5.0 and avg_latency < 1200.0):
        return [], telemetry

    severity = "critical" if failure_rate >= 20.0 else "warning"
    headline = (
        f"Query failure rate elevated at {failure_rate:.1f}% ({failed}/{total} failed)"
        if failure_rate >= 5.0
        else f"Average query latency elevated at {avg_latency}ms"
    )
    fact = {
        "fact_id": "query_perf_anomaly",
        "category": "Performance",
        "severity": severity,
        "database_id": database_id,
        "db_type": None,
        "headline": headline,
        "summary_facts": telemetry,
        "chart_json": _normalize_chart_payload(
            {
                "kind": "bar",
                "title": "Query Execution Health (14d)",
                "x_key": "status",
                "y_key": "count",
                "data": [
                    {"status": "Success", "count": total - failed},
                    {"status": "Failed", "count": failed},
                ],
            },
            fallback_title="Query Execution Health (14d)",
        ),
        "sources_json": [{"type": "monitoring", "id": None, "name": "Query Logs"}],
        "evidence_json": {
            "metrics": [
                {"label": "Failure Rate", "value": f"{failure_rate:.1f}%", "source": "Query Logs"},
                {"label": "Avg Latency", "value": f"{avg_latency:.0f} ms", "source": "Query Logs"},
            ],
            "sql": None,
            "time_window": f"Last {_WINDOW_DAYS} days",
            "chat_samples": [],
        },
        "available_actions": [
            {
                "action_kind": "open_logs",
                "action_step": "Inspect failed queries in Execution Logs",
                "priority": "high",
                "action_type": "navigate_logs",
                "action_url": "/dashboard/logs",
                "action_payload_json": {"status_filter": "failed"},
            },
            {
                "action_kind": "ask_chat",
                "action_step": "Diagnose query failures",
                "priority": "medium",
                "action_type": "general",
                "action_url": "/dashboard/chat",
                "action_payload_json": {"prompt": "Why are queries failing recently?"},
            },
        ],
    }
    return [fact], telemetry


def _find_overlapping_db_fact(
    db_facts: List[Dict[str, Any]],
    q_lower: str,
) -> Optional[Dict[str, Any]]:
    q_tokens = {
        tok for tok in re.findall(r"[a-z0-9]{3,}", q_lower)
        if tok not in _STOP_WORDS
    }
    for f in db_facts:
        sources = f.get("sources_json") or []
        conn_name = str(sources[0].get("name", "")).strip().lower() if sources else ""
        if conn_name and len(conn_name) >= 2 and conn_name in q_lower:
            return f
        sf = f.get("summary_facts") or {}
        fact_text = " ".join(
            str(v)
            for v in (
                sf.get("table"),
                sf.get("metric_label"),
                sf.get("chart_title"),
                f.get("headline"),
            )
            if v
        ).lower()
        fact_tokens = {
            tok for tok in re.findall(r"[a-z0-9]{3,}", fact_text)
            if tok not in _STOP_WORDS
        }
        if q_tokens & fact_tokens:
            return f
    return None


def _pair_cross_source_facts(
    db_facts: List[Dict[str, Any]],
    open_gaps: List[models.KnowledgeGap],
) -> List[Dict[str, Any]]:
    if not db_facts or not open_gaps:
        return []

    paired: List[Dict[str, Any]] = []
    for gap in open_gaps[:3]:
        scrubbed_q = scrub_question(gap.scrubbed_question)
        q_lower = scrubbed_q.lower()
        matching_db_fact = _find_overlapping_db_fact(db_facts, q_lower)
        if matching_db_fact is None:
            continue
        db_source = matching_db_fact["sources_json"][0]
        conn_id = db_source.get("id")
        conn_name = db_source.get("name", "Database")

        paired.append(
            {
                "fact_id": f"cross_{conn_id}_gap_{gap.id}",
                "category": "Customer Success",
                "severity": "warning",
                "database_id": None,
                "db_type": None,
                "headline": scrub_internal_ids(
                    f"{conn_name} activity alongside {gap.occurrence_count} unanswered {gap.source_channel} question(s)"
                ),
                "summary_facts": {
                    "database_name": conn_name,
                    "db_headline": matching_db_fact["headline"],
                    "gap_question": scrubbed_q,
                    "gap_occurrences": gap.occurrence_count,
                },
                "chart_json": matching_db_fact["chart_json"],
                "sources_json": [
                    db_source,
                    {
                        "type": "knowledge_gap",
                        "id": gap.id,
                        "name": f"Knowledge Gap ({gap.source_channel})",
                    },
                ],
                "evidence_json": {
                    "metrics": matching_db_fact["evidence_json"]["metrics"],
                    "sql": matching_db_fact["evidence_json"].get("sql"),
                    "time_window": f"Last {_WINDOW_DAYS} days",
                    "chat_samples": [scrubbed_q],
                },
                "available_actions": [
                    {
                        "action_kind": "resolve_knowledge_gap",
                        "action_step": f"Resolve {gap.source_channel} knowledge gap",
                        "priority": "high",
                        "action_type": "general",
                        "action_url": "/dashboard/knowledge-base",
                        "action_payload_json": {
                            "action_kind": "resolve_knowledge_gap",
                            "gap_id": gap.id,
                            "question": scrubbed_q,
                            "visibility": gap.visibility,
                            "draft_answer": None,
                        },
                    },
                    {
                        "action_kind": "ask_chat",
                        "action_step": f"Cross-check {conn_name} and customer questions",
                        "priority": "low",
                        "action_type": "general",
                        "action_url": "/dashboard/chat",
                        "action_payload_json": {"prompt": scrubbed_q},
                    },
                ],
            }
        )
    return paired


def collect_fact_packet(
    db: Session,
    tenant_id: int,
    database_id: Optional[int] = None,
    *,
    budget_seconds: float = 3.5,
    progress_cb: Optional[Callable[[str, str], None]] = None,
) -> Dict[str, Any]:
    """Collect a bounded multi-source ``FactPacket`` for ``tenant_id``."""
    deadline = time.monotonic() + max(0.2, float(budget_seconds))
    cutoff = _utc_now() - timedelta(days=_WINDOW_DAYS)

    tenant = db.query(models.Tenant).filter(models.Tenant.id == tenant_id).first()
    tenant_name = tenant.name if tenant and tenant.name else "Your Workspace"

    conn_q = db.query(models.DatabaseConnection).filter(
        models.DatabaseConnection.tenant_id == tenant_id
    )
    if database_id is not None:
        conn_q = conn_q.filter(models.DatabaseConnection.id == database_id)
    connections = conn_q.all()

    _notify(progress_cb, "databases", f"Collecting metrics from {len(connections)} database(s)")
    db_facts, source_warnings, db_telemetry = _collect_database_facts(
        db, tenant_id, connections, deadline=deadline
    )

    _notify(progress_cb, "chats", "Analyzing 14-day chat channels and knowledge gaps")
    chat_facts, open_gaps, chat_telemetry = _collect_chat_and_gap_facts(
        db, tenant_id, cutoff=cutoff
    )

    _notify(progress_cb, "monitoring", "Checking alerts, schema drift, and query logs")
    alert_monitoring_facts = _collect_alert_and_monitoring_facts(
        db, tenant_id, database_id, cutoff=cutoff
    )
    query_log_facts, query_telemetry = _collect_query_log_facts(
        db, tenant_id, database_id, cutoff=cutoff
    )

    _notify(progress_cb, "cross_source", "Correlating database and support signals")
    cross_facts = _pair_cross_source_facts(db_facts, open_gaps)

    facts = db_facts + cross_facts + chat_facts + alert_monitoring_facts + query_log_facts
    has_data = bool(
        facts
        or len(connections) > 0
        or chat_telemetry.get("conversations_14d", 0) > 0
        or query_telemetry.get("total", 0) > 0
    )

    _notify(progress_cb, "complete", f"Collected {len(facts)} verified facts")

    return {
        "tenant_name": tenant_name,
        "database_id": database_id,
        "has_data": has_data,
        "facts": facts,
        "source_warnings": source_warnings,
        "telemetry": {
            "databases": db_telemetry,
            "chat": chat_telemetry,
            "queries": query_telemetry,
        },
    }
