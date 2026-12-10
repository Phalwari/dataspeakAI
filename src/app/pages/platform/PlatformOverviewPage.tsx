import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import {
  AlertTriangle,
  ArrowRight,
  Ban,
  Building2,
  CreditCard,
  Gauge,
  Layers,
  Loader2,
  RefreshCw,
  UserPlus,
} from "lucide-react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { apiErrorMessage, formatNumber, type PlatformOverview } from "../admin/adminConsole";

function authHeaders(): HeadersInit {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function PlatformOverviewPage() {
  const [overview, setOverview] = useState<PlatformOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/overview`, { headers: authHeaders() });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        const msg = apiErrorMessage(body, "Failed to load platform overview");
        setError(msg);
        toast.error(msg);
        return;
      }
      setOverview(body as PlatformOverview);
    } catch {
      const msg = "Network error while loading platform overview";
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const cards = overview
    ? [
        {
          key: "tenants",
          title: "Tenants",
          value: formatNumber(overview.tenants.total),
          subtitle: `${formatNumber(overview.tenants.active)} active · ${formatNumber(overview.tenants.trialing)} trialing · ${formatNumber(overview.tenants.suspended)} suspended`,
          to: "/platform/tenants",
          linkLabel: "View all",
          icon: Building2,
          tone: "text-primary bg-accent",
        },
        {
          key: "capabilities",
          title: "Capabilities enabled",
          value: formatNumber(overview.capabilities.total_enabled),
          subtitle: `${formatNumber(overview.capabilities.databases)} DBs · ${formatNumber(overview.capabilities.widgets)} widgets · ${formatNumber(overview.capabilities.voice_configs)} voice · ${formatNumber(overview.capabilities.connectors)} connectors`,
          to: "/platform/tenants",
          linkLabel: "View",
          icon: Layers,
          tone: "text-primary bg-accent",
        },
        {
          key: "new_this_month",
          title: "New this month",
          value: formatNumber(overview.new_this_month.count),
          subtitle: "Organizations created in the current calendar month",
          to: "/platform/tenants",
          linkLabel: "View",
          icon: UserPlus,
          tone: "text-primary bg-accent",
        },
        {
          key: "billing_attention",
          title: "Billing attention in 30d",
          value: formatNumber(overview.billing_attention_30d.count),
          subtitle: "Past due, unpaid, or period ending within 30 days",
          to: "/platform/tenants?filter=billing_attention",
          linkLabel: "View",
          icon: CreditCard,
          tone: "text-amber-600 dark:text-amber-400 bg-amber-500/10",
        },
        {
          key: "near_quota",
          title: "Near quota limit",
          value: formatNumber(overview.near_quota_limit.count),
          subtitle: "Tenants at or above 90% of monthly quota",
          to: "/platform/tenants?filter=near_limit",
          linkLabel: "View",
          icon: Gauge,
          tone: "text-amber-600 dark:text-amber-400 bg-amber-500/10",
        },
        {
          key: "operational_alerts",
          title: "Operational health alerts",
          value: formatNumber(overview.operational_alerts.total),
          subtitle: `${formatNumber(overview.operational_alerts.llm_keys_in_cooldown)} LLM keys in cooldown · ${formatNumber(overview.operational_alerts.failed_connector_syncs)} failed syncs`,
          to: "/platform/telemetry",
          linkLabel: "View",
          icon: AlertTriangle,
          tone: "text-destructive bg-destructive/10",
        },
        {
          key: "suspended_cancelled",
          title: "Suspended & cancelled",
          value: formatNumber(overview.suspended_or_cancelled.total),
          subtitle: `${formatNumber(overview.suspended_or_cancelled.suspended)} suspended · ${formatNumber(overview.suspended_or_cancelled.cancelled)} cancelled`,
          to: "/platform/tenants?filter=suspended_cancelled",
          linkLabel: "View",
          icon: Ban,
          tone: "text-destructive bg-destructive/10",
        },
      ]
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">Overview</h1>
          <p className="text-sm text-muted-foreground">Every organization on DataSpeak at a glance.</p>
        </div>
        <Button variant="outline" size="sm" onClick={loadOverview} disabled={loading} className="gap-1.5">
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </Button>
      </div>

      {loading && !overview ? (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-border bg-card py-16 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading platform overview…
        </div>
      ) : error && !overview ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center gap-3 py-12 text-center">
            <p className="text-sm font-medium text-destructive">{error}</p>
            <Button variant="outline" size="sm" onClick={loadOverview}>
              Try again
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {cards.map((card) => {
            const Icon = card.icon;
            return (
              <Card key={card.key} className="flex flex-col justify-between transition-colors hover:border-primary/40">
                <CardHeader className="flex flex-row items-start justify-between space-y-0 pb-2">
                  <CardTitle className="text-sm font-medium text-muted-foreground">{card.title}</CardTitle>
                  <div className={`flex h-9 w-9 items-center justify-center rounded-lg ${card.tone}`}>
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </div>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div>
                    <p className="text-3xl font-bold tracking-tight text-foreground">{card.value}</p>
                    <p className="mt-1 text-xs text-muted-foreground">{card.subtitle}</p>
                  </div>
                  <div className="pt-1">
                    <Link
                      to={card.to}
                      className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                    >
                      {card.linkLabel}
                      <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </Link>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
