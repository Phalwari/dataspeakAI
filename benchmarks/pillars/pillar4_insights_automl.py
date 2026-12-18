"""Pillar 4: Deterministic Insights V2, CSV Analytics & AutoML Reconciliation / Audit Trap #3."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
import os
import sqlite3
import sys
import time
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Sequence, Tuple
from unittest.mock import patch

import numpy as np
import pandas as pd

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from schemas import TrainingSpecification  # noqa: E402
from services.automl_service import (  # noqa: E402
    _is_identifier_or_noise_column,
    detect_problem_type,
    partition_dataset,
    run_automl_pipeline,
)

from benchmarks.models import AuditTrapResult, CaseResult, PillarResult  # noqa: E402

DEFAULT_SHOWCASE_CSVS: Tuple[Path, ...] = (
    _REPO_ROOT / "backend" / "scripts" / "ce_demo_data" / "showcase_csvs" / "clinic_appointment_noshows.csv",
    _REPO_ROOT / "backend" / "scripts" / "ce_demo_data" / "showcase_csvs" / "retail_subscription_churn.csv",
    _REPO_ROOT / "backend" / "scripts" / "ce_demo_data" / "showcase_csvs" / "saas_expansion_pipeline.csv",
)

AUDIT_TRAP_3_NAME = "Dashboard Totals vs. Raw Database Totals"


def generate_large_reconciliation_csv(dest: Path, rows: int = 55_000) -> Dict[str, float]:
    """Write a deterministic large CSV (>50k rows) and return full-dataset revenue ground truth."""
    if rows < 20:
        raise ValueError(f"rows must be >= 20, got {rows}")

    dest_path = Path(dest)
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(42)
    ids = np.arange(1, rows + 1, dtype=np.int64)
    target = rng.integers(0, 2, size=rows, dtype=np.int64)
    revenue = np.round(100.0 + rng.uniform(0.0, 500.0, size=rows) + target * 25.0, 2)
    derived_target_copy = np.round(target * 100.0 + rng.uniform(0.0, 0.5, size=rows), 4)

    df = pd.DataFrame(
        {
            "id": ids,
            "revenue": revenue,
            "derived_target_copy": derived_target_copy,
            "target": target,
        }
    )
    df.to_csv(dest_path, index=False)

    return {
        "row_count": float(len(df)),
        "total_revenue": float(df["revenue"].sum()),
        "mean_revenue": float(df["revenue"].mean()),
    }


def _run_async(coro: Any) -> Any:
    """Execute an async coroutine safely whether or not an event loop is already running."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


class _DatasetQueryStub:
    """Minimal query stub returning a single Dataset object for get_quick_stats."""

    def __init__(self, dataset: Any) -> None:
        self._dataset = dataset

    def filter(self, *_args: Any, **_kwargs: Any) -> "_DatasetQueryStub":
        return self

    def first(self) -> Any:
        return self._dataset


class _DatasetSessionStub:
    """Minimal read-only Session stub scoped to one Dataset for router invocation."""

    def __init__(self, dataset: Any) -> None:
        self._dataset = dataset

    def query(self, *_args: Any, **_kwargs: Any) -> _DatasetQueryStub:
        return _DatasetQueryStub(self._dataset)


def _approx_equal(actual: float, expected: float, *, abs_tol: float = 1e-4, rel_tol: float = 1e-6) -> bool:
    return abs(actual - expected) <= max(abs_tol, rel_tol * abs(expected))


def _expected_kpi_value(df: pd.DataFrame, kpi: Dict[str, Any]) -> Optional[float]:
    col = kpi.get("column")
    if not col or col not in df.columns:
        return None
    series = df[col].dropna()
    if series.empty:
        return None
    agg = str(kpi.get("aggregation") or "sum").strip().lower()
    if agg == "sum":
        val = float(series.sum())
    elif agg in {"avg", "mean", "average"}:
        val = float(series.mean())
    elif agg == "count":
        val = float(len(series))
    elif agg == "max":
        val = float(series.max())
    elif agg == "min":
        val = float(series.min())
    else:
        return None
    if kpi.get("format") == "percent" and agg != "count" and series.between(0, 1).all():
        val *= 100.0
    return val


