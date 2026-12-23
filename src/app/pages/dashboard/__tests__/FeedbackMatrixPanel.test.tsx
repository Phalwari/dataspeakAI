// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { FeedbackMatrixPanel } from "../FeedbackMatrixPanel";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

describe("FeedbackMatrixPanel (SI-1.2-A-T04)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("token", "test-jwt");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = (init?.method || "GET").toUpperCase();
        if (url.endsWith("/api/evaluations/matrix-runs") && method === "GET") {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        if (url.endsWith("/api/evaluations/matrix-runs") && method === "POST") {
          return new Response(
            JSON.stringify({
              id: 11,
              name: "Q4 Swap",
              status: "completed",
              candidates_json: [
                {
                  provider: "gemini",
                  model: "gemini-2.5-flash",
                  key_source: "system",
                  status: "completed",
                  cost_usd: 0.002,
                  metrics: {
                    sql_execution_accuracy: 1.0,
                    faithfulness: 0.92,
                    abstention_accuracy: 1.0,
                    p95_latency_ms: 120,
                  },
                  delta: { sql_execution_accuracy: 0.0, estimated_cost_usd: 0.0 },
                },
                {
                  provider: "groq",
                  model: "llama-3.3-70b",
                  key_source: "own",
                  status: "completed",
                  cost_usd: 0.001,
                  metrics: {
                    sql_execution_accuracy: 0.5,
                    faithfulness: 0.85,
                    abstention_accuracy: 0.9,
                    p95_latency_ms: 85,
                  },
                  delta: { sql_execution_accuracy: -0.5, estimated_cost_usd: -0.001 },
                },
              ],
            }),
            { status: 200 }
          );
        }
        return new Response(JSON.stringify({}), { status: 200 });
      })
    );
  });

  it("runs a 2-model matrix and displays side-by-side deltas and regression badge", async () => {
    render(
      <FeedbackMatrixPanel
        datasets={[{ id: 1, name: "Golden SQL", is_frozen: true }]}
        prompts={[{ id: 1, name: "rag_synthesis", version_tag: "v1" }]}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: /Run matrix/i }));
    await waitFor(() => {
      expect(screen.getByText("gemini-2.5-flash")).toBeTruthy();
      expect(screen.getByText("llama-3.3-70b")).toBeTruthy();
    });
    expect(screen.getByText(/Regression/i)).toBeTruthy();
    expect(screen.getByText(/-50\.0%/i)).toBeTruthy();
  });
});
