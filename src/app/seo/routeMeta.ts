/**
 * Single source of truth for public route SEO metadata and sitemap generation.
 * Reuses CANONICAL_ORIGIN and SeoRouteMetaEntry from seoContracts.ts.
 */

import { CANONICAL_ORIGIN, type SeoRouteMetaEntry } from "./seoContracts";
import { BLOG_POSTS } from "../content/blog";

export { CANONICAL_ORIGIN };
export type { SeoRouteMetaEntry };

export const DEFAULT_OG_IMAGE = "/og/default.png";

/**
 * Live public routes emitted during build-time prerendering.
 * Covers all SEO-0..SEO-5 indexable routes and auth noindex shells.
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
    path: "/pricing",
    title: "DataSpeakAI Pricing — Free, Pro & Enterprise BI Plans",
    description:
      "Compare transparent DataSpeakAI plans: Starter Free ($0), Pro ($49/mo), and Enterprise ($199/mo) with read-only SQL safety, Hybrid RAG, and OIDC SSO.",
    canonicalPath: "/pricing",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 0.9,
    changefreq: "weekly",
    lastmod: "2026-12-21",
  },
  {
    path: "/security",
    title: "Read-Only AI SQL Security Architecture — DataSpeakAI",
    description:
      "Explore DataSpeakAI's security model: sqlglot AST write-blocking, tenant isolation, Fernet encryption, origin-checked HMAC widgets, and citations.",
    canonicalPath: "/security",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 0.8,
    changefreq: "monthly",
    lastmod: "2026-12-21",
  },
  {
    path: "/alternatives",
    title: "DataSpeakAI Alternatives & Platform Comparison Hub",
    description:
      "Compare DataSpeakAI against Julius AI, Chatbase, BlazeSQL, and Draxlr with verified December 2026 pricing, live SQL safety, and Hybrid RAG support.",
    canonicalPath: "/alternatives",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 0.8,
    changefreq: "monthly",
    lastmod: "2026-12-21",
  },
  {
    path: "/alternatives/julius-ai",
    title: "Julius AI Alternative for Teams — SQL & Hybrid RAG",
    description:
      "Compare DataSpeakAI vs. Julius AI for small teams: live PostgreSQL/MySQL with sqlglot safety, persistent PDF RAG, and flat pricing vs. $450/mo.",
    canonicalPath: "/alternatives/julius-ai",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 0.8,
    changefreq: "monthly",
    lastmod: "2026-12-21",
  },
  {
    path: "/alternatives/chatbase",
    title: "Chatbase Alternative with Live SQL & PDF Hybrid RAG",
    description:
      "Compare DataSpeakAI vs. Chatbase: go beyond document-only bots with live PostgreSQL/MySQL, sqlglot safety, Hybrid RAG, and white-label Pro pricing.",
    canonicalPath: "/alternatives/chatbase",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 0.8,
    changefreq: "monthly",
    lastmod: "2026-12-21",
  },
  {
    path: "/alternatives/draxlr-blazesql",
    title: "BlazeSQL & Draxlr Alternative with Built-In PDF RAG",
    description:
      "Compare DataSpeakAI vs. BlazeSQL and Draxlr: unify read-only SQL analytics with persistent PDF/DOCX Hybrid RAG, interactive ERDs, and web widgets.",
    canonicalPath: "/alternatives/draxlr-blazesql",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 0.8,
    changefreq: "monthly",
    lastmod: "2026-12-21",
  },
  {
    path: "/chat-with-postgresql",
    title: "AI SQL Copilot for PostgreSQL & MySQL — DataSpeakAI",
    description:
      "Query PostgreSQL, MySQL, and SQLite in plain English with sqlglot AST read-only safety, auto schema introspection, ERD maps, and governed joins.",
    canonicalPath: "/chat-with-postgresql",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 0.8,
    changefreq: "monthly",
    lastmod: "2026-12-21",
  },
  {
    path: "/sql-and-pdf-chatbot",
    title: "Query SQL Databases and PDFs Together — DataSpeakAI",
    description:
      "Unite PostgreSQL/MySQL analytics with Hybrid FAISS, BM25, and Cross-Encoder PDF RAG inside one multi-tenant chatbot with fail-closed citations.",
    canonicalPath: "/sql-and-pdf-chatbot",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 0.8,
    changefreq: "monthly",
    lastmod: "2026-12-21",
  },
  {
    path: "/tools",
    title: "Free SQL Safety & ERD Developer Tools — DataSpeakAI",
    description:
      "Free no-signup developer tools from DataSpeakAI: validate read-only SQL queries with sqlglot AST checks and visualize CREATE TABLE DDL schemas as ERDs.",
    canonicalPath: "/tools",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 0.8,
    changefreq: "monthly",
    lastmod: "2026-12-23",
  },
  {
    path: "/tools/sql-safety-checker",
    title: "Free SQL Read-Only Safety Checker (sqlglot) — DataSpeakAI",
    description:
      "Test PostgreSQL, MySQL, and SQLite queries for read-only safety using sqlglot AST validation. Detect DROP, DELETE, stacked statements, and risky patterns.",
    canonicalPath: "/tools/sql-safety-checker",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 0.8,
    changefreq: "monthly",
    lastmod: "2026-12-23",
  },
  {
    path: "/tools/sql-to-erd",
    title: "Free SQL to ERD Diagram Visualizer — DataSpeakAI Tool",
    description:
      "Paste PostgreSQL, MySQL, or SQLite CREATE TABLE DDL to generate interactive, auto-laid-out Entity-Relationship Diagrams in your browser with PNG export.",
    canonicalPath: "/tools/sql-to-erd",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 0.8,
    changefreq: "monthly",
    lastmod: "2026-12-23",
  },
  {
    path: "/blog",
    title: "DataSpeakAI Engineering Blog — SQL, RAG & BI Deep-Dives",
    description:
      "Code-grounded engineering deep-dives from DataSpeakAI covering sqlglot AST safety, Hybrid FAISS + BM25 RAG, lightweight widgets, and fail-closed citations.",
    canonicalPath: "/blog",
    ogImage: DEFAULT_OG_IMAGE,
    indexable: true,
    priority: 0.8,
    changefreq: "weekly",
    lastmod: "2026-12-23",
  },
  ...BLOG_POSTS.map(
    (post): SeoRouteMetaEntry => ({
      path: post.path,
      title: post.metaTitle,
      description: post.metaDescription,
      canonicalPath: post.path,
      ogImage: DEFAULT_OG_IMAGE,
      indexable: true,
      priority: 0.7,
      changefreq: "monthly",
      lastmod: post.updatedAt,
    })
  ),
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
