"""Phase HP2-3 verification tests for instant quick-stats, SSE streaming,
resilient tabular parsing, LLM timeout fallback, target selection, and leakage guard.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import models
from auth import create_access_token, get_password_hash
from routers import file_insights
from services import automl_service
from services.tabular_reader import TabularReadError, read_tabular_file


@pytest.fixture(autouse=True)
def _isolated_file_insights_cache(monkeypatch):
    """Isolate L1 cache per test so fresh SQLite dataset IDs never collide across tests."""
    store: dict = {}
    monkeypatch.setattr(file_insights, "cache_get", lambda key: store.get(key))
    monkeypatch.setattr(
        file_insights,
        "cache_set",
        lambda key, val, ttl_seconds=86400: store.__setitem__(key, val),
    )


def _seed_user_and_dataset(isolated_db, tmp_path: Path, csv_text: str, name: str = "sample.csv"):
    tenant = models.Tenant(name="HP2-3 Org", plan="pro", status="active")
    isolated_db.add(tenant)
    isolated_db.flush()

    user = models.User(
        email="analyst@hp23.io",
        hashed_password=get_password_hash("StrongPass123!"),
        full_name="HP2-3 Analyst",
        role="Admin",
        is_active=True,
        is_verified=True,
        tenant_id=tenant.id,
        token_version=1,
    )
    isolated_db.add(user)
    isolated_db.commit()
    isolated_db.refresh(tenant)
    isolated_db.refresh(user)

    file_path = tmp_path / name
    file_path.write_text(csv_text, encoding="utf-8")

    ds = models.Dataset(
        tenant_id=tenant.id,
        user_id=user.id,
        name=name,
        file_type="csv",
        file_path=str(file_path),
        file_size="4 KB",
        columns=list(pd.read_csv(file_path).columns),
        row_count=int(len(pd.read_csv(file_path))),
        indexing_status="ready",
    )
    isolated_db.add(ds)
    isolated_db.commit()
    isolated_db.refresh(ds)

    token = create_access_token(
        {
            "sub": user.email,
            "user_id": user.id,
            "tenant_id": tenant.id,
            "role": user.role,
            "tv": user.token_version,
        }
    )
    headers = {"Authorization": f"Bearer {token}"}
    return tenant, user, ds, headers


def _build_realistic_csv(rows: int = 80) -> str:
    rng = np.random.default_rng(42)
    records = ["customer_id,region,tenure_months,monthly_spend,support_tickets,churned"]
    for i in range(rows):
        region = ["North", "South", "East", "West"][i % 4]
        tenure = int(rng.integers(1, 60))
        spend = round(float(rng.uniform(20, 250)), 2)
        tickets = int(rng.integers(0, 6))
        prob = 1.0 / (1.0 + np.exp(-(-1.2 + 0.45 * tickets - 0.04 * tenure)))
        churn = 1 if rng.random() < prob else 0
        records.append(f"CUST-{i:04d},{region},{tenure},{spend},{tickets},{churn}")
    return "\n".join(records)


def test_read_tabular_file_encodings_and_delimiters(tmp_path: Path):
    bom_csv = tmp_path / "bom_tab.csv"
    bom_csv.write_bytes("name\tcity\tamount\nAna\tSão Paulo\t120\n".encode("utf-8-sig"))
    df_bom = read_tabular_file(str(bom_csv), "csv")
    assert list(df_bom.columns) == ["name", "city", "amount"]
    assert df_bom.iloc[0]["city"] == "São Paulo"

    pipe_cp1252 = tmp_path / "pipe_cp1252.csv"
    pipe_cp1252.write_bytes("item|store|price\nCafé|München|45\n".encode("cp1252"))
    df_pipe = read_tabular_file(str(pipe_cp1252), "csv")
    assert list(df_pipe.columns) == ["item", "store", "price"]
    assert df_pipe.iloc[0]["store"] == "München"

    binary_file = tmp_path / "bad.csv"
    binary_file.write_bytes(b"\x00\x01\x02\x03\x00binary")
    with pytest.raises(TabularReadError):
        read_tabular_file(str(binary_file), "csv")


def test_quick_stats_runs_pure_pandas_with_zero_llm_calls(isolated_app, isolated_db, tmp_path, monkeypatch):
    def _forbid_llm(*_args, **_kwargs):
        raise AssertionError("quick-stats must not invoke any LLM")

    monkeypatch.setattr("services.multi_llm.get_intent_llm", _forbid_llm)
    monkeypatch.setattr("services.automl_service.get_intent_llm", _forbid_llm)

    _tenant, _user, ds, headers = _seed_user_and_dataset(
        isolated_db, tmp_path, _build_realistic_csv(60), "quick_test.csv"
    )
    t0 = time.perf_counter()
    res = isolated_app.get(f"/api/file-insights/quick-stats/{ds.id}", headers=headers)
    elapsed = time.perf_counter() - t0

    assert res.status_code == 200, res.text
    assert elapsed < 2.0
    body = res.json()
    assert body["quick_stats"] is True
    assert body["df_stats"]["total_rows"] == 60
    assert len(body["key_metrics"]) > 0
    assert len(body["available_targets"]) > 0


def test_stream_ml_emits_real_progress_stages_and_result(isolated_app, isolated_db, tmp_path, monkeypatch):
    monkeypatch.setattr(
        automl_service,
        "_invoke_llm_with_timeout",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(TimeoutError("offline test")),
    )
    _tenant, _user, ds, headers = _seed_user_and_dataset(
        isolated_db, tmp_path, _build_realistic_csv(60), "stream_test.csv"
    )

    with isolated_app.stream("GET", f"/api/file-insights/stream-ml/{ds.id}", headers=headers) as resp:
        assert resp.status_code == 200
        events = []
        for line in resp.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:].strip()))

    stages = [ev.get("stage") for ev in events if ev.get("type") == "progress"]
    assert "profiling" in stages
    assert "strategy" in stages
    assert "charts" in stages
    assert "automl" in stages
    assert "complete" in stages

    results = [ev for ev in events if ev.get("type") == "result"]
    assert len(results) == 1
    assert results[0]["data"]["success"] is True
    assert results[0]["data"]["automl_results"]["best_model"] is not None


def test_llm_timeout_fallback_is_deterministic(tmp_path: Path, monkeypatch):
    class _SlowLLM:
        def invoke(self, _prompt: str):
            time.sleep(0.4)
            return type("Resp", (), {"content": "{}"})()

    monkeypatch.setattr(automl_service, "DEFAULT_LLM_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(automl_service, "get_intent_llm", lambda: _SlowLLM())

    csv_path = tmp_path / "timeout_test.csv"
    csv_path.write_text(_build_realistic_csv(50), encoding="utf-8")

    result = automl_service.run_full_pipeline(str(csv_path), "csv")
    assert result["success"] is True
    assert result["strategy"]["domain"] == "general"
    assert len(result["charts"]) > 0


def test_target_override_and_cache_isolation(isolated_app, isolated_db, tmp_path, monkeypatch):
    monkeypatch.setattr(
        automl_service,
        "_invoke_llm_with_timeout",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(TimeoutError("offline test")),
    )
    _tenant, _user, ds, headers = _seed_user_and_dataset(
        isolated_db, tmp_path, _build_realistic_csv(60), "target_override.csv"
    )

    # First run default analysis (persists to dataset.ml_insights_cache)
    res_default = isolated_app.get(f"/api/file-insights/ml-analysis/{ds.id}", headers=headers)
    assert res_default.status_code == 200
    isolated_db.refresh(ds)
    default_cached_target = ds.ml_insights_cache.get("selected_target")

    # Custom target run should NOT overwrite default DB cache
    res_custom = isolated_app.get(
        f"/api/file-insights/ml-analysis/{ds.id}?target_column=monthly_spend&problem_type=regression",
        headers=headers,
    )
    assert res_custom.status_code == 200, res_custom.text
    custom_body = res_custom.json()
    assert custom_body["selected_target"] == "monthly_spend"
    assert custom_body["selected_problem_type"] == "regression"

    isolated_db.refresh(ds)
    assert ds.ml_insights_cache.get("selected_target") == default_cached_target


def test_leakage_precheck_excludes_derived_column_and_ids(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        automl_service,
        "_invoke_llm_with_timeout",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(TimeoutError("offline test")),
    )
    rng = np.random.default_rng(7)
    n = 80
    base = rng.uniform(10, 100, size=n)
    noise_feat = rng.uniform(1, 50, size=n)
    target = base * 2.0 + rng.normal(0, 3.0, size=n)
    leaky_proxy = target * 1.05 + 1.0  # |corr| > 0.999

    df = pd.DataFrame(
        {
            "row_id": [f"ID-{i}" for i in range(n)],
            "base_metric": base,
            "secondary_metric": noise_feat,
            "leaky_total": leaky_proxy,
            "revenue": target,
        }
    )
    csv_path = tmp_path / "leaky.csv"
    df.to_csv(csv_path, index=False)

    res = automl_service.run_full_pipeline(
        str(csv_path), "csv", target_column="revenue", problem_type="regression"
    )
    assert res["success"] is True
    ml_res = res["automl_results"]
    excluded_cols = {item["column"] for item in ml_res["excluded_leaky_columns"]}
    assert "leaky_total" in excluded_cols
    assert len(ml_res["leakage_warnings"]) >= 1
