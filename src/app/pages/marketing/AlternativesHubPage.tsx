import { Link } from "react-router";
import { ArrowRight } from "lucide-react";
import { MarketingLayout } from "../../components/marketing/MarketingLayout";
import { COMPARISON_PAGES } from "../../content/comparisons";
import type { GeoQaBlock } from "../../content/comparisons/types";
import { getAppHref } from "../../config/domains";
import { SeoHead } from "../../seo/SeoHead";

export const ALTERNATIVES_HUB_GEO_QA: readonly GeoQaBlock[] = [
  {
    question: "How do I choose between DataSpeakAI, Julius AI, Chatbase, BlazeSQL, and Draxlr?",
    answer:
      "Choosing the right conversational analytics or chatbot platform starts with where your authoritative answers actually live inside the business. Teams focused purely on ad-hoc Python notebook exploration of uploaded spreadsheets often favor Julius AI on individual plans, while customer support teams seeking quick website scraping and tier-1 ticket deflection often start with Chatbase. Organizations that only query relational databases inside Slack or Microsoft Teams may evaluate BlazeSQL, and teams building traditional white-label BI dashboards with visual query builders often look at Draxlr. DataSpeakAI fits teams that need live structured SQL analytics and unstructured PDF or DOCX knowledge retrieval inside a single multi-tenant workspace backed by read-only sqlglot AST validation, fail-closed citation grounding, and a lightweight embeddable widget under 30 KB gzipped. Transparent flat monthly plans from Starter Free through Pro and Enterprise keep team collaboration affordable without forcing abrupt enterprise tier jumps.",
  },
  {
    question: "Why do these comparisons include verified date stamps and competitor strengths?",
    answer:
      "Honest software comparisons help technical buyers make defensible architecture decisions faster without wading through biased marketing claims. Pricing tiers, monthly credit allocations, connector limits, and security add-ons across AI SaaS vendors shift frequently, so every comparison in this hub carries an explicit December 2026 verification date alongside a clear affiliation disclosure stating that DataSpeakAI is independent of every vendor mentioned. Rather than hiding what competing products do well, each page explicitly highlights the workflows where Julius AI, Chatbase, BlazeSQL, or Draxlr remain strong, practical options. That balanced structure ensures engineers, analysts, and founders can map real requirements—such as live PostgreSQL access, persistent Hybrid RAG citations, origin-checked HMAC widget sessions, OIDC SSO, SCIM 2.0, or local desktop execution—directly to each tool's documented architecture before investing engineering hours running a proof of concept with their own schemas and business documents.",
  },
];

const HUB_MATRIX = [
  {
    platform: "DataSpeakAI",
    bestFor: "Unified live SQL + Hybrid PDF RAG + embeddable widget",
    entryPrice: "$0 Starter · $49 Pro · $199 Enterprise",
    liveSql: "PostgreSQL, MySQL, SQLite (sqlglot read-only)",
    documentRag: "FAISS + BM25 + Cross-Encoder citations",
  },
  {
    platform: "Julius AI",
    bestFor: "Individual Python notebook analysis & research agents",
    entryPrice: "$20 Plus · $45 Pro · $450 Business",
    liveSql: "Live DB connectors on Business tier",
    documentRag: "File upload analysis (7-day retention on Plus/Pro)",
  },
  {
    platform: "Chatbase",
    bestFor: "Rapid website scraping & support ticket deflection",
    entryPrice: "$0 Free · $40 Hobby · $150 Std · $500 Pro",
    liveSql: "Document / action focused (no native SQL BI)",
    documentRag: "Core strength (knowledge bases & FAQs)",
  },
  {
    platform: "BlazeSQL",
    bestFor: "Slack/Teams/Copilot SQL chat & local desktop mode",
    entryPrice: "~$150/mo entry · ~$400+/mo team",
    liveSql: "MySQL, PostgreSQL, Snowflake, BigQuery",
    documentRag: "Schema context & metrics knowledge base",
  },
  {
    platform: "Draxlr",
    bestFor: "No-code BI dashboards & embedded SaaS analytics",
    entryPrice: "~$75 Premium · ~$250 Power · ~$500+ Ent",
    liveSql: "SQL editor, visual builder & AI chat",
    documentRag: "SQL & dashboard focused",
  },
] as const;

function SignupLink({ className, children }: { className: string; children: string }) {
  const href = getAppHref("/signup");
  if (href.startsWith("http://") || href.startsWith("https://")) {
    return (
      <a href={href} className={className}>
        {children}
      </a>
    );
  }
  return (
    <Link to={href} className={className}>
      {children}
    </Link>
  );
}

