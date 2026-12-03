import { describe, it, expect, vi } from "vitest";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ActiveContextBar, type StructuredContextState } from "./ChatPage";

describe("ActiveContextBar (NR-4.1-C)", () => {
  it("renders active context chips and reset button when context is populated", () => {
    const ctx: StructuredContextState = {
      source_mode: "sql",
      database_id: 1,
      database_name: "SalesDB",
      metric: { id: 10, name: "Net Revenue", version: 1, status: "approved" },
      filters: [{ field: "city", op: "=", value: "Lahore" }],
      date_range: { start: "2026-01-01", end: "2026-03-31", label: "Q1 2026" },
      comparison: { type: "same_period_last_year", label: "Same period last year" },
    };

    const html = renderToStaticMarkup(
      <ActiveContextBar
        activeContext={ctx}
        isSharedReadOnly={false}
        onRemoveChip={vi.fn()}
        onReset={vi.fn()}
      />
    );

    expect(html).toContain("Active context:");
    expect(html).toContain("DB: SalesDB");
    expect(html).toContain("Metric: Net Revenue");
    expect(html).toContain("city = Lahore");
    expect(html).toContain("Period: Q1 2026");
    expect(html).toContain("vs Same period last year");
    expect(html).toContain("Reset context");
    expect(html).toContain("Remove database context");
    expect(html).toContain("Remove filter city");
  });

  it("hides remove and reset controls for read-only shared conversations", () => {
    const ctx: StructuredContextState = {
      database_name: "SalesDB",
      filters: [{ field: "city", op: "=", value: "Lahore" }],
    };

    const html = renderToStaticMarkup(
      <ActiveContextBar
        activeContext={ctx}
        isSharedReadOnly={true}
        onRemoveChip={vi.fn()}
        onReset={vi.fn()}
      />
    );

    expect(html).toContain("DB: SalesDB");
    expect(html).not.toContain("Reset context");
    expect(html).not.toContain("Remove database context");
  });

  it("renders nothing when context is null or empty", () => {
    const html = renderToStaticMarkup(
      <ActiveContextBar
        activeContext={null}
        isSharedReadOnly={false}
        onRemoveChip={vi.fn()}
        onReset={vi.fn()}
      />
    );
    expect(html).toBe("");
  });
});
