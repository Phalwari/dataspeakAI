import { Link } from "react-router";
import { ArrowRight, CheckCircle2 } from "lucide-react";
import { MarketingLayout } from "../../components/marketing/MarketingLayout";
import { USE_CASE_BY_SLUG, type UseCasePageData } from "../../content/useCases";
import { getAppHref } from "../../config/domains";
import { SeoHead } from "../../seo/SeoHead";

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

export function UseCasePage({ slug }: { slug: UseCasePageData["slug"] }) {
  const data = USE_CASE_BY_SLUG[slug];

  return (
    <MarketingLayout
      breadcrumbs={[
        { name: "Home", path: "/" },
        { name: data.breadcrumbLabel, path: data.path },
      ]}
    >
      <SeoHead path={data.path} />

      <section className="mx-auto max-w-6xl px-4 pb-12 pt-14 sm:px-6">
        <div className="max-w-3xl">
          <p
            className="text-xs font-semibold uppercase tracking-widest text-[var(--primary)]"
            style={{ fontFamily: "var(--font-mono)" }}
          >
            {data.eyebrow}
          </p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-[var(--foreground)] sm:text-5xl">
            {data.h1}
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[var(--muted-foreground)]">{data.subtitle}</p>
          <div className="mt-6 flex flex-wrap gap-3">
            <SignupLink className="rounded-lg bg-[var(--primary)] px-5 py-2.5 text-sm font-semibold text-[var(--primary-foreground)] hover:opacity-90">
              Start Free Workspace
            </SignupLink>
            <Link
              to="/security"
              className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-5 py-2.5 text-sm font-semibold text-[var(--foreground)] hover:bg-[var(--muted)]"
            >
              Read Security Architecture
            </Link>
          </div>
        </div>

        <div className="mt-10 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5 sm:p-6">
          <p
            className="text-xs font-semibold uppercase tracking-wider text-[var(--primary)]"
            style={{ fontFamily: "var(--font-mono)" }}
          >
            {data.sampleLabel}
          </p>
          <pre
            className="mt-3 overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--background)] p-4 text-xs leading-relaxed text-[var(--foreground)]"
            style={{ fontFamily: "var(--font-mono)" }}
          >
            {data.sampleCode}
          </pre>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
        <h2 className="text-2xl font-semibold tracking-tight text-[var(--foreground)]">
          Core architecture &amp; capabilities
        </h2>
        <div className="mt-6 grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
          {data.capabilities.map((cap) => (
            <article
              key={cap.title}
              className="flex flex-col rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm"
            >
              <div className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--primary)]" aria-hidden="true" />
                <h3 className="text-lg font-semibold text-[var(--foreground)]">{cap.title}</h3>
              </div>
              <p className="mt-2.5 flex-1 text-sm leading-relaxed text-[var(--muted-foreground)]">{cap.body}</p>
              <p
                className="mt-4 border-t border-[var(--hairline)] pt-3 text-xs text-[var(--muted-foreground)]"
                style={{ fontFamily: "var(--font-mono)" }}
              >
                {cap.detail}
              </p>
            </article>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
        <h2 className="text-2xl font-semibold tracking-tight text-[var(--foreground)]">How it works in three steps</h2>
        <div className="mt-6 grid grid-cols-1 gap-6 md:grid-cols-3">
          {data.workflowSteps.map((step) => (
            <article key={step.step} className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6">
              <span
                className="text-xs font-semibold tracking-widest text-[var(--primary)]"
                style={{ fontFamily: "var(--font-mono)" }}
              >
                STEP {step.step}
              </span>
              <h3 className="mt-2 text-lg font-semibold text-[var(--foreground)]">{step.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-[var(--muted-foreground)]">{step.body}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-4xl px-4 py-10 sm:px-6">
        <h2 className="mb-6 text-2xl font-semibold tracking-tight text-[var(--foreground)]">
          Frequently asked architecture questions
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

      <section className="mx-auto max-w-6xl px-4 pb-10 pt-4 sm:px-6">
        <h2 className="text-xl font-semibold text-[var(--foreground)]">Related guides &amp; comparisons</h2>
        <div className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
          {data.relatedLinks.map((link) => (
            <Link
              key={link.to}
              to={link.to}
              className="group flex flex-col justify-between rounded-xl border border-[var(--border)] bg-[var(--card)] p-5 transition-colors hover:border-[var(--primary)]"
            >
              <div>
                <p className="text-sm font-semibold text-[var(--foreground)]">{link.label}</p>
                <p className="mt-1.5 text-xs leading-relaxed text-[var(--muted-foreground)]">{link.summary}</p>
              </div>
              <span className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-[var(--primary)]">
                Explore <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
              </span>
            </Link>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 pb-16 pt-4 sm:px-6">
        <div className="flex flex-col items-start justify-between gap-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-8 sm:flex-row sm:items-center">
          <div>
            <h2 className="text-2xl font-semibold text-[var(--foreground)]">{data.ctaHeadline}</h2>
            <p className="mt-2 text-sm text-[var(--muted-foreground)]">{data.ctaSubcopy}</p>
          </div>
          <SignupLink className="shrink-0 rounded-lg bg-[var(--primary)] px-6 py-3 text-sm font-semibold text-[var(--primary-foreground)] hover:opacity-90">
            Start Free
          </SignupLink>
        </div>
      </section>
    </MarketingLayout>
  );
}

export function ChatWithPostgresqlPage() {
  return <UseCasePage slug="chat-with-postgresql" />;
}

export function SqlAndPdfChatbotPage() {
  return <UseCasePage slug="sql-and-pdf-chatbot" />;
}
