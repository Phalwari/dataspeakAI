"""Usage ledger, reservation reconciliation, and resource-health router (NR-3.1-B)."""

import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

import auth
import models
import schemas
from database import get_db
from dependencies import get_current_user, require_tenant_admin
from services import usage_ledger_service

router = APIRouter(tags=["usage"])

_PERIOD_PATTERN = re.compile(r"^\d{4}-\d{2}$")


def _ensure_tenant(user: models.User) -> int:
    if not user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not associated with an active tenant",
        )
    return user.tenant_id


@router.get("/api/usage/ledger", response_model=schemas.UsageLedgerResponse)
def get_usage_ledger(
    period: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    if period is not None and period.strip() and not _PERIOD_PATTERN.match(period.strip()):
        raise HTTPException(status_code=422, detail="period must be in YYYY-MM format")

    # Members see their own entries plus organization-level ones with no member
    # (widget visitors, schedules), so the items agree with the tenant-wide summary.
    scoped_user_id = None if auth.can_manage_tenant(current_user) else current_user.id
    return usage_ledger_service.get_usage_ledger(
        db=db,
        tenant_id=tenant_id,
        billing_period=period.strip() if period and period.strip() else None,
        status_filter=status_filter,
        user_id=scoped_user_id,
        limit=limit,
        offset=offset,
        include_tenant_level=scoped_user_id is not None,
    )


@router.post("/api/usage/reconcile", response_model=schemas.UsageReconcileResponse)
def reconcile_usage_reservations(
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return usage_ledger_service.reconcile_abandoned_reservations(db, tenant_id=tenant_id)


@router.get("/api/system/resource-health", response_model=schemas.ResourceHealthResponse)
def get_resource_health(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    is_platform = auth.is_platform_staff(current_user)
    is_tenant_admin = auth.can_manage_tenant(current_user)
    if not (is_platform or is_tenant_admin):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant or platform administrator privileges required",
        )
    scoped_tenant_id = None if is_platform else _ensure_tenant(current_user)
    return usage_ledger_service.get_resource_health_snapshot(db, tenant_id=scoped_tenant_id)
