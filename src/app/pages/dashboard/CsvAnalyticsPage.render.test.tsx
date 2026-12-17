// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { CsvAnalyticsPage } from "./CsvAnalyticsPage";
import { AnalyticsProvider } from "../../context/AnalyticsContext";
import DataSpeakDashboard from "../../components/templates/ECommerceTemplate";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
}));

vi.mock("recharts", async (orig) => {
  const actual: any = await orig();
  return {
    ...actual,
    ResponsiveContainer: ({ children }: any) => <div style={{ width: 400, height: 200 }}>{children}</div>,
  };
});

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

const DATASETS = [
  { id: 6, name: "covid.csv", file_type: "csv", file_size: "515 KB", row_count: 2500, columns: ["a", "b", "c"], created_at: "2026-12-09T21:44:50" },
  { id: 4, name: "churn.csv", file_type: "csv", file_size: "668 KB", row_count: 10000, columns: ["x"], created_at: "2026-10-20T10:00:00" },
];

const ROWS = [
  { gender: "Male", cost: 100, note: null },
  { gender: "Female", cost: 300, note: "ok" },
  { gender: "Female", cost: 500, note: "ok" },
];

const ML = {
  df_stats: {
    total_rows: 2500,
    total_columns: 3,
    columns: ["gender", "cost", "note"],
    column_stats: {
      gender: { type: "categorical", unique_count: 2, missing_pct: 0 },
      cost: { type: "numeric", unique_count: 3, missing_pct: 0 },
      note: { type: "text", unique_count: 1, missing_pct: 33.3 },
    },
    sample_rows: ROWS,
  },
  key_metrics: [{ label: "Avg Cost", value: "$300", raw_value: 300, column: "cost", format: "currency" }],
  charts: [],
  ml_insights: { insights_full: [{ text: "Costs are rising fast.", severity: "high" }] },
  automl_results: {
    problem_type: "regression",
    best_model: { model: "Random Forest", score: 0.998, metric: "R² Score", evaluation_scope: "final_holdout" },
  },
  strategy: { domain: "healthcare", business_context: "Hospital costs by patient." },
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function renderPage() {
  return render(
    <AnalyticsProvider>
      <CsvAnalyticsPage />
    </AnalyticsProvider>
  );
}

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", ResizeObserverStub);
  localStorage.setItem("token", "test-jwt");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("CsvAnalyticsPage", () => {
  it("lists datasets with rows, columns, size and date", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => (url.endsWith("/files/datasets") ? json(DATASETS) : json({}))));
    renderPage();

    const item = await screen.findByRole("button", { name: "Open dataset covid.csv" });
    expect(within(item).getByText("2,500")).toBeInTheDocument();
    expect(within(item).getByText("3")).toBeInTheDocument();
    expect(within(item).getByText("515 KB")).toBeInTheDocument();
    expect(within(item).getByText(/2026/)).toBeInTheDocument();
    expect(screen.getByText("12,500")).toBeInTheDocument(); // rows analysed across datasets
  });

  it("shows a page-wide drop target for dragged files and rejects other file types", async () => {
    const { toast } = await import("sonner");
    vi.stubGlobal("fetch", vi.fn(async (url: string) => (url.endsWith("/files/datasets") ? json(DATASETS) : json({}))));
    renderPage();

    const card = await screen.findByRole("button", { name: "Open dataset covid.csv" });
    const file = new File(["a,b"], "notes.txt", { type: "text/plain" });
    const dataTransfer = { types: ["Files"], files: [file], dropEffect: "none" };

    fireEvent.dragEnter(card, { dataTransfer });
    expect(screen.getByText("Drop to upload and analyse")).toBeInTheDocument();

    fireEvent.drop(card, { dataTransfer });
    expect(screen.queryByText("Drop to upload and analyse")).not.toBeInTheDocument();
    expect(toast.error).toHaveBeenCalledWith(expect.stringMatching(/CSV or Excel/));
  });

  it("ignores drags that carry no files", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => (url.endsWith("/files/datasets") ? json(DATASETS) : json({}))));
    renderPage();

    const card = await screen.findByRole("button", { name: "Open dataset covid.csv" });
    fireEvent.dragEnter(card, { dataTransfer: { types: ["text/plain"], files: [] } });
    expect(screen.queryByText("Drop to upload and analyse")).not.toBeInTheDocument();
  });

  it("shows a clear error, not an empty dashboard, when the file is gone", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.endsWith("/files/datasets")) return json(DATASETS);
      return json({ detail: "File not found" }, 404);
    }));
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Open dataset churn.csv" }));

    expect(await screen.findByText("Could not open churn.csv")).toBeInTheDocument();
    expect(screen.getByText(/no longer on the server/)).toBeInTheDocument();
    expect(screen.queryByText(/rows loaded/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Try again/ })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /All datasets/ }));
    expect(await screen.findByRole("button", { name: "Open dataset covid.csv" })).toBeInTheDocument();
  });

  it("opens the dashboard for a dataset that analyses successfully", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.endsWith("/files/datasets")) return json(DATASETS);
      if (url.includes("/files/6/data")) return json(ROWS);
      if (url.includes("/quick-stats/6")) return json(ML);
      if (url.includes("/stream-ml/6") || url.includes("/ml-analysis/6")) return json(ML);
      return json({});
    }));
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Open dataset covid.csv" }));

    expect(await screen.findByRole("heading", { name: "covid.csv" })).toBeInTheDocument();
    expect(screen.getByText("Hospital costs by patient.")).toBeInTheDocument();
  });

  it("renders quick-stats immediately, streams SSE progress, and supports target re-train & Ask this CSV", async () => {
    const encoder = new TextEncoder();
    const makeSseResponse = () => {
      const sseBody = new ReadableStream({
        start(controller) {
          controller.enqueue(
            encoder.encode(
              `data: ${JSON.stringify({ type: "progress", stage: "automl", step: 4, total: 6, message: "Training AutoML..." })}\n\n`
            )
          );
          controller.enqueue(
            encoder.encode(
              `data: ${JSON.stringify({
                type: "result",
                data: {
                  ...ML,
                  selected_target: "cost",
                  selected_problem_type: "regression",
                  available_targets: [{ column: "cost", problem_type: "regression" }],
                },
              })}\n\n`
            )
          );
          controller.close();
        },
      });
      return new Response(sseBody, { status: 200, headers: { "Content-Type": "text/event-stream" } });
    };

    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/files/datasets")) return json(DATASETS);
      if (url.includes("/files/6/data")) return json(ROWS);
      if (url.includes("/quick-stats/6")) return json({ ...ML, quick_stats: true, automl_results: null });
      if (url.includes("/stream-ml/6")) {
        return makeSseResponse();
      }
      if (url.includes("/file-insights/chat/6") && init?.method === "POST") {
        return json({ response: "Average cost is $300 across 2,500 rows." });
      }
      return json({});
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Open dataset covid.csv" }));

    expect(await screen.findByRole("heading", { name: "covid.csv" })).toBeInTheDocument();
    // Persistent upload button remains mounted while a dataset is open
    expect(screen.getByRole("button", { name: /Upload CSV \/ Excel/i })).toBeInTheDocument();

    // Target selector + Re-train Model
    await screen.findByLabelText("Target column");
    fireEvent.click(screen.getByRole("button", { name: /Re-train Model/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/file-insights/stream-ml/6?refresh=true"),
        expect.anything()
      );
    });

    // Inline Ask this CSV
    fireEvent.change(screen.getByLabelText("Ask this CSV"), { target: { value: "What is the avg cost?" } });
    fireEvent.click(screen.getByRole("button", { name: /^Ask$/i }));
    expect(await screen.findByText("Average cost is $300 across 2,500 rows.")).toBeInTheDocument();
  });

  it("marks orphaned datasets with File missing badge and blocks opening", async () => {
    const withOrphan = [
      ...DATASETS,
      { id: 9, name: "orphan.csv", file_type: "csv", file_size: "12 KB", row_count: 10, columns: ["a"], storage_available: false, created_at: "2026-12-01T10:00:00" },
    ];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => (url.endsWith("/files/datasets") ? json(withOrphan) : json({}))));
    renderPage();

    const orphanCard = await screen.findByRole("button", { name: "Missing dataset file orphan.csv" });
    expect(within(orphanCard).getByText("File missing")).toBeInTheDocument();
    expect(within(orphanCard).getByRole("button", { name: "Remove" })).toBeInTheDocument();
    fireEvent.click(orphanCard);
    expect(screen.queryByText("Analysing your data")).not.toBeInTheDocument();
  });
});

