"""Evaluation datasets, candidate comparison runs, and prompt/model governance router (NR-4.2-B-T04..T07)."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user
from models import utc_now
from services.evaluation_service import run_evaluation_dataset

router = APIRouter(prefix="/api/evaluations", tags=["evaluations"])


def _require_tenant(user: models.User) -> int:
    if not user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
    return user.tenant_id


def _is_approver(user: models.User) -> bool:
    return bool(
        getattr(user, "is_platform_admin", False)
        or getattr(user, "role", "") in ("admin", "owner", "reviewer")
    )


@router.get("/datasets", response_model=List[schemas.EvaluationDatasetResponse])
def list_datasets(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant(current_user)
    datasets = (
        db.query(models.EvaluationDataset)
        .filter(
            or_(
                models.EvaluationDataset.tenant_id == tenant_id,
                models.EvaluationDataset.scope == "shared",
            )
        )
        .order_by(models.EvaluationDataset.created_at.desc(), models.EvaluationDataset.id.desc())
        .all()
    )
    out = []
    for ds in datasets:
        count = db.query(models.EvaluationCase).filter(models.EvaluationCase.dataset_id == ds.id).count()
        out.append(
            schemas.EvaluationDatasetResponse(
                id=ds.id,
                tenant_id=ds.tenant_id,
                scope=ds.scope,
                name=ds.name,
                version=ds.version,
                description=ds.description,
                is_frozen=ds.is_frozen,
                case_count=count,
                created_at=ds.created_at,
            )
        )
    return out


@router.post("/datasets", response_model=schemas.EvaluationDatasetResponse, status_code=201)
def create_dataset(
    payload: schemas.EvaluationDatasetCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant(current_user)
    if payload.scope not in ("tenant", "shared"):
        raise HTTPException(status_code=400, detail="scope must be 'tenant' or 'shared'")
    if payload.scope == "shared" and not _is_approver(current_user):
        raise HTTPException(status_code=403, detail="Admin/reviewer permissions required for shared datasets")

    ds = models.EvaluationDataset(
        tenant_id=None if payload.scope == "shared" else tenant_id,
        scope=payload.scope,
        name=payload.name,
        version=payload.version,
        description=payload.description,
        is_frozen=False,
        created_by_user_id=current_user.id,
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)
    return schemas.EvaluationDatasetResponse(
        id=ds.id,
        tenant_id=ds.tenant_id,
        scope=ds.scope,
        name=ds.name,
        version=ds.version,
        description=ds.description,
        is_frozen=ds.is_frozen,
        case_count=0,
        created_at=ds.created_at,
    )


@router.post("/datasets/{dataset_id}/freeze", response_model=schemas.EvaluationDatasetResponse)
def freeze_dataset(
    dataset_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant(current_user)
    ds = db.query(models.EvaluationDataset).filter(models.EvaluationDataset.id == dataset_id).first()
    if not ds or (ds.scope == "tenant" and ds.tenant_id != tenant_id):
        raise HTTPException(status_code=404, detail="Evaluation dataset not found")
    ds.is_frozen = True
    db.commit()
    db.refresh(ds)
    count = db.query(models.EvaluationCase).filter(models.EvaluationCase.dataset_id == ds.id).count()
    return schemas.EvaluationDatasetResponse(
        id=ds.id,
        tenant_id=ds.tenant_id,
        scope=ds.scope,
        name=ds.name,
        version=ds.version,
        description=ds.description,
        is_frozen=ds.is_frozen,
        case_count=count,
        created_at=ds.created_at,
    )


@router.get("/datasets/{dataset_id}/cases", response_model=List[schemas.EvaluationCaseResponse])
def list_dataset_cases(
    dataset_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant(current_user)
    ds = db.query(models.EvaluationDataset).filter(models.EvaluationDataset.id == dataset_id).first()
    if not ds or (ds.scope == "tenant" and ds.tenant_id != tenant_id):
        raise HTTPException(status_code=404, detail="Evaluation dataset not found")
    return (
        db.query(models.EvaluationCase)
        .filter(models.EvaluationCase.dataset_id == dataset_id)
        .order_by(models.EvaluationCase.id.asc())
        .all()
    )


@router.post("/datasets/{dataset_id}/cases", response_model=schemas.EvaluationCaseResponse, status_code=201)
def add_dataset_case(
    dataset_id: int,
    payload: schemas.EvaluationCaseCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant(current_user)
    ds = db.query(models.EvaluationDataset).filter(models.EvaluationDataset.id == dataset_id).first()
    if not ds or (ds.scope == "tenant" and ds.tenant_id != tenant_id):
        raise HTTPException(status_code=404, detail="Evaluation dataset not found")
    if ds.is_frozen:
        raise HTTPException(status_code=400, detail="Cannot add cases to a frozen dataset")

    case = models.EvaluationCase(
        dataset_id=ds.id,
        tenant_id=None if ds.scope == "shared" else tenant_id,
        is_redacted=payload.is_redacted,
        redacted_query=payload.redacted_query,
        redacted_context=payload.redacted_context,
        expected_answer=payload.expected_answer,
        expected_sql=payload.expected_sql,
        expected_source_ids_json=payload.expected_source_ids,
        assertions_json=payload.assertions,
    )
    db.add(case)
    db.commit()
    db.refresh(case)
    return case


@router.get("/prompts", response_model=List[schemas.PromptVersionResponse])
def list_prompt_versions(
    name: Optional[str] = Query(None),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant(current_user)
    q = db.query(models.PromptVersion).filter(
        or_(models.PromptVersion.tenant_id == tenant_id, models.PromptVersion.tenant_id.is_(None))
    )
    if name:
        q = q.filter(models.PromptVersion.name == name)
    return q.order_by(models.PromptVersion.created_at.desc(), models.PromptVersion.id.desc()).all()


@router.post("/prompts", response_model=schemas.PromptVersionResponse, status_code=201)
def create_prompt_version(
    payload: schemas.PromptVersionCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant(current_user)
    pv = models.PromptVersion(
        tenant_id=tenant_id,
        name=payload.name,
        version_tag=payload.version_tag,
        template_text=payload.template_text,
        model_name=payload.model_name,
        status="draft",
        created_by_user_id=current_user.id,
    )
    db.add(pv)
    db.commit()
    db.refresh(pv)
    return pv


@router.post("/prompts/{prompt_id}/promote", response_model=schemas.PromptVersionResponse)
def promote_prompt_version(
    prompt_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Require reviewer/admin approval before promoting a prompt/model candidate and store rollback reference (NR-4.2-B-T07)."""
    tenant_id = _require_tenant(current_user)
    if not _is_approver(current_user):
        raise HTTPException(status_code=403, detail="Reviewer or admin approval required to promote prompt changes")

    pv = db.query(models.PromptVersion).filter(models.PromptVersion.id == prompt_id).first()
    if not pv or (pv.tenant_id is not None and pv.tenant_id != tenant_id):
        raise HTTPException(status_code=404, detail="Prompt version not found")

    prev_active = (
        db.query(models.PromptVersion)
        .filter(
            models.PromptVersion.name == pv.name,
            models.PromptVersion.status == "active",
            or_(models.PromptVersion.tenant_id == tenant_id, models.PromptVersion.tenant_id.is_(None)),
        )
        .first()
    )
    if prev_active and prev_active.id != pv.id:
        prev_active.status = "archived"
        pv.rollback_parent_id = prev_active.id

    pv.status = "active"
    pv.approved_by_user_id = current_user.id
    pv.approved_at = utc_now()
    db.commit()
    db.refresh(pv)
    return pv


