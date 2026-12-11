/** Real brand / file-type logos for the sources a workspace actually has. */
export interface SourceLogo {
  src: string;
  alt: string;
}

const ENGINE_LOGOS: Record<string, SourceLogo> = {
  postgresql: { src: "/assets/landing/postgresql.svg", alt: "PostgreSQL" },
  postgres: { src: "/assets/landing/postgresql.svg", alt: "PostgreSQL" },
  mysql: { src: "/assets/landing/mysql.svg", alt: "MySQL" },
  sqlite: { src: "/assets/landing/sqlite.svg", alt: "SQLite" },
  mongodb: { src: "/assets/landing/mongodb.svg", alt: "MongoDB" },
  firebase: { src: "/assets/landing/firebase.svg", alt: "Firebase" },
};

const FILE_LOGOS: Record<string, SourceLogo> = {
  pdf: { src: "/assets/landing/pdf.svg", alt: "PDF" },
  csv: { src: "/assets/logos/csv.svg", alt: "CSV" },
  xlsx: { src: "/assets/logos/microsoft-excel.svg", alt: "Excel" },
  xls: { src: "/assets/logos/microsoft-excel.svg", alt: "Excel" },
  docx: { src: "/assets/kpi/file-doc.svg", alt: "Word document" },
  doc: { src: "/assets/kpi/file-doc.svg", alt: "Word document" },
  txt: { src: "/assets/kpi/file-txt.svg", alt: "Text file" },
  md: { src: "/assets/kpi/file-txt.svg", alt: "Text file" },
};

const art = (name: string): SourceLogo => ({ src: `/assets/kpi/${name}.svg`, alt: "" });

/**
 * Illustrations for KPI cards whose number has no brand logo (queries, tokens, cost...).
 * Decorative: the card label already says what the number is, so alt is empty.
 */
export const KPI_ART = {
  queries: art("queries"),
  database: art("database"),
  documents: art("documents"),
  api: art("api"),
  plan: art("crown"),
  embeddings: art("embeddings"),
  storage: art("storage"),
  checklist: art("checklist"),
  tokens: art("coins"),
  cost: art("wallet"),
  logs: art("logs"),
  success: art("success"),
  failed: art("failed"),
  latency: art("stopwatch"),
  insight: art("lightbulb"),
  warning: art("warning"),
  growth: art("growth"),
  target: art("target"),
  key: art("key"),
  requests: art("requests"),
} as const;

/** The real logos when there are any, otherwise the illustration. */
export function logosOr(logos: SourceLogo[], fallback: SourceLogo): SourceLogo[] {
  return logos.length > 0 ? logos : [fallback];
}

/** Keys ordered by how often they occur, most common first. */
function byFrequency(keys: string[]): string[] {
  const counts = new Map<string, number>();
  for (const k of keys) if (k) counts.set(k, (counts.get(k) ?? 0) + 1);
  return [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([k]) => k);
}

function uniqueLogos(keys: string[], table: Record<string, SourceLogo>): SourceLogo[] {
  const seen = new Set<string>();
  const out: SourceLogo[] = [];
  for (const key of keys) {
    const logo = table[key];
    if (logo && !seen.has(logo.src)) {
      seen.add(logo.src);
      out.push(logo);
    }
  }
  return out;
}

const norm = (v: string | null | undefined) => String(v ?? "").trim().toLowerCase();

/** Logos of the database engines in use, most common first; engines without a logo are skipped. */
export function engineLogos(dbTypes: Array<string | null | undefined>): SourceLogo[] {
  return uniqueLogos(byFrequency(dbTypes.map(norm)), ENGINE_LOGOS);
}

/** Logos of the document file types present, most common first (file_type, else the name's extension). */
export function fileTypeLogos(docs: Array<{ file_type?: string | null; name?: string | null }>): SourceLogo[] {
  const keys = docs.map((d) => norm(d.file_type || (d.name?.includes(".") ? d.name.split(".").pop() : "")));
  return uniqueLogos(byFrequency(keys), FILE_LOGOS);
}
