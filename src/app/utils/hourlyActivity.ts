/**
 * Builds the Usage page's "Hourly activity" view from the backend's per-hour
 * UTC counts, shifted into the viewer's local time.
 */

export interface HourBar {
  /** Local hour, 0-23. */
  hour: number;
  /** "00:00" style label. */
  label: string;
  queries: number;
}

export interface DayPart {
  key: "night" | "morning" | "afternoon" | "evening";
  label: string;
  range: string;
  queries: number;
  /** Share of all queries, 0-100, rounded. */
  share: number;
}

export interface HourlyActivity {
  bars: HourBar[];
  total: number;
  /** Busiest local hour, or null when there is no activity. */
  peak: HourBar | null;
  parts: DayPart[];
  /** Whole-hour shift applied, e.g. "UTC+5". */
  zoneLabel: string;
  /** True when the viewer's offset is not a whole hour, so hours are approximate. */
  approximate: boolean;
}

const PARTS: Array<Omit<DayPart, "queries" | "share"> & { from: number; to: number }> = [
  { key: "night", label: "Night", range: "00–06", from: 0, to: 6 },
  { key: "morning", label: "Morning", range: "06–12", from: 6, to: 12 },
  { key: "afternoon", label: "Afternoon", range: "12–18", from: 12, to: 18 },
  { key: "evening", label: "Evening", range: "18–24", from: 18, to: 24 },
];

export function hourLabel(hour: number): string {
  return `${String(hour).padStart(2, "0")}:00`;
}

/** "UTC+5", "UTC-3:30", "UTC". `offsetMinutes` is minutes east of UTC. */
export function zoneLabel(offsetMinutes: number): string {
  if (offsetMinutes === 0) return "UTC";
  const sign = offsetMinutes > 0 ? "+" : "-";
  const abs = Math.abs(offsetMinutes);
  const h = Math.floor(abs / 60);
  const m = abs % 60;
  return `UTC${sign}${h}${m ? `:${String(m).padStart(2, "0")}` : ""}`;
}

/** The browser's current offset in minutes east of UTC (Pakistan = +300). */
export function localOffsetMinutes(date: Date = new Date()): number {
  return -date.getTimezoneOffset();
}

/**
 * @param hourlyUtc 24 counts, index = UTC hour.
 * @param offsetMinutes viewer offset, minutes east of UTC.
 */
export function buildHourlyActivity(hourlyUtc: readonly number[] | null | undefined, offsetMinutes: number): HourlyActivity {
  const utc = Array.from({ length: 24 }, (_, i) => {
    const v = Number(hourlyUtc?.[i] ?? 0);
    return Number.isFinite(v) && v > 0 ? Math.floor(v) : 0;
  });
  const shift = Math.round(offsetMinutes / 60);
  const bars: HourBar[] = Array.from({ length: 24 }, (_, hour) => {
    const utcHour = (((hour - shift) % 24) + 24) % 24;
    return { hour, label: hourLabel(hour), queries: utc[utcHour] };
  });
  const total = bars.reduce((s, b) => s + b.queries, 0);
  let peak: HourBar | null = null;
  for (const b of bars) if (b.queries > 0 && (!peak || b.queries > peak.queries)) peak = b;

  const counts = PARTS.map((p) => bars.slice(p.from, p.to).reduce((s, b) => s + b.queries, 0));
  const parts: DayPart[] = PARTS.map((p, i) => ({
    key: p.key,
    label: p.label,
    range: p.range,
    queries: counts[i],
    share: total ? Math.round((counts[i] / total) * 100) : 0,
  }));

  return {
    bars,
    total,
    peak,
    parts,
    zoneLabel: zoneLabel(shift * 60),
    approximate: offsetMinutes % 60 !== 0,
  };
}

/** True when the backend sent 24 per-hour counts. Older backends send only six 4-hour UTC buckets
 * (`hourly_data`); the page then shows those as they are. */
export function hasHourlyUtc(value: unknown): value is number[] {
  return Array.isArray(value) && value.length === 24 && value.every((v) => typeof v === "number");
}
