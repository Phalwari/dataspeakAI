"""Dashboard-quality regressions for the Insights planner (planner v3).

Each test builds a small SQLite file in tmp that mirrors a real schema family
(Northwind-style PascalCase, snake_case SaaS) and checks the dashboard a user
would see: a few correct headline KPIs, real charts, and no double counting.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
import time
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine

from services.insights.mongo import (
    MongoMetricSpec, build_mongo_plan, compile_mongo_metric, discover_mongo_catalog,
)
from services.insights.planner import MetricSpec, build_metric_plan
from services.insights.roles import classify_column, normalize_name
from services.insights.catalog import Column
from services.insights.profiling import ColumnProfile
from services.insights.runner import execute_prepared_sql_plan, prepare_sql_plan
from services.insights.sql_compiler import CompiledMetric, execute_metric
from services import db_pipeline_service as pipeline


def _northwind_like(path) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE Categories (CategoryID INTEGER PRIMARY KEY, CategoryName TEXT, Description TEXT);
        CREATE TABLE Customers (CustomerID TEXT PRIMARY KEY, CompanyName TEXT, Country TEXT, Phone TEXT);
        CREATE TABLE Shippers (ShipperID INTEGER PRIMARY KEY, CompanyName TEXT);
        CREATE TABLE Products (
            ProductID INTEGER PRIMARY KEY, ProductName TEXT,
            CategoryID INTEGER REFERENCES Categories(CategoryID),
            UnitPrice NUMERIC, UnitsInStock INTEGER, ReorderLevel INTEGER
        );
        CREATE TABLE Orders (
            OrderID INTEGER PRIMARY KEY,
            CustomerID TEXT REFERENCES Customers(CustomerID),
            ShipVia INTEGER REFERENCES Shippers(ShipperID),
            OrderDate DATETIME, RequiredDate DATETIME, ShippedDate DATETIME,
            Freight NUMERIC, ShipCountry TEXT
        );
        CREATE TABLE "Order Details" (
            OrderID INTEGER REFERENCES Orders(OrderID),
            ProductID INTEGER REFERENCES Products(ProductID),
            UnitPrice NUMERIC, Quantity INTEGER, Discount REAL
        );
        CREATE VIEW "Order Subtotals" AS
            SELECT OrderID, SUM(UnitPrice * Quantity * (1 - Discount)) AS Subtotal
            FROM "Order Details" GROUP BY OrderID;
        """
    )
    con.executemany("INSERT INTO Categories VALUES (?, ?, ?)", [
        (1, "Beverages", "Soft drinks"), (2, "Condiments", "Sauces"), (3, "Seafood", "Fish"),
    ])
    countries = ["USA", "Germany", "France", "Brazil"]
    con.executemany("INSERT INTO Customers VALUES (?, ?, ?, ?)", [
        (f"C{index:03d}", f"Company {index}", countries[index % 4], f"+1 555 010 {index:04d}")
        for index in range(40)
    ])
    con.executemany("INSERT INTO Shippers VALUES (?, ?)", [(1, "Speedy"), (2, "United"), (3, "Federal")])
    con.executemany("INSERT INTO Products VALUES (?, ?, ?, ?, ?, ?)", [
        (index, f"Product {index}", (index % 3) + 1, 10 + index, 5 * index, index % 4)
        for index in range(1, 13)
    ])
    start = dt.date(2025, 1, 1)
    orders, details = [], []
    for order_id in range(1, 241):
        day = start + dt.timedelta(days=(order_id * 2) % 330)
        orders.append((
            order_id, f"C{order_id % 40:03d}", (order_id % 3) + 1,
            day.isoformat(), (day + dt.timedelta(days=14)).isoformat(),
            (day + dt.timedelta(days=3)).isoformat(), 5.0 + order_id % 7, countries[order_id % 4],
        ))
        for line in range(1 + order_id % 3):
            product = (order_id + line) % 12 + 1
            details.append((order_id, product, 10 + product, 1 + (order_id + line) % 5, 0.05 if line == 1 else 0.0))
    con.executemany("INSERT INTO Orders VALUES (?, ?, ?, ?, ?, ?, ?, ?)", orders)
    con.executemany('INSERT INTO "Order Details" VALUES (?, ?, ?, ?, ?)', details)
    con.commit()
    con.close()


