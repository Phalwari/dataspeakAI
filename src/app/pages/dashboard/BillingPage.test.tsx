import { describe, it, expect } from "vitest";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  BillingPage,
  formatMinorCurrency,
  usdToMinorUnits,
  type PlanEntitlementOut,
  type BillingOverviewResponse,
} from "./BillingPage";

const samplePlans: PlanEntitlementOut[] = [
  {
    plan_tier: "free",
    display_name: "Starter",
    unit_amount_minor: 0,
    currency: "usd",
    monthly_tokens: 500000,
    monthly_billable_units: 500,
    max_databases: 2,
    features: {
      sso_oidc: false,
      scim: false,
      scheduled_reports: false,
      custom_budgets: false,
    },
  },
  {
    plan_tier: "pro",
    display_name: "Pro",
    unit_amount_minor: 9900,
    currency: "usd",
    monthly_tokens: 2500000,
    monthly_billable_units: 5000,
    max_databases: 15,
    features: {
      sso_oidc: true,
      scim: false,
      scheduled_reports: true,
      custom_budgets: true,
    },
  },
  {
    plan_tier: "enterprise",
    display_name: "Enterprise",
    unit_amount_minor: 49900,
    currency: "usd",
    monthly_tokens: 10000000,
    monthly_billable_units: 50000,
    max_databases: 100,
    features: {
      sso_oidc: true,
      scim: true,
      scheduled_reports: true,
      custom_budgets: true,
    },
  },
];

const sampleOverview: BillingOverviewResponse = {
  subscription: {
    id: 1,
    tenant_id: 1,
    plan_tier: "pro",
    status: "past_due",
    unit_amount_minor: 9900,
    currency: "usd",
    cancel_at_period_end: true,
  },
  entitlements: samplePlans[1],
  measured_spend_minor: 4525,
  measured_tokens: 120000,
  estimated_legacy_tokens: 85000,
  billable_units_used: 320,
  billable_units_limit: 5000,
  currency: "usd",
  payment_problem: "Card declined on renewal; grace period ends Dec 09.",
  cancellation_notice: "Subscription scheduled to cancel at period end.",
  billing_mode: "simulated",
  budget_policy: {
    tenant_id: 1,
    monthly_budget_minor: 10000,
    currency: "usd",
    hard_limit_action: "downgrade_model",
    downgrade_provider: "gemini",
    downgrade_model: "gemini-2.5-flash",
    warning_threshold_pct: 80,
    measured_spend_minor: 4525,
    utilization_pct: 45.25,
    budget_status: "ok",
  },
  invoices: [
    {
      id: 11,
      stripe_invoice_id: "in_test_11",
      amount_due_minor: 9900,
      amount_paid_minor: 0,
      currency: "usd",
      status: "open",
      billing_period_start: "2026-12-01T00:00:00Z",
      billing_period_end: "2027-01-01T00:00:00Z",
      hosted_invoice_url: "https://invoice.stripe.com/i/test_11",
      failure_reason: "insufficient_funds",
      created_at: "2026-12-01T00:00:00Z",
    },
  ],
};

