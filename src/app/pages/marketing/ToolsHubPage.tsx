import { Link } from "react-router";
import { ArrowRight, Database, GitBranch, ShieldCheck, Sparkles } from "lucide-react";
import { MarketingLayout } from "../../components/marketing/MarketingLayout";
import { getAppHref } from "../../config/domains";
import { SeoHead } from "../../seo/SeoHead";

export const TOOLS_HUB_GEO_QA = [
  {
    question: "Why does DataSpeakAI offer free SQL safety and ERD tools without signup?",
    answer:
      "DataSpeakAI publishes free, no-signup SQL utilities so database engineers, analysts, and AI builders can validate real production workflows before creating a workspace or connecting live credentials. Our SQL Read-Only Safety Checker executes the exact same sqlglot AST parser used inside DataSpeakAI's production query engine, proving that destructive writes, stacked statements, and comment-injection attempts fail closed before any query touches a database. Our SQL-to-ERD Visualizer parses PostgreSQL, MySQL, and SQLite CREATE TABLE definitions entirely inside your browser using zero backend calls, allowing you to inspect foreign keys, composite primary keys, and table structures offline. Both tools operate without accounts, tracking cookies, or stored SQL payloads. When teams are ready to ask plain-English questions over those same schemas alongside PDF documentation with verifiable source citations, they can transition seamlessly into the Starter Free workspace in seconds.",
  },
  {
    question: "Do DataSpeakAI free developer tools send my SQL queries or database schemas to a database?",
    answer:
      "No DataSpeakAI free developer tool ever opens a database connection, executes submitted SQL, or stores your pasted schema definitions. The SQL-to-ERD Visualizer runs completely client-side inside your browser tab via a pure TypeScript DDL parser and lazy-loaded React Flow canvas, which means pasted CREATE TABLE dumps never leave your machine and continue working even when disconnected from the internet. The SQL Read-Only Safety Checker sends your query text to a stateless FastAPI endpoint that parses the abstract syntax tree in memory using sqlglot and returns statement types, referenced tables, blocked write reasons, and advisory warnings without touching PostgreSQL, MySQL, SQLite, or Redis application data. Rate limiting enforces twenty requests per minute per IP address alongside an eight-kilobyte payload cap, keeping the endpoint fast, deterministic, and safe for anonymous engineering verification across desktop and mobile browsers.",
  },
] as const;

const TOOL_CARDS = [
  {
    title: "SQL Read-Only Safety Checker",
    badge: "sqlglot AST · Stateless",
    path: "/tools/sql-safety-checker",
    description:
      "Paste any PostgreSQL, MySQL, or SQLite query to inspect statement types, referenced tables, blocked DDL/DML writes, stacked multi-statements, and risky patterns like missing LIMIT clauses or SELECT *.",
    highlights: [
      "Powered by DataSpeakAI's real sqlglot AST guardrail",
      "Zero database connections or SQL execution",
      "Detects DROP, DELETE, INSERT, UPDATE, SELECT INTO & comment tricks",
    ],
    ctaLabel: "Open SQL Safety Checker",
    icon: ShieldCheck,
  },
  {
    title: "SQL-to-ERD Diagram Visualizer",
    badge: "100% Client-Side · Offline",
    path: "/tools/sql-to-erd",
    description:
      "Paste CREATE TABLE and ALTER TABLE DDL dumps to generate an interactive, auto-laid-out Entity-Relationship Diagram right in your browser with left-to-right or top-to-bottom layout and PNG export.",
    highlights: [
      "Parses PostgreSQL, MySQL, and SQLite syntax in < 50ms",
      "Includes SaaS Billing, E-Commerce & Healthcare samples",
      "Exports clean PNG diagrams with zero backend calls",
    ],
    ctaLabel: "Open SQL-to-ERD Visualizer",
    icon: GitBranch,
  },
] as const;

