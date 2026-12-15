"""Subscriptions, Stripe REST/HMAC webhook billing, entitlements & measured-spend budgets (NR-5.2-B)."""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlparse

import httpx
from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import auth
import models
import schemas
from services import audit_service, usage_ledger_service

PLAN_VERSION = 1
DEFAULT_CURRENCY = "usd"
GRACE_PERIOD_DAYS = 7

PLAN_CATALOG: Dict[str, Dict[str, Any]] = {
    "free": {
        "plan_tier": "free",
        "display_name": "Starter",
        "unit_amount_minor": 0,
        "currency": DEFAULT_CURRENCY,
        "monthly_tokens": 500_000,
        "monthly_billable_units": 500,
        "max_databases": 2,
        "features": {
            "sso_oidc": False,
            "scim": False,
            "scheduled_reports": False,
            "custom_budgets": True,
        },
    },
    "pro": {
        "plan_tier": "pro",
        "display_name": "Pro",
        "unit_amount_minor": 4900,
        "currency": DEFAULT_CURRENCY,
        "monthly_tokens": 2_500_000,
        "monthly_billable_units": 5_000,
        "max_databases": 15,
        "features": {
            "sso_oidc": True,
            "scim": False,
            "scheduled_reports": True,
            "custom_budgets": True,
        },
    },
    "enterprise": {
        "plan_tier": "enterprise",
        "display_name": "Enterprise",
        "unit_amount_minor": 19900,
        "currency": DEFAULT_CURRENCY,
        "monthly_tokens": 10_000_000,
        "monthly_billable_units": 50_000,
        "max_databases": 100,
        "features": {
            "sso_oidc": True,
            "scim": True,
            "scheduled_reports": True,
            "custom_budgets": True,
        },
    },
}


class BudgetExceededError(RuntimeError):
    """Raised when a tenant's measured spend exceeds its hard monthly budget with action='reject'."""

    def __init__(self, detail: str, *, measured_spend_minor: int, monthly_budget_minor: int):
        super().__init__(detail)
        self.detail = detail
        self.measured_spend_minor = measured_spend_minor
        self.monthly_budget_minor = monthly_budget_minor


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_naive_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return _as_utc(dt).replace(tzinfo=None)


def _from_unix_ts(ts: Any) -> Optional[datetime]:
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OSError):
        return None


def _usd_to_minor(amount_usd: float) -> int:
    dec = Decimal(str(amount_usd or 0.0)) * Decimal("100")
    return int(dec.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def normalize_plan_tier(raw: Optional[str]) -> str:
    val = (raw or "free").strip().lower()
    if val in ("starter", "free"):
        return "free"
    if val in ("pro", "growth"):
        return "pro"
    if val == "enterprise":
        return "enterprise"
    return "free"


def _stripe_price_for_tier(plan_tier: str) -> str:
    if plan_tier == "pro":
        return os.getenv("STRIPE_PRICE_PRO", "price_pro_monthly_v1")
    if plan_tier == "enterprise":
        return os.getenv("STRIPE_PRICE_ENTERPRISE", "price_enterprise_monthly_v1")
    return os.getenv("STRIPE_PRICE_FREE", "price_free_v1")


def _tier_from_stripe_price(price_id: Optional[str]) -> Optional[str]:
    if not price_id:
        return None
    if price_id == _stripe_price_for_tier("pro") or "pro" in price_id.lower():
        return "pro"
    if price_id == _stripe_price_for_tier("enterprise") or "enterprise" in price_id.lower():
        return "enterprise"
    if price_id == _stripe_price_for_tier("free") or "free" in price_id.lower():
        return "free"
    return None


def _validate_http_url(url: str, field_name: str) -> str:
    cleaned = (url or "").strip()
    if not cleaned or any(c.isspace() for c in cleaned):
        raise HTTPException(status_code=422, detail=f"Invalid {field_name}")
    parsed = urlparse(cleaned)
    if (parsed.scheme or "").lower() not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=422, detail=f"{field_name} must be an http or https URL")
    return cleaned


def get_billing_mode() -> str:
    return "live" if os.getenv("STRIPE_SECRET_KEY", "").strip() else "test"


def get_gateway_mode() -> str:
    key = os.getenv("STRIPE_SECRET_KEY", "").strip()
    if not key:
        return "sandbox"
    if key.startswith("sk_test_"):
        return "stripe_test"
    return "stripe_live"


def _sandbox_signing_key() -> bytes:
    secret = os.getenv("SECRET_KEY", "").strip() or getattr(auth, "SECRET_KEY", "")
    if not secret:
        raise RuntimeError("SECRET_KEY is required for sandbox checkout signing")
    return secret.encode("utf-8")


def _sandbox_checkout_origin(success_url: str) -> str:
    frontend_url = os.getenv("FRONTEND_URL", "").strip().rstrip("/")
    if frontend_url:
        parsed_env = urlparse(frontend_url)
        if parsed_env.scheme in ("http", "https") and parsed_env.netloc:
            return frontend_url
    parsed = urlparse(success_url)
    return f"{parsed.scheme}://{parsed.netloc}"


