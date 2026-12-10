"""Allowlisted compiler and executor for V2 metric plans."""

from __future__ import annotations

import logging
import time
import datetime as dt
from dataclasses import dataclass
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

from services.insights.catalog import Catalog, Table
from services.insights.planner import JoinSpec, MetricSpec, TREND_PERIODS
from services.insights.budget import sqlite_deadline
from services.sql_dialect import (
    UnsupportedDialectError, cast_numeric, cast_text, period_bucket, quote_ident,
)


logger = logging.getLogger(__name__)
MAX_BREAKDOWN_CATEGORIES = 12
_BREAKDOWN_FETCH_LIMIT = 200
_MIN_STATEMENT_TIMEOUT_MS = 1_000


@dataclass(frozen=True)
class CompiledMetric:
    metric_id: str
    kind: str
    sql: str | None
    params: dict[str, Any]
    status: str = "available"
    reason: str | None = None
    dialect: str | None = None


@dataclass(frozen=True)
class MetricResult:
    metric_id: str
    kind: str
    status: str
    reason: str | None
    value: Any = None


class MetricPlanValidationError(ValueError):
    """Raised when a plan references identifiers outside the discovered catalog."""


def _table(catalog: Catalog, name: str | None) -> Table:
    table = catalog.table(name) if name is not None else None
    if table is None:
        raise MetricPlanValidationError("Metric table is absent from the discovered catalog")
    return table


def _column(table: Table, name: str | None) -> str:
    if name is None or not any(column.name == name for column in table.columns):
        raise MetricPlanValidationError("Metric column is absent from the discovered catalog")
    return name


def _qualified(table: Table, column_name: str | None, catalog: Catalog) -> str:
    table_name = quote_ident(table.name, catalog.dialect)
    if catalog.schema:
        table_name = f"{quote_ident(catalog.schema, catalog.dialect)}.{table_name}"
    if column_name is None:
        return table_name
    return f"{table_name}.{quote_ident(_column(table, column_name), catalog.dialect)}"


def _date_sql(table: Table, column_name: str, catalog: Catalog) -> str:
    """Postgres cannot bucket or compare a text date until it is cast to a timestamp."""
    expression = _qualified(table, column_name, catalog)
    if catalog.dialect == "postgresql":
        declared = next(
            (column.declared_type for column in table.columns if column.name == column_name), "",
        ).casefold()
        if "date" not in declared and "time" not in declared:
            return f"CAST({expression} AS timestamp)"
    return expression


def _needed_steps(steps: list[JoinSpec], needed: set[str]) -> list[JoinSpec]:
    """Keep only the join steps on a path to a table the query reads.

    A plain total needs no join to the table that holds the date column; on remote
    databases that join can cost more than the whole query budget.
    """
    wanted = set(needed)
    kept: list[JoinSpec] = []
    for step in reversed(steps):
        if step.join_table in wanted:
            kept.append(step)
            wanted.add(step.from_table)
    return list(reversed(kept))


def _from_clause(
    metric: MetricSpec,
    catalog: Catalog,
    extra_joins: tuple[JoinSpec, ...] = (),
    needed: set[str] | None = None,
) -> tuple[str, set[str]]:
    base = _table(catalog, metric.table)
    clause = _qualified(base, None, catalog)
    reached = {base.name}
    steps: list[JoinSpec] = []
    for step in (*metric.joins, *extra_joins):
        if step not in steps:
            steps.append(step)
    if needed is not None:
        steps = _needed_steps(steps, needed)
    for step in steps:
        if step.join_table in reached:
            continue
        if step.from_table not in reached or len(step.from_columns) != len(step.join_columns) or not step.from_columns:
            raise MetricPlanValidationError("Relationship path is inconsistent with the metric plan")
        left = _table(catalog, step.from_table)
        right = _table(catalog, step.join_table)
        conditions = [
            f"{_qualified(left, left_column, catalog)} = {_qualified(right, right_column, catalog)}"
            for left_column, right_column in zip(step.from_columns, step.join_columns)
        ]
        clause += f" JOIN {_qualified(right, None, catalog)} ON {' AND '.join(conditions)}"
        reached.add(right.name)
    referenced_tables = (metric.dimension_table, metric.date_table, metric.status_table)
    if needed is not None:
        referenced_tables = tuple(name for name in referenced_tables if name in needed)
    for referenced in referenced_tables:
        if referenced and referenced not in reached:
            raise MetricPlanValidationError("Dimension table is not reached by the declared relationship path")
    return clause, reached


