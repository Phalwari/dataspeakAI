import { describe, expect, it } from 'vitest';
import {
  humanizeColumn, formatAxisTick, formatCompactNumber, datasetLoadErrorMessage, summarizeModel,
  columnProfileRows, insightItems, foldCategories, isNumericCell,
  chartSeries, categoryColor, datasetAccent, MAX_CATEGORY_COLORS,
} from './csvAnalytics';

describe('humanizeColumn', () => {
  it('turns snake_case columns into readable labels with units', () => {
    expect(humanizeColumn('total_treatment_cost_usd')).toBe('Total treatment cost (USD)');
    expect(humanizeColumn('oxygen_saturation_pct')).toBe('Oxygen saturation (%)');
    expect(humanizeColumn('patient_id')).toBe('Patient ID');
    expect(humanizeColumn('icu_admitted')).toBe('ICU admitted');
    expect(humanizeColumn('CustomerAge')).toBe('Customer age');
    expect(humanizeColumn('')).toBe('');
  });
});

describe('formatAxisTick', () => {
  it('drops a midnight time and shortens long labels', () => {
    expect(formatAxisTick('2020-03-11 00:00:00')).toBe('2020-03-11');
    expect(formatAxisTick('2020-03-11T00:00:00Z')).toBe('2020-03-11');
    expect(formatAxisTick('Multiple Chronic Conditions', 10)).toBe('Multiple …');
    expect(formatAxisTick(null)).toBe('');
  });
});

describe('formatCompactNumber', () => {
  it('compacts large values and keeps small ones readable', () => {
    expect(formatCompactNumber(32_000_000)).toBe('32M');
    expect(formatCompactNumber(25_300, '$')).toBe('$25.3K');
    expect(formatCompactNumber(838.2363)).toBe('838.24');
    expect(formatCompactNumber('n/a')).toBe('n/a');
  });
});

describe('datasetLoadErrorMessage', () => {
  it('explains each failure in plain words', () => {
    expect(datasetLoadErrorMessage(404)).toMatch(/no longer on the server/);
    expect(datasetLoadErrorMessage(429)).toMatch(/busy/);
    expect(datasetLoadErrorMessage(null)).toMatch(/Could not reach the server/);
    expect(datasetLoadErrorMessage(500)).toMatch(/could not be completed/);
  });
});

describe('summarizeModel', () => {
  const automl = {
    problem_type: 'regression',
    train_size: 2000,
    test_size: 500,
    training_time_seconds: 9.42,
    best_model: {
      model: 'Random Forest', score: 0.9979, metric: 'R² Score', evaluation_scope: 'final_holdout', mae: 838.2363,
      feature_importance: [
        { feature: 'length_of_stay_days', importance: 0.2 },
        { feature: 'icu_admitted', importance: 0.6 },
        { feature: 'age', importance: 0 },
      ],
    },
    all_models: [
      { model: 'Linear Regression', score: 0.9806, metric: 'Validation R²' },
      { model: 'Random Forest', score: 0.9979, metric: 'R² Score' },
    ],
  };

  it('summarises the best model, its drivers and the comparison', () => {
    const m = summarizeModel(automl, 'total_treatment_cost_usd')!;
    expect(m.name).toBe('Random Forest');
    expect(m.scoreText).toBe('R² 1.00');
    expect(m.holdout).toBe(true);
    expect(m.details).toContainEqual({ label: 'Predicts', value: 'Total treatment cost (USD)' });
    expect(m.details).toContainEqual({ label: 'Train / test rows', value: '2,000 / 500' });
    expect(m.features.map((f) => f.name)).toEqual(['ICU admitted', 'Length of stay days']);
    expect(m.features[0].share).toBe(1);
    expect(m.compared.find((c) => c.best)?.name).toBe('Random Forest');
  });

  it('flags a near-perfect score as possible leakage', () => {
    expect(summarizeModel(automl)!.leakageSuspected).toBe(true);
    const modest = { ...automl, best_model: { ...automl.best_model, score: 0.82 } };
    expect(summarizeModel(modest)!.leakageSuspected).toBe(false);
  });

  it('shows classification scores as percentages and returns null without a model', () => {
    const cls = { problem_type: 'classification', best_model: { model: 'XGBoost', score: 0.873 } };
    expect(summarizeModel(cls)!.scoreText).toBe('87.3%');
    expect(summarizeModel(null)).toBeNull();
    expect(summarizeModel({ best_model: {} })).toBeNull();
  });
});

describe('columnProfileRows', () => {
  it('lists columns in file order with type, missing share and distinct count', () => {
    const rows = columnProfileRows({
      columns: ['b_col', 'a_col'],
      column_stats: { a_col: { type: 'numeric', missing_pct: 2.5, unique_count: 10 }, b_col: { type: 'text' } },
    });
    expect(rows.map((r) => r.name)).toEqual(['b_col', 'a_col']);
    expect(rows[1]).toMatchObject({ label: 'A col', type: 'numeric', missingPct: 2.5, unique: 10 });
    expect(rows[0]).toMatchObject({ missingPct: 0, unique: null });
    expect(columnProfileRows(null)).toEqual([]);
  });
});

describe('insightItems', () => {
  it('prefers insights with severity and maps it to a tone', () => {
    const items = insightItems({
      ml_insights: {
        key_findings: ['plain'],
        insights_full: [{ text: 'A', severity: 'high' }, { text: 'B', severity: 'medium' }, { text: 'C' }],
      },
    });
    expect(items).toEqual([
      { text: 'A', tone: 'critical' }, { text: 'B', tone: 'warning' }, { text: 'C', tone: 'info' },
    ]);
    expect(insightItems({ ml_insights: { key_findings: ['plain'] } })).toEqual([{ text: 'plain', tone: 'info' }]);
    expect(insightItems({})).toEqual([]);
  });
});

describe('foldCategories', () => {
  it('keeps up to four slices and folds the rest into Other', () => {
    const data = [5, 4, 3, 2, 1].map((v, i) => ({ name: `c${i}`, value: v }));
    expect(foldCategories(data, 4)).toEqual([
      { name: 'c0', value: 5 }, { name: 'c1', value: 4 }, { name: 'c2', value: 3 }, { name: 'Other', value: 3 },
    ]);
    expect(foldCategories(data.slice(0, 3), 4)).toHaveLength(3);
  });
});

describe('isNumericCell', () => {
  it('treats only finite numbers as numeric', () => {
    expect(isNumericCell(3)).toBe(true);
    expect(isNumericCell('3')).toBe(false);
    expect(isNumericCell(Number.NaN)).toBe(false);
  });
});

describe('category colours', () => {
  it('gives each of the first six categories its own hue and never cycles', () => {
    const series = chartSeries(false);
    expect(new Set(series.slice(0, MAX_CATEGORY_COLORS).map((_, i) => categoryColor(series, i))).size).toBe(MAX_CATEGORY_COLORS);
    expect(categoryColor(series, MAX_CATEGORY_COLORS)).toBe('#94A3B8');
    expect(categoryColor(series, 1, 'Other')).toBe('#94A3B8');
  });

  it('keeps light and dark palettes the same length so a category keeps its slot', () => {
    expect(chartSeries(true)).toHaveLength(chartSeries(false).length);
  });

  it('picks a stable dataset accent from the palette', () => {
    expect(datasetAccent('covid.csv')).toBe(datasetAccent('covid.csv'));
    expect(chartSeries(false)).toContain(datasetAccent('anything.xlsx'));
  });
});
