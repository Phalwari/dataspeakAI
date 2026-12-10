// Pure helpers for the CSV Analytics page and its dashboard. Kept free of React
// so they can be unit-tested and reused by both views.

/**
 * Categorical chart hues in fixed order (indigo, teal, amber, pink, sky, violet).
 * Validated with the dataviz palette checker: light on #FFFFFF passes every check;
 * dark on #151B2B passes, with the last pair in the 6-8 CVD floor band, so every
 * multi-colour chart also names its categories (legend or axis labels).
 * Never cycled: past six categories the rest fold into "Other".
 */
export const CHART_SERIES_LIGHT = ['#4F46E5', '#0D9488', '#D97706', '#DB2777', '#0284C7', '#7C3AED'];
export const CHART_SERIES_DARK = ['#6366F1', '#0D9488', '#D97706', '#DB2777', '#0284C7', '#8B5CF6'];
export const MAX_CATEGORY_COLORS = CHART_SERIES_LIGHT.length;

/** Correlation heatmap: two poles with a neutral midpoint (never a hue at 0). */
export const DIVERGING_POSITIVE = { light: '#4F46E5', dark: '#6366F1' };
export const DIVERGING_NEGATIVE = { light: '#D97706', dark: '#D97706' };

export function chartSeries(darkMode: boolean): string[] {
  return darkMode ? CHART_SERIES_DARK : CHART_SERIES_LIGHT;
}

/** Colour for the i-th category; anything past the palette shares a neutral "Other" grey. */
export function categoryColor(series: string[], index: number, name?: unknown): string {
  if (String(name ?? '') === 'Other' || index >= series.length) return '#94A3B8';
  return series[index];
}

/** A stable accent for a dataset card, picked from its name so it never changes between visits. */
export function datasetAccent(name: unknown, series: string[] = CHART_SERIES_LIGHT): string {
  const text = String(name ?? '');
  let hash = 0;
  for (let i = 0; i < text.length; i += 1) hash = (hash * 31 + text.charCodeAt(i)) >>> 0;
  return series[hash % series.length];
}

const UPPER_TOKENS: Record<string, string> = {
  id: 'ID', usd: '(USD)', eur: '(EUR)', gbp: '(GBP)', pkr: '(PKR)', icu: 'ICU', ct: 'CT',
  kpi: 'KPI', url: 'URL', api: 'API', sku: 'SKU', bmi: 'BMI', gdp: 'GDP', roi: 'ROI',
};

/** "total_treatment_cost_usd" -> "Total treatment cost (USD)"; "oxygen_saturation_pct" -> "Oxygen saturation (%)". */
export function humanizeColumn(column: unknown): string {
  const raw = String(column ?? '').trim();
  if (!raw) return '';
  const words = raw
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .split(/[\s_\-.]+/)
    .filter(Boolean)
    .map((word) => {
      const lower = word.toLowerCase();
      if (lower === 'pct' || lower === 'percent') return '(%)';
      return UPPER_TOKENS[lower] ?? lower;
    });
  if (words.length === 0) return raw;
  const first = words[0];
  words[0] = first.startsWith('(') || first === first.toUpperCase() ? first : first.charAt(0).toUpperCase() + first.slice(1);
  return words.join(' ');
}

/** Axis tick text: drops a midnight time from dates and shortens long category names. */
export function formatAxisTick(value: unknown, maxLength = 14): string {
  if (value == null) return '';
  let text = String(value).trim();
  text = text.replace(/[ T]00:00:00(\.0+)?(Z|[+-]00:?00)?$/, '');
  if (text.length > maxLength) text = `${text.slice(0, Math.max(1, maxLength - 1))}…`;
  return text;
}

/** Compact numbers for axes and chips: 1,234 -> 1.2K; 32,000,000 -> 32M. */
export function formatCompactNumber(value: unknown, prefix = '', suffix = ''): string {
  const n = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(n)) return value == null || value === '' ? '—' : String(value);
  const abs = Math.abs(n);
  const trim = (x: number) => x.toFixed(1).replace(/\.0$/, '');
  if (abs >= 1e9) return `${prefix}${trim(n / 1e9)}B${suffix}`;
  if (abs >= 1e6) return `${prefix}${trim(n / 1e6)}M${suffix}`;
  if (abs >= 1e4) return `${prefix}${trim(n / 1e3)}K${suffix}`;
  if (Number.isInteger(n)) return `${prefix}${n.toLocaleString()}${suffix}`;
  return `${prefix}${n.toLocaleString(undefined, { maximumFractionDigits: 2 })}${suffix}`;
}

