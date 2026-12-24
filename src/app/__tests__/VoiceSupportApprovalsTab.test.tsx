// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { VoiceSupportPage } from "../pages/dashboard/VoiceSupportPage";

vi.mock("../pages/dashboard/voiceSupport", () => ({
  fetchVoiceSessions: vi.fn().mockResolvedValue([]),
  fetchEscalations: vi.fn().mockResolvedValue([]),
  fetchVoiceSessionDetail: vi.fn().mockResolvedValue(null),
  replyToEscalation: vi.fn(),
  resolveEscalation: vi.fn(),
  promoteTurnToEval: vi.fn(),
  sendTurnToKnowledgeGaps: vi.fn(),
}));

describe("VoiceSupportPage Action Approvals tab (SI-3.1-C-T01)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("token", "test-admin-token");
  });

  afterEach(() => {
    cleanup();
  });

  it("renders pending approval card and approves via POST /api/actions/approvals/:id/approve", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/actions/approvals") && (!init || !init.method || init.method === "GET")) {
        return {
          ok: true,
          status: 200,
          json: async () => [
            {
              id: 42,
              tenant_id: 1,
              ledger_id: 10,
              action_name: "initiate_shopify_return",
              provider: "shopify",
              arguments_json: { order_number: "1001", amount_usd: 75 },
              amount_usd: 75,
              confidence_score: 0.91,
              channel: "voice",
              transcript_excerpt: "Customer asked for a $75 refund on damaged order #1001.",
              status: "pending",
              ledger_status: "pending_approval",
            },
          ],
        } as Response;
      }
      if (url.includes("/api/actions/approvals/42/approve") && init?.method === "POST") {
        return {
          ok: true,
          status: 200,
          json: async () => ({ ok: true, status: "executed", external_reference: "RET-1001" }),
        } as Response;
      }
      return { ok: true, status: 200, json: async () => ({}) } as Response;
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<VoiceSupportPage />);
    const tabBtn = await screen.findByRole("button", { name: /action approvals/i });
    fireEvent.click(tabBtn);

    expect(await screen.findByText(/initiate_shopify_return/i)).toBeTruthy();
    expect(screen.getByText(/\$75\.00/)).toBeTruthy();
    expect(screen.getByText(/damaged order #1001/i)).toBeTruthy();

    const approveBtn = screen.getByRole("button", { name: /^approve$/i });
    fireEvent.click(approveBtn);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/actions/approvals/42/approve"),
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("shows permission error message on 403 without crashing", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: false,
        status: 403,
        json: async () => ({ detail: "Admin privileges required" }),
      })) as unknown as typeof fetch
    );

    render(<VoiceSupportPage />);
    const tabBtn = await screen.findByRole("button", { name: /action approvals/i });
    fireEvent.click(tabBtn);

    expect(await screen.findByText(/admin/i)).toBeTruthy();
  });
});
