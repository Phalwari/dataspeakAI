"""Regressions for the 2026-12-10 production QA report (H1, H7, M8, L1, L2).

* H1: CSV Analytics averaged-not-summed binary targets, percent KPIs x100,
  verified facts for the insight prompt.
* H7: AI Insights counts "Completed" documents and real tables, never shows
  internal tenant ids, keeps categories in the allowed list.
* M8: Saved-analysis snapshots carry executed results / metrics.
* L1/L2: TABLE_REF placeholders never reach chunks or KB snippets; KB ties
  are broken by title overlap.
"""

import sqlite3
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

import models
from services import automl_service
from services.automl_service import (
    _deterministic_chart_plan,
    ai_generate_insights,
    compute_chart_data,
    compute_kpis,
    compute_verified_facts,
    deep_profile,
    format_fact_number,
    resolve_chart_aggregation,
)


# ---------------------------------------------------------------------------
# H1: CSV Analytics
# ---------------------------------------------------------------------------

def _churn_frame() -> pd.DataFrame:
    """400 accounts, 57 churned (14.25%), matching the production ground truth."""
    tiers = (
        [("Enterprise", 1)] * 22 + [("Enterprise", 0)] * 120
        + [("Starter", 1)] * 20 + [("Starter", 0)] * 113
        + [("Growth", 1)] * 15 + [("Growth", 0)] * 110
    )
    rows = []
    for i, (tier, churned) in enumerate(tiers):
        mrr = 0.0
        if tier == "Enterprise" and churned:
            # 22 churned Enterprise accounts summing to $101,385.
            mrr = 4608.4 if i < 21 else 101385.0 - 4608.4 * 21
        else:
            mrr = 1000.0
        rows.append({
            "account_id": i + 1,
            "plan_tier": tier,
            "churned": churned,
            "mrr": mrr,
            "tenure_months": 12 + (i % 24),
        })
    return pd.DataFrame(rows)


def test_resolve_chart_aggregation_maps_avg_and_forces_mean():
    assert resolve_chart_aggregation("avg", "revenue") == "mean"
    assert resolve_chart_aggregation("average", "revenue") == "mean"
    assert resolve_chart_aggregation("bogus", "revenue") == "sum"
    assert resolve_chart_aggregation("sum", "revenue") == "sum"
    # Binary 0/1 target and rate/avg/tenure-named columns are averaged.
    assert resolve_chart_aggregation("sum", "churned", is_binary=True) == "mean"
    assert resolve_chart_aggregation("sum", "churn_rate") == "mean"
    assert resolve_chart_aggregation("sum", "AvgSessionLength") == "mean"
    assert resolve_chart_aggregation("sum", "tenure_months") == "mean"  # L10
    # "usage" must not match an "age" heuristic.
    assert resolve_chart_aggregation("sum", "api_usage") == "sum"
    # Counting rows stays a count; max/min of a rate are meaningful and kept.
    assert resolve_chart_aggregation("count", "churned", is_binary=True) == "count"
    assert resolve_chart_aggregation("max", "churn_rate") == "max"


def test_binary_target_chart_shows_rate_not_count():
    df = _churn_frame()
    profile = deep_profile(df)
    specs = [{
        "id": "c1", "title": "Churn Rate by Plan Tier", "type": "bar",
        "x_column": "plan_tier", "y_column": "churned", "aggregation": "sum",
    }]
    charts = compute_chart_data(df, specs, profile)
    assert charts and charts[0]["aggregation"] == "mean"
    values = {p["name"]: p["value"] for p in charts[0]["data"]}
    assert values["Enterprise"] == pytest.approx(22 / 142, abs=1e-4)
    assert values["Starter"] == pytest.approx(20 / 133, abs=1e-4)
    assert values["Growth"] == pytest.approx(15 / 125, abs=1e-4)


def test_deterministic_fallback_plan_averages_binary_and_tenure():
    df = _churn_frame()
    profile = deep_profile(df)
    plan = _deterministic_chart_plan(profile, {"target_column": "churned"})
    by_y = {(c["x_column"], c["y_column"]): c["aggregation"] for c in plan}
    assert by_y[("plan_tier", "churned")] == "mean"
    assert all(c["aggregation"] in ("mean", "count") for c in plan if c["y_column"] == "churned")
    tenure_profile = {"columns": {
        "plan_tier": {"type": "categorical"},
        "mrr": {"type": "numeric", "min": 0, "max": 9000, "unique_count": 50},
        "tenure_months": {"type": "numeric", "min": 1, "max": 60, "unique_count": 40},
    }}
    plan2 = _deterministic_chart_plan(tenure_profile, {"target_column": "mrr"})
    tenure_chart = [c for c in plan2 if c["y_column"] == "tenure_months"]
    assert tenure_chart and tenure_chart[0]["aggregation"] == "mean"


