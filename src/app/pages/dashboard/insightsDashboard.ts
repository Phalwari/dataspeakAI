// Pure helpers for the DB Insights dashboard. Everything here reads the Insights V2
// payload as the backend sends it, so the page never guesses table or column names.

export const HEADLINE_LIMIT = 8;
// Matches the backend's formatted KPI values ($1,234.50).
const LOCALE = 'en-US';

export const KPI_REASON_LABELS: Record<string, string> = {
  missing_role: 'Required column missing',
  missing_table: 'Source table unavailable',
  missing_relationship: 'No safe join to the related table',
  query_failed: 'Database query failed',
  no_rows: 'No rows found',
  budget_exceeded: 'Skipped: time budget reached',
  filter_not_applicable: 'Filter does not apply to this metric',
  too_few_periods: 'Only one period of data',
  invalid_date: 'Invalid date range',
  date_filter_unavailable: 'Date-filtered value unavailable',
  unsupported_with_filter: 'This metric cannot use the selected dates',
  unsupported_dialect: 'Database type not supported',
  unsupported_array_depth: 'Nested data too deep to analyse',
  unsupported_array_shape: 'Nested data shape not supported',
};

export function reasonLabel(reason?: string | null): string {
  if (!reason) return 'Metric unavailable';
  return KPI_REASON_LABELS[reason] || 'Metric unavailable';
}

export function isAvailable(item: any): boolean {
  return !item?.status || item.status === 'available' || item.status === 'zero';
}

/** A KPI card prints one value; trends and breakdowns belong in charts. */
export function isScalarKpi(kpi: any): boolean {
  if (!kpi) return false;
  if (kpi.kind === 'trend' || kpi.kind === 'breakdown') return false;
  return !(kpi.value !== null && typeof kpi.value === 'object') && !(kpi.raw_value !== null && typeof kpi.raw_value === 'object');
}

/** Headline cards (≤ 8, in backend order) and the rest for the "All metrics" table. */
export function splitKpis(metrics: any[] | undefined | null): { headline: any[]; detail: any[] } {
  const scalar = (metrics || []).filter(isScalarKpi);
  const tiered = scalar.some((m) => m.tier === 'headline' || m.tier === 'detail');
  if (tiered) {
    const headline = scalar.filter((m) => m.tier === 'headline').slice(0, HEADLINE_LIMIT);
    const chosen = new Set(headline);
    return { headline, detail: scalar.filter((m) => !chosen.has(m)) };
  }
  // Older payloads have no tier: show the first available values as headlines.
  const headline = scalar.filter(isAvailable).slice(0, HEADLINE_LIMIT);
  const chosen = new Set(headline);
  return { headline, detail: scalar.filter((m) => !chosen.has(m)) };
}

/** Charts with data are drawn; the rest are listed by title and reason. */
export function splitCharts(payload: any): { available: any[]; unavailable: { title: string; reason: string }[] } {
  const charts: any[] = payload?.charts || payload?.auto_charts || [];
  const available = charts.filter((c) => isAvailable(c) && Array.isArray(c.data) && c.data.length > 0);
  const unavailable: { title: string; reason: string }[] = [];
  const seen = new Set<string>();
  const push = (title: any, reason: any) => {
    const key = String(title || 'Chart');
    if (seen.has(key)) return;
    seen.add(key);
    unavailable.push({ title: key, reason: reasonLabel(reason) });
  };
  for (const c of charts) {
    if (!available.includes(c)) push(c.title, c.reason || (Array.isArray(c.data) && c.data.length === 0 ? 'no_rows' : undefined));
  }
  for (const c of payload?.data_quality?.unavailable_charts || []) push(c?.title || c?.id, c?.reason);
  return { available, unavailable };
}

// ---------------------------------------------------------------------------
// Number formatting

function finite(value: any): number | null {
  const n = typeof value === 'number' ? value : typeof value === 'string' && value.trim() !== '' ? Number(value) : NaN;
  return Number.isFinite(n) ? n : null;
}

