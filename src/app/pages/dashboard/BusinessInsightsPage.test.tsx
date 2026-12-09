// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { BusinessInsightsPage } from "./BusinessInsightsPage";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
}));

vi.mock("recharts", async (orig) => {
  const actual: any = await orig();
  return {
    ...actual,
    ResponsiveContainer: ({ children }: any) => (
      <div style={{ width: 400, height: 200 }}>{children}</div>
    ),
  };
});

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("ResizeObserver", ResizeObserverStub);
  localStorage.setItem("token", "test-jwt");
});

afterEach(() => {
  vi.useRealTimers();
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("BusinessInsightsPage", () => {
  it("renders fetched insights immediately without waiting for the 3.65s animation timer", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      const json = (b: unknown) =>
        new Response(JSON.stringify(b), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      if (url.includes("/connections/") && url.endsWith("/tables")) return json(["orders"]);
      if (url.endsWith("/connections/list")) {
        return json({ connections: [{ id: 1, name: "NorthStar", db_type: "sqlite", tables_metadata: { orders: {} } }] });
      }
      if (url.includes("/insights/generate/1")) {
        return json({
          table_name: "orders",
          metrics: [{ id: "m1", label: "Total Revenue", value: 48200, formatted_value: "$48,200" }],
          charts: [],
          filters: [],
          executive_summary: { headline: "Revenue up 12%", bullets: [] },
        });
      }
      return json({});
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter>
        <BusinessInsightsPage />
      </MemoryRouter>
    );

    // Flush mount fetch, click Run AI Analytics, and verify data renders in 20ms (not 3.65s)
    await vi.advanceTimersByTimeAsync(20);
    fireEvent.click(screen.getByRole("button", { name: /Run AI Analytics/i }));
    await vi.advanceTimersByTimeAsync(20);
    expect(screen.getByText(/Live Analysis/i)).toBeInTheDocument();
  });
});
