import { useState } from "react";
import { Link } from "react-router";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Loader2,
  Play,
  ShieldAlert,
  ShieldCheck,
  Table2,
} from "lucide-react";
import { MarketingLayout } from "../../components/marketing/MarketingLayout";
import { API_BASE_URL } from "../../config/api";
import { getAppHref } from "../../config/domains";
import { SeoHead } from "../../seo/SeoHead";
import { trackMarketingEvent } from "../../utils/attribution";

type SqlDialect = "postgres" | "mysql" | "sqlite";

interface SqlSafetyResult {
  is_read_only: boolean;
  dialect: string;
  statement_types: string[];
  referenced_tables: string[];
  blocked_reasons: string[];
  warnings: string[];
}

interface SqlPreset {
  id: string;
  label: string;
  dialect: SqlDialect;
  sql: string;
  fallback: SqlSafetyResult;
}

const MAX_SQL_LENGTH = 8192;

const SQL_PRESETS: readonly SqlPreset[] = [
  {
    id: "safe-cte",
    label: "Safe CTE Analytics",
    dialect: "postgres",
    sql: `WITH monthly_revenue AS (
  SELECT customer_id, SUM(total_amount) AS revenue
  FROM orders
  WHERE status = 'paid'
  GROUP BY customer_id
)
SELECT c.company_name, m.revenue
FROM monthly_revenue m
JOIN customers c ON c.id = m.customer_id
ORDER BY m.revenue DESC
LIMIT 25;`,
    fallback: {
      is_read_only: true,
      dialect: "postgres",
      statement_types: ["SELECT"],
      referenced_tables: ["customers", "orders"],
      blocked_reasons: [],
      warnings: [],
    },
  },
  {
    id: "blocked-drop",
    label: "Blocked DROP TABLE",
    dialect: "postgres",
    sql: "DROP TABLE customer_invoices;",
    fallback: {
      is_read_only: false,
      dialect: "postgres",
      statement_types: ["DROP"],
      referenced_tables: ["customer_invoices"],
      blocked_reasons: [
        "Only read-only SELECT or WITH (CTE) queries are permitted. Got statement type: DROP.",
      ],
      warnings: [],
    },
  },
  {
    id: "stacked-injection",
    label: "Stacked Injection",
    dialect: "mysql",
    sql: "SELECT id, email FROM users LIMIT 10; DELETE FROM users WHERE id > 0;",
    fallback: {
      is_read_only: false,
      dialect: "mysql",
      statement_types: ["SELECT", "DELETE"],
      referenced_tables: ["users"],
      blocked_reasons: ["Multiple SQL statements separated by semicolons are strictly forbidden."],
      warnings: [
        "Multiple statements or internal semicolons detected. Stacked queries are blocked in read-only execution.",
      ],
    },
  },
  {
    id: "wildcard-warning",
    label: "SELECT * + Missing LIMIT",
    dialect: "sqlite",
    sql: "-- quick diagnostic check\nSELECT * FROM order_line_items;",
    fallback: {
      is_read_only: true,
      dialect: "sqlite",
      statement_types: ["SELECT"],
      referenced_tables: ["order_line_items"],
      blocked_reasons: [],
      warnings: [
        "SQL comments detected (-- or /* */). Comments are stripped before AST validation to prevent comment-hiding injection tricks.",
        "SELECT * wildcard projection detected. Explicitly list required columns to reduce payload size and accidental PII exposure.",
        "No LIMIT clause detected. Add an explicit LIMIT to prevent unbounded result sets against large tables.",
      ],
    },
  },
];