/** Full value for tooltips and tables. */
export function formatValue(value: any, format?: string | null): string {
  const n = finite(value);
  if (n === null) return value == null ? '—' : String(value);
  switch (format) {
    case 'currency':
      return `${n < 0 ? '-' : ''}$${Math.abs(n).toLocaleString(LOCALE, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    case 'percent': {
      const pct = Math.abs(n) <= 1.5 ? n * 100 : n;
      return `${pct.toLocaleString(LOCALE, { maximumFractionDigits: 1 })}%`;
    }
    case 'integer':
      return Math.round(n).toLocaleString(LOCALE);
    default:
      return n.toLocaleString(LOCALE, { maximumFractionDigits: Number.isInteger(n) ? 0 : 2 });
  }
}

/** Short value for axis ticks and ranking bars: 1.2K, 3.4M, $5.6B. */
export function formatCompact(value: any, format?: string | null, digits = 1): string {
  const n = finite(value);
  if (n === null) return value == null ? '' : String(value);
  if (format === 'percent') return formatValue(n, 'percent');
  const abs = Math.abs(n);
  const units: [number, string][] = [[1e12, 'T'], [1e9, 'B'], [1e6, 'M'], [1e3, 'K']];
  let text = '';
  for (const [size, suffix] of units) {
    if (abs >= size) {
      const scaled = n / size;
      text = `${scaled.toLocaleString(LOCALE, { maximumFractionDigits: Math.abs(scaled) >= 100 ? Math.max(0, digits - 1) : digits })}${suffix}`;
      break;
    }
  }
  if (!text) text = n.toLocaleString(LOCALE, { maximumFractionDigits: Number.isInteger(n) ? 0 : 2 });
  return format === 'currency' ? (n < 0 ? `-$${text.replace('-', '')}` : `$${text}`) : text;
}

// ---------------------------------------------------------------------------
// Period comparison

export interface PeriodRow {
  metric: string;
  current: number;
  previous: number;
  change_pct: number | null;
  format?: string | null;
  note?: string;
}

function pctChange(current: number, previous: number): number | null {
  if (!Number.isFinite(previous) || previous === 0) return null;
  return ((current - previous) / Math.abs(previous)) * 100;
}

/** The trend the comparison uses: revenue first, then any other trend with data. */
export function selectTrendChart(charts: any[]): any | null {
  const trends = (charts || []).filter(
    (c) => (c.kind === 'trend' || c.type === 'line' || c.type === 'area') && isAvailable(c)
      && Array.isArray(c.data) && c.data.filter((p: any) => finite(p?.value) !== null).length >= 2,
  );
  return trends.find((c) => c.semantic === 'revenue') || trends[0] || null;
}

/**
 * Latest complete period vs the one before, the prior pair, and the latest vs the
 * average of the three periods before it. A partial last period (still running,
 * or cut short by the date range) is always dropped, so it is never compared
 * against a full period; a zero baseline gives no percentage instead of a fake 0%.
 */
export function buildPeriodComparison(chart: any | null): PeriodRow[] {
  if (!chart) return [];
  let points = (chart.data || []).filter((p: any) => finite(p?.value) !== null);
  const partial = Boolean(chart.partial_last_period) && points.length > 0;
  if (partial) points = points.slice(0, -1);
  if (points.length < 2) return [];
  const name = chart.y_label || chart.title || 'Value';
  const fmt = chart.format;
  const values = points.map((p: any) => Number(p.value));
  const labels = points.map((p: any) => String(p.name));
  const last = values.length - 1;
  const rows: PeriodRow[] = [{
    metric: `${name}: ${labels[last]} vs ${labels[last - 1]}`,
    current: values[last], previous: values[last - 1],
    change_pct: pctChange(values[last], values[last - 1]), format: fmt,
    note: partial ? 'Latest period is still in progress and is left out.' : undefined,
  }];
  if (values.length >= 3) {
    rows.push({
      metric: `${name}: ${labels[last - 1]} vs ${labels[last - 2]}`,
      current: values[last - 1], previous: values[last - 2],
      change_pct: pctChange(values[last - 1], values[last - 2]), format: fmt,
    });
  }
  if (values.length >= 4) {
    const base = values.slice(Math.max(0, last - 3), last);
    const avg = base.reduce((a: number, b: number) => a + b, 0) / base.length;
    rows.push({
      metric: `${name}: ${labels[last]} vs ${base.length}-period average`,
      current: values[last], previous: avg,
      change_pct: pctChange(values[last], avg), format: fmt,
    });
  }
  return rows;
}

// ---------------------------------------------------------------------------
// Drilldown

export interface DrilldownRequest {
  table: string;
  filter: Record<string, string>;
  filterLabel: string;
}

export interface AppliedFilter {
  column?: string | null;
  value?: string | null;
  label?: string | null;
}

/** Every dimension filter the server applied (``applied_filters`` or the legacy single pair). */
export function appliedFiltersOf(payload: any): AppliedFilter[] {
  const list = Array.isArray(payload?.applied_filters) ? payload.applied_filters : null;
  const raw: AppliedFilter[] = list && list.length
    ? list
    : payload?.applied_filter_column && payload?.applied_filter_value != null
      ? [{ column: payload.applied_filter_column, value: payload.applied_filter_value }]
      : [];
  const options: any[] = payload?.dimension_filters || payload?.filters || [];
  return raw
    .filter((f) => f && f.column && f.value != null && f.value !== '')
    .map((f) => ({
      column: String(f.column),
      value: String(f.value),
      label: options.find((o) => o?.column === f.column)?.label || String(f.column).split('.').pop() || String(f.column),
    }));
}

/**
 * Add the active dashboard filters that live on ``table`` to a drilldown filter.
 * Filters on other tables cannot be applied to a single-table preview; they are
 * returned so the caller can label the records as unfiltered by them.
 */
export function applyActiveFilters(
  table: string,
  filter: Record<string, string>,
  applied: AppliedFilter | AppliedFilter[] | null | undefined,
): { filter: Record<string, string>; skipped: AppliedFilter[] } {
  const list = Array.isArray(applied) ? applied : applied ? [applied] : [];
  const out = { ...filter };
  const skipped: AppliedFilter[] = [];
  for (const f of list) {
    const column = f?.column;
    if (!column || f?.value == null) continue;
    const dot = column.indexOf('.');
    const filterTable = dot >= 0 ? column.slice(0, dot) : table;
    const filterColumn = dot >= 0 ? column.slice(dot + 1) : column;
    if (filterTable === table) {
      if (!(filterColumn in out)) out[filterColumn] = String(f.value);
    } else {
      skipped.push(f);
    }
  }
  return { filter: out, skipped };
}

/** " (not filtered by Region)" for active filters a drilldown could not apply. */
export function unfilteredNote(skipped: AppliedFilter[]): string {
  if (!skipped.length) return '';
  const names = skipped.map((f) => f.label || String(f.column || '').split('.').pop());
  return ` (not filtered by ${names.join(', ')})`;
}

const MONTH = /^\d{4}-\d{2}$/;

/**
 * Which rows a click opens. Breakdowns filter the dimension's own table and column;
 * monthly trends filter the date column; "Other" and non-month periods have no
 * single filter, so they return null. `label === null` opens the source table.
 */
export function buildDrilldownRequest(
  chart: any,
  label: string | null,
  appliedFilter?: AppliedFilter | AppliedFilter[] | null,
  point?: any,
): DrilldownRequest | null {
  if (!chart) return null;
  let table: string | null = null;
  const filter: Record<string, string> = {};
  let filterLabel = 'All records';

  if (label === null) {
    table = chart.table || null;
  } else if (point?.is_other || label === 'Other') {
    return null;
  } else if (chart.kind === 'trend' || chart.type === 'line') {
    if (chart.grain !== 'month' || !MONTH.test(label) || !chart.date_column) return null;
    table = chart.date_table || chart.table || null;
    filter[chart.date_column] = label;
    filterLabel = label;
  } else {
    if (!chart.dimension) return null;
    table = chart.dimension_table || chart.table || null;
    filter[chart.dimension] = label;
    filterLabel = label;
  }
  if (!table) return null;

  const qualified = (Array.isArray(appliedFilter) ? appliedFilter : appliedFilter ? [appliedFilter] : [])
    .filter((f) => f?.column && String(f.column).includes('.'));
  const merged = applyActiveFilters(table, filter, qualified);
  return { table, filter: merged.filter, filterLabel: `${filterLabel}${unfilteredNote(merged.skipped)}` };
}

// ---------------------------------------------------------------------------
// Card helpers

/** The trend that belongs to a KPI: same table and the same measure (or a row count). */
export function sparklineFor(kpi: any, charts: any[]): any[] | null {
  if (!kpi?.table) return null;
  const match = (charts || []).find((c) => {
    if (c.kind !== 'trend' || c.table !== kpi.table || !isAvailable(c)) return false;
    if (kpi.kind === 'count') return c.aggregation === 'count';
    return c.aggregation !== 'count' && (!!kpi.semantic && c.semantic === kpi.semantic);
  });
  const data = match?.data?.filter((p: any) => finite(p?.value) !== null) || [];
  return data.length >= 2 ? data : null;
}

function formatDay(value: string): string {
  const date = new Date(`${value}T00:00:00`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString(LOCALE, { day: 'numeric', month: 'short', year: 'numeric' });
}

export function dateRangeLabel(payload: any): string {
  const from = payload?.applied_date_from;
  const to = payload?.applied_date_to;
  if (from && to) return `${formatDay(from)} – ${formatDay(to)}`;
  if (from) return `From ${formatDay(from)}`;
  if (to) return `Up to ${formatDay(to)}`;
  return 'All dates';
}

/** The filter(s) the server actually applied, labelled from its own filter options. */
export function appliedFilterLabel(payload: any): string | null {
  const applied = appliedFiltersOf(payload);
  if (!applied.length) return null;
  return applied.map((f) => `${f.label}: ${f.value}`).join(' · ');
}

/** Short reason shown next to "AI unavailable" for an ``llm_error`` category. */
export function llmErrorLabel(category: unknown): string | null {
  if (typeof category !== 'string' || !category.trim()) return null;
  const known: Record<string, string> = {
    Timeout: 'timed out',
    Quota: 'AI quota or rate limit reached',
    InvalidResponse: 'unreadable AI response',
    ProviderError: 'AI provider error',
  };
  if (known[category]) return known[category];
  // CamelCase category -> "camel case" words; never echo anything long.
  const words = category.replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_-]+/g, ' ').trim().toLowerCase();
  return words.length <= 40 ? words : 'error';
}

export interface Recommendation {
  title: string;
  description: string;
  impact: string;
  suggested_action?: string;
}

/** AI findings (objects) and recommendations (strings), whichever the payload carries. */
export function normalizeRecommendations(payload: any): Recommendation[] {
  const findings: any[] = payload?.strategic_insights || payload?.playbook?.strategic_insights || [];
  const actions: string[] = (payload?.playbook?.tactical_recommendations || []).filter((a: any) => typeof a === 'string');
  const out: Recommendation[] = [];
  findings.forEach((f, i) => {
    if (!f || typeof f !== 'object') return;
    out.push({
      title: String(f.title || 'Insight'),
      description: String(f.finding || f.description || ''),
      impact: String(f.impact || 'Medium'),
      suggested_action: actions[i],
    });
  });
  actions.slice(findings.length).forEach((a) => out.push({ title: 'Recommendation', description: a, impact: 'Medium' }));
  if (out.length === 0) {
    for (const item of payload?.insights || []) {
      if (typeof item === 'string') out.push({ title: 'Recommendation', description: item, impact: 'Medium' });
      else if (item && typeof item === 'object') {
        out.push({
          title: String(item.title || 'Insight'),
          description: String(item.description || item.finding || ''),
          impact: String(item.impact || 'Medium'),
          suggested_action: item.suggested_action,
        });
      }
    }
  }
  return out;
}
