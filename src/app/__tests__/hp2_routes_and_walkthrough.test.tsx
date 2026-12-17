// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, MemoryRouter, Route, RouterProvider, Routes } from "react-router";
import { lazyWithRetry } from "../utils/lazyWithRetry";
import { CORE_NAV_HREFS, getVisibleNavigationGroups } from "../components/shell/navigation";
import { WalkthroughTour } from "../components/walkthrough/WalkthroughTour";
import { WALKTHROUGH_STORAGE_KEY } from "../components/walkthrough/walkthroughSteps";
import {
  CANONICAL_PLATFORM_ROLES,
  CANONICAL_TENANT_ROLES,
  ROLE_METADATA,
  formatRoleName,
  getRoleDescription,
  normalizeTenantRole,
} from "../utils/permissions";
import { SettingsPage } from "../pages/dashboard/SettingsPage";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
}));

describe("HP2-5.1-C-T01: Re-Defense Frontend E2E Walkthrough & RBAC Gate", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    localStorage.clear();
    localStorage.setItem("token", "hp2-e2e-jwt");
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    localStorage.clear();
    window.sessionStorage.clear();
  });

  it("recovers transparently via lazyWithRetry after transient chunk failures", async () => {
    const chunkErr = new TypeError("Failed to fetch dynamically imported module");
    const RecoveredPage = () => <div data-testid="e2e-recovered">Recovered Route</div>;
    const importer = vi
      .fn()
      .mockRejectedValueOnce(chunkErr)
      .mockResolvedValueOnce({ Component: RecoveredPage });

    const router = createMemoryRouter(
      [
        {
          path: "/dashboard/insights",
          lazy: lazyWithRetry(importer, { retries: 2, baseDelayMs: 0 }),
        },
      ],
      { initialEntries: ["/dashboard/insights"] }
    );

    render(<RouterProvider router={router} />);
    expect(await screen.findByTestId("e2e-recovered")).toBeInTheDocument();
    expect(importer).toHaveBeenCalledTimes(2);
  });

  it("exposes Focused (8) and All (22) sidebar items cleanly", () => {
    const focused = getVisibleNavigationGroups("focused");
    const focusedCount = focused.reduce((sum, g) => sum + g.items.length, 0);
    expect(CORE_NAV_HREFS).toHaveLength(8);
    expect(focusedCount).toBe(8);

    const all = getVisibleNavigationGroups("all");
    const allCount = all.reduce((sum, g) => sum + g.items.length, 0);
    expect(allCount).toBe(22);
  });

  it("completes the 5-step Guided Walkthrough Tour and persists completion", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            id: 1,
            email: "admin@dataspeak.io",
            role: "Admin",
            walkthrough_completed_at: "2026-12-17T10:30:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
    );

    const onOpenChange = vi.fn();
    const onCompletedAtChange = vi.fn();

    render(
      <MemoryRouter initialEntries={["/dashboard/billing"]}>
        <Routes>
          <Route
            path="*"
            element={
              <WalkthroughTour
                open={true}
                onOpenChange={onOpenChange}
                completedAt={null}
                onCompletedAtChange={onCompletedAtChange}
              />
            }
          />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText(/Step 1 of 5/i)).toBeInTheDocument();
    for (let i = 0; i < 4; i++) {
      await user.click(screen.getByRole("button", { name: "Next" }));
    }
    expect(screen.getByText(/Step 5 of 5/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Finish Tour" }));
    await waitFor(() => {
      expect(onCompletedAtChange).toHaveBeenCalledWith("2026-12-17T10:30:00Z");
      expect(onOpenChange).toHaveBeenCalledWith(false);
    });
    expect(localStorage.getItem(WALKTHROUGH_STORAGE_KEY)).toBe("2026-12-17T10:30:00Z");
  });

  it("enforces canonical 2 platform + 5 tenant RBAC labels and renders Settings role capability summary", async () => {
    expect([...CANONICAL_PLATFORM_ROLES]).toEqual(["support", "superadmin"]);
    expect([...CANONICAL_TENANT_ROLES]).toEqual([
      "Viewer",
      "Analyst",
      "Business Owner",
      "Developer",
      "Admin",
    ]);
    expect(normalizeTenantRole("owner")).toBe("Admin");
    expect(normalizeTenantRole("member")).toBe("Analyst");
    expect(normalizeTenantRole("business_analyst")).toBe("Analyst");
    expect(formatRoleName("superadmin")).toBe("Platform Superadmin");
    expect(formatRoleName("support")).toBe("Platform Support");
    expect(formatRoleName("Admin")).toBe("Tenant Admin");
    expect(formatRoleName("owner")).toBe("Tenant Admin");
    expect(formatRoleName("business_analyst")).toBe("Analyst");
    expect(getRoleDescription("Developer")).toBe(ROLE_METADATA.Developer.summary);

    const json = (b: unknown) =>
      new Response(JSON.stringify(b), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        const path = new URL(url).pathname;
        if (path === "/api/auth/me") {
          return json({ id: 1, email: "admin@dataspeak.io", full_name: "Admin", role: "Admin" });
        }
        if (path === "/api/tenant/current") return json({ name: "DataSpeak" });
        if (path === "/api/tenant/members") {
          return json([{ id: 1, full_name: "Admin", email: "admin@dataspeak.io", role: "Admin" }]);
        }
        if (path === "/api/databases") return json([]);
        return json({});
      })
    );

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/dashboard/settings?tab=team"]}>
        <SettingsPage />
      </MemoryRouter>
    );

    const desc = await screen.findByTestId("invite-role-description");
    expect(desc).toHaveTextContent("Viewer:");
    expect(desc).toHaveTextContent(ROLE_METADATA.Viewer.summary);

    await user.selectOptions(screen.getByLabelText("Role"), "Developer");
    expect(desc).toHaveTextContent("Developer:");
    expect(desc).toHaveTextContent(ROLE_METADATA.Developer.summary);
  });
});
