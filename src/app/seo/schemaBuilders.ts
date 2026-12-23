/**
 * /seo-compliant JSON-LD structured data builders for DataSpeakAI.
 *
 * Explicitly excludes FAQPage and HowTo on commercial pages per Google's
 * August 2023 FAQPage restriction and September 2023 HowTo deprecation.
 */

import { CANONICAL_ORIGIN, DEFAULT_OG_IMAGE, resolveCanonicalUrl, resolveOgImageUrl } from "./routeMeta";
import { BLOG_POSTS } from "../content/blog";

export interface JsonLdObject {
  "@context": "https://schema.org";
  [key: string]: unknown;
}

export interface SchemaOfferInput {
  name: string;
  price: string;
  priceCurrency?: string;
  description?: string;
  url?: string;
}

export interface BreadcrumbItemInput {
  name: string;
  path: string;
}

export interface ItemListEntryInput {
  name: string;
  url: string;
  position?: number;
}

export interface PersonAuthorInput {
  name: string;
  url?: string;
  sameAs?: readonly string[];
}

export interface ArticleSchemaInput {
  headline: string;
  description: string;
  path: string;
  datePublished: string;
  dateModified?: string;
  image?: string;
  author: PersonAuthorInput;
}

export const DEFAULT_SOFTWARE_OFFERS: readonly SchemaOfferInput[] = [
  {
    name: "Starter",
    price: "0",
    priceCurrency: "USD",
    description: "500,000 monthly tokens, 500 billable units, up to 2 connected databases.",
    url: `${CANONICAL_ORIGIN}/pricing`,
  },
  {
    name: "Pro",
    price: "49",
    priceCurrency: "USD",
    description: "2.5M tokens, 5,000 billable units, 15 databases, OIDC SSO, scheduled reports, branding removal.",
    url: `${CANONICAL_ORIGIN}/pricing`,
  },
  {
    name: "Enterprise",
    price: "199",
    priceCurrency: "USD",
    description: "10M tokens, 50,000 billable units, 100 databases, OIDC SSO, SCIM 2.0, PII masking, audit logs.",
    url: `${CANONICAL_ORIGIN}/pricing`,
  },
];

export function buildOrganizationSchema(): Record<string, unknown> {
  return {
    "@type": "Organization",
    "@id": `${CANONICAL_ORIGIN}/#organization`,
    name: "DataSpeakAI",
    url: `${CANONICAL_ORIGIN}/`,
    logo: {
      "@type": "ImageObject",
      url: resolveOgImageUrl(DEFAULT_OG_IMAGE),
    },
    sameAs: ["https://github.com/Phalwari/dataspeakAI"],
  };
}

export function buildWebSiteSchema(): Record<string, unknown> {
  return {
    "@type": "WebSite",
    "@id": `${CANONICAL_ORIGIN}/#website`,
    name: "DataSpeakAI",
    url: `${CANONICAL_ORIGIN}/`,
    publisher: {
      "@id": `${CANONICAL_ORIGIN}/#organization`,
    },
  };
}

export function buildSoftwareApplicationSchema(
  offers: readonly SchemaOfferInput[] = DEFAULT_SOFTWARE_OFFERS
): Record<string, unknown> {
  return {
    "@type": "SoftwareApplication",
    "@id": `${CANONICAL_ORIGIN}/#software`,
    name: "DataSpeakAI",
    applicationCategory: "BusinessApplication",
    operatingSystem: "Web",
    url: `${CANONICAL_ORIGIN}/`,
    description:
      "Conversational Business Intelligence platform uniting Natural Language to SQL (read-only sqlglot AST validation), Hybrid RAG document citations, interactive ERDs, and an embeddable chatbot widget.",
    publisher: {
      "@id": `${CANONICAL_ORIGIN}/#organization`,
    },
    offers: offers.map((offer) => ({
      "@type": "Offer",
      name: offer.name,
      price: offer.price,
      priceCurrency: offer.priceCurrency ?? "USD",
      ...(offer.description ? { description: offer.description } : {}),
      url: offer.url ?? `${CANONICAL_ORIGIN}/`,
    })),
  };
}

export function buildBreadcrumbListSchema(items: readonly BreadcrumbItemInput[]): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: items.map((item, idx) => ({
      "@type": "ListItem",
      position: idx + 1,
      name: item.name,
      item: resolveCanonicalUrl(item.path),
    })),
  };
}

