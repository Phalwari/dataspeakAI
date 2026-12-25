// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi, beforeEach } from "vitest";
import { cleanup, render, screen, fireEvent, waitFor } from "@testing-library/react";

afterEach(() => {
  cleanup();
});
import { LiveSourcesPanel } from "../components/LiveSourcesPanel";
import { DocumentAclBadge } from "../components/DocumentAclBadge";

describe("SI-5 LiveSourcesPanel & DocumentAclBadge", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("token", "test-token");
  });

  it("renders connected live sources and triggers Sync Now", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string, opts?: RequestInit) => {
      if (url.endsWith("/api/knowledge-sync/sources") && (!opts || !opts.method || opts.method === "GET")) {
        return Promise.resolve({
          ok: true,
          json: () =>
            Promise.resolve([
              {
                id: 7,
                tenant_id: 1,
                provider: "google_drive",
                display_name: "HR Drive",
                has_credentials: true,
                sync_status: "idle",
                last_synced_at: "2026-12-24T10:00:00Z",
                documents_synced_count: 12,
                enabled: true,
              },
            ]),
        });
      }
      if (url.endsWith("/api/knowledge-sync/sources/7/sync") && opts?.method === "POST") {
        return Promise.resolve({
          ok: true,
          json: () =>
            Promise.resolve({
              status: "completed",
              source_id: 7,
              documents_upserted: 2,
              documents_deleted: 1,
            }),
        });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve({}) });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<LiveSourcesPanel />);

    expect(await screen.findByText("HR Drive")).toBeTruthy();
    expect(screen.getByText("Google Drive")).toBeTruthy();
    expect(screen.getByText(/12 synced docs/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /sync now/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/knowledge-sync/sources/7/sync"),
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("renders Fail-Closed badge for synced docs with empty ACLs and opens inspector", () => {
    render(
      <DocumentAclBadge
        doc={{
          id: 42,
          name: "exec-comp.pdf",
          external_source_id: "sp-item-42",
          external_version: "v3",
          acl_principals_json: [],
        }}
      />
    );

    const badgeBtn = screen.getByText("Fail-Closed (0)");
    fireEvent.click(badgeBtn);
    expect(screen.getByText("Source ACL Inspector")).toBeTruthy();
    expect(screen.getByText(/sp-item-42/)).toBeTruthy();
    expect(screen.getByText(/fail-closed: zero principals authorized/i)).toBeTruthy();
  });

  it("renders principal count badge and canonical principals for restricted synced docs", () => {
    render(
      <DocumentAclBadge
        doc={{
          id: 43,
          name: "finance-q4.pdf",
          external_source_id: "gd-43",
          external_version: "2",
          acl_principals_json: ["group:finance", "user:cfo@acme.com"],
        }}
      />
    );

    fireEvent.click(screen.getByText("2 ACLs"));
    expect(screen.getByText("group:finance")).toBeTruthy();
    expect(screen.getByText("user:cfo@acme.com")).toBeTruthy();
  });
});
