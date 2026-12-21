import { Link } from "react-router";
import { ArrowRight, CheckCircle2, Info, Scale } from "lucide-react";
import { MarketingLayout } from "./MarketingLayout";
import { getAppHref } from "../../config/domains";
import { SeoHead } from "../../seo/SeoHead";
import type { ComparisonPageData } from "../../content/comparisons/types";

interface ComparisonPageTemplateProps {
  data: ComparisonPageData;
  relatedPages: readonly ComparisonPageData[];
}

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

export function ComparisonPageTemplate({ data, relatedPages }: ComparisonPageTemplateProps) {
  const hasSecondary = Boolean(data.secondaryCompetitorName);

  return (
    <MarketingLayout
      breadcrumbs={[
        { name: "Home", path: "/" },
        { name: "Alternatives", path: "/alternatives" },
        { name: data.shortLabel, path: data.path },
      ]}
    >
      <SeoHead path={data.path} />

      <section className="mx-auto max-w-6xl px-4 pb-10 pt-14 sm:px-6">
        <div className="max-w-4xl">
          <p
            className="text-xs font-semibold uppercase tracking-widest text-[var(--primary)]"
            style={{ fontFamily: "var(--font-mono)" }}
          >
            // PRODUCT COMPARISON · VERIFIED {data.verifiedDate.toUpperCase()}
          </p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-[var(--foreground)] sm:text-5xl">
            {data.h1}
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[var(--muted-foreground)]">{data.subtitle}</p>

          <div className="mt-6 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5 sm:p-6">
            <div className="flex items-start gap-3">
              <Scale className="mt-0.5 h-5 w-5 shrink-0 text-[var(--primary)]" aria-hidden="true" />
              <div>
                <p
                  className="text-xs font-semibold uppercase tracking-wider text-[var(--primary)]"
                  style={{ fontFamily: "var(--font-mono)" }}
                >
                  SUMMARY VERDICT
                </p>
                <p className="mt-2 text-base leading-relaxed text-[var(--foreground)]">{data.verdictSummary}</p>
              </div>
            </div>
            <div className="mt-5 flex flex-wrap gap-3">
              <SignupLink className="rounded-lg bg-[var(--primary)] px-5 py-2.5 text-sm font-semibold text-[var(--primary-foreground)] hover:opacity-90">
                Try DataSpeakAI Free
              </SignupLink>
              <Link
                to="/pricing"
                className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-5 py-2.5 text-sm font-semibold text-[var(--foreground)] hover:bg-[var(--muted)]"
              >
                View DataSpeakAI Pricing
              </Link>
            </div>
          </div>

          <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-[var(--hairline)] bg-[var(--muted)]/60 p-4 text-xs leading-relaxed text-[var(--muted-foreground)]">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-[var(--muted-foreground)]" aria-hidden="true" />
            <div>
              <p>
                <strong className="text-[var(--foreground)]">
                  Pricing &amp; features verified as of {data.verifiedDate}.
                </strong>{" "}
                SaaS pricing and feature allocations can change; always confirm current terms on each vendor&apos;s
                official pricing page before purchasing.
              </p>
              <p className="mt-1">{data.affiliationDisclosure}</p>
            </div>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <h2 className="text-2xl font-semibold tracking-tight text-[var(--foreground)]">
          Feature &amp; architecture matrix
        </h2>
        <div className="mt-5 overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--card)]">
          <table className="w-full min-w-[680px] border-collapse text-left text-sm">
            <thead className="border-b border-[var(--border)] bg-[var(--muted)]">
              <tr>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Capability
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--primary)]">
                  DataSpeakAI
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  {data.competitorName}
                </th>
                {hasSecondary && (
                  <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                    {data.secondaryCompetitorName}
                  </th>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--hairline)]">
              {data.featureMatrix.map((row) => (
                <tr key={row.capability}>
                  <th scope="row" className="px-4 py-3 font-medium text-[var(--foreground)]">
                    {row.capability}
                  </th>
                  <td className="px-4 py-3 text-[var(--foreground)]">{row.dataspeak}</td>
                  <td className="px-4 py-3 text-[var(--muted-foreground)]">{row.competitor}</td>
                  {hasSecondary && (
                    <td className="px-4 py-3 text-[var(--muted-foreground)]">{row.secondaryCompetitor ?? "—"}</td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <h2 className="text-2xl font-semibold tracking-tight text-[var(--foreground)]">
          Pricing snapshot (as of {data.verifiedDate})
        </h2>
        <div className="mt-5 overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--card)]">
          <table className="w-full min-w-[680px] border-collapse text-left text-sm">
            <thead className="border-b border-[var(--border)] bg-[var(--muted)]">
              <tr>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Platform
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Tier
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Monthly Price
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Key Limits
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Notes
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--hairline)]">
              {data.pricingSnapshot.map((row) => (
                <tr key={`${row.vendor}-${row.tier}`}>
                  <th scope="row" className="px-4 py-3 font-medium text-[var(--foreground)]">
                    {row.vendor}
                  </th>
                  <td className="px-4 py-3 text-[var(--foreground)]">{row.tier}</td>
                  <td className="px-4 py-3 font-semibold text-[var(--foreground)] tabular-nums">{row.monthlyPrice}</td>
                  <td className="px-4 py-3 text-[var(--muted-foreground)]">{row.keyLimits}</td>
                  <td className="px-4 py-3 text-[var(--muted-foreground)]">{row.notes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="mt-8 flex flex-col items-start justify-between gap-4 rounded-2xl border border-[var(--primary)]/30 bg-[var(--accent)]/60 p-6 sm:flex-row sm:items-center">
          <div>
            <h3 className="text-lg font-semibold text-[var(--foreground)]">{data.ctaHeadline}</h3>
            <p className="mt-1 text-sm text-[var(--muted-foreground)]">{data.ctaSubcopy}</p>
          </div>
          <SignupLink className="shrink-0 rounded-lg bg-[var(--primary)] px-5 py-2.5 text-sm font-semibold text-[var(--primary-foreground)] hover:opacity-90">
            Start Free Workspace
          </SignupLink>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <article className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6">
            <h2 className="text-xl font-semibold text-[var(--foreground)]">
              Where {data.competitorName}
              {hasSecondary ? ` & ${data.secondaryCompetitorName}` : ""} shine
            </h2>
            <p className="mt-2 text-sm text-[var(--muted-foreground)]">
              An honest assessment of scenarios where the existing product is often the stronger choice:
            </p>
            <ul className="mt-4 space-y-3 text-sm leading-relaxed text-[var(--muted-foreground)]">
              {data.competitorStrengths.map((point) => (
                <li key={point} className="flex items-start gap-2.5">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[var(--muted-foreground)]" aria-hidden="true" />
                  <span>{point}</span>
                </li>
              ))}
            </ul>
          </article>

          <article className="rounded-2xl border border-[var(--primary)]/30 bg-[var(--card)] p-6">
            <h2 className="text-xl font-semibold text-[var(--foreground)]">When teams choose DataSpeakAI</h2>
            <p className="mt-2 text-sm text-[var(--muted-foreground)]">
              Scenarios where a unified NL-to-SQL and Hybrid RAG architecture delivers clear operational advantages:
            </p>
            <ul className="mt-4 space-y-3 text-sm leading-relaxed text-[var(--foreground)]">
              {data.dataspeakAdvantages.map((point) => (
                <li key={point} className="flex items-start gap-2.5">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[var(--primary)]" aria-hidden="true" />
                  <span>{point}</span>
                </li>
              ))}
            </ul>
          </article>
        </div>
      </section>

      <section className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
        <div className="space-y-10">
          {data.deepDiveSections.map((section) => (
            <article key={section.heading}>
              <h2 className="text-2xl font-semibold tracking-tight text-[var(--foreground)]">{section.heading}</h2>
              <div className="mt-4 space-y-4 text-base leading-relaxed text-[var(--muted-foreground)]">
                {section.paragraphs.map((paragraph, idx) => (
                  <p key={idx}>{paragraph}</p>
                ))}
              </div>
            </article>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-4xl px-4 py-10 sm:px-6">
        <h2 className="mb-6 text-2xl font-semibold tracking-tight text-[var(--foreground)]">
          Common buyer questions
        </h2>
        <div className="space-y-6">
          {data.geoQaBlocks.map((item) => (
            <article key={item.question} className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-6">
              <h3 className="text-lg font-semibold text-[var(--foreground)]">{item.question}</h3>
              <p className="mt-3 text-base leading-relaxed text-[var(--muted-foreground)]">{item.answer}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 pb-16 pt-6 sm:px-6">
        <h2 className="text-xl font-semibold text-[var(--foreground)]">Related comparisons &amp; guides</h2>
        <div className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
          {relatedPages.map((rel) => (
            <Link
              key={rel.slug}
              to={rel.path}
              className="group flex flex-col justify-between rounded-xl border border-[var(--border)] bg-[var(--card)] p-5 transition-colors hover:border-[var(--primary)]"
            >
              <div>
                <p className="text-sm font-semibold text-[var(--foreground)]">{rel.shortLabel}</p>
                <p className="mt-1.5 text-xs leading-relaxed text-[var(--muted-foreground)]">{rel.cardSummary}</p>
              </div>
              <span className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-[var(--primary)]">
                Read comparison <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
              </span>
            </Link>
          ))}
          <Link
            to="/chat-with-postgresql"
            className="group flex flex-col justify-between rounded-xl border border-[var(--border)] bg-[var(--card)] p-5 transition-colors hover:border-[var(--primary)]"
          >
            <div>
              <p className="text-sm font-semibold text-[var(--foreground)]">Chat with PostgreSQL</p>
              <p className="mt-1.5 text-xs leading-relaxed text-[var(--muted-foreground)]">
                Read-only AI SQL copilot with schema introspection, ERDs, and governed joins.
              </p>
            </div>
            <span className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-[var(--primary)]">
              Explore guide <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
            </span>
          </Link>
          <Link
            to="/sql-and-pdf-chatbot"
            className="group flex flex-col justify-between rounded-xl border border-[var(--border)] bg-[var(--card)] p-5 transition-colors hover:border-[var(--primary)]"
          >
            <div>
              <p className="text-sm font-semibold text-[var(--foreground)]">SQL &amp; PDF Hybrid Chatbot</p>
              <p className="mt-1.5 text-xs leading-relaxed text-[var(--muted-foreground)]">
                Combine relational SQL queries with FAISS + BM25 + Cross-Encoder document citations.
              </p>
            </div>
            <span className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-[var(--primary)]">
              Explore guide <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
            </span>
          </Link>
        </div>
      </section>
    </MarketingLayout>
  );
}
