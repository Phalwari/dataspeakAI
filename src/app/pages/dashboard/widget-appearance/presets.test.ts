import { describe, expect, it } from "vitest";
import { defaultAppearance, normalizeAppearance } from "../../../../widget/appearance";
import { APPEARANCE_PRESETS, applyPreset } from "./presets";

describe("appearance presets", () => {
  it("are all valid appearances with unique ids", () => {
    const ids = new Set<string>();
    for (const preset of APPEARANCE_PRESETS) {
      expect(normalizeAppearance(preset.appearance)).toEqual(preset.appearance);
      expect(preset.appearance.preset).toBe(preset.id);
      ids.add(preset.id);
    }
    expect(ids.size).toBe(APPEARANCE_PRESETS.length);
    expect(APPEARANCE_PRESETS.length).toBe(10);
    expect(APPEARANCE_PRESETS.find((p) => p.id === "glass")!.appearance.shape.panel_style).toBe("glass");
  });

  it("keep the user's branding, texts and placement when applied", () => {
    const current = defaultAppearance("#ff0000");
    current.branding.subtitle = "We answer in minutes";
    current.branding.starter_questions = ["Where is my order?"];
    current.branding.logo_url = "https://brand.example/logo.png";
    current.shape.position = "bottom-left";
    current.shape.offset_x = 40;

    const corporate = APPEARANCE_PRESETS.find((p) => p.id === "corporate")!;
    const next = applyPreset(current, corporate);

    expect(next.colors).toEqual(corporate.appearance.colors);
    expect(next.shape.launcher_shape).toBe("square");
    expect(next.shape.position).toBe("bottom-left");
    expect(next.shape.offset_x).toBe(40);
    expect(next.branding).toEqual(current.branding);
    expect(next.preset).toBe("corporate");
  });

  it("keep the widget's behavior when applied", () => {
    const current = defaultAppearance("#ff0000");
    current.behavior.teaser = { enabled: true, delay_seconds: 9, text: "Need a hand?", frequency: "day" };
    current.behavior.page_rules = { mode: "except", paths: ["/checkout*"] };
    const next = applyPreset(current, APPEARANCE_PRESETS.find((p) => p.id === "glass")!);
    expect(next.behavior).toEqual(current.behavior);
    expect(next.shape.panel_style).toBe("glass");
  });
});