def _run(path, **kwargs):
    engine = create_engine(f"sqlite:///{path}")
    with engine.connect() as connection:
        prepared = prepare_sql_plan(connection, selected_table=kwargs.pop("selected_table", None))
        result = execute_prepared_sql_plan(connection, prepared, **kwargs)
    engine.dispose()
    return prepared, result


def _scalar(path, sql):
    con = sqlite3.connect(path)
    try:
        return con.execute(sql).fetchone()[0]
    finally:
        con.close()


def test_camel_case_names_are_split_into_words():
    assert normalize_name("UnitPrice") == "unit_price"
    assert normalize_name("orderDate") == "order_date"
    assert normalize_name("HTTPStatusCode") == "http_status_code"
    assert normalize_name("Order Details") == "order_details"


@pytest.mark.parametrize(("name", "declared", "profile", "role", "extra"), [
    ("UnitPrice", "NUMERIC", ColumnProfile(10, 0, 0, 8, 0.8, 1.0, 0.0), "unit_price", None),
    ("UnitsInStock", "INTEGER", ColumnProfile(10, 0, 0, 8, 0.8, 1.0, 0.0), "quantity", None),
    ("Freight", "NUMERIC", ColumnProfile(10, 0, 0, 9, 0.9, 1.0, 0.0), "additive_measure", "not_revenue"),
    ("sales_rep_id", "INTEGER", ColumnProfile(10, 0, 0, 4, 0.4, 1.0, 0.0), "identifier", None),
    ("total", "NUMERIC", ColumnProfile(10, 0, 0, 9, 0.9, 1.0, 0.0), "additive_measure", "revenue"),
    ("total_orders", "INTEGER", ColumnProfile(10, 0, 0, 9, 0.9, 1.0, 0.0), "additive_measure", "not_revenue"),
    ("rate_type", "TEXT", ColumnProfile(10, 0, 0, 3, 0.3, 0.0, 0.0), "categorical", None),
    ("zip_code", "INTEGER", ColumnProfile(10, 0, 0, 9, 0.9, 1.0, 0.0), "attribute", None),
    ("rating", "REAL", ColumnProfile(10, 0, 0, 5, 0.5, 1.0, 0.0), "attribute", None),
    ("temperature_reading", "REAL", ColumnProfile(10, 0, 0, 10, 1.0, 1.0, 0.0), "attribute", None),
    ("weight_kg", "REAL", ColumnProfile(10, 0, 0, 10, 1.0, 1.0, 0.0), "additive_measure", "not_revenue"),
    # "total" is a modifier: a match count is not revenue, TotalDue is.
    ("total_matches", "INTEGER", ColumnProfile(10, 0, 0, 9, 0.9, 1.0, 0.0), "additive_measure", "not_revenue"),
    ("TotalDue", "NUMERIC", ColumnProfile(10, 0, 0, 9, 0.9, 1.0, 0.0), "additive_measure", "revenue"),
    # No sampled values (profiling budget reached): names alone must not create sums.
    ("taxId", "INT", ColumnProfile(0, 0, 0, 0, 0.0, 0.0, 0.0), "identifier", None),
    ("id", "INT", ColumnProfile(0, 0, 0, 0, 0.0, 0.0, 0.0), "identifier", None),
    ("status", "INT", ColumnProfile(0, 0, 0, 0, 0.0, 0.0, 0.0), "attribute", None),
    ("browserExists", "TINYINT", ColumnProfile(0, 0, 0, 0, 0.0, 0.0, 0.0), "attribute", None),
])
def test_role_rules_for_real_world_column_names(name, declared, profile, role, extra):
    result = classify_column(Column(name, declared, True), profile)
    assert result.role == role
    if extra == "revenue":
        assert result.revenue_candidate
    elif extra == "not_revenue":
        assert not result.revenue_candidate


def test_glued_lifecycle_date_names_rank_below_event_dates():
    from services.insights.roles import date_preference
    assert date_preference("lastupdated") == 0
    assert date_preference("datemodified") == 0
    assert date_preference("released") == 2
    assert date_preference("createdAt") == 2