describe("DataSpeakDashboard (CSV)", () => {
  it("shows insights by severity, the model card and a leakage warning", () => {
    render(<DataSpeakDashboard templateName="covid.csv" usingSampleData={false} mlData={ML} data={ROWS} />);

    expect(screen.getByText("High impact")).toBeInTheDocument();
    expect(screen.getByText("Costs are rising fast.")).toBeInTheDocument();
    expect(screen.getByText("Predictive model")).toBeInTheDocument();
    expect(screen.getByText(/near-perfect score/)).toBeInTheDocument();
    expect(screen.getByText("Column profile")).toBeInTheDocument();
  });

  it("never invents filters for columns the file does not have", () => {
    // No column list from the pipeline: the old code fell back to template filters (Month, Status).
    const noCategorical = { ...ML, df_stats: { total_rows: 3 } };
    render(<DataSpeakDashboard templateName="numbers.csv" usingSampleData={false} mlData={noCategorical} data={ROWS} />);
    expect(screen.queryByText(/Month/)).not.toBeInTheDocument();
    expect(screen.queryByText(/^Filters/)).not.toBeInTheDocument();
  });

  it("keeps the currency sign when a filter recalculates a KPI", () => {
    render(<DataSpeakDashboard templateName="covid.csv" usingSampleData={false} mlData={ML} data={ROWS} />);

    fireEvent.click(screen.getByRole("button", { name: /Gender/ }));
    fireEvent.click(screen.getByRole("option", { name: "Female" }));

    expect(screen.getByText("$400")).toBeInTheDocument();
    expect(screen.getByText(/Showing 2 of 3 loaded rows/)).toBeInTheDocument();
  });

  it("previews rows without a fake totals row and shows empty cells as a dash", () => {
    render(<DataSpeakDashboard templateName="covid.csv" usingSampleData={false} mlData={ML} data={ROWS} />);
    const table = screen.getAllByRole("table")[0];
    expect(within(table).queryByText("Total")).not.toBeInTheDocument();
    expect(within(table).getAllByText("—").length).toBeGreaterThan(0);
  });
});
