// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { toast } from "sonner";
import { SettingsPage, canManageWorkspaceRole } from "./SettingsPage";

vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() } }));

const MEMBERS = [
  { id: 1, full_name: "Sara Khan", email: "sara@acme.io", role: "Admin" },
  { id: 2, full_name: "Ali Raza", email: "ali@acme.io", role: "Analyst" },
];

function mockApi(role: string, overrides: Record<string, () => Response> = {}) {
  const calls: Array<{ method: string; url: string; body?: string }> = [];
  const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ method, url, body: typeof init?.body === "string" ? init.body : undefined });
      const key = `${method} ${new URL(url).pathname}`;
      if (overrides[key]) return overrides[key]();
      if (key === "GET /api/auth/me")
        return json({ id: role === "Admin" ? 1 : 2, email: role === "Admin" ? "sara@acme.io" : "ali@acme.io", full_name: role === "Admin" ? "Sara Khan" : "Ali Raza", role, phone: "" });
      if (key === "GET /api/tenant/current") return json({ name: "Acme", website: "https://acme.io", industry: "Retail", address: "" });
      if (key === "GET /api/tenant/members") return json(MEMBERS);
      if (key === "GET /api/databases") return json([{ id: 7, name: "Sales DB" }]);
      return json({});
    }),
  );
  return calls;
}

function renderAt(tab: string) {
  return render(
    <MemoryRouter initialEntries={[`/dashboard/settings?tab=${tab}`]}>
      <SettingsPage />
    </MemoryRouter>,
  );
}

beforeEach(() => localStorage.setItem("token", "t"));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  localStorage.clear();
});

describe("canManageWorkspaceRole", () => {
  it("allows Admin and Owner only, in any case", () => {
    expect(canManageWorkspaceRole("Admin")).toBe(true);
    expect(canManageWorkspaceRole("owner")).toBe(true);
    for (const r of ["Analyst", "Viewer", "Developer", "Business Owner", "", null, undefined]) {
      expect(canManageWorkspaceRole(r)).toBe(false);
    }
  });
});

describe("Settings page", () => {
  it("groups the sections in a side menu and opens My Account by default", async () => {
    mockApi("Admin");
    render(
      <MemoryRouter initialEntries={["/dashboard/settings"]}>
        <SettingsPage />
      </MemoryRouter>,
    );
    const nav = screen.getByRole("tablist", { name: "Settings sections" });
    const tabs = within(nav).getAllByRole("tab").map((t) => t.textContent);
    expect(tabs).toEqual(["My Account", "Password & Security", "Notifications", "Workspace", "Team", "AI & Privacy", "Billing"]);
    expect(within(nav).getByRole("tab", { name: "My Account" })).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByRole("heading", { name: "Sara Khan" })).toBeInTheDocument();
    expect(screen.getByText("Profile details")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Change password" })).toBeInTheDocument();
  });

  it("goes from My Account to the password form", async () => {
    mockApi("Admin");
    renderAt("profile");
    await userEvent.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByLabelText("Current password")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Password & Security" })).toHaveAttribute("aria-selected", "true");
  });

  it("rates a new password and flags a mismatch before sending", async () => {
    const calls = mockApi("Admin");
    renderAt("security");
    await userEvent.type(screen.getByLabelText("New password"), "abc");
    expect(screen.getByText("Weak")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Confirm new password"), "abd");
    expect(screen.getByText("The passwords don't match yet.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Current password"), "old");
    await userEvent.click(screen.getByRole("button", { name: "Update password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("New passwords do not match");
    expect(calls.some((c) => c.url.endsWith("/api/auth/change-password"))).toBe(false);
  });

  it("shows a failed workspace save as an error, not a success", async () => {
    mockApi("Admin", {
      "PUT /api/tenant/current": () => new Response(JSON.stringify({ detail: "Not allowed" }), { status: 403 }),
    });
    renderAt("company");
    const save = await screen.findByRole("button", { name: "Save changes" });
    await userEvent.click(save);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Not allowed");
    expect(alert).toHaveClass("settings-notice-error");
    expect(toast.error).toHaveBeenCalledWith("Not allowed");
  });

  it("lets an analyst read workspace details but not change them", async () => {
    mockApi("Analyst");
    renderAt("company");
    await waitFor(() => expect(screen.getByText("Only workspace admins can change these.")).toBeInTheDocument());
    expect(screen.getByLabelText("Website")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save changes" })).not.toBeInTheDocument();
  });

  it("hides invite and remove from non-admins", async () => {
    mockApi("Analyst");
    renderAt("team");
    expect(await screen.findByText("Sara Khan")).toBeInTheDocument();
    expect(screen.getByText("Ask a workspace admin to invite new members.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Email address")).not.toBeInTheDocument();
  });

  it("lets an admin invite with chosen databases, and reports a refused invite", async () => {
    const calls = mockApi("Admin", {
      "POST /api/tenant/invite": () => new Response(JSON.stringify({ detail: "This person is already a member." }), { status: 409 }),
    });
    renderAt("team");
    expect(await screen.findByText("(you)")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Remove" })).toHaveLength(1); // not on yourself
    await userEvent.type(screen.getByLabelText("Email address"), "ali@acme.io");
    await userEvent.click(await screen.findByLabelText("Sales DB"));
    await userEvent.click(screen.getByRole("button", { name: "Create invite link" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("This person is already a member."));
    const invite = calls.find((c) => c.url.endsWith("/api/tenant/invite"));
    expect(JSON.parse(invite!.body!)).toEqual({ email: "ali@acme.io", role: "Viewer", database_ids: [7] });
  });

  it("keeps notification switches and saves them in this browser", async () => {
    mockApi("Admin");
    renderAt("notifications");
    const weekly = screen.getByRole("switch", { name: "Weekly Reports" });
    expect(weekly).toHaveAttribute("aria-checked", "false");
    await userEvent.click(weekly);
    await userEvent.click(screen.getByRole("button", { name: "Save preferences" }));
    expect(JSON.parse(localStorage.getItem("dataspeak_notification_prefs") || "{}").weeklyReports).toBe(true);
  });
});
