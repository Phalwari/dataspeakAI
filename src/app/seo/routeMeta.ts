/**
 * Single source of truth for public route SEO metadata and sitemap generation.
 * Reuses CANONICAL_ORIGIN and SeoRouteMetaEntry from seoContracts.ts.
 */

import { CANONICAL_ORIGIN, type SeoRouteMetaEntry } from "./seoContracts";

export { CANONICAL_ORIGIN };
export type { SeoRouteMetaEntry };

export const DEFAULT_OG_IMAGE = "/og/default.png";

/**
 * Live public routes emitted during build-time prerendering.
 * Unbuilt SEO-3..SEO-5 routes (/pricing, /security, /alternatives/*, /tools/*, /blog/*)
 * are intentionally omitted until those pages ship so sitemap.xml never advertises dead URLs.
 */
export const PUBLIC_ROUTE_META: readonly SeoRouteMetaEntry[] = [
  {
    path: "/",
    title: "DataSpeakAI — Conversational BI, NL-to-SQL & Hybrid RAG",
    description:
      "Query PostgreSQL, MySQL, and PDF documents in plain English with read-only sqlglot AST safety, Hybrid RAG citations, and an embeddable chatbot widget.",
    canonicalPath: "/",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 1.0,
    changefreq: "weekly",
    lastmod: "2026-12-21",
  },
  {
    path: "/login",
    title: "Sign In — DataSpeakAI",
    description: "Sign in to your DataSpeakAI workspace to query databases, documents, and analytics.",
    canonicalPath: "/login",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: false,
  },
  {
    path: "/signup",
    title: "Create Account — DataSpeakAI",
    description: "Create a free DataSpeakAI workspace for conversational SQL and Hybrid RAG analytics.",
    canonicalPath: "/signup",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: false,
  },
  {
    path: "/forgot-password",
    title: "Reset Password — DataSpeakAI",
    description: "Reset your DataSpeakAI account password using email verification.",
    canonicalPath: "/forgot-password",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: false,
  },
  {
    path: "/verify-email",
    title: "Verify Email — DataSpeakAI",
    description: "Verify your email address to activate your DataSpeakAI workspace.",
    canonicalPath: "/verify-email",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: false,
  },
];

export function getRouteMeta(path: string): SeoRouteMetaEntry | undefined {
  const normalized = path.length > 1 && path.endsWith("/") ? path.slice(0, -1) : path;
  return PUBLIC_ROUTE_META.find((entry) => entry.path === normalized);
}

export function getIndexableRoutes(): SeoRouteMetaEntry[] {
  return PUBLIC_ROUTE_META.filter((entry) => entry.indexable);
}

export function getNoindexShellRoutes(): SeoRouteMetaEntry[] {
  return PUBLIC_ROUTE_META.filter((entry) => !entry.indexable);
}

export function resolveCanonicalUrl(canonicalPath: string): string {
  if (canonicalPath === "/") {
    return `${CANONICAL_ORIGIN}/`;
  }
  const clean = canonicalPath.startsWith("/") ? canonicalPath : `/${canonicalPath}`;
  return `${CANONICAL_ORIGIN}${clean}`;
}

export function resolveOgImageUrl(ogImage: string): string {
  if (ogImage.startsWith(`${CANONICAL_ORIGIN}/`)) {
    return ogImage;
  }
  const clean = ogImage.startsWith("/") ? ogImage : `/${ogImage}`;
  return `${CANONICAL_ORIGIN}${clean}`;
}
