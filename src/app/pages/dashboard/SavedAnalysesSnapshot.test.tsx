// @vitest-environment jsdom
import { describe, it, expect, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { SnapshotView } from "./SavedAnalysesPage";

afterEach(cleanup);

describe("SnapshotView", () => {
  it("renders metrics as KPIs and results as a table", () => {
    render(
      <SnapshotView
        snapshot={{
          completeness: "complete",
          generated_at: "2026-12-10T10:00:00Z",
          metrics: [{ name: "Total invoiced", value: 52831.149999999994, unit: "USD" }],
          results: {
            columns: ["region", "breaches"],
            rows: [{ region: "EU", breaches: 12 }],
            row_count: 1,
            is_truncated: false,
          },
        }}
      />,
    );
    expect(screen.getByText("Total invoiced")).toBeInTheDocument();
    expect(screen.getByText(/52,831\.15/)).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "region" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "EU" })).toBeInTheDocument();
    expect(screen.getByText("Raw snapshot JSON")).toBeInTheDocument();
  });

  it("explains a definition-only snapshot", () => {
    render(<SnapshotView snapshot={{ completeness: "definition_only", parameters: { region: "EU" } }} />);
    expect(screen.getByText(/no executable SQL query or metric/)).toBeInTheDocument();
  });
});
