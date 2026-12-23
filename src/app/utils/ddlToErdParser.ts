/**
 * Pure client-side TypeScript DDL-to-ERD parser (SEO-4.1-B-T01).
 *
 * Uses `import type` exclusively so @xyflow/react is never bundled into
 * SSR or non-canvas chunks. Supports PostgreSQL, MySQL, and SQLite syntax.
 */

import type {
  DatabaseErdResponse,
  ErdColumn,
  ErdRelationship,
  ErdTable,
} from "./erdTransform";

export interface ParsedDdlStats {
  tables: number;
  columns: number;
  relationships: number;
}

export interface ParsedDdlResult {
  erd: DatabaseErdResponse;
  warnings: string[];
  stats: ParsedDdlStats;
}

export interface SampleDdlSchema {
  id: string;
  label: string;
  dialect: "postgres" | "mysql" | "sqlite";
  description: string;
  ddl: string;
}

export const SAMPLE_DDL_SCHEMAS: readonly SampleDdlSchema[] = [
  {
    id: "saas-billing",
    label: "SaaS Billing",
    dialect: "postgres",
    description: "Multi-tenant organizations, users, plans, subscriptions, and invoices.",
    ddl: `-- SaaS Billing Schema (PostgreSQL)
CREATE TABLE organizations (
  id BIGSERIAL PRIMARY KEY,
  name VARCHAR(160) NOT NULL,
  slug VARCHAR(120) UNIQUE NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE users (
  id BIGSERIAL PRIMARY KEY,
  organization_id BIGINT NOT NULL REFERENCES organizations(id),
  email VARCHAR(255) UNIQUE NOT NULL,
  role VARCHAR(40) NOT NULL DEFAULT 'Analyst',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE plans (
  id SERIAL PRIMARY KEY,
  code VARCHAR(40) UNIQUE NOT NULL,
  monthly_price_usd DECIMAL(10, 2) NOT NULL,
  token_quota BIGINT NOT NULL
);

CREATE TABLE subscriptions (
  id BIGSERIAL PRIMARY KEY,
  organization_id BIGINT NOT NULL,
  plan_id INT NOT NULL,
  status VARCHAR(32) NOT NULL,
  current_period_end TIMESTAMPTZ NOT NULL,
  CONSTRAINT fk_sub_org FOREIGN KEY (organization_id) REFERENCES organizations(id),
  CONSTRAINT fk_sub_plan FOREIGN KEY (plan_id) REFERENCES plans(id)
);

CREATE TABLE invoices (
  id BIGSERIAL PRIMARY KEY,
  subscription_id BIGINT NOT NULL REFERENCES subscriptions(id),
  amount_due DECIMAL(10, 2) NOT NULL,
  paid_at TIMESTAMPTZ,
  status VARCHAR(24) NOT NULL
);`,
  },
  {
    id: "ecommerce",
    label: "E-Commerce",
    dialect: "mysql",
    description: "Customers, products, orders, order items, and shipment tracking.",
    ddl: `# E-Commerce Schema (MySQL)
CREATE TABLE \`customers\` (
  \`id\` INT AUTO_INCREMENT PRIMARY KEY,
  \`email\` VARCHAR(255) NOT NULL UNIQUE,
  \`full_name\` VARCHAR(160) NOT NULL,
  \`country\` CHAR(2) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE \`products\` (
  \`id\` INT AUTO_INCREMENT PRIMARY KEY,
  \`sku\` VARCHAR(64) NOT NULL UNIQUE,
  \`title\` VARCHAR(200) NOT NULL,
  \`unit_price\` DECIMAL(10, 2) NOT NULL,
  \`stock_qty\` INT NOT NULL DEFAULT 0
) ENGINE=InnoDB;

CREATE TABLE \`orders\` (
  \`id\` INT AUTO_INCREMENT PRIMARY KEY,
  \`customer_id\` INT NOT NULL,
  \`status\` VARCHAR(32) NOT NULL,
  \`total_amount\` DECIMAL(12, 2) NOT NULL,
  \`placed_at\` DATETIME NOT NULL,
  CONSTRAINT \`fk_orders_customer\` FOREIGN KEY (\`customer_id\`) REFERENCES \`customers\`(\`id\`)
) ENGINE=InnoDB;

CREATE TABLE \`order_items\` (
  \`id\` INT AUTO_INCREMENT PRIMARY KEY,
  \`order_id\` INT NOT NULL,
  \`product_id\` INT NOT NULL,
  \`quantity\` INT NOT NULL,
  \`line_total\` DECIMAL(10, 2) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE \`shipments\` (
  \`id\` INT AUTO_INCREMENT PRIMARY KEY,
  \`order_id\` INT NOT NULL REFERENCES \`orders\`(\`id\`),
  \`carrier\` VARCHAR(64) NOT NULL,
  \`tracking_number\` VARCHAR(120) UNIQUE
) ENGINE=InnoDB;

ALTER TABLE \`order_items\`
  ADD CONSTRAINT \`fk_items_order\` FOREIGN KEY (\`order_id\`) REFERENCES \`orders\`(\`id\`);
ALTER TABLE \`order_items\`
  ADD CONSTRAINT \`fk_items_product\` FOREIGN KEY (\`product_id\`) REFERENCES \`products\`(\`id\`);`,
  },
  {
    id: "healthcare",
    label: "Healthcare Clinic",
    dialect: "sqlite",
    description: "Patients, clinicians, appointments, diagnoses, and prescriptions.",
    ddl: `/* Healthcare Clinic Schema (SQLite) */
CREATE TABLE patients (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  mrn TEXT UNIQUE NOT NULL,
  full_name TEXT NOT NULL,
  date_of_birth TEXT NOT NULL
);

CREATE TABLE clinicians (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  license_number TEXT UNIQUE NOT NULL,
  full_name TEXT NOT NULL,
  specialty TEXT NOT NULL
);

CREATE TABLE appointments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  patient_id INTEGER NOT NULL REFERENCES patients(id),
  clinician_id INTEGER NOT NULL REFERENCES clinicians(id),
  scheduled_at TEXT NOT NULL,
  status TEXT NOT NULL
);

CREATE TABLE diagnoses (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  appointment_id INTEGER NOT NULL REFERENCES appointments(id),
  icd10_code TEXT NOT NULL,
  notes TEXT
);

CREATE TABLE prescriptions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  diagnosis_id INTEGER NOT NULL REFERENCES diagnoses(id),
  medication_name TEXT NOT NULL,
  dosage TEXT NOT NULL
);`,
  },
];