def _measure_sql(metric: MetricSpec, table: Table, catalog: Catalog) -> str | None:
    """The per-row value being aggregated; None means "count rows"."""
    if metric.factors:
        parts = [_qualified(table, factor, catalog) for factor in metric.factors]
        expression = " * ".join(parts)
        if metric.discount_column:
            discount = _qualified(table, metric.discount_column, catalog)
            expression = f"{expression} * (1 - COALESCE({discount}, 0))"
        return f"({expression})"
    if metric.measure is None:
        return None
    return _qualified(table, metric.measure, catalog)


def _aggregate(measure: str | None) -> str:
    return "COUNT(*)" if measure is None else f"SUM({measure})"


def compile_metric(
    metric: MetricSpec,
    catalog: Catalog,
    *,
    date_from: str | None = None,
    date_to_excl: str | None = None,
    filter_column: str | None = None,
    filter_value: str | None = None,
    filter_joins: tuple[JoinSpec, ...] = (),
    extra_filters: tuple[tuple[str, str | None], ...] = (),
) -> CompiledMetric:
    """Compile only known metric kinds, catalog identifiers, and bound date values.

    ``filter_column``/``filter_value`` is the first dimension filter; ``extra_filters``
    adds more ``(column, value)`` equality filters, all ANDed. A metric that cannot
    reach every filter's table returns ``filter_not_applicable``.
    """
    if metric.status != "available":
        return CompiledMetric(metric.id, metric.kind, None, {}, metric.status, metric.reason)
    if catalog.dialect not in {"sqlite", "postgresql", "mysql", "mariadb"}:
        raise UnsupportedDialectError("Unsupported SQL dialect for insights")
    try:
        parsed_from = dt.date.fromisoformat(date_from) if date_from else None
        parsed_to = dt.date.fromisoformat(date_to_excl) if date_to_excl else None
        if (date_from and parsed_from.isoformat() != date_from) or (
            date_to_excl and parsed_to.isoformat() != date_to_excl
        ) or (parsed_from and parsed_to and parsed_from >= parsed_to):
            raise ValueError("Invalid date bounds")
    except (TypeError, ValueError):
        return CompiledMetric(metric.id, metric.kind, None, {}, "error", "invalid_date")
    table = _table(catalog, metric.table)
    needed: set[str] = {metric.table}
    if metric.date_table and (date_from or date_to_excl or metric.kind == "trend"):
        needed.add(metric.date_table)
    if metric.kind == "breakdown" and metric.dimension_table:
        needed.add(metric.dimension_table)
    if metric.status_values and metric.status_table:
        needed.add(metric.status_table)
    if filter_column is not None:
        filter_parts = filter_column.split(".", 1)
        needed.add(filter_parts[0] if len(filter_parts) == 2 else metric.table)
    from_clause, reached = _from_clause(metric, catalog, filter_joins, needed)
    date_table = _table(catalog, metric.date_table or metric.table)
    params: dict[str, Any] = {}
    predicates: list[str] = []
    if date_from or date_to_excl:
        if not metric.date_column:
            return CompiledMetric(metric.id, metric.kind, None, {}, "unavailable", "missing_role")
        date_sql = _date_sql(date_table, metric.date_column, catalog)
        if date_from:
            predicates.append(f"{date_sql} >= :date_from")
            params["date_from"] = date_from
        if date_to_excl:
            predicates.append(f"{date_sql} < :date_to_excl")
            params["date_to_excl"] = date_to_excl

    active_filters: list[tuple[str, str | None]] = []
    if filter_column is not None:
        active_filters.append((filter_column, filter_value))
    active_filters.extend((str(column), value) for column, value in extra_filters if column)
    for index, (active_column, active_value) in enumerate(active_filters):
        filter_parts = active_column.split(".", 1)
        filter_table_name = filter_parts[0] if len(filter_parts) == 2 else metric.table
        filter_name = filter_parts[1] if len(filter_parts) == 2 else active_column
        if filter_table_name not in reached:
            # Applying the filter would need a join this metric cannot make safely;
            # an unfiltered number shown under a filter label would be wrong.
            return CompiledMetric(metric.id, metric.kind, None, {}, "unavailable", "filter_not_applicable")
        filter_table = _table(catalog, filter_table_name)
        if not any(column.name == filter_name for column in filter_table.columns):
            return CompiledMetric(metric.id, metric.kind, None, {}, "unavailable", "filter_not_applicable")
        filter_sql = _qualified(filter_table, filter_name, catalog)
        param_name = "dimension_value" if index == 0 else f"dimension_value_{index}"
        predicates.append(f"{cast_text(filter_sql, catalog.dialect)} = :{param_name}")
        params[param_name] = None if active_value is None else str(active_value)

    if metric.kind == "trend":
        if not metric.date_column:
            raise MetricPlanValidationError("Trend metric needs a date column")
        predicates.append(f"{_date_sql(date_table, metric.date_column, catalog)} IS NOT NULL")
    if metric.status_values:
        status_table = _table(catalog, metric.status_table or metric.table)
        status_column = _qualified(status_table, metric.status_column, catalog)
        predicates.append(f"LOWER({cast_text(status_column, catalog.dialect)}) IN :delivered_statuses")
        params["delivered_statuses"] = tuple(value.casefold() for value in metric.status_values)
    measure = _measure_sql(metric, table, catalog)
    if metric.kind == "breakdown":
        dimension_table = _table(catalog, metric.dimension_table or metric.table)
        predicates.append(f"{_qualified(dimension_table, metric.dimension, catalog)} IS NOT NULL")
    where_sql = f" WHERE {' AND '.join(predicates)}" if predicates else ""

    if metric.kind == "count":
        sql = f"SELECT COUNT(*) AS value FROM {from_clause}{where_sql}"
    elif metric.kind in {"sum", "avg", "distinct_count"}:
        if measure is None:
            raise MetricPlanValidationError("Metric column is absent from the discovered catalog")
        expression = {
            "sum": f"SUM({measure})",
            "avg": f"AVG({measure})",
            "distinct_count": f"COUNT(DISTINCT {measure})",
        }[metric.kind]
        sql = f"SELECT {expression} AS value FROM {from_clause}{where_sql}"
    elif metric.kind == "avg_per_group":
        if measure is None or metric.group_column is None:
            raise MetricPlanValidationError("Metric column is absent from the discovered catalog")
        group = _qualified(table, metric.group_column, catalog)
        sql = (
            f"SELECT {cast_numeric(f'SUM({measure})', catalog.dialect)} "
            f"/ NULLIF(COUNT(DISTINCT {group}), 0) AS value FROM {from_clause}{where_sql}"
        )
    elif metric.kind == "ratio":
        numerator = _qualified(table, metric.numerator, catalog)
        denominator = _qualified(table, metric.denominator, catalog)
        sql = (
            f"SELECT {cast_numeric(f'SUM({numerator})', catalog.dialect)} "
            f"/ NULLIF(SUM({denominator}), 0) AS value "
            f"FROM {from_clause}{where_sql}"
        )
    elif metric.kind == "trend":
        bucket = period_bucket(
            _date_sql(date_table, metric.date_column, catalog), catalog.dialect, metric.grain or "month",
        )
        # Latest periods first so LIMIT keeps the most recent ones; the executor re-sorts ascending.
        sql = (
            f"SELECT {bucket} AS category, {_aggregate(measure)} AS value FROM {from_clause}{where_sql} "
            f"GROUP BY {bucket} ORDER BY {bucket} DESC LIMIT {TREND_PERIODS}"
        )
    elif metric.kind == "breakdown":
        dimension_table = _table(catalog, metric.dimension_table or metric.table)
        dimension = _qualified(dimension_table, metric.dimension, catalog)
        sql = (
            f"SELECT {dimension} AS category, {_aggregate(measure)} AS value FROM {from_clause}{where_sql} "
            f"GROUP BY {dimension} ORDER BY value DESC LIMIT {_BREAKDOWN_FETCH_LIMIT}"
        )
    else:
        raise MetricPlanValidationError("Metric kind is not supported by the V2 compiler")
    return CompiledMetric(metric.id, metric.kind, sql, params, dialect=catalog.dialect)


