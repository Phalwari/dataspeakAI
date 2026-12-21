import { describe, expect, it } from "vitest";
import {
  getAppHref,
  getAppRootRedirect,
  getMarketingRedirectForAppRoute,
  isAppHost,
  isMarketingHost,
  normalizeBaseUrl,
} from "./domains";

const APP_URL = "https://app.dataspeak.live";
const MARKETING_URL = "https://dataspeak.live";

describe("domains host-aware routing helpers", () => {
  it("normalizes trailing slashes and whitespace", () => {
    expect(normalizeBaseUrl("  https://app.dataspeak.live/// ")).toBe(
      "https://app.dataspeak.live"
    );
    expect(normalizeBaseUrl(undefined)).toBe("");
  });

  it("stays single-origin on localhost or when env vars are unset", () => {
    expect(isAppHost("localhost", "", "")).toBe(false);
    expect(isMarketingHost("localhost", "", "")).toBe(false);
    expect(getAppHref("/login", "http://localhost:5173", "")).toBe("/login");
    expect(
      getMarketingRedirectForAppRoute(
        {
          hostname: "localhost",
          origin: "http://localhost:5173",
          pathname: "/dashboard",
          search: "",
          hash: "",
        },
        "",
        ""
      )
    ).toBeNull();
    expect(
      getAppRootRedirect(
        {
          hostname: "localhost",
          origin: "http://localhost:5173",
          pathname: "/",
          search: "",
          hash: "",
        },
        false,
        false,
        "",
        ""
      )
    ).toBeNull();
  });

  it("detects marketing host (apex and www) and redirects app routes to app.dataspeak.live", () => {
    expect(isMarketingHost("dataspeak.live", APP_URL, MARKETING_URL)).toBe(true);
    expect(isMarketingHost("www.dataspeak.live", APP_URL, MARKETING_URL)).toBe(
      true
    );
    expect(isAppHost("dataspeak.live", APP_URL, MARKETING_URL)).toBe(false);

    expect(
      getAppHref("/login", "https://dataspeak.live", APP_URL)
    ).toBe("https://app.dataspeak.live/login");

    expect(
      getMarketingRedirectForAppRoute(
        {
          hostname: "dataspeak.live",
          origin: "https://dataspeak.live",
          pathname: "/",
          search: "",
          hash: "",
        },
        APP_URL,
        MARKETING_URL
      )
    ).toBeNull();

    expect(
      getMarketingRedirectForAppRoute(
        {
          hostname: "dataspeak.live",
          origin: "https://dataspeak.live",
          pathname: "/dashboard/chat",
          search: "?database_id=3&source=database",
          hash: "",
        },
        APP_URL,
        MARKETING_URL
      )
    ).toBe("https://app.dataspeak.live/dashboard/chat?database_id=3&source=database");

    expect(
      getMarketingRedirectForAppRoute(
        {
          hostname: "www.dataspeak.live",
          origin: "https://www.dataspeak.live",
          pathname: "/",
          search: "?code=gh_abc123",
          hash: "",
        },
        APP_URL,
        MARKETING_URL
      )
    ).toBe("https://app.dataspeak.live/login?code=gh_abc123");
  });

  it("detects app host and routes / to login, dashboard, platform, or OAuth callback", () => {
    expect(isAppHost("app.dataspeak.live", APP_URL, MARKETING_URL)).toBe(true);
    expect(isMarketingHost("app.dataspeak.live", APP_URL, MARKETING_URL)).toBe(
      false
    );
    expect(
      getAppHref("/login", "https://app.dataspeak.live", APP_URL)
    ).toBe("/login");

    expect(
      getAppRootRedirect(
        {
          hostname: "app.dataspeak.live",
          origin: "https://app.dataspeak.live",
          pathname: "/",
          search: "",
          hash: "",
        },
        false,
        false,
        APP_URL,
        MARKETING_URL
      )
    ).toBe("/login");

    expect(
      getAppRootRedirect(
        {
          hostname: "app.dataspeak.live",
          origin: "https://app.dataspeak.live",
          pathname: "/",
          search: "",
          hash: "",
        },
        true,
        false,
        APP_URL,
        MARKETING_URL
      )
    ).toBe("/dashboard");

    expect(
      getAppRootRedirect(
        {
          hostname: "app.dataspeak.live",
          origin: "https://app.dataspeak.live",
          pathname: "/",
          search: "",
          hash: "",
        },
        true,
        true,
        APP_URL,
        MARKETING_URL
      )
    ).toBe("/platform");

    expect(
      getAppRootRedirect(
        {
          hostname: "app.dataspeak.live",
          origin: "https://app.dataspeak.live",
          pathname: "/",
          search: "?code=oauth_code_1",
          hash: "",
        },
        false,
        false,
        APP_URL,
        MARKETING_URL
      )
    ).toBe("/login?code=oauth_code_1");
  });

  it("matches apex and www bidirectionally when VITE_MARKETING_URL uses www", () => {
    const WWW_MARKETING_URL = "https://www.dataspeak.live";
    expect(isMarketingHost("dataspeak.live", APP_URL, WWW_MARKETING_URL)).toBe(true);
    expect(isMarketingHost("www.dataspeak.live", APP_URL, WWW_MARKETING_URL)).toBe(true);
    expect(isMarketingHost("www.www.dataspeak.live", APP_URL, WWW_MARKETING_URL)).toBe(false);
    expect(isMarketingHost("app.dataspeak.live", APP_URL, WWW_MARKETING_URL)).toBe(false);

    expect(
      getMarketingRedirectForAppRoute(
        {
          hostname: "dataspeak.live",
          origin: "https://dataspeak.live",
          pathname: "/dashboard/chat",
          search: "",
          hash: "",
        },
        APP_URL,
        WWW_MARKETING_URL
      )
    ).toBe("https://app.dataspeak.live/dashboard/chat");

    expect(
      getMarketingRedirectForAppRoute(
        {
          hostname: "www.dataspeak.live",
          origin: "https://www.dataspeak.live",
          pathname: "/",
          search: "?code=gh_www_1",
          hash: "",
        },
        APP_URL,
        WWW_MARKETING_URL
      )
    ).toBe("https://app.dataspeak.live/login?code=gh_www_1");
  });
});