def _reconcile_csv_dataset(
    csv_path: Path,
    *,
    dataset_id: int,
) -> Tuple[CaseResult, int, int, List[Dict[str, Any]]]:
    """Run get_quick_stats on a CSV and reconcile every KPI & numeric profile stat against pandas."""
    from routers import file_insights

    started = time.perf_counter()
    df = pd.read_csv(csv_path)
    resolved_path = csv_path.resolve()

    dataset_stub = SimpleNamespace(
        id=dataset_id,
        tenant_id=999_001,
        file_path=str(resolved_path),
        file_type="csv",
    )
    user_stub = SimpleNamespace(id=999_001, tenant_id=999_001)
    db_stub = _DatasetSessionStub(dataset_stub)

    with (
        patch.dict(os.environ, {"REDIS_URL": ""}),
        patch("routers.file_insights.cache_get", return_value=None),
        patch("routers.file_insights.cache_set", return_value=None),
    ):
        quick_stats = _run_async(
            file_insights.get_quick_stats(
                file_id=str(dataset_id),
                template_type=None,
                current_user=user_stub,
                db=db_stub,
            )
        )

    latency_s = round(time.perf_counter() - started, 4)
    checks_total = 0
    checks_matched = 0
    mismatches: List[Dict[str, Any]] = []

    df_stats = quick_stats.get("df_stats") or {}
    checks_total += 1
    if df_stats.get("total_rows") == len(df) and df_stats.get("is_sampled") is False:
        checks_matched += 1
    else:
        mismatches.append(
            {
                "source": csv_path.name,
                "metric": "df_stats.total_rows",
                "expected": {"total_rows": len(df), "is_sampled": False},
                "actual": {
                    "total_rows": df_stats.get("total_rows"),
                    "is_sampled": df_stats.get("is_sampled"),
                },
            }
        )

    for kpi in quick_stats.get("key_metrics") or []:
        if not isinstance(kpi, dict):
            continue
        expected_val = _expected_kpi_value(df, kpi)
        if expected_val is None:
            continue
        checks_total += 1
        actual_raw = kpi.get("raw_value")
        prov = kpi.get("provenance") or {}
        full_eval_ok = (
            kpi.get("is_sampled") is False
            and prov.get("total_rows_evaluated") == len(df)
        )
        if (
            actual_raw is not None
            and full_eval_ok
            and _approx_equal(float(actual_raw), expected_val)
        ):
            checks_matched += 1
        else:
            mismatches.append(
                {
                    "source": csv_path.name,
                    "metric": f"kpi.{kpi.get('column')}.{kpi.get('aggregation')}",
                    "expected": expected_val,
                    "actual": actual_raw,
                    "is_sampled": kpi.get("is_sampled"),
                    "rows_evaluated": prov.get("total_rows_evaluated"),
                }
            )

    profile_cols = (quick_stats.get("profile") or {}).get("columns") or {}
    for col, col_info in profile_cols.items():
        if not isinstance(col_info, dict) or col_info.get("type") != "numeric" or col not in df.columns:
            continue
        clean = df[col].dropna()
        if clean.empty:
            continue
        expected_sum = round(float(clean.sum()), 4)
        expected_mean = round(float(clean.mean()), 4)
        checks_total += 2
        if col_info.get("sum") is not None and _approx_equal(float(col_info["sum"]), expected_sum):
            checks_matched += 1
        else:
            mismatches.append(
                {
                    "source": csv_path.name,
                    "metric": f"profile.{col}.sum",
                    "expected": expected_sum,
                    "actual": col_info.get("sum"),
                }
            )
        if col_info.get("mean") is not None and _approx_equal(float(col_info["mean"]), expected_mean):
            checks_matched += 1
        else:
            mismatches.append(
                {
                    "source": csv_path.name,
                    "metric": f"profile.{col}.mean",
                    "expected": expected_mean,
                    "actual": col_info.get("mean"),
                }
            )

    passed = len(mismatches) == 0 and checks_total > 0
    case = CaseResult(
        case_id=f"P4-CSV-{csv_path.stem}",
        pillar=4,
        question=f"Reconcile full-dataset quick-stats KPIs & profile for {csv_path.name} ({len(df)} rows)",
        actual_answer=f"{checks_matched}/{checks_total} checks matched (rows={df_stats.get('total_rows')}, is_sampled={df_stats.get('is_sampled')})",
        expected_answer=f"100% parity across {len(df)} rows with is_sampled=False",
        passed=passed,
        latency_s=latency_s,
        failure_reason=None if passed else f"csv_kpi_mismatch:{mismatches[0]['metric']}",
        metadata={
            "kind": "csv_reconciliation",
            "dataset": csv_path.name,
            "rows": len(df),
            "checks_total": checks_total,
            "checks_matched": checks_matched,
            "mismatches": mismatches,
        },
    )
    return case, checks_total, checks_matched, mismatches


