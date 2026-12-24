// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { ActionPoliciesPanel } from "../pages/dashboard/ActionPoliciesPanel";
import { CrmTicketingConnectorsCard } from "../pages/dashboard/CrmTicketingConnectorsCard";

describe("ActionPoliciesPanel & CrmTicketingConnectorsCard (SI-3.1-C-T02)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("token", "test-admin-token");
  });

  afterEach(() => {
    cleanup();
  });

  it("loads specs and saves updated policy mode and max_auto_amount", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/actions/specs")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            specs: [
              {
                name: "initiate_shopify_return",
                provider: "shopify",
                description: "Return a Shopify order",
                requires_approval: true,
                max_auto_amount_usd: 50,
              },
            ],
          }),
        } as Response;
      }
      if (url.includes("/api/actions/policies") && (!init || !init.method || init.method === "GET")) {
        return { ok: true, status: 200, json: async () => [] } as Response;
      }
      if (url.includes("/api/actions/policies/initiate_shopify_return") && init?.method === "PUT") {
        return { ok: true, status: 200, json: async () => ({}) } as Response;
      }
      return { ok: true, status: 200, json: async () => ({}) } as Response;
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<ActionPoliciesPanel />);
    expect(await screen.findByText("initiate_shopify_return")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Mode for initiate_shopify_return"), {
      target: { value: "auto_execute" },
    });
    fireEvent.change(screen.getByLabelText("Max auto amount for initiate_shopify_return"), {
      target: { value: "75" },
    });
    fireEvent.click(screen.getByRole("button", { name: /save policy/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/actions/policies/initiate_shopify_return"),
        expect.objectContaining({
          method: "PUT",
          body: expect.stringContaining('"mode":"auto_execute"'),
        })
      );
    });
  });

  it("renders all four CRM/ticketing cards and submits Zendesk connect", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/connectors/zendesk/connect") && init?.method === "POST") {
        return { ok: true, status: 200, json: async () => ({ id: 1, provider: "zendesk" }) } as Response;
      }
      return { ok: true, status: 200, json: async () => [] } as Response;
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<CrmTicketingConnectorsCard canManageSources={true} />);
    expect(screen.getByText("Zendesk")).toBeTruthy();
    expect(screen.getByText("Jira")).toBeTruthy();
    expect(screen.getByText("HubSpot")).toBeTruthy();
    expect(screen.getByText("Salesforce")).toBeTruthy();

    const connectBtns = screen.getAllByRole("button", { name: /^connect$/i });
    fireEvent.click(connectBtns[0]); // Zendesk

    fireEvent.change(screen.getByPlaceholderText("Subdomain"), { target: { value: "northstar" } });
    fireEvent.change(screen.getByPlaceholderText("Access Token / API Key"), { target: { value: "tok-123" } });
    fireEvent.click(screen.getByRole("button", { name: /save zendesk/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/connectors/zendesk/connect"),
        expect.objectContaining({ method: "POST" })
      );
    });
  });
});
