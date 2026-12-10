import { describe, it, expect } from "vitest";
import { dedupeCitations } from "../ui/WidgetApp";

describe("widget citation chips (L6)", () => {
  it("shows one chip per document and page", () => {
    const src = { document_name: "Reliability_Benchmark.pdf", page_number: 1 };
    const out = dedupeCitations([src, { ...src }, { ...src }, { ...src, page_number: 2 }, { document_name: "SLA.pdf" }]);
    expect(out.map((s) => `${s.document_name}:${s.page_number ?? ""}`)).toEqual([
      "Reliability_Benchmark.pdf:1",
      "Reliability_Benchmark.pdf:2",
      "SLA.pdf:",
    ]);
  });
});