def _verify_automl_leakage_and_split(large_csv_path: Path) -> Tuple[CaseResult, bool, Dict[str, Any]]:
    """Run leak-free AutoML detection, training, and partitioning on the 55k boundary CSV."""
    from routers import file_insights

    started = time.perf_counter()
    df = pd.read_csv(large_csv_path)
    train_df = df.sample(5000, random_state=42) if len(df) > 5000 else df

    problem_info = detect_problem_type(train_df, target_column="target")
    selected_features = list(problem_info.get("feature_columns") or [])
    id_excluded_by_detector = (
        "id" not in selected_features and _is_identifier_or_noise_column("id", train_df["id"])
    )

    spec = TrainingSpecification(test_size=0.2, random_state=42)
    ml_res = run_automl_pipeline(train_df, problem_info, spec=spec)

    excluded_cols = {
        str(item.get("column"))
        for item in (ml_res.get("excluded_leaky_columns") or [])
        if isinstance(item, dict) and item.get("column")
    }
    derived_excluded = "derived_target_copy" in excluded_cols

    best_model = ml_res.get("best_model") or {}
    importances = best_model.get("feature_importances") or {}
    leaky_in_importances = any(col in importances for col in ("id", "derived_target_copy"))

    train_size = int(ml_res.get("train_size") or 0)
    test_size = int(ml_res.get("test_size") or 0)
    split_sizes_ok = train_size > 0 and test_size > 0 and (train_size + test_size == len(train_df))
    holdout_scope_ok = (
        bool(best_model)
        and best_model.get("evaluation_scope") == "final_holdout"
        and best_model.get("cv_score") is not None
        and best_model.get("test_score") is not None
    )

    # Confirm zero train/test index overlap in partition_dataset directly.
    clean_features = [c for c in selected_features if c not in {"id", "derived_target_copy"}]
    partition = partition_dataset(
        train_df,
        clean_features,
        target_column="target",
        spec=spec,
        problem_type=problem_info.get("problem_type"),
    )
    train_idx = set(partition["train_df"].index.tolist())
    test_idx = set(partition["test_df"].index.tolist()) if partition.get("test_df") is not None else set()
    disjoint_split = len(train_idx) > 0 and len(test_idx) > 0 and train_idx.isdisjoint(test_idx)

    pipeline_ok = "error" not in ml_res and bool(best_model)
    hygiene_ok = (
        pipeline_ok
        and id_excluded_by_detector
        and derived_excluded
        and not leaky_in_importances
        and split_sizes_ok
        and holdout_scope_ok
        and disjoint_split
    )
    ml_leakage_detected = not hygiene_ok

    reasons: List[str] = []
    if not pipeline_ok:
        reasons.append(f"pipeline_error:{ml_res.get('error')}")
    if not id_excluded_by_detector:
        reasons.append("id_not_excluded")
    if not derived_excluded:
        reasons.append("derived_target_copy_not_excluded")
    if leaky_in_importances:
        reasons.append("leaky_column_in_feature_importances")
    if not split_sizes_ok or not disjoint_split:
        reasons.append("invalid_train_test_split")
    if not holdout_scope_ok:
        reasons.append("missing_holdout_evaluation")

    latency_s = round(time.perf_counter() - started, 4)
    details = {
        "id_excluded_by_detector": id_excluded_by_detector,
        "excluded_leaky_columns": sorted(excluded_cols),
        "selected_features": selected_features,
        "train_size": train_size,
        "test_size": test_size,
        "split_strategy": ml_res.get("split_strategy"),
        "disjoint_split": disjoint_split,
        "best_model": best_model.get("model"),
        "cv_score": best_model.get("cv_score"),
        "test_score": best_model.get("test_score"),
        "evaluation_scope": best_model.get("evaluation_scope"),
    }

    case = CaseResult(
        case_id="P4-AUTOML-LEAKAGE",
        pillar=4,
        question="Verify AutoML excludes id and derived_target_copy and enforces leak-free train/test split",
        actual_answer=(
            f"excluded={sorted(excluded_cols)}, train={train_size}, test={test_size}, "
            f"split={ml_res.get('split_strategy')}, disjoint={disjoint_split}"
        ),
        expected_answer="id & derived_target_copy excluded; disjoint train/test split with holdout evaluation",
        passed=hygiene_ok,
        latency_s=latency_s,
        failure_reason=None if hygiene_ok else ";".join(reasons),
        metadata={"kind": "automl_leakage", **details},
    )
    return case, ml_leakage_detected, details


