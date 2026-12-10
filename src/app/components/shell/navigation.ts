import type { LucideIcon } from "lucide-react";
import {
  LayoutDashboard,
  MessageSquareText,
  Database,
  BarChart3,
  ShieldCheck,
  Code2,
  Settings,
} from "lucide-react";

/**
 * Calm Cosmic information architecture: seven hubs in the sidebar, each with
 * tabs that link to the existing /dashboard/* routes. URLs are unchanged, so
 * bookmarks and deep links keep working. This file is the single source for
 * the sidebar, the hub tab bar, the breadcrumb, the tab title and the ⌘K
 * palette.
 */

export interface HubTab {
  label: string;
  /** Canonical route for the tab. */
  href: string;
  /** Extra paths (exact or prefix patterns) that also activate this tab. */
  matches?: RegExp[];
  /** Words for the ⌘K palette. */
  keywords?: string;
}

export interface Hub {
  key: "overview" | "ask" | "data" | "insights" | "quality" | "deploy" | "settings";
  label: string;
  icon: LucideIcon;
  /** Shown under the hub title in PageHeader when a page does not pass one. */
  description: string;
  tabs: HubTab[];
}

/** localStorage key holding the last database whose schema map was opened. */
export const LAST_ERD_DB_KEY = "dataspeak_last_erd_db";

export const SCHEMA_MAP_FALLBACK_HREF = "/dashboard/databases";

export const HUBS: Hub[] = [
  {
    key: "overview",
    label: "Overview",
    icon: LayoutDashboard,
    description: "Here’s what’s happening across your data today.",
    tabs: [{ label: "Overview", href: "/dashboard" }],
  },
  {
    key: "ask",
    label: "Ask AI",
    icon: MessageSquareText,
    description: "Plain-language questions across your databases and documents, with every step shown.",
    tabs: [{ label: "Ask AI", href: "/dashboard/chat", keywords: "chat assistant conversation" }],
  },
  {
    key: "data",
    label: "Data sources",
    icon: Database,
    description: "Every database, store and document set DataSpeakAI can answer from.",
    tabs: [
      { label: "Databases", href: "/dashboard/databases", keywords: "connections postgres mysql sqlite mongodb shopify" },
      { label: "Schema map", href: SCHEMA_MAP_FALLBACK_HREF, matches: [/^\/dashboard\/databases\/[^/]+\/erd$/], keywords: "erd tables relationships" },
      {
        label: "Knowledge base",
        href: "/dashboard/knowledge-base",
        matches: [/^\/dashboard\/knowledge$/, /^\/dashboard\/upload-documents$/],
        keywords: "documents upload pdf rag knowledge gaps",
      },
      { label: "Business glossary", href: "/dashboard/glossary", keywords: "terms kpi definitions" },
      { label: "Governed joins", href: "/dashboard/joins", keywords: "join policies" },
    ],
  },
  {
    key: "insights",
    label: "Insights",
    icon: BarChart3,
    description: "Dashboards, file analytics and AI findings from your connected data.",
    tabs: [
      { label: "DB insights", href: "/dashboard/insights", keywords: "business dashboard kpis" },
      { label: "CSV analytics", href: "/dashboard/csv-analytics", keywords: "excel spreadsheet automl" },
      { label: "AI insights", href: "/dashboard/ai-insights", keywords: "anomalies trends" },
      { label: "Saved analyses", href: "/dashboard/analyses", keywords: "schedules reports" },
    ],
  },
  {
    key: "quality",
    label: "Quality & alerts",
    icon: ShieldCheck,
    description: "Alerts, data monitoring, evidence and answer quality in one place.",
    tabs: [
      { label: "Alerts", href: "/dashboard/alerts", keywords: "kpi rules notifications" },
      { label: "Data monitoring", href: "/dashboard/monitoring", keywords: "schema drift quality" },
      { label: "Evidence explorer", href: "/dashboard/evidence", keywords: "citations sql evidence" },
      { label: "Feedback & eval", href: "/dashboard/feedback", keywords: "ratings evaluation" },
    ],
  },
  {
    key: "deploy",
    label: "Deploy",
    icon: Code2,
    description: "Put DataSpeakAI on your website, in your apps and on the phone.",
    tabs: [
      { label: "Chatbot widget", href: "/dashboard/chatbot", matches: [/^\/dashboard\/widget$/], keywords: "embed website" },
      { label: "API keys", href: "/dashboard/api-keys", keywords: "publishable secret" },
      { label: "AI credentials", href: "/dashboard/ai-credentials", keywords: "byok gemini groq model keys" },
      { label: "Voice support", href: "/dashboard/voice-support", keywords: "calls escalations" },
    ],
  },
  {
    key: "settings",
    label: "Settings",
    icon: Settings,
    description: "Your workspace, members, identity, usage and audit trail.",
    tabs: [
      { label: "Workspace", href: "/dashboard/settings", keywords: "profile team members password" },
      { label: "Identity & SSO", href: "/dashboard/enterprise-identity", keywords: "oidc scim sso audit" },
      { label: "Usage", href: "/dashboard/usage", keywords: "quota tokens" },
      { label: "Billing", href: "/dashboard/billing", keywords: "plan invoices budgets stripe" },
      { label: "Logs & audit", href: "/dashboard/logs", keywords: "query logs history" },
    ],
  },
];

function normalize(pathname: string): string {
  const clean = pathname.replace(/\/+$/, "");
  return clean === "" ? "/" : clean;
}

function tabMatches(tab: HubTab, path: string): boolean {
  if (tab.href === path) return true;
  return (tab.matches ?? []).some((re) => re.test(path));
}

export interface ActiveNav {
  hub: Hub;
  tab: HubTab;
}

/** The hub and tab a dashboard path belongs to (falls back to Overview). */
export function findActiveNav(pathname: string): ActiveNav {
  const path = normalize(pathname);
  for (const hub of HUBS) {
    for (const tab of hub.tabs) {
      // The schema-map fallback href is the databases page; match it by pattern only.
      if (tab.label === "Schema map" && path === SCHEMA_MAP_FALLBACK_HREF) continue;
      if (tabMatches(tab, path)) return { hub, tab };
    }
  }
  return { hub: HUBS[0], tab: HUBS[0].tabs[0] };
}

/** Where the Schema map tab should go: the last opened database, if any. */
export function schemaMapHref(): string {
  try {
    const id = localStorage.getItem(LAST_ERD_DB_KEY);
    if (id && /^\d+$/.test(id)) return `/dashboard/databases/${id}/erd`;
  } catch {
    /* storage unavailable */
  }
  return SCHEMA_MAP_FALLBACK_HREF;
}

export function resolveTabHref(tab: HubTab): string {
  return tab.label === "Schema map" ? schemaMapHref() : tab.href;
}