export function ToolsHubPage() {
  const signupHref = getAppHref("/signup");
  const isExternalSignup = signupHref.startsWith("http://") || signupHref.startsWith("https://");

  return (
    <MarketingLayout
      breadcrumbs={[
        { name: "Home", path: "/" },
        { name: "Free Tools", path: "/tools" },
      ]}
    >
      <SeoHead path="/tools" />

      <section className="mx-auto max-w-6xl px-4 pb-12 pt-14 sm:px-6">
        <div className="max-w-3xl">
          <span
            className="inline-flex items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--card)] px-3 py-1 text-xs font-medium uppercase tracking-wider text-[var(--primary)]"
            style={{ fontFamily: "var(--font-mono)" }}
          >
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            Free Developer Utilities · No Signup
          </span>
          <h1 className="mt-5 text-3xl font-semibold tracking-tight text-[var(--foreground)] sm:text-4xl lg:text-5xl">
            Free SQL Safety &amp; Schema Visualization Tools
          </h1>
          <p className="mt-4 text-base leading-relaxed text-[var(--muted-foreground)] sm:text-lg">
            Inspect LLM-generated SQL before it hits production and turn raw DDL dumps into
            interactive Entity-Relationship Diagrams—built directly from DataSpeakAI&apos;s production
            security and ERD engines.
          </p>
        </div>

        <div className="mt-10 grid grid-cols-1 gap-6 md:grid-cols-2">
          {TOOL_CARDS.map((tool) => {
            const Icon = tool.icon;
            return (
              <article
                key={tool.path}
                className="flex flex-col rounded-xl border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm transition-colors hover:border-[var(--primary)]/60"
              >
                <div className="flex items-start justify-between gap-4">
                  <span className="flex h-11 w-11 items-center justify-center rounded-lg bg-[var(--primary)]/10 text-[var(--primary)]">
                    <Icon className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <span
                    className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs text-[var(--muted-foreground)]"
                    style={{ fontFamily: "var(--font-mono)" }}
                  >
                    {tool.badge}
                  </span>
                </div>

                <h2 className="mt-5 text-xl font-semibold text-[var(--foreground)]">{tool.title}</h2>
                <p className="mt-2.5 text-sm leading-relaxed text-[var(--muted-foreground)]">
                  {tool.description}
                </p>

                <ul className="mt-5 flex-1 space-y-2 text-sm text-[var(--foreground)]">
                  {tool.highlights.map((item) => (
                    <li key={item} className="flex items-start gap-2">
                      <Database className="mt-0.5 h-4 w-4 shrink-0 text-[var(--primary)]" aria-hidden="true" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>

                <div className="mt-6 pt-4 border-t border-[var(--hairline)]">
                  <Link
                    to={tool.path}
                    className="inline-flex items-center gap-2 rounded-lg bg-[var(--primary)] px-4 py-2.5 text-sm font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                  >
                    {tool.ctaLabel}
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Link>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      <section className="border-t border-[var(--border)] bg-[var(--card)]/40 py-14">
        <div className="mx-auto max-w-4xl px-4 sm:px-6">
          <h2 className="text-2xl font-semibold tracking-tight text-[var(--foreground)]">
            How These Free SQL Tools Work
          </h2>
          <div className="mt-8 space-y-8">
            {TOOLS_HUB_GEO_QA.map((item) => (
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

      <section className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
        <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-8 sm:flex sm:items-center sm:justify-between sm:gap-6">
          <div className="max-w-2xl">
            <h2 className="text-xl font-semibold text-[var(--foreground)] sm:text-2xl">
              Ready to query your live database with these guardrails built in?
            </h2>
            <p className="mt-2 text-sm text-[var(--muted-foreground)] sm:text-base">
              Connect PostgreSQL, MySQL, SQLite, and PDF documents in one multi-tenant workspace
              with read-only sqlglot safety and verifiable Hybrid RAG citations.
            </p>
          </div>
          <div className="mt-5 shrink-0 sm:mt-0">
            {isExternalSignup ? (
              <a
                href={signupHref}
                className="inline-flex items-center gap-2 rounded-lg bg-[var(--primary)] px-5 py-3 text-sm font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
              >
                Start Free Workspace
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </a>
            ) : (
              <Link
                to={signupHref}
                className="inline-flex items-center gap-2 rounded-lg bg-[var(--primary)] px-5 py-3 text-sm font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
              >
                Start Free Workspace
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            )}
          </div>
        </div>
      </section>
    </MarketingLayout>
  );
}