function stripSqlComments(input: string): string {
  let out = "";
  let i = 0;
  let inSingleQuote = false;
  let inDoubleQuote = false;
  let inBacktick = false;

  while (i < input.length) {
    const ch = input[i];
    const next = input[i + 1];

    if (inSingleQuote) {
      out += ch;
      if (ch === "'" && next === "'") {
        out += next;
        i += 2;
        continue;
      }
      if (ch === "'") inSingleQuote = false;
      i += 1;
      continue;
    }

    if (inDoubleQuote) {
      out += ch;
      if (ch === '"') inDoubleQuote = false;
      i += 1;
      continue;
    }

    if (inBacktick) {
      out += ch;
      if (ch === "`") inBacktick = false;
      i += 1;
      continue;
    }

    if (ch === "-" && next === "-") {
      while (i < input.length && input[i] !== "\n") i += 1;
      out += " ";
      continue;
    }

    if (ch === "#") {
      while (i < input.length && input[i] !== "\n") i += 1;
      out += " ";
      continue;
    }

    if (ch === "/" && next === "*") {
      i += 2;
      while (i < input.length && !(input[i] === "*" && input[i + 1] === "/")) i += 1;
      i += 2;
      out += " ";
      continue;
    }

    if (ch === "'") inSingleQuote = true;
    else if (ch === '"') inDoubleQuote = true;
    else if (ch === "`") inBacktick = true;

    out += ch;
    i += 1;
  }

  return out;
}

function unquoteIdentifier(raw: string): string {
  const trimmed = raw.trim();
  if (
    (trimmed.startsWith('"') && trimmed.endsWith('"')) ||
    (trimmed.startsWith("`") && trimmed.endsWith("`")) ||
    (trimmed.startsWith("[") && trimmed.endsWith("]"))
  ) {
    return trimmed.slice(1, -1).trim();
  }
  return trimmed;
}

function splitQualifiedName(raw: string): { schema: string | null; name: string } {
  const parts = raw
    .trim()
    .split(".")
    .map((p) => unquoteIdentifier(p))
    .filter(Boolean);
  if (parts.length >= 2) {
    return { schema: parts[parts.length - 2], name: parts[parts.length - 1] };
  }
  return { schema: null, name: parts[0] ?? "" };
}

