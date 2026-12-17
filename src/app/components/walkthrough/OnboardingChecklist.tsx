import { useState } from "react";
import { Link } from "react-router";
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Circle,
  Compass,
  CreditCard,
  Database,
  MessageSquare,
  MessageSquareCode,
  RotateCcw,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { Button } from "../ui/button";
import { cn } from "../ui/utils";

const CHECKLIST_COLLAPSED_KEY = "dataspeak_checklist_collapsed";

export interface OnboardingChecklistProps {
  subscriptionPlan?: string | null;
  connectedDatabases: number;
  datasetCount: number;
  uploadedDocuments: number;
  totalQueries: number;
  widgetKeyCount: number;
  walkthroughCompletedAt?: string | null;
  onStartWalkthrough: () => void;
}

export function OnboardingChecklist({
  subscriptionPlan,
  connectedDatabases,
  datasetCount,
  uploadedDocuments,
  totalQueries,
  widgetKeyCount,
  walkthroughCompletedAt,
  onStartWalkthrough,
}: OnboardingChecklistProps) {
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(CHECKLIST_COLLAPSED_KEY) === "true";
    } catch {
      return false;
    }
  });

  const toggleCollapsed = () => {
    const next = !collapsed;
    setCollapsed(next);
    try {
      localStorage.setItem(CHECKLIST_COLLAPSED_KEY, String(next));
    } catch {
      // Ignore storage errors
    }
  };

  const hasPlan = Boolean(subscriptionPlan && subscriptionPlan.trim() !== "");
  const hasDataSource = connectedDatabases + datasetCount + uploadedDocuments > 0;
  const hasQuery = totalQueries > 0;
  const hasWidget = widgetKeyCount > 0;

  const items = [
    {
      id: "plan",
      label: "Active Plan & Quotas",
      detail: hasPlan ? `Current plan: ${subscriptionPlan}` : "Select or verify your workspace plan",
      done: hasPlan,
      href: "/dashboard/billing",
      cta: "Manage Billing",
      icon: CreditCard,
    },
    {
      id: "source",
      label: "Connect DB, CSV, or PDF",
      detail: hasDataSource
        ? `${connectedDatabases} DB · ${datasetCount} CSV · ${uploadedDocuments} Docs`
        : "Connect a SQL database or upload a CSV / PDF",
      done: hasDataSource,
      href: "/dashboard/databases",
      cta: "Connect Source",
      icon: Database,
    },
    {
      id: "query",
      label: "Run First AI Query",
      detail: hasQuery
        ? `${totalQueries.toLocaleString()} queries executed`
        : "Ask a natural-language question in AI Assistant",
      done: hasQuery,
      href: "/dashboard/chat",
      cta: "Ask Assistant",
      icon: MessageSquare,
    },
    {
      id: "widget",
      label: "Deploy Chatbot Widget Key",
      detail: hasWidget
        ? `${widgetKeyCount} active widget key${widgetKeyCount === 1 ? "" : "s"}`
        : "Create an origin-checked publishable widget key",
      done: hasWidget,
      href: "/dashboard/chatbot",
      cta: "Configure Widget",
      icon: MessageSquareCode,
    },
  ];

  const completedCount = items.filter((item) => item.done).length;
  const progressPct = Math.round((completedCount / items.length) * 100);

  return (
    <Card className="border-border bg-card shadow-xs" data-testid="onboarding-checklist">
      <CardHeader className="pb-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <CardTitle className="text-base font-semibold text-foreground">
                Workspace Onboarding Checklist
              </CardTitle>
              <span className="inline-flex items-center rounded-full border border-border bg-muted px-2.5 py-0.5 text-xs font-medium text-foreground tabular-nums">
                {completedCount} / {items.length} completed
              </span>
            </div>
            <p className="text-xs text-muted-foreground m-0">
              Follow the end-to-end DataSpeakAI lifecycle from billing and data sources to grounded chat and widget deployment.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Button
              type="button"
              size="sm"
              onClick={onStartWalkthrough}
              className="gap-1.5"
            >
              {walkthroughCompletedAt ? (
                <>
                  <RotateCcw className="w-3.5 h-3.5" />
                  Replay Walkthrough
                </>
              ) : (
                <>
                  <Compass className="w-3.5 h-3.5" />
                  Start System Walkthrough
                </>
              )}
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label={collapsed ? "Expand checklist" : "Collapse checklist"}
              aria-expanded={!collapsed}
              onClick={toggleCollapsed}
              className="h-8 w-8 text-muted-foreground"
            >
              {collapsed ? <ChevronDown className="w-4 h-4" /> : <ChevronUp className="w-4 h-4" />}
            </Button>
          </div>
        </div>

        <div
          aria-hidden="true"
          className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-muted"
        >
          <div
            className="h-full rounded-full bg-primary transition-[width] duration-300"
            style={{ width: `${progressPct}%` }}
          />
        </div>
      </CardHeader>

      {!collapsed && (
        <CardContent className="pt-0">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
            {items.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.id}
                  className={cn(
                    "flex flex-col justify-between gap-3 rounded-xl border p-3.5 transition-colors",
                    item.done
                      ? "border-emerald-500/25 bg-emerald-500/5"
                      : "border-border bg-muted/30",
                  )}
                >
                  <div className="flex items-start gap-2.5">
                    {item.done ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0 mt-0.5" />
                    ) : (
                      <Circle className="w-4 h-4 text-muted-foreground shrink-0 mt-0.5" />
                    )}
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 text-sm font-medium text-foreground">
                        <Icon className="w-3.5 h-3.5 text-primary shrink-0" />
                        <span className="truncate">{item.label}</span>
                      </div>
                      <p className="mt-1 text-xs text-muted-foreground m-0 tabular-nums">
                        {item.detail}
                      </p>
                    </div>
                  </div>
                  <div className="flex justify-end">
                    <Button asChild variant="outline" size="sm" className="h-7 text-xs">
                      <Link to={item.href}>{item.cta}</Link>
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        </CardContent>
      )}
    </Card>
  );
}
