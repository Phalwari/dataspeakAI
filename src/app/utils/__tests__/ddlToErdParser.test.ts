import { describe, expect, it } from "vitest";
import { parseDdlToErd, SAMPLE_DDL_SCHEMAS } from "../ddlToErdParser";

describe("ddlToErdParser (SEO-4.1-B-T01)", () => {
  it("parses PostgreSQL quoted identifiers, inline REFERENCES, DECIMAL(10, 2), and ALTER TABLE FK", () => {
    const ddl = `
      -- PostgreSQL schema
      CREATE TABLE "public"."customers" (
        "id" SERIAL PRIMARY KEY,
        "email" VARCHAR(255) UNIQUE NOT NULL
      );

      CREATE TABLE "public"."orders" (
        "id" SERIAL PRIMARY KEY,
        "customer_id" INT NOT NULL REFERENCES "public"."customers"("id"),
        "total" DECIMAL(10, 2) NOT NULL DEFAULT 0.00
      );

      CREATE TABLE "public"."payments" (
        "id" SERIAL PRIMARY KEY,
        "order_id" INT NOT NULL
      );

      ALTER TABLE "public"."payments"
        ADD CONSTRAINT "fk_payments_order" FOREIGN KEY ("order_id") REFERENCES "public"."orders"("id");
    `;

    const result = parseDdlToErd(ddl);
    expect(result.stats).toEqual({ tables: 3, columns: 7, relationships: 2 });
    expect(result.erd.dialect).toBe("postgresql");
    expect(result.warnings).toEqual([]);

    const orders = result.erd.tables.find((t) => t.name === "orders");
    expect(orders).toBeDefined();
    expect(orders?.columns.find((c) => c.name === "total")?.type).toBe("DECIMAL(10, 2)");
    expect(orders?.columns.find((c) => c.name === "customer_id")?.is_fk).toBe(true);

    const payments = result.erd.tables.find((t) => t.name === "payments");
    expect(payments?.columns.find((c) => c.name === "order_id")?.is_fk).toBe(true);
    expect(result.erd.relationships.some((r) => r.constraint_name === "fk_payments_order")).toBe(true);
  });

  it("parses MySQL backtick identifiers, # comments, and composite primary keys", () => {
    const ddl = `
      # MySQL catalog
      CREATE TABLE \`roles\` (
        \`id\` INT AUTO_INCREMENT PRIMARY KEY,
        \`name\` VARCHAR(64) NOT NULL UNIQUE
      ) ENGINE=InnoDB;

      CREATE TABLE \`user_roles\` (
        \`user_id\` INT NOT NULL,
        \`role_id\` INT NOT NULL,
        PRIMARY KEY (\`user_id\`, \`role_id\`),
        CONSTRAINT \`fk_ur_role\` FOREIGN KEY (\`role_id\`) REFERENCES \`roles\`(\`id\`)
      ) ENGINE=InnoDB;
    `;

    const result = parseDdlToErd(ddl);
    expect(result.erd.dialect).toBe("mysql");
    expect(result.stats).toEqual({ tables: 2, columns: 4, relationships: 1 });
    const userRoles = result.erd.tables.find((t) => t.name === "user_roles");
    expect(userRoles?.columns.every((c) => c.is_pk)).toBe(true);
    expect(userRoles?.columns.find((c) => c.name === "role_id")?.is_fk).toBe(true);
  });

  it("parses SQLite syntax with block comments", () => {
    const ddl = `
      /* SQLite notes */
      CREATE TABLE notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        body TEXT
      );
    `;
    const result = parseDdlToErd(ddl);
    expect(result.erd.dialect).toBe("sqlite");
    expect(result.stats).toEqual({ tables: 1, columns: 3, relationships: 0 });
    expect(result.erd.tables[0].columns[2].nullable).toBe(true);
  });

  it("returns graceful warnings for empty or malformed DDL", () => {
    expect(parseDdlToErd("").stats.tables).toBe(0);
    expect(parseDdlToErd("").warnings.length).toBeGreaterThan(0);

    const bad = parseDdlToErd("SELECT * FROM users;");
    expect(bad.stats.tables).toBe(0);
    expect(bad.warnings.some((w) => w.includes("No valid CREATE TABLE"))).toBe(true);
  });

  it("parses all 3 built-in sample schemas cleanly", () => {
    expect(SAMPLE_DDL_SCHEMAS.map((s) => s.id)).toEqual([
      "saas-billing",
      "ecommerce",
      "healthcare",
    ]);
    for (const sample of SAMPLE_DDL_SCHEMAS) {
      const parsed = parseDdlToErd(sample.ddl);
      expect(parsed.stats.tables).toBeGreaterThanOrEqual(5);
      expect(parsed.stats.relationships).toBeGreaterThanOrEqual(4);
      expect(parsed.warnings).toEqual([]);
    }
  });

  it("parses a 10-table DDL dump in under 100ms", () => {
    const tables = Array.from({ length: 10 }, (_, idx) => {
      const fk =
        idx === 0
          ? ""
          : `, parent_id BIGINT REFERENCES table_${idx - 1}(id)`;
      return `CREATE TABLE table_${idx} (id BIGSERIAL PRIMARY KEY, name VARCHAR(100) NOT NULL, amount DECIMAL(12, 2)${fk});`;
    }).join("\n");

    const start = performance.now();
    const parsed = parseDdlToErd(tables);
    const elapsed = performance.now() - start;

    expect(parsed.stats.tables).toBe(10);
    expect(parsed.stats.relationships).toBe(9);
    expect(elapsed).toBeLessThan(100);
  });
});
