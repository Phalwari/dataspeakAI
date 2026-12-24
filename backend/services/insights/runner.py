"""Bounded execution adapters for SQL and Mongo metric plans."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable

from sqlalchemy.engine import Connection

from services.insights.catalog import discover_sql_catalog
from services.insights.mongo import (
    DEFAULT_MAX_DEPTH as DEFAULT_MONGO_MAX_DEPTH, MONGO_PROFILE_VERSION, MongoCatalog, MongoMetricResult,
    build_mongo_plan, discover_mongo_catalog, execute_mongo_metric,
)
from services.insights.planner import (
    MetricSpec, build_metric_plan, classify_catalog_roles, humanize, parent_paths,
    period_is_partial,
)
from services.insights.profiling import PROFILE_VERSION, ProfileSet, profile_catalog
from services.insights.relationships import Relationship, infer_relationships
from services.insights.sql_compiler import (
    MetricPlanValidationError, MetricResult, compile_metric, execute_metric,
)
from services.sql_dialect import UnsupportedDialectError


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PreparedSQLPlan:
    catalog: Any
    profiles: Any
    plan: Any
    deadline: float


@dataclass(frozen=True)
class PreparedMongoPlan:
    catalog: Any
    plan: Any
    deadline: float


def _public_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if type(value).__name__ == "Decimal128":  # bson.Decimal128 from Mongo money fields
        try:
            return float(value.to_decimal())
        except (AttributeError, ArithmeticError, ValueError):
            return None
    if isinstance(value, tuple):
        return [_public_value(item) for item in value]
    if isinstance(value, list):
        return [_public_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _public_value(item) for key, item in value.items()}
    return value


def _label(metric: MetricSpec) -> str:
    if metric.semantic == "revenue" and metric.kind == "sum":
        return "Gross Revenue (all statuses)"
    if metric.semantic == "net_revenue":
        return "Net Revenue (delivered only)"
    if metric.label:
        return metric.label
    if metric.kind == "count":
        return f"Row count: {metric.table or 'selected table'}"
    if metric.kind == "distinct_count":
        return f"Distinct {metric.measure}"
    if metric.kind == "avg":
        return f"Average {metric.measure}"
    if metric.kind == "sum":
        return f"Sum of {metric.measure}"
    if metric.kind == "trend":
        return f"Trend: {metric.measure or 'rows'}"
    if metric.kind == "breakdown":
        return f"{metric.measure or 'Rows'} by {metric.dimension}"
    return "Metric"


def _active_filter_pairs(
    filter_column: str | None, filter_value: Any, extra_filters: tuple[tuple[str, Any], ...] = (),
) -> list[tuple[str, Any]]:
    pairs: list[tuple[str, Any]] = []
    if filter_column:
        pairs.append((filter_column, filter_value))
    pairs.extend((str(column), value) for column, value in extra_filters if column)
    return pairs


def filter_suffix(pairs: list[tuple[str, Any]]) -> str:
    """Human label for active dimension filters, e.g. ``(Region: EMEA, Tier: Gold)``."""
    if not pairs:
        return ""
    parts = [f"{humanize(str(column).rsplit('.', 1)[-1])}: {value}" for column, value in pairs]
    return f" ({', '.join(parts)})"


def _trend_partial(grain: str | None, data: list[dict[str, Any]], date_to_excl: str | None, planned: bool) -> bool:
    """Partial only if the last plotted period is the current one or cut by date_to."""
    if not data:
        return bool(planned)
    return period_is_partial(grain or "month", data[-1].get("name"), date_to_excl=date_to_excl)


_REASON_MESSAGES = {
    "missing_role": "Required schema evidence was not found.",
    "missing_table": "The selected table was not found in the discovered catalog.",
    "missing_relationship": "No unique validated relationship path was found.",
    "query_failed": "The metric query could not be completed.",
    "no_rows": "The query produced no non-null aggregate value.",
    "budget_exceeded": "The metric was not run because the planning time budget was reached.",
    "unsupported_array_depth": "The Mongo array path exceeds the configured unwind depth.",
    "unsupported_array_shape": "The Mongo plan requires multiple array unwinds and was skipped.",
    "unsupported_dialect": "This SQL dialect is not supported by the planner.",
    "invalid_date": "The requested calendar date range is invalid.",
    "filter_not_applicable": "The active filter is on a table this metric cannot be joined to.",
    "too_few_periods": "All rows fall in a single period, so there is no trend to draw.",
}


def _result_warning(metric_id: str, reason: str) -> str:
    return f"{metric_id}: {_REASON_MESSAGES.get(reason, 'The metric is unavailable.')}"


def _value_format(metric: Any) -> str:
    declared = getattr(metric, "value_format", None)
    if declared and declared != "number":
        return declared
    semantic = getattr(metric, "semantic", None)
    if semantic in {"revenue", "net_revenue", "money"}:
        return "currency"
    if semantic == "rate":
        return "percent"
    if getattr(metric, "kind", None) in {"count", "distinct_count"}:
        return "integer"
    return declared or "number"


def _format_metric_value(raw: Any, semantic: str | None, value_format: str | None = None) -> Any:
    """Card text for a single KPI value; series (trend/breakdown) are charted, not printed."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        fmt = value_format or ("currency" if semantic in {"revenue", "net_revenue"} else "number")
        if fmt == "currency":
            return f"${raw:,.2f}"
        if fmt == "percent":
            # Rates are stored as fractions (0.15) unless they are clearly already percentages.
            percent = raw * 100 if abs(raw) <= 1.5 else raw
            return f"{percent:,.1f}%"
        if fmt == "integer":
            return f"{round(raw):,}"
        return f"{raw:,.2f}".rstrip("0").rstrip(".")
    if raw is None or isinstance(raw, (list, dict)):
        return None
    return str(raw)


