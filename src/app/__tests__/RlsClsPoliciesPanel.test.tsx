// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { RlsClsPoliciesPanel } from "../pages/dashboard/RlsClsPoliciesPanel";

describe("RlsClsPoliciesPanel (SI-2.2-B-T02)", () => {
  beforeEach(() => {
    localStorage.setItem("token", "tok");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => ({
        ok: true,
        status: 200,
        json: async () =>
          url.includes("pii-redaction-rules") ? { healthcare_phi: true, fintech: false } : [],
      })),
    );
  });

  it("renders RLS/CLS sections, regulated pack toggles, and dry-run preview", async () => {
    render(
      <MemoryRouter>
        <RlsClsPoliciesPanel />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Row-Level Security Policies/i)).toBeTruthy();
    });
    expect(screen.getByText(/Column-Level Security Policies/i)).toBeTruthy();
    expect(screen.getByText(/Healthcare PHI Pack/i)).toBeTruthy();
    expect(screen.getByText(/Fintech Pack/i)).toBeTruthy();
    expect(screen.getByText(/Dry-Run SQL Policy Preview/i)).toBeTruthy();
  });
});
