/**
 * Shared SEO & structured-data contract constants and validators.
 * Reused by SEO-0 contract tests and SEO-1 routeMeta/schemaBuilders.
 */

export const CANONICAL_ORIGIN = "https://www.dataspeak.live" as const;

export const TITLE_MIN_LEN = 50;
export const TITLE_MAX_LEN = 60;
export const DESCRIPTION_MIN_LEN = 140;
export const DESCRIPTION_MAX_LEN = 160;

export const BANNED_SCHEMA_TYPES = ["FAQPage", "HowTo"] as const;

export interface SeoRouteMetaEntry {
  path: string;
  title: string;
  description: string;
  canonicalPath: string;
  ogImage: string;
  indexable: boolean;
  priority?: number;
  changefreq?: "daily" | "weekly" | "monthly" | "yearly";
  lastmod?: string;
}

export function validateRouteMetaRegistry(entries: readonly SeoRouteMetaEntry[]): string[] {
  const errors: string[] = [];
  if (entries.length === 0) {
    return ["Route metadata registry must not be empty"];
  }

  const seenPaths = new Set<string>();
  const seenTitles = new Set<string>();
  const seenDescriptions = new Set<string>();
  const seenCanonicals = new Set<string>();

  for (const entry of entries) {
    if (seenPaths.has(entry.path)) {
      errors.push(`Duplicate route path: ${entry.path}`);
    }
    seenPaths.add(entry.path);

    if (!entry.canonicalPath.startsWith("/")) {
      errors.push(`canonicalPath must start with '/': ${entry.canonicalPath}`);
    } else if (entry.canonicalPath.length > 1 && entry.canonicalPath.endsWith("/")) {
      errors.push(`canonicalPath must not have trailing slash: ${entry.canonicalPath}`);
    }

    if (
      !entry.ogImage.startsWith("/") &&
      !entry.ogImage.startsWith(`${CANONICAL_ORIGIN}/`)
    ) {
      errors.push(`ogImage must be root-relative or under ${CANONICAL_ORIGIN}: ${entry.ogImage}`);
    }

    if (!entry.indexable) continue;

    const title = entry.title.trim();
    if (title.length < TITLE_MIN_LEN || title.length > TITLE_MAX_LEN) {
      errors.push(
        `Title length ${title.length} outside ${TITLE_MIN_LEN}-${TITLE_MAX_LEN} for ${entry.path}`
      );
    }
    if (seenTitles.has(title)) {
      errors.push(`Duplicate title across indexable routes: '${title}'`);
    }
    seenTitles.add(title);

    const desc = entry.description.trim();
    if (desc.length < DESCRIPTION_MIN_LEN || desc.length > DESCRIPTION_MAX_LEN) {
      errors.push(
        `Description length ${desc.length} outside ${DESCRIPTION_MIN_LEN}-${DESCRIPTION_MAX_LEN} for ${entry.path}`
      );
    }
    if (seenDescriptions.has(desc)) {
      errors.push(`Duplicate description across indexable routes: ${entry.path}`);
    }
    seenDescriptions.add(desc);

    if (seenCanonicals.has(entry.canonicalPath)) {
      errors.push(`Duplicate canonicalPath across indexable routes: ${entry.canonicalPath}`);
    }
    seenCanonicals.add(entry.canonicalPath);
  }

  return errors;
}

function collectSchemaTypes(node: unknown, out: string[]): void {
  if (Array.isArray(node)) {
    for (const item of node) {
      collectSchemaTypes(item, out);
    }
    return;
  }
  if (!node || typeof node !== "object") return;
  const record = node as Record<string, unknown>;
  const rawType = record["@type"];
  if (typeof rawType === "string") {
    out.push(rawType);
  } else if (Array.isArray(rawType)) {
    for (const item of rawType) {
      if (typeof item === "string") out.push(item);
    }
  }
  for (const value of Object.values(record)) {
    collectSchemaTypes(value, out);
  }
}

export function validateJsonLdObjects(blocks: readonly unknown[]): string[] {
  const errors: string[] = [];
  if (blocks.length === 0) {
    return ["Expected at least one JSON-LD block"];
  }

  blocks.forEach((block, idx) => {
    if (!block || typeof block !== "object" || Array.isArray(block)) {
      errors.push(`JSON-LD block #${idx} must be a JSON object`);
      return;
    }
    const record = block as Record<string, unknown>;
    const context = typeof record["@context"] === "string" ? record["@context"] : "";
    if (!context.includes("schema.org")) {
      errors.push(`JSON-LD block #${idx} missing https://schema.org @context`);
    }
    const types: string[] = [];
    collectSchemaTypes(record, types);
    if (types.length === 0) {
      errors.push(`JSON-LD block #${idx} missing @type`);
    }
    for (const banned of BANNED_SCHEMA_TYPES) {
      if (types.includes(banned)) {
        errors.push(`Banned commercial schema @type '${banned}' in JSON-LD block #${idx}`);
      }
    }
  });

  return errors;
}