function splitTopLevelCommas(body: string): string[] {
  const parts: string[] = [];
  let depth = 0;
  let inSingle = false;
  let inDouble = false;
  let inBacktick = false;
  let start = 0;

  for (let i = 0; i < body.length; i += 1) {
    const ch = body[i];
    if (ch === "'" && !inDouble && !inBacktick) {
      inSingle = !inSingle;
    } else if (ch === '"' && !inSingle && !inBacktick) {
      inDouble = !inDouble;
    } else if (ch === "`" && !inSingle && !inDouble) {
      inBacktick = !inBacktick;
    } else if (!inSingle && !inDouble && !inBacktick) {
      if (ch === "(") depth += 1;
      else if (ch === ")") depth = Math.max(0, depth - 1);
      else if (ch === "," && depth === 0) {
        const segment = body.slice(start, i).trim();
        if (segment) parts.push(segment);
        start = i + 1;
      }
    }
  }

  const tail = body.slice(start).trim();
  if (tail) parts.push(tail);
  return parts;
}

function findMatchingCloseParen(text: string, openIndex: number): number {
  let depth = 0;
  let inSingle = false;
  let inDouble = false;
  let inBacktick = false;

  for (let i = openIndex; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === "'" && !inDouble && !inBacktick) inSingle = !inSingle;
    else if (ch === '"' && !inSingle && !inBacktick) inDouble = !inDouble;
    else if (ch === "`" && !inSingle && !inDouble) inBacktick = !inBacktick;
    else if (!inSingle && !inDouble && !inBacktick) {
      if (ch === "(") depth += 1;
      else if (ch === ")") {
        depth -= 1;
        if (depth === 0) return i;
      }
    }
  }
  return -1;
}

function parseIdentList(listText: string): string[] {
  return splitTopLevelCommas(listText)
    .map((item) => unquoteIdentifier(item.split(/\s+/)[0] ?? ""))
    .filter(Boolean);
}

const CONSTRAINT_START_RE =
  /^(?:CONSTRAINT\s+(?:"[^"]+"|`[^`]+`|\[[^\]]+\]|\S+)\s+)?(PRIMARY\s+KEY|UNIQUE|FOREIGN\s+KEY|CHECK|INDEX|KEY|FULLTEXT|SPATIAL|EXCLUDE)\b/i;

const IDENT_PATTERN = `(?:"[^"]+"|\\x60[^\\x60]+\\x60|\\[[^\\]]+\\]|[A-Za-z_][A-Za-z0-9_$]*)`;
const QUALIFIED_IDENT_PATTERN = `(?:${IDENT_PATTERN}\\s*\\.\\s*)?${IDENT_PATTERN}`;

const CREATE_TABLE_RE = new RegExp(
  `CREATE\\s+(?:(?:TEMP|TEMPORARY|GLOBAL|LOCAL)\\s+)?TABLE\\s+(?:IF\\s+NOT\\s+EXISTS\\s+)?(${QUALIFIED_IDENT_PATTERN})\\s*\\(`,
  "gi"
);

const ALTER_FK_RE = new RegExp(
  `ALTER\\s+TABLE\\s+(?:ONLY\\s+)?(${QUALIFIED_IDENT_PATTERN})\\s+ADD\\s+(?:CONSTRAINT\\s+(${IDENT_PATTERN})\\s+)?FOREIGN\\s+KEY\\s*\\(([^)]+)\\)\\s*REFERENCES\\s+(${QUALIFIED_IDENT_PATTERN})(?:\\s*\\(([^)]+)\\))?`,
  "gi"
);

const TABLE_FK_RE = new RegExp(
  `^(?:CONSTRAINT\\s+(${IDENT_PATTERN})\\s+)?FOREIGN\\s+KEY\\s*\\(([^)]+)\\)\\s*REFERENCES\\s+(${QUALIFIED_IDENT_PATTERN})(?:\\s*\\(([^)]+)\\))?`,
  "i"
);

const INLINE_REF_RE = new RegExp(
  `REFERENCES\\s+(${QUALIFIED_IDENT_PATTERN})(?:\\s*\\(([^)]+)\\))?`,
  "i"
);

const TABLE_PK_RE = /^(?:CONSTRAINT\s+\S+\s+)?PRIMARY\s+KEY\s*\(([^)]+)\)/i;
const TABLE_UNIQUE_RE = /^(?:CONSTRAINT\s+\S+\s+)?UNIQUE(?:\s+(?:INDEX|KEY))?(?:\s+\S+)?\s*\(([^)]+)\)/i;
const COLUMN_DEF_RE = new RegExp(`^(${IDENT_PATTERN})\\s+([\\s\\S]+)$`);

