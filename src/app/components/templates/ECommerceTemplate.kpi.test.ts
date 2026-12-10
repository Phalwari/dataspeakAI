// @vitest-environment jsdom
import { describe, it, expect } from "vitest";
import { computeKpiValue } from "./ECommerceTemplate";

// 400-row churn sample: 57 churned (14.25%).
const rows = Array.from({ length: 400 }, (_, i) => ({ churned: i < 57 ? 1 : 0, mrr: 100 }));

describe("computeKpiValue (filtered KPI recompute)", () => {
  it("averages a binary flag shown as a percent and scales it to 0-100", () => {
    expect(computeKpiValue(rows, "churned", "mean", "Churn Rate", "percent")).toBeCloseTo(14.25, 6);
  });

  it("never sums a binary flag shown as a percent", () => {
    expect(computeKpiValue(rows, "churned", "sum", "Churned", "percent")).toBeCloseTo(14.25, 6);
  });

  it("leaves percent values already on a 0-100 scale unchanged", () => {
    const pct = [{ rate: 20 }, { rate: 40 }];
    expect(computeKpiValue(pct, "rate", "mean", "Rate", "percent")).toBe(30);
  });

  it("keeps non-percent sums as totals", () => {
    expect(computeKpiValue(rows, "mrr", "sum", "MRR", "currency")).toBe(40000);
  });
});
