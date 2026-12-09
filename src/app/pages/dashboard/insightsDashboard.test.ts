import { describe, it, expect } from 'vitest';
import {
  appliedFilterLabel, buildDrilldownRequest, buildPeriodComparison, dateRangeLabel,
  formatCompact, formatValue, normalizeRecommendations, reasonLabel, selectTrendChart,
  sparklineFor, splitCharts, splitKpis,
} from './insightsDashboard';

const revenueTrend = {
  id: 'rev_trend', kind: 'trend', type: 'line', table: 'Order Details', semantic: 'revenue',
  aggregation: 'sum', format: 'currency', grain: 'month', date_table: 'Orders', date_column: 'OrderDate',
  y_label: 'Revenue', status: 'available',
  data: [
    { name: '2024-01', value: 100 }, { name: '2024-02', value: 200 },
    { name: '2024-03', value: 150 }, { name: '2024-04', value: 300 }, { name: '2024-05', value: 10 },
  ],
};
const categoryBreakdown = {
  id: 'rev_by_cat', kind: 'breakdown', type: 'bar', table: 'Order Details', dimension: 'CategoryName',
  dimension_table: 'Categories', status: 'available', format: 'currency',
  data: [{ name: 'Beverages', value: 500 }, { name: 'Other', value: 20, is_other: true }],
};

describe('splitKpis', () => {
  it('caps headline cards at 8 and keeps the rest for the detail table', () => {
    const metrics = Array.from({ length: 12 }, (_, i) => ({ id: `m${i}`, tier: 'headline', value: i, status: 'available' }));
    metrics.push({ id: 'd', tier: 'detail', value: 1, status: 'available' } as any);
    const { headline, detail } = splitKpis(metrics);
    expect(headline).toHaveLength(8);
    expect(detail).toHaveLength(5);
  });

  it('never makes a card from a trend or breakdown series', () => {
    const { headline, detail } = splitKpis([
      { id: 'a', tier: 'headline', value: 5 },
      { id: 't', tier: 'headline', kind: 'trend', value: [{ name: 'x', value: 1 }] },
    ]);
    expect(headline.map((m) => m.id)).toEqual(['a']);
    expect(detail).toEqual([]);
  });

  it('uses available metrics as headlines when the payload has no tier', () => {
    const { headline, detail } = splitKpis([
      { id: 'bad', status: 'unavailable', reason: 'query_failed', value: null },
      { id: 'ok', status: 'available', value: 3 },
    ]);
    expect(headline.map((m) => m.id)).toEqual(['ok']);
    expect(detail.map((m) => m.id)).toEqual(['bad']);
  });
});

describe('reasons and charts', () => {
  it('labels every backend reason', () => {
    for (const reason of ['budget_exceeded', 'missing_relationship', 'filter_not_applicable', 'too_few_periods']) {
      expect(reasonLabel(reason)).not.toBe('Metric unavailable');
    }
    expect(reasonLabel('something_new')).toBe('Metric unavailable');
  });

  it('draws only charts with data and lists the others with a reason', () => {
    const { available, unavailable } = splitCharts({
      charts: [
        revenueTrend,
        { title: 'Empty', status: 'unavailable', reason: 'query_failed', data: [] },
      ],
      data_quality: { unavailable_charts: [{ title: 'Orders by month', reason: 'too_few_periods' }] },
    });
    expect(available).toEqual([revenueTrend]);
    expect(unavailable).toEqual([
      { title: 'Empty', reason: 'Database query failed' },
      { title: 'Orders by month', reason: 'Only one period of data' },
    ]);
  });
});

describe('formatting', () => {
  it('formats currency, percent and integers', () => {
    expect(formatValue(1234.5, 'currency')).toBe('$1,234.50');
    expect(formatValue(0.15, 'percent')).toBe('15%');
    expect(formatValue(42, 'percent')).toBe('42%');
    expect(formatValue(1234.4, 'integer')).toBe('1,234');
    expect(formatValue(null, 'currency')).toBe('—');
  });

  it('shortens axis values', () => {
    expect(formatCompact(1500)).toBe('1.5K');
    expect(formatCompact(2_400_000, 'currency')).toBe('$2.4M');
    expect(formatCompact(448_386_633, 'currency')).toBe('$448M');
    expect(formatCompact(12)).toBe('12');
  });
});