def test_percent_kpi_scaled_to_0_100_with_aggregation():
    df = _churn_frame()
    strategy = {"kpi_columns": [
        {"column": "churned", "label": "Churn Rate", "aggregation": "avg", "format": "percent"},
        {"column": "churned", "label": "Churned", "aggregation": "sum", "format": "percent"},
    ]}
    kpis = compute_kpis(df, strategy, deep_profile(df))
    assert len(kpis) == 2
    for kpi in kpis:
        assert kpi["value"] == "14.25%"
        assert kpi["raw_value"] == pytest.approx(14.25)
        assert kpi["aggregation"] == "mean"


def test_percent_kpi_already_on_0_100_scale_is_not_rescaled():
    df = pd.DataFrame({"satisfaction_pct": [80.0, 90.0, 100.0]})
    kpis = compute_kpis(df, {"kpi_columns": [
        {"column": "satisfaction_pct", "aggregation": "mean", "format": "percent"}
    ]}, deep_profile(df))
    assert kpis[0]["raw_value"] == pytest.approx(90.0)
    assert kpis[0]["value"] == "90%"


def test_format_fact_number_has_no_trailing_zero_decimals():
    assert format_fact_number(97610022.0) == "97,610,022"
    assert format_fact_number(180.0) == "180"
    assert format_fact_number(np.int64(57)) == "57"
    assert format_fact_number(15.4929577) == "15.49"


def test_verified_facts_match_ground_truth():
    df = _churn_frame()
    facts = compute_verified_facts(df, deep_profile(df), {"target_column": "churned"})
    assert facts["overall"] == {"rows": "400", "churned_rows": "57", "churned_rate_pct": "14.25"}
    tiers = {g["value"]: g for g in facts["by_column"]["plan_tier"]}
    assert tiers["Enterprise"]["rows"] == "142"
    assert tiers["Enterprise"]["churned_rows"] == "22"
    assert tiers["Enterprise"]["churned_rate_pct"] == "15.49"
    assert tiers["Starter"]["churned_rate_pct"] == "15.04"
    assert tiers["Growth"]["churned_rate_pct"] == "12"
    assert tiers["Enterprise"]["sum_of_mrr_where_churned"] == "101,385"
    # Identifier columns are never summed.
    assert not any("account_id" in k for k in tiers["Enterprise"])


def test_verified_facts_absent_for_non_binary_target():
    df = _churn_frame()
    assert compute_verified_facts(df, deep_profile(df), {"target_column": "mrr"}) is None


def test_insight_prompt_carries_aggregation_and_verified_facts():
    df = _churn_frame()
    profile = deep_profile(df)
    charts = compute_chart_data(df, [{
        "title": "Churn by Tier", "type": "bar", "x_column": "plan_tier",
        "y_column": "churned", "aggregation": "sum",
    }], profile)
    captured = {}

    class _FakeLLM:
        def invoke(self, prompt):
            captured["prompt"] = prompt
            return MagicMock(content='[{"text": "ok", "severity": "low", "icon_type": "info"}]')

    with patch("services.multi_llm.get_response_llm", return_value=_FakeLLM()):
        out = ai_generate_insights(profile, {"target_column": "churned"}, charts, df)
    assert out[0]["text"] == "ok"
    prompt = captured["prompt"]
    assert '"aggregation": "mean"' in prompt
    assert '"x_column": "plan_tier"' in prompt
    assert "Verified facts" in prompt
    assert '"churned_rate_pct": "15.49"' in prompt
    assert "NOT a rate" in prompt


# ---------------------------------------------------------------------------
# H7: AI Insights engine
# ---------------------------------------------------------------------------

def _tenant(db, name="Insights Co"):
    tenant = models.Tenant(name=name)
    db.add(tenant)
    db.commit()
    db.refresh(tenant)
    return tenant


