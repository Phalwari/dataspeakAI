// @vitest-environment jsdom
// Regression tests for the 2026-12-10 QA report (M2/M3 insights helpers, M5 KB
// polling predicate, M6 not-found route, L13 team member rules).
import { describe, it, expect, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { NotFoundPage, RouteErrorBoundary } from "./NotFoundPage";
import {
  appliedFilterLabel, appliedFiltersOf, buildDrilldownRequest, buildPeriodComparison, llmErrorLabel,
} from "./dashboard/insightsDashboard";
import { hasDocumentsInProgress, isDocumentInProgress } from "./dashboard/KnowledgeBasePage";
import { TENANT_INVITE_ROLES, canRemoveMember } from "./dashboard/SettingsPage";

afterEach(() => cleanup());

describe("M6 not-found routing", () => {
  it("renders the 404 page for an unknown URL", async () => {
    const router = createMemoryRouter(
      [
        { path: "/", element: <p>home</p>, ErrorBoundary: RouteErrorBoundary },
        { path: "*", Component: NotFoundPage },
      ],
      { initialEntries: ["/definitely-not-a-page"] },
    );
    render(<RouterProvider router={router} />);
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to home" })).toHaveAttribute("href", "/");
  });

  it("links back to the dashboard for an unknown dashboard child", async () => {
    const router = createMemoryRouter(
      [{ path: "/dashboard", children: [{ path: "*", Component: NotFoundPage }] }],
      { initialEntries: ["/dashboard/nope"] },
    );
    render(<RouterProvider router={router} />);
    expect(await screen.findByRole("link", { name: "Back to dashboard" })).toHaveAttribute("href", "/dashboard");
  });

  it("shows a recoverable error instead of a blank page when a route throws", async () => {
    function Boom(): React.ReactElement {
      throw new Error("kaboom");
    }
    const router = createMemoryRouter(
      [{ path: "/", Component: Boom, ErrorBoundary: RouteErrorBoundary }],
      { initialEntries: ["/"] },
    );
    render(<RouterProvider router={router} />);
    expect(await screen.findByText("Something went wrong")).toBeInTheDocument();
    expect(screen.queryByText(/kaboom/)).not.toBeInTheDocument();
  });
});

describe("M2 multi-filter helpers", () => {
  const payload = {
    applied_filters: [
      { column: "Orders.ShipCountry", value: "France" },
      { column: "Customers.Region", value: "EU" },
    ],
    dimension_filters: [{ column: "Orders.ShipCountry", label: "Ship country" }],
  };

  it("labels every applied filter", () => {
    expect(appliedFiltersOf(payload)).toHaveLength(2);
    expect(appliedFilterLabel(payload)).toBe("Ship country: France · Region: EU");
  });

  it("drilldown applies same-table filters and names the ones it cannot apply", () => {
    const trend = { kind: "trend", type: "line", grain: "month", table: "Orders", date_table: "Orders", date_column: "OrderDate" };
    const request = buildDrilldownRequest(trend, "2024-02", appliedFiltersOf(payload));
    expect(request?.filter).toEqual({ OrderDate: "2024-02", ShipCountry: "France" });
    expect(request?.filterLabel).toBe("2024-02 (not filtered by Region)");
  });
});

describe("M3 partial periods", () => {
  it("never compares a partial last period, even with only two points", () => {
    const chart = { y_label: "Revenue", partial_last_period: true, data: [{ name: "2024-01", value: 10 }, { name: "2024-02", value: 1 }] };
    expect(buildPeriodComparison(chart)).toEqual([]);
  });
});

describe("M1 AI unavailable reason", () => {
  it("maps llm_error categories to short text", () => {
    expect(llmErrorLabel("Timeout")).toBe("timed out");
    expect(llmErrorLabel("Quota")).toMatch(/quota/);
    expect(llmErrorLabel(undefined)).toBeNull();
  });
});

describe("M5 Knowledge Base polling predicate", () => {
  it("polls only while some document is processing (case-insensitive)", () => {
    expect(isDocumentInProgress({ status: "processing" })).toBe(true);
    expect(isDocumentInProgress({ status: "Processing" })).toBe(true);
    expect(hasDocumentsInProgress([{ status: "Completed" }, { status: "Failed" }])).toBe(false);
    expect(hasDocumentsInProgress([{ status: "Completed" }, { status: "PROCESSING" }])).toBe(true);
    expect(hasDocumentsInProgress([])).toBe(false);
  });
});

describe("L13 team member rules", () => {
  const members = [
    { id: 1, email: "owner@acme.io", role: "Admin" },
    { id: 2, email: "dev@acme.io", role: "Developer" },
  ];

  it("hides Remove on your own row and on the last Admin", () => {
    expect(canRemoveMember(members[0], members, { id: 2, email: "dev@acme.io" })).toBe(false);
    expect(canRemoveMember(members[1], members, { id: 2, email: "dev@acme.io" })).toBe(false);
    expect(canRemoveMember(members[1], members, { id: 1, email: "owner@acme.io" })).toBe(true);
  });

  it("offers Analyst in the invite roles", () => {
    expect(TENANT_INVITE_ROLES).toContain("Analyst");
  });
});
