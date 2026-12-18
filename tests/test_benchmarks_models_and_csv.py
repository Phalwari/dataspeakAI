from pathlib import Path
import json
import pytest
from benchmarks.models import (
    AuditTrapResult,
    BenchmarkReport,
    CaseResult,
    GoldenCase,
    PillarResult,
    load_golden_csv,
    preflight_azure_env,
)


def test_load_golden_csv_4_column_bom_and_defaults(tmp_path: Path):
    csv_file = tmp_path / "founder.csv"
    csv_file.write_bytes(
        "\ufeffCategory,Question,Expected Correct Answer,Expected Source\n"
        " Straightforward , How many orders? , 42 , SQL \n".encode("utf-8")
    )
    cases = load_golden_csv(csv_file)
    assert len(cases) == 1
    assert cases[0].case_id == "GOLDEN-01"
    assert cases[0].category == "Straightforward"
    assert cases[0].question == "How many orders?"
    assert cases[0].expected_answer == "42"
    assert cases[0].expected_source == "SQL"
    assert cases[0].tenant_slug == "northstar"
    assert cases[0].target_db is None
    assert cases[0].golden_sql is None
    assert cases[0].expected_doc is None
    assert cases[0].expected_page is None


def test_load_golden_csv_optional_columns_and_validation(tmp_path: Path):
    csv_file = tmp_path / "extended.csv"
    csv_file.write_text(
        " Category , Question , Expected Correct Answer , Expected Source , Tenant_Slug , Target_DB , Golden_SQL , Expected_Doc , Expected_Page \n"
        " Analytical , What is total billed? , 42000.0 , SQL , medvista , medvista_clinical_ops , SELECT SUM(billed_amount) FROM claims , , \n"
        " Straightforward , What is CPT 27447 allowed amount? , $1420.00 , PDF , medvista , , , 2026_Payer_Reimbursement_Schedule.pdf , 2 \n",
        encoding="utf-8",
    )
    cases = load_golden_csv(csv_file)
    assert len(cases) == 2
    assert cases[0].case_id == "GOLDEN-01"
    assert cases[0].tenant_slug == "medvista"
    assert cases[0].target_db == "medvista_clinical_ops"
    assert cases[0].golden_sql == "SELECT SUM(billed_amount) FROM claims"
    assert cases[0].expected_doc is None
    assert cases[0].expected_page is None

    assert cases[1].case_id == "GOLDEN-02"
    assert cases[1].expected_doc == "2026_Payer_Reimbursement_Schedule.pdf"
    assert cases[1].expected_page == 2


def test_load_golden_csv_missing_required_column_raises(tmp_path: Path):
    csv_file = tmp_path / "bad.csv"
    csv_file.write_text("Category,Question\nStraightforward,Hi?\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Missing required CSV column"):
        load_golden_csv(csv_file)


def test_load_repo_golden_eval_set_has_40_verified_rows():
    cases = load_golden_csv(Path("benchmarks/golden_eval_set.csv"))
    assert len(cases) == 40
    counts = {
        c: sum(1 for x in cases if x.category == c)
        for c in ("Straightforward", "Analytical", "Unanswerable", "Adversarial")
    }
    assert counts == {
        "Straightforward": 12,
        "Analytical": 13,
        "Unanswerable": 8,
        "Adversarial": 7,
    }
    tenants = {x.tenant_slug for x in cases}
    assert tenants == {"cloudpulse", "northstar", "medvista"}
    assert len({x.case_id for x in cases}) == 40
    assert all(x.question and x.expected_answer and x.expected_source for x in cases)


def test_preflight_azure_env_deterministic_allows_missing_keys(monkeypatch, tmp_path: Path):
    for k in (
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_API_KEY",
        "AZURE_OPENAI_DEPLOYMENT",
        "AZURE_OPENAI_FAST_DEPLOYMENT",
        "AZURE_OPENAI_API_VERSION",
    ):
        monkeypatch.delenv(k, raising=False)
    assert preflight_azure_env("deterministic", env_file=tmp_path / ".env") == {}


def test_preflight_azure_env_full_fails_fast_when_missing(monkeypatch, tmp_path: Path):
    for k in (
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_API_KEY",
        "AZURE_OPENAI_DEPLOYMENT",
        "AZURE_OPENAI_FAST_DEPLOYMENT",
        "AZURE_OPENAI_API_VERSION",
    ):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(RuntimeError, match="AZURE_OPENAI_"):
        preflight_azure_env("full", env_file=tmp_path / ".env")


def test_preflight_azure_env_full_reads_env_file_without_overwriting_os_environ(monkeypatch, tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "AZURE_OPENAI_ENDPOINT=https://from-file.openai.azure.com\n"
        "AZURE_OPENAI_API_KEY=file-key\n"
        "AZURE_OPENAI_DEPLOYMENT=gpt-4o\n"
        "AZURE_OPENAI_FAST_DEPLOYMENT=gpt-4o-mini\n"
        "AZURE_OPENAI_API_VERSION=2024-08-01-preview\n",
        encoding="utf-8",
    )
    for k in (
        "AZURE_OPENAI_API_KEY",
        "AZURE_OPENAI_DEPLOYMENT",
        "AZURE_OPENAI_FAST_DEPLOYMENT",
        "AZURE_OPENAI_API_VERSION",
    ):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://from-env.openai.azure.com")

    resolved = preflight_azure_env("full", env_file=env_file)
    assert resolved == {
        "AZURE_OPENAI_ENDPOINT": "https://from-env.openai.azure.com",
        "AZURE_OPENAI_API_KEY": "file-key",
        "AZURE_OPENAI_DEPLOYMENT": "gpt-4o",
        "AZURE_OPENAI_FAST_DEPLOYMENT": "gpt-4o-mini",
        "AZURE_OPENAI_API_VERSION": "2024-08-01-preview",
    }
    # Must not overwrite os.environ
    import os
    assert os.environ["AZURE_OPENAI_ENDPOINT"] == "https://from-env.openai.azure.com"
    assert "AZURE_OPENAI_API_KEY" not in os.environ


def test_report_dataclasses_to_dict_serializable():
    case_res = CaseResult(
        case_id="GOLDEN-01",
        pillar=1,
        question="How many?",
        actual_answer="42",
        expected_answer="42",
        passed=True,
        latency_s=0.12,
        metadata={"tenant": "northstar"},
    )
    trap = AuditTrapResult(
        trap_id=1,
        name="SQL fanout",
        status="PASS",
        details="No double counting",
        evidence={"rows": 1},
    )
    pillar = PillarResult(
        pillar=1,
        name="SQL Accuracy",
        status="PASS",
        metrics={"accuracy": 1.0},
        cases=[case_res],
        summary="All passed",
    )
    report = BenchmarkReport(
        version="1.0",
        mode="deterministic",
        timestamp_utc="2026-12-18T00:00:00Z",
        model_name="deterministic-baseline",
        overall_status="PASS",
        pillars=[pillar],
        audit_traps=[trap],
    )
    dumped = json.dumps(report.to_dict())
    parsed = json.loads(dumped)
    assert parsed["version"] == "1.0"
    assert parsed["pillars"][0]["cases"][0]["case_id"] == "GOLDEN-01"
    assert parsed["audit_traps"][0]["trap_id"] == 1
