// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { DashboardOverview } from "./DashboardOverview";
import { KnowledgeBasePage } from "./KnowledgeBasePage";
import { LogsPage } from "./LogsPage";
import { AIInsightsPage } from "./AIInsightsPage";
import { AICredentialsPage } from "./AICredentialsPage";
import { UsagePage, type UsageDataResponse } from "./UsagePage";

vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() } }));
vi.mock("recharts", async (orig) => {
  const actual: any = await orig();
  return { ...actual, ResponsiveContainer: ({ children }: any) => <div style={{ width: 400, height: 200 }}>{children}</div> };
});

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

type Route = [match: string, body: unknown, status?: number];

/** fetch mock answering the first route whose text appears in the URL; anything else gets `{}`. */
function mockApi(routes: Route[]) {
  const urls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      urls.push(url);
      const hit = routes.find(([m]) => url.includes(m));
      const [, body, status] = hit ?? ["", {}, 200];
      return new Response(JSON.stringify(body), { status: status ?? 200, headers: { "Content-Type": "application/json" } });
    }),
  );
  return urls;
}

/** The KPI card whose label is exactly `label`. */
function kpi(label: string): HTMLElement {
  const cards = Array.from(document.querySelectorAll<HTMLElement>(".kpi-card"));
  const found = cards.find((c) => c.querySelector(":scope > div > span:last-child")?.textContent === label);
  if (!found) throw new Error(`No KPI card "${label}". Cards: ${cards.map((c) => c.textContent).join(" | ")}`);
  return found;
}
const images = (card: HTMLElement) => Array.from(card.querySelectorAll("img")).map((i) => i.getAttribute("src"));
const alts = (card: HTMLElement) => Array.from(card.querySelectorAll("img")).map((i) => i.getAttribute("alt"));
const kpiLabels = () =>
  Array.from(document.querySelectorAll(".kpi-card > div > span:last-child")).map((s) => s.textContent);

beforeEach(() => {
  localStorage.setItem("token", "test-token");
  vi.stubGlobal("ResizeObserver", ResizeObserverStub);
});
afterEach(() => {
  cleanup();
  document.body.innerHTML = ""; // the Usage test renders static markup straight into the body
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  localStorage.clear();
});

const overview = (over: Record<string, unknown> = {}) => ({
  total_queries: 1234,
  connected_databases: 4,
  uploaded_documents: 3,
  api_calls_today: 56,
  subscription_plan: "Pro",
  database_activity: [
    { name: "sales", db_type: "postgresql", queries: 5 },
    { name: "crm", db_type: "PostgreSQL", queries: 2 },
    { name: "local", db_type: "sqlite", queries: 1 },
    { name: "legacy", db_type: "mariadb", queries: 0 },
  ],
  recent_queries: [],
  ...over,
});
const timeline: Route = ["/api/overview/query-timeline", { daily: [] }];

function renderOverview() {
  render(
    <MemoryRouter>
      <DashboardOverview />
    </MemoryRouter>,
  );
  return screen.findByText("Total Queries");
}