def test_tables_that_cannot_be_read_get_no_metrics(tmp_path):
    from services.insights.profiling import ProfileSet, TableProfile
    path = tmp_path / "two_tables.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE sales (id INTEGER PRIMARY KEY, amount NUMERIC, created_at TEXT)")
        db.execute("CREATE TABLE broken (id INTEGER PRIMARY KEY, amount NUMERIC)")
        db.executemany("INSERT INTO sales (amount, created_at) VALUES (?, ?)", [(10, "2025-01-05"), (20, "2025-02-05")])
    engine = create_engine(f"sqlite:///{path}")
    with engine.connect() as connection:
        prepared = prepare_sql_plan(connection, time_budget_seconds=30)
    # The catalog lists `broken`, but its sample query failed (missing storage engine, revoked grant).
    tables = dict(prepared.profiles.tables)
    tables["broken"] = TableProfile(0, False, {}, profile_error=True)
    profiles = ProfileSet(prepared.profiles.catalog_version, prepared.profiles.sample_size, tables, ())
    plan = build_metric_plan(prepared.catalog, profiles)
    assert not any(metric.table == "broken" for metric in plan.metrics)
    assert any("1 table(s) could not be read" in warning for warning in plan.warnings)
    # A table the profiler never reached (time budget) is left out while sampled tables exist:
    # names alone picked unreadable tables on remote databases.
    tables["broken"] = TableProfile(0, False, {}, profile_error=True, budget_exceeded=True)
    plan = build_metric_plan(prepared.catalog, ProfileSet(prepared.profiles.catalog_version, prepared.profiles.sample_size, tables, ()))
    assert not any(metric.table == "broken" for metric in plan.metrics)
    assert any("not profiled in time" in warning for warning in plan.warnings)
    # ...but when nothing was sampled, it is still planned from names alone.
    only_unsampled = {name: TableProfile(0, False, {}, profile_error=True, budget_exceeded=True) for name in tables}
    plan = build_metric_plan(prepared.catalog, ProfileSet(prepared.profiles.catalog_version, prepared.profiles.sample_size, only_unsampled, ()))
    assert any(metric.table == "broken" for metric in plan.metrics)


def test_catalog_reads_columns_from_information_schema_when_reflection_is_refused(monkeypatch):
    from services.insights import catalog as catalog_module
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        connection.exec_driver_sql("CREATE TABLE orders (id INTEGER PRIMARY KEY, total NUMERIC)")
        inspector_type = type(catalog_module.inspect(connection))

        def refused(*args, **kwargs):
            raise PermissionError("permission denied for table pg_collation")

        monkeypatch.setattr(inspector_type, "get_multi_columns", refused)
        monkeypatch.setattr(inspector_type, "get_columns", refused)
        monkeypatch.setattr(catalog_module, "_information_schema_columns", lambda bind, dialect, schema, names: {
            "orders": [{"name": "id", "type": "INTEGER", "nullable": False}, {"name": "total", "type": "NUMERIC", "nullable": True}],
        })
        catalog = catalog_module.discover_sql_catalog(connection)
    orders = catalog.table("orders")
    assert orders is not None and [column.name for column in orders.columns] == ["id", "total"]
    assert orders.primary_key == ("id",) and catalog.skipped_tables == 0


def test_business_date_outranks_required_and_shipped_dates(tmp_path):
    path = tmp_path / "northwind_like.db"
    _northwind_like(path)
    prepared, _ = _run(path)
    revenue = next(metric for metric in prepared.plan.metrics if metric.id == "revenue_total")
    assert revenue.date_column == "OrderDate" and revenue.date_table == "Orders"


