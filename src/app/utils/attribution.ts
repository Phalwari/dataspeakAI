import { API_BASE_URL } from "../config/api";

export interface AttributionPayload {
  utm_source?: string;
  utm_medium?: string;
  utm_campaign?: string;
  utm_content?: string;
  utm_term?: string;
  referrer_host?: string;
  landing_path?: string;
}

interface StoredAttribution extends AttributionPayload {
  captured_at: string;
}

export const ATTRIBUTION_STORAGE_KEY = "dataspeak_first_touch_v1";
const ATTRIBUTION_TTL_MS = 30 * 24 * 60 * 60 * 1000;
const SELF_HOSTS = new Set(["dataspeak.live", "app.dataspeak.live", "localhost", "127.0.0.1"]);

const PARAM_MAP: ReadonlyArray<readonly [keyof AttributionPayload, string]> = [
  ["utm_source", "utm_source"],
  ["utm_medium", "utm_medium"],
  ["utm_campaign", "utm_campaign"],
  ["utm_content", "utm_content"],
  ["utm_term", "utm_term"],
  ["referrer_host", "ds_ref"],
  ["landing_path", "ds_lp"],
];

function cleanStr(val: string | null | undefined, maxLen: number): string | undefined {
  if (!val) return undefined;
  const trimmed = val.trim();
  return trimmed ? trimmed.slice(0, maxLen) : undefined;
}

function normalizePath(rawPath: string | null | undefined): string {
  const base = (rawPath || "/").split("?", 1)[0].split("#", 1)[0].trim();
  if (!base) return "/";
  return (base.startsWith("/") ? base : `/${base}`).slice(0, 255);
}

function sanitizeReferrerHost(rawReferrer: string | null | undefined): string | undefined {
  if (!rawReferrer) return undefined;
  const raw = rawReferrer.trim();
  if (!raw) return undefined;
  const candidate = raw.includes("://") ? raw : `https://${raw}`;
  try {
    let host = new URL(candidate).hostname.toLowerCase();
    if (host.startsWith("www.")) host = host.slice(4);
    if (!host || SELF_HOSTS.has(host) || host.endsWith(".dataspeak.live")) {
      return undefined;
    }
    return host.slice(0, 255);
  } catch {
    return undefined;
  }
}

function readStorage(): Storage | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage;
  } catch {
    try {
      return window.sessionStorage;
    } catch {
      return null;
    }
  }
}

function stripMeta(stored: StoredAttribution): AttributionPayload {
  const out: AttributionPayload = {};
  for (const [key] of PARAM_MAP) {
    const value = stored[key];
    if (value) out[key] = value;
  }
  return out;
}

