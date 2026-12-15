"""Billing, subscriptions, Stripe webhook, entitlements & tenant budget policy router (NR-5.2-B)."""

import json
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import get_current_user, require_tenant_admin
from services import billing_service

router = APIRouter(prefix="/api/billing", tags=["billing"])


def _ensure_tenant(user: models.User) -> int:
    if not user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not associated with an active tenant",
        )
    return user.tenant_id


def _client_ip(request: Request) -> Optional[str]:
    return request.client.host if request.client else None


@router.get("/plans", response_model=schemas.PlansCatalogResponse)
def list_billing_plans(
    current_user: models.User = Depends(get_current_user),
):
    return billing_service.get_plans_catalog()


@router.get("/overview", response_model=schemas.BillingOverviewResponse)
def get_billing_overview(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return billing_service.get_billing_overview(db, tenant_id)


@router.post("/checkout-session", response_model=schemas.CheckoutSessionOut)
def create_checkout_session(
    payload: schemas.CheckoutSessionRequest,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return billing_service.create_checkout_session(
        db=db,
        tenant_id=tenant_id,
        payload=payload,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )


@router.post("/portal-session", response_model=schemas.PortalSessionOut)
def create_portal_session(
    payload: schemas.PortalSessionRequest,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return billing_service.create_portal_session(
        db=db,
        tenant_id=tenant_id,
        return_url=payload.return_url,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    stripe_signature: Optional[str] = Header(default=None, alias="Stripe-Signature"),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    billing_service.verify_stripe_webhook_signature(raw_body, stripe_signature)
    try:
        event = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Invalid webhook JSON payload")
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Webhook payload must be a JSON object")
    return billing_service.process_stripe_webhook_event(db, event)


@router.post("/reconcile", response_model=schemas.SubscriptionReconcileOut)
def reconcile_subscription(
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return billing_service.reconcile_tenant_subscription(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )


@router.get("/budget", response_model=schemas.TenantBudgetPolicyOut)
def get_tenant_budget(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return billing_service.get_budget_policy_out(db, tenant_id)


@router.put("/budget", response_model=schemas.TenantBudgetPolicyOut)
def update_tenant_budget(
    payload: schemas.TenantBudgetPolicyUpdate,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return billing_service.upsert_budget_policy(
        db=db,
        tenant_id=tenant_id,
        payload=payload,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )


@router.get("/invoices", response_model=List[schemas.InvoiceOut])
def list_billing_invoices(
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return billing_service.list_tenant_invoices(db, tenant_id)


@router.post("/checkout-session/confirm", response_model=schemas.CheckoutSessionConfirmOut)
def confirm_checkout_session(
    payload: schemas.CheckoutSessionConfirmRequest,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return billing_service.confirm_checkout_session(
        db=db,
        tenant_id=tenant_id,
        session_id=payload.session_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )


@router.post("/sandbox/complete", response_model=schemas.SandboxCheckoutCompleteOut)
def complete_sandbox_checkout(
    payload: schemas.SandboxCheckoutCompleteRequest,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return billing_service.complete_sandbox_checkout(
        db=db,
        tenant_id=tenant_id,
        payload=payload,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )


@router.post("/subscription/cancel", response_model=schemas.SubscriptionLifecycleOut)
def cancel_subscription(
    payload: schemas.SubscriptionCancelRequest,
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return billing_service.cancel_tenant_subscription(
        db=db,
        tenant_id=tenant_id,
        immediate=payload.immediate,
        reason=payload.reason,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )


@router.post("/subscription/resume", response_model=schemas.SubscriptionLifecycleOut)
def resume_subscription(
    request: Request,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return billing_service.resume_tenant_subscription(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        ip_address=_client_ip(request),
    )


@router.get("/invoices/{invoice_id}/receipt", response_model=schemas.InvoiceReceiptOut)
def get_invoice_receipt(
    invoice_id: int,
    current_user: models.User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    tenant_id = _ensure_tenant(current_user)
    return billing_service.get_invoice_receipt(db, tenant_id, invoice_id)