const COLUMN_STOP_KEYWORD_RE =
  /^(?:PRIMARY|NOT|NULL|UNIQUE|DEFAULT|CHECK|REFERENCES|CONSTRAINT|COLLATE|GENERATED|AUTO_INCREMENT|AUTOINCREMENT|COMMENT|ON|SERIAL|UNSIGNED)\b/i;

function extractColumnType(rest: string): string {
  const tokens: string[] = [];
  let i = 0;
  while (i < rest.length) {
    while (i < rest.length && /\s/.test(rest[i])) i += 1;
    if (i >= rest.length) break;

    const remaining = rest.slice(i);
    if (tokens.length > 0 && COLUMN_STOP_KEYWORD_RE.test(remaining)) {
      break;
    }

    let j = i;
    while (j < rest.length && !/\s/.test(rest[j]) && rest[j] !== "(") j += 1;
    let tok = rest.slice(i, j);
    if (rest[j] === "(") {
      const close = findMatchingCloseParen(rest, j);
      if (close !== -1) {
        tok = rest.slice(i, close + 1);
        j = close + 1;
      }
    }
    if (tok) tokens.push(tok);
    i = j;

    if (tokens.length >= 3) break;
  }
  return tokens.join(" ").trim() || "TEXT";
}

function detectDialect(ddl: string): string {
  if (/AUTO_INCREMENT|ENGINE\s*=|`/i.test(ddl)) return "mysql";
  if (/AUTOINCREMENT/i.test(ddl)) return "sqlite";
  return "postgresql";
}

export function parseDdlToErd(rawDdl: string): ParsedDdlResult {
  const warnings: string[] = [];
  const trimmed = rawDdl.trim();
  if (!trimmed) {
    warnings.push("Paste one or more CREATE TABLE statements to generate an ERD.");
    return {
      erd: {
        database_id: 0,
        dialect: "postgresql",
        schema: "public",
        source: "catalog",
        truncated: false,
        table_count: 0,
        warnings,
        tables: [],
        relationships: [],
      },
      warnings,
      stats: { tables: 0, columns: 0, relationships: 0 },
    };
  }

  const cleaned = stripSqlComments(rawDdl);
  const tablesByKey = new Map<string, ErdTable>();
  const relationships: ErdRelationship[] = [];
  const relationshipKeys = new Set<string>();

  const registerRelationship = (
    sourceTable: string,
    sourceColumns: string[],
    targetTable: string,
    targetColumns: string[],
    constraintName?: string | null
  ) => {
    const key = `${sourceTable.toLowerCase()}(${sourceColumns.join(",").toLowerCase()})->${targetTable.toLowerCase()}(${targetColumns.join(",").toLowerCase()})`;
    if (relationshipKeys.has(key)) return;
    relationshipKeys.add(key);
    relationships.push({
      id: `fk_${relationships.length + 1}_${sourceTable}_${targetTable}`,
      kind: "foreign_key",
      constraint_name: constraintName ?? null,
      confidence: 1,
      reason: "DDL foreign key constraint",
      source_table: sourceTable,
      source_columns: sourceColumns,
      target_table: targetTable,
      target_columns: targetColumns,
    });
  };

  CREATE_TABLE_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = CREATE_TABLE_RE.exec(cleaned)) !== null) {
    const openParenIdx = CREATE_TABLE_RE.lastIndex - 1;
    const closeParenIdx = findMatchingCloseParen(cleaned, openParenIdx);
    if (closeParenIdx === -1) {
      warnings.push(`Unclosed parenthesis in CREATE TABLE ${match[1]}.`);
      continue;
    }

    const { schema, name: tableName } = splitQualifiedName(match[1]);
    if (!tableName) continue;

    const body = cleaned.slice(openParenIdx + 1, closeParenIdx);
    const items = splitTopLevelCommas(body);
    const columns: ErdColumn[] = [];
    const columnMap = new Map<string, ErdColumn>();
    const pendingTablePks: string[] = [];
    const pendingTableUniques: string[] = [];

    for (const item of items) {
      if (CONSTRAINT_START_RE.test(item)) {
        const fkMatch = TABLE_FK_RE.exec(item);
        if (fkMatch) {
          const constraintName = fkMatch[1] ? unquoteIdentifier(fkMatch[1]) : null;
          const srcCols = parseIdentList(fkMatch[2]);
          const { name: targetTable } = splitQualifiedName(fkMatch[3]);
          const tgtCols = fkMatch[4] ? parseIdentList(fkMatch[4]) : ["id"];
          registerRelationship(tableName, srcCols, targetTable, tgtCols, constraintName);
          for (const colName of srcCols) {
            const col = columnMap.get(colName.toLowerCase());
            if (col) col.is_fk = true;
          }
          continue;
        }

        const pkMatch = TABLE_PK_RE.exec(item);
        if (pkMatch) {
          pendingTablePks.push(...parseIdentList(pkMatch[1]));
          continue;
        }

        const uqMatch = TABLE_UNIQUE_RE.exec(item);
        if (uqMatch) {
          pendingTableUniques.push(...parseIdentList(uqMatch[1]));
        }
        continue;
      }

      const colMatch = COLUMN_DEF_RE.exec(item);
      if (!colMatch) continue;

      const colName = unquoteIdentifier(colMatch[1]);
      const colRest = colMatch[2].trim();
      const colType = extractColumnType(colRest);
      const isPk = /\bPRIMARY\s+KEY\b/i.test(colRest);
      const isNotNull = /\bNOT\s+NULL\b/i.test(colRest);
      const isUnique = /\bUNIQUE\b/i.test(colRest);

      const refMatch = INLINE_REF_RE.exec(colRest);
      let isFk = false;
      if (refMatch) {
        isFk = true;
        const { name: targetTable } = splitQualifiedName(refMatch[1]);
        const tgtCols = refMatch[2] ? parseIdentList(refMatch[2]) : ["id"];
        registerRelationship(tableName, [colName], targetTable, tgtCols);
      }

      const column: ErdColumn = {
        name: colName,
        type: colType,
        nullable: !isNotNull && !isPk,
        is_pk: isPk,
        is_fk: isFk,
        is_unique: isUnique,
      };
      columns.push(column);
      columnMap.set(colName.toLowerCase(), column);
    }

    for (const pkCol of pendingTablePks) {
      const col = columnMap.get(pkCol.toLowerCase());
      if (col) {
        col.is_pk = true;
        col.nullable = false;
      }
    }
    for (const uqCol of pendingTableUniques) {
      const col = columnMap.get(uqCol.toLowerCase());
      if (col) col.is_unique = true;
    }

    tablesByKey.set(tableName.toLowerCase(), {
      id: tableName,
      name: tableName,
      schema: schema ?? "public",
      kind: "table",
      columns,
    });
  }

  ALTER_FK_RE.lastIndex = 0;
  while ((match = ALTER_FK_RE.exec(cleaned)) !== null) {
    const { name: sourceTable } = splitQualifiedName(match[1]);
    const constraintName = match[2] ? unquoteIdentifier(match[2]) : null;
    const srcCols = parseIdentList(match[3]);
    const { name: targetTable } = splitQualifiedName(match[4]);
    const tgtCols = match[5] ? parseIdentList(match[5]) : ["id"];

    registerRelationship(sourceTable, srcCols, targetTable, tgtCols, constraintName);

    const tableObj = tablesByKey.get(sourceTable.toLowerCase());
    if (tableObj) {
      for (const colName of srcCols) {
        const col = tableObj.columns.find((c) => c.name.toLowerCase() === colName.toLowerCase());
        if (col) col.is_fk = true;
      }
    }
  }

  const tables = Array.from(tablesByKey.values());
  const validRelationships = relationships.filter((rel) => {
    const srcOk = tablesByKey.has(rel.source_table.toLowerCase());
    const tgtOk = tablesByKey.has(rel.target_table.toLowerCase());
    if (!srcOk || !tgtOk) {
      warnings.push(
        `Foreign key ${rel.source_table}(${rel.source_columns.join(", ")}) -> ${rel.target_table} references a table not defined in this DDL.`
      );
      return false;
    }
    return true;
  });

  if (tables.length === 0) {
    warnings.push("No valid CREATE TABLE definitions found in the provided SQL.");
  }

  const totalColumns = tables.reduce((acc, table) => acc + table.columns.length, 0);

  return {
    erd: {
      database_id: 0,
      dialect: detectDialect(cleaned),
      schema: tables[0]?.schema ?? "public",
      source: "catalog",
      truncated: false,
      table_count: tables.length,
      warnings,
      tables,
      relationships: validRelationships,
    },
    warnings,
    stats: {
      tables: tables.length,
      columns: totalColumns,
      relationships: validRelationships.length,
    },
  };
}
