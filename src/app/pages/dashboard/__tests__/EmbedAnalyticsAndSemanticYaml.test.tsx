// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { cleanup, render, screen, waitFor, fireEvent } from "@testing-library/react";
import { EmbedAnalyticsPanel } from "../embed-sdk/EmbedAnalyticsPanel";
import { SemanticYamlBar } from "../glossary/SemanticYamlBar";

describe("SI-6 Dashboard UI Controls", () => {
  afterEach(() => {
    cleanup();
  });

  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.setItem("token", "test-token");
  });

  it("renders embed analytics keys table and opens create modal", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => [
          {
            id: 7,
            name: "Acme Portal Key",
            key_prefix: "ek_live_abcd1234",
            allowed_origins: ["https://app.acme.com"],
            database_id: 1,
            required_rls_claims: ["customer_org_id"],
            enabled: true,
            rate_limit_per_min: 60,
            last_used_at: null,
            created_at: "2026-12-25T10:00:00Z",
          },
        ],
      }),
    );

    render(<EmbedAnalyticsPanel databases={[{ id: 1, name: "Analytics DW" }]} />);
    await waitFor(() => {
      expect(screen.getByText("Acme Portal Key")).toBeInTheDocument();
    });
    expect(screen.getByText("https://app.acme.com")).toBeInTheDocument();
    expect(screen.getByText("customer_org_id")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /New Embed Key/i }));
    expect(screen.getByText("Create Embed Analytics Key")).toBeInTheDocument();
  });

  it("imports Open Semantic YAML and renders created/updated counts", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        format: "osi_v1",
        term_count: 2,
        join_count: 1,
        created_terms: 1,
        updated_terms: 1,
        created_joins: 1,
        updated_joins: 0,
        sha256_digest: "abc123",
      }),
    });
    vi.stubGlobal("fetch", fetchMock);
    const onImported = vi.fn();

    render(<SemanticYamlBar onImported={onImported} />);
    fireEvent.click(screen.getByRole("button", { name: /Import YAML/i }));
    fireEvent.change(screen.getByLabelText(/YAML Content/i), {
      target: { value: 'version: "osi_v1"\nsemantic_models: []\nmetrics: []' },
    });
    fireEvent.click(screen.getByRole("button", { name: /Import Semantic YAML/i }));

    await waitFor(() => {
      expect(screen.getByText("Import Complete")).toBeInTheDocument();
    });
    expect(onImported).toHaveBeenCalledTimes(1);
  });
});
