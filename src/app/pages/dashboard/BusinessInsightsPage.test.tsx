// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { BusinessInsightsPage, isScalarKpi } from "./BusinessInsightsPage";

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

describe("BusinessInsightsPage KPI cards", () => {
  it("never prints [object Object] for trend or breakdown metrics", async () => {
    const series = [{ category: "2026-01-01", value: 3 }, { category: "2026-01-02", value: 5 }];
    const json = (b: unknown) =>
      new Response(JSON.stringify(b), { status: 200, headers: { "Content-Type": "application/json" } });
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.includes("/connections/") && url.endsWith("/tables")) return json(["events"]);
      if (url.endsWith("/connections/list")) {
        return json({ connections: [{ id: 1, name: "Telemetry", db_type: "mongodb", tables_metadata: { events: {} } }] });
      }
      if (url.includes("/insights/generate/1")) {
        return json({
          key_metrics: [
            { id: "avg_latency", kind: "avg", label: "Avg: latency_ms", value: "429.7", raw_value: 429.70166, status: "available" },
            { id: "trend_latency", kind: "trend", label: "Trend: latency_ms", value: null, raw_value: series, status: "available" },
            // Shape sent by backends released before this fix.
            { id: "breakdown_org", label: "Breakdown: org_id", value: series, raw_value: series, status: "available" },
          ],
          charts: [],
        });
      }
      return json({});
    }));

    render(
      <MemoryRouter>
        <BusinessInsightsPage />
      </MemoryRouter>
    );
    await vi.advanceTimersByTimeAsync(20);
    fireEvent.click(screen.getByRole("button", { name: /Run AI Analytics/i }));
    await vi.advanceTimersByTimeAsync(1000);

    expect(screen.getByText(/Deterministic Key Metrics \(1\)/)).toBeInTheDocument();
    expect(screen.getByText("Avg: latency_ms")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("[object Object]");
  });
});

describe("isScalarKpi", () => {
  const series = [{ category: "a", value: 3 }];
  it("keeps single-value KPIs, including unavailable ones", () => {
    expect(isScalarKpi({ kind: "avg", value: "429.7", raw_value: 429.7 })).toBe(true);
    expect(isScalarKpi({ kind: "sum", value: null, raw_value: null, status: "unavailable" })).toBe(true);
  });
  it("drops trend and breakdown series so cards never print [object Object]", () => {
    expect(isScalarKpi({ kind: "trend", value: null, raw_value: series })).toBe(false);
    expect(isScalarKpi({ kind: "breakdown", value: null, raw_value: series })).toBe(false);
    // Older backends sent the series as the value with no kind.
    expect(isScalarKpi({ label: "Trend: x", value: series, raw_value: series })).toBe(false);
  });
});
