// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { AICredentialsPage } from "../AICredentialsPage";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

describe("AICredentialsPage MCP Interoperability tab (SI-1.1-B-T03)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("token", "test-jwt");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = (init?.method || "GET").toUpperCase();

        if (url.includes("/api/ai-credentials/config")) {
          return new Response(
            JSON.stringify({
              can_manage_org: true,
              org_mode: "system",
              org_active_key_count: 0,
              user_mode: "inherit",
              user_active_key_count: 0,
              byok_fallback_to_system: false,
              strict_privacy_mode: false,
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/ai-credentials/keys")) {
          return new Response(JSON.stringify({ credentials: [] }), { status: 200 });
        }
        if (url.includes("/api/ai-credentials/usage")) {
          return new Response(
            JSON.stringify({
              days: 30,
              totals: {
                requests: 0,
                total_tokens: 0,
                success_rate: 100,
                average_latency_ms: 0,
                failed_requests: 0,
              },
              by_source: { system: 0, organization: 0, personal: 0 },
              by_key: [],
              by_provider: [],
              by_feature: [],
              daily: [],
            }),
            { status: 200 }
          );
        }
        if (url.endsWith("/api/mcp/tokens") && method === "GET") {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        if (url.endsWith("/api/mcp/tokens") && method === "POST") {
          return new Response(
            JSON.stringify({
              id: 7,
              tenant_id: 1,
              user_id: 1,
              name: "Cursor",
              token_prefix: "mcp_live_abc123",
              scopes_json: ["mcp:sql:read"],
              token: "mcp_live_secret_token_once",
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/mcp/tokens/7") && method === "DELETE") {
          return new Response(
            JSON.stringify({
              id: 7,
              tenant_id: 1,
              user_id: 1,
              name: "Cursor",
              token_prefix: "mcp_live_abc123",
              scopes_json: ["mcp:sql:read"],
              revoked_at: "2026-12-23T00:00:00Z",
            }),
            { status: 200 }
          );
        }
        if (url.endsWith("/api/mcp/servers") && method === "GET") {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        if (url.endsWith("/api/mcp/servers") && method === "POST") {
          return new Response(
            JSON.stringify({
              id: 3,
              tenant_id: 1,
              name: "Zendesk MCP",
              endpoint_url: "https://mcp.example.com/mcp",
              has_auth_header: false,
              enabled: true,
              allowed_tools_json: [],
              timeout_seconds: 10,
            }),
            { status: 200 }
          );
        }
        return new Response(JSON.stringify({}), { status: 200 });
      })
    );
  });

  it("switches to MCP Interoperability tab, creates token, shows snippet, revokes, and adds server", async () => {
    render(
      <MemoryRouter>
        <AICredentialsPage />
      </MemoryRouter>
    );

    const mcpTab = await screen.findByRole("button", { name: /MCP Interoperability/i });
    fireEvent.click(mcpTab);

    // Issue token
    const nameInput = await screen.findByPlaceholderText(/Cursor Desktop/i);
    fireEvent.change(nameInput, { target: { value: "Cursor" } });
    fireEvent.click(screen.getByRole("button", { name: /Generate token/i }));

    await waitFor(() => {
      expect(screen.getAllByText(/mcp_live_secret_token_once/).length).toBeGreaterThanOrEqual(2);
    });
    expect(screen.getByText(/mcpServers/)).toBeTruthy();

    // Revoke token
    fireEvent.click(screen.getByRole("button", { name: /Revoke/i }));
    await waitFor(() => {
      expect(screen.getByText(/Revoked/i)).toBeTruthy();
    });

    // Register external MCP server
    fireEvent.change(screen.getByPlaceholderText(/Zendesk MCP/i), { target: { value: "Zendesk MCP" } });
    fireEvent.change(screen.getByPlaceholderText(/https:\/\/mcp\.example\.com/i), {
      target: { value: "https://mcp.example.com/mcp" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add server/i }));

    await waitFor(() => {
      expect(screen.getByText("Zendesk MCP")).toBeTruthy();
    });
  });
});