def _metric_payload(metric: MetricSpec, result: Any) -> dict[str, Any]:
    raw = _public_value(result.value)
    value_format = _value_format(metric)
    formatted = _format_metric_value(raw, metric.semantic, value_format)
    return {
        "id": metric.id,
        "kind": metric.kind,
        "label": _label(metric),
        "value": formatted if result.status in {"available", "zero"} else None,
        "raw_value": raw if result.status in {"available", "zero"} else None,
        "status": result.status,
        "reason": result.reason,
        "format": value_format,
        "table": metric.table,
        "measure": metric.measure,
        "semantic": metric.semantic,
        "tier": getattr(metric, "tier", "detail"),
        "date_column": metric.date_column,
    }


def _chart_payload(
    metric: MetricSpec, chart: Any, result: Any, date_to_excl: str | None = None,
) -> dict[str, Any]:
    points = result.value if isinstance(result.value, list) else []
    is_trend = metric.kind == "trend"
    measure_label = metric.measure_label or ("Rows" if metric.measure is None else humanize(metric.measure))
    data = [
        {
            "name": _public_value(point.get("category")),
            "value": _public_value(point.get("value")),
            **({"is_other": True} if point.get("is_other") else {}),
        }
        for point in points
    ]
    partial = (
        _trend_partial(metric.grain, data, date_to_excl, bool(getattr(chart, "partial_last_period", False)))
        if is_trend else False
    )
    return {
        "id": metric.id,
        "title": _label(metric) if metric.kind not in {"trend", "breakdown"} or not metric.label else metric.label,
        "type": "line" if is_trend else "bar",
        "kind": metric.kind,
        "xKey": "name",
        "yKey": "value",
        "data": data,
        "status": result.status,
        "reason": result.reason,
        "table": metric.table,
        "dimension": metric.dimension,
        "dimension_table": metric.dimension_table or (metric.table if metric.dimension else None),
        "date_column": metric.date_column,
        "date_table": metric.date_table or (metric.table if metric.date_column else None),
        "measure": metric.measure,
        "aggregation": "count" if metric.measure is None and not metric.factors else "sum",
        "format": _value_format(metric),
        "semantic": metric.semantic,
        "grain": metric.grain,
        "x_label": (metric.grain or "period").title() if is_trend else (metric.dimension_label or humanize(metric.dimension)),
        "y_label": measure_label,
        "partial_last_period": partial,
    }


def _all_filter_joins(
    metric: MetricSpec, filter_columns: list[str], relationships: tuple[Relationship, ...],
) -> tuple[Any, ...]:
    joins: list[Any] = []
    for column in filter_columns:
        for step in _filter_joins(metric, column, relationships):
            if step not in joins:
                joins.append(step)
    return tuple(joins)


