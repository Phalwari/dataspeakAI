import { Activity, AlertTriangle, Clock, DollarSign, KeyRound } from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Badge } from "../../../components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "../../../components/ui/card";
import {
  formatNumber,
  formatPercent,
  formatUsd,
  type LlmTelemetry,
} from "../adminConsole";

interface StatTileProps {
  label: string;
  value: string;
  hint?: string;
  icon: typeof Activity;
}

function StatTile({ label, value, hint, icon: Icon }: StatTileProps) {
  return (
    <div className="rounded-lg border border-border bg-muted/40 p-4">
      <div className="flex items-center justify-between text-muted-foreground">
        <span className="text-xs font-medium uppercase tracking-wide">{label}</span>
        <Icon className="h-4 w-4" aria-hidden="true" />
      </div>
      <p className="mt-2 text-2xl font-semibold text-foreground">{value}</p>
      {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

function Distribution({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1]);
  const total = entries.reduce((sum, [, n]) => sum + n, 0);
  return (
    <div className="space-y-2">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{title}</p>
      {entries.length === 0 ? (
        <p className="text-sm text-muted-foreground">No requests recorded since the last restart.</p>
      ) : (
        entries.map(([name, count]) => (
          <div key={name} className="space-y-1">
            <div className="flex justify-between text-sm">
              <span className="font-medium text-foreground">{name}</span>
              <span className="text-muted-foreground">{formatNumber(count)}</span>
            </div>
            <div className="h-1.5 rounded-full bg-muted">
              <div
                className="h-1.5 rounded-full bg-primary"
                style={{ width: `${total ? Math.round((count / total) * 100) : 0}%` }}
              />
            </div>
          </div>
        ))
      )}
    </div>
  );
}

export function LlmTelemetryPanel({ telemetry }: { telemetry: LlmTelemetry }) {
  const { gateway } = telemetry;
  const keys = gateway.keys.details;
  return (
    <div className="space-y-6" data-testid="llm-telemetry-panel">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatTile
          label="P50 / P95 latency"
          value={`${Math.round(gateway.latency_ms.p50 ?? 0)} / ${Math.round(gateway.latency_ms.p95 ?? 0)} ms`}
          hint={`TTFT P95 ${Math.round(gateway.ttft_ms.p95 ?? 0)} ms`}
          icon={Clock}
        />
        <StatTile
          label="Error rate"
          value={formatPercent(gateway.error_rate)}
          hint={`${formatNumber(gateway.error_count)} of ${formatNumber(gateway.total_requests)} requests`}
          icon={AlertTriangle}
        />
        <StatTile
          label={`Spend (${telemetry.billing_period})`}
          value={formatUsd(telemetry.period_cost_usd)}
          hint={`${formatNumber(telemetry.period_tokens)} tokens this period`}
          icon={DollarSign}
        />
        <StatTile
          label="Provider keys"
          value={`${gateway.keys.active} active`}
          hint={`${gateway.keys.in_cooldown} cooling down`}
          icon={KeyRound}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-base font-semibold">Token usage & operational cost (30 days)</CardTitle>
          </CardHeader>
          <CardContent>
            <ResponsiveContainer width="100%" height={260}>
              <AreaChart data={telemetry.daily_usage}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="date" stroke="var(--muted-foreground)" tickFormatter={(d: string) => d.slice(5)} fontSize={12} />
                <YAxis yAxisId="tokens" stroke="var(--muted-foreground)" fontSize={12} allowDecimals={false} />
                <YAxis yAxisId="cost" orientation="right" stroke="var(--muted-foreground)" fontSize={12} />
                <Tooltip
                  contentStyle={{
                    background: "var(--popover)",
                    color: "var(--popover-foreground)",
                    border: "1px solid var(--border)",
                    borderRadius: 8,
                  }}
                  formatter={(value: number, name: string) =>
                    name === "Cost (USD)" ? formatUsd(value) : formatNumber(value)
                  }
                />
                <Legend wrapperStyle={{ fontSize: 12, color: "var(--muted-foreground)" }} />
                <Area yAxisId="tokens" type="monotone" dataKey="tokens" name="Tokens" stroke="var(--chart-1)" fill="var(--chart-1)" fillOpacity={0.2} />
                <Area yAxisId="cost" type="monotone" dataKey="cost_usd" name="Cost (USD)" stroke="var(--chart-2)" fill="var(--chart-2)" fillOpacity={0.15} />
              </AreaChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base font-semibold">Gateway traffic</CardTitle>
          </CardHeader>
          <CardContent className="space-y-6">
            <Distribution title="Model tier" data={gateway.requests_by_tier} />
            <Distribution title="Provider" data={gateway.requests_by_provider} />
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base font-semibold">Provider key health</CardTitle>
        </CardHeader>
        <CardContent>
          {keys.length === 0 ? (
            <p className="text-sm text-muted-foreground">No provider keys have been used since the last restart.</p>
          ) : (
            <ul className="divide-y divide-border">
              {keys.map((k) => (
                <li key={k.masked_key} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                  <div className="flex items-center gap-3">
                    <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-foreground">{k.masked_key}</code>
                    <span className="text-muted-foreground">{k.provider ?? "unknown"}</span>
                  </div>
                  <div className="flex items-center gap-3 text-xs text-muted-foreground">
                    <span>{formatNumber(k.success)} ok</span>
                    <span>{formatNumber(k.rate_limited)} rate-limited</span>
                    <span>{formatNumber(k.failures)} failed</span>
                    {k.in_cooldown ? (
                      <Badge variant="outline" className="border-amber-500/40 bg-amber-500/15 text-amber-700 dark:text-amber-300">
                        Cooling {k.cooldown_remaining_sec}s
                      </Badge>
                    ) : (
                      <Badge variant="outline" className="border-emerald-500/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
                        Active
                      </Badge>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
