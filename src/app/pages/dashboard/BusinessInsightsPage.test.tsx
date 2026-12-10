// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { toast } from "sonner";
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

    expect(screen.getByText(/^Key Metrics \(1\)/)).toBeInTheDocument();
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

// ---------------------------------------------------------------------------
// Insights V2 payload handling

const jsonResponse = (b: unknown, status = 200) =>
  new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } });

const CONNECTIONS = {
  connections: [
    { id: 1, name: "Northwind", db_type: "sqlite", tables_metadata: { Orders: {} } },
    { id: 2, name: "Chinook", db_type: "sqlite", tables_metadata: { Invoice: {} } },
  ],
};

function metric(id: string, label: string, extra: Record<string, unknown> = {}) {
  return { id, kind: "sum", label, value: "$1.00", raw_value: 1, status: "available", tier: "headline", table: "Orders", ...extra };
}

const categoryChart = {
  id: "rev_by_category", title: "Revenue by category", type: "bar", kind: "breakdown", status: "available",
  table: "Order Details", dimension: "CategoryName", dimension_table: "Categories",
  x_label: "Category", y_label: "Revenue", format: "currency", xKey: "name", yKey: "value",
  data: [{ name: "Beverages", value: 500 }, { name: "Other", value: 20, is_other: true }],
};

function payload(connectionId: number, extra: Record<string, unknown> = {}) {
  return {
    connection_id: connectionId, db_name: connectionId === 1 ? "Northwind" : "Chinook", status: "success",
    key_metrics: [metric(`rev_${connectionId}`, connectionId === 1 ? "Northwind revenue" : "Chinook revenue")],
    charts: [], filters: [], executive_summary: { executive_summary: "", source: "deterministic_fallback" },
    ...extra,
  };
}

async function renderAndRun() {
  render(<MemoryRouter><BusinessInsightsPage /></MemoryRouter>);
  await vi.advanceTimersByTimeAsync(20);
  fireEvent.click(screen.getByRole("button", { name: /Run AI Analytics/i }));
  await vi.advanceTimersByTimeAsync(20);
}

