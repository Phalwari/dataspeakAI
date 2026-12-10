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
  Key,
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

export interface NavItem {
  name: string;
  href: string;
  icon: LucideIcon;
}

export interface NavSection {
  title: string;
  items: NavItem[];
}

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
      { name: "API Keys", href: "/dashboard/api-keys", icon: Key },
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