def _sort_key(value: Any) -> tuple[int, Any]:
    if value is None:
        return (1, "")
    return (0, str(value))


def _shape_series(kind: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if kind == "trend":
        return sorted(rows, key=lambda row: _sort_key(row.get("category")))
    ordered = sorted(
        rows,
        key=lambda row: float(row["value"]) if row.get("value") is not None else float("-inf"),
        reverse=True,
    )
    if len(ordered) <= MAX_BREAKDOWN_CATEGORIES:
        return ordered
    top = ordered[: MAX_BREAKDOWN_CATEGORIES - 1]
    rest = ordered[MAX_BREAKDOWN_CATEGORIES - 1:]
    other = sum(float(row["value"]) for row in rest if row.get("value") is not None)
    return top + [{"category": "Other", "value": other, "is_other": True}]


def _timeout_ms(deadline: float | None) -> int | None:
    if deadline is None:
        return None
    return max(_MIN_STATEMENT_TIMEOUT_MS, int((deadline - time.monotonic()) * 1000))


# One slow statement may run at most this long past the budget check before it.
_MAX_STATEMENT_TIMEOUT_MS = 10_000


def _set_postgres_timeout(connection: Connection, timeout: int) -> None:
    """SET LOCAL once per transaction: a released or rolled-back savepoint keeps a
    setting made outside it, so repeating it before every query only adds round trips."""
    info = getattr(connection, "info", None)
    transaction = connection.get_transaction() if hasattr(connection, "get_transaction") else None
    if info is not None and transaction is not None and info.get("insights_timeout_txn") == id(transaction):
        return
    connection.execute(text(f"SET LOCAL statement_timeout = {int(min(timeout, _MAX_STATEMENT_TIMEOUT_MS))}"))
    if info is not None and hasattr(connection, "get_transaction"):
        info["insights_timeout_txn"] = id(connection.get_transaction())


def execute_metric(
    connection: Connection, compiled: CompiledMetric, *, deadline: float | None = None,
) -> MetricResult:
    """Execute one compiled plan and preserve zero, unavailable, and error separately.

    On Postgres every query runs inside a SAVEPOINT with a statement timeout taken
    from the remaining budget, so one failed or slow query can neither abort the
    surrounding transaction nor stall the rest of the dashboard.
    """
    if compiled.status != "available" or compiled.sql is None:
        return MetricResult(compiled.metric_id, compiled.kind, compiled.status, compiled.reason)
    dialect = compiled.dialect or getattr(getattr(connection, "dialect", None), "name", "")
    sql = compiled.sql
    timeout = _timeout_ms(deadline)
    if timeout is not None and dialect in {"mysql", "mariadb"} and sql.startswith("SELECT "):
        sql = f"SELECT /*+ MAX_EXECUTION_TIME({timeout}) */ " + sql[len("SELECT "):]
    savepoint = None
    try:
        with sqlite_deadline(connection, deadline) as timed_out:
            if timed_out():
                return MetricResult(compiled.metric_id, compiled.kind, "unavailable", "budget_exceeded")
            if dialect == "postgresql":
                if timeout is not None:
                    _set_postgres_timeout(connection, timeout)
                savepoint = connection.begin_nested()
            statement = text(sql)
            if "delivered_statuses" in compiled.params:
                statement = statement.bindparams(bindparam("delivered_statuses", expanding=True))
            rows = [dict(row._mapping) for row in connection.execute(statement, compiled.params)]
            if savepoint is not None:
                savepoint.commit()
                savepoint = None
            if timed_out():
                return MetricResult(compiled.metric_id, compiled.kind, "unavailable", "budget_exceeded")
        if compiled.kind in {"trend", "breakdown"}:
            if not rows or all(row.get("value") is None for row in rows):
                return MetricResult(compiled.metric_id, compiled.kind, "unavailable", "no_rows", [])
            return MetricResult(
                compiled.metric_id, compiled.kind, "available", None, _shape_series(compiled.kind, rows),
            )
        value = rows[0].get("value") if rows else None
        if value is None:
            return MetricResult(compiled.metric_id, compiled.kind, "unavailable", "no_rows")
        try:
            is_zero = float(value) == 0.0
        except (TypeError, ValueError, OverflowError):
            is_zero = False
        return MetricResult(
            compiled.metric_id, compiled.kind, "zero" if is_zero else "available", None, value,
        )
    except Exception as exc:
        if savepoint is not None:
            try:
                savepoint.rollback()
            except Exception:
                logger.warning("Insights metric savepoint rollback failed")
        logger.warning("Insights metric query failed (%s)", type(exc).__name__)
        error_name = type(getattr(exc, "orig", None) or exc).__name__.casefold()
        timed_out_error = "timeout" in error_name or "querycanceled" in error_name
        if timed_out_error or (deadline is not None and time.monotonic() >= deadline):
            return MetricResult(compiled.metric_id, compiled.kind, "unavailable", "budget_exceeded")
        return MetricResult(compiled.metric_id, compiled.kind, "error", "query_failed")