/** What to tell the user when a dataset or its analysis cannot be loaded. */
export function datasetLoadErrorMessage(status: number | null | undefined): string {
  if (status === 404) return 'The file for this dataset is no longer on the server. Upload it again to analyse it.';
  if (status === 401) return 'Your session has expired. Sign in again to continue.';
  if (status === 403) return 'You do not have access to this dataset.';
  if (status === 413) return 'This file is too large to analyse. Try a smaller file (up to 25 MB).';
  if (status === 429) return 'The analysis service is busy. Wait a moment and try again.';
  if (status == null || status === 0) return 'Could not reach the server. Check your connection and try again.';
  return 'The analysis could not be completed. Try running it again.';
}

export interface ModelSummary {
  name: string;
  problemType: string;
  metricLabel: string;
  scoreText: string;
  holdout: boolean;
  details: { label: string; value: string }[];
  features: { name: string; share: number }[];
  compared: { name: string; scoreText: string; best: boolean }[];
  leakageSuspected: boolean;
  imbalanceWarning: string | null;
  insufficientData: boolean;
}

function scoreToText(score: unknown, problemType: string, metric: string): string {
  if (typeof score !== 'number' || !Number.isFinite(score)) return 'N/A';
  const m = metric.toLowerCase();
  if (problemType === 'regression' || m.includes('r²') || m.includes('r2')) return `R² ${score.toFixed(2)}`;
  if (problemType === 'clustering' || m.includes('silhouette')) return `Silhouette ${score.toFixed(2)}`;
  return `${(score * 100).toFixed(1)}%`;
}

/** Plain summary of the AutoML result, or null when no model was trained. */
export function summarizeModel(automl: any, targetColumn?: string | null): ModelSummary | null {
  const best = automl?.best_model;
  if (!best?.model) return null;
  const problemType = String(automl.problem_type || '').toLowerCase();
  const metricLabel = String(
    best.metric || (problemType === 'regression' ? 'R² score' : problemType === 'clustering' ? 'Silhouette' : 'Accuracy'),
  );
  const holdout = best.evaluation_scope === 'final_holdout' || best.test_score != null;

  const details: { label: string; value: string }[] = [];
  if (targetColumn) details.push({ label: 'Predicts', value: humanizeColumn(targetColumn) });
  if (problemType) details.push({ label: 'Problem type', value: problemType.charAt(0).toUpperCase() + problemType.slice(1) });
  if (typeof best.mae === 'number') details.push({ label: 'Mean absolute error', value: formatCompactNumber(best.mae) });
  if (typeof best.f1_score === 'number') details.push({ label: 'Weighted F1', value: `${(best.f1_score * 100).toFixed(1)}%` });
  if (automl.train_size && automl.test_size) {
    details.push({ label: 'Train / test rows', value: `${Number(automl.train_size).toLocaleString()} / ${Number(automl.test_size).toLocaleString()}` });
  }
  if (typeof automl.training_time_seconds === 'number') details.push({ label: 'Training time', value: `${automl.training_time_seconds.toFixed(1)} s` });

  const rawFeatures = Array.isArray(best.feature_importance) ? best.feature_importance : [];
  const top = rawFeatures
    .map((f: any) => ({ name: humanizeColumn(f?.feature), value: Number(f?.importance) }))
    .filter((f: { name: string; value: number }) => f.name && Number.isFinite(f.value) && f.value > 0)
    .sort((a: { value: number }, b: { value: number }) => b.value - a.value)
    .slice(0, 6);
  const maxImportance = top.length ? top[0].value : 1;
  const features = top.map((f: { name: string; value: number }) => ({ name: f.name, share: f.value / maxImportance }));

  const compared = (Array.isArray(automl.all_models) ? automl.all_models : [])
    .filter((m: any) => m?.model)
    .map((m: any) => ({
      name: String(m.model),
      scoreText: scoreToText(m.score, problemType, String(m.metric || metricLabel)),
      best: m.model === best.model,
    }));

  const score = typeof best.score === 'number' ? best.score : null;
  return {
    name: String(best.model),
    problemType,
    metricLabel,
    scoreText: scoreToText(score, problemType, metricLabel),
    holdout,
    details,
    features,
    compared,
    leakageSuspected: score != null && problemType !== 'clustering' && score >= 0.99,
    imbalanceWarning: automl.class_imbalance_detected
      ? String(automl.class_imbalance_warning || 'One class makes up most rows, so accuracy can look better than it is.')
      : null,
    insufficientData: Boolean(automl.insufficient_data),
  };
}