export function getStoredFirstTouch(): AttributionPayload | null {
  const storage = readStorage();
  if (!storage) return null;
  try {
    const raw = storage.getItem(ATTRIBUTION_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StoredAttribution;
    const capturedMs = parsed?.captured_at ? Date.parse(parsed.captured_at) : NaN;
    if (!Number.isFinite(capturedMs) || Date.now() - capturedMs > ATTRIBUTION_TTL_MS) {
      storage.removeItem(ATTRIBUTION_STORAGE_KEY);
      return null;
    }
    const cleaned = stripMeta(parsed);
    return Object.keys(cleaned).length > 0 ? cleaned : null;
  } catch {
    return null;
  }
}

export function captureFirstTouchFromWindow(): AttributionPayload | null {
  if (typeof window === "undefined") return null;
  const storage = readStorage();
  const params = new URLSearchParams(window.location.search);
  const existing = getStoredFirstTouch();
  const freshUtmSource = cleanStr(params.get("utm_source"), 120);

  if (existing && !freshUtmSource) {
    return existing;
  }

  const forwardedRef = sanitizeReferrerHost(params.get("ds_ref"));
  const docRef = typeof document !== "undefined" ? sanitizeReferrerHost(document.referrer) : undefined;
  const referrerHost = forwardedRef ?? docRef;
  const landingPath = normalizePath(params.get("ds_lp") || window.location.pathname);

  const payload: AttributionPayload = {};
  const utmSource = freshUtmSource;
  const utmMedium = cleanStr(params.get("utm_medium"), 120);
  const utmCampaign = cleanStr(params.get("utm_campaign"), 160);
  const utmContent = cleanStr(params.get("utm_content"), 160);
  const utmTerm = cleanStr(params.get("utm_term"), 160);

  if (utmSource) payload.utm_source = utmSource;
  if (utmMedium) payload.utm_medium = utmMedium;
  if (utmCampaign) payload.utm_campaign = utmCampaign;
  if (utmContent) payload.utm_content = utmContent;
  if (utmTerm) payload.utm_term = utmTerm;
  if (referrerHost) payload.referrer_host = referrerHost;
  payload.landing_path = landingPath;

  const toStore: StoredAttribution = {
    ...payload,
    captured_at: new Date().toISOString(),
  };

  if (storage) {
    try {
      storage.setItem(ATTRIBUTION_STORAGE_KEY, JSON.stringify(toStore));
    } catch {
      // Ignore storage quota/privacy mode failures.
    }
  }
  return payload;
}

function peekWindowAttribution(): AttributionPayload | null {
  if (typeof window === "undefined") return null;
  const params = new URLSearchParams(window.location.search);
  const utmSource = cleanStr(params.get("utm_source"), 120);
  const utmMedium = cleanStr(params.get("utm_medium"), 120);
  const utmCampaign = cleanStr(params.get("utm_campaign"), 160);
  const utmContent = cleanStr(params.get("utm_content"), 160);
  const utmTerm = cleanStr(params.get("utm_term"), 160);
  const forwardedRef = sanitizeReferrerHost(params.get("ds_ref"));
  const docRef = typeof document !== "undefined" ? sanitizeReferrerHost(document.referrer) : undefined;
  const referrerHost = forwardedRef ?? docRef;
  const explicitLp = cleanStr(params.get("ds_lp"), 255);

  const hasSignal = Boolean(
    utmSource || utmMedium || utmCampaign || utmContent || utmTerm || referrerHost || explicitLp
  );
  if (!hasSignal) return null;

  const payload: AttributionPayload = {};
  if (utmSource) payload.utm_source = utmSource;
  if (utmMedium) payload.utm_medium = utmMedium;
  if (utmCampaign) payload.utm_campaign = utmCampaign;
  if (utmContent) payload.utm_content = utmContent;
  if (utmTerm) payload.utm_term = utmTerm;
  if (referrerHost) payload.referrer_host = referrerHost;
  payload.landing_path = normalizePath(explicitLp || window.location.pathname);
  return payload;
}

export function appendAttributionParams(url: string): string {
  const live = peekWindowAttribution();
  const stored = getStoredFirstTouch();
  const effective = live?.utm_source ? live : (stored ?? live);
  if (!effective) return url;
  try {
    const isAbsolute = /^https?:\/\//i.test(url);
    const parsed = new URL(url, isAbsolute ? undefined : "https://placeholder.local");
    for (const [field, paramName] of PARAM_MAP) {
      const value = effective[field];
      if (value && !parsed.searchParams.has(paramName)) {
        parsed.searchParams.set(paramName, value);
      }
    }
    return isAbsolute ? parsed.toString() : `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return url;
  }
}

export function trackMarketingEvent(
  eventType: "pageview" | "tool_run" | "cta_click",
  metadata?: Record<string, string | number | boolean>
): void {
  if (typeof window === "undefined" || typeof fetch === "undefined") return;
  const attribution = getStoredFirstTouch();
  const body = {
    event_type: eventType,
    path: normalizePath(window.location.pathname),
    utm_source: attribution?.utm_source,
    utm_medium: attribution?.utm_medium,
    utm_campaign: attribution?.utm_campaign,
    utm_content: attribution?.utm_content,
    utm_term: attribution?.utm_term,
    referrer: attribution?.referrer_host ?? (typeof document !== "undefined" ? document.referrer : undefined),
    metadata,
  };
  try {
    const maybePromise = fetch(`${API_BASE_URL}/api/public/telemetry/event`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      keepalive: true,
    });
    if (maybePromise && typeof maybePromise.catch === "function") {
      void maybePromise.catch(() => {});
    }
  } catch {
    // Silent fail-open telemetry.
  }
}

export function maybeInjectCloudflareBeacon(): void {
  if (typeof window === "undefined" || typeof document === "undefined") return;
  const env = (import.meta as { env?: Record<string, string | undefined> }).env;
  const token = (env?.VITE_CF_BEACON_TOKEN ?? "").trim();
  if (!token) return;
  if (document.querySelector("script[data-cf-beacon]")) return;
  const script = document.createElement("script");
  script.defer = true;
  script.src = "https://static.cloudflareinsights.com/beacon.min.js";
  script.setAttribute("data-cf-beacon", JSON.stringify({ token }));
  document.head.appendChild(script);
}
