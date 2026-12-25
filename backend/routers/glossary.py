"""Router for Business Glossary & Approved Metrics (NR-4.1-A / F-01)."""
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

import auth
import models
import schemas
from database import get_db
from dependencies import get_current_user, require_tenant_admin

router = APIRouter(prefix="/api/glossary", tags=["glossary"])


def _get_tenant_term(db: Session, term_id: int, tenant_id: int) -> models.GlossaryTerm:
    term = (
        db.query(models.GlossaryTerm)
        .filter(
            models.GlossaryTerm.id == term_id,
            models.GlossaryTerm.tenant_id == tenant_id,
        )
        .first()
    )
    if not term:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Glossary term not found")
    return term


def _validate_connection_scope(db: Session, connection_id: Optional[int], tenant_id: int) -> None:
    if connection_id is None:
        return
    conn = (
        db.query(models.DatabaseConnection)
        .filter(
            models.DatabaseConnection.id == connection_id,
            models.DatabaseConnection.tenant_id == tenant_id,
        )
        .first()
    )
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database connection not found")


@router.get("", response_model=List[schemas.GlossaryTermResponse])
def list_glossary_terms(
    status_filter: Optional[str] = Query(None, alias="status"),
    connection_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(models.GlossaryTerm).filter(
        models.GlossaryTerm.tenant_id == current_user.tenant_id
    )
    if status_filter:
        query = query.filter(models.GlossaryTerm.status == status_filter)
    if connection_id is not None:
        query = query.filter(
            or_(
                models.GlossaryTerm.connection_id == connection_id,
                models.GlossaryTerm.connection_id.is_(None),
            )
        )
    if search:
        like_pat = f"%{search.strip()}%"
        query = query.filter(
            or_(
                models.GlossaryTerm.term.ilike(like_pat),
                models.GlossaryTerm.definition.ilike(like_pat),
            )
        )
    return query.order_by(models.GlossaryTerm.updated_at.desc(), models.GlossaryTerm.id.desc()).all()


@router.post("", response_model=schemas.GlossaryTermResponse, status_code=status.HTTP_201_CREATED)
def create_glossary_term(
    payload: schemas.GlossaryTermCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _validate_connection_scope(db, payload.connection_id, current_user.tenant_id)
    term = models.GlossaryTerm(
        tenant_id=current_user.tenant_id,
        connection_id=payload.connection_id,
        term=payload.term.strip(),
        definition=payload.definition.strip(),
        synonyms=[s.strip() for s in (payload.synonyms or []) if s and s.strip()],
        sql_expression=payload.sql_expression.strip() if payload.sql_expression else None,
        status="draft",
        created_by=current_user.id,
    )
    db.add(term)
    db.commit()
    db.refresh(term)
    return term


@router.put("/{term_id}", response_model=schemas.GlossaryTermResponse)
def update_glossary_term(
    term_id: int,
    payload: schemas.GlossaryTermUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    term = _get_tenant_term(db, term_id, current_user.tenant_id)
    if term.status != "draft" and not auth.can_manage_tenant(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Tenant Admins can edit approved or deprecated glossary terms.",
        )

    if payload.connection_id is not None:
        _validate_connection_scope(db, payload.connection_id, current_user.tenant_id)
        term.connection_id = payload.connection_id
    if payload.term is not None:
        term.term = payload.term.strip()
    if payload.definition is not None:
        term.definition = payload.definition.strip()
    if payload.synonyms is not None:
        term.synonyms = [s.strip() for s in payload.synonyms if s and s.strip()]
    if payload.sql_expression is not None:
        term.sql_expression = payload.sql_expression.strip() or None

    db.commit()
    db.refresh(term)
    return term


@router.post("/{term_id}/approve", response_model=schemas.GlossaryTermResponse)
def approve_glossary_term(
    term_id: int,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    term = _get_tenant_term(db, term_id, current_user.tenant_id)
    term.status = "approved"
    term.approved_by = current_user.id
    term.approved_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(term)
    return term


@router.post("/{term_id}/deprecate", response_model=schemas.GlossaryTermResponse)
def deprecate_glossary_term(
    term_id: int,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    term = _get_tenant_term(db, term_id, current_user.tenant_id)
    term.status = "deprecated"
    db.commit()
    db.refresh(term)
    return term


@router.delete("/{term_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_glossary_term(
    term_id: int,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    term = _get_tenant_term(db, term_id, current_user.tenant_id)
    db.delete(term)
    db.commit()
    return None


@router.post("/{term_id}/preflight", response_model=schemas.PreflightCheckResponse)
def preflight_glossary_term(
    term_id: int,
    payload: schemas.PreflightCheckRequest,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    """Run golden-query SQL EX regression preflight for a glossary term before publish (SI-1.2-A-T03)."""
    term = _get_tenant_term(db, term_id, current_user.tenant_id)
    dataset = (
        db.query(models.EvaluationDataset)
        .filter(
            models.EvaluationDataset.id == payload.dataset_id,
            models.EvaluationDataset.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if dataset is None:
        raise HTTPException(status_code=404, detail="Evaluation dataset not found")
    prompt = (
        db.query(models.PromptVersion)
        .filter(
            models.PromptVersion.id == payload.prompt_version_id,
            models.PromptVersion.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if prompt is None:
        raise HTTPException(status_code=404, detail="Prompt version not found")

    from services import evaluation_service

    result = evaluation_service.run_glossary_preflight_check(
        db,
        tenant_id=current_user.tenant_id,
        dataset=dataset,
        prompt_version=prompt,
        user_id=current_user.id,
        baseline_run_id=payload.baseline_run_id,
        candidate_model_name=payload.candidate_model_name,
    )
    if not result["passed"]:
        result["message"] = f"Glossary term '{term.term}': {result['message']}"
    return result


# ---------------------------------------------------------------------------
# SI-6.2-A-T03: Open Semantic YAML (osi_v1) Import / Export
# ---------------------------------------------------------------------------

@router.get("/semantic-yaml")
def export_glossary_semantic_yaml(
    connection_id: Optional[int] = Query(None),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Export tenant GlossaryTerm and ApprovedJoin definitions as Open Semantic YAML (osi_v1)."""
    from fastapi.responses import Response
    from services.semantic_interchange import export_semantic_yaml

    if connection_id is not None:
        _validate_connection_scope(db, connection_id, current_user.tenant_id)
    yaml_text, digest, term_count, join_count = export_semantic_yaml(
        db,
        tenant_id=current_user.tenant_id,
        connection_id=connection_id,
        actor_user_id=current_user.id,
    )
    return Response(
        content=yaml_text,
        media_type="text/yaml",
        headers={
            "X-Semantic-SHA256": digest,
            "X-Semantic-Terms": str(term_count),
            "X-Semantic-Joins": str(join_count),
            "Content-Disposition": 'attachment; filename="dataspeak-semantic.yaml"',
        },
    )


@router.post("/semantic-yaml", response_model=schemas.SemanticYamlImportResponse)
def import_glossary_semantic_yaml(
    payload: schemas.SemanticYamlImportRequest,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    """Import Open Semantic YAML (osi_v1) safely and idempotently."""
    from services.semantic_interchange import import_semantic_yaml

    if payload.connection_id is not None:
        _validate_connection_scope(db, payload.connection_id, current_user.tenant_id)
    try:
        result = import_semantic_yaml(
            db,
            tenant_id=current_user.tenant_id,
            yaml_content=payload.yaml_content,
            connection_id=payload.connection_id,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result
