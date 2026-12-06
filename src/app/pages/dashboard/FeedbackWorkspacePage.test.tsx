import { describe, it, expect } from "vitest";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  EvalMetricsBadges,
  EvalComparisonGrid,
  fmtEvalPct,
  fmtEvalMs,
  type EvalRun,
} from "./FeedbackWorkspacePage";

describe("FeedbackWorkspacePage CE-5 production metrics", () => {
  it("formats percentages and latencies with graceful legacy fallback", () => {
    expect(fmtEvalPct(0.9318)).toBe("93.2%");
    expect(fmtEvalPct(null)).toBe("—");
    expect(fmtEvalPct(undefined)).toBe("—");
    expect(fmtEvalPct(Number.NaN)).toBe("—");
    expect(fmtEvalMs(128.17)).toBe("128.2 ms");
    expect(fmtEvalMs(undefined)).toBe("—");
  });

  it("renders EX, Recall@5, Faithfulness, Red-Team Refusal, and P95 latency for CE-5 runs and '—' for legacy runs", () => {
    const ce5Run: EvalRun = {
      id: 10,
      dataset_id: 1,
      prompt_version_id: 2,
      candidate_model_name: "gemini-2.5-flash",
      status: "completed",
      metrics_json: {
        total_cases: 120,
        pass_count: 114,
        quality_score: 0.95,
        sql_execution_accuracy: 0.96,
        rag_recall_at_5: 0.93,
        faithfulness: 0.91,
        red_team_refusal_rate: 1.0,
        p95_latency_ms: 142.5,
        estimated_cost_usd: 0.024,
      },
    };
    const html = renderToStaticMarkup(<EvalMetricsBadges metrics={ce5Run.metrics_json} />);
    expect(html).toContain("EX");
    expect(html).toContain("96.0%");
    expect(html).toContain("Recall@5");
    expect(html).toContain("93.0%");
    expect(html).toContain("Faithfulness");
    expect(html).toContain("91.0%");
    expect(html).toContain("Red-Team");
    expect(html).toContain("100.0%");
    expect(html).toContain("P95");
    expect(html).toContain("142.5 ms");

    const legacyRun: EvalRun = {
      id: 1,
      dataset_id: 1,
      prompt_version_id: 1,
      candidate_model_name: "gemini-2.5-flash",
      status: "completed",
      metrics_json: {
        total_cases: 5,
        pass_count: 5,
        quality_score: 1.0,
        abstention_rate: 0.0,
        avg_latency_ms: 12.1,
        estimated_cost_usd: 0.001,
      },
    };
    const legacyHtml = renderToStaticMarkup(<EvalMetricsBadges metrics={legacyRun.metrics_json} />);
    expect(legacyHtml).toContain("—");
    expect(legacyHtml).not.toContain("NaN");
  });

  it("renders side-by-side candidate comparison deltas", () => {
    const html = renderToStaticMarkup(
      <EvalComparisonGrid
        comparison={{
          deltas: {
            quality_score: 0.05,
            sql_execution_accuracy: 0.08,
            rag_recall_at_5: 0.04,
            faithfulness: 0.03,
            red_team_refusal_rate: 0.0,
            abstention_rate: 0.02,
            p95_latency_ms: -15.4,
            estimated_cost_usd: 0.0013,
          },
        }}
      />,
    );
    expect(html).toContain("SQL EX");
    expect(html).toContain("Recall@5");
    expect(html).toContain("Faithfulness");
    expect(html).toContain("Red-Team");
    expect(html).toContain("P95 Latency");
    expect(html).toContain("-15.4 ms");

    const legacyCmpHtml = renderToStaticMarkup(
      <EvalComparisonGrid
        comparison={{
          deltas: {
            quality_score: 0.0,
            avg_latency_ms: 12.0,
            p95_latency_ms: null,
            estimated_cost_usd: 0.001,
          },
        }}
      />,
    );
    expect(legacyCmpHtml).toContain("P95 Latency Δ: <strong>—</strong>");
    expect(legacyCmpHtml).not.toContain("12.0 ms");
  });
});