describe("BusinessInsightsPage with Insights V2 payloads", () => {
  it("ignores a slow answer for a connection the user already left", async () => {
    let releaseStale: (r: Response) => void = () => {};
    let generateCalls = 0;
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.endsWith("/connections/list")) return jsonResponse(CONNECTIONS);
      if (url.includes("/insights/generate/1")) {
        generateCalls += 1;
        if (generateCalls === 1) return jsonResponse(payload(1));
        return new Promise<Response>((resolve) => { releaseStale = resolve; });
      }
      if (url.includes("/insights/generate/2")) return jsonResponse(payload(2));
      return jsonResponse([]);
    }));

    await renderAndRun();
    await vi.waitFor(() => expect(screen.getByText("Northwind revenue")).toBeInTheDocument());

    // Refresh Northwind (slow), go back and open Chinook before it answers.
    fireEvent.click(screen.getByRole("button", { name: /Refresh/i }));
    await vi.advanceTimersByTimeAsync(5);
    fireEvent.click(screen.getByRole("button", { name: /Back to Databases/i }));
    await vi.advanceTimersByTimeAsync(5);
    fireEvent.click(await vi.waitFor(() => screen.getByText("Chinook")));
    await vi.advanceTimersByTimeAsync(5);
    fireEvent.click(await vi.waitFor(() => screen.getByRole("button", { name: /Run AI Analytics/i })));
    await vi.advanceTimersByTimeAsync(20);
    await vi.waitFor(() => expect(screen.getByText("Chinook revenue")).toBeInTheDocument());

    releaseStale(jsonResponse(payload(1)));
    await vi.advanceTimersByTimeAsync(20);
    await vi.waitFor(() => expect(screen.getByText("Chinook revenue")).toBeInTheDocument());
    expect(screen.queryByText("Northwind revenue")).not.toBeInTheDocument();
  });

  it("caps headline cards at 8 and lists every metric in the collapsible table", async () => {
    const metrics = Array.from({ length: 10 }, (_, i) => metric(`m${i}`, `Metric number ${i}`));
    metrics.push(metric("broken", "Broken metric", { tier: "detail", status: "unavailable", value: null, raw_value: null, reason: "budget_exceeded" }));
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.endsWith("/connections/list")) return jsonResponse(CONNECTIONS);
      if (url.includes("/insights/generate/1")) return jsonResponse(payload(1, { key_metrics: metrics }));
      return jsonResponse([]);
    }));

    await renderAndRun();
    await vi.waitFor(() => expect(screen.getByText(/^Key Metrics \(8\)/)).toBeInTheDocument());
    expect(screen.queryByText("Metric number 8")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /All metrics \(11\)/ }));
    await vi.waitFor(() => expect(screen.getByText("Metric number 9")).toBeInTheDocument());
    await vi.waitFor(() => expect(screen.getByText("Skipped: time budget reached")).toBeInTheDocument());
  });

  it("draws only charts with data, names the others, and drills into the dimension's own table", async () => {
    const fetchMock = vi.fn(async (url: string, _init?: RequestInit) => {
      if (url.endsWith("/connections/list")) return jsonResponse(CONNECTIONS);
      if (url.includes("/insights/generate/1")) {
        return jsonResponse(payload(1, {
          charts: [
            categoryChart,
            { id: "orders_trend", title: "Orders by month", type: "line", kind: "trend", status: "unavailable", reason: "too_few_periods", data: [] },
          ],
        }));
      }
      if (url.includes("/connections/1/preview")) return jsonResponse({ columns: ["CategoryName"], rows: [{ CategoryName: "Beverages" }] });
      return jsonResponse([]);
    });
    vi.stubGlobal("fetch", fetchMock);

    await renderAndRun();
    await vi.waitFor(() => expect(screen.getByText(/^Charts \(1\)/)).toBeInTheDocument());
    await vi.waitFor(() => expect(screen.getByText(/Not shown: Orders by month \(only one period of data\)/)).toBeInTheDocument());

    fireEvent.click(await vi.waitFor(() => screen.getByTitle("Click to inspect records for Beverages")));
    const previewCall = await vi.waitFor(() => {
      const call = fetchMock.mock.calls.find(([url]) => String(url).includes("/preview"));
      expect(call).toBeTruthy();
      return call;
    });
    expect(JSON.parse(String(previewCall![1]!.body))).toEqual({
      table_name: "Categories", limit: 50, filter: { CategoryName: "Beverages" },
    });
  });

  it("keeps the old dashboard and shows an error when a refresh fails", async () => {
    let calls = 0;
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.endsWith("/connections/list")) return jsonResponse(CONNECTIONS);
      if (url.includes("/insights/generate/1")) {
        calls += 1;
        return calls === 1 ? jsonResponse(payload(1)) : jsonResponse({ detail: "Database unreachable" }, 502);
      }
      return jsonResponse([]);
    }));

    vi.mocked(toast.error).mockClear();
    await renderAndRun();
    fireEvent.click(await vi.waitFor(() => screen.getByRole("button", { name: /Refresh/i })));
    await vi.waitFor(() => expect(within(screen.getByRole("alert")).getByText(/Database unreachable/)).toBeInTheDocument());
    await vi.waitFor(() => expect(screen.getByText("Northwind revenue")).toBeInTheDocument());
    expect(toast.error).toHaveBeenCalled();
  });

  it("labels the filter the server applied", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.endsWith("/connections/list")) return jsonResponse(CONNECTIONS);
      if (url.includes("/insights/generate/1")) {
        return jsonResponse(payload(1, {
          applied_filter_column: "Orders.ShipCountry", applied_filter_value: "France",
          applied_date_from: "2024-01-01", applied_date_to: "2024-03-31",
          dimension_filters: [{ id: "Orders.ShipCountry", column: "Orders.ShipCountry", label: "Ship country", options: ["France", "Germany"] }],
          filters: [{ id: "Orders.ShipCountry", column: "Orders.ShipCountry", label: "Ship country", options: ["France", "Germany"] }],
        }));
      }
      return jsonResponse([]);
    }));

    await renderAndRun();
    await vi.waitFor(() => expect(screen.getByText(/Filter: Ship country: France/)).toBeInTheDocument());
    expect((screen.getByLabelText("Filter by Ship country") as HTMLSelectElement).value).toBe("France");
  });
});
