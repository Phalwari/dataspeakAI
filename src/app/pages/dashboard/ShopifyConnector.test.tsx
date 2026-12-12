// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import {
  isValidShopDomain,
  buildShopifyConnectPayload,
  formatSyncStatus,
  ShopifyConnectorCard,
} from "./shopifyConnector";

describe("shopifyConnector helpers & card", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("token", "test-jwt");
  });

  it("validates Shopify domains strictly", () => {
    expect(isValidShopDomain("northstar.myshopify.com")).toBe(true);
    expect(isValidShopDomain(" https://NorthStar.myshopify.com/ ")).toBe(true);
    expect(isValidShopDomain("evil.com")).toBe(false);
    expect(isValidShopDomain("northstar.myshopify.com/admin")).toBe(false);
  });

  it("builds trimmed connect payload", () => {
    expect(
      buildShopifyConnectPayload({
        shopDomain: " https://northstar.myshopify.com/ ",
        accessToken: " shpat_1234 ",
        webhookSecret: " whsec_1 ",
      })
    ).toEqual({
      shop_domain: "northstar.myshopify.com",
      access_token: "shpat_1234",
      webhook_secret: "whsec_1",
    });
  });

  it("formats sync status cleanly", () => {
    expect(
      formatSyncStatus({
        id: 1,
        tenant_id: 1,
        provider: "shopify",
        external_account_id: "northstar.myshopify.com",
        status: "active",
        database_connection_id: 9,
        token_suffix: "1234",
        last_sync_at: "2026-12-09T10:00:00Z",
        created_at: "2026-12-09T09:00:00Z",
        last_run: {
          id: 3,
          installation_id: 1,
          sync_type: "initial",
          status: "succeeded",
          records_synced: 37,
          started_at: "2026-12-09T09:59:00Z",
        },
      })
    ).toContain("37 records");
  });

  it("hides Connect Shopify controls when canManageSources is false", () => {
    const { container } = render(
      <ShopifyConnectorCard canManageSources={false} onSynced={() => {}} />
    );
    expect(container.firstChild).toBeNull();
  });

  it("submits custom token connect and triggers sync", async () => {
    const fetchMock = vi
      .fn()
      // initial GET /api/connectors
      .mockResolvedValueOnce({ ok: true, json: async () => [] })
      // POST /api/connectors/shopify/connect
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          id: 11,
          tenant_id: 1,
          provider: "shopify",
          external_account_id: "northstar.myshopify.com",
          status: "active",
          database_connection_id: 5,
          token_suffix: "9999",
          created_at: "2026-12-09T10:00:00Z",
          last_run: null,
        }),
      })
      // GET /api/connectors refresh
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [
          {
            id: 11,
            tenant_id: 1,
            provider: "shopify",
            external_account_id: "northstar.myshopify.com",
            status: "active",
            database_connection_id: 5,
            token_suffix: "9999",
            created_at: "2026-12-09T10:00:00Z",
            last_run: null,
          },
        ],
      });
    vi.stubGlobal("fetch", fetchMock);

    const onSynced = vi.fn();
    render(<ShopifyConnectorCard canManageSources={true} onSynced={onSynced} />);

    fireEvent.click(screen.getByRole("button", { name: /Connect Shopify/i }));
    fireEvent.change(screen.getByLabelText(/Shop Domain/i), {
      target: { value: "northstar.myshopify.com" },
    });
    fireEvent.change(screen.getByLabelText(/Admin Access Token/i), {
      target: { value: "shpat_test_9999" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save & Connect/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/connectors/shopify/connect"),
        expect.objectContaining({ method: "POST" })
      );
      expect(onSynced).toHaveBeenCalled();
    });
  });

  it("reports its installations and reloads them when refreshKey changes", async () => {
    const active = {
      id: 11,
      tenant_id: 1,
      provider: "shopify",
      external_account_id: "northstar.myshopify.com",
      status: "active",
      database_connection_id: 5,
      created_at: "2026-12-09T10:00:00Z",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => [active] })
      // after a database delete disconnected the store
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [{ ...active, status: "disconnected", database_connection_id: null }],
      });
    vi.stubGlobal("fetch", fetchMock);
    const onInstallationsChange = vi.fn();

    const { rerender } = render(
      <ShopifyConnectorCard canManageSources={true} onSynced={() => {}} refreshKey={0} onInstallationsChange={onInstallationsChange} />
    );
    await waitFor(() => expect(onInstallationsChange).toHaveBeenCalledWith([active]));

    rerender(
      <ShopifyConnectorCard canManageSources={true} onSynced={() => {}} refreshKey={1} onInstallationsChange={onInstallationsChange} />
    );
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    await waitFor(() =>
      expect(onInstallationsChange).toHaveBeenLastCalledWith([
        expect.objectContaining({ status: "disconnected", database_connection_id: null }),
      ])
    );
  });
});