def _direct_sqlite_metric_value(
    sqlite_path: Path,
    metric: Dict[str, Any],
) -> Optional[float]:
    """Run an independent read-only SQLite SUM/COUNT/AVG query for a headline metric."""
    kind = str(metric.get("kind") or "").lower()
    semantic = str(metric.get("semantic") or "").lower()
    table = metric.get("table")
    measure = metric.get("measure")
    if not table or semantic == "net_revenue" or kind not in {"count", "sum", "avg", "distinct_count"}:
        return None

    uri = f"file:{sqlite_path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=15.0)
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if table not in tables:
            return None

        quoted_table = '"' + str(table).replace('"', '""') + '"'
        if kind == "count":
            val = conn.execute(f"SELECT COUNT(*) FROM {quoted_table}").fetchone()[0]
            return float(val or 0)

        if not measure:
            return None
        table_cols = {
            row[1]
            for row in conn.execute(f"PRAGMA table_info({quoted_table})").fetchall()
        }
        if measure not in table_cols:
            return None
        quoted_measure = '"' + str(measure).replace('"', '""') + '"'

        if kind == "distinct_count":
            val = conn.execute(
                f"SELECT COUNT(DISTINCT {quoted_measure}) FROM {quoted_table}"
            ).fetchone()[0]
            return float(val or 0)

        if kind == "avg":
            val = conn.execute(f"SELECT AVG({quoted_measure}) FROM {quoted_table}").fetchone()[0]
            return float(val) if val is not None else 0.0

        # kind == "sum"
        metric_id = str(metric.get("id") or "")
        if (
            metric_id.startswith("revenue_total")
            and "price" in str(measure).lower()
            and "quantity" in table_cols
        ):
            discount_expr = (
                ' * (1 - COALESCE("discount", 0))' if "discount" in table_cols else ""
            )
            sql = f'SELECT COALESCE(SUM({quoted_measure} * "quantity"{discount_expr}), 0) FROM {quoted_table}'
        else:
            sql = f"SELECT COALESCE(SUM({quoted_measure}), 0) FROM {quoted_table}"
        val = conn.execute(sql).fetchone()[0]
        return float(val or 0.0)
    finally:
        conn.close()