export const SQL_SAFETY_GEO_QA = [
  {
    question: "How does sqlglot AST validation outperform regex filters for AI-generated SQL?",
    answer:
      "Regular expression blocklists only match surface text patterns and fail easily against nested subqueries, inline comment splitting, SQL dialect quoting rules, or write-capable common table expressions. By contrast, sqlglot parses the submitted query into a typed abstract syntax tree using the exact target database grammar for PostgreSQL, MySQL, or SQLite. DataSpeakAI walks every node in that syntax tree to verify the root statement is strictly a SELECT or UNION and rejects any embedded INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, MERGE, or administrative command expression regardless of formatting, aliasing, or capitalization. Comments are stripped before semicolon counting so stacked query tricks cannot hide behind inline or block annotations. Malformed syntax fails closed instead of passing through silently by default, giving engineering teams deterministic, auditable protection before executing any natural-language or AI-generated query against production analytics replicas.",
  },
  {
    question: "What checks run when you submit a query to the Free SQL Read-Only Safety Checker?",
    answer:
      "Each request to our stateless SQL Safety Checker applies a strict sequence of read-only checks without connecting to any database or executing the query text. First, the endpoint enforces an eight-kilobyte payload cap and a twenty-requests-per-minute IP rate limit. Next, it strips inline and block SQL comments while flagging their presence as an advisory warning. It then delegates read-only enforcement to DataSpeakAI's production validate_read_only_sql function powered by sqlglot, rejecting multi-statement semicolons, SELECT INTO operations, DDL/DML nodes, and unparseable syntax. Finally, the inspector walks the parsed abstract syntax tree to list detected statement types, physical referenced table names excluding CTE aliases, SELECT * wildcard projections, and missing LIMIT clauses. Results return immediately as structured JSON so developers can audit LLM SQL outputs safely inside continuous integration reviews, pull requests, security assessments, or local debugging sessions.",
  },
] as const;

