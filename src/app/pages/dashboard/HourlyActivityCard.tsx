import { useMemo } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Clock3, Moon, Sun, Sunrise, Sunset } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { useChartTheme } from "../../utils/chartPalette";
import {
  buildHourlyActivity,
  hasHourlyUtc,
  hourLabel,
  localOffsetMinutes,
  type DayPart,
  type HourBar,
} from "../../utils/hourlyActivity";

interface Props {
  /** 24 per-hour counts in UTC (newer backends). */
  hourlyUtc?: number[] | null;
  /** Six 4-hour UTC buckets (older backends). */
  hourlyBuckets?: Array<{ hour: string; queries: number }>;
  /** e.g. "Last 7 days". */
  periodLabel: string;
  /** Override for tests; minutes east of UTC. */
  offsetMinutes?: number;
}

const PART_ICON: Record<DayPart["key"], typeof Moon> = {
  night: Moon,
  morning: Sunrise,
  afternoon: Sun,
  evening: Sunset,
};

const TICKS = [0, 3, 6, 9, 12, 15, 18, 21];

function queries(n: number) {
  return n === 1 ? "1 query" : `${n.toLocaleString()} queries`;
}

export function HourlyActivityCard({ hourlyUtc, hourlyBuckets, periodLabel, offsetMinutes }: Props) {
  const theme = useChartTheme();
  const offset = offsetMinutes ?? localOffsetMinutes();
  const perHour = hasHourlyUtc(hourlyUtc);

  const activity = useMemo(() => {
    if (perHour) return buildHourlyActivity(hourlyUtc, offset);
    // Older backend: six 4-hour UTC buckets, shown as they are.
    const bars: HourBar[] = (hourlyBuckets ?? []).map((b, i) => ({
      hour: i * 4,
      label: b.hour,
      queries: Math.max(0, Number(b.queries) || 0),
    }));
    const total = bars.reduce((s, b) => s + b.queries, 0);
    const peak = bars.reduce<HourBar | null>((p, b) => (b.queries > 0 && (!p || b.queries > p.queries) ? b : p), null);
    return { bars, total, peak, parts: [] as DayPart[], zoneLabel: "UTC", approximate: false };
  }, [perHour, hourlyUtc, hourlyBuckets, offset]);

  const { bars, total, peak, parts } = activity;
  const empty = total === 0;
  const rangeLabel = (b: HourBar) =>
    perHour ? `${b.label}–${hourLabel((b.hour + 1) % 24)}` : `${b.label}–${hourLabel((b.hour + 4) % 24)}`;
  const summary = empty
    ? `No questions in ${periodLabel.toLowerCase()}.`
    : `${total === 1 ? "1 question" : `${total.toLocaleString()} questions`} in ${periodLabel.toLowerCase()}; busiest ${peak ? rangeLabel(peak) : ""}.`;

  return (
    <Card className="hourly-activity">
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 space-y-0">
        <div className="min-w-0">
          <CardTitle className="text-base font-semibold">Hourly Activity Pattern</CardTitle>
          <p className="mt-1 text-sm text-muted-foreground">
            When your team asks questions · {periodLabel.toLowerCase()} · {perHour ? "your local time" : "server time"} ({activity.zoneLabel}
            {activity.approximate ? ", rounded to the hour" : ""})
          </p>
        </div>
        {peak && (
          <div className="hourly-peak" title="The hour with the most questions">
            <Clock3 className="h-4 w-4" aria-hidden />
            <span className="text-muted-foreground">Busiest</span>
            <span className="font-semibold text-foreground tabular-nums">{rangeLabel(peak)}</span>
            <span className="text-muted-foreground tabular-nums">· {queries(peak.queries)}</span>
          </div>
        )}
      </CardHeader>
      <CardContent>
        <div className="relative" role="img" aria-label={`Bar chart of questions per hour. ${summary}`}>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={bars} margin={{ top: 8, right: 4, bottom: 0, left: -12 }} barCategoryGap={perHour ? 3 : "18%"}>
              <CartesianGrid vertical={false} stroke={theme.grid} />
              <XAxis
                dataKey="hour"
                type="category"
                ticks={perHour ? TICKS : undefined}
                tickFormatter={(h: number) => (perHour ? hourLabel(h) : bars.find((b) => b.hour === h)?.label ?? "")}
                tick={{ fill: theme.axis, fontSize: 12 }}
                tickLine={false}
                axisLine={{ stroke: theme.grid }}
                interval={0}
              />
              <YAxis
                allowDecimals={false}
                tick={{ fill: theme.axis, fontSize: 12 }}
                tickLine={false}
                axisLine={false}
                width={40}
                domain={[0, empty ? 4 : "auto"]}
              />
              {!empty && (
                <Tooltip
                  cursor={{ fill: theme.dark ? "rgba(127,135,174,0.10)" : "rgba(78,85,118,0.08)" }}
                  content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const b = payload[0].payload as HourBar;
                    const share = total ? Math.round((b.queries / total) * 100) : 0;
                    return (
                      <div
                        className="rounded-lg px-3 py-2 text-xs shadow-lg"
                        style={{ background: theme.tooltipBg, border: `1px solid ${theme.tooltipBorder}`, color: theme.text }}
                      >
                        <div className="font-semibold tabular-nums">{rangeLabel(b)}</div>
                        <div className="mt-0.5 tabular-nums" style={{ color: theme.axis }}>
                          {queries(b.queries)} · {share}% of the period
                        </div>
                      </div>
                    );
                  }}
                />
              )}
              <Bar dataKey="queries" radius={[4, 4, 0, 0]} maxBarSize={36} isAnimationActive={!empty}>
                {bars.map((b) => (
                  <Cell
                    key={b.hour}
                    fill={theme.accent}
                    fillOpacity={peak && b.hour === peak.hour ? 1 : 0.55}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          {empty && (
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center pb-6 text-center">
              <Clock3 className="mb-2 h-8 w-8 text-muted-foreground/60" aria-hidden />
              <p className="text-sm font-medium text-foreground">No questions in this period yet</p>
              <p className="mt-1 max-w-xs text-xs text-muted-foreground">
                The busiest hours of the day appear here once your team starts asking.
              </p>
            </div>
          )}
        </div>

        {parts.length > 0 && (
          <ul className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="Questions by time of day">
            {parts.map((p) => {
              const Icon = PART_ICON[p.key];
              return (
                <li key={p.key} className="hourly-part">
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                      <Icon className="h-3.5 w-3.5" aria-hidden />
                      {p.label}
                      <span className="tabular-nums opacity-70">{p.range}</span>
                    </span>
                    <span className="text-xs tabular-nums text-muted-foreground">{p.share}%</span>
                  </div>
                  <div className="mt-1 text-lg font-semibold tabular-nums text-foreground">{p.queries.toLocaleString()}</div>
                  <div className="hourly-part-track" aria-hidden>
                    <div className="hourly-part-fill" style={{ width: `${p.share}%`, background: theme.accent }} />
                  </div>
                </li>
              );
            })}
          </ul>
        )}

        <table className="sr-only">
          <caption>Questions per hour ({activity.zoneLabel})</caption>
          <thead>
            <tr>
              <th scope="col">Hour</th>
              <th scope="col">Questions</th>
            </tr>
          </thead>
          <tbody>
            {bars.map((b) => (
              <tr key={b.hour}>
                <td>{rangeLabel(b)}</td>
                <td>{b.queries}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardContent>
    </Card>
  );
}