def test_insights_engine_counts_completed_documents_and_real_tables(isolated_db):
    from services.insights_engine import InsightsEngine

    db = isolated_db
    tenant = _tenant(db)
    # Failed discovery stored as {"error": ...}: not a table; catalog has 3 tables.
    conn_a = models.DatabaseConnection(
        tenant_id=tenant.id, name="Billing", db_type="postgresql",
        tables_metadata={"error": "timeout"},
    )
    conn_b = models.DatabaseConnection(
        tenant_id=tenant.id, name="Ops", db_type="mysql",
        tables_metadata={"orders": {"columns": []}, "customers": {"columns": []}, "error": "x"},
    )
    db.add_all([conn_a, conn_b])
    db.commit()
    schema = models.DatabaseSchema(connection_id=conn_a.id, schema_name="public")
    db.add(schema)
    db.commit()
    for name in ("invoices", "organizations", "sla_incidents"):
        db.add(models.TableMetadata(schema_id=schema.id, table_name=name))
    for i, status in enumerate(["Completed"] * 6 + ["ready", "Failed"]):
        db.add(models.Document(tenant_id=tenant.id, name=f"d{i}.pdf", file_type="pdf", status=status))
    db.commit()

    telemetry = InsightsEngine.collect_tenant_telemetry(tenant.id, None, db)
    counts = {c["name"]: c["tables_count"] for c in telemetry["databases"]["connections"]}
    assert counts == {"Billing": 3, "Ops": 2}
    assert telemetry["databases"]["total_tables"] == 5
    assert telemetry["knowledge_base"] == {"total_documents": 8, "ready_documents": 7, "failed_documents": 1}

    anomalies = InsightsEngine.detect_deterministic_anomalies(telemetry)
    assert not any(a["rule"] == "UNPROFILED_DATABASES" for a in anomalies)


def test_insights_engine_never_reports_mongo_as_zero_tables(isolated_db):
    """A MongoDB connection has collections the relational catalog never records.

    Local QA (2026-12-10) showed "cloudpulse_telemetry (mongodb) contains 0
    introspected tables" while it has four collections.
    """
    from services.insights_engine import InsightsEngine

    db = isolated_db
    tenant = _tenant(db)
    db.add_all([
        models.DatabaseConnection(tenant_id=tenant.id, name="telemetry", db_type="mongodb"),
        models.DatabaseConnection(tenant_id=tenant.id, name="empty_pg", db_type="postgresql"),
    ])
    db.commit()

    telemetry = InsightsEngine.collect_tenant_telemetry(tenant.id, None, db)
    counts = {c["name"]: c["tables_count"] for c in telemetry["databases"]["connections"]}
    assert counts == {"telemetry": None, "empty_pg": 0}

    anomalies = InsightsEngine.detect_deterministic_anomalies(telemetry)
    unprofiled = [a for a in anomalies if a["rule"] == "UNPROFILED_DATABASES"]
    assert len(unprofiled) == 1
    assert "empty_pg" in unprofiled[0]["detail"] and "telemetry" not in unprofiled[0]["detail"]


def test_insights_prompt_has_no_internal_ids_and_output_is_scrubbed(isolated_db):
    from services import insights_engine as ie

    telemetry = {
        "tenant_id": 21, "database_id": 7, "has_data": True,
        "queries": {"total": 12, "failure_rate_pct": 0.0},
        "databases": {"count": 1, "total_tables": 12, "connections": [{"id": 7, "name": "Billing", "tables_count": 12}]},
        "knowledge_base": {"total_documents": 8, "ready_documents": 8, "failed_documents": 0},
    }
    captured = {}

    def fake_generate(prompt, **kwargs):
        captured["prompt"] = prompt
        return (
            '[{"title": "Tenant #21 query health", "category": "revenue", "severity": "opportunity",'
            ' "summary": "All queries for tenant 21 succeeded.", "recommendations": []},'
            ' {"title": "Docs", "category": "Marketing", "summary": "ok"}]'
        )

    with patch.object(ie, "generate", side_effect=fake_generate):
        items = ie.InsightsEngine.synthesize_insights_with_ai(telemetry, [], None)

    prompt = captured["prompt"]
    assert "tenant #21" not in prompt.lower()
    assert '"tenant_id"' not in prompt and '"database_id"' not in prompt and '"id": 7' not in prompt
    assert "Never mention internal identifiers" in prompt
    assert items[0]["title"] == "Your workspace query health"
    assert items[0]["summary"] == "All queries for your workspace succeeded."
    assert items[0]["category"] == "Revenue"
    assert items[1]["category"] == "Operational"

    db = isolated_db
    tenant = _tenant(db, "Persist Co")
    persisted = ie.InsightsEngine.persist_tenant_insights(tenant.id, None, [
        {"title": "Tenant #5 summary", "category": "Growth", "summary": "tenant 5 is fine"},
    ], db)
    assert persisted[0].title == "Your workspace summary"
    assert persisted[0].category == "Operational"


