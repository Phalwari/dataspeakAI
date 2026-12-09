"""KPI cards print one readable value; trend/breakdown series stay in charts.

Regression for the Insights page showing "[object Object], ..." and
unrounded floats such as 429.70166666 on Mongo connections.
"""

import time
from types import SimpleNamespace

from services.insights import runner
from services.insights.mongo import MongoMetricResult, MongoMetricSpec, MongoPlan
from services.insights.planner import MetricSpec
from services.insights.sql_compiler import MetricResult

SERIES = [{"category": "a", "value": 3}, {"category": "b", "value": 5}]


def _run_mongo(monkeypatch, specs, values):
    def fake_execute(_collection, metric, **_kwargs):
        return MongoMetricResult(metric.id, "available", None, values[metric.id])

    monkeypatch.setattr(runner, "execute_mongo_metric", fake_execute)
    catalog = SimpleNamespace(collections=(), version="v-test")
    plan = MongoPlan(plan_hash="h", metrics=tuple(specs), warnings=())
    prepared = runner.PreparedMongoPlan(catalog, plan, time.monotonic() + 30)
    return runner.execute_prepared_mongo_plan({"events": object()}, prepared)


def test_mongo_kpi_values_are_rounded_and_series_are_not_card_values(monkeypatch):
    specs = [
        MongoMetricSpec(id="avg_latency", kind="avg", collection="events", measure="latency_ms"),
        MongoMetricSpec(id="count_events", kind="count", collection="events"),
        MongoMetricSpec(id="revenue_total", kind="sum", collection="events", measure="amount", semantic="revenue"),
        MongoMetricSpec(id="trend_latency", kind="trend", collection="events", measure="latency_ms", date_path="ts"),
        MongoMetricSpec(id="breakdown_org", kind="breakdown", collection="events", measure="latency_ms", dimension="org_id"),
    ]
    values = {
        "avg_latency": 429.7016666666667,
        "count_events": 250,
        "revenue_total": 1234.5,
        "trend_latency": SERIES,
        "breakdown_org": SERIES,
    }
    result = _run_mongo(monkeypatch, specs, values)
    metrics = {item["id"]: item for item in result["key_metrics"]}

    assert metrics["avg_latency"]["value"] == "429.7"
    assert metrics["count_events"]["value"] == "250"
    assert metrics["revenue_total"]["value"] == "$1,234.50"
    # Series belong to charts only; they never become KPI cards.
    assert "trend_latency" not in metrics and "breakdown_org" not in metrics
    assert {chart["id"] for chart in result["charts"]} == {"trend_latency", "breakdown_org"}
    charts = {chart["id"]: chart for chart in result["charts"]}
    assert charts["breakdown_org"]["dimension"] == "org_id"
    assert charts["breakdown_org"]["table"] == "events"
    assert [point["name"] for point in charts["trend_latency"]["data"]] == ["a", "b"]
    assert all(isinstance(item["value"], (str, type(None))) for item in result["key_metrics"])


def test_sql_kpi_payload_carries_kind_and_never_prints_a_series():
    scalar = runner._metric_payload(
        MetricSpec(id="avg_amount", kind="avg", table="orders", measure="amount"),
        MetricResult("avg_amount", "avg", "available", None, 16.266666666666666),
    )
    series = runner._metric_payload(
        MetricSpec(id="trend_amount", kind="trend", table="orders", measure="amount"),
        MetricResult("trend_amount", "trend", "available", None, SERIES),
    )
    assert scalar["kind"] == "avg" and scalar["value"] == "16.27"
    assert series["kind"] == "trend" and series["value"] is None