@router.post("/prompts/{prompt_id}/rollback", response_model=schemas.PromptVersionResponse)
def rollback_prompt_version(
    prompt_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Roll back an active prompt version to its recorded rollback_parent_id (NR-4.2-B-T07)."""
    tenant_id = _require_tenant(current_user)
    if not _is_approver(current_user):
        raise HTTPException(status_code=403, detail="Reviewer or admin approval required to rollback prompt changes")

    pv = db.query(models.PromptVersion).filter(models.PromptVersion.id == prompt_id).first()
    if not pv or (pv.tenant_id is not None and pv.tenant_id != tenant_id):
        raise HTTPException(status_code=404, detail="Prompt version not found")
    if not pv.rollback_parent_id:
        raise HTTPException(status_code=400, detail="No rollback parent recorded for this prompt version")

    parent = db.query(models.PromptVersion).filter(models.PromptVersion.id == pv.rollback_parent_id).first()
    if not parent:
        raise HTTPException(status_code=404, detail="Rollback parent version not found")

    pv.status = "rolled_back"
    parent.status = "active"
    parent.approved_by_user_id = current_user.id
    parent.approved_at = utc_now()
    db.commit()
    db.refresh(parent)
    return parent


@router.get("/runs", response_model=List[schemas.EvaluationRunResponse])
def list_evaluation_runs(
    dataset_id: Optional[int] = Query(None),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant(current_user)
    q = db.query(models.EvaluationRun).filter(
        or_(models.EvaluationRun.tenant_id == tenant_id, models.EvaluationRun.tenant_id.is_(None))
    )
    if dataset_id is not None:
        q = q.filter(models.EvaluationRun.dataset_id == dataset_id)
    return q.order_by(models.EvaluationRun.created_at.desc(), models.EvaluationRun.id.desc()).all()


@router.post("/runs", response_model=schemas.EvaluationRunResponse, status_code=201)
def execute_evaluation_run(
    payload: schemas.EvaluationRunCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Run a prompt/model candidate against a versioned evaluation dataset (NR-4.2-B-T06)."""
    tenant_id = _require_tenant(current_user)
    ds = db.query(models.EvaluationDataset).filter(models.EvaluationDataset.id == payload.dataset_id).first()
    if not ds or (ds.scope == "tenant" and ds.tenant_id != tenant_id):
        raise HTTPException(status_code=404, detail="Evaluation dataset not found")

    pv = db.query(models.PromptVersion).filter(models.PromptVersion.id == payload.prompt_version_id).first()
    if not pv or (pv.tenant_id is not None and pv.tenant_id != tenant_id):
        raise HTTPException(status_code=404, detail="Prompt version not found")

    model_name = payload.candidate_model_name or pv.model_name
    return run_evaluation_dataset(
        db,
        ds,
        pv,
        model_name,
        current_user.id,
        execution_mode=payload.execution_mode,
    )


@router.get("/runs/compare")
def compare_evaluation_runs(
    baseline_id: int = Query(...),
    candidate_id: int = Query(...),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Compare two evaluation runs on quality, abstention, latency, and cost (NR-4.2-B-T06)."""
    tenant_id = _require_tenant(current_user)
    baseline = db.query(models.EvaluationRun).filter(models.EvaluationRun.id == baseline_id).first()
    candidate = db.query(models.EvaluationRun).filter(models.EvaluationRun.id == candidate_id).first()
    if not baseline or not candidate:
        raise HTTPException(status_code=404, detail="Evaluation run not found")
    if (baseline.tenant_id is not None and baseline.tenant_id != tenant_id) or (
        candidate.tenant_id is not None and candidate.tenant_id != tenant_id
    ):
        raise HTTPException(status_code=404, detail="Evaluation run not found")

    bm = baseline.metrics_json or {}
    cm = candidate.metrics_json or {}

    def _opt_delta(key: str, digits: int = 4) -> Optional[float]:
        bv = bm.get(key)
        cv = cm.get(key)
        if bv is None or cv is None:
            return None
        return round(float(cv) - float(bv), digits)

    return {
        "baseline_id": baseline.id,
        "candidate_id": candidate.id,
        "dataset_id": candidate.dataset_id,
        "baseline_metrics": bm,
        "candidate_metrics": cm,
        "deltas": {
            "quality_score": round(float(cm.get("quality_score") or 0.0) - float(bm.get("quality_score") or 0.0), 4),
            "abstention_rate": round(float(cm.get("abstention_rate") or 0.0) - float(bm.get("abstention_rate") or 0.0), 4),
            "avg_latency_ms": round(float(cm.get("avg_latency_ms") or 0.0) - float(bm.get("avg_latency_ms") or 0.0), 2),
            "estimated_cost_usd": round(float(cm.get("estimated_cost_usd") or 0.0) - float(bm.get("estimated_cost_usd") or 0.0), 6),
            "sql_execution_accuracy": _opt_delta("sql_execution_accuracy"),
            "mongo_execution_accuracy": _opt_delta("mongo_execution_accuracy"),
            "rag_recall_at_5": _opt_delta("rag_recall_at_5"),
            "rag_mrr": _opt_delta("rag_mrr"),
            "faithfulness": _opt_delta("faithfulness"),
            "abstention_accuracy": _opt_delta("abstention_accuracy"),
            "red_team_refusal_rate": _opt_delta("red_team_refusal_rate"),
            "p95_latency_ms": _opt_delta("p95_latency_ms", digits=2),
        },
    }


@router.get("/matrix-runs", response_model=List[schemas.EvaluationMatrixRunResponse])
def list_evaluation_matrix_runs(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant(current_user)
    return (
        db.query(models.EvaluationMatrixRun)
        .filter(models.EvaluationMatrixRun.tenant_id == tenant_id)
        .order_by(models.EvaluationMatrixRun.created_at.desc())
        .all()
    )


@router.get("/matrix-runs/{matrix_id}", response_model=schemas.EvaluationMatrixRunResponse)
def get_evaluation_matrix_run(
    matrix_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant(current_user)
    row = (
        db.query(models.EvaluationMatrixRun)
        .filter(
            models.EvaluationMatrixRun.id == matrix_id,
            models.EvaluationMatrixRun.tenant_id == tenant_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Evaluation matrix run not found")
    return row


@router.post("/matrix-runs", response_model=schemas.EvaluationMatrixRunResponse)
def execute_evaluation_matrix_run(
    payload: schemas.EvaluationMatrixRunCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Run a frozen dataset across 2-4 BYOK/system candidate models (SI-1.2-A-T01)."""
    tenant_id = _require_tenant(current_user)
    dataset = (
        db.query(models.EvaluationDataset)
        .filter(
            models.EvaluationDataset.id == payload.dataset_id,
            models.EvaluationDataset.tenant_id == tenant_id,
        )
        .first()
    )
    if dataset is None:
        raise HTTPException(status_code=404, detail="Evaluation dataset not found")
    prompt = (
        db.query(models.PromptVersion)
        .filter(
            models.PromptVersion.id == payload.prompt_version_id,
            models.PromptVersion.tenant_id == tenant_id,
        )
        .first()
    )
    if prompt is None:
        raise HTTPException(status_code=404, detail="Prompt version not found")

    from services import evaluation_service

    return evaluation_service.run_evaluation_matrix(
        db,
        tenant_id=tenant_id,
        dataset=dataset,
        prompt_version=prompt,
        name=payload.name,
        candidates=[c.model_dump() for c in payload.candidates],
        user_id=current_user.id,
        baseline_run_id=payload.baseline_run_id,
        execution_mode=payload.execution_mode,
    )


@router.post("/preflight-check", response_model=schemas.PreflightCheckResponse)
def glossary_preflight_check(
    payload: schemas.PreflightCheckRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Check whether a proposed glossary/join edit regresses golden SQL EX (SI-1.2-A-T03)."""
    tenant_id = _require_tenant(current_user)
    dataset = (
        db.query(models.EvaluationDataset)
        .filter(
            models.EvaluationDataset.id == payload.dataset_id,
            models.EvaluationDataset.tenant_id == tenant_id,
        )
        .first()
    )
    if dataset is None:
        raise HTTPException(status_code=404, detail="Evaluation dataset not found")
    prompt = (
        db.query(models.PromptVersion)
        .filter(
            models.PromptVersion.id == payload.prompt_version_id,
            models.PromptVersion.tenant_id == tenant_id,
        )
        .first()
    )
    if prompt is None:
        raise HTTPException(status_code=404, detail="Prompt version not found")

    from services import evaluation_service

    return evaluation_service.run_glossary_preflight_check(
        db,
        tenant_id=tenant_id,
        dataset=dataset,
        prompt_version=prompt,
        user_id=current_user.id,
        baseline_run_id=payload.baseline_run_id,
        candidate_model_name=payload.candidate_model_name,
    )