export function buildItemListSchema(
  name: string,
  items: readonly ItemListEntryInput[]
): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@type": "ItemList",
    name,
    itemListElement: items.map((item, idx) => ({
      "@type": "ListItem",
      position: item.position ?? idx + 1,
      name: item.name,
      url: item.url.startsWith("http") ? item.url : resolveCanonicalUrl(item.url),
    })),
  };
}

function buildAuthorNode(author: PersonAuthorInput): Record<string, unknown> {
  return {
    "@type": "Person",
    name: author.name,
    ...(author.url ? { url: author.url } : {}),
    ...(author.sameAs && author.sameAs.length > 0 ? { sameAs: [...author.sameAs] } : {}),
  };
}

export function buildTechArticleSchema(input: ArticleSchemaInput): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@type": "TechArticle",
    headline: input.headline,
    description: input.description,
    url: resolveCanonicalUrl(input.path),
    mainEntityOfPage: resolveCanonicalUrl(input.path),
    datePublished: input.datePublished,
    dateModified: input.dateModified ?? input.datePublished,
    image: resolveOgImageUrl(input.image ?? DEFAULT_OG_IMAGE),
    author: buildAuthorNode(input.author),
    publisher: {
      "@type": "Organization",
      name: "DataSpeakAI",
      url: `${CANONICAL_ORIGIN}/`,
    },
  };
}

export function buildBlogPostingSchema(input: ArticleSchemaInput): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@type": "BlogPosting",
    headline: input.headline,
    description: input.description,
    url: resolveCanonicalUrl(input.path),
    mainEntityOfPage: resolveCanonicalUrl(input.path),
    datePublished: input.datePublished,
    dateModified: input.dateModified ?? input.datePublished,
    image: resolveOgImageUrl(input.image ?? DEFAULT_OG_IMAGE),
    author: buildAuthorNode(input.author),
    publisher: {
      "@type": "Organization",
      name: "DataSpeakAI",
      url: `${CANONICAL_ORIGIN}/`,
    },
  };
}

export function buildHomepageJsonLd(): JsonLdObject {
  return {
    "@context": "https://schema.org",
    "@graph": [
      buildOrganizationSchema(),
      buildWebSiteSchema(),
      buildSoftwareApplicationSchema(),
    ],
  };
}

