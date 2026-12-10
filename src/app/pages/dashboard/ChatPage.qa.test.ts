import { describe, it, expect } from "vitest";
import { formatCell, stripSuggestedFollowups, parseChatLaunchParams } from "./ChatPage";
import { stripMarkdownPreview } from "./EvidenceExplorerPage";
import { getGroundingBadgeStyle } from "../../components/EvidenceInspector";

describe("QA 2026-12-10 chat fixes", () => {
  it("formats non-integer SQL cells to at most 2 decimals (L3)", () => {
    expect(formatCell(52831.149999999994)).toBe(new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(52831.15));
    expect(formatCell(24000)).toBe("24000");
    expect(formatCell("Alps Insure")).toBe("Alps Insure");
    expect(formatCell(null)).toBe("");
  });

  it("strips the suggested follow-ups block but keeps the answer (L5)", () => {
    const text = "Total overdue is **$265,419.29**.\n\n**Suggested Follow-ups:**\n1. Which orgs owe most?\n2. Trend by month?";
    expect(stripSuggestedFollowups(text)).toBe("Total overdue is **$265,419.29**.");
    expect(stripSuggestedFollowups("Plain answer.")).toBe("Plain answer.");
  });

  it("reads database deep-link params (H5)", () => {
    expect(parseChatLaunchParams(new URLSearchParams("database_id=18&source=database"))).toEqual({
      databaseId: 18,
      source: "database",
    });
    expect(parseChatLaunchParams(new URLSearchParams("database_id=18"))).toEqual({ databaseId: 18, source: "database" });
    expect(parseChatLaunchParams(new URLSearchParams("database_id=abc"))).toEqual({ databaseId: null, source: null });
  });

  it("strips markdown from evidence previews and labels not_checked (L7)", () => {
    expect(stripMarkdownPreview("**Total** is $5.\n- item one\n## Heading")).toBe("Total is $5. item one Heading");
    expect(getGroundingBadgeStyle("not_checked").label).toBe("Not Checked");
  });
});
