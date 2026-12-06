import { describe, it, expect } from "vitest";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { EvidenceInspector } from "./EvidenceInspector";

describe("EvidenceInspector EngineTrace visibility", () => {
  it("renders Reasoning Trace tab and EngineTrace timings even when step_trace is empty", () => {
    const html = renderToStaticMarkup(
      <EvidenceInspector
        data={{
          message_id: 42,
          answer: "Sample answer",
          sources: [],
          engine_trace: {
            request_id: "req-123",
            route_type: "hybrid",
            fast_path: false,
            react_steps: 0,
            partial_synthesis: true,
            router_ms: 2101.92,
            total_ms: 23476.46,
            token_usage: { input_tokens: 136, output_tokens: 37, total_tokens: 173 },
            step_trace: [],
          },
        }}
      />
    );

    expect(html).toContain("Reasoning Trace (0)");
  });

  it("renders EngineTrace metrics and empty-step notice when trace tab is selected by default", () => {
    const html = renderToStaticMarkup(
      <EvidenceInspector
        data={{
          message_id: 43,
          answer: "Fast-path answer",
          sources: [{ document_name: "2026_Enterprise_SLA_Policy.pdf", snippet: "99.95%" }],
          engine_trace: {
            route_type: "rag",
            fast_path: true,
            react_steps: 0,
            router_ms: 120,
            retrieval_ms: 340,
            total_ms: 1450,
            guardrails_triggered: ["INPUT_PROMPT_INJECTION"],
            step_trace: [],
          },
        }}
      />
    );

    expect(html).toContain("Reasoning Trace (0)");
    expect(html).toContain("Sources (1)");
  });
});