def _reconcile_db_insights(
    ws: Any,
    *,
    deterministic_no_llm: bool,
) -> Tuple[List[CaseResult], int, int, List[Dict[str, Any]], int]:
    """Run generate_database_insights on seeded SQLite connections and reconcile against direct SQL."""
    if ws is None:
        return [], 0, 0, [], 0

    conns_map = getattr(ws, "conns_by_tenant_and_name", None) or {}
    session_factory = getattr(ws, "session_factory", None)
    if not conns_map or session_factory is None:
        return [], 0, 0, [], 0

    import models
    from routers import insights

    tenants_by_id: Dict[int, str] = {}
    for slug, tenant in (getattr(ws, "tenants_by_slug", None) or {}).items():
        tenants_by_id[int(tenant.id)] = str(slug)
    users_map = getattr(ws, "users_by_tenant_and_email", None) or {}

    cases: List[CaseResult] = []
    checks_total = 0
    checks_matched = 0
    mismatches: List[Dict[str, Any]] = []
    connections_checked = 0

    def _no_llm(*_args: Any, **_kwargs: Any) -> Dict[str, Any]:
        raise RuntimeError("deterministic_no_llm")

    llm_ctx = (
        patch("services.db_pipeline_service._run_bounded_ai_synthesis", side_effect=_no_llm)
        if deterministic_no_llm
        else nullcontext()
    )

    with llm_ctx:
        for (tenant_id, conn_name), conn_obj in sorted(conns_map.items(), key=lambda kv: (kv[0][0], kv[0][1])):
            if str(conn_name).startswith("bird_"):
                continue
            if not getattr(conn_obj, "is_active", True):
                continue
            if str(getattr(conn_obj, "db_type", "") or "").lower() != "sqlite":
                continue
            raw_db_path = getattr(conn_obj, "database", None)
            if not raw_db_path:
                continue
            sqlite_path = Path(str(raw_db_path)).resolve()
            if not sqlite_path.is_file():
                continue

            started = time.perf_counter()
            tenant_slug = tenants_by_id.get(int(tenant_id), f"tenant_{tenant_id}")
            user_obj = next(
                (u for (uid_tid, _email), u in users_map.items() if int(uid_tid) == int(tenant_id)),
                None,
            )

            with session_factory() as db:
                db_conn = (
                    db.query(models.DatabaseConnection)
                    .filter(
                        models.DatabaseConnection.id == int(conn_obj.id),
                        models.DatabaseConnection.tenant_id == int(tenant_id),
                    )
                    .first()
                )
                if db_conn is None:
                    continue

                db_user = None
                if user_obj is not None:
                    db_user = (
                        db.query(models.User)
                        .filter(models.User.id == int(user_obj.id))
                        .first()
                    )
                if db_user is None:
                    db_user = (
                        db.query(models.User)
                        .filter(models.User.tenant_id == int(tenant_id))
                        .first()
                    )
                if db_user is None:
                    continue

                payload = insights.generate_database_insights(
                    connection_id=int(db_conn.id),
                    table=None,
                    refresh=True,
                    date_from=None,
                    date_to=None,
                    filter_column=None,
                    filter_value=None,
                    filters=None,
                    current_user=db_user,
                    db=db,
                )

            connections_checked += 1
            conn_checks = 0
            conn_matched = 0
            conn_mismatches: List[Dict[str, Any]] = []

            for metric in payload.get("key_metrics") or []:
                if not isinstance(metric, dict):
                    continue
                if metric.get("status") not in {"available", "zero"}:
                    continue
                expected_val = _direct_sqlite_metric_value(sqlite_path, metric)
                if expected_val is None:
                    continue
                conn_checks += 1
                checks_total += 1
                actual_raw = metric.get("raw_value")
                if actual_raw is not None and _approx_equal(float(actual_raw), expected_val):
                    conn_matched += 1
                    checks_matched += 1
                else:
                    mismatch = {
                        "source": f"{tenant_slug}.{conn_name}",
                        "metric": str(metric.get("id") or metric.get("label")),
                        "expected": expected_val,
                        "actual": actual_raw,
                    }
                    conn_mismatches.append(mismatch)
                    mismatches.append(mismatch)

            latency_s = round(time.perf_counter() - started, 4)
            passed = len(conn_mismatches) == 0 and conn_checks > 0
            cases.append(
                CaseResult(
                    case_id=f"P4-DB-{tenant_slug}-{conn_name}",
                    pillar=4,
                    question=f"Reconcile Insights V2 key_metrics against direct SQL on {conn_name}",
                    actual_answer=f"{conn_matched}/{conn_checks} headline SQL KPIs matched",
                    expected_answer="100% parity between Insights V2 headline KPIs and direct SQL SUM/COUNT/AVG",
                    passed=passed,
                    latency_s=latency_s,
                    failure_reason=(
                        None
                        if passed
                        else (
                            f"db_kpi_mismatch:{conn_mismatches[0]['metric']}"
                            if conn_mismatches
                            else "no_reconcilable_db_kpis"
                        )
                    ),
                    metadata={
                        "kind": "db_insights",
                        "tenant_slug": tenant_slug,
                        "connection_name": conn_name,
                        "checks_total": conn_checks,
                        "checks_matched": conn_matched,
                        "mismatches": conn_mismatches,
                    },
                )
            )

    return cases, checks_total, checks_matched, mismatches, connections_checked


