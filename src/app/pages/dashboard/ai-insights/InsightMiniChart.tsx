import React from "react";
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";
import { TrendingUp, TrendingDown, Minus } from "lucide-react";

export interface InsightChartPayload {
  kind: "trend" | "bar" | "kpi_delta";
  title: string;
  unit?: string | null;
  x_key?: string;
  y_key?: string;
  data?: Array<Record<string, any>>;
  delta_pct?: number | null;
}

interface InsightMiniChartProps {
  chart: InsightChartPayload;
}

export function InsightMiniChart({ chart }: InsightMiniChartProps) {
  const xKey = chart.x_key || "label";
  const yKey = chart.y_key || "value";
  const data = Array.isArray(chart.data) ? chart.data : [];

  if (chart.kind === "kpi_delta") {
    const delta = typeof chart.delta_pct === "number" ? chart.delta_pct : null;
    const isPositive = delta !== null && delta > 0;
    const isNegative = delta !== null && delta < 0;
    const fallbackVal =
      data.length > 0 ? data[0]?.[yKey] ?? data[0]?.value : undefined;
    const formattedDelta =
      delta !== null
        ? `${delta > 0 ? "+" : ""}${delta.toFixed(1)}%`
        : fallbackVal !== undefined && fallbackVal !== null
        ? String(fallbackVal)
        : "—";

    return (
      <div
        className="flex items-center justify-between gap-3 rounded-lg border border-border bg-muted/30 px-3.5 py-2.5"
        data-testid="insight-kpi-delta"
      >
        <div className="min-w-0">
          <div className="text-xs font-medium text-muted-foreground truncate">
            {chart.title}
          </div>
          {chart.unit && (
            <div className="text-[11px] text-muted-foreground/80">
              Unit: {chart.unit}
            </div>
          )}
        </div>
        <span
          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-bold tabular-nums shrink-0 ${
            isPositive
              ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-300"
              : isNegative
              ? "bg-red-100 text-red-800 dark:bg-red-950/50 dark:text-red-300"
              : "bg-muted text-muted-foreground"
          }`}
        >
          {isPositive ? (
            <TrendingUp className="w-3.5 h-3.5" aria-hidden="true" />
          ) : isNegative ? (
            <TrendingDown className="w-3.5 h-3.5" aria-hidden="true" />
          ) : (
            <Minus className="w-3.5 h-3.5" aria-hidden="true" />
          )}
          {formattedDelta}
        </span>
      </div>
    );
  }

  if (data.length === 0) {
    return null;
  }

  return (
    <div
      className="rounded-lg border border-border bg-muted/20 p-3 min-w-0"
      data-testid={`insight-chart-${chart.kind}`}
    >
      <div className="flex items-center justify-between gap-2 mb-2">
        <span className="text-xs font-semibold text-foreground truncate">
          {chart.title}
        </span>
        {chart.unit && (
          <span className="text-[11px] text-muted-foreground shrink-0">
            {chart.unit}
          </span>
        )}
      </div>
      <div className="h-32 w-full min-w-0">
        <ResponsiveContainer width="100%" height="100%">
          {chart.kind === "trend" ? (
            <AreaChart data={data} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
              <XAxis
                dataKey={xKey}
                tick={{ fontSize: 10, fill: "currentColor" }}
                className="text-muted-foreground"
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                tick={{ fontSize: 10, fill: "currentColor" }}
                className="text-muted-foreground"
                tickLine={false}
                axisLine={false}
                width={36}
              />
              <Tooltip
                contentStyle={{
                  fontSize: "12px",
                  borderRadius: "8px",
                  border: "1px solid var(--border)",
                  backgroundColor: "var(--card)",
                  color: "var(--card-foreground)",
                }}
              />
              <Area
                type="monotone"
                dataKey={yKey}
                stroke="#6366f1"
                strokeWidth={2}
                fill="#6366f1"
                fillOpacity={0.18}
              />
            </AreaChart>
          ) : (
            <BarChart data={data} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
              <XAxis
                dataKey={xKey}
                tick={{ fontSize: 10, fill: "currentColor" }}
                className="text-muted-foreground"
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                tick={{ fontSize: 10, fill: "currentColor" }}
                className="text-muted-foreground"
                tickLine={false}
                axisLine={false}
                width={36}
              />
              <Tooltip
                contentStyle={{
                  fontSize: "12px",
                  borderRadius: "8px",
                  border: "1px solid var(--border)",
                  backgroundColor: "var(--card)",
                  color: "var(--card-foreground)",
                }}
              />
              <Bar dataKey={yKey} fill="#6366f1" radius={[4, 4, 0, 0]} />
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
    </div>
  );
}
