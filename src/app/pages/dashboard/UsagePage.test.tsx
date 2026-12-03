import { describe, it, expect } from "vitest";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  UsagePage,
  type UsageDataResponse,
  type UsageLedgerResponse,
} from "./UsagePage";

function buildUsageData(overrides: Partial<UsageDataResponse> = {}): UsageDataResponse {
  return {
    total_queries: 12,
    tokens_used: 45000,
    token_limit: 500000,
    available_tokens: 455000,
    avg_tokens_per_query: 3750,
    databases_count: 2,
    current_cost: "$29",
    plan: "Starter",
    measured_tokens: 30000,
    estimated_tokens: 15000,
    billable_units_used: 42,
    billable_units_limit: 500,
    active_reservations: 2,
    quota_source: "plan_policy",
    billing_period: "2026-12",
    has_estimated_legacy_data: false,
    accounting_cutover_at: null,
    usage_data: [{ date: "Dec 02", queries: 12, tokens: 45000 }],
    database_type_data: [{ name: "PostgreSQL", value: 12, color: "#3b82f6" }],
    hourly_data: [{ hour: "12:00", queries: 12 }],
    ...overrides,
  };
}

const sampleLedger: UsageLedgerResponse = {
  billing_period: "2026-12",
  total: 2,
  summary: {
    measured_tokens: 30000,
    estimated_tokens: 15000,
    billable_units: 42,
    operational_cost_usd: 0.0125,
    active_reservations: 2,
    cancelled_attempts: 1,
    retry_attempts: 1,
  },
  items: [
    {
      id: 1,
      request_id: "req-measured-1",
      attempt_number: 1,
      feature: "chat",
      billing_period: "2026-12",
      provider: "gemini",
      model_name: "gemini-2.5-flash",
      provider_input_tokens: 800,
      provider_output_tokens: 400,
      provider_total_tokens: 1200,
      is_estimated: false,
      billable_units: 1,
      operational_cost_usd: 0.0042,
      outcome: "completed",
      created_at: "2026-12-02T15:00:00Z",
    },
    {
      id: 2,
      request_id: "req-cancelled-2",
      attempt_number: 2,
      feature: "widget_chat",
      billing_period: "2026-12",
      provider: "groq",
      model_name: "llama-3.3-70b",
      provider_input_tokens: 300,
      provider_output_tokens: 50,
      provider_total_tokens: 350,
      is_estimated: true,
      billable_units: 0,
      operational_cost_usd: 0.0008,
      outcome: "cancelled",
      created_at: "2026-12-02T15:05:00Z",
    },
  ],
};

describe("UsagePage NR-3.1-B", () => {
  it("renders plan-specific limits for Starter, Pro, and Enterprise tiers", () => {
    const starterHtml = renderToStaticMarkup(
      <UsagePage
        initialData={buildUsageData({
          plan: "Starter",
          token_limit: 500000,
          billable_units_limit: 500,
          quota_source: "plan_policy",
        })}
        initialLedger={sampleLedger}
        skipInitialFetch
      />
    );
    expect(starterHtml).toContain("Plan: Starter (plan_policy)");
    expect(starterHtml).toContain("Out of 500K monthly limit");
    expect(starterHtml).toContain("42 / 500 units");

    const proHtml = renderToStaticMarkup(
      <UsagePage
        initialData={buildUsageData({
          plan: "Pro",
          token_limit: 2500000,
          billable_units_limit: 5000,
          quota_source: "subscription",
          current_cost: "$99",
        })}
        initialLedger={sampleLedger}
        skipInitialFetch
      />
    );
    expect(proHtml).toContain("Plan: Pro (subscription)");
    expect(proHtml).toContain("Out of 2,500K monthly limit");
    expect(proHtml).toContain("42 / 5,000 units");

    const enterpriseHtml = renderToStaticMarkup(
      <UsagePage
        initialData={buildUsageData({
          plan: "Enterprise",
          token_limit: 10000000,
          billable_units_limit: 50000,
          quota_source: "plan_policy",
          current_cost: "$499",
        })}
        initialLedger={sampleLedger}
        skipInitialFetch
      />
    );
    expect(enterpriseHtml).toContain("Plan: Enterprise (plan_policy)");
    expect(enterpriseHtml).toContain("Out of 10,000K monthly limit");
    expect(enterpriseHtml).toContain("42 / 50,000 units");
  });

  it("separates Measured (Provider) vs Estimated / Legacy tokens and renders legacy notice only when present", () => {
    const withLegacyHtml = renderToStaticMarkup(
      <UsagePage
        initialData={buildUsageData({
          has_estimated_legacy_data: true,
          accounting_cutover_at: "2026-12-01T00:00:00Z",
          measured_tokens: 30000,
          estimated_tokens: 15000,
        })}
        initialLedger={sampleLedger}
        skipInitialFetch
      />
    );
    expect(withLegacyHtml).toContain("Measured (Provider) Tokens");
    expect(withLegacyHtml).toContain("30,000");
    expect(withLegacyHtml).toContain("Estimated / Legacy Tokens");
    expect(withLegacyHtml).toContain("15,000");
    expect(withLegacyHtml).toContain(
      "Includes Estimated / Legacy Usage Data (Prior to Reconciled Ledger Cutover)"
    );

    const withoutLegacyHtml = renderToStaticMarkup(
      <UsagePage
        initialData={buildUsageData({ has_estimated_legacy_data: false })}
        initialLedger={sampleLedger}
        skipInitialFetch
      />
    );
    expect(withoutLegacyHtml).not.toContain(
      "Includes Estimated / Legacy Usage Data (Prior to Reconciled Ledger Cutover)"
    );
  });

  it("renders reconciled usage ledger entries, active reservations, and reconciliation action states", () => {
    const adminHtml = renderToStaticMarkup(
      <UsagePage
        initialData={buildUsageData({ active_reservations: 2 })}
        initialLedger={sampleLedger}
        skipInitialFetch
      />
    );

    expect(adminHtml).toContain("Active Reservations: 2");
    expect(adminHtml).toContain("Reconciled Usage Ledger");
    expect(adminHtml).toContain("req-measured-1");
    expect(adminHtml).toContain("req-cancelled-2");
    expect(adminHtml).toContain("#2");
    expect(adminHtml).toContain("gemini / gemini-2.5-flash");
    expect(adminHtml).toContain("Measured");
    expect(adminHtml).toContain("Estimated");
    expect(adminHtml).toContain("$0.0042");
    expect(adminHtml).toContain("completed");
    expect(adminHtml).toContain("cancelled");
    expect(adminHtml).toContain("Reconcile Expired Reservations");

    const nonAdminHtml = renderToStaticMarkup(
      <UsagePage
        initialData={buildUsageData()}
        initialLedger={sampleLedger}
        initialReconcileForbidden
        skipInitialFetch
      />
    );
    expect(nonAdminHtml).toContain(
      "Tenant Admin role required to trigger reservation reconciliation."
    );
    expect(nonAdminHtml).not.toContain("Reconcile Expired Reservations");
  });
});