def test_excellent_health_is_performance_not_revenue():
    from services.insights_engine import InsightsEngine

    anomalies = InsightsEngine.detect_deterministic_anomalies({
        "queries": {"total": 20, "failure_rate_pct": 0.0, "failed": 0},
        "databases": {"connections": []},
        "knowledge_base": {"total_documents": 1},
    })
    health = [a for a in anomalies if a["rule"] == "EXCELLENT_SYSTEM_HEALTH"]
    assert health and health[0]["category"] == "Performance"


# ---------------------------------------------------------------------------
# M8: Saved-analysis snapshots
# ---------------------------------------------------------------------------

def _analysis_fixture(db, tmp_path, params, analysis_type="query_template"):
    db_file = tmp_path / "cloudpulse.db"
    with sqlite3.connect(db_file) as raw:
        raw.execute("CREATE TABLE invoices (id INTEGER PRIMARY KEY, region TEXT, total_amount REAL)")
        raw.executemany(
            "INSERT INTO invoices (region, total_amount) VALUES (?, ?)",
            [("EU", 100.5), ("EU", 200.25), ("US", 50.0)],
        )
    tenant = _tenant(db, "Snapshot Co")
    user = models.User(email="snap@acme.test", hashed_password="x", tenant_id=tenant.id,
                       role="admin", is_active=True, is_verified=True)
    conn = models.DatabaseConnection(tenant_id=tenant.id, name="CloudPulse", db_type="sqlite", database=str(db_file))
    db.add_all([user, conn])
    db.commit()
    params = {**params, "database_id": conn.id}
    analysis = models.SavedAnalysis(
        tenant_id=tenant.id, owner_id=user.id, title="Snapshot", analysis_type=analysis_type,
        source_id=conn.id, parameters_json=params,
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    return tenant, conn, analysis


def test_snapshot_contains_query_template_results(isolated_db, tmp_path):
    from services.analysis_scheduler import build_analysis_snapshot

    _, conn, analysis = _analysis_fixture(isolated_db, tmp_path, {
        "sql": "SELECT region, SUM(total_amount) AS total FROM invoices GROUP BY region ORDER BY region",
    })
    snapshot, failure = build_analysis_snapshot(isolated_db, analysis)
    assert failure is None
    assert snapshot["completeness"] == "complete"
    assert snapshot["database_id"] == conn.id
    assert "filters" not in snapshot and snapshot["parameters"]["sql"].startswith("SELECT")
    assert snapshot["results"]["columns"] == ["region", "total"]
    assert snapshot["results"]["row_count"] == 2
    assert snapshot["results"]["rows"][0] == {"region": "EU", "total": pytest.approx(300.75)}


def test_snapshot_query_error_is_failed_with_safe_reason(isolated_db, tmp_path):
    from services.analysis_scheduler import build_analysis_snapshot

    _, _, analysis = _analysis_fixture(isolated_db, tmp_path, {"sql": "DELETE FROM invoices"})
    snapshot, failure = build_analysis_snapshot(isolated_db, analysis)
    assert snapshot["completeness"] == "failed"
    assert failure and failure.startswith("query_error")
    assert "results" not in snapshot


def test_snapshot_without_definition_is_definition_only(isolated_db, tmp_path):
    from services.analysis_scheduler import build_analysis_snapshot

    _, _, analysis = _analysis_fixture(isolated_db, tmp_path, {"region": "EU"}, analysis_type="dashboard")
    snapshot, failure = build_analysis_snapshot(isolated_db, analysis)
    assert failure is None
    assert snapshot["completeness"] == "definition_only"
    assert snapshot["parameters"]["region"] == "EU"


def test_snapshot_metric_recipe_stores_metrics(isolated_db, tmp_path):
    from services.analysis_scheduler import build_analysis_snapshot

    _, conn, analysis = _analysis_fixture(isolated_db, tmp_path, {
        "target_ref": "invoices.total_amount", "aggregation": "SUM", "name": "Total invoiced", "unit": "USD",
    }, analysis_type="metric_recipe")
    for col, dtype, sem, measure in (
        ("id", "INTEGER", "ID", False),
        ("region", "TEXT", "CATEGORY", False),
        ("total_amount", "REAL", "CURRENCY/AMOUNT", True),
    ):
        isolated_db.add(models.SchemaRegistry(
            connection_id=conn.id, table_name="invoices", column_name=col, data_type=dtype,
            semantic_type=sem, is_measure=measure, is_primary_key=(col == "id"),
        ))
    isolated_db.commit()

    snapshot, failure = build_analysis_snapshot(isolated_db, analysis)
    assert failure is None, failure
    assert snapshot["completeness"] == "complete"
    assert snapshot["metrics"] == [{"name": "Total invoiced", "value": pytest.approx(350.75), "unit": "USD"}]


def test_snapshot_skips_suspended_tenant(isolated_db, tmp_path):
    from services.analysis_scheduler import build_analysis_snapshot

    tenant, _, analysis = _analysis_fixture(isolated_db, tmp_path, {"sql": "SELECT 1 AS one"})
    tenant.status = "suspended"
    isolated_db.commit()
    snapshot, failure = build_analysis_snapshot(isolated_db, analysis)
    assert failure == "tenant_suspended"
    assert "results" not in snapshot


# ---------------------------------------------------------------------------
# L1 / L2: placeholders and KB tie-break
# ---------------------------------------------------------------------------

def test_placeholders_replaced_before_chunking():
    from ingestion import ExtractedContent, NarrativeBlock, TableBlock
    from ingestion.semantic_chunker import SemanticHierarchicalChunker

    content = ExtractedContent()
    content.narrative_chunks.append(NarrativeBlock(
        text="Response targets are listed below.\n\n[[TABLE_REF_014]]\n\nSee also [[FIGURE_REF_002]].",
        page_number=3,
    ))
    content.table_chunks.append(TableBlock(
        html_content="<table></table>", reference_id="TABLE_REF_014", page_number=3,
        raw_markdown="| a |\n| --- |\n| 1 |",
    ))
    parents, children = SemanticHierarchicalChunker().chunk_extracted_content(content, 1, "SLA_Policy.pdf")
    texts = [c.content for c in parents + children] + [c.indexed_content or "" for c in children]
    assert not any("[[" in t for t in texts)
    assert any("(see Table 14, p.3)" in t for t in texts)
    assert any("(see Figure 2)" in t for t in texts)
    assert any(c.section_heading == "Table 14" for c in parents)


def test_strip_ref_placeholders_for_display():
    from ingestion.semantic_chunker import strip_ref_placeholders

    raw = "Targets:\n\n[[TABLE_REF_014]]\n\n[[TABLE_REF_015]]\n\nEnd of section."
    assert strip_ref_placeholders(raw) == "Targets:\n\nEnd of section."
    assert strip_ref_placeholders("no anchors here") == "no anchors here"
    assert strip_ref_placeholders("") == ""


def test_kb_tie_break_prefers_title_overlap():
    from routers.documents import _tie_break_by_title_overlap

    results = [
        {"content": "a", "score": 0.0325, "metadata": {"source": "Revenue_Recognition.pdf"}},
        {"content": "b", "score": 0.0325, "metadata": {"source": "SLA_Policy.pdf"}},
        {"content": "c", "score": 0.0100, "metadata": {"source": "SLA_Addendum.pdf"}},
    ]
    ordered = _tie_break_by_title_overlap("What is the SLA response target?", results)
    assert [r["content"] for r in ordered] == ["b", "a", "c"]
    # A higher score always stays first.
    higher = [dict(results[0], score=0.04), results[1]]
    assert _tie_break_by_title_overlap("SLA target", higher)[0]["content"] == "a"


def test_openrouter_referer_comes_only_from_frontend_url(monkeypatch):
    from services.llm_generation_service import _openrouter_extra_headers

    monkeypatch.delenv("FRONTEND_URL", raising=False)
    assert "HTTP-Referer" not in _openrouter_extra_headers()
    monkeypatch.setenv("FRONTEND_URL", "https://www.dataspeak.live")
    assert _openrouter_extra_headers()["HTTP-Referer"] == "https://www.dataspeak.live"
