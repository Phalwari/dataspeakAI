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
import { buildHomepageJsonLd, buildRouteJsonLd, DEFAULT_SOFTWARE_OFFERS } from "../seo/schemaBuilders";
import { SeoHead } from "../seo/SeoHead";
import { COMPARISON_PAGES, countComparisonWords } from "../content/comparisons";
import { USE_CASE_PAGES } from "../content/useCases";
import { PRICING_GEO_QA } from "../pages/marketing/PricingMarketingPage";
import { SECURITY_GEO_QA } from "../pages/marketing/SecurityMarketingPage";
import { ALTERNATIVES_HUB_GEO_QA } from "../pages/marketing/AlternativesHubPage";
import { TOOLS_HUB_GEO_QA } from "../pages/marketing/ToolsHubPage";
import { SQL_SAFETY_GEO_QA } from "../pages/marketing/SqlSafetyCheckerPage";
import { SQL_TO_ERD_GEO_QA } from "../pages/marketing/SqlToErdToolPage";
import { BLOG_INDEX_GEO_QA, BLOG_POSTS } from "../content/blog";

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

  it("validates live PUBLIC_ROUTE_META registry and all SEO-3 JSON-LD builders", () => {
    expect(validateRouteMetaRegistry(PUBLIC_ROUTE_META)).toEqual([]);
    const expectedIndexable = [
      "/",
      "/pricing",
      "/security",
      "/alternatives",
      "/alternatives/julius-ai",
      "/alternatives/chatbase",
      "/alternatives/draxlr-blazesql",
      "/chat-with-postgresql",
      "/sql-and-pdf-chatbot",
      "/tools",
      "/tools/sql-safety-checker",
      "/tools/sql-to-erd",
      "/blog",
      ...BLOG_POSTS.map((p) => p.path),
    ];
    expect(getIndexableRoutes().map((r) => r.path)).toEqual(expectedIndexable);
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

    // Offers synced to backend/services/billing_service.py PLAN_CATALOG
    expect(DEFAULT_SOFTWARE_OFFERS.map((o) => ({ name: o.name, price: o.price }))).toEqual([
      { name: "Starter", price: "0" },
      { name: "Pro", price: "49" },
      { name: "Enterprise", price: "199" },
    ]);

    for (const routePath of expectedIndexable) {
      const blocks = buildRouteJsonLd(routePath);
      expect(blocks.length).toBeGreaterThanOrEqual(2);
      expect(validateJsonLdObjects(blocks)).toEqual([]);
    }
  });

  it("enforces >=1,500 words, verified dates, and honest disclosures across all comparison pages", () => {
    expect(COMPARISON_PAGES.map((p) => p.slug)).toEqual([
      "julius-ai",
      "chatbase",
      "draxlr-blazesql",
    ]);
    for (const page of COMPARISON_PAGES) {
      const wordCount = countComparisonWords(page);
      expect(wordCount, `${page.path} word count (${wordCount})`).toBeGreaterThanOrEqual(1500);
      expect(page.verifiedDate).toBe("December 2026");
      expect(page.affiliationDisclosure.toLowerCase()).toContain("not affiliated");
      expect(page.competitorStrengths.length).toBeGreaterThanOrEqual(3);
      expect(page.dataspeakAdvantages.length).toBeGreaterThanOrEqual(3);
    }
  });

  it("enforces 134-167 word self-contained GEO answer blocks across SEO-3 pillar pages", () => {
    const groups = [
      { label: "/pricing", blocks: PRICING_GEO_QA },
      { label: "/security", blocks: SECURITY_GEO_QA },
      { label: "/alternatives", blocks: ALTERNATIVES_HUB_GEO_QA },
      { label: "/tools", blocks: TOOLS_HUB_GEO_QA },
      { label: "/tools/sql-safety-checker", blocks: SQL_SAFETY_GEO_QA },
      { label: "/tools/sql-to-erd", blocks: SQL_TO_ERD_GEO_QA },
      { label: "/blog", blocks: BLOG_INDEX_GEO_QA },
      ...BLOG_POSTS.map((p) => ({ label: p.path, blocks: p.geoQaBlocks })),
      ...COMPARISON_PAGES.map((p) => ({ label: p.path, blocks: p.geoQaBlocks })),
      ...USE_CASE_PAGES.map((p) => ({ label: p.path, blocks: p.geoQaBlocks })),
    ];
    for (const group of groups) {
      expect(group.blocks.length).toBeGreaterThanOrEqual(2);
      for (const qa of group.blocks) {
        const words = qa.answer.trim().split(/\s+/).length;
        expect(
          words,
          `${group.label} GEO Q&A "${qa.question}" has ${words} words (expected 134-167)`
        ).toBeGreaterThanOrEqual(134);
        expect(
          words,
          `${group.label} GEO Q&A "${qa.question}" has ${words} words (expected 134-167)`
        ).toBeLessThanOrEqual(167);
      }
    }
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