describe("Overview KPI cards", () => {
  it("renames the cards to Total Databases and Total Documents", async () => {
    mockApi([timeline, ["/api/overview", overview()], ["/api/files/datasets", []], ["/api/documents", []]]);
    await renderOverview();
    expect(kpiLabels()).toEqual(["Total Queries", "Total Databases", "Total Documents", "API Calls Today", "Subscription Plan"]);
    expect(screen.queryByText("Connected Databases")).toBeNull();
    expect(screen.queryByText("Uploaded Documents")).toBeNull();
  });

  it("shows the real logos of connected engines (most used first) and names them", async () => {
    mockApi([timeline, ["/api/overview", overview()], ["/api/files/datasets", []], ["/api/documents", []]]);
    await renderOverview();
    const db = kpi("Total Databases");
    expect(alts(db)).toEqual(["PostgreSQL", "SQLite"]); // MariaDB has no logo, so it is skipped
    expect(db).toHaveTextContent("4");
    expect(db).toHaveTextContent("PostgreSQL, SQLite");
  });

  it("shows the real logos of the uploaded file types", async () => {
    const docs = [
      { id: 1, name: "q1.pdf", file_type: "PDF" },
      { id: 2, name: "q2.pdf", file_type: "PDF" },
      { id: 3, name: "leads.csv", file_type: "CSV" },
    ];
    mockApi([timeline, ["/api/overview", overview()], ["/api/files/datasets", []], ["/api/documents", docs]]);
    await renderOverview();
    await waitFor(() => expect(alts(kpi("Total Documents"))).toEqual(["PDF", "CSV"]));
  });

  it("uses illustrations for queries, API calls and the plan", async () => {
    mockApi([timeline, ["/api/overview", overview()], ["/api/files/datasets", []], ["/api/documents", []]]);
    await renderOverview();
    expect(images(kpi("Total Queries"))).toEqual(["/assets/kpi/queries.svg"]);
    expect(images(kpi("API Calls Today"))).toEqual(["/assets/kpi/api.svg"]);
    expect(images(kpi("Subscription Plan"))).toEqual(["/assets/kpi/crown.svg"]);
    expect(kpi("Subscription Plan")).toHaveTextContent("Pro");
  });

  it("falls back to illustrations when nothing is connected or uploaded", async () => {
    mockApi([
      timeline,
      ["/api/overview", overview({ connected_databases: 0, uploaded_documents: 0, database_activity: [{ name: "No Databases Connected", queries: 0 }] })],
      ["/api/files/datasets", []],
      ["/api/documents", [{ id: 1, name: "stale.pdf", file_type: "PDF" }]],
    ]);
    await renderOverview();
    expect(images(kpi("Total Databases"))).toEqual(["/assets/kpi/database.svg"]);
    expect(kpi("Total Databases")).toHaveTextContent("None connected yet");
    await new Promise((r) => setTimeout(r, 50));
    expect(images(kpi("Total Documents"))).toEqual(["/assets/kpi/documents.svg"]);
  });

  it("keeps the illustration when only logo-less engines are connected, or the document list fails", async () => {
    mockApi([
      timeline,
      ["/api/overview", overview({ connected_databases: 1, database_activity: [{ name: "legacy", db_type: "mariadb", queries: 0 }] })],
      ["/api/files/datasets", []],
      ["/api/documents", { detail: "boom" }, 500],
    ]);
    await renderOverview();
    expect(images(kpi("Total Databases"))).toEqual(["/assets/kpi/database.svg"]);
    expect(kpi("Total Databases")).toHaveTextContent("Active data engines");
    await new Promise((r) => setTimeout(r, 50));
    expect(images(kpi("Total Documents"))).toEqual(["/assets/kpi/documents.svg"]);
    expect(screen.queryByText(/Could not load live dashboard analytics/)).toBeNull();
  });
});

describe("Knowledge base KPI cards", () => {
  it("shows file-type logos on Total Documents and illustrations on the rest", async () => {
    mockApi([
      ["/api/documents", [
        { id: 1, name: "a.pdf", file_type: "PDF", status: "Completed", size: 1048576, embeddings_count: 40 },
        { id: 2, name: "b.txt", file_type: "TXT", status: "Processing", size: 1048576, embeddings_count: 0 },
      ]],
    ]);
    render(<MemoryRouter><KnowledgeBasePage /></MemoryRouter>);
    await waitFor(() => expect(kpi("Total Documents")).toHaveTextContent("2"));
    expect(alts(kpi("Total Documents"))).toEqual(["PDF", "Text file"]);
    expect(images(kpi("Total Embeddings"))).toEqual(["/assets/kpi/embeddings.svg"]);
    expect(kpi("Total Embeddings")).toHaveTextContent("40");
    expect(images(kpi("Storage Used"))).toEqual(["/assets/kpi/storage.svg"]);
    expect(kpi("Storage Used")).toHaveTextContent("2.00 MB");
    expect(images(kpi("Indexing Status"))).toEqual(["/assets/kpi/checklist.svg"]);
    expect(kpi("Indexing Status")).toHaveTextContent("1 / 2");
    expect(kpi("Indexing Status")).toHaveTextContent("1 processing");
  });

  it("shows the documents illustration for an empty knowledge base", async () => {
    mockApi([["/api/documents", []]]);
    render(<MemoryRouter><KnowledgeBasePage /></MemoryRouter>);
    await waitFor(() => expect(images(kpi("Total Documents"))).toEqual(["/assets/kpi/documents.svg"]));
  });
});

