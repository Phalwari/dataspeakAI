import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { HourlyActivityCard } from "./HourlyActivityCard";

const utc = (entries: Record<number, number>) => Array.from({ length: 24 }, (_, h) => entries[h] ?? 0);

describe("HourlyActivityCard", () => {
  it("shows the busiest local hour, the time zone and the time-of-day split", () => {
    const html = renderToStaticMarkup(
      <HourlyActivityCard hourlyUtc={utc({ 9: 5, 3: 1 })} periodLabel="Last 7 days" offsetMinutes={300} />,
    );
    expect(html).toContain("Hourly Activity Pattern");
    expect(html).toContain("your local time (UTC+5)");
    expect(html).toContain("14:00–15:00"); // 09 UTC in Pakistan
    expect(html).toContain("5 queries");
    expect(html).toContain("Afternoon");
    expect(html).toContain('aria-label="Questions by time of day"');
    expect(html).not.toContain("No questions in this period yet");
  });

  it("offers an accessible table of every hour", () => {
    const html = renderToStaticMarkup(<HourlyActivityCard hourlyUtc={utc({ 0: 2 })} periodLabel="Last 24 hours" offsetMinutes={0} />);
    expect(html).toContain('class="sr-only"');
    expect((html.match(/<tr>/g) ?? []).length).toBe(25); // header + 24 hours
    expect(html).toContain("2 queries");
  });

  it("explains an empty period instead of drawing a flat line", () => {
    const html = renderToStaticMarkup(<HourlyActivityCard hourlyUtc={utc({})} periodLabel="Last 30 days" offsetMinutes={0} />);
    expect(html).toContain("No questions in this period yet");
    expect(html).not.toContain("Busiest");
    expect(html).toContain("No questions in last 30 days.");
  });

  it("still works with an older backend that sends six 4-hour buckets", () => {
    const html = renderToStaticMarkup(
      <HourlyActivityCard
        hourlyBuckets={[
          { hour: "00:00", queries: 0 },
          { hour: "04:00", queries: 0 },
          { hour: "08:00", queries: 7 },
          { hour: "12:00", queries: 2 },
          { hour: "16:00", queries: 0 },
          { hour: "20:00", queries: 0 },
        ]}
        periodLabel="Last 7 days"
        offsetMinutes={300}
      />,
    );
    expect(html).toContain("server time (UTC)");
    expect(html).toContain("08:00–12:00");
    expect(html).toContain("7 queries");
    expect(html).not.toContain("Questions by time of day");
  });
});
