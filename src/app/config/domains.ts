/**
 * Host-aware domain routing helpers for splitting marketing (dataspeak.live)
 * and application (app.dataspeak.live) across one Vite/Cloudflare Pages build.
 *
 * When VITE_APP_URL / VITE_MARKETING_URL are unset (local dev), all helpers
 * resolve to single-origin behavior so localhost continues working unchanged.
 */

import { appendAttributionParams } from "../utils/attribution";

export interface DomainLocationLike {
  hostname: string;
  origin: string;
  pathname: string;
  search: string;
  hash: string;
}

const APP_ROUTE_PREFIXES = [
  "/login",
  "/signup",
  "/forgot-password",
  "/verify-email",
  "/dashboard",
  "/platform",
  "/admin",
] as const;

export function normalizeBaseUrl(url?: string): string {
  return (url ?? "").trim().replace(/\/+$/, "");
}

function getEnvUrl(key: "VITE_APP_URL" | "VITE_MARKETING_URL"): string {
  const env = (import.meta as { env?: Record<string, string | undefined> }).env;
  return normalizeBaseUrl(env?.[key]);
}

function parseHostname(url: string): string {
  if (!url) return "";
  try {
    return new URL(url).hostname.toLowerCase();
  } catch {
    return "";
  }
}

export const CONFIGURED_APP_URL = getEnvUrl("VITE_APP_URL");
export const CONFIGURED_MARKETING_URL = getEnvUrl("VITE_MARKETING_URL");

export function stripLeadingWww(hostname: string): string {
  return hostname.trim().toLowerCase().replace(/^www\./, "");
}

function hasDistinctHosts(appUrl: string, marketingUrl: string): boolean {
  const appHost = stripLeadingWww(parseHostname(appUrl));
  const marketingHost = stripLeadingWww(parseHostname(marketingUrl));
  return Boolean(appHost && marketingHost && appHost !== marketingHost);
}

export function isAppHost(
  hostname: string,
  appUrl: string = CONFIGURED_APP_URL,
  marketingUrl: string = CONFIGURED_MARKETING_URL
): boolean {
  if (!hasDistinctHosts(appUrl, marketingUrl)) return false;
  return hostname.toLowerCase() === parseHostname(appUrl);
}

export function isMarketingHost(
  hostname: string,
  appUrl: string = CONFIGURED_APP_URL,
  marketingUrl: string = CONFIGURED_MARKETING_URL
): boolean {
  if (!hasDistinctHosts(appUrl, marketingUrl)) return false;
  const target = stripLeadingWww(parseHostname(marketingUrl));
  const current = stripLeadingWww(hostname);
  return Boolean(target && current === target);
}

export function getAppHref(
  path: string,
  currentOrigin?: string,
  appUrl: string = CONFIGURED_APP_URL
): string {
  const normalizedApp = normalizeBaseUrl(appUrl);
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  if (!normalizedApp) return normalizedPath;
  const origin =
    currentOrigin ??
    (typeof window !== "undefined" ? window.location.origin : "");
  if (origin && normalizeBaseUrl(origin).toLowerCase() === normalizedApp.toLowerCase()) {
    return normalizedPath;
  }
  const fullUrl = `${normalizedApp}${normalizedPath}`;
  const pathOnly = normalizedPath.split("?", 1)[0].split("#", 1)[0];
  if (pathOnly === "/signup" || pathOnly === "/login") {
    return appendAttributionParams(fullUrl);
  }
  return fullUrl;
}

function isAppPathname(pathname: string): boolean {
  return APP_ROUTE_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`)
  );
}

export function getMarketingRedirectForAppRoute(
  loc: DomainLocationLike,
  appUrl: string = CONFIGURED_APP_URL,
  marketingUrl: string = CONFIGURED_MARKETING_URL
): string | null {
  if (!isMarketingHost(loc.hostname, appUrl, marketingUrl)) return null;
  const normalizedApp = normalizeBaseUrl(appUrl);
  if (!normalizedApp) return null;

  if (loc.pathname === "/" && new URLSearchParams(loc.search).has("code")) {
    return `${normalizedApp}/login${loc.search}`;
  }

  if (isAppPathname(loc.pathname)) {
    return `${normalizedApp}${loc.pathname}${loc.search}${loc.hash}`;
  }

  return null;
}

export function getAppRootRedirect(
  loc: DomainLocationLike,
  hasToken: boolean,
  isPlatformUser: boolean,
  appUrl: string = CONFIGURED_APP_URL,
  marketingUrl: string = CONFIGURED_MARKETING_URL
): string | null {
  if (!isAppHost(loc.hostname, appUrl, marketingUrl)) return null;
  if (loc.pathname !== "/") return null;

  if (new URLSearchParams(loc.search).has("code")) {
    return `/login${loc.search}`;
  }

  if (hasToken) {
    return isPlatformUser ? "/platform" : "/dashboard";
  }

  return "/login";
}
