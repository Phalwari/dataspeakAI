// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import {
  CORE_NAV_HREFS,
  getVisibleNavigationGroups,
  navigationGroups,
} from "./navigation";
import { DashboardLayout } from "../DashboardLayout";

vi.mock("next-themes", () => ({
  useTheme: () => ({ resolvedTheme: "light", setTheme: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});

beforeEach(() => {
  if (typeof globalThis.ResizeObserver === "undefined") {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as unknown as typeof ResizeObserver;
  }
  if (!Element.prototype.scrollIntoView) {
    Element.prototype.scrollIntoView = vi.fn();
  }
  localStorage.setItem("token", "test-jwt");
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (url.includes("/api/auth/me")) {
        return new Response(
          JSON.stringify({
            id: 1,
            email: "admin@acme.io",
            full_name: "Admin User",
            role: "Admin",
            tenant_id: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/tenant/current")) {
        return new Response(JSON.stringify({ name: "Acme Corp" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({}), { status: 200 });
    }),
  );
});

describe("Progressive sidebar navigation", () => {
  it("exposes exactly 8 core items in focused mode and all 22 items in all mode", () => {
    const focused = getVisibleNavigationGroups("focused", "/dashboard");
    const focusedItems = focused.flatMap((g) => g.items);
    expect(focusedItems).toHaveLength(8);
    expect(focusedItems.map((i) => i.href)).toEqual([...CORE_NAV_HREFS]);

    const all = getVisibleNavigationGroups("all", "/dashboard");
    const allItems = all.flatMap((g) => g.items);
    expect(allItems).toHaveLength(22);
    expect(all).toHaveLength(navigationGroups.length);
  });

  it("keeps an active non-core route visible even when focused mode is active", () => {
    const focused = getVisibleNavigationGroups("focused", "/dashboard/evidence");
    const hrefs = focused.flatMap((g) => g.items.map((i) => i.href));
    expect(hrefs).toContain("/dashboard/evidence");
    expect(hrefs).toHaveLength(9);
  });

  it("defaults DashboardLayout sidebar to Focused (8), toggles to All (22), and keeps Cmd+K complete", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <Routes>
          <Route path="/dashboard" element={<DashboardLayout />}>
            <Route index element={<div>Overview body</div>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    const focusedBtn = await screen.findByRole("button", { name: "Focused (8)" });
    const allBtn = screen.getByRole("button", { name: "All (22)" });
    expect(focusedBtn).toHaveAttribute("aria-pressed", "true");
    expect(allBtn).toHaveAttribute("aria-pressed", "false");

    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    expect(nav.querySelectorAll("a")).toHaveLength(8);

    await user.click(allBtn);
    await waitFor(() => {
      expect(allBtn).toHaveAttribute("aria-pressed", "true");
      expect(nav.querySelectorAll("a")).toHaveLength(22);
    });
    expect(localStorage.getItem("dataspeak_nav_mode")).toBe("all");

    // Cmd+K palette lists all 22 items regardless of mode
    await user.click(focusedBtn);
    await waitFor(() => expect(nav.querySelectorAll("a")).toHaveLength(8));
    await user.keyboard("{Control>}k{/Control}");
    expect(await screen.findByPlaceholderText("Jump to any workspace page...")).toBeInTheDocument();
    expect(screen.getByText("Evidence Explorer")).toBeInTheDocument();
  });
});
