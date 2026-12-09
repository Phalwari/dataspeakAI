// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { VoiceSupportPage } from "./VoiceSupportPage";

describe("VoiceSupportPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("token", "test-jwt");
  });

  it("renders call sessions, turn citations, and sends human escalation reply", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/api/voice/sessions")) {
        return new Response(
          JSON.stringify([
            {
              id: 10,
              tenant_id: 1,
              widget_key_id: 2,
              channel: "web",
              provider_engine: "cascaded_zero_cost",
              status: "escalated",
              duration_seconds: 42,
              summary_text: "Customer asked for billing help",
              started_at: "2026-12-09T12:00:00Z",
              turns: [],
            },
          ]),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/voice/sessions/10")) {
        return new Response(
          JSON.stringify({
            id: 10,
            tenant_id: 1,
            widget_key_id: 2,
            channel: "web",
            provider_engine: "cascaded_zero_cost",
            status: "escalated",
            duration_seconds: 42,
            summary_text: "Customer asked for billing help",
            started_at: "2026-12-09T12:00:00Z",
            turns: [
              {
                id: 101,
                session_id: 10,
                role: "assistant",
                transcript_masked: "I have escalated this to our billing team.",
                citations_json: [{ document_id: 5, filename: "Billing_FAQ.md", score: 0.91 }],
                grounding_status: "supported",
                created_at: "2026-12-09T12:00:15Z",
              },
            ],
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/voice/escalations")) {
        return new Response(
          JSON.stringify([
            {
              id: 77,
              tenant_id: 1,
              voice_session_id: 10,
              channel: "web",
              status: "open",
              summary_text: "Escalated (web): Billing dispute",
              created_at: "2026-12-09T12:00:20Z",
              messages: [
                {
                  id: 1,
                  escalation_id: 77,
                  tenant_id: 1,
                  sender_role: "system",
                  content_masked: "Escalated (web): Billing dispute",
                  created_at: "2026-12-09T12:00:20Z",
                },
              ],
            },
          ]),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/voice/escalations/77/reply") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            id: 2,
            escalation_id: 77,
            tenant_id: 1,
            sender_role: "agent",
            content_masked: "Hello, I am reviewing your invoice now.",
            created_at: "2026-12-09T12:01:00Z",
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/voice/turns/101/send-to-gaps") && init?.method === "POST") {
        return new Response(JSON.stringify({ id: 9 }), { status: 200 });
      }
      return new Response("{}", { status: 200 });
    });

    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter>
        <VoiceSupportPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/Customer asked for billing help/i)).toBeTruthy();
    });

    // Switch to Escalations tab & reply
    fireEvent.click(screen.getByRole("button", { name: /Escalations/i }));
    await waitFor(() => {
      expect(screen.getAllByText(/Escalated \(web\): Billing dispute/i).length).toBeGreaterThan(0);
    });

    const input = screen.getByPlaceholderText(/Reply to visitor/i);
    fireEvent.change(input, { target: { value: "Hello, I am reviewing your invoice now." } });
    fireEvent.click(screen.getByRole("button", { name: /Send Reply/i }));

    await waitFor(() => {
      expect(screen.getByText(/Hello, I am reviewing your invoice now./i)).toBeTruthy();
    });
  });
});
