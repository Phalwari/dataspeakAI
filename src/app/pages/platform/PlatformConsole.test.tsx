// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { ThemeProvider } from "next-themes";
import { PlatformLayout } from "../../components/PlatformLayout";

vi.mock("sonner", () => ({
  toast: {
    error: vi.fn(),
    success: vi.fn(),
    info: vi.fn(),
  },
}));

function renderPlatformShell(initialPath = "/platform") {
  return render(
    <ThemeProvider attribute="class" defaultTheme="light" enableSystem={false}>
      <MemoryRouter initialEntries={[initialPath]}>
        <Routes>
          <Route path="/platform" element={<PlatformLayout />}>
            <Route index element={<div data-testid="platform-outlet">Overview Outlet</div>} />
            <Route path="tenants" element={<div>Tenants Outlet</div>} />
          </Route>
          <Route path="/login" element={<div>Login Page</div>} />
          <Route path="/dashboard" element={<div>Customer Dashboard</div>} />
        </Routes>
      </MemoryRouter>
    </ThemeProvider>
  );
}

describe("PlatformLayout shell & permission boundary", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("token", "test-platform-token");
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: vi.fn().mockImplementation((query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders top navbar, 6 nav links, Support badge, theme toggle, and Sign out for support operator", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          id: 10,
          email: "support@dataspeak.ai",
          full_name: "Sam Support",
          role: "Member",
          is_platform_admin: false,
          platform_role: "support",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    renderPlatformShell();

    await waitFor(() => {
      expect(screen.getByTestId("platform-outlet")).toBeInTheDocument();
    });

    expect(screen.getByText("DataSpeak")).toBeInTheDocument();
    expect(screen.getByText("Platform")).toBeInTheDocument();

    for (const label of ["Overview", "Tenants", "Telemetry", "Team", "Audit", "Account"]) {
      expect(screen.getByRole("link", { name: new RegExp(label, "i") })).toBeInTheDocument();
    }

    expect(screen.getByText("Sam Support")).toBeInTheDocument();
    expect(screen.getByText("Support")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /toggle theme/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /sign out/i })).toBeInTheDocument();
  });

  it("renders Superadmin badge for superadmin operator", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          id: 1,
          email: "admin@dataspeak.ai",
          full_name: "Root Operator",
          role: "Admin",
          is_platform_admin: true,
          platform_role: "superadmin",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    renderPlatformShell();

    await waitFor(() => {
      expect(screen.getByTestId("platform-outlet")).toBeInTheDocument();
    });

    expect(screen.getByText("Root Operator")).toBeInTheDocument();
    expect(screen.getByText("Superadmin")).toBeInTheDocument();
  });

  it("renders HTTP 403 Forbidden Platform Permission Boundary for customer Admin", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          id: 42,
          email: "owner@acme.com",
          full_name: "Acme Admin",
          role: "Admin",
          is_platform_admin: false,
          platform_role: null,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    renderPlatformShell();

    await waitFor(() => {
      expect(screen.getByText(/HTTP 403 Forbidden/i)).toBeInTheDocument();
    });

    expect(screen.getByText(/Platform Permission Boundary/i)).toBeInTheDocument();
    expect(screen.queryByTestId("platform-outlet")).not.toBeInTheDocument();
  });
});
