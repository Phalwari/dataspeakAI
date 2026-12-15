# Design Spec: Phase HP2-2 — End-to-End Payment Gateway Integration and Subscription Lifecycle

**Date:** 2026-12-15  
**Phase:** `HP2-2` (`HP2-R1`)  
**Issues:** `HP2-I03`, `HP2-I04`  
**Status:** Approved

---

## 1. Intent & Goals
Resolve `HP2-I03` (*"No payment integration"*) and `HP2-I04` (*"Subscription module requires implementation"*) so both live Stripe deployments and offline/demo environments execute a real, auditable checkout → invoice → entitlement upgrade lifecycle.

- Single idempotent `activate_subscription_checkout(...)` pipeline shared by Stripe webhooks, synchronous Stripe return confirmation, and Interactive Sandbox Checkout.
- Synchronous Stripe Checkout return confirmation (`POST /api/billing/checkout-session/confirm`).
- Full self-serve subscription lifecycle (**Option A**): schedule cancel at period end, resume, and explicit immediate downgrade to `Free` (`POST /api/billing/subscription/cancel`, `POST /api/billing/subscription/resume`).
- Interactive Sandbox Checkout gateway (`/checkout/sandbox/:sessionId` + `POST /api/billing/sandbox/complete`) when `STRIPE_SECRET_KEY` is unset, supporting Visa `4242` (success) and `4000` (declined `402`).
- Printable invoice receipt modal (`GET /api/billing/invoices/{id}/receipt`), clear Billing Mode badge (`Stripe Live` / `Stripe Test` / `Interactive Sandbox`), and `PlanLimitBanner` quota prompts on `DatabasesPage`, `UploadDocumentsPage`, and `VoiceSupportPage`.

## 2. Non-Goals & Constraints
- Zero new Alembic migrations (migration `032_billing_sandbox_and_walkthrough` already added `Subscription.checkout_mode` and `Invoice.receipt_number`).
- Preserve existing `PLAN_CATALOG` pricing/quotas and NR-5.2-B test contracts (`mode: "test" | "live"`, `cs_test_...` prefix, `extra="forbid"`).
- Never trust client-supplied prices or entitlements; never create duplicate `Invoice` or `Payment` rows on retry or webhook+return race.

## 3. Approaches Considered
- **Approach 1 (Chosen):** Stateless HMAC-SHA256 signed sandbox session tokens (`cs_test_<payload>.<sig>`, 30-min TTL) + DB unique-key idempotency (`Invoice.stripe_invoice_id`, `Payment.stripe_payment_intent_id`). Multi-worker safe with zero schema churn.
- **Approach 2 (Rejected):** New `sandbox_checkout_sessions` table via Alembic `033`. Adds migration/model overhead unnecessary for short-lived sandbox sessions.

## 4. Architecture & Contracts
- **Backend:** `backend/schemas.py`, `backend/services/billing_service.py`, `backend/routers/billing.py`
  - `activate_subscription_checkout(...)`
  - `POST /api/billing/checkout-session/confirm`
  - `POST /api/billing/sandbox/complete`
  - `POST /api/billing/subscription/cancel` (`immediate: bool = False`)
  - `POST /api/billing/subscription/resume`
  - `GET /api/billing/invoices/{invoice_id}/receipt`
- **Frontend:**
  - `src/app/pages/checkout/SandboxCheckoutPage.tsx` (`/checkout/sandbox/:sessionId`)
  - `src/app/pages/dashboard/BillingPage.tsx` (auto-confirm on return, mode badge, cancel/resume/downgrade, printable receipt modal)
  - `src/app/components/PlanLimitBanner.tsx` (integrated into `DatabasesPage.tsx`, `UploadDocumentsPage.tsx`, `VoiceSupportPage.tsx`)
