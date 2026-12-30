import { useCallback, useEffect, useState } from "react";
import { Activity, Building2, Database, Layers, Loader2, MousePointerClick, RefreshCw, Server, UserPlus, Users, Wrench } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { apiErrorMessage, formatNumber, type AcquisitionTelemetry, type LlmTelemetry } from "../admin/adminConsole";
import { LlmTelemetryPanel } from "../admin/components/LlmTelemetryPanel";

interface PlatformActivityPoint {
  date: string;
  name: string;
  queries: number;
}

interface AdminStats {
  total_tenants: number;
  total_users: number;
  total_queries: number;
  active_databases: number;
  document_count: number;
  platform_activity?: PlatformActivityPoint[];
}

interface HealthDependency {
  status: string;
  latency_ms?: number | null;
  error?: string | null;
  total_requests?: number;
  error_rate?: number;
  keys_in_cooldown?: number;
}

interface SystemHealth {
  status: string;
  checked_at?: string;
  active_db_pools: number;
  cached_dashboards_count: number;
  profiling_queue?: {
    queued?: number;
    running?: number;
  };
  dependencies?: {
    database?: HealthDependency;
    redis?: HealthDependency;
    llm_gateway?: HealthDependency;
  };
}

function authHeaders(): HeadersInit {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function statusBadgeVariant(status?: string): "default" | "secondary" | "destructive" | "outline" {
  const s = (status ?? "").toLowerCase();
  if (s === "ok" || s === "healthy") return "default";
  if (s === "degraded") return "secondary";
  if (s === "error" || s === "unhealthy") return "destructive";
  return "outline";
}

export function PlatformTelemetryPage() {
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [telemetry, setTelemetry] = useState<LlmTelemetry | null>(null);
  const [acquisition, setAcquisition] = useState<AcquisitionTelemetry | null>(null);
  const [loading, setLoading] = useState(true);
  const [days, setDays] = useState<7 | 14 | 30>(14);
  const [autoRefresh, setAutoRefresh] = useState(false);

  const loadTelemetry = useCallback(async () => {
    setLoading(true);
    try {
      const headers = authHeaders();
      const [statsRes, healthRes, telemetryRes, acquisitionRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/admin/stats`, { headers }),
        fetch(`${API_BASE_URL}/api/admin/system-health`, { headers }),
        fetch(`${API_BASE_URL}/api/admin/llm-telemetry?days=${days}`, { headers }),
        fetch(`${API_BASE_URL}/api/admin/acquisition-telemetry?days=${days}`, { headers }),
      ]);

      const failed: string[] = [];
      if (statsRes.ok) {
        setStats(await statsRes.json());
      } else {
        failed.push("stats");
      }
      if (healthRes.ok) {
        setHealth(await healthRes.json());
      } else {
        failed.push("system-health");
      }
      if (telemetryRes.ok) {
        setTelemetry(await telemetryRes.json());
      } else {
        const body = await telemetryRes.json().catch(() => null);
        failed.push(apiErrorMessage(body, "LLM gateway"));
      }
      if (acquisitionRes.ok) {
        setAcquisition(await acquisitionRes.json());
      } else if (acquisitionRes.status === 404) {
        setAcquisition(null);
      } else {
        setAcquisition(null);
        failed.push("acquisition");
      }

      if (failed.length > 0) {
        toast.error(`Failed to load telemetry: ${failed.join(", ")}`);
      }
    } catch {
      toast.error("Network error while loading platform telemetry");
    } finally {
      setLoading(false);
    }
  }, [days]);

  useEffect(() => {
    void loadTelemetry();
  }, [loadTelemetry]);

  useEffect(() => {
    if (!autoRefresh) return;
    const id = window.setInterval(() => {
      void loadTelemetry();
    }, 30_000);
    return () => window.clearInterval(id);
  }, [autoRefresh, loadTelemetry]);

  const statTiles = [
    { label: "Total Tenants", value: formatNumber(stats?.total_tenants), icon: Building2 },
    { label: "Total Users", value: formatNumber(stats?.total_users), icon: Users },
    { label: "Total Queries", value: formatNumber(stats?.total_queries), icon: Activity },
    { label: "Active Databases", value: formatNumber(stats?.active_databases), icon: Database },
  ];

  const dbDep = health?.dependencies?.database;
  const redisDep = health?.dependencies?.redis;
  const llmDep = health?.dependencies?.llm_gateway;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">Telemetry</h1>
          <p className="text-sm text-muted-foreground">
            Live LLM gateway metrics, dependency probes, and global platform query activity.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center rounded-md border border-border bg-background p-0.5" role="group" aria-label="Telemetry timeframe">
            {([7, 14, 30] as const).map((d) => (
              <Button
                key={d}
                type="button"
                size="sm"
                variant={days === d ? "default" : "ghost"}
                className="h-7 px-2.5 text-xs tabular-nums"
                onClick={() => setDays(d)}
              >
                {d}d
              </Button>
            ))}
          </div>
          <Button
            type="button"
            variant={autoRefresh ? "default" : "outline"}
            size="sm"
            onClick={() => setAutoRefresh((v) => !v)}
          >
            {autoRefresh ? "Auto-refresh: On" : "Auto-refresh: Off"}
          </Button>
          <Button variant="outline" size="sm" onClick={() => void loadTelemetry()} disabled={loading} className="gap-1.5">
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {statTiles.map((tile) => {
          const Icon = tile.icon;
          return (
            <Card key={tile.label}>
              <CardContent className="p-5">
                <div className="flex items-center justify-between text-muted-foreground">
                  <span className="text-xs font-medium uppercase tracking-wide">{tile.label}</span>
                  <Icon className="h-4 w-4 text-primary" aria-hidden="true" />
                </div>
                <p className="mt-2 text-2xl font-bold tabular-nums text-foreground">{tile.value}</p>
              </CardContent>
            </Card>
          );
        })}
      </div>

      {acquisition && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <CardTitle className="text-base font-semibold">Acquisition &amp; Traffic Funnel</CardTitle>
            <Badge variant="outline" className="text-xs tabular-nums">
              {acquisition.totals.visitor_to_signup_rate_pct.toFixed(1)}%
            </Badge>
          </CardHeader>
          <CardContent className="space-y-6">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {[
                { label: "Unique Visitors", value: formatNumber(acquisition.totals.unique_visitors), icon: Users },
                { label: "Pageviews", value: formatNumber(acquisition.totals.pageviews), icon: MousePointerClick },
                { label: "Tool Runs", value: formatNumber(acquisition.totals.tool_runs), icon: Wrench },
                { label: "Workspace Signups", value: formatNumber(acquisition.totals.signups), icon: UserPlus },
              ].map((kpi) => {
                const KpiIcon = kpi.icon;
                return (
                  <div key={kpi.label} className="rounded-lg border border-border bg-muted/40 p-4">
                    <div className="flex items-center justify-between text-muted-foreground">
                      <span className="text-xs font-medium uppercase tracking-wide">{kpi.label}</span>
                      <KpiIcon className="h-4 w-4 text-primary" aria-hidden="true" />
                    </div>
                    <p className="mt-2 text-2xl font-bold tabular-nums text-foreground">{kpi.value}</p>
                  </div>
                );
              })}
            </div>

            <div className="grid gap-6 lg:grid-cols-2">
              <div className="overflow-x-auto rounded-lg border border-border">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2 font-medium">Top Sources</th>
                      <th className="px-3 py-2 text-right font-medium">Visitors</th>
                      <th className="px-3 py-2 text-right font-medium">Views</th>
                      <th className="px-3 py-2 text-right font-medium">Signups</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {acquisition.top_sources.length === 0 ? (
                      <tr>
                        <td colSpan={4} className="px-3 py-4 text-center text-muted-foreground">
                          No acquisition events recorded yet.
                        </td>
                      </tr>
                    ) : (
                      acquisition.top_sources.map((row) => (
                        <tr key={row.source}>
                          <td className="px-3 py-2 font-mono text-foreground">{row.source}</td>
                          <td className="px-3 py-2 text-right tabular-nums text-foreground">
                            {formatNumber(row.visitors)}
                          </td>
                          <td className="px-3 py-2 text-right tabular-nums text-muted-foreground">
                            {formatNumber(row.pageviews)}
                          </td>
                          <td className="px-3 py-2 text-right tabular-nums font-semibold text-foreground">
                            {formatNumber(row.signups)}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              <div className="overflow-x-auto rounded-lg border border-border">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2 font-medium">Top Entry Pages</th>
                      <th className="px-3 py-2 text-right font-medium">Visitors</th>
                      <th className="px-3 py-2 text-right font-medium">Views</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {acquisition.top_paths.length === 0 ? (
                      <tr>
                        <td colSpan={3} className="px-3 py-4 text-center text-muted-foreground">
                          No pageviews recorded yet.
                        </td>
                      </tr>
                    ) : (
                      acquisition.top_paths.map((row) => (
                        <tr key={row.path}>
                          <td className="px-3 py-2 font-mono text-foreground">{row.path}</td>
                          <td className="px-3 py-2 text-right tabular-nums text-foreground">
                            {formatNumber(row.visitors)}
                          </td>
                          <td className="px-3 py-2 text-right tabular-nums text-muted-foreground">
                            {formatNumber(row.pageviews)}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {telemetry ? (
        <LlmTelemetryPanel telemetry={telemetry} />
      ) : (
        <Card>
          <CardContent className="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground">
            {loading ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" /> Loading LLM gateway telemetry…
              </>
            ) : (
              "LLM gateway telemetry is unavailable."
            )}
          </CardContent>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base font-semibold">Global Platform Activity Curve</CardTitle>
          </CardHeader>
          <CardContent>
            <ResponsiveContainer width="100%" height={260}>
              <AreaChart data={stats?.platform_activity ?? []}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="name" stroke="var(--muted-foreground)" fontSize={12} />
                <YAxis stroke="var(--muted-foreground)" fontSize={12} allowDecimals={false} />
                <Tooltip
                  content={({ active, payload }) => {
                    if (active && payload && payload.length) {
                      const pt = payload[0].payload as PlatformActivityPoint;
                      return (
                        <div className="rounded border border-border bg-popover p-2 text-xs text-popover-foreground shadow-sm">
                          <p className="font-semibold">
                            {pt.date} ({pt.name})
                          </p>
                          <p className="text-muted-foreground tabular-nums">{pt.queries} Queries</p>
                        </div>
                      );
                    }
                    return null;
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="queries"
                  stroke="var(--primary)"
                  fill="var(--primary)"
                  fillOpacity={0.2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <CardTitle className="text-base font-semibold">Service Health &amp; Dependency Probes</CardTitle>
            {health && (
              <Badge variant={statusBadgeVariant(health.status)} className="capitalize">
                {health.status}
              </Badge>
            )}
          </CardHeader>
          <CardContent className="space-y-3">
            {dbDep && (
              <div className="flex items-center justify-between rounded-lg border border-border bg-muted/40 p-3.5">
                <div className="flex items-center gap-3">
                  <Database className="h-4 w-4 text-primary" aria-hidden="true" />
                  <div>
                    <p className="text-sm font-medium text-foreground">Primary Database</p>
                    <p className="text-xs tabular-nums text-muted-foreground">
                      {dbDep.error ? dbDep.error : `SELECT 1 latency: ${dbDep.latency_ms ?? 0} ms`}
                    </p>
                  </div>
                </div>
                <Badge variant={statusBadgeVariant(dbDep.status)} className="capitalize text-xs">
                  {dbDep.status}
                </Badge>
              </div>
            )}

            {redisDep && (
              <div className="flex items-center justify-between rounded-lg border border-border bg-muted/40 p-3.5">
                <div className="flex items-center gap-3">
                  <Layers className="h-4 w-4 text-primary" aria-hidden="true" />
                  <div>
                    <p className="text-sm font-medium text-foreground">Redis Cache</p>
                    <p className="text-xs tabular-nums text-muted-foreground">
                      {redisDep.status === "not_configured"
                        ? "In-memory cache mode (REDIS_URL not set)"
                        : redisDep.error
                          ? redisDep.error
                          : `PING latency: ${redisDep.latency_ms ?? 0} ms`}
                    </p>
                  </div>
                </div>
                <Badge variant={statusBadgeVariant(redisDep.status)} className="capitalize text-xs">
                  {redisDep.status.replace("_", " ")}
                </Badge>
              </div>
            )}

            {llmDep && (
              <div className="flex items-center justify-between rounded-lg border border-border bg-muted/40 p-3.5">
                <div className="flex items-center gap-3">
                  <Activity className="h-4 w-4 text-primary" aria-hidden="true" />
                  <div>
                    <p className="text-sm font-medium text-foreground">LLM Gateway</p>
                    <p className="text-xs tabular-nums text-muted-foreground">
                      {formatNumber(llmDep.keys_in_cooldown ?? 0)} keys in cooldown ·{" "}
                      {formatNumber(llmDep.total_requests ?? 0)} requests
                    </p>
                  </div>
                </div>
                <Badge variant={statusBadgeVariant(llmDep.status)} className="capitalize text-xs">
                  {llmDep.status}
                </Badge>
              </div>
            )}

            <div className="flex items-center justify-between rounded-lg border border-border bg-muted/40 p-3.5">
              <div className="flex items-center gap-3">
                <Server className="h-4 w-4 text-primary" aria-hidden="true" />
                <div>
                  <p className="text-sm font-medium text-foreground">Database Engine Pools &amp; Profiling</p>
                  <p className="text-xs text-muted-foreground">Live active connection pools &amp; background tasks</p>
                </div>
              </div>
              <Badge variant="outline" className="font-mono text-xs tabular-nums">
                {health?.active_db_pools ?? 0} pools · {health?.profiling_queue?.running ?? 0} run /{" "}
                {health?.profiling_queue?.queued ?? 0} q
              </Badge>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
