// @vitest-environment jsdom
import React from "react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { AIInsightsPage } from "./AIInsightsPage";
import { InsightMiniChart } from "./ai-insights/InsightMiniChart";
import { parseChatLaunchParams } from "./ChatPage";
import { DashboardLayout } from "../../components/DashboardLayout";

// Mock ResizeObserver for Recharts ResponsiveContainer in JSDOM
class ResizeObserverMock {
  observe() {}
  unobserve() {}
  disconnect() {}
}
if (typeof globalThis.ResizeObserver === "undefined") {
  globalThis.ResizeObserver = ResizeObserverMock as unknown as typeof ResizeObserver;
}
if (typeof Element !== "undefined") {
  if (!Element.prototype.hasPointerCapture) {
    Element.prototype.hasPointerCapture = () => false;
  }
  if (!Element.prototype.scrollIntoView) {
    Element.prototype.scrollIntoView = () => {};
  }
}

describe("AIInsightsPage Decision Hub", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("token", "test-jwt");
    localStorage.setItem(
      "user",
      JSON.stringify({ id: 1, email: "admin@test.com", full_name: "Test Admin", role: "admin", tenant_id: 1 })
    );
  });

  afterEach(() => {
    cleanup();
  });

  it("renders KPI skeletons during initial load instead of literal zeros", async () => {
    let resolveInsights!: (res: Response) => void;
    const pendingInsights = new Promise<Response>((resolve) => {
      resolveInsights = resolve;
    });

    vi.spyOn(globalThis, "fetch").mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/databases")) {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      if (url.includes("/api/insights")) {
        return pendingInsights;
      }
      return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }));
    });

    render(
      <MemoryRouter>
        <AIInsightsPage />
      </MemoryRouter>
    );

    const skeletons = await screen.findAllByTestId("kpi-skeleton");
    expect(skeletons.length).toBe(4);
    expect(screen.queryByText("0")).toBeNull();

    resolveInsights(
      new Response(
        JSON.stringify({
          summary: {
            total_insights: 2,
            critical_count: 1,
            opportunities_count: 1,
            pending_actions_count: 3,
          },
          insights: [],
          has_connected_sources: true,
        }),
        { status: 200 }
      )
    );

    await waitFor(() => {
      expect(screen.queryByTestId("kpi-skeleton")).toBeNull();
    });
    expect(screen.getByText("2")).toBeTruthy();
  });

  it("does not trigger generation when switching to a DB with zero insights and shows CTA", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/databases")) {
        return new Response(
          JSON.stringify([
            { id: 25, name: "Sales_DB", db_type: "postgresql" },
          ]),
          { status: 200 }
        );
      }
      if (url.includes("/api/insights") && url.includes("database_id=25")) {
        return new Response(
          JSON.stringify({
            summary: {
              total_insights: 0,
              critical_count: 0,
              opportunities_count: 0,
              pending_actions_count: 0,
            },
            insights: [],
            has_connected_sources: true,
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/insights")) {
        return new Response(
          JSON.stringify({
            summary: {
              total_insights: 1,
              critical_count: 0,
              opportunities_count: 1,
              pending_actions_count: 1,
            },
            insights: [
              {
                id: 1,
                tenant_id: 1,
                database_id: 10,
                database_name: "Other_DB",
                title: "Revenue growth",
                category: "Revenue",
                severity: "opportunity",
                summary: "Revenue increased by 12%.",
                impact_score: 8.2,
                confidence_score: 0.9,
                status: "active",
                created_at: "2026-12-14T10:00:00Z",
                recommendations: [],
              },
            ],
            has_connected_sources: true,
          }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(
      <MemoryRouter>
        <AIInsightsPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Revenue growth")).toBeTruthy();
    });

    // Switch database filter to DB 25
    const dbSelect = screen.getByLabelText("Filter by database");
    fireEvent.click(dbSelect);
    const dbOption = await screen.findByText(/Sales_DB/);
    fireEvent.click(dbOption);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Generate for Sales_DB/i })).toBeTruthy();
    });

    const refreshCalls = fetchMock.mock.calls.filter(([input]) =>
      String(input).includes("/api/insights/refresh")
    );
    expect(refreshCalls.length).toBe(0);
  });

  it("executes a recommendation via confirmation modal and renders Executed link", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/databases")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.includes("/api/insights/recommendations/101/execute") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            recommendation_id: 101,
            status: "completed",
            action_kind: "create_alert",
            executed_resource_type: "alert_rule",
            executed_resource_id: 501,
            executed_resource_url: "/dashboard/alerts",
            executed_at: "2026-12-14T12:00:00Z",
            already_executed: false,
            message: "Alert rule created.",
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/insights")) {
        return new Response(
          JSON.stringify({
            summary: {
              total_insights: 1,
              critical_count: 1,
              opportunities_count: 0,
              pending_actions_count: 1,
            },
            insights: [
              {
                id: 55,
                tenant_id: 1,
                database_id: 18,
                database_name: "Prod_DB",
                title: "MRR dropped 15% week-over-week",
                category: "Revenue",
                severity: "critical",
                summary: "Subscription churn spiked in enterprise tier.",
                impact_score: 9.1,
                confidence_score: 0.94,
                status: "active",
                created_at: "2026-12-14T10:00:00Z",
                generation_mode: "llm",
                llm_provider: "gemini",
                chart_json: {
                  kind: "kpi_delta",
                  title: "MRR Delta",
                  unit: "%",
                  delta_pct: -15,
                  data: [],
                },
                sources_json: [{ type: "database", id: 18, name: "Prod_DB" }],
                recommendations: [
                  {
                    id: 101,
                    insight_id: 55,
                    action_step: "Create threshold alert on MRR drop",
                    priority: "high",
                    action_type: "create_alert",
                    status: "pending",
                    action_payload_json: {
                      action_kind: "create_alert",
                      title: "MRR Drop Alert",
                      comparison_op: "lt",
                      threshold_value: 10000,
                      cadence: "daily",
                    },
                  },
                ],
              },
            ],
            has_connected_sources: true,
          }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(
      <MemoryRouter>
        <AIInsightsPage />
      </MemoryRouter>
    );

    const createAlertBtn = await screen.findByRole("button", { name: /Create Alert/i });
    fireEvent.click(createAlertBtn);

    // Confirmation modal opens
    const confirmBtn = await screen.findByRole("button", { name: /Confirm & Execute/i });
    fireEvent.click(confirmBtn);

    await waitFor(() => {
      const execCall = fetchMock.mock.calls.find(([input]) =>
        String(input).includes("/api/insights/recommendations/101/execute")
      );
      expect(execCall).toBeTruthy();
    });

    // Executed badge / View link to /dashboard/alerts
    const viewLink = await screen.findByRole("link", { name: /View/i });
    expect(viewLink.getAttribute("href")).toBe("/dashboard/alerts");
    expect(screen.getByText(/Executed/i)).toBeTruthy();
  });

  it("parseChatLaunchParams extracts prompt for AI Chat pre-fill", () => {
    const parsed = parseChatLaunchParams(
      new URLSearchParams("database_id=18&prompt=Why+did+MRR+drop")
    );
    expect(parsed.databaseId).toBe(18);
    expect(parsed.source).toBe("database");
    expect(parsed.prompt).toBe("Why did MRR drop");

    const withoutPrompt = parseChatLaunchParams(new URLSearchParams("database_id=18"));
    expect(withoutPrompt.prompt).toBeUndefined();
  });

  it("DashboardLayout hydrates userName from stored user and falls back organizationName to Workspace", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/auth/me")) {
        return new Response(
          JSON.stringify({
            id: 1,
            email: "admin@test.com",
            full_name: "Test Admin",
            role: "admin",
            tenant_id: 1,
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/tenant/current")) {
        return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(
      <MemoryRouter initialEntries={["/dashboard/ai-insights"]}>
        <DashboardLayout />
      </MemoryRouter>
    );

    expect(screen.queryByText("Loading...")).toBeNull();
    expect(screen.getAllByText("Test Admin").length).toBeGreaterThan(0);

    await waitFor(() => {
      expect(screen.getAllByText("Workspace").length).toBeGreaterThan(0);
    });
    expect(screen.queryByText("Loading...")).toBeNull();
  });

  it("InsightMiniChart shows data[0].value for kpi_delta when delta_pct is null", () => {
    render(
      <InsightMiniChart
        chart={{
          kind: "kpi_delta",
          title: "Active Orders",
          delta_pct: null,
          data: [{ label: "Current", value: 420 }],
        }}
      />
    );
    expect(screen.getByTestId("insight-kpi-delta").textContent).toContain("420");
  });

  it("deduplicates database badge when sources_json already includes the database and handles CRLF SSE frames", async () => {
    const encoder = new TextEncoder();
    const sseBody = new ReadableStream({
      start(controller) {
        controller.enqueue(
          encoder.encode(
            'data: {"stage":"databases","message":"Scanning DB"}\r\n\r\n' +
              'data: {"stage":"complete","message":"Done","refreshed_count":1,"insights":[]}\r\n\r\n'
          )
        );
        controller.close();
      },
    });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/databases")) {
        return new Response(JSON.stringify([{ id: 18, name: "Prod_DB", db_type: "postgresql" }]), {
          status: 200,
        });
      }
      if (url.includes("/api/insights/refresh/stream")) {
        return new Response(sseBody, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        });
      }
      if (url.includes("/api/insights")) {
        return new Response(
          JSON.stringify({
            summary: {
              total_insights: 0,
              critical_count: 0,
              opportunities_count: 0,
              pending_actions_count: 0,
            },
            insights: [
              {
                id: 71,
                tenant_id: 1,
                database_id: 18,
                title: "Duplicate Badge Check",
                category: "Performance",
                severity: "warning",
                summary: "Latency check",
                impact_score: 7.0,
                confidence_score: 0.9,
                status: "active",
                created_at: "2026-12-14T10:00:00Z",
                database_name: "Prod_DB",
                sources_json: [{ type: "database", id: 18, name: "Prod_DB" }],
                recommendations: [],
              },
            ],
            has_connected_sources: true,
          }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(
      <MemoryRouter>
        <AIInsightsPage />
      </MemoryRouter>
    );

    const dbLabels = await screen.findAllByText("Prod_DB");
    // Once in the database selector / once in the source badge (not twice on the card)
    const cardBadges = dbLabels.filter((el) => el.closest("[data-slot='card-header']") !== null);
    expect(cardBadges.length).toBe(1);

    const refreshBtn = screen.getByRole("button", { name: /Refresh AI Insights/i });
    fireEvent.click(refreshBtn);

    await waitFor(() => {
      const streamCalls = (globalThis.fetch as any).mock.calls.filter(([u]: [string]) =>
        String(u).includes("/api/insights/refresh/stream")
      );
      expect(streamCalls.length).toBe(1);
    });
  });
});
