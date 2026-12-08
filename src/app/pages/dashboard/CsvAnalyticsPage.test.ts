import { describe, expect, it } from 'vitest';
import { formatDatasetSize } from './CsvAnalyticsPage';

describe('formatDatasetSize', () => {
  it('returns pre-formatted size strings as-is', () => {
    expect(formatDatasetSize('4.2 KB')).toBe('4.2 KB');
    expect(formatDatasetSize('1.5 MB')).toBe('1.5 MB');
    expect(formatDatasetSize(' 12 KB ')).toBe('12 KB');
  });

  it('converts numeric byte counts and numeric strings to KB', () => {
    expect(formatDatasetSize(4096)).toBe('4 KB');
    expect(formatDatasetSize('4096')).toBe('4 KB');
    expect(formatDatasetSize(512)).toBe('1 KB');
  });

  it('returns Auto Size for null, undefined, empty, or zero', () => {
    expect(formatDatasetSize(null)).toBe('Auto Size');
    expect(formatDatasetSize(undefined)).toBe('Auto Size');
    expect(formatDatasetSize('')).toBe('Auto Size');
    expect(formatDatasetSize(0)).toBe('Auto Size');
  });
});
