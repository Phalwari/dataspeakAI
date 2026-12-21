// @vitest-environment jsdom
import React from "react";
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import indexHtmlRaw from "../../../index.html?raw";
import {
  getAppHref,
  getMarketingRedirectForAppRoute,
  isAppHost,
  isMarketingHost,
  stripLeadingWww,
} from "../config/domains";
import {
  CANONICAL_ORIGIN,
  validateJsonLdObjects,
  validateRouteMetaRegistry,
  type SeoRouteMetaEntry,
} from "../seo/seoContracts";
import {
  PUBLIC_ROUTE_META,
  getIndexableRoutes,
  getNoindexShellRoutes,
} from "../seo/routeMeta";
import { buildHomepageJsonLd, buildRouteJsonLd } from "../seo/schemaBuilders";
import { SeoHead } from "../seo/SeoHead";

const APP_URL = "https://app.dataspeak.live";
const WWW_MARKETING_URL = "https://www.dataspeak.live";
const APEX_MARKETING_URL = "https://dataspeak.live";

describe("SEO-0.1-A-T03 domain normalization & SEO contract rules", () => {
  it("strips at most one leading www. prefix", () => {
    expect(stripLeadingWww("www.dataspeak.live")).toBe("dataspeak.live");
    expect(stripLeadingWww("WWW.DATASPEAK.LIVE")).toBe("dataspeak.live");
    expect(stripLeadingWww("dataspeak.live")).toBe("dataspeak.live");
    expect(stripLeadingWww("www.www.dataspeak.live")).toBe("www.dataspeak.live");
  });

  it("matches apex and www bidirectionally without matching app/api/localhost or same-host loops", () => {
    for (const marketingUrl of [WWW_MARKETING_URL, APEX_MARKETING_URL]) {
      expect(isMarketingHost("dataspeak.live", APP_URL, marketingUrl)).toBe(true);
      expect(isMarketingHost("www.dataspeak.live", APP_URL, marketingUrl)).toBe(true);
      expect(isMarketingHost("www.www.dataspeak.live", APP_URL, marketingUrl)).toBe(false);
      expect(isMarketingHost("app.dataspeak.live", APP_URL, marketingUrl)).toBe(false);
      expect(isMarketingHost("api.dataspeak.live", APP_URL, marketingUrl)).toBe(false);
      expect(isMarketingHost("localhost", APP_URL, marketingUrl)).toBe(false);
      expect(isAppHost("app.dataspeak.live", APP_URL, marketingUrl)).toBe(true);
      expect(isAppHost("www.dataspeak.live", APP_URL, marketingUrl)).toBe(false);
      expect(getAppHref("/signup", marketingUrl, APP_URL)).toBe(`${APP_URL}/signup`);
      expect(
        getMarketingRedirectForAppRoute(
          {
            hostname: "www.dataspeak.live",
            origin: "https://www.dataspeak.live",
            pathname: "/dashboard",
            search: "",
            hash: "",
          },
          APP_URL,
          marketingUrl
        )
      ).toBe(`${APP_URL}/dashboard`);
    }

    // Degenerate apex vs www configuration must not trigger redirect loops.
    expect(isMarketingHost("www.dataspeak.live", APEX_MARKETING_URL, WWW_MARKETING_URL)).toBe(false);
    expect(isAppHost("dataspeak.live", APEX_MARKETING_URL, WWW_MARKETING_URL)).toBe(false);
  });

  it("validates route metadata registry uniqueness and length bounds", () => {
    const validEntries: SeoRouteMetaEntry[] = [
      {
        path: "/",
        title: "DataSpeakAI — Conversational BI, NL-to-SQL & Hybrid RAG",
        description:
          "Query PostgreSQL, MySQL, and PDF documents in plain English with read-only sqlglot AST safety, Hybrid RAG citations, and an embeddable chatbot widget.",
        canonicalPath: "/",
        ogImage: "/og/default.png",
        indexable: true,
      },
      {
        path: "/pricing",
        title: "DataSpeakAI Pricing — Free, Pro & Enterprise BI Plans",
        description:
          "Compare transparent DataSpeakAI plans for conversational SQL analytics, Hybrid RAG knowledge bases, team workspaces, and embeddable AI website widgets.",
        canonicalPath: "/pricing",
        ogImage: `${CANONICAL_ORIGIN}/og/pricing.png`,
        indexable: true,
      },
      {
        path: "/login",
        title: "Sign In",
        description: "Sign in to DataSpeakAI.",
        canonicalPath: "/login",
        ogImage: "/og/default.png",
        indexable: false,
      },
    ];
    expect(validateRouteMetaRegistry(validEntries)).toEqual([]);

    const duplicateErrors = validateRouteMetaRegistry([
      validEntries[0],
      { ...validEntries[1], path: "/dup", title: validEntries[0].title, description: validEntries[0].description, canonicalPath: "/" },
    ]);
    expect(duplicateErrors.some((e) => e.includes("Duplicate title"))).toBe(true);
    expect(duplicateErrors.some((e) => e.includes("Duplicate description"))).toBe(true);
    expect(duplicateErrors.some((e) => e.includes("Duplicate canonicalPath"))).toBe(true);

    const boundsErrors = validateRouteMetaRegistry([
      {
        path: "/short",
        title: "Too short",
        description: "Way too short.",
        canonicalPath: "/short/",
        ogImage: "https://example.com/bad.png",
        indexable: true,
      },
    ]);
    expect(boundsErrors.some((e) => e.includes("Title length"))).toBe(true);
    expect(boundsErrors.some((e) => e.includes("Description length"))).toBe(true);
    expect(boundsErrors.some((e) => e.includes("trailing slash"))).toBe(true);
    expect(boundsErrors.some((e) => e.includes("ogImage"))).toBe(true);
  });

  it("accepts valid SaaS JSON-LD and rejects FAQPage/HowTo commercial schemas", () => {
    expect(
      validateJsonLdObjects([
        {
          "@context": "https://schema.org",
          "@graph": [
            { "@type": "Organization", name: "DataSpeakAI", url: CANONICAL_ORIGIN },
            { "@type": "SoftwareApplication", name: "DataSpeakAI" },
          ],
        },
      ])
    ).toEqual([]);

    expect(
      validateJsonLdObjects([
        { "@context": "https://schema.org", "@type": "FAQPage" },
      ]).some((e) => e.includes("FAQPage"))
    ).toBe(true);

    expect(
      validateJsonLdObjects([
        { "@context": "https://schema.org", "@graph": [{ "@type": "HowTo" }] },
      ]).some((e) => e.includes("HowTo"))
    ).toBe(true);
  });

  it("validates live PUBLIC_ROUTE_META registry and homepage JSON-LD builders", () => {
    expect(validateRouteMetaRegistry(PUBLIC_ROUTE_META)).toEqual([]);
    expect(getIndexableRoutes().map((r) => r.path)).toEqual(["/"]);
    expect(getNoindexShellRoutes().map((r) => r.path)).toEqual([
      "/login",
      "/signup",
      "/forgot-password",
      "/verify-email",
    ]);

    const homepageLd = buildHomepageJsonLd();
    expect(validateJsonLdObjects([homepageLd])).toEqual([]);
    const graphTypes = (homepageLd["@graph"] as Array<{ "@type": string }>).map((n) => n["@type"]);
    expect(graphTypes).toContain("Organization");
    expect(graphTypes).toContain("WebSite");
    expect(graphTypes).toContain("SoftwareApplication");
    expect(graphTypes).not.toContain("FAQPage");
    expect(graphTypes).not.toContain("HowTo");
    expect(buildRouteJsonLd("/login")).toEqual([]);
  });

  it("synchronizes document head metadata and JSON-LD cleanly via <SeoHead />", () => {
    const { rerender } = render(<SeoHead path="/" />);
    expect(document.title).toBe("DataSpeakAI — Conversational BI, NL-to-SQL & Hybrid RAG");
    expect(document.head.querySelector('link[rel="canonical"]')?.getAttribute("href")).toBe(
      `${CANONICAL_ORIGIN}/`
    );
    expect(document.head.querySelector('meta[name="robots"]')?.getAttribute("content")).toBe(
      "index, follow"
    );
    expect(
      document.head.querySelectorAll('script[type="application/ld+json"]').length
    ).toBe(3);

    rerender(<SeoHead path="/login" />);
    expect(document.title).toBe("Sign In — DataSpeakAI");
    expect(document.head.querySelector('meta[name="robots"]')?.getAttribute("content")).toBe(
      "noindex, nofollow"
    );
    expect(
      document.head.querySelector('link[rel="canonical"]')?.getAttribute("href")
    ).toBe(`${CANONICAL_ORIGIN}/login`);
    expect(
      document.head.querySelectorAll('script[type="application/ld+json"][data-seo-head="true"]').length
    ).toBe(0);
  });

  it("enriches base index.html with canonical, OG/Twitter tags, and valid JSON-LD", () => {
    expect(indexHtmlRaw).toContain('rel="canonical"');
    expect(indexHtmlRaw).toContain(`${CANONICAL_ORIGIN}/`);
    expect(indexHtmlRaw).toContain('property="og:title"');
    expect(indexHtmlRaw).toContain('name="twitter:card"');
    expect(indexHtmlRaw).toContain('type="application/ld+json"');
    expect(indexHtmlRaw).not.toContain('"@type":"FAQPage"');
    expect(indexHtmlRaw).not.toContain('"@type":"HowTo"');
  });
});

afterEach(() => {
  cleanup();
  document.head.innerHTML = "";
  document.title = "";
});
