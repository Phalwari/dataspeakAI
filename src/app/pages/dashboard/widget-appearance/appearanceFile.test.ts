import { describe, expect, it } from "vitest";
import { defaultAppearance, normalizeAppearance } from "../../../../widget/appearance";
import { exportAppearance, MAX_IMPORT_BYTES, parseAppearanceFile } from "./appearanceFile";

describe("appearance export / import", () => {
  it("round-trips a look without changes", () => {
    const look = normalizeAppearance({
      colors: { primary: "#be123c" },
      typography: { font: "google:Lora" },
      shape: { panel_style: "glass", launcher_shape: "pill" },
      branding: { starter_questions: ["Opening hours?"], logo_url: "https://brand.example/logo.png" },
      behavior: { teaser: { enabled: true, delay_seconds: 4 }, page_rules: { mode: "except", paths: ["/checkout*"] } },
    });
    const { appearance, adjusted } = parseAppearanceFile(exportAppearance(look));
    expect(appearance).toEqual(look);
    expect(adjusted).toBe(false);
  });

  it("adjusts out-of-range and unknown values and says so", () => {
    const raw = { ...defaultAppearance(), shape: { ...defaultAppearance().shape, panel_radius: 999 }, extra: true };
    const { appearance, adjusted } = parseAppearanceFile(JSON.stringify(raw));
    expect(appearance.shape.panel_radius).toBe(28);
    expect(adjusted).toBe(true);
  });

  it("rejects files that are not a widget look", () => {
    expect(() => parseAppearanceFile("not json")).toThrow(/valid JSON/);
    expect(() => parseAppearanceFile("[1,2]")).toThrow(/not a widget look/);
    expect(() => parseAppearanceFile('{"hello":"world"}')).toThrow(/not a widget look/);
    expect(() => parseAppearanceFile(" ".repeat(MAX_IMPORT_BYTES + 1) + "{}")).toThrow(/too large/);
  });
});
