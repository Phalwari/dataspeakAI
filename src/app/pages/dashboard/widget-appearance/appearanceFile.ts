import { normalizeAppearance, type WidgetAppearance } from "../../../../widget/appearance";

/** Import files larger than this are refused before parsing. */
export const MAX_IMPORT_BYTES = 64 * 1024;
export const EXPORT_FILE_NAME = "widget-appearance.json";

/** The normalized look as pretty JSON (it carries its own `version`). */
export function exportAppearance(appearance: WidgetAppearance): string {
  return JSON.stringify(normalizeAppearance(appearance), null, 2);
}

/** Key-order independent JSON, to tell whether normalizing changed anything. */
function stable(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(stable).join(",")}]`;
  if (value && typeof value === "object") {
    const obj = value as Record<string, unknown>;
    return `{${Object.keys(obj)
      .sort()
      .map((k) => `${JSON.stringify(k)}:${stable(obj[k])}`)
      .join(",")}}`;
  }
  return JSON.stringify(value);
}

export interface ImportedAppearance {
  appearance: WidgetAppearance;
  /** Some values were out of range, unknown or missing and were replaced. */
  adjusted: boolean;
}

/**
 * Read an exported look. Throws an Error with a readable message for anything that is
 * not one. The result is normalized; the server validates it again on save.
 */
export function parseAppearanceFile(text: string, fallbackPrimary?: string): ImportedAppearance {
  if (new Blob([text]).size > MAX_IMPORT_BYTES) {
    throw new Error("That file is too large to be a widget look (64 KB at most).");
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new Error("That file is not valid JSON.");
  }
  if (
    !parsed ||
    typeof parsed !== "object" ||
    Array.isArray(parsed) ||
    !["colors", "shape", "typography", "branding"].some((k) => k in (parsed as Record<string, unknown>))
  ) {
    throw new Error("That file is not a widget look exported from DataSpeakAI.");
  }
  const appearance = normalizeAppearance(parsed, fallbackPrimary);
  return { appearance, adjusted: stable(appearance) !== stable(parsed) };
}