def test_northwind_like_schema_gets_revenue_orders_trend_and_breakdowns(tmp_path):
    path = tmp_path / "northwind_like.db"
    _northwind_like(path)
    prepared, result = _run(path)
    metrics = {metric["id"]: metric for metric in result["key_metrics"]}
    headline = [metric for metric in result["key_metrics"] if metric["tier"] == "headline"]

    # A small set of headline cards, all with real values.
    assert 3 <= len(headline) <= 8
    assert all(metric["status"] in {"available", "zero"} for metric in headline)
    expected_revenue = _scalar(
        path, 'SELECT SUM(UnitPrice * Quantity * (1 - COALESCE(Discount, 0))) FROM "Order Details"',
    )
    assert metrics["revenue_total"]["raw_value"] == pytest.approx(expected_revenue)
    assert metrics["revenue_total"]["format"] == "currency"
    orders = next(metric for metric in headline if metric["label"] == "Total orders")
    assert orders["raw_value"] == 240
    aov = metrics["avg_order_value"]
    assert aov["raw_value"] == pytest.approx(expected_revenue / 240)
    customers = next(metric for metric in headline if metric["label"] == "Unique customers")
    assert customers["raw_value"] == 40

    # Views repeat base tables: no metric is planned on one in "all tables" scope.
    assert all(metric["table"] != "Order Subtotals" for metric in result["key_metrics"])
    assert not any("budget" in warning for warning in result["data_quality"]["warnings"])

    charts = {chart["id"]: chart for chart in result["charts"]}
    trends = [chart for chart in result["charts"] if chart["type"] == "line"]
    breakdowns = [chart for chart in result["charts"] if chart["type"] == "bar"]
    assert trends and len(breakdowns) >= 2
    for chart in trends:
        names = [point["name"] for point in chart["data"]]
        assert names == sorted(names) and chart["grain"] == "month"
    revenue_trend = next(chart for chart in trends if chart["semantic"] == "revenue")
    assert sum(point["value"] for point in revenue_trend["data"]) == pytest.approx(expected_revenue)

    by_category = next(
        chart for chart in breakdowns
        if chart["semantic"] == "revenue" and chart["dimension_table"] == "Categories"
    )
    # Many-to-one joins only: the category split adds back up to total revenue (no fan-out).
    assert sum(point["value"] for point in by_category["data"]) == pytest.approx(expected_revenue)
    assert by_category["dimension"] == "CategoryName" and by_category["table"] == "Order Details"
    assert by_category["x_label"] == "Category"
    for chart in charts.values():
        assert chart["table"] and chart["format"] in {"currency", "integer", "number"}

    # Identifier columns are never summed or averaged.
    for metric in prepared.plan.metrics:
        if metric.kind in {"sum", "avg"} and metric.measure and not metric.factors and metric.table:
            role = prepared.plan.roles[metric.table].get(metric.measure)
            assert role is None or role.role != "identifier"


def test_date_filter_and_parent_table_filter_apply_to_line_revenue(tmp_path):
    path = tmp_path / "northwind_like.db"
    _northwind_like(path)
    _, result = _run(path, date_from="2025-03-01", date_to_excl="2025-04-01")
    metrics = {metric["id"]: metric for metric in result["key_metrics"]}
    expected = _scalar(path, (
        'SELECT SUM(d.UnitPrice * d.Quantity * (1 - COALESCE(d.Discount, 0))) FROM "Order Details" d '
        "JOIN Orders o ON o.OrderID = d.OrderID "
        "WHERE o.OrderDate >= '2025-03-01' AND o.OrderDate < '2025-04-01'"
    ))
    assert metrics["revenue_total"]["raw_value"] == pytest.approx(expected)

    _, filtered = _run(path, filter_column="Categories.CategoryName", filter_value="Seafood")
    revenue = next(metric for metric in filtered["key_metrics"] if metric["id"] == "revenue_total")
    expected_seafood = _scalar(path, (
        'SELECT SUM(d.UnitPrice * d.Quantity * (1 - COALESCE(d.Discount, 0))) FROM "Order Details" d '
        "JOIN Products p ON p.ProductID = d.ProductID JOIN Categories c ON c.CategoryID = p.CategoryID "
        "WHERE c.CategoryName = 'Seafood'"
    ))
    assert revenue["raw_value"] == pytest.approx(expected_seafood)
    # A metric that cannot reach the filtered table is hidden, not shown unfiltered.
    unreachable = [m for m in filtered["key_metrics"] if m["reason"] == "filter_not_applicable"]
    assert all(m["value"] is None for m in unreachable)


