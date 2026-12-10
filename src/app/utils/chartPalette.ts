import { useTheme } from "next-themes";

/**
 * Calm Cosmic chart palette (Direction C).
 *
 * Categorical slots are assigned in this fixed order and never cycled. Both
 * orders pass the dataviz validator on the adjacent pairlist (lightness band,
 * chroma floor, CVD >= 8, normal-vision >= 15, contrast >= 3:1):
 *   light on #FFFFFF: worst adjacent CVD dE 11.3, normal-vision 18.7
 *   dark  on #0A0D1C: worst adjacent CVD dE 14.2, normal-vision 20.4
 * The bright brand cyan (#3DF5FF) sits above the dark lightness band, so it is
 * kept for UI accents and sparklines, not for categorical fills.
 * Past six categories, fold the rest into "Other" (OTHER_COLOR).
 */
export const CHART_SERIES_LIGHT = ["#0089A3", "#6A4CE2", "#C77700", "#D6336C", "#2F6FD6", "#00873A"] as const;
export const CHART_SERIES_DARK = ["#14AFC2", "#9466F2", "#D98A1E", "#E24D8B", "#5B7CF0", "#0AAC6E"] as const;

export const OTHER_COLOR = { light: "#8A90AD", dark: "#5A6290" } as const;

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
        brand: "#3DF5FF",
        grid: "#141A38",
        axis: "#7F87AE",
        tooltipBg: "#0F1330",
        tooltipBorder: "#2A3263",
        text: "#EEF1FF",
        other: OTHER_COLOR.dark,
      }
    : {
        dark: false,
        series: CHART_SERIES_LIGHT,
        accent: CHART_SERIES_LIGHT[0],
        brand: "#00788A",
        grid: "#E8EBF4",
        axis: "#4E5576",
        tooltipBg: "#FFFFFF",
        tooltipBorder: "#DDE1EF",
        text: "#0B0E1F",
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