def mint_sandbox_session_token(
    *,
    tenant_id: int,
    plan_tier: str,
    success_url: str,
    cancel_url: str,
    ttl_seconds: int = 1800,
) -> str:
    payload = {
        "t": tenant_id,
        "p": plan_tier,
        "s": success_url,
        "c": cancel_url,
        "n": secrets.token_hex(8),
        "e": int(time.time()) + ttl_seconds,
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(_sandbox_signing_key(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"cs_test_{b64}.{sig}"


def verify_sandbox_session_token(session_id: str, expected_tenant_id: int) -> Dict[str, Any]:
    raw_token = (session_id or "").strip()
    if not raw_token.startswith("cs_test_") or "." not in raw_token:
        raise HTTPException(status_code=400, detail="Invalid sandbox checkout session token")
    body = raw_token[len("cs_test_") :]
    b64_part, sig_part = body.rsplit(".", 1)
    expected_sig = hmac.new(_sandbox_signing_key(), b64_part.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig_part, expected_sig):
        raise HTTPException(status_code=400, detail="Invalid sandbox checkout session signature")
    try:
        padded = b64_part + "=" * ((4 - len(b64_part) % 4) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Malformed sandbox checkout session payload")
    if int(payload.get("e") or 0) < int(time.time()):
        raise HTTPException(status_code=400, detail="Sandbox checkout session has expired")
    if int(payload.get("t") or 0) != int(expected_tenant_id):
        raise HTTPException(status_code=403, detail="Checkout session does not belong to this tenant")
    return payload


def get_plans_catalog() -> Dict[str, Any]:
    return {
        "plan_version": PLAN_VERSION,
        "currency": DEFAULT_CURRENCY,
        "plans": [PLAN_CATALOG["free"], PLAN_CATALOG["pro"], PLAN_CATALOG["enterprise"]],
    }


def get_or_init_subscription(db: Session, tenant_id: int) -> models.Subscription:
    sub = (
        db.query(models.Subscription)
        .filter(models.Subscription.tenant_id == tenant_id)
        .order_by(models.Subscription.id.desc())
        .first()
    )
    if sub:
        return sub

    tenant = db.query(models.Tenant).filter(models.Tenant.id == tenant_id).first()
    tier = normalize_plan_tier(getattr(tenant, "plan", None) if tenant else None)
    spec = PLAN_CATALOG[tier]
    sub = models.Subscription(
        tenant_id=tenant_id,
        plan_tier=tier,
        plan_version=PLAN_VERSION,
        status="active",
        currency=DEFAULT_CURRENCY,
        unit_amount_minor=spec["unit_amount_minor"],
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


def _effective_tier_for_subscription(sub: models.Subscription, now: Optional[datetime] = None) -> str:
    now_utc = now or _utc_now()
    tier = normalize_plan_tier(sub.plan_tier)
    sub_status = (sub.status or "active").lower()

    if sub_status in ("active", "trialing"):
        if sub.cancel_at_period_end and sub.current_period_end and _as_utc(sub.current_period_end) <= now_utc:
            return "free"
        return tier

    if sub_status == "past_due":
        if sub.grace_period_ends_at and _as_utc(sub.grace_period_ends_at) <= now_utc:
            return "free"
        return tier

    if sub_status in ("canceled", "cancelled", "unpaid", "incomplete_expired"):
        if sub.current_period_end and _as_utc(sub.current_period_end) > now_utc and sub_status in ("canceled", "cancelled"):
            return tier
        return "free"

    return tier


def get_effective_entitlements(db: Session, tenant_id: int) -> Dict[str, Any]:
    sub = get_or_init_subscription(db, tenant_id)
    effective_tier = _effective_tier_for_subscription(sub)
    spec = PLAN_CATALOG[effective_tier].copy()
    spec["features"] = dict(spec["features"])

    if (
        sub.stripe_id
        or sub.stripe_customer_id
        or (sub.last_event_created or 0) > 0
        or (sub.checkout_mode or "") == "sandbox"
    ):
        spec["quota_source"] = "subscription"
    else:
        tenant = db.query(models.Tenant).filter(models.Tenant.id == tenant_id).first()
        spec["quota_source"] = "plan_policy" if (tenant and getattr(tenant, "plan", None)) else "default"

    return spec


def create_checkout_session(
    db: Session,
    tenant_id: int,
    payload: schemas.CheckoutSessionRequest,
    *,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    plan_tier = payload.plan_tier
    if plan_tier not in ("pro", "enterprise"):
        raise HTTPException(status_code=400, detail="Checkout only supports 'pro' or 'enterprise' plans")

    success_url = _validate_http_url(payload.success_url, "success_url")
    cancel_url = _validate_http_url(payload.cancel_url, "cancel_url")

    sub = get_or_init_subscription(db, tenant_id)
    spec = PLAN_CATALOG[plan_tier]
    price_id = _stripe_price_for_tier(plan_tier)
    mode = get_billing_mode()
    idempotency_key = payload.idempotency_key or f"chk-{tenant_id}-{plan_tier}-{secrets.token_hex(8)}"

    if mode == "live":
        secret_key = os.getenv("STRIPE_SECRET_KEY", "").strip()
        form_data = {
            "mode": "subscription",
            "line_items[0][price]": price_id,
            "line_items[0][quantity]": "1",
            "success_url": success_url,
            "cancel_url": cancel_url,
            "client_reference_id": str(tenant_id),
            "metadata[tenant_id]": str(tenant_id),
            "metadata[plan_tier]": plan_tier,
        }
        if sub.stripe_customer_id:
            form_data["customer"] = sub.stripe_customer_id

        try:
            resp = httpx.post(
                "https://api.stripe.com/v1/checkout/sessions",
                data=form_data,
                headers={
                    "Authorization": f"Bearer {secret_key}",
                    "Idempotency-Key": idempotency_key,
                },
                timeout=10.0,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Stripe checkout session creation failed: {exc}")

        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail="Stripe rejected checkout session creation")
        data = resp.json()
        session_id = data["id"]
        checkout_url = data["url"]
    else:
        session_id = mint_sandbox_session_token(
            tenant_id=tenant_id,
            plan_tier=plan_tier,
            success_url=success_url,
            cancel_url=cancel_url,
        )
        origin = _sandbox_checkout_origin(success_url)
        checkout_url = f"{origin}/checkout/sandbox/{quote(session_id, safe='')}?plan_tier={plan_tier}"

    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="billing.checkout_session_created",
        target_type="subscription",
        target_id=str(sub.id),
        ip_address=ip_address,
        details={"plan_tier": plan_tier, "mode": mode, "gateway_mode": get_gateway_mode(), "checkout_session_id": session_id},
    )

    return {
        "checkout_session_id": session_id,
        "checkout_url": checkout_url,
        "plan_tier": plan_tier,
        "unit_amount_minor": spec["unit_amount_minor"],
        "currency": spec["currency"],
        "mode": mode,
        "gateway_mode": get_gateway_mode(),
    }


def _reference_hash(reference_id: str) -> str:
    return hashlib.sha256(reference_id.encode("utf-8")).hexdigest()[:24]


def activate_subscription_checkout(
    db: Session,
    *,
    tenant_id: int,
    plan_tier: str,
    reference_id: str,
    checkout_mode: str,
    stripe_subscription_id: Optional[str] = None,
    stripe_customer_id: Optional[str] = None,
    stripe_price_id: Optional[str] = None,
    stripe_invoice_id_override: Optional[str] = None,
    current_period_end: Optional[datetime] = None,
    payment_method: str = "card",
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    normalized_tier = normalize_plan_tier(plan_tier)
    if normalized_tier not in ("pro", "enterprise"):
        raise HTTPException(status_code=400, detail="Only 'pro' or 'enterprise' plans can be activated via checkout")

    spec = PLAN_CATALOG[normalized_tier]
    now = _utc_now()
    ref_hash = _reference_hash(f"{tenant_id}:{reference_id}")
    inv_key = stripe_invoice_id_override or f"inv_{ref_hash}"
    pi_key = f"pi_{ref_hash}"
    receipt_num = f"RCP-{now.strftime('%Y%m')}-{ref_hash[:8].upper()}"

    sub = get_or_init_subscription(db, tenant_id)
    existing_inv = (
        db.query(models.Invoice)
        .filter(
            models.Invoice.stripe_invoice_id == inv_key,
            models.Invoice.tenant_id == tenant_id,
        )
        .first()
    )
    if existing_inv and (existing_inv.status or "").lower() == "paid":
        existing_pay = (
            db.query(models.Payment)
            .filter(models.Payment.invoice_id == existing_inv.id)
            .first()
        )
        return {
            "already_processed": True,
            "subscription": sub,
            "invoice": existing_inv,
            "payment": existing_pay,
        }

    period_end = current_period_end or _to_naive_utc(now + timedelta(days=30))
    sub.plan_tier = normalized_tier
    sub.status = "active"
    sub.checkout_mode = checkout_mode
    sub.unit_amount_minor = spec["unit_amount_minor"]
    sub.currency = spec["currency"]
    sub.cancel_at_period_end = False
    sub.grace_period_ends_at = None
    sub.current_period_end = period_end
    sub.last_event_created = max(sub.last_event_created or 0, int(time.time()))
    if stripe_subscription_id:
        sub.stripe_id = stripe_subscription_id
    if stripe_customer_id:
        sub.stripe_customer_id = stripe_customer_id
    if stripe_price_id:
        sub.stripe_price_id = stripe_price_id
    elif checkout_mode == "stripe":
        sub.stripe_price_id = _stripe_price_for_tier(normalized_tier)

    _sync_tenant_plan_name(db, tenant_id, normalized_tier)

    inv = existing_inv or models.Invoice(
        subscription_id=sub.id,
        tenant_id=tenant_id,
        stripe_invoice_id=inv_key,
    )
    inv.receipt_number = inv.receipt_number or receipt_num
    inv.amount_due = round(spec["unit_amount_minor"] / 100.0, 2)
    inv.amount_due_minor = spec["unit_amount_minor"]
    inv.amount_paid_minor = spec["unit_amount_minor"]
    inv.currency = spec["currency"]
    inv.billing_period_start = _to_naive_utc(now)
    inv.billing_period_end = period_end
    inv.status = "paid"
    inv.failure_reason = None
    if existing_inv is None:
        db.add(inv)
    db.flush()

    pay = (
        db.query(models.Payment)
        .filter(models.Payment.stripe_payment_intent_id == pi_key)
        .first()
    )
    if pay is None:
        pay = models.Payment(
            invoice_id=inv.id,
            tenant_id=tenant_id,
            stripe_payment_intent_id=pi_key,
            payment_method=payment_method,
            status="succeeded",
            amount_minor=spec["unit_amount_minor"],
            currency=spec["currency"],
            transaction_id=pi_key,
        )
        db.add(pay)

    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="billing.subscription_activated",
        target_type="subscription",
        target_id=str(sub.id),
        ip_address=ip_address,
        details={
            "plan_tier": normalized_tier,
            "checkout_mode": checkout_mode,
            "invoice_id": inv.id,
            "receipt_number": inv.receipt_number,
        },
        commit=False,
    )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing_inv = (
            db.query(models.Invoice)
            .filter(models.Invoice.stripe_invoice_id == inv_key)
            .first()
        )
        sub = get_or_init_subscription(db, tenant_id)
        return {
            "already_processed": True,
            "subscription": sub,
            "invoice": existing_inv,
            "payment": None,
        }

    db.refresh(sub)
    db.refresh(inv)
    return {
        "already_processed": False,
        "subscription": sub,
        "invoice": inv,
        "payment": pay,
    }


def confirm_checkout_session(
    db: Session,
    *,
    tenant_id: int,
    session_id: str,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    clean_session_id = (session_id or "").strip()
    if clean_session_id.startswith("cs_test_") and "." in clean_session_id:
        payload = verify_sandbox_session_token(clean_session_id, tenant_id)
        ref_hash = _reference_hash(f"{tenant_id}:{payload['n']}")
        inv_key = f"inv_{ref_hash}"
        sub = get_or_init_subscription(db, tenant_id)
        inv = (
            db.query(models.Invoice)
            .filter(models.Invoice.stripe_invoice_id == inv_key, models.Invoice.tenant_id == tenant_id)
            .first()
        )
        if inv and (inv.status or "").lower() == "paid":
            return {
                "status": "already_active",
                "plan_tier": sub.plan_tier,
                "checkout_mode": sub.checkout_mode or "sandbox",
                "invoice_id": inv.id,
                "receipt_number": inv.receipt_number,
                "subscription": sub,
            }
        return {
            "status": "pending",
            "plan_tier": sub.plan_tier,
            "checkout_mode": sub.checkout_mode or "sandbox",
            "invoice_id": None,
            "receipt_number": None,
            "subscription": sub,
        }

    secret_key = os.getenv("STRIPE_SECRET_KEY", "").strip()
    if not secret_key:
        raise HTTPException(status_code=400, detail="Stripe secret key is not configured for session confirmation")

    try:
        resp = httpx.get(
            f"https://api.stripe.com/v1/checkout/sessions/{clean_session_id}",
            headers={"Authorization": f"Bearer {secret_key}"},
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to verify Stripe checkout session: {exc}")

    if resp.status_code >= 400:
        raise HTTPException(status_code=400, detail="Stripe checkout session could not be verified")

    data = resp.json()
    metadata = data.get("metadata") or {}
    ref_tenant = str(data.get("client_reference_id") or metadata.get("tenant_id") or "").strip()
    if ref_tenant and ref_tenant != str(tenant_id):
        raise HTTPException(status_code=403, detail="Stripe checkout session belongs to another tenant")

    if (data.get("payment_status") or "").lower() != "paid":
        sub = get_or_init_subscription(db, tenant_id)
        return {
            "status": "pending",
            "plan_tier": sub.plan_tier,
            "checkout_mode": sub.checkout_mode or "stripe",
            "invoice_id": None,
            "receipt_number": None,
            "subscription": sub,
        }

    plan_tier = normalize_plan_tier(metadata.get("plan_tier") or "pro")
    if plan_tier == "free":
        plan_tier = "pro"
    stripe_invoice_id = str(data.get("invoice")) if data.get("invoice") else None
    result = activate_subscription_checkout(
        db,
        tenant_id=tenant_id,
        plan_tier=plan_tier,
        reference_id=clean_session_id,
        checkout_mode="stripe",
        stripe_subscription_id=str(data.get("subscription")) if data.get("subscription") else None,
        stripe_customer_id=str(data.get("customer")) if data.get("customer") else None,
        stripe_invoice_id_override=stripe_invoice_id,
        payment_method="stripe",
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        ip_address=ip_address,
    )
    inv = result["invoice"]
    sub = result["subscription"]
    return {
        "status": "already_active" if result["already_processed"] else "activated",
        "plan_tier": sub.plan_tier,
        "checkout_mode": sub.checkout_mode or "stripe",
        "invoice_id": inv.id if inv else None,
        "receipt_number": inv.receipt_number if inv else None,
        "subscription": sub,
    }


def complete_sandbox_checkout(
    db: Session,
    *,
    tenant_id: int,
    payload: schemas.SandboxCheckoutCompleteRequest,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    token_data = verify_sandbox_session_token(payload.session_id, tenant_id)
    plan_tier = normalize_plan_tier(token_data.get("p"))
    if plan_tier not in ("pro", "enterprise"):
        raise HTTPException(status_code=400, detail="Invalid plan tier in sandbox session")

    digits = re.sub(r"\D", "", payload.card_number or "")
    spec = PLAN_CATALOG[plan_tier]

    if digits.startswith("4000"):
        sub = get_or_init_subscription(db, tenant_id)
        fail_ref = f"fail_{secrets.token_hex(8)}"
        inv = models.Invoice(
            subscription_id=sub.id,
            tenant_id=tenant_id,
            stripe_invoice_id=f"inv_{fail_ref}",
            amount_due=round(spec["unit_amount_minor"] / 100.0, 2),
            amount_due_minor=spec["unit_amount_minor"],
            amount_paid_minor=0,
            currency=spec["currency"],
            status="failed",
            failure_reason="Your card was declined.",
        )
        db.add(inv)
        db.flush()
        db.add(
            models.Payment(
                invoice_id=inv.id,
                tenant_id=tenant_id,
                stripe_payment_intent_id=f"pi_{fail_ref}",
                payment_method="sandbox_card",
                status="failed",
                amount_minor=spec["unit_amount_minor"],
                currency=spec["currency"],
                transaction_id=f"pi_{fail_ref}",
                failure_message="Your card was declined.",
            )
        )
        audit_service.record_audit_event(
            db=db,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            action="billing.sandbox_payment_declined",
            target_type="subscription",
            target_id=str(sub.id),
            ip_address=ip_address,
            details={"plan_tier": plan_tier, "invoice_id": inv.id},
            commit=False,
        )
        db.commit()
        raise HTTPException(
            status_code=402,
            detail="Card declined: test card 4000 simulates a declined payment.",
        )

    if not digits.startswith("4242"):
        raise HTTPException(
            status_code=400,
            detail="Unsupported sandbox test card. Use 4242... to approve or 4000... to decline.",
        )

    result = activate_subscription_checkout(
        db,
        tenant_id=tenant_id,
        plan_tier=plan_tier,
        reference_id=str(token_data["n"]),
        checkout_mode="sandbox",
        payment_method="sandbox_card",
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        ip_address=ip_address,
    )
    inv = result["invoice"]
    success_url = str(token_data["s"])
    sep = "&" if "?" in success_url else "?"
    redirect_url = f"{success_url}{sep}session_id={quote(payload.session_id, safe='')}&plan_tier={plan_tier}"
    return {
        "status": "succeeded",
        "plan_tier": plan_tier,
        "invoice_id": inv.id,
        "receipt_number": inv.receipt_number or f"RCP-{inv.id:06d}",
        "redirect_url": redirect_url,
    }


def cancel_tenant_subscription(
    db: Session,
    *,
    tenant_id: int,
    immediate: bool = False,
    reason: Optional[str] = None,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> models.Subscription:
    sub = get_or_init_subscription(db, tenant_id)
    if normalize_plan_tier(sub.plan_tier) == "free" and (sub.status or "").lower() in ("active", "canceled", "cancelled"):
        raise HTTPException(status_code=400, detail="Tenant is already on the Starter (Free) plan")

    secret_key = os.getenv("STRIPE_SECRET_KEY", "").strip()
    if secret_key and sub.stripe_id:
        try:
            if immediate:
                resp = httpx.delete(
                    f"https://api.stripe.com/v1/subscriptions/{sub.stripe_id}",
                    headers={"Authorization": f"Bearer {secret_key}"},
                    timeout=10.0,
                )
            else:
                resp = httpx.post(
                    f"https://api.stripe.com/v1/subscriptions/{sub.stripe_id}",
                    data={"cancel_at_period_end": "true"},
                    headers={"Authorization": f"Bearer {secret_key}"},
                    timeout=10.0,
                )
            if resp.status_code >= 400:
                raise HTTPException(status_code=502, detail="Stripe failed to update subscription cancellation")
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Stripe cancellation request failed: {exc}")

    now_naive = _to_naive_utc(_utc_now())
    if immediate:
        sub.plan_tier = "free"
        sub.status = "canceled"
        sub.unit_amount_minor = 0
        sub.cancel_at_period_end = False
        sub.grace_period_ends_at = None
        sub.current_period_end = now_naive
        _sync_tenant_plan_name(db, tenant_id, "free")
    else:
        sub.cancel_at_period_end = True
        if sub.current_period_end is None:
            sub.current_period_end = _to_naive_utc(_utc_now() + timedelta(days=30))

    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="billing.subscription_canceled",
        target_type="subscription",
        target_id=str(sub.id),
        ip_address=ip_address,
        details={"immediate": immediate, "reason": reason, "plan_tier": sub.plan_tier},
        commit=False,
    )
    db.commit()
    db.refresh(sub)
    return sub


def resume_tenant_subscription(
    db: Session,
    *,
    tenant_id: int,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> models.Subscription:
    sub = get_or_init_subscription(db, tenant_id)
    if not sub.cancel_at_period_end:
        raise HTTPException(status_code=400, detail="Subscription is not scheduled for cancellation")

    secret_key = os.getenv("STRIPE_SECRET_KEY", "").strip()
    if secret_key and sub.stripe_id:
        try:
            resp = httpx.post(
                f"https://api.stripe.com/v1/subscriptions/{sub.stripe_id}",
                data={"cancel_at_period_end": "false"},
                headers={"Authorization": f"Bearer {secret_key}"},
                timeout=10.0,
            )
            if resp.status_code >= 400:
                raise HTTPException(status_code=502, detail="Stripe failed to resume subscription")
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Stripe resume request failed: {exc}")

    sub.cancel_at_period_end = False
    sub.status = "active"
    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="billing.subscription_resumed",
        target_type="subscription",
        target_id=str(sub.id),
        ip_address=ip_address,
        details={"plan_tier": sub.plan_tier},
        commit=False,
    )
    db.commit()
    db.refresh(sub)
    return sub


def get_invoice_receipt(db: Session, tenant_id: int, invoice_id: int) -> Dict[str, Any]:
    inv = (
        db.query(models.Invoice)
        .filter(models.Invoice.id == invoice_id, models.Invoice.tenant_id == tenant_id)
        .first()
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")

    sub = (
        db.query(models.Subscription)
        .filter(models.Subscription.id == inv.subscription_id)
        .first()
    )
    tenant = db.query(models.Tenant).filter(models.Tenant.id == tenant_id).first()
    payment = (
        db.query(models.Payment)
        .filter(models.Payment.invoice_id == inv.id)
        .order_by(models.Payment.id.desc())
        .first()
    )

    plan_tier = normalize_plan_tier(sub.plan_tier if sub else None)
    spec = PLAN_CATALOG[plan_tier]
    created_at = inv.created_at or _to_naive_utc(_utc_now())
    receipt_number = inv.receipt_number or f"RCP-{created_at.strftime('%Y%m')}-{inv.id:06d}"

    return {
        "invoice_id": inv.id,
        "receipt_number": receipt_number,
        "tenant_name": tenant.name if tenant else f"Tenant #{tenant_id}",
        "plan_tier": plan_tier,
        "plan_display_name": spec["display_name"],
        "amount_due_minor": int(inv.amount_due_minor or 0),
        "amount_paid_minor": int(inv.amount_paid_minor or 0),
        "currency": inv.currency or DEFAULT_CURRENCY,
        "status": inv.status or "paid",
        "checkout_mode": (sub.checkout_mode if sub and sub.checkout_mode else "stripe"),
        "payment_method": payment.payment_method if payment else None,
        "transaction_id": payment.transaction_id if payment else None,
        "billing_period_start": inv.billing_period_start,
        "billing_period_end": inv.billing_period_end,
        "created_at": created_at,
    }


def create_portal_session(
    db: Session,
    tenant_id: int,
    return_url: str,
    *,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    safe_return = _validate_http_url(return_url, "return_url")
    sub = get_or_init_subscription(db, tenant_id)
    mode = get_billing_mode()

    if mode == "live":
        if not sub.stripe_customer_id:
            raise HTTPException(status_code=400, detail="No Stripe customer associated with this tenant yet")
        secret_key = os.getenv("STRIPE_SECRET_KEY", "").strip()
        try:
            resp = httpx.post(
                "https://api.stripe.com/v1/billing_portal/sessions",
                data={"customer": sub.stripe_customer_id, "return_url": safe_return},
                headers={"Authorization": f"Bearer {secret_key}"},
                timeout=10.0,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Stripe portal session creation failed: {exc}")
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail="Stripe rejected portal session creation")
        portal_url = resp.json()["url"]
    else:
        if not sub.stripe_customer_id:
            sub.stripe_customer_id = f"cus_test_{tenant_id}"
            db.commit()
        sep = "&" if "?" in safe_return else "?"
        portal_url = f"{safe_return}{sep}portal_session=bps_test_{secrets.token_hex(8)}"

    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="billing.portal_session_created",
        target_type="subscription",
        target_id=str(sub.id),
        ip_address=ip_address,
        details={"mode": mode},
    )
    return {"portal_url": portal_url, "mode": mode}


def verify_stripe_webhook_signature(
    raw_body: bytes,
    sig_header: Optional[str],
    *,
    tolerance_seconds: int = 300,
    now_ts: Optional[int] = None,
) -> None:
    """Verify Stripe-Signature: t=...,v1=... using Python stdlib hmac/hashlib with 300s tolerance."""
    secret = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
    if not secret:
        raise HTTPException(status_code=500, detail="STRIPE_WEBHOOK_SECRET is not configured")

    if not sig_header or not sig_header.strip():
        raise HTTPException(status_code=400, detail="Missing Stripe-Signature header")

    timestamp_str: Optional[str] = None
    v1_sigs: List[str] = []
    for part in sig_header.split(","):
        kv = part.strip().split("=", 1)
        if len(kv) != 2:
            continue
        k, v = kv[0].strip(), kv[1].strip()
        if k == "t":
            timestamp_str = v
        elif k == "v1":
            v1_sigs.append(v)

    if not timestamp_str or not v1_sigs:
        raise HTTPException(status_code=400, detail="Malformed Stripe-Signature header")

    try:
        ts_val = int(timestamp_str)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid timestamp in Stripe-Signature header")

    current_ts = int(now_ts if now_ts is not None else time.time())
    if abs(current_ts - ts_val) > tolerance_seconds:
        raise HTTPException(status_code=400, detail="Stripe webhook signature timestamp outside tolerance")

    signed_payload = f"{timestamp_str}.".encode("utf-8") + raw_body
    expected_sig = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()

    if not any(hmac.compare_digest(expected_sig, candidate) for candidate in v1_sigs):
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook signature")


def _sync_tenant_plan_name(db: Session, tenant_id: int, effective_tier: str) -> None:
    tenant = db.query(models.Tenant).filter(models.Tenant.id == tenant_id).first()
    if tenant and effective_tier in PLAN_CATALOG:
        tenant.plan = PLAN_CATALOG[effective_tier]["display_name"]


def _resolve_webhook_tenant_and_sub(
    db: Session, data_obj: Dict[str, Any]
) -> tuple[Optional[int], Optional[models.Subscription]]:
    metadata = data_obj.get("metadata") or {}
    tenant_id = None
    if metadata.get("tenant_id") is not None:
        try:
            tenant_id = int(metadata["tenant_id"])
        except (TypeError, ValueError):
            tenant_id = None
    if tenant_id is None and data_obj.get("client_reference_id") is not None:
        try:
            tenant_id = int(data_obj["client_reference_id"])
        except (TypeError, ValueError):
            tenant_id = None

    stripe_sub_id = data_obj.get("subscription") or (
        data_obj.get("id") if str(data_obj.get("object") or "") == "subscription" else None
    )
    stripe_customer_id = data_obj.get("customer")

    sub = None
    if stripe_sub_id:
        sub = db.query(models.Subscription).filter(models.Subscription.stripe_id == str(stripe_sub_id)).first()
    if not sub and stripe_customer_id:
        sub = (
            db.query(models.Subscription)
            .filter(models.Subscription.stripe_customer_id == str(stripe_customer_id))
            .order_by(models.Subscription.id.desc())
            .first()
        )
    if not sub and tenant_id is not None:
        sub = get_or_init_subscription(db, tenant_id)

    if sub and tenant_id is None:
        tenant_id = sub.tenant_id

    return tenant_id, sub


def _extract_tier_from_event_obj(data_obj: Dict[str, Any], fallback_tier: str = "free") -> tuple[str, Optional[str]]:
    metadata = data_obj.get("metadata") or {}
    price_id = None
    items = (data_obj.get("items") or {}).get("data") or []
    if items and isinstance(items, list):
        price_obj = items[0].get("price") or {}
        if isinstance(price_obj, dict):
            price_id = price_obj.get("id")

    if metadata.get("plan_tier"):
        return normalize_plan_tier(str(metadata["plan_tier"])), price_id

    tier_from_price = _tier_from_stripe_price(price_id)
    if tier_from_price:
        return tier_from_price, price_id

    return normalize_plan_tier(fallback_tier), price_id


def process_stripe_webhook_event(db: Session, event: Dict[str, Any]) -> Dict[str, Any]:
    event_id = str(event.get("id") or "").strip()
    event_type = str(event.get("type") or "").strip()
    if not event_id or not event_type:
        raise HTTPException(status_code=400, detail="Stripe webhook event missing id or type")

    existing = (
        db.query(models.BillingWebhookEvent)
        .filter(models.BillingWebhookEvent.event_id == event_id)
        .first()
    )
    if existing:
        return {"status": "duplicate", "event_id": event_id, "event_type": event_type}

    event_created = int(event.get("created") or 0)
    data_obj = (event.get("data") or {}).get("object") or {}
    tenant_id, sub = _resolve_webhook_tenant_and_sub(db, data_obj)

    sub_events = {
        "checkout.session.completed",
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
    }

    webhook_status = "processed"
    if event_type in sub_events and sub is not None:
        if sub.last_event_created and event_created and event_created < sub.last_event_created:
            webhook_status = "ignored_stale"
        else:
            if event_created:
                sub.last_event_created = max(sub.last_event_created or 0, event_created)

            if data_obj.get("customer"):
                sub.stripe_customer_id = str(data_obj["customer"])

            if event_type == "checkout.session.completed":
                if data_obj.get("subscription"):
                    sub.stripe_id = str(data_obj["subscription"])
                tier, price_id = _extract_tier_from_event_obj(data_obj, sub.plan_tier)
                sub.plan_tier = tier
                sub.stripe_price_id = price_id or _stripe_price_for_tier(tier)
                sub.unit_amount_minor = PLAN_CATALOG[tier]["unit_amount_minor"]
                sub.status = "active"
                sub.cancel_at_period_end = False
                sub.grace_period_ends_at = None
                if data_obj.get("current_period_end"):
                    sub.current_period_end = _from_unix_ts(data_obj["current_period_end"])
            elif event_type == "customer.subscription.deleted":
                if data_obj.get("id"):
                    sub.stripe_id = str(data_obj["id"])
                sub.status = "canceled"
                sub.plan_tier = "free"
                sub.unit_amount_minor = 0
                sub.cancel_at_period_end = False
                sub.grace_period_ends_at = None
                sub.current_period_end = _from_unix_ts(data_obj.get("current_period_end")) or _to_naive_utc(_utc_now())
            else:
                if data_obj.get("id"):
                    sub.stripe_id = str(data_obj["id"])
                tier, price_id = _extract_tier_from_event_obj(data_obj, sub.plan_tier)
                sub.plan_tier = tier
                if price_id:
                    sub.stripe_price_id = price_id
                sub.unit_amount_minor = PLAN_CATALOG[tier]["unit_amount_minor"]
                new_status = str(data_obj.get("status") or sub.status or "active").lower()
                sub.status = new_status
                sub.cancel_at_period_end = bool(data_obj.get("cancel_at_period_end", False))
                if data_obj.get("current_period_end"):
                    sub.current_period_end = _from_unix_ts(data_obj["current_period_end"])
                if new_status == "active":
                    sub.grace_period_ends_at = None
                elif new_status == "past_due" and sub.grace_period_ends_at is None:
                    sub.grace_period_ends_at = _to_naive_utc(_utc_now() + timedelta(days=GRACE_PERIOD_DAYS))

            eff_tier = _effective_tier_for_subscription(sub)
            _sync_tenant_plan_name(db, sub.tenant_id, eff_tier)

    elif event_type in ("invoice.paid", "invoice.payment_failed") and sub is not None:
        stripe_inv_id = str(data_obj.get("id") or f"in_evt_{event_id}")
        inv = db.query(models.Invoice).filter(models.Invoice.stripe_invoice_id == stripe_inv_id).first()
        amount_due_minor = int(data_obj.get("amount_due") or 0)
        amount_paid_minor = int(data_obj.get("amount_paid") or (amount_due_minor if event_type == "invoice.paid" else 0))
        currency = str(data_obj.get("currency") or DEFAULT_CURRENCY).lower()

        if not inv:
            inv = models.Invoice(
                subscription_id=sub.id,
                tenant_id=sub.tenant_id,
                stripe_invoice_id=stripe_inv_id,
            )
            db.add(inv)

        inv.amount_due_minor = amount_due_minor
        inv.amount_paid_minor = amount_paid_minor
        inv.amount_due = round(amount_due_minor / 100.0, 2)
        inv.currency = currency
        inv.billing_period_start = _from_unix_ts(data_obj.get("period_start"))
        inv.billing_period_end = _from_unix_ts(data_obj.get("period_end"))
        inv.hosted_invoice_url = data_obj.get("hosted_invoice_url")

        if event_type == "invoice.paid":
            inv.status = "paid"
            inv.failure_reason = None
            if sub.status == "past_due":
                sub.status = "active"
                sub.grace_period_ends_at = None
                _sync_tenant_plan_name(db, sub.tenant_id, _effective_tier_for_subscription(sub))
        else:
            inv.status = "payment_failed"
            inv.failure_reason = str(data_obj.get("failure_reason") or data_obj.get("last_finalization_error") or "Payment failed")
            sub.status = "past_due"
            if sub.grace_period_ends_at is None:
                sub.grace_period_ends_at = _to_naive_utc(_utc_now() + timedelta(days=GRACE_PERIOD_DAYS))

        db.flush()
        pi_id = data_obj.get("payment_intent")
        pi_key = str(pi_id) if pi_id else f"pi_evt_{event_id}"
        existing_pay = (
            db.query(models.Payment)
            .filter(models.Payment.stripe_payment_intent_id == pi_key)
            .first()
        )
        if not existing_pay:
            db.add(
                models.Payment(
                    invoice_id=inv.id,
                    tenant_id=sub.tenant_id,
                    stripe_payment_intent_id=pi_key,
                    payment_method="stripe",
                    status="succeeded" if event_type == "invoice.paid" else "failed",
                    amount_minor=amount_paid_minor if event_type == "invoice.paid" else amount_due_minor,
                    currency=currency,
                    transaction_id=pi_key,
                    failure_message=inv.failure_reason,
                )
            )

    webhook_row = models.BillingWebhookEvent(
        event_id=event_id,
        event_type=event_type,
        tenant_id=tenant_id,
        event_created=event_created,
        status=webhook_status,
        payload_json={"id": event_id, "type": event_type, "created": event_created},
    )
    db.add(webhook_row)

    if tenant_id is not None:
        audit_service.record_audit_event(
            db=db,
            tenant_id=tenant_id,
            actor_user_id=None,
            actor_email="stripe-webhook",
            action=f"billing.webhook.{event_type}",
            target_type="subscription",
            target_id=str(sub.id) if sub else None,
            details={"event_id": event_id, "status": webhook_status},
            commit=False,
        )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"status": "duplicate", "event_id": event_id, "event_type": event_type}

    return {"status": webhook_status, "event_id": event_id, "event_type": event_type}


def reconcile_tenant_subscription(
    db: Session,
    tenant_id: int,
    *,
    now: Optional[datetime] = None,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    now_utc = now or _utc_now()
    sub = get_or_init_subscription(db, tenant_id)
    downgraded_for_grace_expiry = False

    if (sub.status or "").lower() == "past_due" and sub.grace_period_ends_at:
        if _as_utc(sub.grace_period_ends_at) <= now_utc:
            sub.plan_tier = "free"
            sub.unit_amount_minor = 0
            sub.status = "canceled"
            sub.grace_period_ends_at = None
            downgraded_for_grace_expiry = True
    elif (sub.status or "").lower() in ("canceled", "cancelled", "unpaid", "incomplete_expired") or (
        sub.cancel_at_period_end and sub.current_period_end and _as_utc(sub.current_period_end) <= now_utc
    ):
        if sub.current_period_end is None or _as_utc(sub.current_period_end) <= now_utc:
            sub.plan_tier = "free"
            sub.unit_amount_minor = 0
            sub.status = "canceled"
            sub.cancel_at_period_end = False

    eff_tier = _effective_tier_for_subscription(sub, now=now_utc)
    _sync_tenant_plan_name(db, tenant_id, eff_tier)

    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="billing.reconciled",
        target_type="subscription",
        target_id=str(sub.id),
        ip_address=ip_address,
        details={
            "plan_tier": sub.plan_tier,
            "status": sub.status,
            "downgraded_for_grace_expiry": downgraded_for_grace_expiry,
        },
        commit=False,
    )
    db.commit()
    return {
        "plan_tier": sub.plan_tier,
        "status": sub.status,
        "downgraded_for_grace_expiry": downgraded_for_grace_expiry,
        "reconciled_at": now_utc.isoformat(),
    }


def get_measured_spend_minor(
    db: Session,
    tenant_id: int,
    *,
    billing_period: Optional[str] = None,
) -> int:
    """Compute measured monthly spend strictly from provider-measured UsageLedgerEntry (is_estimated == False)."""
    period = billing_period or usage_ledger_service.current_billing_period()
    total_usd = (
        db.query(func.coalesce(func.sum(models.UsageLedgerEntry.operational_cost_usd), 0.0))
        .filter(
            models.UsageLedgerEntry.tenant_id == tenant_id,
            models.UsageLedgerEntry.billing_period == period,
            models.UsageLedgerEntry.is_estimated == False,  # noqa: E712
        )
        .scalar()
        or 0.0
    )
    return _usd_to_minor(float(total_usd))


def get_budget_policy_out(db: Session, tenant_id: int) -> Dict[str, Any]:
    policy = (
        db.query(models.TenantBudgetPolicy)
        .filter(models.TenantBudgetPolicy.tenant_id == tenant_id)
        .first()
    )
    measured_spend_minor = get_measured_spend_minor(db, tenant_id)

    if not policy:
        return {
            "tenant_id": tenant_id,
            "monthly_budget_minor": None,
            "currency": DEFAULT_CURRENCY,
            "hard_limit_action": "alert_only",
            "downgrade_provider": None,
            "downgrade_model": None,
            "warning_threshold_pct": 80,
            "measured_spend_minor": measured_spend_minor,
            "utilization_pct": 0.0,
            "budget_status": "ok",
        }

    budget_minor = policy.monthly_budget_minor
    if budget_minor is None:
        utilization_pct = 0.0
        budget_status = "ok"
    elif budget_minor == 0:
        utilization_pct = 100.0 if measured_spend_minor >= 0 else 0.0
        budget_status = "exceeded" if measured_spend_minor >= 0 else "ok"
    else:
        utilization_pct = round((measured_spend_minor / budget_minor) * 100.0, 2)
        if measured_spend_minor >= budget_minor:
            budget_status = "exceeded"
        elif utilization_pct >= policy.warning_threshold_pct:
            budget_status = "warning"
        else:
            budget_status = "ok"

    return {
        "tenant_id": tenant_id,
        "monthly_budget_minor": budget_minor,
        "currency": policy.currency,
        "hard_limit_action": policy.hard_limit_action,
        "downgrade_provider": policy.downgrade_provider,
        "downgrade_model": policy.downgrade_model,
        "warning_threshold_pct": policy.warning_threshold_pct,
        "measured_spend_minor": measured_spend_minor,
        "utilization_pct": utilization_pct,
        "budget_status": budget_status,
    }


def upsert_budget_policy(
    db: Session,
    tenant_id: int,
    payload: schemas.TenantBudgetPolicyUpdate,
    *,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    policy = (
        db.query(models.TenantBudgetPolicy)
        .filter(models.TenantBudgetPolicy.tenant_id == tenant_id)
        .first()
    )
    if not policy:
        policy = models.TenantBudgetPolicy(tenant_id=tenant_id)
        db.add(policy)

    policy.monthly_budget_minor = payload.monthly_budget_minor
    policy.currency = payload.currency.lower()
    policy.hard_limit_action = payload.hard_limit_action
    policy.downgrade_provider = payload.downgrade_provider.strip() if payload.downgrade_provider else None
    policy.downgrade_model = payload.downgrade_model.strip() if payload.downgrade_model else None
    policy.warning_threshold_pct = payload.warning_threshold_pct

    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="billing.budget_policy_updated",
        target_type="tenant_budget_policy",
        target_id=str(tenant_id),
        ip_address=ip_address,
        details={
            "monthly_budget_minor": policy.monthly_budget_minor,
            "hard_limit_action": policy.hard_limit_action,
            "downgrade_provider": policy.downgrade_provider,
            "downgrade_model": policy.downgrade_model,
            "warning_threshold_pct": policy.warning_threshold_pct,
        },
        commit=False,
    )
    db.commit()
    return get_budget_policy_out(db, tenant_id)


def evaluate_tenant_budget(
    db: Session,
    tenant_id: int,
    *,
    billing_period: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Evaluate measured monthly spend against TenantBudgetPolicy.
    Backward-compatible: returns decision='allow' when no budget policy or cap is configured.
    """
    policy = (
        db.query(models.TenantBudgetPolicy)
        .filter(models.TenantBudgetPolicy.tenant_id == tenant_id)
        .first()
    )
    measured_spend_minor = get_measured_spend_minor(db, tenant_id, billing_period=billing_period)

    if not policy or policy.monthly_budget_minor is None:
        return {
            "decision": "allow",
            "budget_status": "ok",
            "measured_spend_minor": measured_spend_minor,
            "monthly_budget_minor": None,
            "utilization_pct": 0.0,
            "downgrade_provider": None,
            "downgrade_model": None,
        }

    budget_minor = policy.monthly_budget_minor
    if measured_spend_minor >= budget_minor:
        utilization_pct = 100.0 if budget_minor == 0 else round((measured_spend_minor / budget_minor) * 100.0, 2)
        if policy.hard_limit_action == "reject":
            raise BudgetExceededError(
                f"Tenant monthly budget exceeded ({measured_spend_minor} >= {budget_minor} {policy.currency})",
                measured_spend_minor=measured_spend_minor,
                monthly_budget_minor=budget_minor,
            )
        if policy.hard_limit_action == "downgrade_model":
            return {
                "decision": "downgrade",
                "budget_status": "exceeded",
                "measured_spend_minor": measured_spend_minor,
                "monthly_budget_minor": budget_minor,
                "utilization_pct": utilization_pct,
                "downgrade_provider": policy.downgrade_provider or "groq",
                "downgrade_model": policy.downgrade_model or "llama-3.1-8b-instant",
            }
        return {
            "decision": "allow",
            "budget_status": "exceeded",
            "measured_spend_minor": measured_spend_minor,
            "monthly_budget_minor": budget_minor,
            "utilization_pct": utilization_pct,
            "downgrade_provider": None,
            "downgrade_model": None,
        }

    utilization_pct = round((measured_spend_minor / max(1, budget_minor)) * 100.0, 2)
    budget_status = "warning" if utilization_pct >= policy.warning_threshold_pct else "ok"
    return {
        "decision": "allow",
        "budget_status": budget_status,
        "measured_spend_minor": measured_spend_minor,
        "monthly_budget_minor": budget_minor,
        "utilization_pct": utilization_pct,
        "downgrade_provider": None,
        "downgrade_model": None,
    }


def list_tenant_invoices(db: Session, tenant_id: int) -> List[models.Invoice]:
    sub = get_or_init_subscription(db, tenant_id)
    return (
        db.query(models.Invoice)
        .filter(
            (models.Invoice.tenant_id == tenant_id)
            | (models.Invoice.subscription_id == sub.id)
        )
        .order_by(models.Invoice.created_at.desc(), models.Invoice.id.desc())
        .all()
    )


def get_billing_overview(db: Session, tenant_id: int) -> Dict[str, Any]:
    sub = get_or_init_subscription(db, tenant_id)
    entitlements = get_effective_entitlements(db, tenant_id)
    ledger_summary = usage_ledger_service.get_usage_summary(db, tenant_id)
    budget_policy = get_budget_policy_out(db, tenant_id)
    invoices = list_tenant_invoices(db, tenant_id)

    # Include legacy pre-cutover QueryLog tokens strictly in estimated_legacy_tokens (never billed spend),
    # limited to the current billing period like every other figure on this page.
    period_start, period_end = usage_ledger_service._period_bounds()
    earliest_ledger = (
        db.query(func.min(models.UsageLedgerEntry.created_at))
        .filter(models.UsageLedgerEntry.tenant_id == tenant_id)
        .scalar()
    )
    legacy_filters = [
        models.QueryLog.tenant_id == tenant_id,
        models.QueryLog.created_at >= period_start,
        models.QueryLog.created_at < period_end,
    ]
    if earliest_ledger is not None:
        cutover_naive = _to_naive_utc(earliest_ledger) - timedelta(seconds=1)
        legacy_filters.append(models.QueryLog.created_at < cutover_naive)
    legacy_qlog_tokens = int(
        db.query(func.coalesce(func.sum(models.QueryLog.tokens_used), 0))
        .filter(*legacy_filters)
        .scalar()
        or 0
    )

    payment_problem = None
    if (sub.status or "").lower() == "past_due":
        if sub.grace_period_ends_at:
            payment_problem = (
                f"Payment failed. Update your payment method before "
                f"{sub.grace_period_ends_at.isoformat()} UTC to avoid downgrade to Starter."
            )
        else:
            payment_problem = "Payment failed. Update your payment method to restore uninterrupted service."

    cancellation_notice = None
    if sub.cancel_at_period_end and sub.current_period_end:
        cancellation_notice = (
            f"Subscription is scheduled to cancel at period end "
            f"({sub.current_period_end.isoformat()} UTC)."
        )
    elif (sub.status or "").lower() in ("canceled", "cancelled"):
        cancellation_notice = "Subscription has been canceled. Active entitlements reflect the Starter plan."

    return {
        "subscription": sub,
        "entitlements": entitlements,
        "measured_spend_minor": budget_policy["measured_spend_minor"],
        "measured_tokens": int(ledger_summary["measured_tokens"]),
        "estimated_legacy_tokens": int(ledger_summary["estimated_tokens"]) + legacy_qlog_tokens,
        "billable_units_used": int(ledger_summary["billable_units"]),
        "billable_units_limit": int(entitlements["monthly_billable_units"]),
        "currency": DEFAULT_CURRENCY,
        "payment_problem": payment_problem,
        "cancellation_notice": cancellation_notice,
        "budget_policy": budget_policy,
        "invoices": invoices,
        "billing_mode": get_billing_mode(),
        "gateway_mode": get_gateway_mode(),
    }
