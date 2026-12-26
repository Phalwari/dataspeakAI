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
  Megaphone,
  RefreshCw,
  UserPlus,
} from "lucide-react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import { usePlatformContext } from "../../components/PlatformLayout";
import { isPlatformSuperadmin } from "../../utils/permissions";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import {
  MIN_REASON_LENGTH,
  apiErrorMessage,
  formatNumber,
  type PlatformAnnouncement,
  type PlatformOverview,
} from "../admin/adminConsole";

function authHeaders(): HeadersInit {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function PlatformOverviewPage() {
  const { platformUser } = usePlatformContext();
  const canSuperadmin = isPlatformSuperadmin(platformUser);

  const [overview, setOverview] = useState<PlatformOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [announcements, setAnnouncements] = useState<PlatformAnnouncement[]>([]);
  const [annTitle, setAnnTitle] = useState("");
  const [annMessage, setAnnMessage] = useState("");
  const [annSeverity, setAnnSeverity] = useState<"info" | "warning" | "maintenance">("info");
  const [annReason, setAnnReason] = useState("");
  const [annSubmitting, setAnnSubmitting] = useState(false);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [overviewRes, annRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/admin/overview`, { headers: authHeaders() }),
        fetch(`${API_BASE_URL}/api/admin/announcements`, { headers: authHeaders() }),
      ]);
      const body = await overviewRes.json().catch(() => null);
      if (!overviewRes.ok) {
        const msg = apiErrorMessage(body, "Failed to load platform overview");
        setError(msg);
        toast.error(msg);
        return;
      }
      setOverview(body as PlatformOverview);
      if (annRes.ok) {
        const annBody = await annRes.json().catch(() => []);
        setAnnouncements(Array.isArray(annBody) ? (annBody as PlatformAnnouncement[]) : []);
      }
    } catch {
      const msg = "Network error while loading platform overview";
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  }, []);

  const handleCreateAnnouncement = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!annTitle.trim() || !annMessage.trim() || annReason.trim().length < MIN_REASON_LENGTH) return;
    setAnnSubmitting(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/announcements`, {
        method: "POST",
        headers: { ...authHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({
          title: annTitle.trim(),
          message: annMessage.trim(),
          severity: annSeverity,
          is_active: true,
          reason: annReason.trim(),
        }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        toast.error(apiErrorMessage(body, "Failed to publish announcement"));
        return;
      }
      toast.success("Announcement published");
      setAnnTitle("");
      setAnnMessage("");
      setAnnSeverity("info");
      setAnnReason("");
      setAnnouncements((prev) => [body as PlatformAnnouncement, ...prev]);
    } catch {
      toast.error("Network error while publishing announcement");
    } finally {
      setAnnSubmitting(false);
    }
  };

  const handleToggleAnnouncement = async (item: PlatformAnnouncement) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/announcements/${item.id}`, {
        method: "PATCH",
        headers: { ...authHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({
          is_active: !item.is_active,
          reason: item.is_active ? "Deactivated from overview" : "Reactivated from overview",
        }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        toast.error(apiErrorMessage(body, "Failed to update announcement"));
        return;
      }
      setAnnouncements((prev) =>
        prev.map((a) => (a.id === item.id ? (body as PlatformAnnouncement) : a))
      );
      toast.success(item.is_active ? "Announcement deactivated" : "Announcement activated");
    } catch {
      toast.error("Network error while updating announcement");
    }
  };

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

      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <div className="flex items-center gap-2">
            <Megaphone className="h-4 w-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-base font-semibold">Platform Announcements</CardTitle>
          </div>
          <span className="text-xs text-muted-foreground">
            Shown as a top banner across tenant dashboards
          </span>
        </CardHeader>
        <CardContent className="space-y-4">
          {canSuperadmin && (
            <form onSubmit={handleCreateAnnouncement} className="grid gap-3 rounded-lg border border-border bg-muted/20 p-3 md:grid-cols-2">
              <Input
                value={annTitle}
                onChange={(e) => setAnnTitle(e.target.value)}
                placeholder="Banner title (e.g. Scheduled maintenance)"
                aria-label="Announcement title"
              />
              <select
                value={annSeverity}
                onChange={(e) => setAnnSeverity(e.target.value as "info" | "warning" | "maintenance")}
                aria-label="Announcement severity"
                className="h-9 rounded-md border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <option value="info">Info (dismissible)</option>
                <option value="warning">Warning (dismissible)</option>
                <option value="maintenance">Maintenance (persistent)</option>
              </select>
              <Input
                value={annMessage}
                onChange={(e) => setAnnMessage(e.target.value)}
                placeholder="Message shown to tenant users…"
                aria-label="Announcement message"
                className="md:col-span-2"
              />
              <Input
                value={annReason}
                onChange={(e) => setAnnReason(e.target.value)}
                placeholder="Audit reason (min 3 chars)"
                aria-label="Announcement reason"
              />
              <div className="flex justify-end">
                <Button
                  type="submit"
                  size="sm"
                  disabled={
                    annSubmitting ||
                    !annTitle.trim() ||
                    !annMessage.trim() ||
                    annReason.trim().length < MIN_REASON_LENGTH
                  }
                >
                  {annSubmitting ? "Publishing…" : "Publish banner"}
                </Button>
              </div>
            </form>
          )}

          {announcements.length === 0 ? (
            <p className="text-xs text-muted-foreground">No announcements published yet.</p>
          ) : (
            <div className="divide-y divide-border rounded-lg border border-border">
              {announcements.map((item) => (
                <div key={item.id} className="flex flex-wrap items-center justify-between gap-3 p-3">
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-foreground">{item.title}</span>
                      <Badge
                        variant={item.severity === "maintenance" ? "destructive" : "secondary"}
                        className="text-xs capitalize"
                      >
                        {item.severity}
                      </Badge>
                      {!item.is_active && (
                        <Badge variant="outline" className="text-xs">
                          Inactive
                        </Badge>
                      )}
                    </div>
                    <p className="text-xs text-muted-foreground">{item.message}</p>
                  </div>
                  {canSuperadmin && (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => void handleToggleAnnouncement(item)}
                    >
                      {item.is_active ? "Deactivate" : "Activate"}
                    </Button>
                  )}
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
