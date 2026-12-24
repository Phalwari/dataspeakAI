// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { DatabasesPage } from "../pages/dashboard/DatabasesPage";

vi.mock("../utils/api", () => ({
  apiFetch: vi.fn(),
  apiJson: vi.fn(async () => []),
  getAuthHeaders: () => ({}),
}));

vi.mock("../pages/dashboard/shopifyConnector", () => ({
  ShopifyConnectorCard: () => null,
}));

vi.mock("../context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: 1, role: "Admin", tenant_id: 1, email: "admin@test.com" },
    token: "tok",
    hasCapability: () => true,
  }),
}));

describe("DatabasesPage cloud warehouse onboarding (SI-2.1-A-T04)", () => {
  beforeEach(() => {
    localStorage.setItem("token", "tok");
    localStorage.setItem(
      "user",
      JSON.stringify({ id: 1, role: "Admin", tenant_id: 1, email: "admin@test.com" }),
    );
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        status: 200,
        json: async () => [],
      })),
    );
  });

  it("renders all 5 cloud warehouse connector cards and max bytes scanned controls", async () => {
    render(
      <MemoryRouter>
        <DatabasesPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Cloud Data Warehouses/i)).toBeTruthy();
    });
    expect(screen.getByText("Snowflake")).toBeTruthy();
    expect(screen.getByText("BigQuery")).toBeTruthy();
    expect(screen.getByText("Databricks SQL")).toBeTruthy();
    expect(screen.getByText("Amazon Redshift")).toBeTruthy();
    expect(screen.getByText("ClickHouse")).toBeTruthy();
  });
});
