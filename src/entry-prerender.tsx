import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { LandingPage } from "./app/pages/LandingPage";
import { PricingMarketingPage } from "./app/pages/marketing/PricingMarketingPage";
import { SecurityMarketingPage } from "./app/pages/marketing/SecurityMarketingPage";
import { AlternativesHubPage } from "./app/pages/marketing/AlternativesHubPage";
import {
  ChatbaseComparisonPage,
  DraxlrBlazeSqlComparisonPage,
  JuliusAiComparisonPage,
} from "./app/pages/marketing/ComparisonPage";
import {
  ChatWithPostgresqlPage,
  SqlAndPdfChatbotPage,
} from "./app/pages/marketing/UseCasePage";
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
  switch (routePath) {
    case "/":
      return <LandingPage />;
    case "/pricing":
      return <PricingMarketingPage />;
    case "/security":
      return <SecurityMarketingPage />;
    case "/alternatives":
      return <AlternativesHubPage />;
    case "/alternatives/julius-ai":
      return <JuliusAiComparisonPage />;
    case "/alternatives/chatbase":
      return <ChatbaseComparisonPage />;
    case "/alternatives/draxlr-blazesql":
      return <DraxlrBlazeSqlComparisonPage />;
    case "/chat-with-postgresql":
      return <ChatWithPostgresqlPage />;
    case "/sql-and-pdf-chatbot":
      return <SqlAndPdfChatbotPage />;
    default:
      throw new Error(`No prerender component registered for indexable route: ${routePath}`);
  }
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
