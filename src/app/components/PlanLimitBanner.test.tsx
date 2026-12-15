// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { PlanLimitBanner } from "./PlanLimitBanner";

describe("PlanLimitBanner (HP2-2.2-A-T03)", () => {
  beforeEach(() => {
    localStorage.setItem("token", "test-jwt");
  });

  afterEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders warning banner with Upgrade Plan link when databases >= 80% of limit", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          entitlements: {
            display_name: "Starter",
            max_databases: 2,
            monthly_tokens: 500000,
            monthly_billable_units: 500,
          },
          measured_tokens: 1000,
          billable_units_used: 10,
          billable_units_limit: 500,
        }),
      })
    );

    render(
      <MemoryRouter>
        <PlanLimitBanner resource="databases" currentCount={2} />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByTestId("plan-limit-banner-databases")).toBeTruthy();
    });
    expect(screen.getByText(/Starter plan limit reached/i)).toBeTruthy();
    expect(screen.getByText(/Upgrade Plan/i)).toBeTruthy();
  });

  it("stays hidden when usage is below 80%", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          entitlements: {
            display_name: "Pro",
            max_databases: 15,
            monthly_tokens: 2500000,
            monthly_billable_units: 5000,
          },
          measured_tokens: 1000,
          billable_units_used: 10,
          billable_units_limit: 5000,
        }),
      })
    );

    const { container } = render(
      <MemoryRouter>
        <PlanLimitBanner resource="databases" currentCount={1} />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(fetch).toHaveBeenCalled();
    });
    expect(container.querySelector("[data-testid='plan-limit-banner-databases']")).toBeNull();
  });
});