describe("BillingPage NR-5.2-B", () => {
  it("formats integer minor units cleanly and converts USD inputs to minor units", () => {
    expect(formatMinorCurrency(0, "usd")).toBe("$0.00");
    expect(formatMinorCurrency(9900, "usd")).toBe("$99.00");
    expect(formatMinorCurrency(49900, "usd")).toBe("$499.00");
    expect(formatMinorCurrency(4525, "usd")).toBe("$45.25");

    expect(usdToMinorUnits("49.95")).toBe(4995);
    expect(usdToMinorUnits(100)).toBe(10000);
    expect(usdToMinorUnits("-5")).toBe(0);
    expect(usdToMinorUnits("invalid")).toBe(0);
  });

  it("renders plans, payment problem and cancellation banners, measured vs estimated separation, budget downgrade inputs, and invoices", () => {
    const html = renderToStaticMarkup(
      <BillingPage
        initialPlans={samplePlans}
        initialOverview={sampleOverview}
        initialBudgetAction="downgrade_model"
        skipInitialFetch
      />
    );

    // Current plan & banners
    expect(html).toContain("Current Plan: Pro");
    expect(html).toContain("past_due");
    expect(html).toContain("Payment Problem");
    expect(html).toContain("Card declined on renewal; grace period ends Dec 09.");
    expect(html).toContain("Cancellation Notice");
    expect(html).toContain("Subscription scheduled to cancel at period end.");
    expect(html).toContain("Manage Billing Portal");
    expect(html).toContain("Reconcile Subscription");

    // Plans grid & webhook activation note
    expect(html).toContain("Starter");
    expect(html).toContain("$0.00");
    expect(html).toContain("$99.00");
    expect(html).toContain("$499.00");
    expect(html).toContain("Upgrade to Enterprise");
    expect(html).toContain("webhook confirmation");

    // Measured vs Estimated token separation & spend progress
    expect(html).toContain("$45.25 / $100.00");
    expect(html).toContain("Measured (Provider) Tokens");
    expect(html).toContain("120,000");
    expect(html).toContain("Estimated / Legacy Tokens");
    expect(html).toContain("85,000");
    expect(html).toContain("Excluded from billed spend");

    // Budget downgrade_model inputs
    expect(html).toContain("Downgrade Provider");
    expect(html).toContain("gemini");
    expect(html).toContain("Downgrade Model");
    expect(html).toContain("gemini-2.5-flash");

    // Invoices table
    expect(html).toContain("insufficient_funds");
    expect(html).toContain("https://invoice.stripe.com/i/test_11");
  });

  it("hides downgrade provider/model inputs when hard_limit_action is reject", () => {
    const html = renderToStaticMarkup(
      <BillingPage
        initialPlans={samplePlans}
        initialOverview={{
          ...sampleOverview,
          payment_problem: null,
          cancellation_notice: null,
          subscription: { ...sampleOverview.subscription, cancel_at_period_end: false, status: "active" },
        }}
        initialBudgetAction="reject"
        skipInitialFetch
      />
    );

    expect(html).not.toContain("Payment Problem");
    expect(html).not.toContain("Cancellation Notice");
    expect(html).not.toContain("Downgrade Provider");
    expect(html).not.toContain("Downgrade Model");
  });

  it("shows a clear empty state when no plan catalog is available", () => {
    const html = renderToStaticMarkup(<BillingPage skipInitialFetch />);

    expect(html).toContain("No plans are available");
    expect(html).toContain("Plan options will appear here when the catalog is configured.");
  });

  it("renders gateway mode badge, lifecycle controls, and View Receipt button (HP2-2.2-A)", () => {
    const html = renderToStaticMarkup(
      <BillingPage
        initialPlans={samplePlans}
        initialOverview={{
          ...sampleOverview,
          gateway_mode: "sandbox",
          subscription: { ...sampleOverview.subscription, cancel_at_period_end: false, status: "active" },
        }}
        skipInitialFetch
      />
    );

    expect(html).toContain("Gateway: Interactive Sandbox");
    expect(html).toContain("Schedule Cancel at Period End");
    expect(html).toContain("Downgrade to Free Now");
    expect(html).toContain("View Receipt");

    const scheduledHtml = renderToStaticMarkup(
      <BillingPage
        initialPlans={samplePlans}
        initialOverview={{
          ...sampleOverview,
          gateway_mode: "stripe_test",
          subscription: { ...sampleOverview.subscription, cancel_at_period_end: true, status: "active" },
        }}
        skipInitialFetch
      />
    );

    expect(scheduledHtml).toContain("Gateway: Stripe Test");
    expect(scheduledHtml).toContain("Resume Subscription");
  });
});
