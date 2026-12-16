// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { KnowledgeBasePage } from "./KnowledgeBasePage";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
}));

describe("KnowledgeBasePage responsive layout", () => {
  beforeEach(() => {
    localStorage.setItem("token", "test-token");
    localStorage.setItem(
      "user",
      JSON.stringify({ id: 1, email: "admin@cloudpulse.io", role: "Admin" })
    );
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.includes("/api/documents")) {
          return new Response(
            JSON.stringify([
              {
                id: 101,
                name: "2026_CloudPulse_Enterprise_Security_Handbook.pdf",
                file_type: "PDF",
                size: 204800,
                status: "Completed",
                embeddings_count: 42,
                created_at: "2026-12-10T10:00:00Z",
              },
              {
                id: 102,
                name: "Q4_Internal_Pricing_Matrix.pdf",
                file_type: "PDF",
                size: 102400,
                status: "Completed",
                embeddings_count: 18,
                created_at: "2026-12-11T10:00:00Z",
              },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (url.includes("/api/keys/widget/1/documents")) {
          return new Response(JSON.stringify({ published_document_ids: [101] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/api/keys/widget")) {
          return new Response(JSON.stringify([{ id: 1, enabled: true }]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(JSON.stringify({}), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      })
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    localStorage.clear();
  });

  it("wraps the Documents toolbar controls and stacks visibility badges below filenames", async () => {
    render(
      <MemoryRouter>
        <KnowledgeBasePage />
      </MemoryRouter>
    );

    const fileNameSpan = await screen.findByText(
      "2026_CloudPulse_Enterprise_Security_Handbook.pdf"
    );

    // Toolbar wrapping prevents + Upload Documents from clipping on narrower screens
    const searchInput = screen.getByPlaceholderText("Search documents...");
    const controlsContainer = searchInput.closest("div.flex");
    expect(controlsContainer).not.toBeNull();
    expect(controlsContainer?.className).toContain("flex-wrap");

    const headerRow = controlsContainer?.parentElement;
    expect(headerRow?.className).toContain("flex-wrap");

    // Visibility badge should be stacked below the filename row, not inline next to it
    await waitFor(() => {
      expect(screen.getByText("Widget Published")).toBeInTheDocument();
    });
    const filenameRow = fileNameSpan.parentElement;
    expect(filenameRow).not.toBeNull();
    expect(filenameRow?.textContent).not.toContain("Widget Published");

    const nameCell = fileNameSpan.closest("td");
    expect(nameCell?.className).toContain("min-w-[180px]");
    const innerWrapper = filenameRow?.parentElement;
    expect(innerWrapper?.className).toContain("max-w-[320px]");
  });
});
