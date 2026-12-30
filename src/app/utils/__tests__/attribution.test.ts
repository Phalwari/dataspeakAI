// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  appendAttributionParams,
  captureFirstTouchFromWindow,
  getStoredFirstTouch,
  maybeInjectCloudflareBeacon,
  trackMarketingEvent,
} from "../attribution";
import { getAppHref } from "../../config/domains";

describe("attribution utilities", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    window.history.replaceState({}, "", "/");
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    document.querySelectorAll("script[data-cf-beacon]").forEach((el) => el.remove());
  });

  it("captures first-touch UTM params, external referrer host, and landing path", () => {
    window.history.replaceState(
      {},
      "",
      "/tools/sql-to-erd?utm_source=hackernews&utm_medium=social&utm_campaign=show_hn"
    );
    Object.defineProperty(document, "referrer", {
      value: "https://news.ycombinator.com/item?id=12345",
      configurable: true,
    });

    const captured = captureFirstTouchFromWindow();
    expect(captured).toEqual({
      utm_source: "hackernews",
      utm_medium: "social",
      utm_campaign: "show_hn",
      referrer_host: "news.ycombinator.com",
      landing_path: "/tools/sql-to-erd",
    });
    expect(getStoredFirstTouch()).toEqual(captured);
  });

  it("ignores self-referrers and preserves first touch until TTL expires or fresh utm_source arrives", () => {
    window.history.replaceState({}, "", "/pricing?utm_source=reddit");
    Object.defineProperty(document, "referrer", {
      value: "https://www.dataspeak.live/",
      configurable: true,
    });
    captureFirstTouchFromWindow();
    expect(getStoredFirstTouch()?.referrer_host).toBeUndefined();

    // Navigating to another page without utm_source must preserve first touch.
    window.history.replaceState({}, "", "/security");
    captureFirstTouchFromWindow();
    expect(getStoredFirstTouch()?.utm_source).toBe("reddit");
    expect(getStoredFirstTouch()?.landing_path).toBe("/pricing");

    // Explicit fresh utm_source overrides prior touch.
    window.history.replaceState({}, "", "/blog?utm_source=devto&utm_medium=article");
    captureFirstTouchFromWindow();
    expect(getStoredFirstTouch()?.utm_source).toBe("devto");
    expect(getStoredFirstTouch()?.utm_medium).toBe("article");
    expect(getStoredFirstTouch()?.landing_path).toBe("/blog");

    // Expired TTL returns null.
    const raw = JSON.parse(localStorage.getItem("dataspeak_first_touch_v1") || "{}");
    raw.captured_at = new Date(Date.now() - 31 * 24 * 60 * 60 * 1000).toISOString();
    localStorage.setItem("dataspeak_first_touch_v1", JSON.stringify(raw));
    expect(getStoredFirstTouch()).toBeNull();
  });

  it("leaves getAppHref unchanged when storage is empty and merges params cleanly without clobbering", () => {
    expect(getAppHref("/signup", "https://www.dataspeak.live", "https://app.dataspeak.live")).toBe(
      "https://app.dataspeak.live/signup"
    );

    window.history.replaceState(
      {},
      "",
      "/tools/sql-to-erd?utm_source=hackernews&utm_campaign=launch"
    );
    captureFirstTouchFromWindow();

    const merged = getAppHref(
      "/signup?plan=pro&utm_source=override",
      "https://www.dataspeak.live",
      "https://app.dataspeak.live"
    );
    const parsed = new URL(merged);
    expect(parsed.origin + parsed.pathname).toBe("https://app.dataspeak.live/signup");
    expect(parsed.searchParams.get("plan")).toBe("pro");
    expect(parsed.searchParams.get("utm_source")).toBe("override");
    expect(parsed.searchParams.get("utm_campaign")).toBe("launch");
    expect(parsed.searchParams.get("ds_lp")).toBe("/tools/sql-to-erd");

    // Non-auth paths must not be modified.
    expect(getAppHref("/dashboard", "https://www.dataspeak.live", "https://app.dataspeak.live")).toBe(
      "https://app.dataspeak.live/dashboard"
    );
    expect(appendAttributionParams("https://example.com/foo")).toContain("utm_source=hackernews");
  });

  it("sends keepalive telemetry fetch and swallows network failures silently", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("offline"));
    window.history.replaceState({}, "", "/pricing?utm_source=producthunt");
    captureFirstTouchFromWindow();

    trackMarketingEvent("tool_run", { tool: "sql_safety_checker" });
    await Promise.resolve();

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [url, init] = fetchSpy.mock.calls[0];
    expect(String(url)).toContain("/api/public/telemetry/event");
    expect(init?.method).toBe("POST");
    expect(init?.keepalive).toBe(true);
    const body = JSON.parse(String(init?.body));
    expect(body.event_type).toBe("tool_run");
    expect(body.utm_source).toBe("producthunt");
    expect(body.metadata).toEqual({ tool: "sql_safety_checker" });
  });

  it("does not inject Cloudflare beacon when VITE_CF_BEACON_TOKEN is unset", () => {
    vi.stubEnv("VITE_CF_BEACON_TOKEN", "");
    maybeInjectCloudflareBeacon();
    expect(document.querySelector("script[data-cf-beacon]")).toBeNull();
  });

  it("includes live URL attribution on first render before captureFirstTouchFromWindow runs", () => {
    localStorage.clear();
    Object.defineProperty(document, "referrer", { value: "", configurable: true });
    window.history.replaceState({}, "", "/pricing");

    expect(getAppHref("/signup", "https://www.dataspeak.live", "https://app.dataspeak.live")).toBe(
      "https://app.dataspeak.live/signup"
    );

    window.history.replaceState({}, "", "/pricing?utm_source=hackernews&utm_medium=social");
    const firstRenderHref = getAppHref("/signup", "https://www.dataspeak.live", "https://app.dataspeak.live");
    expect(firstRenderHref).toContain("utm_source=hackernews");
    expect(firstRenderHref).toContain("utm_medium=social");
    expect(firstRenderHref).toContain("ds_lp=%2Fpricing");
  });
});