export function buildRouteJsonLd(path: string): JsonLdObject[] {
  const normalized = path.length > 1 && path.endsWith("/") ? path.slice(0, -1) : path;
  if (normalized === "/") {
    return [
      { "@context": "https://schema.org", ...buildOrganizationSchema() },
      { "@context": "https://schema.org", ...buildWebSiteSchema() },
      { "@context": "https://schema.org", ...buildSoftwareApplicationSchema() },
    ];
  }

  if (normalized === "/pricing") {
    return [
      { "@context": "https://schema.org", ...buildSoftwareApplicationSchema(DEFAULT_SOFTWARE_OFFERS) },
      buildBreadcrumbListSchema([
        { name: "Home", path: "/" },
        { name: "Pricing", path: "/pricing" },
      ]),
    ];
  }

  if (normalized === "/security") {
    return [
      buildTechArticleSchema({
        headline: "Read-Only AI SQL Security & Multi-Tenant Architecture",
        description:
          "How DataSpeakAI protects relational databases and documents with sqlglot AST validation, tenant isolation, Fernet encryption, HMAC widget sessions, and fail-closed citations.",
        path: "/security",
        datePublished: "2026-12-21",
        dateModified: "2026-12-21",
        author: {
          name: "DataSpeakAI Engineering Team",
          url: `${CANONICAL_ORIGIN}/security`,
          sameAs: ["https://github.com/Phalwari/dataspeakAI"],
        },
      }),
      buildBreadcrumbListSchema([
        { name: "Home", path: "/" },
        { name: "Security", path: "/security" },
      ]),
    ];
  }

  if (normalized === "/alternatives") {
    return [
      buildItemListSchema("DataSpeakAI Platform Comparisons", [
        { name: "DataSpeakAI vs. Julius AI", url: "/alternatives/julius-ai", position: 1 },
        { name: "DataSpeakAI vs. Chatbase", url: "/alternatives/chatbase", position: 2 },
        { name: "DataSpeakAI vs. BlazeSQL & Draxlr", url: "/alternatives/draxlr-blazesql", position: 3 },
      ]),
      buildBreadcrumbListSchema([
        { name: "Home", path: "/" },
        { name: "Alternatives", path: "/alternatives" },
      ]),
    ];
  }

  const comparisonLabels: Record<string, string> = {
    "/alternatives/julius-ai": "DataSpeakAI vs. Julius AI",
    "/alternatives/chatbase": "DataSpeakAI vs. Chatbase",
    "/alternatives/draxlr-blazesql": "DataSpeakAI vs. BlazeSQL & Draxlr",
  };
  if (normalized in comparisonLabels) {
    return [
      { "@context": "https://schema.org", ...buildSoftwareApplicationSchema(DEFAULT_SOFTWARE_OFFERS) },
      buildBreadcrumbListSchema([
        { name: "Home", path: "/" },
        { name: "Alternatives", path: "/alternatives" },
        { name: comparisonLabels[normalized], path: normalized },
      ]),
    ];
  }

  const useCaseLabels: Record<string, string> = {
    "/chat-with-postgresql": "Chat with PostgreSQL & MySQL",
    "/sql-and-pdf-chatbot": "SQL & PDF Hybrid Chatbot",
  };
  if (normalized in useCaseLabels) {
    return [
      { "@context": "https://schema.org", ...buildSoftwareApplicationSchema(DEFAULT_SOFTWARE_OFFERS) },
      buildBreadcrumbListSchema([
        { name: "Home", path: "/" },
        { name: useCaseLabels[normalized], path: normalized },
      ]),
    ];
  }

  if (normalized === "/tools") {
    return [
      buildItemListSchema("DataSpeakAI Free Developer Tools", [
        { name: "Free SQL Read-Only Safety Checker", url: "/tools/sql-safety-checker", position: 1 },
        { name: "Free SQL to ERD Visualizer", url: "/tools/sql-to-erd", position: 2 },
      ]),
      buildBreadcrumbListSchema([
        { name: "Home", path: "/" },
        { name: "Free Tools", path: "/tools" },
      ]),
    ];
  }

  const freeToolMeta: Record<string, { name: string; description: string }> = {
    "/tools/sql-safety-checker": {
      name: "Free SQL Read-Only Safety Checker",
      description:
        "Stateless sqlglot AST validator checking PostgreSQL, MySQL, and SQLite queries for read-only safety, destructive writes, and risky patterns.",
    },
    "/tools/sql-to-erd": {
      name: "Free SQL to ERD Diagram Visualizer",
      description:
        "Client-side CREATE TABLE DDL parser and interactive React Flow ERD visualizer with Dagre auto-layout and PNG export.",
    },
  };
  if (normalized in freeToolMeta) {
    const tool = freeToolMeta[normalized];
    return [
      {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        name: tool.name,
        applicationCategory: "DeveloperApplication",
        operatingSystem: "Web",
        url: resolveCanonicalUrl(normalized),
        description: tool.description,
        publisher: {
          "@id": `${CANONICAL_ORIGIN}/#organization`,
        },
        offers: [
          {
            "@type": "Offer",
            name: "Free",
            price: "0",
            priceCurrency: "USD",
            url: resolveCanonicalUrl(normalized),
          },
        ],
      },
      buildBreadcrumbListSchema([
        { name: "Home", path: "/" },
        { name: "Free Tools", path: "/tools" },
        { name: tool.name, path: normalized },
      ]),
    ];
  }

  if (normalized === "/blog") {
    return [
      buildItemListSchema(
        "DataSpeakAI Engineering Blog",
        BLOG_POSTS.map((post, idx) => ({
          name: post.title,
          url: post.path,
          position: idx + 1,
        }))
      ),
      buildBreadcrumbListSchema([
        { name: "Home", path: "/" },
        { name: "Blog", path: "/blog" },
      ]),
    ];
  }

  const matchedPost = BLOG_POSTS.find((post) => post.path === normalized);
  if (matchedPost) {
    const articleInput: ArticleSchemaInput = {
      headline: matchedPost.title,
      description: matchedPost.metaDescription,
      path: matchedPost.path,
      datePublished: matchedPost.publishedAt,
      dateModified: matchedPost.updatedAt,
      author: {
        name: matchedPost.author.name,
        url: matchedPost.author.url,
        sameAs: matchedPost.author.sameAs,
      },
    };
    return [
      buildBlogPostingSchema(articleInput),
      buildTechArticleSchema(articleInput),
      buildBreadcrumbListSchema([
        { name: "Home", path: "/" },
        { name: "Blog", path: "/blog" },
        { name: matchedPost.shortTitle, path: matchedPost.path },
      ]),
    ];
  }

  return [];
}