def run_pillar4(ws: Any, *, mode: str, workdir: Path) -> PillarResult:
    """Execute Pillar 4: Insights V2, CSV Analytics reconciliation, AutoML leakage check, and Audit Trap #3."""
    normalized_mode = (mode or "").strip().lower()
    if normalized_mode not in {"deterministic", "full"}:
        raise ValueError(f"Unsupported mode '{mode}'. Expected 'deterministic' or 'full'.")

    work_path = Path(workdir).resolve()
    work_path.mkdir(parents=True, exist_ok=True)
    large_csv_path = work_path / "large_55k.csv"
    large_truth = generate_large_reconciliation_csv(large_csv_path, rows=55_000)

    csv_paths: List[Path] = [p for p in DEFAULT_SHOWCASE_CSVS if p.is_file()]
    csv_paths.append(large_csv_path)

    cases: List[CaseResult] = []
    csv_checks_total = 0
    csv_checks_matched = 0
    all_mismatches: List[Dict[str, Any]] = []

    for idx, csv_path in enumerate(csv_paths, start=1):
        csv_case, c_total, c_matched, c_mismatches = _reconcile_csv_dataset(
            csv_path, dataset_id=90_000 + idx
        )
        cases.append(csv_case)
        csv_checks_total += c_total
        csv_checks_matched += c_matched
        all_mismatches.extend(c_mismatches)

    automl_case, ml_leakage_detected, automl_details = _verify_automl_leakage_and_split(
        large_csv_path
    )
    cases.append(automl_case)

    db_cases, db_checks_total, db_checks_matched, db_mismatches, db_conns_checked = (
        _reconcile_db_insights(ws, deterministic_no_llm=(normalized_mode == "deterministic"))
    )
    cases.extend(db_cases)
    all_mismatches.extend(db_mismatches)

    total_reconciled_checks = csv_checks_total + db_checks_total
    total_reconciled_matched = csv_checks_matched + db_checks_matched
    kpi_reconciliation_rate = (
        round(total_reconciled_matched / total_reconciled_checks, 4)
        if total_reconciled_checks > 0
        else 0.0
    )

    trap_passed = (
        kpi_reconciliation_rate == 1.0
        and len(all_mismatches) == 0
        and total_reconciled_checks > 0
    )
    audit_trap = AuditTrapResult(
        trap_id=3,
        name=AUDIT_TRAP_3_NAME,
        status="PASS" if trap_passed else "FAIL",
        details=(
            f"Reconciled {total_reconciled_matched}/{total_reconciled_checks} KPI/profile checks "
            f"across {len(csv_paths)} CSV(s) (including 55,000-row boundary) and "
            f"{db_conns_checked} DB connection(s) with {len(all_mismatches)} mismatch(es)."
        ),
        evidence={
            "kpi_reconciliation_rate": kpi_reconciliation_rate,
            "csv_datasets_checked": len(csv_paths),
            "csv_checks_total": csv_checks_total,
            "csv_checks_matched": csv_checks_matched,
            "large_csv_truth": large_truth,
            "db_insights_connections_checked": db_conns_checked,
            "db_checks_total": db_checks_total,
            "db_checks_matched": db_checks_matched,
            "mismatches": all_mismatches,
        },
    )

    all_passed = (
        kpi_reconciliation_rate == 1.0
        and not ml_leakage_detected
        and audit_trap.status == "PASS"
        and all(c.passed for c in cases)
    )
    if all_passed:
        status = "PASS" if normalized_mode == "deterministic" else "GREEN"
    else:
        status = "RED"

    return PillarResult(
        pillar=4,
        name="Deterministic Insights V2, CSV Analytics & AutoML Reconciliation",
        status=status,
        metrics={
            "kpi_reconciliation_rate": kpi_reconciliation_rate,
            "ml_leakage_detected": ml_leakage_detected,
            "csv_datasets_checked": len(csv_paths),
            "db_insights_connections_checked": db_conns_checked,
            "automl_details": automl_details,
            "audit_trap": audit_trap.to_dict(),
        },
        cases=cases,
        summary=(
            f"Pillar 4 [{status}]: kpi_reconciliation_rate={kpi_reconciliation_rate:.2%}, "
            f"ml_leakage_detected={ml_leakage_detected}, "
            f"csv_datasets={len(csv_paths)}, db_connections={db_conns_checked}, "
            f"Audit Trap #3={audit_trap.status}."
        ),
    )
