import { describe, expect, it } from "vitest";
import { buildHourlyActivity, hasHourlyUtc, hourLabel, localOffsetMinutes, zoneLabel } from "./hourlyActivity";

const utc = (entries: Record<number, number>) => Array.from({ length: 24 }, (_, h) => entries[h] ?? 0);

describe("hourly activity", () => {
  it("keeps UTC hours as they are at offset 0", () => {
    const a = buildHourlyActivity(utc({ 9: 3, 14: 5 }), 0);
    expect(a.bars).toHaveLength(24);
    expect(a.bars[9].queries).toBe(3);
    expect(a.bars[14].queries).toBe(5);
    expect(a.total).toBe(8);
    expect(a.zoneLabel).toBe("UTC");
  });

  it("shifts UTC counts into Pakistan time (UTC+5)", () => {
    const a = buildHourlyActivity(utc({ 9: 3, 22: 2 }), 300);
    expect(a.bars[14].queries).toBe(3); // 09 UTC = 14 local
    expect(a.bars[3].queries).toBe(2); // 22 UTC wraps to 03 local
    expect(a.bars[9].queries).toBe(0);
    expect(a.zoneLabel).toBe("UTC+5");
    expect(a.approximate).toBe(false);
  });

  it("shifts west of UTC and wraps the other way", () => {
    const a = buildHourlyActivity(utc({ 2: 4 }), -300); // UTC-5
    expect(a.bars[21].queries).toBe(4);
    expect(a.zoneLabel).toBe("UTC-5");
  });

  it("rounds half-hour zones and says so", () => {
    const a = buildHourlyActivity(utc({ 10: 1 }), 330); // India UTC+5:30 -> +6 hours
    expect(a.bars[16].queries).toBe(1);
    expect(a.approximate).toBe(true);
  });

  it("finds the busiest hour, earliest on a tie", () => {
    const a = buildHourlyActivity(utc({ 8: 4, 15: 4, 20: 1 }), 0);
    expect(a.peak?.hour).toBe(8);
    expect(a.peak?.label).toBe("08:00");
  });

  it("splits the day into night, morning, afternoon and evening", () => {
    const a = buildHourlyActivity(utc({ 1: 1, 7: 2, 13: 3, 19: 4 }), 0);
    expect(a.parts.map((p) => [p.key, p.queries])).toEqual([
      ["night", 1],
      ["morning", 2],
      ["afternoon", 3],
      ["evening", 4],
    ]);
    expect(a.parts.map((p) => p.share)).toEqual([10, 20, 30, 40]);
  });

  it("handles no activity without a peak or division by zero", () => {
    const a = buildHourlyActivity(utc({}), 300);
    expect(a.total).toBe(0);
    expect(a.peak).toBeNull();
    expect(a.parts.every((p) => p.share === 0)).toBe(true);
  });

  it("treats missing, negative and non-numeric values as zero", () => {
    const a = buildHourlyActivity([5, -2, Number.NaN] as number[], 0);
    expect(a.bars).toHaveLength(24);
    expect(a.total).toBe(5);
    expect(buildHourlyActivity(null, 0).total).toBe(0);
  });

  it("formats labels and zones", () => {
    expect(hourLabel(0)).toBe("00:00");
    expect(hourLabel(17)).toBe("17:00");
    expect(zoneLabel(-210)).toBe("UTC-3:30");
    expect(zoneLabel(345)).toBe("UTC+5:45");
    expect(localOffsetMinutes(new Date())).toBe(-new Date().getTimezoneOffset());
  });

  it("recognises the 24-hour payload and rejects the old 6-bucket one", () => {
    expect(hasHourlyUtc(utc({}))).toBe(true);
    expect(hasHourlyUtc([1, 2, 3, 4, 5, 6])).toBe(false);
    expect(hasHourlyUtc(undefined)).toBe(false);
  });
});
