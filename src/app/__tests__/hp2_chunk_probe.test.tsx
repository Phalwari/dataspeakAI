// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { RouteErrorBoundary } from "../pages/NotFoundPage";

describe("HP2-I01 baseline chunk-load failure probe", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders RouteErrorBoundary without retrying when a lazy route chunk fails to load", async () => {
    const lazySpy = vi.fn().mockRejectedValue(
      new TypeError(
        "Failed to fetch dynamically imported module: https://app.dataspeak.live/assets/BusinessInsightsPage-deadbeef.js"
      )
    );

    const router = createMemoryRouter(
      [
        {
          path: "/dashboard/insights",
          lazy: lazySpy,
          ErrorBoundary: RouteErrorBoundary,
        },
      ],
      { initialEntries: ["/dashboard/insights"] }
    );

    render(<RouterProvider router={router} />);

    await waitFor(() => {
      expect(screen.getByTestId("route-status-panel")).toBeInTheDocument();
    });

    expect(screen.getByText("Something went wrong")).toBeInTheDocument();
    expect(
      screen.getByText(/This page failed to load\. Try reloading/i)
    ).toBeInTheDocument();
    // Baseline defect: bare lazy import is invoked once with zero retry/backoff.
    expect(lazySpy).toHaveBeenCalledTimes(1);
  });
});