export function AlternativesHubPage() {
  return (
    <MarketingLayout
      breadcrumbs={[
        { name: "Home", path: "/" },
        { name: "Alternatives", path: "/alternatives" },
      ]}
    >
      <SeoHead path="/alternatives" />

      <section className="mx-auto max-w-6xl px-4 pb-10 pt-14 sm:px-6">
        <div className="max-w-3xl">
          <p
            className="text-xs font-semibold uppercase tracking-widest text-[var(--primary)]"
            style={{ fontFamily: "var(--font-mono)" }}
          >
            // COMPARE CONVERSATIONAL BI &amp; RAG PLATFORMS
          </p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-[var(--foreground)] sm:text-5xl">
            DataSpeakAI Alternatives &amp; Platform Comparisons
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[var(--muted-foreground)]">
            Side-by-side architectural and pricing comparisons verified as of December 2026. Evaluate DataSpeakAI
            against Julius AI, Chatbase, BlazeSQL, and Draxlr based on live SQL safety, Hybrid RAG citations, team
            governance, and widget embedding.
          </p>
        </div>

        <div className="mt-10 grid grid-cols-1 gap-6 md:grid-cols-3">
          {COMPARISON_PAGES.map((page) => (
            <Link
              key={page.slug}
              to={page.path}
              className="group flex flex-col justify-between rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm transition-colors hover:border-[var(--primary)]"
            >
              <div>
                <p
                  className="text-xs font-semibold uppercase tracking-wider text-[var(--primary)]"
                  style={{ fontFamily: "var(--font-mono)" }}
                >
                  VERIFIED {page.verifiedDate.toUpperCase()}
                </p>
                <h2 className="mt-2 text-xl font-semibold text-[var(--foreground)]">{page.shortLabel}</h2>
                <p className="mt-3 text-sm leading-relaxed text-[var(--muted-foreground)]">{page.cardSummary}</p>
              </div>
              <span className="mt-6 inline-flex items-center gap-1.5 text-sm font-semibold text-[var(--primary)]">
                Read full comparison
                <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
              </span>
            </Link>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
        <h2 className="text-2xl font-semibold tracking-tight text-[var(--foreground)]">
          Quick buyer decision matrix (December 2026)
        </h2>
        <div className="mt-5 overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--card)]">
          <table className="w-full min-w-[760px] border-collapse text-left text-sm">
            <thead className="border-b border-[var(--border)] bg-[var(--muted)]">
              <tr>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Platform
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Best Fit
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Entry &amp; Team Pricing
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Live SQL
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Document RAG
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--hairline)]">
              {HUB_MATRIX.map((row) => (
                <tr key={row.platform}>
                  <th scope="row" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                    {row.platform}
                  </th>
                  <td className="px-4 py-3 text-[var(--muted-foreground)]">{row.bestFor}</td>
                  <td className="px-4 py-3 text-[var(--foreground)] tabular-nums">{row.entryPrice}</td>
                  <td className="px-4 py-3 text-[var(--muted-foreground)]">{row.liveSql}</td>
                  <td className="px-4 py-3 text-[var(--muted-foreground)]">{row.documentRag}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="mx-auto max-w-4xl px-4 py-10 sm:px-6">
        <div className="space-y-6">
          {ALTERNATIVES_HUB_GEO_QA.map((item) => (
            <article key={item.question} className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-6">
              <h2 className="text-xl font-semibold text-[var(--foreground)]">{item.question}</h2>
              <p className="mt-3 text-base leading-relaxed text-[var(--muted-foreground)]">{item.answer}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 pb-16 pt-4 sm:px-6">
        <div className="flex flex-col items-start justify-between gap-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-8 sm:flex-row sm:items-center">
          <div>
            <h2 className="text-2xl font-semibold text-[var(--foreground)]">
              Test your real PostgreSQL schema and PDFs side by side
            </h2>
            <p className="mt-2 text-sm text-[var(--muted-foreground)]">
              Also explore{" "}
              <Link to="/pricing" className="font-medium text-[var(--primary)] hover:underline">
                Pricing
              </Link>{" "}
              and{" "}
              <Link to="/security" className="font-medium text-[var(--primary)] hover:underline">
                Security Architecture
              </Link>
              .
            </p>
          </div>
          <SignupLink className="shrink-0 rounded-lg bg-[var(--primary)] px-6 py-3 text-sm font-semibold text-[var(--primary-foreground)] hover:opacity-90">
            Start Free
          </SignupLink>
        </div>
      </section>
    </MarketingLayout>
  );
}
