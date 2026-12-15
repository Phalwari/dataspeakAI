// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { RouteErrorBoundary } from "../pages/NotFoundPage";
import {
  CHUNK_RELOAD_STORAGE_KEY,
  installVitePreloadErrorHandler,
  lazyWithRetry,
} from "../utils/lazyWithRetry";
import { onRequest as assetsOnRequest } from "../../../functions/assets/[[path]]";
import routesSource from "../routes.ts?raw";

describe("HP2-1 chunk-load resilience & edge asset 404", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it("retries transient chunk failures and renders the route transparently on attempt 3", async () => {
    const chunkErr = new TypeError(
      "Failed to fetch dynamically imported module: https://app.dataspeak.live/assets/BusinessInsightsPage-deadbeef.js"
    );
    const Page = () => <div data-testid="insights-loaded">Insights Ready</div>;
    const importer = vi
      .fn()
      .mockRejectedValueOnce(chunkErr)
      .mockRejectedValueOnce(chunkErr)
      .mockResolvedValueOnce({ Component: Page });

    const reloadFn = vi.fn();
    const router = createMemoryRouter(
      [
        {
          path: "/dashboard/insights",
          lazy: lazyWithRetry(importer, {
            retries: 3,
            baseDelayMs: 0,
            reloadFn,
          }),
          ErrorBoundary: RouteErrorBoundary,
        },
      ],
      { initialEntries: ["/dashboard/insights"] }
    );

    render(<RouterProvider router={router} />);

    await waitFor(() => {
      expect(screen.getByTestId("insights-loaded")).toBeInTheDocument();
    });

    expect(importer).toHaveBeenCalledTimes(3);
    expect(reloadFn).not.toHaveBeenCalled();
    expect(screen.queryByTestId("route-status-panel")).not.toBeInTheDocument();
  });

  it("does not retry non-chunk errors", async () => {
    const importer = vi.fn().mockRejectedValue(new Error("Unexpected syntax error"));
    const wrapped = lazyWithRetry(importer, { retries: 3, baseDelayMs: 0 });

    await expect(wrapped()).rejects.toThrow("Unexpected syntax error");
    expect(importer).toHaveBeenCalledTimes(1);
  });

  it("triggers at most one automatic reload per session on persistent chunk 404 before rendering RouteErrorBoundary", async () => {
    const chunkErr = new TypeError(
      "Failed to fetch dynamically imported module: https://app.dataspeak.live/assets/BusinessInsightsPage-gone.js"
    );
    const importer = vi.fn().mockRejectedValue(chunkErr);
    const reloadFn = vi.fn();

    const firstRouter = createMemoryRouter(
      [
        {
          path: "/dashboard/insights",
          lazy: lazyWithRetry(importer, {
            retries: 2,
            baseDelayMs: 0,
            reloadFn,
          }),
          ErrorBoundary: RouteErrorBoundary,
        },
      ],
      { initialEntries: ["/dashboard/insights"] }
    );

    render(<RouterProvider router={firstRouter} />);

    await waitFor(() => {
      expect(screen.getByTestId("route-status-panel")).toBeInTheDocument();
    });
    expect(importer).toHaveBeenCalledTimes(3);
    expect(reloadFn).toHaveBeenCalledTimes(1);
    expect(window.sessionStorage.getItem(CHUNK_RELOAD_STORAGE_KEY)).toBe("1");

    cleanup();

    const secondImporter = vi.fn().mockRejectedValue(chunkErr);
    const secondRouter = createMemoryRouter(
      [
        {
          path: "/dashboard/insights",
          lazy: lazyWithRetry(secondImporter, {
            retries: 2,
            baseDelayMs: 0,
            reloadFn,
          }),
          ErrorBoundary: RouteErrorBoundary,
        },
      ],
      { initialEntries: ["/dashboard/insights"] }
    );

    render(<RouterProvider router={secondRouter} />);

    await waitFor(() => {
      expect(screen.getByTestId("route-status-panel")).toBeInTheDocument();
    });
    expect(reloadFn).toHaveBeenCalledTimes(1);
  });

  it("handles vite:preloadError once per session and prevents default on reload", () => {
    const reloadFn = vi.fn();
    const unsubscribe = installVitePreloadErrorHandler(window, window.sessionStorage, reloadFn);

    const firstEvent = new Event("vite:preloadError", { cancelable: true });
    window.dispatchEvent(firstEvent);
    expect(reloadFn).toHaveBeenCalledTimes(1);
    expect(firstEvent.defaultPrevented).toBe(true);

    const secondEvent = new Event("vite:preloadError", { cancelable: true });
    window.dispatchEvent(secondEvent);
    expect(reloadFn).toHaveBeenCalledTimes(1);
    expect(secondEvent.defaultPrevented).toBe(false);

    unsubscribe();
  });

  it("renders Reload latest version button in RouteErrorBoundary and clears reload guard on click", async () => {
    window.sessionStorage.setItem(CHUNK_RELOAD_STORAGE_KEY, "1");
    const reloadMock = vi.fn();
    const originalLocation = window.location;
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...originalLocation, reload: reloadMock },
    });

    try {
      const chunkErr = new TypeError("Failed to fetch dynamically imported module");
      const importer = vi.fn().mockRejectedValue(chunkErr);

      const router = createMemoryRouter(
        [
          {
            path: "/dashboard/insights",
            lazy: lazyWithRetry(importer, { retries: 0, baseDelayMs: 0 }),
            ErrorBoundary: RouteErrorBoundary,
          },
        ],
        { initialEntries: ["/dashboard/insights"] }
      );

      render(<RouterProvider router={router} />);

      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Reload latest version/i })).toBeInTheDocument();
      });
      expect(screen.getByText("New version available")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: /Back to dashboard/i })).toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: /Reload latest version/i }));
      expect(window.sessionStorage.getItem(CHUNK_RELOAD_STORAGE_KEY)).toBeNull();
      expect(reloadMock).toHaveBeenCalledTimes(1);
    } finally {
      Object.defineProperty(window, "location", {
        configurable: true,
        value: originalLocation,
      });
    }
  });

  it("Cloudflare Pages /assets/* function returns 404 on missing or HTML fallback responses and passes JS through", async () => {
    const missingRes = await assetsOnRequest({
      request: new Request("https://app.dataspeak.live/assets/missing.js"),
      env: {
        ASSETS: {
          fetch: async () => new Response("Not Found", { status: 404 }),
        },
      },
    });
    expect(missingRes.status).toBe(404);

    const htmlFallbackRes = await assetsOnRequest({
      request: new Request("https://app.dataspeak.live/assets/stale-hash.js"),
      env: {
        ASSETS: {
          fetch: async () =>
            new Response("<!doctype html>", {
              status: 200,
              headers: { "content-type": "text/html; charset=utf-8" },
            }),
        },
      },
    });
    expect(htmlFallbackRes.status).toBe(404);

    const validJsRes = await assetsOnRequest({
      request: new Request("https://app.dataspeak.live/assets/index-abc123.js"),
      env: {
        ASSETS: {
          fetch: async () =>
            new Response("console.log('ok');", {
              status: 200,
              headers: { "content-type": "application/javascript" },
            }),
        },
      },
    });
    expect(validJsRes.status).toBe(200);
    expect(await validJsRes.text()).toBe("console.log('ok');");
  });

  it("wraps all lazy routes in src/app/routes.ts with lazyWithRetry (zero bare async lazy())", () => {
    expect(routesSource).not.toMatch(/async\s+lazy\s*\(/);
    expect(routesSource).toMatch(/lazyWithRetry/);
  });
});
