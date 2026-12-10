import { useCallback, useEffect, useState } from "react";
import { Activity, Building2, Database, Layers, Loader2, RefreshCw, Server, Users } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { apiErrorMessage, formatNumber, type LlmTelemetry } from "../admin/adminConsole";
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

interface SystemHealth {
  status: string;
  active_db_pools: number;
  cached_dashboards_count: number;
  profiling_queue?: {
    queued?: number;
    running?: number;
  };
}

function authHeaders(): HeadersInit {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function PlatformTelemetryPage() {
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [telemetry, setTelemetry] = useState<LlmTelemetry | null>(null);
  const [loading, setLoading] = useState(true);

  const loadTelemetry = useCallback(async () => {
    setLoading(true);
    try {
      const headers = authHeaders();
      const [statsRes, healthRes, telemetryRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/admin/stats`, { headers }),
        fetch(`${API_BASE_URL}/api/admin/system-health`, { headers }),
        fetch(`${API_BASE_URL}/api/admin/llm-telemetry`, { headers }),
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

      if (failed.length > 0) {
        toast.error(`Failed to load telemetry: ${failed.join(", ")}`);
      }
    } catch {
      toast.error("Network error while loading platform telemetry");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTelemetry();
  }, [loadTelemetry]);

  const statTiles = [
    { label: "Total Tenants", value: formatNumber(stats?.total_tenants), icon: Building2 },
    { label: "Total Users", value: formatNumber(stats?.total_users), icon: Users },
    { label: "Total Queries", value: formatNumber(stats?.total_queries), icon: Activity },
    { label: "Active Databases", value: formatNumber(stats?.active_databases), icon: Database },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">Telemetry</h1>
          <p className="text-sm text-muted-foreground">
            Live LLM gateway metrics, service health, and global platform query activity.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={loadTelemetry} disabled={loading} className="gap-1.5">
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </Button>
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
                <p className="mt-2 text-2xl font-bold text-foreground">{tile.value}</p>
              </CardContent>
            </Card>
          );
        })}
      </div>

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
                          <p className="text-muted-foreground">{pt.queries} Queries</p>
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
          <CardHeader>
            <CardTitle className="text-base font-semibold">Service Health &amp; Pool Metrics</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex items-center justify-between rounded-lg border border-border bg-muted/40 p-4">
              <div className="flex items-center gap-3">
                <Server className="h-5 w-5 text-primary" aria-hidden="true" />
                <div>
                  <p className="text-sm font-medium text-foreground">Database Engine Pools</p>
                  <p className="text-xs text-muted-foreground">Live active connection pool instances</p>
                </div>
              </div>
              <Badge variant="outline" className="font-mono text-xs">
                {health?.active_db_pools ?? 0} active
              </Badge>
            </div>

            <div className="flex items-center justify-between rounded-lg border border-border bg-muted/40 p-4">
              <div className="flex items-center gap-3">
                <Layers className="h-5 w-5 text-primary" aria-hidden="true" />
                <div>
                  <p className="text-sm font-medium text-foreground">Cached Dashboards</p>
                  <p className="text-xs text-muted-foreground">In-memory Redis/TTL cache slots</p>
                </div>
              </div>
              <Badge variant="outline" className="font-mono text-xs">
                {health?.cached_dashboards_count ?? 0} cached
              </Badge>
            </div>

            <div className="flex items-center justify-between rounded-lg border border-border bg-muted/40 p-4">
              <div className="flex items-center gap-3">
                <Activity className="h-5 w-5 text-primary" aria-hidden="true" />
                <div>
                  <p className="text-sm font-medium text-foreground">Profiling Queue</p>
                  <p className="text-xs text-muted-foreground">Background schema &amp; insights profiling tasks</p>
                </div>
              </div>
              <Badge variant="outline" className="font-mono text-xs">
                {health?.profiling_queue?.running ?? 0} running · {health?.profiling_queue?.queued ?? 0} queued
              </Badge>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
