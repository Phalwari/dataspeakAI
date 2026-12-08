// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { KnowledgeGapsPanel } from "./components/KnowledgeGapsPanel";
import { buildResolveRequest, channelLabel, formatLastSeen, type KnowledgeGap } from "./knowledgeGaps";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
}));

function gap(overrides: Partial<KnowledgeGap> = {}): KnowledgeGap {
  return {
    id: 1,
    tenant_id: 7,
    scrubbed_question: "How long does shipping take to [REDACTED_EMAIL]?",
    source_channel: "widget",
    capture_reason: "abstained",
    visibility: "public",
    occurrence_count: 12,
    status: "open",
    last_seen_at: "2026-12-08T10:00:00",
    ...overrides,
  };
}

type Call = { url: string; init?: RequestInit };

function mockApi(pages: KnowledgeGap[][]) {
  const calls: Call[] = [];
  let listCall = 0;
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    if (url.includes("/resolve")) return json({ gap: {}, document_id: 3, index_status: "Completed" });
    if (url.includes("/dismiss")) return json({});
    const items = pages[Math.min(listCall, pages.length - 1)];
    listCall += 1;
    return json({ items, total: items.length, limit: 100, offset: 0 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

beforeEach(() => {
  localStorage.setItem("token", "test-token");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  localStorage.clear();
});

describe("knowledgeGaps helpers", () => {
  it("rejects blank answers and trims the request", () => {
    expect(buildResolveRequest("   ", "public")).toBeNull();
    expect(buildResolveRequest("x".repeat(20001), "public")).toBeNull();
    expect(buildResolveRequest("  Answer  ", "internal", "  Q?  ")).toEqual({
      answer_markdown: "Answer",
      visibility: "internal",
      question_override: "Q?",
    });
  });

  it("parses naive UTC, Z and negative/positive offsets", () => {
    const utc = new Date("2026-12-08T10:00:00Z").toLocaleString();
    expect(formatLastSeen("2026-12-08T10:00:00")).toBe(utc);
    expect(formatLastSeen("2026-12-08T10:00:00Z")).toBe(utc);
    expect(formatLastSeen("2026-12-08T05:00:00-05:00")).toBe(utc);
    expect(formatLastSeen("2026-12-08T15:00:00+05:00")).toBe(utc);
    expect(formatLastSeen(null)).toBe("—");
  });

  it("labels channels", () => {
    expect(channelLabel("widget")).toBe("Widget");
    expect(channelLabel("voice")).toBe("Voice");
    expect(channelLabel("dashboard")).toBe("Dashboard");
  });
});

describe("KnowledgeGapsPanel", () => {
  it("lists clustered gaps with channel badge and hit count", async () => {
    mockApi([[gap(), gap({ id: 2, source_channel: "dashboard", occurrence_count: 1, scrubbed_question: "VPN schedule?" })]]);
    render(<KnowledgeGapsPanel canManage />);
    const list = await screen.findByRole("list", { name: "Knowledge gaps" });
    expect(within(list).getByText("Widget")).toBeInTheDocument();
    expect(within(list).getByText("Dashboard")).toBeInTheDocument();
    expect(within(list).getByText("asked 12 times")).toBeInTheDocument();
    expect(within(list).getByText("asked 1 time")).toBeInTheDocument();
  });

  it("keeps Add to Knowledge Base disabled until an answer is typed", async () => {
    mockApi([[gap()]]);
    const user = userEvent.setup();
    render(<KnowledgeGapsPanel canManage />);
    await user.click(await screen.findByText(/How long does shipping take/));
    const add = screen.getByRole("button", { name: /Add to Knowledge Base/ });
    expect(add).toBeDisabled();
    await user.type(screen.getByLabelText("Answer (Markdown)"), "   ");
    expect(add).toBeDisabled();
    await user.type(screen.getByLabelText("Answer (Markdown)"), "Five days.");
    expect(add).toBeEnabled();
  });

  it("resolve sends the expected body and refreshes the list", async () => {
    const calls = mockApi([[gap()], []]);
    const user = userEvent.setup();
    render(<KnowledgeGapsPanel canManage />);
    await user.click(await screen.findByText(/How long does shipping take/));
    await user.click(screen.getByRole("radio", { name: /Internal only/ }));
    await user.type(screen.getByLabelText("Answer (Markdown)"), "Shipping takes 7 to 10 business days.");
    await user.click(screen.getByRole("button", { name: /Add to Knowledge Base/ }));

    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Answer added to the knowledge base"));
    const resolve = calls.find((c) => c.url.endsWith("/api/knowledge-gaps/1/resolve"));
    expect(resolve?.init?.method).toBe("POST");
    expect(JSON.parse(String(resolve?.init?.body))).toEqual({
      answer_markdown: "Shipping takes 7 to 10 business days.",
      visibility: "internal",
      question_override: "How long does shipping take to [REDACTED_EMAIL]?",
    });
    expect((resolve?.init?.headers as Record<string, string>).Authorization).toBe("Bearer test-token");
    expect(calls.filter((c) => c.url.includes("/api/knowledge-gaps?status=open")).length).toBe(2);
    expect(await screen.findByText(/No open knowledge gaps/)).toBeInTheDocument();
  });

  it("dismiss removes the row", async () => {
    const calls = mockApi([[gap(), gap({ id: 2, scrubbed_question: "Second question?" })]]);
    const user = userEvent.setup();
    render(<KnowledgeGapsPanel canManage />);
    await user.click(await screen.findByText("Second question?"));
    await user.click(screen.getByRole("button", { name: /Dismiss/ }));
    await waitFor(() => expect(screen.queryByText("Second question?")).not.toBeInTheDocument());
    expect(calls.some((c) => c.url.endsWith("/api/knowledge-gaps/2/dismiss") && c.init?.method === "POST")).toBe(true);
    expect(screen.getByText(/How long does shipping take/)).toBeInTheDocument();
  });

  it("hides mutation controls for roles without source-manager capability", async () => {
    mockApi([[gap()]]);
    const user = userEvent.setup();
    render(<KnowledgeGapsPanel canManage={false} />);
    await user.click(await screen.findByText(/How long does shipping take/));
    expect(screen.queryByRole("button", { name: /Add to Knowledge Base/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Dismiss/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Only administrators and developers/)).toBeInTheDocument();
  });

  it("shows an error toast when the list fails to load", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "boom" }), { status: 500 })));
    render(<KnowledgeGapsPanel canManage />);
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("boom"));
  });
});
