import { useEffect } from "react";
import {
  getRouteMeta,
  resolveCanonicalUrl,
  resolveOgImageUrl,
  type SeoRouteMetaEntry,
} from "./routeMeta";
import { buildRouteJsonLd } from "./schemaBuilders";

export interface SeoHeadProps {
  path?: string;
  meta?: SeoRouteMetaEntry;
  jsonLd?: readonly Record<string, unknown>[];
}

const JSON_LD_SELECTOR = 'script[type="application/ld+json"][data-seo-head="true"]';

function upsertMetaTag(attr: "name" | "property", key: string, content: string): void {
  const selector = `meta[${attr}="${key}"]`;
  let el = document.head.querySelector<HTMLMetaElement>(selector);
  if (!el) {
    el = document.createElement("meta");
    el.setAttribute(attr, key);
    document.head.appendChild(el);
  }
  el.setAttribute("content", content);
}

function upsertCanonicalLink(href: string): void {
  let el = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
  if (!el) {
    el = document.createElement("link");
    el.setAttribute("rel", "canonical");
    document.head.appendChild(el);
  }
  el.setAttribute("href", href);
}

function syncJsonLdScripts(blocks: readonly Record<string, unknown>[]): void {
  document.head.querySelectorAll(JSON_LD_SELECTOR).forEach((node) => node.remove());
  // Also replace static base JSON-LD tags so client navigation never leaves duplicate blocks.
  if (blocks.length > 0) {
    document.head
      .querySelectorAll('script[type="application/ld+json"]')
      .forEach((node) => node.remove());
  }

  for (const block of blocks) {
    const script = document.createElement("script");
    script.type = "application/ld+json";
    script.setAttribute("data-seo-head", "true");
    script.textContent = JSON.stringify(block);
    document.head.appendChild(script);
  }
}

/**
 * Synchronizes document title, meta description, canonical URL, OpenGraph,
 * Twitter Card, robots directive, and JSON-LD blocks on client navigation.
 * Safe no-op during SSR (`renderToString`).
 */
export function SeoHead({ path, meta, jsonLd }: SeoHeadProps): null {
  useEffect(() => {
    if (typeof document === "undefined") return;

    const resolvedMeta = meta ?? (path ? getRouteMeta(path) : undefined);
    if (!resolvedMeta) return;

    const canonicalUrl = resolveCanonicalUrl(resolvedMeta.canonicalPath);
    const ogImageUrl = resolveOgImageUrl(resolvedMeta.ogImage);
    const robots = resolvedMeta.indexable ? "index, follow" : "noindex, nofollow";

    document.title = resolvedMeta.title;
    upsertMetaTag("name", "description", resolvedMeta.description);
    upsertMetaTag("name", "robots", robots);
    upsertCanonicalLink(canonicalUrl);

    upsertMetaTag("property", "og:title", resolvedMeta.title);
    upsertMetaTag("property", "og:description", resolvedMeta.description);
    upsertMetaTag("property", "og:url", canonicalUrl);
    upsertMetaTag("property", "og:image", ogImageUrl);
    upsertMetaTag("property", "og:type", "website");
    upsertMetaTag("property", "og:site_name", "DataSpeakAI");

    upsertMetaTag("name", "twitter:card", "summary_large_image");
    upsertMetaTag("name", "twitter:title", resolvedMeta.title);
    upsertMetaTag("name", "twitter:description", resolvedMeta.description);
    upsertMetaTag("name", "twitter:image", ogImageUrl);

    const blocks =
      jsonLd !== undefined
        ? jsonLd
        : resolvedMeta.indexable
          ? buildRouteJsonLd(resolvedMeta.path)
          : [];
    syncJsonLdScripts(blocks);
  }, [path, meta, jsonLd]);

  return null;
}