export interface ColumnProfileRow {
  name: string;
  label: string;
  type: string;
  missingPct: number;
  unique: number | null;
}

/** One row per column from the pipeline's column statistics, in file order. */
export function columnProfileRows(dfStats: any): ColumnProfileRow[] {
  const stats = dfStats?.column_stats;
  if (!stats || typeof stats !== 'object') return [];
  const order: string[] = Array.isArray(dfStats?.columns) && dfStats.columns.length ? dfStats.columns : Object.keys(stats);
  return order
    .filter((name) => stats[name])
    .map((name) => {
      const s = stats[name];
      const missing = Number(s?.missing_pct);
      const unique = Number(s?.unique_count);
      return {
        name,
        label: humanizeColumn(name),
        type: String(s?.type || 'unknown'),
        missingPct: Number.isFinite(missing) ? missing : 0,
        unique: Number.isFinite(unique) ? unique : null,
      };
    });
}

export type InsightTone = 'critical' | 'warning' | 'info';

/** Severity from the pipeline ("high" / "medium" / "low") mapped to a display tone. */
export function insightTone(severity: unknown): InsightTone {
  const s = String(severity || '').toLowerCase();
  if (s === 'high' || s === 'critical') return 'critical';
  if (s === 'medium' || s === 'warning') return 'warning';
  return 'info';
}

/** Insight texts with a tone each; prefers the richer `insights_full` list. */
export function insightItems(mlData: any): { text: string; tone: InsightTone }[] {
  const full = mlData?.ml_insights?.insights_full;
  if (Array.isArray(full) && full.length > 0) {
    return full
      .map((item: any) => (typeof item === 'string'
        ? { text: item, tone: 'info' as InsightTone }
        : { text: String(item?.text || ''), tone: insightTone(item?.severity) }))
      .filter((item: { text: string }) => item.text);
  }
  const findings = mlData?.ml_insights?.key_findings;
  if (Array.isArray(findings) && findings.length > 0) {
    return findings.map((text: unknown) => ({ text: String(text), tone: 'info' as InsightTone }));
  }
  if (Array.isArray(mlData?.insights) && mlData.insights.length > 0) {
    return mlData.insights.map((item: any) => ({
      text: typeof item === 'string' ? item : `${item?.title ? `${item.title}: ` : ''}${item?.description || item?.finding || ''}`,
      tone: insightTone(item?.severity),
    }));
  }
  const strategic = mlData?.executive_summary?.strategic_insights;
  if (Array.isArray(strategic)) {
    return strategic.map((s: any) => ({ text: `${s.title}: ${s.finding}`, tone: 'info' as InsightTone }));
  }
  return [];
}

/** Folds categories beyond `max` into one "Other" slice so hues are never cycled. */
export function foldCategories<T extends { name: unknown; value: unknown }>(data: T[], max = 6): { name: string; value: number }[] {
  const rows = (data || [])
    .map((d) => ({ name: String(d.name ?? 'Unknown'), value: Number(d.value) || 0 }))
    .sort((a, b) => b.value - a.value);
  if (rows.length <= max) return rows;
  const head = rows.slice(0, max - 1);
  const other = rows.slice(max - 1).reduce((sum, r) => sum + r.value, 0);
  return [...head, { name: 'Other', value: other }];
}

/** True when a cell value should be right-aligned as a number in the preview table. */
export function isNumericCell(value: unknown): boolean {
  return typeof value === 'number' && Number.isFinite(value);
}
