import { useState, useEffect, useCallback } from "react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { StatCard } from "../../components/cosmic";
import { KPI_ART } from "../../utils/sourceLogos";
import { seriesColor, useChartTheme } from "../../utils/chartPalette";
import { HourlyActivityCard } from "./HourlyActivityCard";
import { Button } from "../../components/ui/button";
import { PageHeader, PageShell } from "../../components/shell/PageShell";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../../components/ui/select";
import {
  LineChart,
  Line,
  AreaChart,
  Area,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import {
  Activity,
  TrendingUp,
  Database,
  Zap,
  RefreshCw,
  AlertCircle,
  ShieldCheck,
  Clock,
  Info,
  CheckCircle2,
} from "lucide-react";

export interface UsageDataResponse {
  total_queries: number;
  tokens_used: number;
  token_limit: number;
  available_tokens: number;
  avg_tokens_per_query: number;
  databases_count: number;
  current_cost: string;
  plan?: string;
  measured_tokens?: number;
  estimated_tokens?: number;
  billable_units_used?: number;
  billable_units_limit?: number;
  active_reservations?: number;
  quota_source?: "plan_policy" | "subscription" | "default";
  billing_period?: string;
  has_estimated_legacy_data?: boolean;
  accounting_cutover_at?: string | null;
  usage_data: Array<{ date: string; queries: number; tokens: number }>;
  database_type_data: Array<{ name: string; value: number; color: string }>;
  hourly_data: Array<{ hour: string; queries: number }>;
  /** 24 per-hour counts in UTC (newer backends). */
  hourly_utc?: number[];
}

export interface UsageLedgerEntryOut {
  id: number;
  request_id: string;
  attempt_number: number;
  feature: string;
  billing_period: string;
  provider?: string | null;
  model_name?: string | null;
  provider_input_tokens?: number | null;
  provider_output_tokens?: number | null;
  provider_total_tokens?: number | null;
  is_estimated: boolean;
  billable_units: number;
  operational_cost_usd: number;
  outcome: "completed" | "cancelled" | "failed" | "retry" | string;
  created_at: string;
}

export interface UsageLedgerSummary {
  measured_tokens: number;
  estimated_tokens: number;
  billable_units: number;
  operational_cost_usd: number;
  active_reservations: number;
  cancelled_attempts: number;
  retry_attempts: number;
}

export interface UsageLedgerResponse {
  billing_period: string;
  items: UsageLedgerEntryOut[];
  total: number;
  summary: UsageLedgerSummary;
}

export interface UsagePageProps {
  initialData?: UsageDataResponse | null;
  initialLedger?: UsageLedgerResponse | null;
  initialReconcileForbidden?: boolean;
  skipInitialFetch?: boolean;
}

function getAuthToken(): string | null {
  try {
    return typeof localStorage !== "undefined" ? localStorage.getItem("token") : null;
  } catch {
    return null;
  }
}

function currentMonthPeriod(): string {
  const now = new Date();
  const y = now.getUTCFullYear();
  const m = String(now.getUTCMonth() + 1).padStart(2, "0");
  return `${y}-${m}`;
}

const PERIOD_LABELS: Record<string, string> = {
  "24h": "last 24 hours",
  "7d": "last 7 days",
  "30d": "last 30 days",
  "90d": "last 90 days",
};

export function UsagePage({
  initialData = null,
  initialLedger = null,
  initialReconcileForbidden = false,
  skipInitialFetch = false,
}: UsagePageProps) {
  const [period, setPeriod] = useState<string>("7d");
  const chart = useChartTheme();
  const tooltipStyle = {
    background: chart.tooltipBg,
    border: `1px solid ${chart.tooltipBorder}`,
    borderRadius: 8,
    color: chart.text,
    fontSize: 12,
  };
  const axisTick = { fill: chart.axis, fontSize: 12 };
  const [data, setData] = useState<UsageDataResponse | null>(initialData);
  const [loading, setLoading] = useState(!skipInitialFetch);
  const [error, setError] = useState<string | null>(null);

  // Usage Ledger state
  const [ledgerPeriod, setLedgerPeriod] = useState<string>(
    initialLedger?.billing_period || initialData?.billing_period || currentMonthPeriod()
  );
  const [ledgerStatus, setLedgerStatus] = useState<string>("");
  const [ledgerOffset, setLedgerOffset] = useState<number>(0);
  const [ledger, setLedger] = useState<UsageLedgerResponse | null>(initialLedger);
  const [ledgerLoading, setLedgerLoading] = useState(!skipInitialFetch);
  const [reconciling, setReconciling] = useState(false);
  const [reconcileForbidden, setReconcileForbidden] = useState(initialReconcileForbidden);
  const ledgerLimit = 50;

  const fetchUsage = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const token = getAuthToken();
      const headers = token ? { Authorization: `Bearer ${token}` } : {};
      let res = await fetch(`${API_BASE_URL}/api/usage?period=${period}`, { headers });
      if (res.status === 404) {
        res = await fetch(`${API_BASE_URL}/api/analytics/usage?period=${period}`, { headers });
      }

      if (!res.ok) {
        throw new Error(`Failed to load usage: ${res.statusText}`);
      }

      const json: UsageDataResponse = await res.json();
      setData(json);
      if (json.billing_period) {
        setLedgerPeriod((prev) => prev || json.billing_period || currentMonthPeriod());
      }
    } catch (err: any) {
      console.error("Error fetching usage data:", err);
      setError(err.message || "Failed to load usage data");
      toast.error("Failed to load live usage metrics");
    } finally {
      setLoading(false);
    }
  }, [period]);

  const fetchLedger = useCallback(
    async (offsetOverride?: number) => {
      setLedgerLoading(true);
      try {
        const token = getAuthToken();
        const params = new URLSearchParams();
        if (ledgerPeriod) params.set("period", ledgerPeriod);
        if (ledgerStatus) params.set("status", ledgerStatus);
        params.set("limit", String(ledgerLimit));
        params.set("offset", String(offsetOverride ?? ledgerOffset));

        const res = await fetch(`${API_BASE_URL}/api/usage/ledger?${params.toString()}`, {
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        });

        if (res.ok) {
          setLedger(await res.json());
        } else if (res.status !== 404) {
          const err = await res.json().catch(() => ({}));
          toast.error(err.detail || "Failed to load usage ledger");
        }
      } catch {
        toast.error("Failed to load usage ledger");
      } finally {
        setLedgerLoading(false);
      }
    },
    [ledgerPeriod, ledgerStatus, ledgerOffset]
  );

  useEffect(() => {
    if (skipInitialFetch) return;
    fetchUsage();
  }, [fetchUsage, skipInitialFetch]);

  useEffect(() => {
    if (skipInitialFetch) return;
    fetchLedger();
  }, [fetchLedger, skipInitialFetch]);

  const handleReconcile = async () => {
    setReconciling(true);
    try {
      const token = getAuthToken();
      const res = await fetch(`${API_BASE_URL}/api/usage/reconcile`, {
        method: "POST",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });

      if (res.status === 403) {
        setReconcileForbidden(true);
        toast.error("Tenant Admin permissions are required to reconcile reservations");
        return;
      }

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to reconcile expired reservations");
        return;
      }

      const result = await res.json();
      toast.success(
        `Reconciled: ${result.expired_reservations_released ?? 0} expired reservations released (${
          result.duplicate_callbacks_ignored ?? 0
        } duplicate callbacks ignored)`
      );
      fetchUsage();
      fetchLedger(0);
    } catch {
      toast.error("Failed to reconcile expired reservations");
    } finally {
      setReconciling(false);
    }
  };

  const hasData = (data?.total_queries ?? 0) > 0;
  const tokenUsagePercent = data
    ? Math.min(100, Math.round((data.tokens_used / Math.max(1, data.token_limit)) * 100))
    : 0;

  const billableUsed = data?.billable_units_used ?? 0;
  const billableLimit = data?.billable_units_limit ?? 0;
  const billablePercent =
    billableLimit > 0 ? Math.min(100, Math.round((billableUsed / billableLimit) * 100)) : 0;

  const measuredTokens = data?.measured_tokens ?? ledger?.summary?.measured_tokens ?? 0;
  const estimatedTokens = data?.estimated_tokens ?? ledger?.summary?.estimated_tokens ?? 0;
  const activeReservations =
    data?.active_reservations ?? ledger?.summary?.active_reservations ?? 0;

  const outcomeBadgeClass = (outcome: string) => {
    if (outcome === "completed") return "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300";
    if (outcome === "cancelled") return "bg-muted text-muted-foreground";
    if (outcome === "retry") return "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300";
    return "bg-rose-100 text-rose-800 dark:bg-rose-500/15 dark:text-rose-300";
  };

  return (
    <PageShell className="premium-page premium-usage-page">
      <PageHeader
        title="Usage & Metering"
        subtitle="Monitor API token consumption, reconciled ledger entries, plan quotas, and reservations"
        icon={<Activity className="w-5 h-5" />}
        badge={
          data?.plan ? (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-primary/10 text-primary border border-primary/25">
              <ShieldCheck className="w-3.5 h-3.5" />
              Plan: {data.plan}
              {data.quota_source ? ` (${data.quota_source})` : ""}
            </span>
          ) : undefined
        }
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <Select value={period} onValueChange={setPeriod}>
              <SelectTrigger className="w-[180px] h-9">
                <SelectValue placeholder="Select period" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="24h">Last 24 Hours</SelectItem>
                <SelectItem value="7d">Last 7 Days</SelectItem>
                <SelectItem value="30d">Last 30 Days</SelectItem>
                <SelectItem value="90d">Last 90 Days</SelectItem>
              </SelectContent>
            </Select>

            <Button
              onClick={() => {
                fetchUsage();
                fetchLedger();
              }}
              variant="outline"
              size="sm"
              className="gap-2"
              disabled={loading}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </Button>
          </div>
        }
      />

      {loading ? (
        <div className="space-y-6 animate-pulse">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="kpi-card">
                <div className="flex items-center gap-3">
                  <div className="h-9 w-9 rounded-[10px] bg-muted" />
                  <div className="h-4 w-24 rounded bg-muted" />
                </div>
                <div className="mt-2.5 h-7 w-20 rounded bg-muted" />
              </div>
            ))}
          </div>
          <div className="grid lg:grid-cols-2 gap-6">
            <Card className="h-[360px] bg-muted rounded-xl" />
            <Card className="h-[360px] bg-muted rounded-xl" />
          </div>
        </div>
      ) : error && !data ? (
        <div className="p-8 text-center bg-red-50 dark:bg-destructive/10 rounded-xl border border-red-200 dark:border-destructive/30 space-y-4">
          <AlertCircle className="w-8 h-8 text-red-500 dark:text-red-400 mx-auto" />
          <div className="text-red-700 dark:text-red-300 font-semibold">{error}</div>
          <Button onClick={fetchUsage} variant="outline" size="sm">
            Try Again
          </Button>
        </div>
      ) : (
        <>
          {/* Legacy Estimate Disclosure Banner */}
          {data?.has_estimated_legacy_data && (
            <div
              role="status"
              className="p-4 rounded-xl border border-amber-200 bg-amber-50/90 dark:border-amber-500/40 dark:bg-amber-500/10 flex items-start gap-3"
            >
              <Info className="w-5 h-5 text-amber-700 dark:text-amber-300 shrink-0 mt-0.5" />
              <div className="text-xs text-amber-900 dark:text-amber-200 space-y-1">
                <p className="font-semibold">
                  Includes Estimated / Legacy Usage Data (Prior to Reconciled Ledger Cutover)
                </p>
                <p>
                  Legacy query logs recorded before reconciled provider metering are labeled{" "}
                  <span className="font-semibold">Estimated / Legacy</span> and kept separate from
                  exact <span className="font-semibold">Measured (Provider)</span> token totals.
                  {data.accounting_cutover_at
                    ? ` Cutover: ${new Date(data.accounting_cutover_at).toLocaleString()}.`
                    : ""}
                </p>
              </div>
            </div>
          )}

          {/* Stats Cards */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              logos={[KPI_ART.queries]}
              label="Total Queries"
              value={(data?.total_queries ?? 0).toLocaleString()}
              note={`Processed in the ${PERIOD_LABELS[period] ?? "selected period"}`}
            />
            <StatCard
              logos={[KPI_ART.tokens]}
              label="Tokens Used"
              value={`${((data?.tokens_used ?? 0) / 1000).toFixed(1)}K`}
              note={`Out of ${((data?.token_limit ?? 500000) / 1000).toLocaleString()}K monthly limit · ${tokenUsagePercent}% used`}
            />
            <StatCard
              logos={[KPI_ART.database]}
              label="Databases"
              value={(data?.databases_count ?? 0).toLocaleString()}
              note="Connected data sources"
            />
            <StatCard
              logos={[KPI_ART.cost]}
              label="Estimated Cost"
              value={data?.current_cost || "$29"}
              note={`${data?.plan || "Starter"} · ${data?.billing_period || ledgerPeriod}`}
            />
          </div>

          {/* Atomic Quota Meter & Measured vs Estimated Breakdown */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Card className="lg:col-span-2">
              <CardHeader className="pb-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle className="text-base font-semibold">
                    Monthly Billable Quota &amp; Reservations
                  </CardTitle>
                  <div className="flex items-center gap-2">
                    <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-800">
                      <Clock className="w-3 h-3" />
                      Active Reservations: {activeReservations}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      Period {data?.billing_period || ledgerPeriod}
                    </span>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground">
                      Billable Units Consumed ({data?.plan || "Starter"} Policy)
                    </span>
                    <span className="font-semibold text-foreground tabular-nums">
                      {billableUsed.toLocaleString()} /{" "}
                      {(billableLimit || 500).toLocaleString()} units ({billablePercent}%)
                    </span>
                  </div>
                  <div className="w-full h-2.5 bg-muted rounded-full overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all ${
                        billablePercent >= 90
                          ? "bg-rose-600"
                          : billablePercent >= 75
                          ? "bg-amber-500"
                          : "bg-primary"
                      }`}
                      style={{ width: `${billablePercent}%` }}
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                  <div className="p-3.5 rounded-lg border border-emerald-200 bg-emerald-50/70 dark:bg-emerald-950/30 dark:border-emerald-900">
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-xs font-semibold text-emerald-900 dark:text-emerald-200">
                        Measured (Provider) Tokens
                      </span>
                      <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 font-medium">
                        Measured
                      </span>
                    </div>
                    <p className="text-xl font-bold text-emerald-950 dark:text-emerald-100 tabular-nums">
                      {measuredTokens.toLocaleString()}
                    </p>
                    <p className="text-xs text-emerald-800 dark:text-emerald-300 mt-0.5">
                      Exact token counts reported by LLM provider responses
                    </p>
                  </div>

                  <div className="p-3.5 rounded-lg border border-amber-200 bg-amber-50/70 dark:bg-amber-950/30 dark:border-amber-900">
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-xs font-semibold text-amber-900 dark:text-amber-200">
                        Estimated / Legacy Tokens
                      </span>
                      <span className="text-xs px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 font-medium">
                        Estimated
                      </span>
                    </div>
                    <p className="text-xl font-bold text-amber-950 dark:text-amber-100 tabular-nums">
                      {estimatedTokens.toLocaleString()}
                    </p>
                    <p className="text-xs text-amber-800 dark:text-amber-300 mt-0.5">
                      Heuristic or legacy query-log estimates (separate from measured billing)
                    </p>
                  </div>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base font-semibold">
                  Reservation Reconciliation
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <p className="text-xs text-muted-foreground">
                  Release stale in-flight quota reservations whose TTL has expired without a final
                  settlement callback.
                </p>
                {reconcileForbidden ? (
                  <div className="p-3 rounded-md border border-border bg-muted text-xs text-muted-foreground">
                    Tenant Admin role required to trigger reservation reconciliation.
                  </div>
                ) : (
                  <Button
                    type="button"
                    variant="outline"
                    onClick={handleReconcile}
                    disabled={reconciling}
                    className="w-full gap-2"
                  >
                    <CheckCircle2 className="w-4 h-4" />
                    {reconciling ? "Reconciling..." : "Reconcile Expired Reservations"}
                  </Button>
                )}
                {ledger?.summary && (
                  <div className="text-xs text-muted-foreground space-y-1 pt-2 border-t border-border">
                    <div className="flex justify-between">
                      <span>Operational Cost (period):</span>
                      <span className="font-mono font-medium text-foreground">
                        ${ledger.summary.operational_cost_usd.toFixed(4)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span>Cancelled Attempts:</span>
                      <span className="font-medium text-foreground">{ledger.summary.cancelled_attempts}</span>
                    </div>
                    <div className="flex justify-between">
                      <span>Retry Attempts:</span>
                      <span className="font-medium text-foreground">{ledger.summary.retry_attempts}</span>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Charts Row */}
          <div className="grid lg:grid-cols-2 gap-6">
            {/* Query Volume Over Time */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base font-semibold">Query Volume Over Time</CardTitle>
              </CardHeader>
              <CardContent>
                {hasData ? (
                  <ResponsiveContainer width="100%" height={300}>
                    <AreaChart data={data?.usage_data || []}>
                      <defs>
                        <linearGradient id="colorUsageQueries" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor={chart.accent} stopOpacity={0.3} />
                          <stop offset="95%" stopColor={chart.accent} stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid vertical={false} stroke={chart.grid} />
                      <XAxis dataKey="date" tick={axisTick} tickLine={false} axisLine={{ stroke: chart.grid }} />
                      <YAxis tick={axisTick} tickLine={false} axisLine={false} allowDecimals={false} />
                      <Tooltip contentStyle={tooltipStyle} labelStyle={{ color: chart.text }} formatter={(val: any) => [`${val} queries`, "Volume"]} />
                      <Area
                        type="monotone"
                        dataKey="queries"
                        stroke={chart.accent}
                        strokeWidth={2}
                        fillOpacity={1}
                        fill="url(#colorUsageQueries)"
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="h-[300px] flex flex-col items-center justify-center text-center text-muted-foreground p-6">
                    <TrendingUp className="w-10 h-10 text-muted-foreground/50 mb-2" />
                    <p className="font-medium">No Query Activity in Selected Period</p>
                    <p className="text-xs text-muted-foreground mt-1">
                      Execute queries to monitor timeline distributions.
                    </p>
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Database Distribution */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base font-semibold">Queries by Database Type</CardTitle>
              </CardHeader>
              <CardContent>
                {hasData && (data?.database_type_data?.length ?? 0) > 0 ? (
                  <ResponsiveContainer width="100%" height={300}>
                    <PieChart>
                      <Pie
                        data={data?.database_type_data || []}
                        cx="50%"
                        cy="50%"
                        labelLine={false}
                        label={({ name, percent }) =>
                          `${name} ${((percent || 0) * 100).toFixed(0)}%`
                        }
                        outerRadius={100}
                        dataKey="value"
                        stroke={chart.dark ? "#0A0D1C" : "#FFFFFF"}
                        strokeWidth={2}
                      >
                        {(data?.database_type_data || []).map((entry, index) => (
                          <Cell key={`cell-${entry.name}-${index}`} fill={seriesColor(chart, index)} />
                        ))}
                      </Pie>
                      <Tooltip contentStyle={tooltipStyle} itemStyle={{ color: chart.text }} formatter={(val: any) => [`${val} queries`, "Queries"]} />
                    </PieChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="h-[300px] flex flex-col items-center justify-center text-center text-muted-foreground p-6">
                    <Database className="w-10 h-10 text-muted-foreground/50 mb-2" />
                    <p className="font-medium">No Database Distribution Data</p>
                    <p className="text-xs text-muted-foreground mt-1">
                      Queries will be categorized by database type once executed.
                    </p>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Token Usage */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base font-semibold">Token Consumption</CardTitle>
            </CardHeader>
            <CardContent>
              {hasData ? (
                <ResponsiveContainer width="100%" height={300}>
                  <LineChart data={data?.usage_data || []}>
                    <CartesianGrid vertical={false} stroke={chart.grid} />
                    <XAxis dataKey="date" tick={axisTick} tickLine={false} axisLine={{ stroke: chart.grid }} />
                    <YAxis tick={axisTick} tickLine={false} axisLine={false} />
                    <Tooltip contentStyle={tooltipStyle} labelStyle={{ color: chart.text }} formatter={(val: any) => [`${Number(val).toLocaleString()} tokens`, "Tokens"]} />
                    <Line
                      type="monotone"
                      dataKey="tokens"
                      stroke={chart.series[1]}
                      strokeWidth={2}
                      dot={{ fill: chart.series[1], r: 4, stroke: chart.dark ? "#0A0D1C" : "#FFFFFF", strokeWidth: 2 }}
                      activeDot={{ r: 6 }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-[300px] flex flex-col items-center justify-center text-center text-muted-foreground p-6">
                  <Zap className="w-10 h-10 text-muted-foreground/50 mb-2" />
                  <p className="font-medium">No Token Consumption Recorded</p>
                  <p className="text-xs text-muted-foreground mt-1">
                    AI generation tokens will be tracked chronologically here.
                  </p>
                </div>
              )}

              <div className="mt-6 grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div className="usage-token-tile">
                  <p className="text-xs text-muted-foreground font-medium mb-1">Total Tokens Used</p>
                  <p className="text-xl font-bold text-foreground tabular-nums">
                    {(data?.tokens_used ?? 0).toLocaleString()}
                  </p>
                </div>
                <div className="usage-token-tile">
                  <p className="text-xs text-muted-foreground font-medium mb-1">Available Tokens</p>
                  <p className="text-xl font-bold text-foreground tabular-nums">
                    {(data?.available_tokens ?? 0).toLocaleString()}
                  </p>
                </div>
                <div className="usage-token-tile">
                  <p className="text-xs text-muted-foreground font-medium mb-1">Average per Query</p>
                  <p className="text-xl font-bold text-foreground tabular-nums">
                    {data?.avg_tokens_per_query ?? 0}
                  </p>
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Reconciled Usage Ledger */}
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <CardTitle className="text-base font-semibold">Reconciled Usage Ledger</CardTitle>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    Per-attempt provider metering, billable units, operational cost, and outcome
                    auditability.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <input
                    aria-label="Billing period"
                    type="month"
                    value={ledgerPeriod}
                    onChange={(e) => {
                      setLedgerOffset(0);
                      setLedgerPeriod(e.target.value);
                    }}
                    className="px-2.5 py-1.5 text-xs rounded-md border bg-background"
                  />
                  <select
                    aria-label="Ledger outcome filter"
                    value={ledgerStatus}
                    onChange={(e) => {
                      setLedgerOffset(0);
                      setLedgerStatus(e.target.value);
                    }}
                    className="px-2.5 py-1.5 text-xs rounded-md border bg-background"
                  >
                    <option value="">All Outcomes</option>
                    <option value="completed">Completed</option>
                    <option value="cancelled">Cancelled</option>
                    <option value="failed">Failed</option>
                    <option value="retry">Retry</option>
                  </select>
                </div>
              </div>
            </CardHeader>
            <CardContent>
              {ledgerLoading ? (
                <div className="py-6 text-sm text-muted-foreground">Loading usage ledger...</div>
              ) : !ledger || ledger.items.length === 0 ? (
                <div className="py-6 text-sm text-muted-foreground">
                  No reconciled usage ledger entries recorded for {ledgerPeriod}.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b text-left text-xs text-muted-foreground">
                        <th className="py-2 pr-4">Request ID</th>
                        <th className="py-2 pr-4">Feature</th>
                        <th className="py-2 pr-4">Provider / Model</th>
                        <th className="py-2 pr-4">Metering</th>
                        <th className="py-2 pr-4">Tokens</th>
                        <th className="py-2 pr-4">Billable Units</th>
                        <th className="py-2 pr-4">Cost (USD)</th>
                        <th className="py-2 pr-4">Outcome</th>
                        <th className="py-2">Timestamp</th>
                      </tr>
                    </thead>
                    <tbody>
                      {ledger.items.map((entry) => (
                        <tr key={entry.id} className="border-b last:border-b-0">
                          <td className="py-2.5 pr-4 font-mono text-xs">
                            {entry.request_id}
                            {entry.attempt_number > 1 && (
                              <span className="ml-1.5 text-xs px-1.5 py-0.5 rounded bg-muted text-muted-foreground tabular-nums">
                                #{entry.attempt_number}
                              </span>
                            )}
                          </td>
                          <td className="py-2.5 pr-4 text-xs">{entry.feature}</td>
                          <td className="py-2.5 pr-4 text-xs">
                            {entry.provider || "-"}
                            {entry.model_name ? ` / ${entry.model_name}` : ""}
                          </td>
                          <td className="py-2.5 pr-4">
                            <span
                              className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                                entry.is_estimated
                                  ? "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300"
                                  : "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300"
                              }`}
                            >
                              {entry.is_estimated ? "Estimated" : "Measured"}
                            </span>
                          </td>
                          <td className="py-2.5 pr-4 text-xs font-mono tabular-nums">
                            {(entry.provider_total_tokens ?? 0).toLocaleString()}
                          </td>
                          <td className="py-2.5 pr-4 text-xs font-mono tabular-nums">{entry.billable_units}</td>
                          <td className="py-2.5 pr-4 text-xs font-mono tabular-nums">
                            ${(entry.operational_cost_usd ?? 0).toFixed(4)}
                          </td>
                          <td className="py-2.5 pr-4">
                            <span
                              className={`text-xs px-2 py-0.5 rounded-full font-medium ${outcomeBadgeClass(
                                entry.outcome
                              )}`}
                            >
                              {entry.outcome}
                            </span>
                          </td>
                          <td className="py-2.5 text-xs text-muted-foreground whitespace-nowrap tabular-nums">
                            {new Date(entry.created_at).toLocaleString()}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {ledger && ledger.total > ledgerLimit && (
                <div className="pt-4 mt-4 border-t flex items-center justify-between text-xs text-muted-foreground tabular-nums">
                  <span>
                    Showing {ledgerOffset + 1}–
                    {Math.min(ledgerOffset + ledgerLimit, ledger.total)} of {ledger.total}
                  </span>
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={ledgerOffset === 0}
                      onClick={() => {
                        const next = Math.max(0, ledgerOffset - ledgerLimit);
                        setLedgerOffset(next);
                        fetchLedger(next);
                      }}
                    >
                      Previous
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={ledgerOffset + ledgerLimit >= ledger.total}
                      onClick={() => {
                        const next = ledgerOffset + ledgerLimit;
                        setLedgerOffset(next);
                        fetchLedger(next);
                      }}
                    >
                      Next
                    </Button>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          {/* Hourly Activity */}
          <HourlyActivityCard
            hourlyUtc={data?.hourly_utc}
            hourlyBuckets={data?.hourly_data}
            periodLabel={PERIOD_LABELS[period] ?? "selected period"}
          />
        </>
      )}
    </PageShell>
  );
}