export function SqlSafetyCheckerPage() {
  const [dialect, setDialect] = useState<SqlDialect>("postgres");
  const [sql, setSql] = useState<string>(SQL_PRESETS[0].sql);
  const [isLoading, setIsLoading] = useState(false);
  const [result, setResult] = useState<SqlSafetyResult | null>(SQL_PRESETS[0].fallback);
  const [usedFallback, setUsedFallback] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const signupHref = getAppHref("/signup");
  const isExternalSignup = signupHref.startsWith("http://") || signupHref.startsWith("https://");

  async function runCheck(nextSql: string, nextDialect: SqlDialect) {
    const trimmed = nextSql.trim();
    if (!trimmed) {
      setErrorMsg("Enter a SQL query to inspect.");
      return;
    }
    if (nextSql.length > MAX_SQL_LENGTH) {
      setErrorMsg(`SQL query exceeds maximum length of ${MAX_SQL_LENGTH.toLocaleString()} characters.`);
      return;
    }

    setIsLoading(true);
    setErrorMsg(null);
    setUsedFallback(false);

    try {
      const response = await fetch(`${API_BASE_URL}/api/public/tools/sql-safety-check`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sql: nextSql, dialect: nextDialect }),
      });

      if (response.status === 429) {
        const retryAfter = response.headers.get("Retry-After") || "60";
        setErrorMsg(`Rate limit reached (20 requests/minute). Please retry in ${retryAfter}s.`);
        setIsLoading(false);
        return;
      }

      if (!response.ok) {
        const detail = await response.json().catch(() => null);
        setErrorMsg(detail?.detail || `Validation request failed (HTTP ${response.status}).`);
        setIsLoading(false);
        return;
      }

      const data = (await response.json()) as SqlSafetyResult;
      setResult(data);
      trackMarketingEvent("tool_run", { tool: "sql_safety_checker", dialect: nextDialect });
    } catch {
      const matchedPreset = SQL_PRESETS.find((preset) => preset.sql.trim() === trimmed);
      if (matchedPreset) {
        setResult({ ...matchedPreset.fallback, dialect: nextDialect });
        setUsedFallback(true);
      } else {
        setErrorMsg(
          "Could not reach the live sqlglot AST API right now. Try one of the preset examples above or retry shortly."
        );
      }
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <MarketingLayout
      breadcrumbs={[
        { name: "Home", path: "/" },
        { name: "Free Tools", path: "/tools" },
        { name: "SQL Safety Checker", path: "/tools/sql-safety-checker" },
      ]}
    >
      <SeoHead path="/tools/sql-safety-checker" />

      <section className="mx-auto max-w-6xl px-4 pb-12 pt-12 sm:px-6">
        <div className="max-w-3xl">
          <span
            className="inline-flex items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--card)] px-3 py-1 text-xs font-medium uppercase tracking-wider text-[var(--primary)]"
            style={{ fontFamily: "var(--font-mono)" }}
          >
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            Stateless sqlglot AST Validator
          </span>
          <h1 className="mt-4 text-3xl font-semibold tracking-tight text-[var(--foreground)] sm:text-4xl">
            Free SQL Read-Only Safety Checker
          </h1>
          <p className="mt-3 text-base leading-relaxed text-[var(--muted-foreground)]">
            Inspect PostgreSQL, MySQL, and SQLite queries for destructive writes, stacked
            multi-statements, and risky patterns using DataSpeakAI&apos;s production{" "}
            <code className="rounded bg-[var(--muted)] px-1.5 py-0.5 text-sm">sqlglot</code> AST
            parser. Zero database connections or query execution.
          </p>
        </div>

        <div className="mt-8 grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-7">
            <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <label
                    htmlFor="sql-dialect"
                    className="text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground)]"
                    style={{ fontFamily: "var(--font-mono)" }}
                  >
                    Dialect
                  </label>
                  <select
                    id="sql-dialect"
                    value={dialect}
                    onChange={(e) => setDialect(e.target.value as SqlDialect)}
                    className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-sm text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                  >
                    <option value="postgres">PostgreSQL</option>
                    <option value="mysql">MySQL / MariaDB</option>
                    <option value="sqlite">SQLite</option>
                  </select>
                </div>

                <span
                  className="text-xs text-[var(--muted-foreground)] tabular-nums"
                  style={{ fontFamily: "var(--font-mono)" }}
                >
                  {sql.length.toLocaleString()} / {MAX_SQL_LENGTH.toLocaleString()} chars
                </span>
              </div>

              <div className="mt-3 flex flex-wrap gap-2">
                {SQL_PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    onClick={() => {
                      setDialect(preset.dialect);
                      setSql(preset.sql);
                      setResult(preset.fallback);
                      setUsedFallback(false);
                      setErrorMsg(null);
                    }}
                    className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    {preset.label}
                  </button>
                ))}
              </div>

              <label htmlFor="sql-input" className="sr-only">
                SQL Query
              </label>
              <textarea
                id="sql-input"
                value={sql}
                onChange={(e) => setSql(e.target.value)}
                rows={10}
                spellCheck={false}
                placeholder="Paste a SQL query to validate read-only safety..."
                className="mt-4 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] p-3.5 text-sm leading-relaxed text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                style={{ fontFamily: "var(--font-mono)" }}
              />

              <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
                <span className="text-xs text-[var(--muted-foreground)]">
                  Rate limit: 20 req/min/IP · Stateless AST parse only
                </span>
                <button
                  type="button"
                  disabled={isLoading}
                  onClick={() => void runCheck(sql, dialect)}
                  className="inline-flex items-center gap-2 rounded-lg bg-[var(--primary)] px-4 py-2.5 text-sm font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-60"
                >
                  {isLoading ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <Play className="h-4 w-4" aria-hidden="true" />
                  )}
                  Check SQL Safety
                </button>
              </div>

              {errorMsg && (
                <div
                  role="alert"
                  className="mt-4 flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-[var(--foreground)]"
                >
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" aria-hidden="true" />
                  <span>{errorMsg}</span>
                </div>
              )}
            </div>
          </div>

          <div className="lg:col-span-5">
            <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-5">
              <div className="flex items-center justify-between gap-3">
                <h2 className="text-base font-semibold text-[var(--foreground)]">AST Risk Report</h2>
                {result && (
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${
                      result.is_read_only
                        ? "border border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                        : "border border-red-500/40 bg-red-500/10 text-red-700 dark:text-red-300"
                    }`}
                    style={{ fontFamily: "var(--font-mono)" }}
                  >
                    {result.is_read_only ? (
                      <>
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        READ-ONLY SAFE
                      </>
                    ) : (
                      <>
                        <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                        BLOCKED
                      </>
                    )}
                  </span>
                )}
              </div>

              {usedFallback && (
                <p className="mt-2 text-xs text-[var(--muted-foreground)]">
                  Showing deterministic offline preset report while the live API is unreachable.
                </p>
              )}

              {result ? (
                <div className="mt-5 space-y-4">
                  <div className="grid grid-cols-2 gap-3">
                    <div className="rounded-lg border border-[var(--hairline)] bg-[var(--background)] p-3">
                      <span
                        className="text-xs uppercase tracking-wider text-[var(--muted-foreground)]"
                        style={{ fontFamily: "var(--font-mono)" }}
                      >
                        Statements
                      </span>
                      <p className="mt-1 text-sm font-medium text-[var(--foreground)]">
                        {result.statement_types.length > 0 ? result.statement_types.join(", ") : "None"}
                      </p>
                    </div>
                    <div className="rounded-lg border border-[var(--hairline)] bg-[var(--background)] p-3">
                      <span
                        className="text-xs uppercase tracking-wider text-[var(--muted-foreground)]"
                        style={{ fontFamily: "var(--font-mono)" }}
                      >
                        Dialect
                      </span>
                      <p className="mt-1 text-sm font-medium uppercase text-[var(--foreground)]">
                        {result.dialect}
                      </p>
                    </div>
                  </div>

                  <div className="rounded-lg border border-[var(--hairline)] bg-[var(--background)] p-3">
                    <span
                      className="flex items-center gap-1.5 text-xs uppercase tracking-wider text-[var(--muted-foreground)]"
                      style={{ fontFamily: "var(--font-mono)" }}
                    >
                      <Table2 className="h-3.5 w-3.5" aria-hidden="true" />
                      Referenced Tables
                    </span>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {result.referenced_tables.length > 0 ? (
                        result.referenced_tables.map((table) => (
                          <code
                            key={table}
                            className="rounded border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-xs text-[var(--foreground)]"
                          >
                            {table}
                          </code>
                        ))
                      ) : (
                        <span className="text-xs text-[var(--muted-foreground)]">
                          No physical tables detected
                        </span>
                      )}
                    </div>
                  </div>

                  {result.blocked_reasons.length > 0 && (
                    <div className="rounded-lg border border-red-500/30 bg-red-500/5 p-3">
                      <span
                        className="text-xs font-semibold uppercase tracking-wider text-red-700 dark:text-red-300"
                        style={{ fontFamily: "var(--font-mono)" }}
                      >
                        Blocked Reasons
                      </span>
                      <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-[var(--foreground)]">
                        {result.blocked_reasons.map((reason) => (
                          <li key={reason}>• {reason}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {result.warnings.length > 0 && (
                    <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3">
                      <span
                        className="text-xs font-semibold uppercase tracking-wider text-amber-700 dark:text-amber-300"
                        style={{ fontFamily: "var(--font-mono)" }}
                      >
                        Advisory Warnings
                      </span>
                      <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-[var(--foreground)]">
                        {result.warnings.map((warning) => (
                          <li key={warning}>• {warning}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {result.blocked_reasons.length === 0 && result.warnings.length === 0 && (
                    <p className="text-xs text-[var(--muted-foreground)]">
                      No write operations, stacked statements, or advisory warnings detected in the AST.
                    </p>
                  )}
                </div>
              ) : (
                <p className="mt-4 text-sm text-[var(--muted-foreground)]">
                  Submit a SQL query to view its AST safety report.
                </p>
              )}
            </div>

            <div className="mt-4 rounded-xl border border-[var(--border)] bg-[var(--card)] p-5">
              <p className="text-sm font-medium text-[var(--foreground)]">
                Connect your PostgreSQL or MySQL database safely with DataSpeakAI.
              </p>
              <div className="mt-3 flex flex-wrap gap-3">
                {isExternalSignup ? (
                  <a
                    href={signupHref}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)] hover:opacity-90"
                  >
                    Start Free
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </a>
                ) : (
                  <Link
                    to={signupHref}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)] hover:opacity-90"
                  >
                    Start Free
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Link>
                )}
                <Link
                  to="/security"
                  className="inline-flex items-center rounded-lg border border-[var(--border)] px-3.5 py-2 text-sm font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  Security Architecture
                </Link>
                <Link
                  to="/tools/sql-to-erd"
                  className="inline-flex items-center rounded-lg border border-[var(--border)] px-3.5 py-2 text-sm font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  Try SQL-to-ERD
                </Link>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="border-t border-[var(--border)] bg-[var(--card)]/40 py-14">
        <div className="mx-auto max-w-4xl px-4 sm:px-6">
          <h2 className="text-2xl font-semibold tracking-tight text-[var(--foreground)]">
            Understanding Read-Only SQL AST Validation
          </h2>
          <div className="mt-8 space-y-8">
            {SQL_SAFETY_GEO_QA.map((item) => (
              <article key={item.question} className="space-y-2">
                <h3 className="text-lg font-medium text-[var(--foreground)]">{item.question}</h3>
                <p className="text-sm leading-relaxed text-[var(--muted-foreground)] sm:text-base">
                  {item.answer}
                </p>
              </article>
            ))}
          </div>
        </div>
      </section>
    </MarketingLayout>
  );
}
