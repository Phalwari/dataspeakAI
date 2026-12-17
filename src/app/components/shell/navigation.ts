import {
  Activity,
  Bell,
  BookMarked,
  BookOpen,
  BookmarkCheck,
  ClipboardCheck,
  CreditCard,
  Database,
  FileSpreadsheet,
  FileText,
  Gauge,
  GitMerge,
  KeyRound,
  LayoutDashboard,
  Lightbulb,
  MessageSquare,
  MessageSquareCode,
  PhoneCall,
  Settings,
  ShieldCheck,
  Sparkles,
  type LucideIcon,
} from "lucide-react";

export type NavMode = "focused" | "all";

export interface NavItem {
  name: string;
  href: string;
  icon: LucideIcon;
}

export interface NavSection {
  title: string;
  items: NavItem[];
}

/**
 * Core 8 workflow destinations shown in the default "Focused" sidebar mode,
 * mapping 1-to-1 to the 5-step Guided System Walkthrough.
 * All 22 items remain 100% accessible via "All Features (22)", Cmd+K, sub-nav pills, and direct URLs.
 */
export const CORE_NAV_HREFS = [
  "/dashboard",
  "/dashboard/chat",
  "/dashboard/databases",
  "/dashboard/knowledge-base",
  "/dashboard/insights",
  "/dashboard/csv-analytics",
  "/dashboard/chatbot",
  "/dashboard/billing",
] as const;

const CORE_NAV_SET = new Set<string>(CORE_NAV_HREFS);

/** The dashboard sidebar: every workspace page, grouped as before the redesign. */
export const navigationGroups: NavSection[] = [
  {
    title: "Workspace",
    items: [
      { name: "Overview", href: "/dashboard", icon: LayoutDashboard },
      { name: "AI Assistant", href: "/dashboard/chat", icon: MessageSquare },
    ],
  },
  {
    title: "Data Sources",
    items: [
      { name: "Databases", href: "/dashboard/databases", icon: Database },
      { name: "Knowledge Base", href: "/dashboard/knowledge-base", icon: BookOpen },
      { name: "Business Glossary", href: "/dashboard/glossary", icon: BookMarked },
      { name: "Governed Joins", href: "/dashboard/joins", icon: GitMerge },
    ],
  },
  {
    title: "Insights",
    items: [
      { name: "DB Insights", href: "/dashboard/insights", icon: Sparkles },
      { name: "CSV Analytics", href: "/dashboard/csv-analytics", icon: FileSpreadsheet },
      { name: "AI Insights", href: "/dashboard/ai-insights", icon: Lightbulb },
      { name: "Saved Analyses", href: "/dashboard/analyses", icon: BookmarkCheck },
    ],
  },
  {
    title: "Quality & Ops",
    items: [
      { name: "Evidence Explorer", href: "/dashboard/evidence", icon: ShieldCheck },
      { name: "Feedback & Eval", href: "/dashboard/feedback", icon: ClipboardCheck },
      { name: "Alerts", href: "/dashboard/alerts", icon: Bell },
      { name: "Monitoring", href: "/dashboard/monitoring", icon: Gauge },
    ],
  },
  {
    title: "Platform",
    items: [
      { name: "Chatbot Widget", href: "/dashboard/chatbot", icon: MessageSquareCode },
      { name: "Voice Support", href: "/dashboard/voice-support", icon: PhoneCall },
      { name: "AI Credentials", href: "/dashboard/ai-credentials", icon: Sparkles },
    ],
  },
  {
    title: "System",
    items: [
      { name: "Usage", href: "/dashboard/usage", icon: Activity },
      { name: "Logs", href: "/dashboard/logs", icon: FileText },
      { name: "Identity & Audit", href: "/dashboard/enterprise-identity", icon: KeyRound },
      { name: "Billing & Budgets", href: "/dashboard/billing", icon: CreditCard },
      { name: "Settings", href: "/dashboard/settings", icon: Settings },
    ],
  },
];

/**
 * Returns sidebar groups filtered by workspace mode ("focused" = Core 8, "all" = all 22 items).
 * When in "focused" mode, also retains the active route item if the user navigated to a non-core route
 * so sidebar selection context is never lost.
 */
export function getVisibleNavigationGroups(
  mode: NavMode,
  activePathname?: string,
): NavSection[] {
  if (mode === "all") {
    return navigationGroups;
  }
  const cleanPath = (activePathname || "").replace(/\/$/, "");
  return navigationGroups
    .map((group) => ({
      title: group.title,
      items: group.items.filter(
        (item) => CORE_NAV_SET.has(item.href) || (cleanPath !== "" && item.href === cleanPath),
      ),
    }))
    .filter((group) => group.items.length > 0);
}

/** Breadcrumb for a dashboard path: the sidebar group and page name. */
export function findBreadcrumb(pathname: string): { section: string; page: string } {
  const clean = pathname.replace(/\/$/, "");
  if (clean.endsWith("/erd")) return { section: "Data Sources", page: "Schema ERD" };
  if (clean === "/dashboard/upload-documents") return { section: "Data Sources", page: "Upload Documents" };
  for (const group of navigationGroups) {
    for (const item of group.items) {
      if (item.href === clean) return { section: group.title, page: item.name };
    }
  }
  return { section: "Workspace", page: "Overview" };
}
