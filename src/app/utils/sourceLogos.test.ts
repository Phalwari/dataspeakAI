import { describe, expect, it } from "vitest";
import { KPI_ART, engineLogos, fileTypeLogos, logosOr } from "./sourceLogos";

describe("engineLogos", () => {
  it("returns one logo per engine, most common first, skipping engines without a logo", () => {
    const logos = engineLogos(["sqlite", "PostgreSQL", "postgres", "mariadb", undefined, "postgresql"]);
    expect(logos.map((l) => l.alt)).toEqual(["PostgreSQL", "SQLite"]);
  });
  it("is empty when nothing has a logo", () => {
    expect(engineLogos(["mariadb", "oracle"])).toEqual([]);
  });
});

describe("fileTypeLogos", () => {
  it("uses file_type, falls back to the name's extension, and skips unknown types", () => {
    const logos = fileTypeLogos([
      { file_type: "PDF", name: "a.pdf" },
      { file_type: "", name: "b.CSV" },
      { file_type: "ZIP", name: "c.zip" },
      { file_type: "pdf", name: "d.pdf" },
      { file_type: "TXT", name: "e.txt" },
    ]);
    expect(logos.map((l) => l.alt)).toEqual(["PDF", "CSV", "Text file"]);
  });
});

describe("logosOr", () => {
  it("keeps real logos and falls back to the illustration when there are none", () => {
    expect(logosOr([], KPI_ART.database)).toEqual([KPI_ART.database]);
    const real = engineLogos(["mysql"]);
    expect(logosOr(real, KPI_ART.database)).toEqual(real);
  });
});

const ALL_ENGINES = ["postgresql", "postgres", "mysql", "sqlite", "mongodb", "firebase"];
const ALL_FILES = ["pdf", "csv", "xlsx", "xls", "docx", "doc", "txt", "md"].map((t) => ({ file_type: t }));
// Every SVG under public/assets, keyed by its served path ("/assets/kpi/coins.svg").
const SVG_FILES: Record<string, string> = Object.fromEntries(
  Object.entries(
    import.meta.glob<string>("/public/assets/**/*.svg", { query: "?raw", import: "default", eager: true }),
  ).map(([path, text]) => [path.replace(/^\/public/, ""), text]),
);

describe("image files", () => {
  const every = [
    ...engineLogos(ALL_ENGINES),
    ...ALL_FILES.flatMap((d) => fileTypeLogos([d])),
    ...Object.values(KPI_ART),
  ];

  it("covers every known engine and file type", () => {
    expect(engineLogos(ALL_ENGINES)).toHaveLength(5); // postgres and postgresql share a logo
    ALL_FILES.forEach((d) => expect(fileTypeLogos([d])).toHaveLength(1));
  });

  it.each(every.map((l) => [l.src]))("%s exists and is an SVG with a viewBox", (src) => {
    expect(Object.keys(SVG_FILES)).toContain(src);
    const text = SVG_FILES[src];
    expect(text).toMatch(/<svg[^>]*viewBox="[^"]+"/);
    expect(text.trimEnd()).toMatch(/<\/svg>$/);
  });

  it("gives real logos a name and keeps illustrations decorative", () => {
    engineLogos(ALL_ENGINES).forEach((l) => expect(l.alt).not.toBe(""));
    ALL_FILES.forEach((d) => expect(fileTypeLogos([d])[0].alt).not.toBe(""));
    Object.values(KPI_ART).forEach((l) => expect(l.alt).toBe(""));
  });
});