def _filter_joins(
    metric: MetricSpec, filter_column: str | None, relationships: tuple[Relationship, ...],
) -> tuple[Any, ...]:
    """Reach a filter on a parent table through the same many-to-one paths the planner uses."""
    if not filter_column or "." not in filter_column or not metric.table:
        return ()
    filter_table = filter_column.split(".", 1)[0]
    reached = {metric.table, metric.dimension_table, metric.date_table, metric.status_table}
    reached.update(step.join_table for step in metric.joins)
    if filter_table in reached:
        return ()
    path = parent_paths(relationships, metric.table).get(filter_table)
    return path.joins if path else ()


PROFILE_BUDGET_SECONDS = 15.0
# Minimum time left for metric queries after catalog discovery and profiling.
EXECUTION_BUDGET_SECONDS = 15.0


def prepare_sql_plan(
    connection: Connection,
    *,
    date_from: str | None = None,
    date_to_excl: str | None = None,
    selected_table: str | None = None,
    sample_size: int = 10_000,
    max_tables: int = 100,
    max_columns_per_table: int = 256,
    time_budget_seconds: float = 30.0,
    profile_cache_namespace: str | None = None,
    profile_cache_get: Callable[[str], Any] | None = None,
    profile_cache_set: Callable[[str, Any], Any] | None = None,
) -> PreparedSQLPlan:
    """Perform bounded discovery and planning before metric queries.

    Profiling and relationship inference get at most half of the budget, so the
    headline metrics always have time to run afterwards. Views are only profiled
    when one is explicitly selected.
    """
    budget = max(0.1, min(float(time_budget_seconds), 30.0))
    started = time.monotonic()
    deadline = started + budget
    profile_deadline = started + min(PROFILE_BUDGET_SECONDS, budget / 2)
    catalog = discover_sql_catalog(connection, max_tables=max_tables)
    selected = catalog.table(selected_table) if selected_table else None
    table_names = {
        table.name for table in catalog.tables
        if table.kind != "view" and not table.name.casefold().startswith("sqlite_")
    }
    if selected is not None:
        table_names.add(selected.name)
    profile_key = None
    profiles = None
    relationships = None
    if profile_cache_namespace and profile_cache_get:
        scope = f":view={selected.name}" if selected is not None and selected.kind == "view" else ""
        profile_key = (
            f"{profile_cache_namespace}:p{PROFILE_VERSION}:{catalog.version}:s{sample_size}:"
            f"c{max_columns_per_table}{scope}"
        )
        cached_profiles = profile_cache_get(profile_key)
        if (
            isinstance(cached_profiles, ProfileSet)
            and cached_profiles.catalog_version == catalog.version
            and cached_profiles.sample_size == sample_size
        ):
            profiles = cached_profiles
            cached_relationships = profile_cache_get(f"{profile_key}:relationships")
            if isinstance(cached_relationships, tuple) and all(
                isinstance(edge, Relationship) for edge in cached_relationships
            ):
                relationships = cached_relationships
    profile_complete = True
    if profiles is None:
        profiles = profile_catalog(
            connection, catalog, sample_size=sample_size,
            max_columns_per_table=max_columns_per_table, deadline=profile_deadline,
            table_names=table_names,
        )
        profile_complete = all(
            not table.profile_error and not table.budget_exceeded
            for table in profiles.tables.values()
        )
        if profile_key and profile_cache_set and profile_complete:
            profile_cache_set(profile_key, profiles)
    if relationships is None:
        relationships = infer_relationships(
            connection, catalog, classify_catalog_roles(catalog, profiles),
            sample_size=min(sample_size, 1_000), min_containment=0.95,
            deadline=max(profile_deadline, time.monotonic() + 2.0) if profile_complete else profile_deadline,
            max_checks=500,
        )
        if profile_key and profile_cache_set and profile_complete and time.monotonic() < deadline:
            profile_cache_set(f"{profile_key}:relationships", relationships)
    plan = build_metric_plan(
        catalog, profiles, relationships=relationships, selected_table=selected_table,
    )
    # Metric queries get their own window: slow catalog discovery on a remote
    # database must not leave the headline KPIs and charts without time to run.
    execution_deadline = max(deadline, time.monotonic() + min(EXECUTION_BUDGET_SECONDS, budget))
    return PreparedSQLPlan(catalog, profiles, plan, execution_deadline)


