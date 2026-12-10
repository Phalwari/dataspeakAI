"""Read-only quality gate for the Insights planner on the bundled sample databases.

Usage (from backend/):
    venv/Scripts/python.exe scripts/insights_smoke.py [--verbose] [path.db ...]

For every SQLite file it runs the full V2 planner (catalog -> profiles -> roles ->
plan -> SQL) on a read-only connection and checks that the dashboard is usable:

* no headline KPI is unavailable or failed;
* at least one trend and two breakdown charts where the data allows them;
* no identifier column is ever summed or averaged;
* the whole run finishes inside the 30 s budget.

It exits non-zero when any gate fails. No file is written and no row value is
printed except the chart/KPI aggregates the dashboard itself would show.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from sqlalchemy import create_engine  # noqa: E402

from services.insights.runner import execute_prepared_sql_plan, prepare_sql_plan  # noqa: E402

DEFAULT_DATABASES = (
    "data/sqlite_dbs/northwind.db",
    "chinook_test.db",
    "data/sqlite_dbs/ce_testbed/cloudpulse_billing.db",
    "data/sqlite_dbs/ce_testbed/medvista_clinical_ops.db",
    "data/sqlite_dbs/ce_testbed/northstar_ops.db",
)
BUDGET_SECONDS = 30.0


def _read_only_engine(path: Path):
    uri = f"file:{path.as_posix()}?mode=ro"
    return create_engine("sqlite://", creator=lambda: __import__("sqlite3").connect(uri, uri=True))


def check(path: Path, verbose: bool) -> list[str]:
    failures: list[str] = []
    engine = _read_only_engine(path)
    started = time.monotonic()
    with engine.connect() as connection:
        prepared = prepare_sql_plan(connection, time_budget_seconds=BUDGET_SECONDS)
        prepared_at = time.monotonic() - started
        result = execute_prepared_sql_plan(connection, prepared)
    engine.dispose()
    elapsed = time.monotonic() - started
    metrics = result["key_metrics"]
    headline = [metric for metric in metrics if metric.get("tier") == "headline"]
    charts = result["charts"]
    trends = [chart for chart in charts if chart["type"] == "line"]
    breakdowns = [chart for chart in charts if chart["type"] == "bar"]
    plan = prepared.plan

    print(f"\n== {path.name}: {elapsed:.1f}s (planning {prepared_at:.1f}s), "
          f"{len(headline)} headline / {len(metrics)} metrics, {len(charts)} charts")
    for metric in headline:
        print(f"   KPI  {metric['label']:<34} {str(metric['value']):>18}  [{metric['status']}]")
    for chart in charts:
        points = chart["data"]
        preview = ", ".join(f"{point['name']}={point['value']}" for point in points[:3])
        print(f"   CHART {chart['title']:<44} {len(points):>3} pts  {preview[:70]}")
    for chart in result["data_quality"].get("unavailable_charts", []):
        print(f"   (chart unavailable) {chart['title']}: {chart['reason']}")
    if verbose:
        for warning in result["data_quality"]["warnings"]:
            print(f"   warn: {warning}")
        for metric in metrics:
            if metric.get("tier") != "headline":
                print(f"   detail {metric['label']:<40} {str(metric['value']):>16} [{metric['status']}]")

    if elapsed > BUDGET_SECONDS + 2:
        failures.append(f"run took {elapsed:.1f}s")
    for metric in headline:
        if metric["status"] not in {"available", "zero"}:
            failures.append(f"headline KPI '{metric['label']}' is {metric['status']} ({metric['reason']})")
    if not headline:
        failures.append("no headline KPIs")
    has_dates = any(
        role.role == "date" for table_roles in plan.roles.values() for role in table_roles.values()
    )
    single_period = any(
        chart.get("reason") == "too_few_periods"
        for chart in result["data_quality"].get("unavailable_charts", [])
    )
    if has_dates and not trends and not single_period:
        failures.append("no trend chart although a date column exists")
    for chart in trends:
        names = [point["name"] for point in chart["data"]]
        if names != sorted(names, key=lambda value: str(value)):
            failures.append(f"trend '{chart['title']}' is not in period order")
    has_dimensions = any(
        role.role in {"categorical", "status", "label"}
        for table_roles in plan.roles.values() for role in table_roles.values()
    )
    if has_dimensions and len(breakdowns) < 2:
        failures.append(f"only {len(breakdowns)} breakdown chart(s)")
    for metric in plan.metrics:
        if metric.kind in {"sum", "avg"} and metric.measure and not metric.factors and metric.table:
            role = plan.roles.get(metric.table, {}).get(metric.measure)
            if role is not None and role.role == "identifier":
                failures.append(f"identifier {metric.table}.{metric.measure} is aggregated")
    for failure in failures:
        print(f"   FAIL {failure}")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("databases", nargs="*")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    os.chdir(BACKEND)
    paths = [Path(item) for item in (args.databases or DEFAULT_DATABASES)]
    failed = 0
    for path in paths:
        if not path.exists():
            print(f"skip {path}: not found")
            continue
        failed += bool(check(path.resolve(), args.verbose))
    print(f"\n{len(paths) - failed}/{len(paths)} databases passed the dashboard gates")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