describe("Logs KPI cards", () => {
  it("shows the log, success, failure and stopwatch illustrations with live numbers", async () => {
    mockApi([
      ["/api/databases", []],
      ["/api/logs", { items: [], total: 0, total_queries: 10, successful: 8, failed: 2, success_rate: 80, avg_response_time_ms: 120 }],
    ]);
    render(<MemoryRouter><LogsPage /></MemoryRouter>);
    await waitFor(() => expect(kpi("Total Queries")).toHaveTextContent("10"));
    expect(images(kpi("Total Queries"))).toEqual(["/assets/kpi/logs.svg"]);
    expect(images(kpi("Successful Queries"))).toEqual(["/assets/kpi/success.svg"]);
    expect(kpi("Successful Queries")).toHaveTextContent("80% success rate");
    expect(images(kpi("Failed Queries"))).toEqual(["/assets/kpi/failed.svg"]);
    expect(kpi("Failed Queries")).toHaveTextContent("Open a failed run to see why");
    expect(images(kpi("Avg Latency"))).toEqual(["/assets/kpi/stopwatch.svg"]);
    expect(kpi("Avg Latency")).toHaveTextContent("120 ms");
  });

  it("says 'No queries yet' instead of a green 0% when nothing has run", async () => {
    mockApi([["/api/databases", []], ["/api/logs", { items: [], total: 0, total_queries: 0, successful: 0, failed: 0, success_rate: 0, avg_response_time_ms: 0 }]]);
    render(<MemoryRouter><LogsPage /></MemoryRouter>);
    await waitFor(() => expect(kpi("Successful Queries")).toHaveTextContent("No queries yet"));
    expect(kpi("Successful Queries").lastElementChild).not.toHaveClass("text-success");
  });

  it("says so when nothing failed", async () => {
    mockApi([["/api/databases", []], ["/api/logs", { items: [], total: 0, total_queries: 3, successful: 3, failed: 0, success_rate: 100, avg_response_time_ms: 90 }]]);
    render(<MemoryRouter><LogsPage /></MemoryRouter>);
    await waitFor(() => expect(kpi("Failed Queries")).toHaveTextContent("No failed queries"));
  });
});

describe("AI insights KPI cards", () => {
  it("shows the lightbulb, warning, growth and target illustrations", async () => {
    mockApi([
      ["/api/databases", []],
      ["/api/insights", { insights: [], summary: { total_insights: 3, critical_count: 1, opportunities_count: 2, pending_actions_count: 4 }, has_connected_sources: true }],
    ]);
    render(<MemoryRouter><AIInsightsPage /></MemoryRouter>);
    await waitFor(() => expect(kpi("Active Insights")).toHaveTextContent("3"));
    expect(images(kpi("Active Insights"))).toEqual(["/assets/kpi/lightbulb.svg"]);
    expect(images(kpi("Critical / Warnings"))).toEqual(["/assets/kpi/warning.svg"]);
    expect(images(kpi("Growth Opportunities"))).toEqual(["/assets/kpi/growth.svg"]);
    expect(images(kpi("Pending Action Items"))).toEqual(["/assets/kpi/target.svg"]);
    expect(kpi("Pending Action Items")).toHaveTextContent("4");
  });
});