def execute_prepared_sql_plan(
    connection: Connection,
    prepared: PreparedSQLPlan,
    *,
    date_from: str | None = None,
    date_to_excl: str | None = None,
    selected_table: str | None = None,
    filter_column: str | None = None,
    filter_value: str | None = None,
    extra_filters: tuple[tuple[str, Any], ...] = (),
    db_session: Any = None,
    db_conn: Any = None,
    current_user: Any = None,
    rls_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute a prepared plan; headline KPIs and charts run before detail metrics.

    ``extra_filters`` adds more ``(column, value)`` filters ANDed with the first one.
    KPI labels name the active filters so a filtered number never reads as a total.
    """
    catalog, profiles, plan, deadline = (
        prepared.catalog, prepared.profiles, prepared.plan, prepared.deadline,
    )
    results: dict[str, Any] = {}
    charts: list[dict[str, Any]] = []
    unavailable_charts: list[dict[str, Any]] = []
    warnings = list(profiles.warnings) + list(plan.warnings)
    chart_ids = {chart.id: chart for chart in plan.charts}
    relationships = getattr(plan, "relationships", ()) or ()
    active_pairs = _active_filter_pairs(filter_column, filter_value, tuple(extra_filters))
    filter_columns = [column for column, _ in active_pairs]
    filter_skipped = 0
    for metric in plan.metrics:
        if metric.status != "available":
            result = MetricResult(metric.id, metric.kind, metric.status, metric.reason)
        elif time.monotonic() >= deadline:
            result = MetricResult(metric.id, metric.kind, "unavailable", "budget_exceeded")
        else:
            try:
                compiled = compile_metric(
                    metric, catalog, date_from=date_from, date_to_excl=date_to_excl,
                    filter_column=filter_column, filter_value=filter_value,
                    filter_joins=_all_filter_joins(metric, filter_columns, relationships),
                    extra_filters=tuple(extra_filters),
                )
                # SI-2.2-A-T04: Enforce RLS/CLS & WarehouseCostGuard directly before execute_metric()
                if db_session is not None and db_conn is not None:
                    from services.connection_factory import CLOUD_WAREHOUSE_DIALECTS
                    from services.rls_cls_service import (
                        apply_rls_and_cls_ast,
                        load_policies_for_database,
                        resolve_subject_attributes,
                    )
                    from services.warehouse_cost_guard import WarehouseCostGuard
                    t_id = getattr(db_conn, "tenant_id", None)
                    c_id = getattr(db_conn, "id", None)
                    if t_id and c_id:
                        rls_pols, cls_pols = load_policies_for_database(
                            db_session, tenant_id=int(t_id), database_id=int(c_id)
                        )
                        if rls_pols or cls_pols:
                            subj_attrs = resolve_subject_attributes(user=current_user, rls_context=rls_context)
                            role = getattr(current_user, "role", None) if current_user is not None else None
                            compiled_sql = getattr(compiled, "sql", None)
                            if compiled_sql:
                                from dataclasses import replace as _dc_replace
                                rw = apply_rls_and_cls_ast(
                                    compiled_sql,
                                    policies_rls=rls_pols,
                                    policies_cls=cls_pols,
                                    subject_attributes=subj_attrs,
                                    subject_role=role,
                                    dialect=getattr(db_conn, "db_type", None),
                                )
                                compiled = _dc_replace(compiled, sql=rw.sql)
                    if str(getattr(db_conn, "db_type", "") or "").lower() in CLOUD_WAREHOUSE_DIALECTS:
                        WarehouseCostGuard.estimate_and_check(db_conn, getattr(compiled, "sql", "") or "")
                result = execute_metric(connection, compiled, deadline=deadline)
            except UnsupportedDialectError:
                logger.warning("Insights metric dialect is unsupported")
                result = MetricResult(metric.id, metric.kind, "unavailable", "unsupported_dialect")
            except MetricPlanValidationError:
                logger.warning("Insights metric plan validation failed")
                result = MetricResult(metric.id, metric.kind, "error", "query_failed")
        results[metric.id] = result
        important = getattr(metric, "tier", "detail") == "headline" or metric.id in chart_ids
        if result.reason == "filter_not_applicable":
            filter_skipped += 1
        elif result.status in {"unavailable", "error"} and result.reason and important:
            warnings.append(_result_warning(_label(metric), result.reason))
        chart = chart_ids.get(metric.id)
        if chart is not None:
            payload = _chart_payload(metric, chart, result, date_to_excl=date_to_excl)
            if result.status == "available" and metric.kind == "trend" and len(payload["data"]) < 2:
                unavailable_charts.append({
                    "id": payload["id"], "title": payload["title"],
                    "status": "unavailable", "reason": "too_few_periods",
                })
            elif result.status == "available" and payload["data"]:
                charts.append(payload)
            else:
                unavailable_charts.append({
                    "id": payload["id"], "title": payload["title"],
                    "status": result.status, "reason": result.reason,
                })
    if filter_skipped:
        warnings.append(
            f"{filter_skipped} metric(s) cannot be filtered by the selected value and are hidden while it is active"
        )

    metrics = [_metric_payload(metric, results[metric.id]) for metric in plan.metrics if metric.id not in chart_ids]
    suffix = filter_suffix(active_pairs)
    for metric in metrics:
        if suffix and metric["status"] in {"available", "zero"}:
            metric["label"] = f"{metric['label']}{suffix}"
            metric["filtered"] = True
        # No row carries a delivered status: say so in the metric list, not as an empty headline card.
        if metric["semantic"] == "net_revenue" and metric["status"] != "available" and metric["tier"] == "headline":
            metric["tier"] = "detail"
    return {
        "planner_mode": "v2",
        "catalog_version": catalog.version,
        "plan_hash": plan.plan_hash,
        "available_tables": [
            table.name for table in catalog.tables
            if not selected_table or table.name == selected_table
        ],
        "key_metrics": metrics,
        "charts": charts,
        "data_quality": {
            "warnings": list(dict.fromkeys(warnings)),
            "unavailable_charts": unavailable_charts,
        },
    }


def run_sql_plan(
    connection: Connection,
    *,
    date_from: str | None = None,
    date_to_excl: str | None = None,
    selected_table: str | None = None,
    filter_column: str | None = None,
    filter_value: str | None = None,
    sample_size: int = 10_000,
    max_tables: int = 100,
    max_columns_per_table: int = 256,
    time_budget_seconds: float = 30.0,
) -> dict[str, Any]:
    prepared = prepare_sql_plan(
        connection, selected_table=selected_table, sample_size=sample_size,
        max_tables=max_tables, max_columns_per_table=max_columns_per_table,
        time_budget_seconds=time_budget_seconds,
    )
    return execute_prepared_sql_plan(
        connection, prepared, date_from=date_from,
        date_to_excl=date_to_excl, selected_table=selected_table,
        filter_column=filter_column, filter_value=filter_value,
    )


def prepare_mongo_plan(
    database: Any,
    *,
    date_from: str | None = None,
    date_to_excl: str | None = None,
    selected_collection: str | None = None,
    sample_size: int = 1_000,
    max_collections: int = 100,
    time_budget_seconds: float = 30.0,
    catalog_cache_namespace: str | None = None,
    catalog_cache_get: Callable[[str], Any] | None = None,
    catalog_cache_set: Callable[[str, Any], Any] | None = None,
) -> PreparedMongoPlan:
    """Discover and plan Mongo fields before a cache lookup."""
    budget = max(0.1, min(float(time_budget_seconds), 30.0))
    started = time.monotonic()
    # Sampling slow remote clusters must not use up the time the metric queries need.
    profile_deadline = started + min(PROFILE_BUDGET_SECONDS, budget / 2)
    cache_key = (
        f"{catalog_cache_namespace}:p{MONGO_PROFILE_VERSION}:s{sample_size}:"
        f"c{max_collections}:d{DEFAULT_MONGO_MAX_DEPTH}"
        if catalog_cache_namespace else None
    )
    catalog = catalog_cache_get(cache_key) if cache_key and catalog_cache_get else None
    if not isinstance(catalog, MongoCatalog):
        catalog = discover_mongo_catalog(
            database, max_collections=max_collections, sample_size=sample_size,
            deadline=profile_deadline,
        )
        catalog_complete = not any(
            "could not be profiled" in warning or "time budget reached" in warning
            for warning in catalog.warnings
        )
        if cache_key and catalog_cache_set and catalog_complete:
            catalog_cache_set(cache_key, catalog)
    plan = build_mongo_plan(catalog)
    execution_deadline = max(started + budget, time.monotonic() + min(EXECUTION_BUDGET_SECONDS, budget))
    return PreparedMongoPlan(catalog, plan, execution_deadline)


def execute_prepared_mongo_plan(
    database: Any,
    prepared: PreparedMongoPlan,
    *,
    date_from: str | None = None,
    date_to_excl: str | None = None,
    selected_collection: str | None = None,
    filter_column: str | None = None,
    filter_value: str | None = None,
    extra_filters: tuple[tuple[str, Any], ...] = (),
) -> dict[str, Any]:
    catalog, plan, deadline = prepared.catalog, prepared.plan, prepared.deadline
    active_pairs = _active_filter_pairs(filter_column, filter_value, tuple(extra_filters))

    def mongo_filter_path(column: str | None, collection: str) -> str | None:
        if not column:
            return None
        if column.startswith(f"{collection}."):
            return column.split(".", 1)[1]
        if "." not in column:
            return column
        return None

    metrics: list[dict[str, Any]] = []
    charts: list[dict[str, Any]] = []
    warnings = list(plan.warnings)
    if selected_collection and not any(
        collection.name == selected_collection for collection in catalog.collections
    ):
        warnings.append("The selected Mongo collection is absent from the discovered catalog")
        metrics.extend((
            {
                "id": f"document_count_{selected_collection}", "kind": "count", "label": "Document count",
                "value": None, "raw_value": None, "status": "unavailable",
                "reason": "missing_table", "format": "integer", "table": selected_collection,
                "semantic": "count", "tier": "headline",
            },
            {
                "id": "revenue_total", "kind": "sum", "label": "Gross Revenue (all statuses)",
                "value": None, "raw_value": None, "status": "unavailable",
                "reason": "missing_table", "format": "currency", "table": selected_collection,
                "semantic": "revenue", "tier": "detail",
            },
            {
                "id": "net_revenue", "kind": "sum", "label": "Net Revenue (delivered only)",
                "value": None, "raw_value": None, "status": "unavailable",
                "reason": "missing_table", "format": "currency", "table": selected_collection,
                "semantic": "net_revenue", "tier": "detail",
            },
        ))
        return {
            "planner_mode": "v2", "catalog_version": catalog.version,
            "plan_hash": plan.plan_hash,
            "available_tables": [collection.name for collection in catalog.collections],
            "key_metrics": metrics, "charts": charts,
            "data_quality": {"warnings": list(dict.fromkeys(warnings)), "unavailable_charts": []},
        }
    unavailable_charts: list[dict[str, Any]] = []
    for metric in plan.metrics:
        if selected_collection and metric.collection != selected_collection:
            continue
        if metric.status != "available":
            result = MongoMetricResult(metric.id, metric.status, metric.reason)
        elif time.monotonic() >= deadline:
            result = MongoMetricResult(metric.id, "unavailable", "budget_exceeded")
        else:
            paths = [(mongo_filter_path(column, metric.collection), value) for column, value in active_pairs]
            if any(path is None for path, _ in paths):
                # A filter on another collection cannot apply here; never show an
                # unfiltered number under a filter label.
                result = MongoMetricResult(metric.id, "unavailable", "filter_not_applicable")
            else:
                first_path, first_value = paths[0] if paths else (None, None)
                result = execute_mongo_metric(
                    database[metric.collection], metric, date_from=date_from,
                    date_to_excl=date_to_excl, deadline=deadline,
                    filter_path=first_path,
                    filter_value=first_value,
                    extra_filters=tuple(paths[1:]),
                )
        tier = getattr(metric, "tier", "detail")
        is_chart = metric.kind in {"trend", "breakdown"}
        if result.status in {"error", "unavailable"} and result.reason and (tier == "headline" or is_chart):
            warnings.append(_result_warning(getattr(metric, "label", None) or metric.id, result.reason))
        value = _public_value(result.value)
        if metric.semantic == "revenue" and metric.kind == "sum":
            label = "Gross Revenue (all statuses)"
        elif metric.semantic == "net_revenue":
            label = "Net Revenue (delivered only)"
        elif getattr(metric, "label", None):
            label = metric.label
        elif metric.kind == "count":
            label = f"Total {humanize(metric.collection).casefold()}"
        else:
            label = f"{metric.kind.title()}: {metric.measure}"
        if is_chart:
            points = result.value if isinstance(result.value, list) else []
            data = [
                {
                    "name": _public_value(point.get("category")),
                    "value": _public_value(point.get("value")),
                    **({"is_other": True} if point.get("is_other") else {}),
                }
                for point in points
            ]
            too_few = metric.kind == "trend" and result.status == "available" and len(data) < 2
            if result.status == "available" and data and not too_few:
                charts.append({
                    "id": metric.id, "title": label,
                    "type": "line" if metric.kind == "trend" else "bar",
                    "kind": metric.kind, "xKey": "name", "yKey": "value", "data": data,
                    "status": result.status, "reason": result.reason,
                    "table": metric.collection, "dimension": metric.dimension,
                    "dimension_table": metric.collection if metric.dimension else None,
                    "date_column": metric.date_path, "date_table": metric.collection if metric.date_path else None,
                    "measure": metric.measure, "aggregation": metric.aggregation_kind,
                    "format": "currency" if metric.semantic in {"revenue", "net_revenue"} else (
                        "integer" if metric.aggregation_kind == "count" else "number"
                    ),
                    "semantic": metric.semantic, "grain": "month" if metric.kind == "trend" else None,
                    "x_label": "Month" if metric.kind == "trend" else humanize(metric.dimension),
                    "y_label": "Revenue" if metric.semantic == "revenue" else (
                        (humanize(metric.collection) or "Documents") if metric.aggregation_kind == "count" else humanize(metric.measure)
                    ),
                    "partial_last_period": (
                        _trend_partial("month", data, date_to_excl, False) if metric.kind == "trend" else False
                    ),
                })
            else:
                unavailable_charts.append({
                    "id": metric.id, "title": label,
                    "status": "unavailable" if too_few else result.status,
                    "reason": "too_few_periods" if too_few else result.reason,
                })
            continue
        raw_value = value if result.status in {"available", "zero"} else None
        if metric.semantic in {"revenue", "net_revenue", "money"}:
            value_format = "currency"
        elif metric.kind == "count":
            value_format = "integer"
        else:
            value_format = "number"
        formatted = _format_metric_value(raw_value, metric.semantic, value_format)
        if metric.semantic == "net_revenue" and result.status != "available":
            tier = "detail"
        if active_pairs and result.status in {"available", "zero"}:
            label = f"{label}{filter_suffix(active_pairs)}"
        metrics.append({
            "id": metric.id, "kind": metric.kind, "label": label, "value": formatted, "raw_value": raw_value,
            "status": result.status, "reason": result.reason,
            "format": value_format,
            "table": metric.collection, "semantic": metric.semantic or "neutral", "tier": tier,
            "date_column": metric.date_path,
        })
    return {
        "planner_mode": "v2",
        "catalog_version": catalog.version,
        "plan_hash": plan.plan_hash,
        "available_tables": [
            collection.name for collection in catalog.collections
            if not selected_collection or collection.name == selected_collection
        ],
        "key_metrics": metrics,
        "charts": charts,
        "data_quality": {
            "warnings": list(dict.fromkeys(warnings)),
            "unavailable_charts": unavailable_charts,
        },
    }


def run_mongo_plan(
    database: Any,
    *,
    date_from: str | None = None,
    date_to_excl: str | None = None,
    selected_collection: str | None = None,
    sample_size: int = 1_000,
    max_collections: int = 100,
    time_budget_seconds: float = 30.0,
) -> dict[str, Any]:
    prepared = prepare_mongo_plan(
        database, sample_size=sample_size, max_collections=max_collections,
        time_budget_seconds=time_budget_seconds,
    )
    return execute_prepared_mongo_plan(
        database, prepared, date_from=date_from, date_to_excl=date_to_excl,
        selected_collection=selected_collection,
    )
