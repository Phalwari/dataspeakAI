import {
  defaultAppearance,
  normalizeAppearance,
  type WidgetAppearance,
} from "../../../../widget/appearance";

export interface AppearancePreset {
  id: string;
  name: string;
  description: string;
  appearance: WidgetAppearance;
}

type PresetSpec = {
  mode?: WidgetAppearance["mode"];
  colors?: Partial<WidgetAppearance["colors"]>;
  typography?: Partial<WidgetAppearance["typography"]>;
  shape?: Partial<WidgetAppearance["shape"]>;
};

function build(id: string, primary: string, spec: PresetSpec): WidgetAppearance {
  const base = defaultAppearance(primary);
  return normalizeAppearance({
    ...base,
    preset: id,
    mode: spec.mode ?? base.mode,
    colors: { ...base.colors, ...spec.colors },
    typography: { ...base.typography, ...spec.typography },
    shape: { ...base.shape, ...spec.shape },
  });
}

export const APPEARANCE_PRESETS: AppearancePreset[] = [
  {
    id: "classic",
    name: "Classic",
    description: "Bright gradient header, rounded bubbles.",
    appearance: build("classic", "#3b82f6", {}),
  },
  {
    id: "minimal",
    name: "Minimal",
    description: "Clean white header, thin borders, no gradients.",
    appearance: build("minimal", "#111827", {
      colors: { bot_bubble: "#f5f5f5", border: "#e5e5e5", user_bubble: "#111827" },
      typography: { font: "google:Inter", heading_weight: 600 },
      shape: { header_style: "minimal", panel_radius: 14, bubble_radius: 12, shadow: "soft", launcher_shape: "rounded" },
    }),
  },
  {
    id: "midnight",
    name: "Midnight",
    description: "Dark panel with a violet accent.",
    appearance: build("midnight", "#8b5cf6", {
      mode: "dark",
      colors: { header_bg: "#1e1b4b", launcher_bg: "#7c3aed", user_bubble: "#7c3aed" },
      typography: { font: "google:Manrope", heading_weight: 700 },
      shape: { header_style: "solid", shadow: "strong" },
    }),
  },
  {
    id: "corporate",
    name: "Corporate",
    description: "Navy, square corners, compact spacing.",
    appearance: build("corporate", "#1e3a8a", {
      colors: { bot_bubble: "#eef2f7", border: "#d6dde8" },
      typography: { font: "google:IBM Plex Sans", base_size: 14, heading_weight: 600 },
      shape: {
        header_style: "solid",
        panel_radius: 6,
        bubble_radius: 6,
        launcher_shape: "square",
        density: "compact",
        launcher_icon: "headset",
      },
    }),
  },
  {
    id: "friendly",
    name: "Friendly",
    description: "Soft teal, extra-round shapes, pill launcher.",
    appearance: build("friendly", "#0d9488", {
      colors: { bot_bubble: "#ecfdf5", border: "#ccfbf1" },
      typography: { font: "google:Nunito", base_size: 15, heading_weight: 800 },
      shape: { panel_radius: 28, bubble_radius: 22, launcher_shape: "pill", launcher_icon: "sparkle" },
    }),
  },
  {
    id: "playful",
    name: "Playful",
    description: "Warm coral with a bold rounded type.",
    appearance: build("playful", "#f43f5e", {
      colors: { bot_bubble: "#fff1f2", border: "#ffe4e6" },
      typography: { font: "google:Poppins", heading_weight: 700 },
      shape: { panel_radius: 24, bubble_radius: 20, launcher_icon: "sparkle", shadow: "strong" },
    }),
  },
  {
    id: "mono",
    name: "Mono",
    description: "Black and white, follows the visitor's dark mode.",
    appearance: build("mono", "#18181b", {
      mode: "auto",
      colors: { bot_bubble: "#f4f4f5", border: "#e4e4e7" },
      typography: { font: "google:Space Grotesk", heading_weight: 600 },
      shape: { header_style: "solid", panel_radius: 10, bubble_radius: 10, launcher_shape: "rounded", shadow: "none" },
    }),
  },
  {
    id: "forest",
    name: "Forest",
    description: "Deep green with a serif headline feel.",
    appearance: build("forest", "#166534", {
      colors: { bot_bubble: "#f0fdf4", border: "#dcfce7", header_bg: "#14532d" },
      typography: { font: "google:Lora", base_size: 15, heading_weight: 700 },
      shape: { header_style: "solid", panel_radius: 18, bubble_radius: 14, launcher_icon: "help" },
    }),
  },
  {
    id: "glass",
    name: "Glass",
    description: "Frosted see-through panel over your page.",
    appearance: build("glass", "#0ea5e9", {
      colors: { bot_bubble: "#f0f9ff", border: "#e0f2fe", input_bg: "#f8fafc" },
      typography: { font: "google:Outfit", heading_weight: 600 },
      shape: { panel_style: "glass", header_style: "gradient", panel_radius: 24, bubble_radius: 18, shadow: "strong" },
    }),
  },
  {
    id: "rounded",
    name: "Rounded",
    description: "Pillowy corners everywhere, soft indigo.",
    appearance: build("rounded", "#6366f1", {
      colors: { bot_bubble: "#eef2ff", border: "#e0e7ff" },
      typography: { font: "google:DM Sans", base_size: 15, heading_weight: 700 },
      shape: { panel_radius: 28, bubble_radius: 24, launcher_shape: "circle", launcher_size: 62, density: "comfortable" },
    }),
  },
];

/**
 * Apply a preset's look while keeping what the user wrote: logo, avatar, texts,
 * starter questions, the "Powered by" choice, where the launcher sits, and how the
 * widget behaves (teaser, sound, mobile, page rules).
 */
export function applyPreset(current: WidgetAppearance, preset: AppearancePreset): WidgetAppearance {
  const p = preset.appearance;
  return {
    ...p,
    preset: preset.id,
    shape: {
      ...p.shape,
      position: current.shape.position,
      offset_x: current.shape.offset_x,
      offset_y: current.shape.offset_y,
      launcher_label: current.shape.launcher_label,
      launcher_icon: current.shape.launcher_icon === "logo" ? "logo" : p.shape.launcher_icon,
    },
    branding: { ...current.branding },
    behavior: current.behavior,
  };
}
