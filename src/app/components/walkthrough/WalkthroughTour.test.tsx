// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { WalkthroughTour } from "./WalkthroughTour";
import { OnboardingChecklist } from "./OnboardingChecklist";
import { WALKTHROUGH_STORAGE_KEY } from "./walkthroughSteps";

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("WalkthroughTour", () => {
  beforeEach(() => {
    localStorage.setItem("token", "test-jwt");
  });

  it("steps through all 5 stages and persists completion to backend + localStorage", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : {};
      return new Response(
        JSON.stringify({
          id: 1,
          email: "admin@acme.io",
          role: "Admin",
          is_active: true,
          is_verified: true,
          walkthrough_completed_at: body.completed ? "2026-12-17T10:00:00Z" : null,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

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
      </MemoryRouter>,
    );

    expect(screen.getByText(/Step 1 of 5/i)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Plan & Quotas" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText(/Step 2 of 5/i)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Connect DB or Upload CSV / PDF" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText(/Step 3 of 5/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText(/Step 4 of 5/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText(/Step 5 of 5/i)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Deploy Widget & Voice" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Finish Tour" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/users/me/walkthrough"),
        expect.objectContaining({ method: "PATCH" }),
      );
      expect(onCompletedAtChange).toHaveBeenCalledWith("2026-12-17T10:00:00Z");
      expect(onOpenChange).toHaveBeenCalledWith(false);
    });
    expect(localStorage.getItem(WALKTHROUGH_STORAGE_KEY)).toBe("2026-12-17T10:00:00Z");
  });

  it("falls back to localStorage when backend PATCH fails and supports Replay", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("error", { status: 500 })));

    const onOpenChange = vi.fn();
    const onCompletedAtChange = vi.fn();

    const { rerender } = render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <WalkthroughTour
          open={true}
          onOpenChange={onOpenChange}
          completedAt={null}
          onCompletedAtChange={onCompletedAtChange}
        />
      </MemoryRouter>,
    );

    await user.click(screen.getByRole("button", { name: "Skip" }));
    await waitFor(() => {
      expect(onCompletedAtChange).toHaveBeenCalledWith(expect.any(String));
      expect(onOpenChange).toHaveBeenCalledWith(false);
    });
    expect(localStorage.getItem(WALKTHROUGH_STORAGE_KEY)).toBeTruthy();

    rerender(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <WalkthroughTour
          open={true}
          onOpenChange={onOpenChange}
          completedAt="2026-12-17T10:00:00Z"
          onCompletedAtChange={onCompletedAtChange}
        />
      </MemoryRouter>,
    );

    await user.click(screen.getByRole("button", { name: "Replay" }));
    await waitFor(() => {
      expect(onCompletedAtChange).toHaveBeenCalledWith(null);
    });
    expect(localStorage.getItem(WALKTHROUGH_STORAGE_KEY)).toBeNull();
  });
});

describe("OnboardingChecklist", () => {
  it("tracks real workspace completion counts and triggers Start System Walkthrough", async () => {
    const user = userEvent.setup();
    const onStart = vi.fn();

    render(
      <MemoryRouter>
        <OnboardingChecklist
          subscriptionPlan="pro"
          connectedDatabases={2}
          datasetCount={1}
          uploadedDocuments={0}
          totalQueries={5}
          widgetKeyCount={0}
          walkthroughCompletedAt={null}
          onStartWalkthrough={onStart}
        />
      </MemoryRouter>,
    );

    expect(screen.getByText("3 / 4 completed")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Start System Walkthrough" }));
    expect(onStart).toHaveBeenCalledTimes(1);
  });
});