def _snake_case_saas(path) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE customers (id INTEGER PRIMARY KEY, segment TEXT, region TEXT);
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id),
            sales_rep_id INTEGER, total NUMERIC, discount_amount NUMERIC,
            status TEXT, created_at TEXT, updated_at TEXT
        );
        CREATE TABLE order_items (
            id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id),
            sku TEXT, unit_price NUMERIC, quantity INTEGER
        );
        CREATE TABLE expenses (id INTEGER PRIMARY KEY, amount NUMERIC, category TEXT, spent_on TEXT);
        """
    )
    con.executemany("INSERT INTO customers VALUES (?, ?, ?)", [
        (index, ["SMB", "Enterprise", "Mid"][index % 3], ["EMEA", "AMER"][index % 2]) for index in range(1, 21)
    ])
    statuses = ["delivered", "paid", "cancelled", "delivered"]
    rows, items = [], []
    for order_id in range(1, 121):
        created = dt.date(2025, 1, 1) + dt.timedelta(days=order_id * 2)
        rows.append((
            order_id, order_id % 20 + 1, order_id % 4 + 100, 50 + order_id, order_id % 3,
            statuses[order_id % 4], created.isoformat(), (created + dt.timedelta(days=40)).isoformat(),
        ))
        for line in range(3):  # several items per order: the classic fan-out trap
            items.append((order_id * 10 + line, order_id, f"SKU-{line}", 5 + line, 1 + line))
    con.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    con.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?, ?)", items)
    con.executemany("INSERT INTO expenses VALUES (?, ?, ?, ?)", [
        (index, 10_000, "rent", (dt.date(2025, 1, 1) + dt.timedelta(days=index)).isoformat())
        for index in range(1, 30)
    ])
    con.commit()
    con.close()


def test_snake_case_schema_picks_order_total_not_expenses_and_never_fans_out(tmp_path):
    path = tmp_path / "saas.db"
    _snake_case_saas(path)
    prepared, result = _run(path)
    metrics = {metric["id"]: metric for metric in result["key_metrics"]}
    revenue = next(metric for metric in prepared.plan.metrics if metric.id == "revenue_total")
    assert (revenue.table, revenue.measure) == ("orders", "total")
    assert revenue.date_column == "created_at"
    assert metrics["revenue_total"]["raw_value"] == _scalar(path, "SELECT SUM(total) FROM orders")
    assert metrics["net_revenue"]["raw_value"] == _scalar(
        path, "SELECT SUM(total) FROM orders WHERE status = 'delivered'",
    )
    assert prepared.plan.roles["orders"]["sales_rep_id"].role == "identifier"
    assert not any(
        metric.measure == "sales_rep_id" and metric.kind in {"sum", "avg"}
        for metric in prepared.plan.metrics
    )
    total = _scalar(path, "SELECT SUM(total) FROM orders")
    for chart in result["charts"]:
        if chart["semantic"] == "revenue" and chart["type"] == "bar":
            assert sum(point["value"] for point in chart["data"]) == pytest.approx(total)
            assert chart["table"] == "orders"  # never re-aggregated from order_items


def test_unknown_table_and_filter_column_are_rejected_before_queries(isolated_db, tmp_path, monkeypatch):
    import models
    from services import db_pool, db_utils

    path = tmp_path / "saas.db"
    _snake_case_saas(path)
    engine = create_engine(f"sqlite:///{path}")
    tenant = models.Tenant(name="Scope tenant")
    isolated_db.add(tenant)
    isolated_db.flush()
    source = models.DatabaseConnection(
        tenant_id=tenant.id, name="Scope", db_type="sqlite",
        database="offline-placeholder", connection_string="offline-placeholder",
    )
    isolated_db.add(source)
    isolated_db.flush()
    monkeypatch.setenv("INSIGHTS_PLANNER", "v2")
    monkeypatch.setattr(db_utils, "get_connection_url", lambda _connection: engine.url)
    monkeypatch.setattr(db_pool, "get_engine", lambda _url: engine)
    monkeypatch.setattr(pipeline, "cache_get", lambda key: None)
    monkeypatch.setattr(pipeline, "cache_set", lambda *args, **kwargs: None)
    service = pipeline.DatabasePipelineService()
    with pytest.raises(pipeline.InvalidInsightScope):
        service.run_db_pipeline(
            db=isolated_db, connection_id=source.id, tenant_id=tenant.id, selected_table="nope",
        )
    with pytest.raises(pipeline.InvalidInsightScope):
        service.run_db_pipeline(
            db=isolated_db, connection_id=source.id, tenant_id=tenant.id,
            filter_column="orders.not_a_column", filter_value="x",
        )
    with pytest.raises(pipeline.InsightConnectionNotFound):
        service.run_db_pipeline(db=isolated_db, connection_id=999_999, tenant_id=tenant.id)
    # "All Tables" from the page means no table filter.
    result = service.run_db_pipeline(
        db=isolated_db, connection_id=source.id, tenant_id=tenant.id, selected_table="All Tables",
    )
    assert result["selected_table"] == "All Tables" and result["status"] == "success"
    assert result["dimension_filters"] and all("." in item["column"] for item in result["dimension_filters"])
    assert "anomalies" not in result
    engine.dispose()


def test_partial_results_are_not_cached_for_a_day(isolated_db, tmp_path, monkeypatch):
    import models
    from services import db_pool, db_utils
    from services.insights import runner

    path = tmp_path / "saas.db"
    _snake_case_saas(path)
    engine = create_engine(f"sqlite:///{path}")
    tenant = models.Tenant(name="Partial tenant")
    isolated_db.add(tenant)
    isolated_db.flush()
    source = models.DatabaseConnection(
        tenant_id=tenant.id, name="Partial", db_type="sqlite",
        database="offline-placeholder", connection_string="offline-placeholder",
    )
    isolated_db.add(source)
    isolated_db.commit()
    ttls = []
    monkeypatch.setenv("INSIGHTS_PLANNER", "v2")
    monkeypatch.setattr(db_utils, "get_connection_url", lambda _connection: engine.url)
    monkeypatch.setattr(db_pool, "get_engine", lambda _url: engine)
    monkeypatch.setattr(pipeline, "cache_get", lambda key: None)
    monkeypatch.setattr(pipeline, "cache_set", lambda key, value, ttl_seconds=None, **_: ttls.append(ttl_seconds))
    original = runner.execute_prepared_sql_plan

    def budget_hit(*args, **kwargs):
        result = original(*args, **kwargs)
        for metric in result["key_metrics"]:
            if metric["tier"] == "headline":
                metric.update(status="unavailable", reason="budget_exceeded", value=None, raw_value=None)
                break
        return result

    monkeypatch.setattr(runner, "execute_prepared_sql_plan", budget_hit)
    result = pipeline.DatabasePipelineService().run_db_pipeline(
        db=isolated_db, connection_id=source.id, tenant_id=tenant.id,
    )
    assert result["status"] == "partial"
    assert ttls and all(ttl == pipeline.PARTIAL_RESULT_TTL_SECONDS for ttl in ttls)
    isolated_db.refresh(source)
    assert source.insights_cache is None  # never written to the durable cache
    engine.dispose()


class _FailingSecondQuery:
    """A Postgres-like connection whose second statement fails."""

    def __init__(self):
        self.dialect = SimpleNamespace(name="postgresql")
        self.statements = []
        self.savepoints = []

    def begin_nested(self):
        savepoint = SimpleNamespace(committed=False, rolled_back=False)
        savepoint.commit = lambda: setattr(savepoint, "committed", True)
        savepoint.rollback = lambda: setattr(savepoint, "rolled_back", True)
        self.savepoints.append(savepoint)
        return savepoint

    def execute(self, statement, params=None):
        sql = str(statement)
        self.statements.append(sql)
        if sql.startswith("SET LOCAL"):
            return []
        if "boom" in sql:
            raise RuntimeError("relation does not exist")
        return [SimpleNamespace(_mapping={"value": 7})]


def test_failed_query_rolls_back_its_savepoint_so_later_metrics_still_run():
    connection = _FailingSecondQuery()
    deadline = time.monotonic() + 30
    first = execute_metric(connection, CompiledMetric("a", "count", "SELECT 1 AS value", {}, dialect="postgresql"), deadline=deadline)
    second = execute_metric(connection, CompiledMetric("b", "count", "SELECT boom", {}, dialect="postgresql"), deadline=deadline)
    third = execute_metric(connection, CompiledMetric("c", "count", "SELECT 3 AS value", {}, dialect="postgresql"), deadline=deadline)
    assert first.status == "available" and third.status == "available"
    assert second.status == "error" and second.reason == "query_failed"
    assert [savepoint.rolled_back for savepoint in connection.savepoints] == [False, True, False]
    assert any(sql.startswith("SET LOCAL statement_timeout") for sql in connection.statements)


class _MongoCollection:
    def __init__(self, documents):
        self.documents = documents

    def find(self, query, projection):
        documents = self.documents

        class Cursor(list):
            def limit(self, size):
                return Cursor(self[:size])

            def max_time_ms(self, _ms):
                return self

        return Cursor(documents)


class _MongoDatabase:
    name = "fixture"

    def __init__(self, collections):
        self.collections = collections

    def list_collection_names(self):
        return list(self.collections)

    def __getitem__(self, name):
        return self.collections[name]


def test_mongo_ids_are_not_summed_dates_are_ranked_and_revenue_is_planned_once():
    orders = [
        {
            "_id": index, "customerId": index % 7, "zip_code": 54000 + index, "totalAmount": 10.5 * index,
            "status": ["delivered", "pending"][index % 2], "channel": ["web", "store"][index % 2],
            "createdAt": f"2025-0{1 + index % 6}-1{index % 9}T10:00:00Z",
            "updatedAt": f"2025-0{1 + index % 6}-2{index % 9}T10:00:00Z",
        }
        for index in range(1, 30)
    ]
    refunds = [{"_id": index, "amount": 3.0, "createdAt": "2025-02-01T00:00:00Z", "order_ref": index} for index in range(5)]
    catalog = discover_mongo_catalog(_MongoDatabase({
        "orders": _MongoCollection(orders), "refunds": _MongoCollection(refunds),
    }))
    plan = build_mongo_plan(catalog)
    assert not any(metric.measure in {"customerId", "zip_code"} and metric.kind in {"sum", "avg"} for metric in plan.metrics)
    revenue = [metric for metric in plan.metrics if metric.id == "revenue_total"]
    assert len(revenue) == 1 and revenue[0].collection == "orders" and revenue[0].measure == "totalAmount"
    assert revenue[0].date_path == "createdAt"
    assert sum(1 for metric in plan.metrics if metric.kind in {"trend", "breakdown"}) <= 8
    trend = next(metric for metric in plan.metrics if metric.kind == "trend")
    _, pipeline_stages, status, _ = compile_mongo_metric(trend)
    assert status == "available"
    stage_names = [next(iter(stage)) for stage in pipeline_stages]
    assert stage_names.index("$sort") < stage_names.index("$limit")
    assert {"$match": {"_id": {"$ne": None}}} in pipeline_stages


def test_mongo_count_ignores_an_array_date_unless_dates_are_filtered_and_trend_names_the_array():
    # Restaurants keep their inspection dates in grades[]: counting restaurants needs no unwind.
    count = MongoMetricSpec("document_count_restaurants", "count", "restaurants", date_path="grades[].date", date_types=("date",))
    match, stages, status, reason = compile_mongo_metric(count)
    assert (status, reason, stages) == ("available", None, None) and match == {}
    _, _, status, reason = compile_mongo_metric(count, date_from="2014-01-01", date_to_excl="2015-01-01")
    assert (status, reason) == ("unavailable", "unsupported_array_shape")

    restaurants = [
        {"_id": i, "borough": ["Queens", "Bronx"][i % 2],
         "grades": [{"date": dt.datetime(2014, 1 + i % 12, 1), "grade": "A", "score": i}]}
        for i in range(40)
    ]
    plan = build_mongo_plan(discover_mongo_catalog(_MongoDatabase({"restaurants": _MongoCollection(restaurants)})))
    headline = next(m for m in plan.metrics if m.id == "document_count_restaurants")
    assert compile_mongo_metric(headline)[2] == "available"
    trend = next(m for m in plan.metrics if m.kind == "trend" and m.aggregation_kind == "count")
    assert trend.label == "Grades by month"


def test_preview_rejects_operator_keys_unknown_columns_and_caps_rows(tmp_path, monkeypatch):
    from services.database_connection_service import DatabaseConnectionService
    import schemas

    monkeypatch.setenv("ENVIRONMENT", "test")
    path = tmp_path / "northwind_like.db"
    _northwind_like(path)
    ok = DatabaseConnectionService.preview_table(
        "sqlite", database=str(path), table_name="Order Details", limit=5_000,
        filter_dict={"ProductID": 3},
    )
    assert "error" not in ok and len(ok["rows"]) <= 500
    assert all(row["ProductID"] == 3 for row in ok["rows"])
    bad_column = DatabaseConnectionService.preview_table(
        "sqlite", database=str(path), table_name="Orders", filter_dict={"NotAColumn": 1},
    )
    assert bad_column["status"] == 400
    injected = DatabaseConnectionService.preview_table(
        "mongodb", connection_string="mongodb://127.0.0.1:1/x", table_name="orders",
        filter_dict={"$where": "sleep(1000)"},
    )
    assert injected["status"] == 400
    with pytest.raises(Exception):
        schemas.TablePreviewRequest(table_name="Orders", limit=10_000)


def test_tables_too_large_to_aggregate_live_are_left_out_of_all_tables(tmp_path):
    import dataclasses
    from services.insights import planner as planner_module
    path = tmp_path / "huge.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE sales (id INTEGER PRIMARY KEY, amount NUMERIC, created_at TEXT)")
        db.execute("CREATE TABLE readings (id INTEGER PRIMARY KEY, amount NUMERIC, created_at TEXT)")
        for table in ("sales", "readings"):
            db.executemany(
                f"INSERT INTO {table} (amount, created_at) VALUES (?, ?)",
                [(10, "2025-01-05"), (20, "2025-02-05")],
            )
    engine = create_engine(f"sqlite:///{path}")
    with engine.connect() as connection:
        prepared = prepare_sql_plan(connection, time_budget_seconds=30)
    huge = planner_module.LARGE_TABLE_ROWS + 1
    tables = tuple(
        dataclasses.replace(table, row_estimate=huge) if table.name == "readings" else table
        for table in prepared.catalog.tables
    )
    catalog = dataclasses.replace(prepared.catalog, tables=tables)
    plan = build_metric_plan(catalog, prepared.profiles)
    assert not any(metric.table == "readings" for metric in plan.metrics)
    assert any("very large table(s)" in warning for warning in plan.warnings)
    # Selecting the huge table explicitly still analyses it.
    plan = build_metric_plan(catalog, prepared.profiles, selected_table="readings")
    assert any(metric.table == "readings" for metric in plan.metrics)


def test_plain_totals_do_not_join_the_table_that_holds_the_date(tmp_path):
    from services.insights.sql_compiler import compile_metric
    path = tmp_path / "lines.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, order_date TEXT)")
        db.execute(
            "CREATE TABLE order_items (id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id), "
            "quantity INTEGER, unit_price NUMERIC)"
        )
        db.executemany("INSERT INTO orders (order_date) VALUES (?)", [("2025-01-05",), ("2025-02-05",)])
        db.executemany(
            "INSERT INTO order_items (order_id, quantity, unit_price) VALUES (?, ?, ?)",
            [(1, 2, 5), (2, 1, 7)],
        )
    engine = create_engine(f"sqlite:///{path}")
    with engine.connect() as connection:
        prepared = prepare_sql_plan(connection, time_budget_seconds=30)
    joined = [
        metric for metric in prepared.plan.metrics
        if metric.table == "order_items" and metric.date_table == "orders" and metric.kind in {"count", "sum"}
        and metric.status == "available"
    ]
    assert joined, "expected a line-item total dated through orders"
    metric = joined[0]
    assert " JOIN " not in compile_metric(metric, prepared.catalog).sql
    filtered = compile_metric(metric, prepared.catalog, date_from="2025-01-01", date_to_excl="2025-02-01")
    assert " JOIN " in filtered.sql


def test_mongo_ratings_are_averaged_and_nested_fields_keep_their_parent_in_the_label():
    movies = [
        {
            "_id": i, "genre": ["Drama", "Comedy"][i % 2], "runtime": 90 + i,
            "imdb": {"rating": 5 + i % 4, "votes": 100 * (i % 6)},
            "tomatoes": {"viewer": {"rating": 3 + i % 2}},
            "released": dt.datetime(2014, 1 + i % 12, 1),
        }
        for i in range(40)
    ]
    plan = build_mongo_plan(discover_mongo_catalog(_MongoDatabase({"movies": _MongoCollection(movies)})))
    summed = {metric.measure for metric in plan.metrics if metric.kind == "sum"}
    assert not summed & {"imdb.rating", "tomatoes.viewer.rating", "runtime"}
    assert "imdb.votes" in summed
    labels = [metric.label for metric in plan.metrics if metric.kind in {"sum", "avg"} and metric.label]
    assert "Average imdb rating" in labels and "Average viewer rating" in labels
    assert len(labels) == len(set(labels))
