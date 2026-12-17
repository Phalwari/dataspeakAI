import { useTheme } from "next-themes";

/**
 * Precision Data Instrument chart palette.
 *
 * Categorical slots are assigned in this fixed order and never cycled. Both
 * orders pass the dataviz validator on the adjacent pairlist (lightness band,
 * chroma floor, CVD >= 8, normal-vision >= 15, contrast >= 3:1).
 * Past six categories, fold the rest into "Other" (OTHER_COLOR).
 */
export const CHART_SERIES_LIGHT = ["#0089A3", "#6A4CE2", "#C77700", "#D6336C", "#2F6FD6", "#00873A"] as const;
export const CHART_SERIES_DARK = ["#14AFC2", "#9466F2", "#D98A1E", "#E24D8B", "#5B7CF0", "#0AAC6E"] as const;

export const OTHER_COLOR = { light: "#64748B", dark: "#64748B" } as const;

export interface ChartTheme {
  dark: boolean;
  series: readonly string[];
  /** Single-series accent (slot 1). */
  accent: string;
  /** Brand accent for sparklines / single-line trends. */
  brand: string;
  grid: string;
  axis: string;
  tooltipBg: string;
  tooltipBorder: string;
  text: string;
  other: string;
}

export function chartTheme(dark: boolean): ChartTheme {
  return dark
    ? {
        dark: true,
        series: CHART_SERIES_DARK,
        accent: CHART_SERIES_DARK[0],
        brand: "#38BDF8",
        grid: "#1F2737",
        axis: "#94A3B8",
        tooltipBg: "#171E2B",
        tooltipBorder: "#2A3549",
        text: "#EEF2F8",
        other: OTHER_COLOR.dark,
      }
    : {
        dark: false,
        series: CHART_SERIES_LIGHT,
        accent: CHART_SERIES_LIGHT[0],
        brand: "#0B7285",
        grid: "#E2E6EF",
        axis: "#4E586D",
        tooltipBg: "#FFFFFF",
        tooltipBorder: "#E2E6EF",
        text: "#0B0F19",
        other: OTHER_COLOR.light,
      };
}

/** Colour for category `index` in a fixed order; past six it is "Other". */
export function seriesColor(theme: ChartTheme, index: number): string {
  return index < theme.series.length ? theme.series[index] : theme.other;
}

export function useChartTheme(): ChartTheme {
  const { resolvedTheme } = useTheme();
  return chartTheme(resolvedTheme === "dark");
}