describe('period comparison', () => {
  it('drops a partial last period and compares complete ones', () => {
    const rows = buildPeriodComparison({ ...revenueTrend, partial_last_period: true });
    expect(rows[0]).toMatchObject({ current: 300, previous: 150, change_pct: 100 });
    expect(rows[0].metric).toContain('2024-04 vs 2024-03');
    expect(rows[0].note).toBeTruthy();
    // Baseline is the average of the three periods before the latest one, not including it.
    expect(rows[2]).toMatchObject({ current: 300, previous: 150 });
  });

  it('gives no percentage when the previous period is zero', () => {
    const rows = buildPeriodComparison({ ...revenueTrend, data: [{ name: 'a', value: 0 }, { name: 'b', value: 5 }] });
    expect(rows[0].change_pct).toBeNull();
  });

  it('prefers the revenue trend', () => {
    const countTrend = { ...revenueTrend, id: 'orders', semantic: null, aggregation: 'count' };
    expect(selectTrendChart([countTrend, revenueTrend])).toBe(revenueTrend);
    expect(selectTrendChart([categoryBreakdown])).toBeNull();
  });
});

describe('drilldown', () => {
  it('filters the dimension table by the clicked category', () => {
    expect(buildDrilldownRequest(categoryBreakdown, 'Beverages')).toEqual({
      table: 'Categories', filter: { CategoryName: 'Beverages' }, filterLabel: 'Beverages',
    });
  });

  it('filters the date table by month for a monthly trend', () => {
    expect(buildDrilldownRequest(revenueTrend, '2024-02')).toEqual({
      table: 'Orders', filter: { OrderDate: '2024-02' }, filterLabel: '2024-02',
    });
  });

  it('has no single filter for "Other" or a weekly bucket', () => {
    expect(buildDrilldownRequest(categoryBreakdown, 'Other', null, { is_other: true })).toBeNull();
    expect(buildDrilldownRequest({ ...revenueTrend, grain: 'week' }, '2024-02-05')).toBeNull();
  });

  it('opens the source table for "all records" and keeps a filter on the same table', () => {
    expect(buildDrilldownRequest(categoryBreakdown, null)).toEqual({
      table: 'Order Details', filter: {}, filterLabel: 'All records',
    });
    expect(buildDrilldownRequest(revenueTrend, '2024-02', { column: 'Orders.ShipCountry', value: 'France' })).toEqual({
      table: 'Orders', filter: { OrderDate: '2024-02', ShipCountry: 'France' }, filterLabel: '2024-02',
    });
    expect(buildDrilldownRequest(categoryBreakdown, 'Beverages', { column: 'Orders.ShipCountry', value: 'France' })?.filter)
      .toEqual({ CategoryName: 'Beverages' });
  });
});

describe('card helpers', () => {
  it('matches a sparkline only to the trend of the same table and measure', () => {
    const countTrend = { ...revenueTrend, table: 'Orders', semantic: null, aggregation: 'count' };
    const charts = [revenueTrend, countTrend];
    expect(sparklineFor({ table: 'Order Details', semantic: 'revenue', kind: 'sum' }, charts)).toHaveLength(5);
    expect(sparklineFor({ table: 'Orders', kind: 'count' }, charts)).toHaveLength(5);
    expect(sparklineFor({ table: 'Customers', kind: 'count' }, charts)).toBeNull();
    expect(sparklineFor({ table: 'Order Details', semantic: 'quantity', kind: 'sum' }, charts)).toBeNull();
  });

  it('labels the applied date range and filter from the response', () => {
    expect(dateRangeLabel({})).toBe('All dates');
    expect(dateRangeLabel({ applied_date_from: '2024-01-01', applied_date_to: '2024-03-31' })).toMatch(/2024.*2024/);
    expect(appliedFilterLabel({
      applied_filter_column: 'Orders.ShipCountry', applied_filter_value: 'France',
      dimension_filters: [{ column: 'Orders.ShipCountry', label: 'Ship country' }],
    })).toBe('Ship country: France');
    expect(appliedFilterLabel({ applied_filter_column: null })).toBeNull();
  });

  it('turns AI findings and recommendation strings into cards', () => {
    const recs = normalizeRecommendations({
      strategic_insights: [{ title: 'Beverages lead', finding: 'Top category', impact: 'High' }],
      playbook: { tactical_recommendations: ['Stock more beverages', 'Review freight'] },
      insights: ['Stock more beverages', 'Review freight'],
    });
    expect(recs).toEqual([
      { title: 'Beverages lead', description: 'Top category', impact: 'High', suggested_action: 'Stock more beverages' },
      { title: 'Recommendation', description: 'Review freight', impact: 'Medium' },
    ]);
    expect(normalizeRecommendations({ insights: [{ title: 'Legacy', description: 'x', impact: 'Low' }] })[0].title).toBe('Legacy');
  });
});
