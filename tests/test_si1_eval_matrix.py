"""SI-1.2-A-T01..T03: BYOK Model-Swap Matrix runner & Glossary/Join regression preflight."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import models
from database import Base, get_db
from dependencies import get_current_user
from routers import evaluations


@pytest.fixture()
def eval_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()

    tenant = models.Tenant(id=1, name="CloudPulse", status="active")
    user = models.User(
        id=1,
        email="alice@cloudpulse.io",
        hashed_password="x",
        role="admin",
        tenant_id=1,
        is_verified=True,
    )
    ds = models.EvaluationDataset(id=1, tenant_id=1, name="Golden SQL", is_frozen=True)
    case1 = models.EvaluationCase(
        id=1,
        dataset_id=1,
        tenant_id=1,
        redacted_query="Total revenue?",
        expected_sql="SELECT 100.00001 AS rev",
    )
    case2 = models.EvaluationCase(
        id=2,
        dataset_id=1,
        tenant_id=1,
        redacted_query="Active users?",
        expected_sql="SELECT 42 AS cnt",
    )
    prompt = models.PromptVersion(
        id=1,
        tenant_id=1,
        name="rag_synthesis",
        version_tag="v1",
        template_text="Answer carefully.",
        status="active",
    )
    db.add_all([tenant, user, ds, case1, case2, prompt])
    db.commit()

    app = FastAPI()
    app.include_router(evaluations.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user

    yield db, TestClient(app)
    db.close()
    engine.dispose()


def test_matrix_run_rejects_invalid_candidate_counts(eval_env):
    _, client = eval_env
    res_one = client.post(
        "/api/evaluations/matrix-runs",
        json={
            "dataset_id": 1,
            "prompt_version_id": 1,
            "name": "Too Few",
            "candidates": [{"provider": "groq", "model": "llama-3", "key_source": "system"}],
        },
    )
    assert res_one.status_code == 422

    res_five = client.post(
        "/api/evaluations/matrix-runs",
        json={
            "dataset_id": 1,
            "prompt_version_id": 1,
            "name": "Too Many",
            "candidates": [
                {"provider": "groq", "model": f"m{i}", "key_source": "system"} for i in range(5)
            ],
        },
    )
    assert res_five.status_code == 422


def test_matrix_run_scores_candidates_and_handles_partial_failure(eval_env):
    from services import evaluation_service

    db, client = eval_env

    # Seed LlmRequestUsage entries for cost reconciliation
    db.add_all(
        [
            models.LlmRequestUsage(
                request_id="req-m1",
                tenant_id=1,
                user_id=1,
                key_source="system",
                provider="gemini",
                feature="eval",
                requested_model="gemini-2.5-flash",
                status="success",
                input_tokens=1000,
                output_tokens=500,
                total_tokens=1500,
                latency_ms=120,
            ),
            models.LlmRequestUsage(
                request_id="req-m3",
                tenant_id=1,
                user_id=1,
                key_source="organization",
                provider="groq",
                feature="eval",
                requested_model="llama-3.3-70b",
                status="success",
                input_tokens=1000,
                output_tokens=500,
                total_tokens=1500,
                latency_ms=80,
            ),
        ]
    )
    db.commit()

    def _fake_eval_dataset(db, dataset, prompt_version, candidate_model_name, user_id, execution_mode="auto"):
        if "bad-key" in candidate_model_name:
            raise RuntimeError("Invalid BYOK API key")
        score = 1.0 if "gemini" in candidate_model_name else 0.5
        run = models.EvaluationRun(
            dataset_id=dataset.id,
            prompt_version_id=prompt_version.id,
            tenant_id=dataset.tenant_id,
            candidate_model_name=candidate_model_name,
            status="completed",
            metrics_json={
                "quality_score": score,
                "sql_execution_accuracy": score,
                "faithfulness": 0.9,
                "abstention_accuracy": 1.0,
                "p95_latency_ms": 120.0 if "gemini" in candidate_model_name else 80.0,
                "estimated_cost_usd": 0.002 if "gemini" in candidate_model_name else 0.001,
            },
            case_results_json=[],
            created_by_user_id=user_id,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return run

    with patch.object(evaluation_service, "run_evaluation_dataset", side_effect=_fake_eval_dataset):
        res = client.post(
            "/api/evaluations/matrix-runs",
            json={
                "dataset_id": 1,
                "prompt_version_id": 1,
                "name": "Q4 Model Swap",
                "candidates": [
                    {"provider": "gemini", "model": "gemini-2.5-flash", "key_source": "system"},
                    {"provider": "openai", "model": "bad-key-model", "key_source": "own"},
                    {"provider": "groq", "model": "llama-3.3-70b", "key_source": "own"},
                ],
            },
        )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "completed"
    cands = body["candidates_json"]
    assert len(cands) == 3

    by_model = {c["model"]: c for c in cands}
    assert by_model["gemini-2.5-flash"]["status"] == "completed"
    assert by_model["gemini-2.5-flash"]["metrics"]["sql_execution_accuracy"] == 1.0
    assert by_model["bad-key-model"]["status"] == "failed"
    assert "Invalid BYOK API key" in by_model["bad-key-model"]["error"]
    assert by_model["llama-3.3-70b"]["status"] == "completed"
    assert by_model["llama-3.3-70b"]["delta"]["sql_execution_accuracy"] == -0.5

    # List & get endpoints
    list_res = client.get("/api/evaluations/matrix-runs")
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1
    get_res = client.get(f"/api/evaluations/matrix-runs/{body['id']}")
    assert get_res.status_code == 200


def test_sql_ex_float_tolerance_and_glossary_preflight(eval_env):
    from services import evaluation_service

    # 1e-4 float tolerance comparator helper
    assert evaluation_service.compare_sql_scalar_rows(
        [{"rev": 100.00001}], [{"rev": 100.00005}], tol=1e-4
    )
    assert not evaluation_service.compare_sql_scalar_rows(
        [{"rev": 100.0}], [{"rev": 100.01}], tol=1e-4
    )

    db, client = eval_env
    # Baseline run passes both cases
    base_run = models.EvaluationRun(
        dataset_id=1,
        prompt_version_id=1,
        tenant_id=1,
        candidate_model_name="baseline",
        status="completed",
        metrics_json={"sql_execution_accuracy": 1.0},
        case_results_json=[
            {"case_id": 1, "sql_execution_accuracy": 1.0},
            {"case_id": 2, "sql_execution_accuracy": 1.0},
        ],
    )
    db.add(base_run)
    db.commit()

    # Candidate run regresses case 2
    cand_run = models.EvaluationRun(
        dataset_id=1,
        prompt_version_id=1,
        tenant_id=1,
        candidate_model_name="cand",
        status="completed",
        metrics_json={"sql_execution_accuracy": 0.5},
        case_results_json=[
            {"case_id": 1, "sql_execution_accuracy": 1.0},
            {"case_id": 2, "sql_execution_accuracy": 0.0},
        ],
    )
    with patch.object(evaluation_service, "run_evaluation_dataset", return_value=cand_run):
        res = client.post(
            "/api/evaluations/preflight-check",
            json={
                "dataset_id": 1,
                "prompt_version_id": 1,
                "term_name": "Active Users",
                "term_definition": "Updated broken definition",
                "baseline_run_id": base_run.id,
            },
        )
    assert res.status_code == 200
    data = res.json()
    assert data["passed"] is False
    assert data["regressed_case_ids"] == [2]
    assert data["baseline_ex"] == 1.0
    assert data["candidate_ex"] == 0.5
