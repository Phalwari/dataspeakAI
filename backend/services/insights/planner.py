"""Pure-Python metric planning. This module deliberately contains no SQL text.

The planner turns a discovered catalog plus value-free profiles into a small,
ranked dashboard: at most eight headline KPIs, at most eight charts, and a
longer tail of detail metrics. Every join it plans walks from a fact table to a
parent table along a foreign key (many-to-one), so totals never fan out.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from services.insights import PLANNER_VERSION, ROLE_RULES_VERSION
from services.insights.catalog import Catalog, Table
from services.insights.profiling import ColumnProfile, ProfileSet
from services.insights.relationships import Relationship, declared_relationships
from services.insights.roles import ColumnRole, classify_table_roles, date_preference, normalize_name


MAX_HEADLINE_METRICS = 8
MAX_CHARTS = 8
MAX_DETAIL_METRICS = 48
MAX_PARENT_DEPTH = 2
TREND_PERIODS = 24
DELIVERED_STATUS_VALUES = (
    "complete", "completed", "delivered", "shipped", "success", "succeeded", "closed",
    "settled", "fulfilled", "closed_won", "won",
)
_FACT_NAME_TOKENS = {
    "order", "orders", "invoice", "invoices", "sale", "sales", "transaction", "transactions",
    "payment", "payments", "booking", "bookings", "purchase", "purchases", "subscription",
    "subscriptions", "charge", "charges", "line", "lines", "item", "items", "detail", "details",
    "event", "events", "visit", "visits", "appointment", "appointments", "encounter",
    "encounters", "claim", "claims", "ticket", "tickets", "shipment", "shipments", "usage",
    "activity", "activities", "admission", "admissions", "enrollment", "enrollments",
}
_NON_FACT_NAME_TOKENS = {
    "refund", "refunds", "expense", "expenses", "target", "targets", "budget", "budgets",
    "forecast", "forecasts", "log", "logs", "audit", "history", "archive", "staging", "tmp",
    "temp", "backup", "migration", "migrations", "sequence", "config", "settings",
}
_LINE_TOKENS = {"line", "lines", "item", "items", "detail", "details"}
_ENTITY_TOKENS = {
    "customer", "client", "user", "account", "member", "patient", "buyer", "subscriber",
    "student", "guest", "shopper", "tenant", "contact", "company", "organization",
}
_DIMENSION_BONUS_TOKENS = {
    "category", "type", "genre", "segment", "region", "country", "status", "state", "channel",
    "plan", "tier", "department", "method", "source", "brand", "class", "group", "kind",
    "shipper", "supplier", "vendor", "carrier", "industry", "specialty", "service", "product",
}


@dataclass(frozen=True)
class JoinSpec:
    from_table: str
    from_columns: tuple[str, ...]
    join_table: str
    join_columns: tuple[str, ...]
    source: str = "declared"
    confidence: float = 1.0


@dataclass(frozen=True)
class MetricSpec:
    id: str
    kind: str
    table: str | None
    measure: str | None = None
    numerator: str | None = None
    denominator: str | None = None
    date_column: str | None = None
    dimension: str | None = None
    dimension_table: str | None = None
    joins: tuple[JoinSpec, ...] = ()
    status_column: str | None = None
    status_values: tuple[str, ...] = ()
    prerequisites: tuple[str, ...] = ()
    required_roles: tuple[str, ...] = ()
    status: str = "available"
    reason: str | None = None
    semantic: str = "neutral"
    # Dashboard metadata (planner v3).
    tier: str = "detail"
    label: str | None = None
    factors: tuple[str, ...] = ()
    discount_column: str | None = None
    date_table: str | None = None
    status_table: str | None = None
    group_column: str | None = None
    grain: str | None = None
    dimension_label: str | None = None
    measure_label: str | None = None
    value_format: str = "number"


@dataclass(frozen=True)
class ChartSpec:
    id: str
    kind: str
    table: str | None
    measure: str | None = None
    date_column: str | None = None
    dimension: str | None = None
    dimension_table: str | None = None
    joins: tuple[JoinSpec, ...] = ()
    status: str = "available"
    reason: str | None = None
    partial_last_period: bool = False


@dataclass(frozen=True)
class MetricPlan:
    catalog_version: str
    role_rules_version: str
    plan_hash: str
    roles: dict[str, dict[str, ColumnRole]]
    metrics: tuple[MetricSpec, ...]
    charts: tuple[ChartSpec, ...]
    warnings: tuple[str, ...] = ()
    relationships: tuple[Relationship, ...] = ()


def _slug(value: str) -> str:
    result = re.sub(r"[^a-z0-9]+", "_", normalize_name(value)).strip("_")
    return result[:48] or "unnamed"


def humanize(name: str | None) -> str:
    words = normalize_name(name or "").replace("_", " ").strip()
    return words[:1].upper() + words[1:] if words else ""


def _plural(word: str) -> str:
    if not word or word.endswith("s"):
        return word
    if word.endswith("y") and not word.endswith(("ay", "ey", "oy", "uy")):
        return word[:-1] + "ies"
    return word + "s"


def _singular(word: str) -> str:
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("ses", "xes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _table_title(name: str) -> str:
    return humanize(name)


def _plural_title(name: str) -> str:
    """`Invoice` -> `Invoices`, `order_details` -> `Order details` (already plural)."""
    words = humanize(name).split(" ")
    words[-1] = _plural(words[-1])
    return " ".join(words)


def _plan_hash(
    catalog: Catalog,
    roles: dict[str, dict[str, ColumnRole]],
    relationships: tuple[Relationship, ...] = (),
    selected_table: str | None = None,
) -> str:
    serialized = {
        "planner": PLANNER_VERSION,
        "rules": ROLE_RULES_VERSION,
        "catalog": catalog.version,
        "selected": selected_table,
        "roles": {
            table: {
                column: (value.role, round(value.confidence, 4), value.measure_kind, value.revenue_candidate)
                for column, value in sorted(table_roles.items())
            }
            for table, table_roles in sorted(roles.items())
        },
        "relationships": sorted(
            [edge.left_table, list(edge.left_columns), edge.right_table, list(edge.right_columns), edge.source]
            for edge in relationships
        ),
    }
    raw = json.dumps(serialized, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _transaction_like(table_roles: dict[str, ColumnRole]) -> bool:
    has_date = any(role.role == "date" for role in table_roles.values())
    has_grain = any(role.role == "identifier" for role in table_roles.values())
    has_status = any(role.role == "status" for role in table_roles.values())
    return has_date and (has_grain or has_status)


def _ranked_date_columns(table: Table, table_roles: dict[str, ColumnRole]) -> list[str]:
    order = {column.name: index for index, column in enumerate(table.columns)}
    candidates = [
        name for name, role in table_roles.items()
        if role.role == "date" and role.confidence >= 0.80
    ]
    return sorted(
        candidates,
        key=lambda name: (-table_roles[name].confidence, -date_preference(name), order.get(name, 0)),
    )


def _unambiguous_date_column(table_roles: dict[str, ColumnRole], table: Table | None = None) -> str | None:
    """Pick the business date: event dates beat lifecycle/audit timestamps, then column order."""
    if table is None:
        names = [name for name, role in table_roles.items() if role.role == "date" and role.confidence >= 0.80]
        names.sort(key=lambda name: (-table_roles[name].confidence, -date_preference(name)))
        return names[0] if names else None
    ranked = _ranked_date_columns(table, table_roles)
    return ranked[0] if ranked else None


@dataclass
class _ParentPath:
    table: str
    joins: tuple[JoinSpec, ...]


def parent_paths(
    edges: tuple[Relationship, ...], source: str, *, max_depth: int = MAX_PARENT_DEPTH,
) -> dict[str, _ParentPath]:
    """Unique many-to-one paths from `source` to each reachable parent table.

    An edge's left side is the referencing (child) table and its right side the
    referenced key, so walking left -> right never multiplies rows. Tables reached
    by more than one distinct shortest path are dropped as ambiguous.
    """
    outgoing: dict[str, list[Relationship]] = {}
    for edge in edges:
        if edge.left_table != edge.right_table:
            outgoing.setdefault(edge.left_table, []).append(edge)
    found: dict[str, _ParentPath] = {}
    ambiguous: set[str] = set()
    depth_of: dict[str, int] = {source: 0}
    queue = deque([(source, ())])
    while queue:
        table, joins = queue.popleft()
        if len(joins) >= max_depth:
            continue
        for edge in sorted(outgoing.get(table, ()), key=lambda item: (item.right_table.casefold(), item.left_columns)):
            target = edge.right_table
            if target == source:
                continue
            step = JoinSpec(table, edge.left_columns, target, edge.right_columns, edge.source, edge.confidence)
            path = joins + (step,)
            known = depth_of.get(target)
            if known is None:
                depth_of[target] = len(path)
                found[target] = _ParentPath(target, path)
                queue.append((target, path))
            elif known == len(path) and found.get(target) and found[target].joins != path:
                ambiguous.add(target)
    for table in ambiguous:
        found.pop(table, None)
    return {
        table: path for table, path in found.items()
        if not any(step.from_table in ambiguous for step in path.joins)
    }


def _merge_joins(*groups: tuple[JoinSpec, ...]) -> tuple[JoinSpec, ...]:
    merged: list[JoinSpec] = []
    for group in groups:
        for step in group:
            if step not in merged:
                merged.append(step)
    return tuple(merged)


def _profile(profiles: ProfileSet, table: str, column: str | None) -> ColumnProfile | None:
    table_profile = profiles.tables.get(table)
    if table_profile is None or column is None:
        return None
    return table_profile.columns.get(column)


# Tables above this catalog row estimate are left out of the "All tables" scope.
LARGE_TABLE_ROWS = 10_000_000


def _table_rows(profiles: ProfileSet, table: Table) -> int | None:
    table_profile = profiles.tables.get(table.name)
    if table_profile is not None and not table_profile.profile_error:
        if table_profile.sample_truncated:
            return max(table_profile.sampled_rows, table.row_estimate or 0)
        return table_profile.sampled_rows
    return table.row_estimate


def _period_start(grain: str, label: Any) -> dt.date | None:
    """Parse a trend bucket label (``YYYY-MM`` month, ``YYYY-MM-DD`` week start/day)."""
    text = str(label or "").strip()
    try:
        if grain == "month":
            return dt.date(int(text[0:4]), int(text[5:7]), 1)
        parsed = dt.date.fromisoformat(text[:10])
        if grain == "week":
            return parsed - dt.timedelta(days=parsed.weekday())
        return parsed
    except (ValueError, IndexError):
        return None


def _period_end_exclusive(grain: str, start: dt.date) -> dt.date:
    if grain == "month":
        return dt.date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    if grain == "week":
        return start + dt.timedelta(days=7)
    return start + dt.timedelta(days=1)


def period_is_partial(
    grain: str,
    period_label: Any,
    *,
    today: dt.date | None = None,
    date_to_excl: str | dt.date | None = None,
) -> bool:
    """True only when the period is still running (contains ``today``) or is cut
    short by an exclusive ``date_to`` bound. A finished historical period is complete
    even if its last recorded row falls early in the period."""
    start = _period_start(grain or "month", period_label)
    if start is None:
        return False
    end_excl = _period_end_exclusive(grain or "month", start)
    today = today or dt.date.today()
    if start <= today < end_excl:
        return True
    if date_to_excl:
        try:
            cut = date_to_excl if isinstance(date_to_excl, dt.date) else dt.date.fromisoformat(str(date_to_excl)[:10])
        except ValueError:
            return False
        if start < cut < end_excl:
            return True
    return False


def _grain(
    profiles: ProfileSet, table: str, column: str | None, today: dt.date | None = None,
) -> tuple[str, bool]:
    """Choose month/week/day from the sampled date span.

    The final period is flagged partial only when it is the *current* calendar
    period (the latest row falls in the month/week/day containing ``today``);
    a completed historical month whose last row is on the 10th is not partial.
    """
    column_profile = _profile(profiles, table, column)
    if column_profile is None or not column_profile.date_min or not column_profile.date_max:
        return "month", False
    try:
        start = dt.datetime.fromisoformat(column_profile.date_min[:19])
        end = dt.datetime.fromisoformat(column_profile.date_max[:19])
    except ValueError:
        return "month", False
    span = (end - start).days
    grain = "month" if span >= 90 else "week" if span >= 14 else "day"
    return grain, period_is_partial(grain, end.date().isoformat(), today=today)


@dataclass
class _Fact:
    table: Table
    roles: dict[str, ColumnRole]
    score: float
    date_column: str | None
    date_table: str | None
    date_joins: tuple[JoinSpec, ...]
    parents: dict[str, _ParentPath]
    rows: int | None


def _name_tokens(name: str) -> set[str]:
    return set(normalize_name(name).split("_"))


def _score_fact(
    table: Table,
    table_roles: dict[str, ColumnRole],
    parents: dict[str, _ParentPath],
    roles: dict[str, dict[str, ColumnRole]],
    catalog: Catalog,
    rows: int | None,
) -> _Fact:
    score = 0.0
    date_column = _unambiguous_date_column(table_roles, table)
    date_table: str | None = table.name if date_column else None
    date_joins: tuple[JoinSpec, ...] = ()
    if date_column is None:
        # A line-item table usually takes its business date from its header (order -> order date).
        for parent_name, path in sorted(parents.items(), key=lambda item: len(item[1].joins)):
            if len(path.joins) != 1:
                continue
            parent = catalog.table(parent_name)
            parent_date = _unambiguous_date_column(roles.get(parent_name, {}), parent) if parent else None
            if parent_date and date_preference(parent_date) >= 1:
                date_column, date_table, date_joins = parent_date, parent_name, path.joins
                break
    if date_column:
        score += 3 if date_table == table.name else 2
    measures = [role for role in table_roles.values() if role.role in {"additive_measure", "quantity"}]
    if any(role.revenue_candidate for role in table_roles.values()):
        score += 3
    if _line_revenue_columns(table_roles):
        score += 3
    if measures:
        score += 1
    score += min(len(table.foreign_keys) or len(parents), 2)
    tokens = _name_tokens(table.name)
    if tokens & _FACT_NAME_TOKENS:
        score += 2
    if tokens & _NON_FACT_NAME_TOKENS:
        score -= 4
    if rows:
        score += 1 if rows >= 1_000 else 0.5 if rows >= 50 else 0
    if rows == 0:
        score -= 10
    return _Fact(table, table_roles, score, date_column, date_table, date_joins, parents, rows)


def _line_revenue_columns(table_roles: dict[str, ColumnRole]) -> tuple[str, str, str | None] | None:
    prices = [
        name for name, role in table_roles.items()
        if role.role == "unit_price" and "price" in _name_tokens(name)
    ]
    quantities = [name for name, role in table_roles.items() if role.role == "quantity"]
    if not prices or not quantities:
        return None
    discounts = [
        name for name, role in table_roles.items()
        if role.role == "rate" and "discount" in _name_tokens(name)
    ]
    return prices[0], quantities[0], (discounts[0] if discounts else None)


def _revenue_score(fact: _Fact, column: str) -> float:
    tokens = _name_tokens(column)
    bonus = 0.0
    if tokens & {"revenue", "sales", "sale"}:
        bonus += 2
    if tokens & {"total", "grand"}:
        bonus += 2
    if tokens & {"amount", "subtotal", "payment", "paid", "charge"}:
        bonus += 1
    if tokens & {"net"}:
        bonus += 0.5
    return fact.score + bonus


@dataclass
class _Dimension:
    table: str
    column: str
    joins: tuple[JoinSpec, ...]
    label: str
    score: float


def _dimension_candidates(
    fact: _Fact, roles: dict[str, dict[str, ColumnRole]], profiles: ProfileSet, catalog: Catalog,
) -> list[_Dimension]:
    candidates: list[_Dimension] = []
    sources = [(fact.table.name, ())] + [
        (name, path.joins) for name, path in fact.parents.items()
    ]
    for table_name, joins in sources:
        table_roles = roles.get(table_name, {})
        is_parent = table_name != fact.table.name
        parent_rows = _table_rows(profiles, catalog.table(table_name)) if is_parent and catalog.table(table_name) else None
        for column, role in table_roles.items():
            column_profile = _profile(profiles, table_name, column)
            distinct = column_profile.distinct_count if column_profile else 0
            if role.role in {"categorical", "status"} and role.confidence >= 0.80:
                score = 3.0 if not is_parent else 2.0
                label = humanize(column)
            elif role.role == "label" and is_parent and (parent_rows or 0) <= 50 and distinct >= 2:
                # A small lookup table's name column (Categories.CategoryName, Shippers.CompanyName).
                score = 3.0
                label = humanize(_singular(normalize_name(table_name).split("_")[-1]))
            else:
                continue
            if distinct < 2:
                continue
            tokens = _name_tokens(column) | (_name_tokens(table_name) if is_parent else set())
            if tokens & _DIMENSION_BONUS_TOKENS:
                score += 2
            if column_profile and column_profile.null_ratio > 0.3:
                score -= 2
            if distinct > 30:
                score -= 1
            score -= 0.5 * max(0, len(joins) - 1)
            candidates.append(_Dimension(table_name, column, joins, label, score))
    candidates.sort(key=lambda item: (-item.score, len(item.joins), item.table.casefold(), item.column.casefold()))
    unique: list[_Dimension] = []
    seen_labels: set[str] = set()
    for candidate in candidates:
        key = normalize_name(candidate.label).split("_")[-1]
        if key in seen_labels:
            continue
        seen_labels.add(key)
        unique.append(candidate)
    return unique


def _entity_identifier(fact: _Fact, roles: dict[str, dict[str, ColumnRole]], catalog: Catalog) -> tuple[str, str, tuple[JoinSpec, ...]] | None:
    """A customer-like reference column on the fact or its date header, for "Unique customers"."""
    sources = [(fact.table.name, ())]
    if fact.date_table and fact.date_table != fact.table.name:
        sources.append((fact.date_table, fact.date_joins))
    for table_name, joins in sources:
        table = catalog.table(table_name)
        if table is None:
            continue
        for column in table.columns:
            role = roles.get(table_name, {}).get(column.name)
            if role is None or role.role != "identifier" or column.primary_key_position:
                continue
            if _name_tokens(column.name) & _ENTITY_TOKENS:
                return table_name, column.name, joins
    return None


def classify_catalog_roles(catalog: Catalog, profiles: ProfileSet) -> dict[str, dict[str, ColumnRole]]:
    roles: dict[str, dict[str, ColumnRole]] = {}
    for table in catalog.tables:
        profile = profiles.tables.get(table.name)
        foreign_key_columns = {column for foreign_key in table.foreign_keys for column in foreign_key.columns}
        roles[table.name] = classify_table_roles(
            table.columns,
            profile.columns if profile else {},
            foreign_key_columns,
        )
    return roles


def build_metric_plan(
    catalog: Catalog,
    profiles: ProfileSet,
    *,
    relationships: tuple[Relationship, ...] | None = None,
    selected_table: str | None = None,
) -> MetricPlan:
    """Create schema-derived metrics and chart intents without generating SQL."""
    roles = classify_catalog_roles(catalog, profiles)

    warnings: list[str] = []
    relationship_edges = relationships if relationships is not None else declared_relationships(catalog)
    if catalog.truncated:
        warnings.append("Catalog table limit reached")
    # A table whose sample query failed (missing storage engine, revoked grant) is
    # listed by the catalog but cannot be read, so every metric on it would fail.
    unreadable = {
        name for name, profile in profiles.tables.items()
        if getattr(profile, "profile_error", False) and not getattr(profile, "budget_exceeded", False)
    }
    skipped_count = getattr(catalog, "skipped_tables", 0) + len(unreadable)
    if skipped_count:
        warnings.append(f"{skipped_count} table(s) could not be read and were skipped")

    if selected_table:
        analysis_tables = [table for table in catalog.tables if table.name == selected_table]
    else:
        # Views repeat their base tables (and can be slow); internal tables are noise.
        analysis_tables = [
            table for table in catalog.tables
            if table.kind != "view" and not table.name.casefold().startswith("sqlite_")
            and table.name not in unreadable
        ]
        # A table the profiler never reached (time budget) may be unreadable and has
        # only name evidence; when other tables were sampled, plan from those.
        sampled = [
            table for table in analysis_tables
            if (profile := profiles.tables.get(table.name)) is not None and profile.sampled_rows > 0
        ]
        if sampled and len(sampled) < len(analysis_tables):
            warnings.append(
                f"{len(analysis_tables) - len(sampled)} table(s) were not profiled in time and were left out"
            )
            analysis_tables = sampled
        # A live dashboard cannot aggregate tens of millions of rows within the query
        # budget, so every metric on such a table ends as budget_exceeded. Plan from the
        # smaller tables; a huge table can still be analysed by picking it in the table filter.
        manageable = [
            table for table in analysis_tables
            if table.row_estimate is None or table.row_estimate <= LARGE_TABLE_ROWS
        ]
        if manageable and len(manageable) < len(analysis_tables):
            warnings.append(
                f"{len(analysis_tables) - len(manageable)} very large table(s) (over "
                f"{LARGE_TABLE_ROWS // 1_000_000}M rows) were left out; pick one in the table filter to analyse it"
            )
            analysis_tables = manageable

    used_ids: set[str] = set()

    def unique_id(candidate: str) -> str:
        base = candidate[:80]
        result, index = base, 2
        while result in used_ids:
            result = f"{base}_{index}"
            index += 1
        used_ids.add(result)
        return result

    headline: list[MetricSpec] = []
    chart_metrics: list[MetricSpec] = []
    charts: list[ChartSpec] = []
    detail: list[MetricSpec] = []
    planned_keys: set[tuple[Any, ...]] = set()

    def metric_key(metric: MetricSpec) -> tuple[Any, ...]:
        return (
            metric.kind, metric.table, metric.measure, metric.factors, metric.discount_column,
            metric.status_column, metric.group_column, metric.dimension_table, metric.dimension,
        )

    def add(bucket: list[MetricSpec], metric: MetricSpec) -> MetricSpec | None:
        key = metric_key(metric)
        if key in planned_keys:
            return None
        planned_keys.add(key)
        used_ids.add(metric.id)
        bucket.append(metric)
        return metric

    if not analysis_tables:
        missing = MetricSpec(
            unique_id(f"row_count_{_slug(selected_table)}" if selected_table else "row_count_all"),
            "count", None, status="unavailable", reason="missing_table", tier="headline",
            label="Row count",
        )
        headline.extend([
            missing,
            MetricSpec(
                unique_id("revenue_total"), "sum", None, status="unavailable", reason="missing_table",
                prerequisites=("A transaction-like table must exist",), required_roles=("additive_measure",),
                semantic="revenue", tier="headline", value_format="currency",
            ),
            MetricSpec(
                unique_id("net_revenue"), "sum", None, status="unavailable", reason="missing_table",
                prerequisites=("A transaction-like table with delivered status must exist",),
                required_roles=("additive_measure", "status"), semantic="net_revenue",
                tier="headline", value_format="currency",
            ),
        ])
        return MetricPlan(
            catalog.version, ROLE_RULES_VERSION,
            _plan_hash(catalog, roles, relationship_edges, selected_table), roles,
            tuple(headline), (), tuple(dict.fromkeys(warnings)), relationship_edges,
        )

    if any(edge.source == "inferred" for edge in relationship_edges):
        warnings.append("Some planned joins use inferred relationships")

    facts: list[_Fact] = []
    for table in analysis_tables:
        parents = parent_paths(relationship_edges, table.name)
        facts.append(_score_fact(
            table, roles[table.name], parents, roles, catalog, _table_rows(profiles, table),
        ))
    facts.sort(key=lambda fact: (-fact.score, fact.table.name.casefold()))
    for fact in facts:
        dated = [
            name for name, role in fact.roles.items() if role.role == "date" and role.confidence >= 0.80
        ]
        if len(dated) > 1 and fact.date_column:
            warnings.append(
                f"{_table_title(fact.table.name)}: {len(dated)} date columns found; "
                f"{humanize(fact.date_column)} is used for trends and date filters"
            )

    # ---- Revenue: the best-scored candidate, never the alphabetically first one.
    revenue_choice: tuple[float, _Fact, str | None, tuple[str, str, str | None] | None] | None = None
    for fact in facts:
        if fact.rows == 0 or not (fact.date_column or _transaction_like(fact.roles) or fact.parents):
            continue
        for column, role in fact.roles.items():
            if role.role == "additive_measure" and role.revenue_candidate:
                candidate = (_revenue_score(fact, column), fact, column, None)
                if revenue_choice is None or candidate[0] > revenue_choice[0]:
                    revenue_choice = candidate
        line = _line_revenue_columns(fact.roles)
        if line:
            candidate = (fact.score + 0.5, fact, None, line)
            if revenue_choice is None or candidate[0] > revenue_choice[0]:
                revenue_choice = candidate

    primary: _Fact | None = revenue_choice[1] if revenue_choice else next(
        (fact for fact in facts if fact.rows != 0), facts[0] if facts else None,
    )

    revenue_metric: MetricSpec | None = None
    revenue_base: dict[str, Any] = {}
    if revenue_choice:
        _, fact, column, line = revenue_choice
        revenue_base = {
            "table": fact.table.name,
            "measure": column if column else (line[0] if line else None),
            "factors": (line[0], line[1]) if line else (),
            "discount_column": line[2] if line else None,
            "date_column": fact.date_column,
            "date_table": fact.date_table if fact.date_table != fact.table.name else None,
            "joins": fact.date_joins,
        }
        prerequisite = (
            "Line items with unit price and quantity" if line
            else "Transaction-like table and revenue-evidence measure"
        )
        revenue_metric = add(headline, MetricSpec(
            unique_id("revenue_total"), "sum", **revenue_base,
            prerequisites=(prerequisite,),
            required_roles=("additive_measure", "transaction_grain"), semantic="revenue",
            tier="headline", value_format="currency",
            measure_label="Revenue",
        ))
    elif analysis_tables:
        headline.append(MetricSpec(
            unique_id("revenue_total"), "sum", None,
            prerequisites=("Transaction-like table with a revenue-evidence measure",),
            required_roles=("additive_measure", "transaction_grain"),
            status="unavailable", reason="missing_role", semantic="revenue",
            tier="detail", value_format="currency",
        ))

    # ---- Headline KPIs around the primary fact.
    header_table: str | None = None
    if primary is not None:
        fact = primary
        is_line = bool(
            revenue_choice and revenue_choice[3]
            or _name_tokens(fact.table.name) & _LINE_TOKENS
        ) and fact.date_table not in {None, fact.table.name}
        header_table = fact.date_table if is_line else fact.table.name
        header = catalog.table(header_table) if header_table else None
        if header is not None:
            if header.name == fact.table.name:
                header_dates = {
                    "date_column": fact.date_column,
                    "date_table": fact.date_table if fact.date_table != fact.table.name else None,
                    "joins": fact.date_joins,
                }
            else:
                header_dates = {"date_column": fact.date_column}
            add(headline, MetricSpec(
                unique_id(f"row_count_{_slug(header.name)}"), "count", header.name,
                **header_dates, tier="headline",
                label=f"Total {_plural_title(header.name).casefold()}",
                prerequisites=("Table is present in the discovered catalog",),
                measure_label=_plural_title(header.name), value_format="integer", semantic="count",
            ))
        if revenue_metric is not None and revenue_choice:
            _, _, column, line = revenue_choice
            if is_line and fact.date_joins:
                group_column = fact.date_joins[0].from_columns[0]
                add(headline, MetricSpec(
                    unique_id("avg_order_value"), "avg_per_group", **revenue_base,
                    group_column=group_column, semantic="money", tier="headline",
                    label=f"Average {_singular(normalize_name(header_table or 'order').split('_')[-1])} value",
                    value_format="currency",
                ))
            elif column:
                add(headline, MetricSpec(
                    unique_id(f"avg_{_slug(fact.table.name)}_{_slug(column)}"), "avg", **revenue_base,
                    semantic="money", tier="headline",
                    label=f"Average {_singular(normalize_name(fact.table.name).split('_')[-1])} value",
                    value_format="currency",
                ))
        entity = _entity_identifier(fact, roles, catalog)
        if entity:
            entity_table, entity_column, entity_joins = entity
            entity_word = next(iter(sorted(_name_tokens(entity_column) & _ENTITY_TOKENS)), "entity")
            add(headline, MetricSpec(
                unique_id(f"distinct_{_slug(entity_table)}_{_slug(entity_column)}"), "distinct_count",
                entity_table, measure=entity_column,
                date_column=fact.date_column if entity_table == (fact.date_table or fact.table.name) else None,
                tier="headline", label=f"Unique {_plural(entity_word)}", value_format="integer",
                required_roles=("identifier",), semantic="count",
            ))
        # Net revenue only where a lifecycle status column exists on the revenue table or its header.
        if revenue_metric is not None:
            status_sources = [(fact.table.name, None)]
            if fact.date_table and fact.date_table != fact.table.name:
                status_sources.append((fact.date_table, fact.date_table))
            status_pick: tuple[float, str, str | None] | None = None
            for table_name, status_table in status_sources:
                for column, role in roles.get(table_name, {}).items():
                    if role.role != "status":
                        continue
                    column_profile = _profile(profiles, table_name, column)
                    ratio = column_profile.lifecycle_value_ratio if column_profile else 0.0
                    if status_pick is None or ratio > status_pick[0]:
                        status_pick = (ratio, column, status_table)
            if status_pick:
                add(headline, MetricSpec(
                    unique_id("net_revenue"), "sum", **revenue_base,
                    status_column=status_pick[1], status_table=status_pick[2],
                    status_values=DELIVERED_STATUS_VALUES,
                    prerequisites=("Revenue evidence and a configured delivered status",),
                    required_roles=("additive_measure", "status", "transaction_grain"),
                    semantic="net_revenue", tier="headline", value_format="currency",
                ))
            else:
                headline.append(MetricSpec(
                    unique_id("net_revenue"), "sum", revenue_base.get("table"),
                    measure=revenue_base.get("measure"),
                    prerequisites=("Revenue evidence and a configured delivered status",),
                    required_roles=("additive_measure", "status", "transaction_grain"),
                    status="unavailable", reason="missing_role", semantic="net_revenue",
                    tier="detail", value_format="currency",
                ))
        else:
            headline.append(MetricSpec(
                unique_id("net_revenue"), "sum", None,
                prerequisites=("Revenue evidence and a configured delivered status",),
                required_roles=("additive_measure", "status", "transaction_grain"),
                status="unavailable", reason="missing_role", semantic="net_revenue",
                tier="detail", value_format="currency",
            ))
        # Units and other main measures on the primary fact and its header table.
        extra_sources = [(fact.table.name, fact.roles, {
            "date_column": fact.date_column,
            "date_table": fact.date_table if fact.date_table != fact.table.name else None,
            "joins": fact.date_joins,
        })]
        if header_table and header_table != fact.table.name:
            extra_sources.append((header_table, roles.get(header_table, {}), {"date_column": fact.date_column}))
        extras = [
            (table_name, column, role, dates)
            for table_name, table_roles, dates in extra_sources
            for column, role in table_roles.items()
        ]
        for table_name, column, role, dates in extras:
            if len([item for item in headline if item.tier == "headline"]) >= MAX_HEADLINE_METRICS - 1:
                break
            if revenue_metric is not None and role.revenue_candidate:
                continue  # a second revenue column would duplicate the revenue card
            if role.role == "quantity" or (
                role.role == "additive_measure" and role.confidence >= 0.80
                and column != revenue_base.get("measure")
                and (role.measure_kind in {"money", "count"} or revenue_metric is None)
            ):
                is_money = role.measure_kind == "money"
                add(headline, MetricSpec(
                    unique_id(f"sum_{_slug(table_name)}_{_slug(column)}"), "sum", table_name,
                    measure=column, **dates, tier="headline",
                    label=("Units sold" if role.role == "quantity" and revenue_metric else f"Total {humanize(column).casefold()}"),
                    required_roles=("additive_measure",),
                    semantic="money" if is_money else "count" if role.measure_kind == "count" else "neutral",
                    value_format="currency" if is_money else "number",
                ))
        # Without revenue, a second fact table's size is a useful headline too.
        if revenue_metric is None:
            for other in facts[1:3]:
                if other.rows == 0 or other.score < 3:
                    continue
                add(headline, MetricSpec(
                    unique_id(f"row_count_{_slug(other.table.name)}"), "count", other.table.name,
                    date_column=other.date_column if other.date_table == other.table.name else None,
                    tier="headline", label=f"Total {_plural_title(other.table.name).casefold()}",
                    prerequisites=("Table is present in the discovered catalog",),
                    value_format="integer", semantic="count",
                ))

    # ---- Charts: trends first, then breakdowns along many-to-one joins only.
    def add_chart(metric: MetricSpec, partial: bool = False) -> None:
        if len(charts) >= MAX_CHARTS:
            return
        added = add(chart_metrics, metric)
        if added is None:
            return
        charts.append(ChartSpec(
            added.id, added.kind, added.table, measure=added.measure,
            date_column=added.date_column, dimension=added.dimension,
            dimension_table=added.dimension_table, joins=added.joins,
            partial_last_period=partial,
        ))

    def trend(fact: _Fact, base: dict[str, Any] | None, label: str, semantic: str, value_format: str) -> None:
        if not fact.date_column:
            return
        date_table = fact.date_table or fact.table.name
        grain, partial = _grain(profiles, date_table, fact.date_column)
        payload = dict(base) if base else {
            "table": fact.table.name, "measure": None, "date_column": fact.date_column,
            "date_table": fact.date_table if fact.date_table != fact.table.name else None,
            "joins": fact.date_joins,
        }
        add_chart(MetricSpec(
            unique_id(f"trend_{_slug(fact.table.name)}_{_slug(payload.get('measure') or 'rows')}"),
            "trend", **payload, grain=grain, semantic=semantic, value_format=value_format,
            label=f"{label} by {grain}", measure_label=label,
            required_roles=("date",),
        ), partial)

    def breakdown(fact: _Fact, base: dict[str, Any] | None, dimension: _Dimension, label: str,
                  semantic: str, value_format: str) -> None:
        payload = dict(base) if base else {
            "table": fact.table.name, "measure": None, "date_column": fact.date_column,
            "date_table": fact.date_table if fact.date_table != fact.table.name else None,
            "joins": fact.date_joins,
        }
        joins = _merge_joins(payload.pop("joins", ()), dimension.joins)
        suffix = f"{_slug(dimension.table)}_{_slug(dimension.column)}" if dimension.table != fact.table.name else _slug(dimension.column)
        add_chart(MetricSpec(
            unique_id(f"breakdown_{_slug(fact.table.name)}_{suffix}_{_slug(payload.get('measure') or 'rows')}"),
            "breakdown", **payload, joins=joins, dimension=dimension.column,
            dimension_table=dimension.table if dimension.table != fact.table.name else None,
            semantic=semantic, value_format=value_format,
            label=f"{label} by {dimension.label.casefold()}", measure_label=label,
            dimension_label=dimension.label,
            required_roles=("categorical",) + (("relationship",) if dimension.joins else ()),
        ))

    if primary is not None:
        primary_dims = _dimension_candidates(primary, roles, profiles, catalog)
        if revenue_metric is not None:
            revenue_payload = {
                key: value for key, value in revenue_base.items()
            }
            trend(primary, revenue_payload, "Revenue", "revenue", "currency")
            header_fact = next((fact for fact in facts if fact.table.name == header_table), None)
            if header_fact is not None and header_fact.date_column:
                trend(header_fact, None, _plural_title(header_fact.table.name), "count", "integer")
            for dimension in primary_dims[:4]:
                breakdown(primary, revenue_payload, dimension, "Revenue", "revenue", "currency")
            if header_fact is not None and header_fact is not primary:
                for dimension in _dimension_candidates(header_fact, roles, profiles, catalog)[:1]:
                    breakdown(header_fact, None, dimension, _plural_title(header_fact.table.name), "count", "integer")
        else:
            trend(primary, None, _plural_title(primary.table.name), "count", "integer")
            main_measure = next((
                column for column, role in primary.roles.items()
                if role.role in {"additive_measure", "quantity"} and role.confidence >= 0.80
            ), None)
            measure_payload = None
            if main_measure:
                measure_payload = {
                    "table": primary.table.name, "measure": main_measure,
                    "date_column": primary.date_column,
                    "date_table": primary.date_table if primary.date_table != primary.table.name else None,
                    "joins": primary.date_joins,
                }
                trend(primary, measure_payload, f"Total {humanize(main_measure).casefold()}", "neutral", "number")
            for dimension in primary_dims[:3]:
                breakdown(primary, None, dimension, _plural_title(primary.table.name), "count", "integer")
            if measure_payload:
                for dimension in primary_dims[:1]:
                    breakdown(primary, measure_payload, dimension, f"Total {humanize(main_measure).casefold()}", "neutral", "number")
        for other in facts:
            if len(charts) >= MAX_CHARTS:
                break
            if other is primary or other.table.name == header_table or other.rows == 0 or other.score < 3:
                continue
            trend(other, None, _plural_title(other.table.name), "count", "integer")
            for dimension in _dimension_candidates(other, roles, profiles, catalog)[:1]:
                breakdown(other, None, dimension, _plural_title(other.table.name), "count", "integer")

    # ---- Detail metrics: everything else worth listing, capped.
    for fact in facts:
        table = fact.table
        slug = _slug(table.name)
        own_date = fact.date_column if fact.date_table == table.name else None
        date_payload = {
            "date_column": fact.date_column,
            "date_table": fact.date_table if fact.date_table != table.name else None,
            "joins": fact.date_joins,
        }
        add(detail, MetricSpec(
            unique_id(f"row_count_{slug}"), "count", table.name, date_column=own_date,
            prerequisites=("Table is present in the discovered catalog",),
            label=f"Rows in {_table_title(table.name)}", value_format="integer", semantic="count",
        ))
        measures = [
            name for name, role in fact.roles.items()
            if role.role in {"additive_measure", "quantity"} and role.confidence >= 0.80
        ]
        for measure in measures[:3]:
            role = fact.roles[measure]
            is_money = role.measure_kind == "money"
            add(detail, MetricSpec(
                unique_id(f"sum_{slug}_{_slug(measure)}"), "sum", table.name, measure=measure,
                **date_payload, required_roles=("additive_measure",),
                semantic="money" if is_money else "count" if role.measure_kind == "count" else "neutral",
                label=f"Total {humanize(measure).casefold()}" + (f" ({_table_title(table.name)})" if len(facts) > 1 else ""),
                value_format="currency" if is_money else "number",
            ))
        averages = [
            name for name, role in fact.roles.items()
            if role.role in {"rate", "unit_price"} or (role.role == "attribute" and role.measure_kind == "average")
        ]
        for measure in averages[:2]:
            role = fact.roles[measure]
            add(detail, MetricSpec(
                unique_id(f"avg_{slug}_{_slug(measure)}"), "avg", table.name, measure=measure,
                **date_payload, required_roles=(role.role,),
                semantic="rate" if role.role == "rate" else "money" if role.role == "unit_price" else "neutral",
                label=f"Average {humanize(measure).casefold()}",
                value_format="percent" if role.role == "rate" else "currency" if role.role == "unit_price" else "number",
            ))
        references = [
            column.name for column in table.columns
            if fact.roles.get(column.name) is not None
            and fact.roles[column.name].role == "identifier"
            and not column.primary_key_position
        ]
        for identifier in references[:2]:
            add(detail, MetricSpec(
                unique_id(f"distinct_{slug}_{_slug(identifier)}"), "distinct_count", table.name,
                measure=identifier, date_column=own_date, required_roles=("identifier",),
                label=f"Unique {humanize(identifier).casefold()}", value_format="integer", semantic="count",
            ))
        if len(detail) >= MAX_DETAIL_METRICS:
            warnings.append("Detail metric limit reached; headline KPIs and charts are unaffected")
            break

    metrics = tuple(headline + chart_metrics + detail)
    return MetricPlan(
        catalog_version=catalog.version,
        role_rules_version=ROLE_RULES_VERSION,
        plan_hash=_plan_hash(catalog, roles, relationship_edges, selected_table),
        roles=roles,
        metrics=metrics,
        charts=tuple(charts),
        warnings=tuple(dict.fromkeys(warnings)),
        relationships=relationship_edges,
    )