describe("Usage KPI cards", () => {
  it("shows the queries, coins, database and wallet illustrations with readable notes", () => {
    const data = {
      total_queries: 12, tokens_used: 45000, token_limit: 500000, available_tokens: 455000, avg_tokens_per_query: 3750,
      databases_count: 2, current_cost: "$29", plan: "Starter", measured_tokens: 30000, estimated_tokens: 15000,
      billable_units_used: 42, billable_units_limit: 500, active_reservations: 0, quota_source: "plan_policy",
      billing_period: "2026-12", has_estimated_legacy_data: false, accounting_cutover_at: null,
      usage_data: [], database_type_data: [], hourly_data: [],
    } as unknown as UsageDataResponse;
    document.body.innerHTML = renderToStaticMarkup(<UsagePage initialData={data} initialLedger={null} skipInitialFetch />);
    expect(images(kpi("Total Queries"))).toEqual(["/assets/kpi/queries.svg"]);
    expect(kpi("Total Queries")).toHaveTextContent("Processed in the last 7 days");
    expect(images(kpi("Tokens Used"))).toEqual(["/assets/kpi/coins.svg"]);
    expect(kpi("Tokens Used")).toHaveTextContent("Out of 500K monthly limit · 9% used");
    expect(images(kpi("Databases"))).toEqual(["/assets/kpi/database.svg"]);
    expect(images(kpi("Estimated Cost"))).toEqual(["/assets/kpi/wallet.svg"]);
    expect(kpi("Estimated Cost")).toHaveTextContent("Starter · 2026-12");
  });
});

describe("AI credentials KPI cards", () => {
  it("shows the requests, coins, key and stopwatch illustrations on the Usage tab", async () => {
    mockApi([
      ["/config", { org_mode: "system", byok_fallback_to_system: false, strict_privacy_mode: false, my_mode: "inherit", can_manage_org: false, providers: ["gemini", "groq"], max_keys_per_provider: 10, org_key_count: 0, org_active_key_count: 0, my_key_count: 0, my_active_key_count: 0 }],
      ["/keys?scope=", { scope: "me", credentials: [] }],
      ["/usage", { period_days: 30, totals: { requests: 7, successful_requests: 6, failed_requests: 1, total_tokens: 900, average_latency_ms: 210, success_rate: 85.7 }, by_source: { system: 5, organization: 1, personal: 1 }, daily: [], by_key: [] }],
    ]);
    render(<MemoryRouter><AICredentialsPage /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("tab", { name: /usage/i }));
    await waitFor(() => expect(kpi("AI requests")).toHaveTextContent("7"));
    expect(images(kpi("AI requests"))).toEqual(["/assets/kpi/requests.svg"]);
    expect(images(kpi("Tokens (est.)"))).toEqual(["/assets/kpi/coins.svg"]);
    expect(images(kpi("On your keys"))).toEqual(["/assets/kpi/key.svg"]);
    expect(kpi("On your keys")).toHaveTextContent("2");
    expect(images(kpi("Avg latency"))).toEqual(["/assets/kpi/stopwatch.svg"]);
    expect(kpi("Avg latency")).toHaveTextContent("210 ms");
  });
});

describe("every KPI card has an image", () => {
  it("leaves no card on the plain icon tile once data has loaded", async () => {
    mockApi([timeline, ["/api/overview", overview()], ["/api/files/datasets", []], ["/api/documents", []]]);
    await renderOverview();
    const cards = Array.from(document.querySelectorAll(".kpi-card"));
    expect(cards).toHaveLength(5);
    cards.forEach((c) => {
      expect(c.querySelector(".kpi-card-icon")).toBeNull();
      expect(c.querySelector("img")).not.toBeNull();
    });
  });
});
