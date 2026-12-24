"""Governance Policies CRUD API, dry-run AST preview, user RLS attributes & PHI/Fintech pack toggles (SI-2.2-B-T02)."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import auth
import models
import schemas
from database import get_db
from dependencies import get_current_user
from services.rls_cls_service import (
    ClsPolicyViolation,
    RlsPolicyViolation,
    apply_rls_and_cls_ast,
    load_known_schema,
    load_policies_for_database,
)

router = APIRouter(prefix="/api/governance", tags=["Governance Policies"])


def _require_governance_admin(current_user: models.User = Depends(get_current_user)) -> models.User:
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="User has no associated tenant.")
    if not auth.can_manage_tenant(current_user):
        raise HTTPException(status_code=403, detail="Admin or Owner role required to manage governance policies.")
    return current_user


def _verify_tenant_database(db: Session, tenant_id: int, database_id: int) -> models.DatabaseConnection:
    conn = (
        db.query(models.DatabaseConnection)
        .filter(
            models.DatabaseConnection.id == database_id,
            models.DatabaseConnection.tenant_id == tenant_id,
        )
        .first()
    )
    if not conn:
        raise HTTPException(status_code=404, detail="Database connection not found.")
    return conn


@router.get("/rls-policies", response_model=List[schemas.RowAccessPolicyOut])
def list_rls_policies(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(_require_governance_admin),
):
    return (
        db.query(models.RowAccessPolicy)
        .filter(models.RowAccessPolicy.tenant_id == current_user.tenant_id)
        .order_by(models.RowAccessPolicy.id.desc())
        .all()
    )


@router.post("/rls-policies", response_model=schemas.RowAccessPolicyOut, status_code=201)
def create_rls_policy(
    payload: schemas.RowAccessPolicyCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(_require_governance_admin),
):
    _verify_tenant_database(db, current_user.tenant_id, payload.database_id)
    row = models.RowAccessPolicy(
        tenant_id=current_user.tenant_id,
        database_id=payload.database_id,
        table_name=payload.table_name.strip(),
        column_name=payload.column_name.strip(),
        attribute_key=payload.attribute_key.strip(),
        operator=payload.operator,
        bypass_roles_json=payload.bypass_roles_json,
        enabled=payload.enabled,
        created_by_user_id=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/rls-policies/{policy_id}", response_model=schemas.RowAccessPolicyOut)
def update_rls_policy(
    policy_id: int,
    payload: schemas.RowAccessPolicyUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(_require_governance_admin),
):
    row = (
        db.query(models.RowAccessPolicy)
        .filter(
            models.RowAccessPolicy.id == policy_id,
            models.RowAccessPolicy.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Row access policy not found.")
    for field_name, val in payload.model_dump(exclude_unset=True).items():
        setattr(row, field_name, val)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/rls-policies/{policy_id}")
def delete_rls_policy(
    policy_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(_require_governance_admin),
):
    row = (
        db.query(models.RowAccessPolicy)
        .filter(
            models.RowAccessPolicy.id == policy_id,
            models.RowAccessPolicy.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Row access policy not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": policy_id}


@router.get("/cls-policies", response_model=List[schemas.ColumnAccessPolicyOut])
def list_cls_policies(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(_require_governance_admin),
):
    return (
        db.query(models.ColumnAccessPolicy)
        .filter(models.ColumnAccessPolicy.tenant_id == current_user.tenant_id)
        .order_by(models.ColumnAccessPolicy.id.desc())
        .all()
    )


@router.post("/cls-policies", response_model=schemas.ColumnAccessPolicyOut, status_code=201)
def create_cls_policy(
    payload: schemas.ColumnAccessPolicyCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(_require_governance_admin),
):
    _verify_tenant_database(db, current_user.tenant_id, payload.database_id)
    row = models.ColumnAccessPolicy(
        tenant_id=current_user.tenant_id,
        database_id=payload.database_id,
        table_name=payload.table_name.strip(),
        column_name=payload.column_name.strip(),
        allowed_roles_json=payload.allowed_roles_json,
        action=payload.action,
        enabled=payload.enabled,
        created_by_user_id=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/cls-policies/{policy_id}", response_model=schemas.ColumnAccessPolicyOut)
def update_cls_policy(
    policy_id: int,
    payload: schemas.ColumnAccessPolicyUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(_require_governance_admin),
):
    row = (
        db.query(models.ColumnAccessPolicy)
        .filter(
            models.ColumnAccessPolicy.id == policy_id,
            models.ColumnAccessPolicy.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Column access policy not found.")
    for field_name, val in payload.model_dump(exclude_unset=True).items():
        setattr(row, field_name, val)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/cls-policies/{policy_id}")
def delete_cls_policy(
    policy_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(_require_governance_admin),
):
    row = (
        db.query(models.ColumnAccessPolicy)
        .filter(
            models.ColumnAccessPolicy.id == policy_id,
            models.ColumnAccessPolicy.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Column access policy not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": policy_id}


@router.post("/policies/preview", response_model=schemas.PolicyDryRunPreviewResponse)
def preview_policies(
    payload: schemas.PolicyDryRunPreviewRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(_require_governance_admin),
):
    conn = _verify_tenant_database(db, current_user.tenant_id, payload.database_id)
    rls_pols, cls_pols = load_policies_for_database(
        db, tenant_id=current_user.tenant_id, database_id=conn.id
    )
    try:
        res = apply_rls_and_cls_ast(
            payload.sql,
            policies_rls=rls_pols,
            policies_cls=cls_pols,
            subject_attributes=payload.subject_attributes,
            subject_role=payload.subject_role,
            dialect=payload.dialect or conn.db_type,
            known_schema=load_known_schema(db, conn.id),
        )
        return schemas.PolicyDryRunPreviewResponse(
            allowed=True,
            rewritten_sql=res.sql,
            injected_predicates=res.injected_predicates,
            blocked_columns=res.blocked_columns,
            masked_columns=res.masked_columns,
            expanded_wildcards=res.expanded_wildcards,
        )
    except (RlsPolicyViolation, ClsPolicyViolation) as exc:
        return schemas.PolicyDryRunPreviewResponse(allowed=False, error=str(exc))


@router.put("/users/{user_id}/rls-attributes")
def update_user_rls_attributes(
    user_id: int,
    payload: schemas.UserRlsAttributesUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(_require_governance_admin),
):
    target = (
        db.query(models.User)
        .filter(
            models.User.id == user_id,
            models.User.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    target.rls_attributes_json = dict(payload.rls_attributes_json or {})
    db.commit()
    return {"user_id": target.id, "rls_attributes_json": target.rls_attributes_json}


@router.get("/pii-redaction-rules", response_model=schemas.PiiRedactionRulesOut)
def get_pii_redaction_rules(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(_require_governance_admin),
):
    policy = (
        db.query(models.SecurityPolicy)
        .filter(models.SecurityPolicy.tenant_id == current_user.tenant_id)
        .first()
    )
    rules = (policy.pii_redaction_rules or {}) if policy else {}
    return schemas.PiiRedactionRulesOut(
        healthcare_phi=bool(rules.get("healthcare_phi", False)),
        fintech=bool(rules.get("fintech", False)),
    )


@router.put("/pii-redaction-rules", response_model=schemas.PiiRedactionRulesOut)
def update_pii_redaction_rules(
    payload: schemas.PiiRedactionRulesUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(_require_governance_admin),
):
    policy = (
        db.query(models.SecurityPolicy)
        .filter(models.SecurityPolicy.tenant_id == current_user.tenant_id)
        .first()
    )
    new_rules = {
        "healthcare_phi": bool(payload.healthcare_phi),
        "fintech": bool(payload.fintech),
    }
    if policy is None:
        policy = models.SecurityPolicy(
            tenant_id=current_user.tenant_id,
            pii_redaction_rules=new_rules,
        )
        db.add(policy)
    else:
        policy.pii_redaction_rules = new_rules
    db.commit()
    return schemas.PiiRedactionRulesOut(**new_rules)
