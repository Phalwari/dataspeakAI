// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { EnterpriseIdentityPage } from "./EnterpriseIdentityPage";

vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() } }));

const CODES = Array.from({ length: 10 }, (_, i) => `dsr_code_${i}_abcdefghijkl`);

function mockApi(generateBody: unknown, statusBody: unknown) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push(`${init?.method ?? "GET"} ${url}`);
      const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200, headers: { "Content-Type": "application/json" } });
      if (url.endsWith("/oidc/recovery/generate")) return json(generateBody);
      if (url.endsWith("/oidc/recovery/status")) return json(statusBody);
      return json([]);
    }),
  );
  return calls;
}

beforeEach(() => localStorage.setItem("token", "t"));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  localStorage.clear();
});

describe("break-glass recovery codes", () => {
  it("tells a covered admin how many codes they hold and until when", () => {
    render(
      <EnterpriseIdentityPage
        skipInitialFetch
        initialRecoveryStatus={{ unused_codes: 7, expires_at: "2027-12-01T00:00:00Z", organization_covered: true }}
      />,
    );
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("You hold 7 unused break-glass codes, valid until");
    expect(status).toHaveTextContent("an admin can still sign in with one");
    expect(screen.getByRole("button", { name: /New Break-Glass Recovery Codes/ })).toBeInTheDocument();
  });

  it("warns that Enforce SSO cannot be turned on while no admin holds codes", () => {
    render(<EnterpriseIdentityPage skipInitialFetch initialRecoveryStatus={{ unused_codes: 0, organization_covered: false }} />);
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("You hold no break-glass codes.");
    expect(status).toHaveTextContent("Enforce SSO cannot be turned on until one generates them");
    expect(status.className).toContain("amber");
    expect(screen.getByRole("button", { name: /^Break-Glass Recovery Codes$/ })).toBeInTheDocument();
  });

  it("shows the whole set once, with copy-all and download, then refreshes the status", async () => {
    const calls = mockApi(
      { recovery_code: CODES[0], recovery_codes: CODES, count: 10, expires_at: "2027-12-11T00:00:00Z" },
      { unused_codes: 10, expires_at: "2027-12-11T00:00:00Z", organization_covered: true },
    );
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const createObjectURL = vi.fn((_blob: Blob) => "blob:codes");
    URL.createObjectURL = createObjectURL as any;
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    render(<EnterpriseIdentityPage skipInitialFetch />);
    await userEvent.click(screen.getByRole("button", { name: /Break-Glass Recovery Codes/ }));

    const dialog = await screen.findByRole("dialog");
    const items = within(dialog).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual(CODES);
    expect(dialog).toHaveTextContent("Each code works once");
    expect(dialog).toHaveTextContent("Valid until");

    await userEvent.click(within(dialog).getByRole("button", { name: /Copy all/ }));
    expect(writeText).toHaveBeenCalledWith(CODES.join("\n"));

    await userEvent.click(within(dialog).getByRole("button", { name: /Download \.txt/ }));
    const blob = createObjectURL.mock.calls[0][0];
    const text = await blob.text();
    CODES.forEach((c) => expect(text).toContain(c));
    expect(text).toContain("Each code works once");
    expect(click).toHaveBeenCalled();

    await waitFor(() => expect(calls.some((c) => c.startsWith("GET ") && c.endsWith("/oidc/recovery/status"))).toBe(true));
    expect(await screen.findByRole("status")).toHaveTextContent("You hold 10 unused break-glass codes");

    await userEvent.click(within(dialog).getByRole("button", { name: "Done" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByText(CODES[0])).toBeNull(); // codes are not kept on screen
  });

  it("still shows a single code from an older backend", async () => {
    mockApi({ recovery_code: "dsr_only_one", expires_at: "2027-01-01T00:00:00Z" }, { unused_codes: 1, organization_covered: true });
    render(<EnterpriseIdentityPage skipInitialFetch />);
    await userEvent.click(screen.getByRole("button", { name: /Break-Glass Recovery Codes/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["dsr_only_one"]);
  });
});
