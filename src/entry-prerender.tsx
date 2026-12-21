import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { LandingPage } from "./app/pages/LandingPage";
import {
  CANONICAL_ORIGIN,
  PUBLIC_ROUTE_META,
  getIndexableRoutes,
  getNoindexShellRoutes,
  getRouteMeta,
  resolveCanonicalUrl,
  resolveOgImageUrl,
  type SeoRouteMetaEntry,
} from "./app/seo/routeMeta";
import { buildRouteJsonLd } from "./app/seo/schemaBuilders";

export {
  CANONICAL_ORIGIN,
  PUBLIC_ROUTE_META,
  getIndexableRoutes,
  getNoindexShellRoutes,
  resolveCanonicalUrl,
  resolveOgImageUrl,
};

export interface PrerenderResult {
  html: string;
  meta: SeoRouteMetaEntry;
  jsonLd: Record<string, unknown>[];
}

function renderElementForRoute(routePath: string) {
  if (routePath === "/") {
    return <LandingPage />;
  }
  throw new Error(`No prerender component registered for indexable route: ${routePath}`);
}

/**
 * SSR-safe render entry for build-time marketing pre-rendering.
 * Uses MemoryRouter so it works cleanly across react-router versions without DOM globals.
 */
export function renderMarketingRoute(routePath: string): PrerenderResult {
  const meta = getRouteMeta(routePath);
  if (!meta) {
    throw new Error(`Missing route metadata for prerender route: ${routePath}`);
  }
  if (!meta.indexable) {
    throw new Error(`Refusing to prerender non-indexable route: ${routePath}`);
  }

  const html = renderToString(
    <MemoryRouter initialEntries={[routePath]}>
      {renderElementForRoute(routePath)}
    </MemoryRouter>
  );

  return {
    html,
    meta,
    jsonLd: buildRouteJsonLd(routePath),
  };
}
