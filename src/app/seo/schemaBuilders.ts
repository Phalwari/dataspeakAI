/**
 * /seo-compliant JSON-LD structured data builders for DataSpeakAI.
 *
 * Explicitly excludes FAQPage and HowTo on commercial pages per Google's
 * August 2023 FAQPage restriction and September 2023 HowTo deprecation.
 */

import { CANONICAL_ORIGIN, DEFAULT_OG_IMAGE, resolveCanonicalUrl, resolveOgImageUrl } from "./routeMeta";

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
    name: "Free",
    price: "0",
    priceCurrency: "USD",
    description: "Starter workspace for conversational SQL and document Q&A.",
    url: `${CANONICAL_ORIGIN}/`,
  },
  {
    name: "Pro",
    price: "49",
    priceCurrency: "USD",
    description: "Team workspace with expanded quotas, insights, and widget branding controls.",
    url: `${CANONICAL_ORIGIN}/`,
  },
  {
    name: "Enterprise",
    price: "0",
    priceCurrency: "USD",
    description: "Custom enterprise deployment with OIDC SSO, SCIM 2.0, and dedicated limits.",
    url: `${CANONICAL_ORIGIN}/`,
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
  return [];
}
