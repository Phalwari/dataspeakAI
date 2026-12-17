// @ts-expect-error Vitest executes in Node; @types/node is omitted from tsconfig.json
import fs from "node:fs";
import { describe, expect, it } from "vitest";

const REQUIRED_TOKENS = [
  "--background",
  "--sidebar",
  "--card",
  "--popover",
  "--muted",
  "--border",
  "--foreground",
  "--muted-foreground",
  "--primary",
  "--primary-foreground",
  "--destructive",
] as const;

function extractBlock(css: string, selector: string): string {
  const normalized = css.replace(/\r\n/g, "\n");
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = normalized.match(new RegExp(`^${escaped}\\s*\\{([\\s\\S]*?)\\n\\}`, "m"));
  if (!match) {
    throw new Error(`Could not find CSS block for selector: ${selector}`);
  }
  return match[1];
}

function parseHexTokens(block: string): Record<string, string> {
  const tokens: Record<string, string> = {};
  const regex = /(--[a-z0-9-]+)\s*:\s*([^;]+);/gi;
  for (const match of block.matchAll(regex)) {
    tokens[match[1]] = match[2].trim();
  }
  return tokens;
}

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace("#", "");
  if (clean.length !== 6) {
    throw new Error(`Expected 6-digit hex color, got: ${hex}`);
  }
  const num = Number.parseInt(clean, 16);
  return [(num >> 16) & 255, (num >> 8) & 255, num & 255];
}

function relativeLuminance([r, g, b]: [number, number, number]): number {
  const [rs, gs, bs] = [r, g, b].map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * rs + 0.7152 * gs + 0.0722 * bs;
}

function contrastRatio(hexA: string, hexB: string): number {
  const lumA = relativeLuminance(hexToRgb(hexA));
  const lumB = relativeLuminance(hexToRgb(hexB));
  const lighter = Math.max(lumA, lumB);
  const darker = Math.min(lumA, lumB);
  return (lighter + 0.05) / (darker + 0.05);
}

describe("Precision Data Instrument token & typography contracts", () => {
  const themeCss = fs.readFileSync("src/styles/theme.css", "utf8");
  const fontsCss = fs.readFileSync("src/styles/fonts.css", "utf8");
  const lightTokens = parseHexTokens(extractBlock(themeCss, ":root"));
  const darkTokens = parseHexTokens(extractBlock(themeCss, ".dark"));

  it("defines all required semantic tokens in both :root and .dark", () => {
    for (const token of REQUIRED_TOKENS) {
      expect(lightTokens[token], `Missing ${token} in :root`).toBeTruthy();
      expect(darkTokens[token], `Missing ${token} in .dark`).toBeTruthy();
    }
  });

  it("eliminates legacy neon cyan/violet tokens (#3DF5FF, #9D5CFF) from theme.css", () => {
    expect(themeCss.toLowerCase()).not.toContain("#3df5ff");
    expect(themeCss.toLowerCase()).not.toContain("#9d5cff");
  });

  it("meets WCAG 2.1 AA contrast (>= 4.5:1) for :root and .dark foreground/primary pairs", () => {
    for (const [mode, tokens] of [
      ["light (:root)", lightTokens],
      ["dark (.dark)", darkTokens],
    ] as const) {
      expect(contrastRatio(tokens["--foreground"], tokens["--background"]), `${mode} fg/bg`).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(tokens["--foreground"], tokens["--card"]), `${mode} fg/card`).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(tokens["--muted-foreground"], tokens["--background"]), `${mode} muted/bg`).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(tokens["--muted-foreground"], tokens["--card"]), `${mode} muted/card`).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(tokens["--primary-foreground"], tokens["--primary"]), `${mode} primary`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("self-hosts IBM Plex Sans and JetBrains Mono in fonts.css with zero external URLs", () => {
    expect(fontsCss).toContain('"IBM Plex Sans"');
    expect(fontsCss).toContain('"JetBrains Mono"');
    expect(fontsCss).toContain('url("/fonts/ibm-plex-sans-latin.woff2")');
    expect(fontsCss).toContain('url("/fonts/jetbrains-mono-latin.woff2")');
    expect(fontsCss).not.toContain("Space Grotesk");
    expect(fontsCss).not.toMatch(/https?:\/\//i);
  });
});
