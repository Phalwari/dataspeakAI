import { describe, expect, it } from "vitest";
import { stripSuggestionMarkdown } from "./ChatPage";

describe("stripSuggestionMarkdown", () => {
  it("strips inline bold markdown markers from suggested questions", () => {
    expect(
      stripSuggestionMarkdown("What are the **monthly sales trends** within each year?")
    ).toBe("What are the monthly sales trends within each year?");
  });

  it("strips double-underscore bold, backtick code, and italic markers", () => {
    expect(
      stripSuggestionMarkdown("Compare __net_revenue__ and `avg_order_value` for *Q4*?")
    ).toBe("Compare net_revenue and avg_order_value for Q4?");
  });

  it("preserves snake_case underscores and spaced multiplication operators", () => {
    expect(
      stripSuggestionMarkdown("How does total_revenue compare for 2 * 3 regions?")
    ).toBe("How does total_revenue compare for 2 * 3 regions?");
  });
});
