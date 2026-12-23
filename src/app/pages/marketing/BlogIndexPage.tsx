import { Link } from "react-router";
import { ArrowRight, BookOpen, Calendar, Clock, Rss } from "lucide-react";
import { MarketingLayout } from "../../components/marketing/MarketingLayout";
import { getAppHref } from "../../config/domains";
import { BLOG_INDEX_GEO_QA, BLOG_POSTS } from "../../content/blog";
import { SeoHead } from "../../seo/SeoHead";

export function BlogIndexPage() {
  const signupHref = getAppHref("/signup");
  const isExternalSignup = signupHref.startsWith("http://") || signupHref.startsWith("https://");

  return (
    <MarketingLayout
      breadcrumbs={[
        { name: "Home", path: "/" },
        { name: "Blog", path: "/blog" },
      ]}
    >
      <SeoHead path="/blog" />

      <section className="mx-auto max-w-6xl px-4 pb-12 pt-14 sm:px-6">
        <div className="flex flex-col gap-6 md:flex-row md:items-end md:justify-between">
          <div className="max-w-3xl">
            <span
              className="inline-flex items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--card)] px-3 py-1 text-xs font-medium uppercase tracking-wider text-[var(--primary)]"
              style={{ fontFamily: "var(--font-mono)" }}
            >
              <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
              Engineering Deep-Dives
            </span>
            <h1 className="mt-5 text-3xl font-semibold tracking-tight text-[var(--foreground)] sm:text-4xl lg:text-5xl">
              DataSpeakAI Engineering Blog
            </h1>
            <p className="mt-4 text-base leading-relaxed text-[var(--muted-foreground)] sm:text-lg">
              Code-grounded architecture notes on read-only NL-to-SQL guardrails, Hybrid FAISS +
              BM25 RAG, lightweight embeddable widgets, and fail-closed citation grounding.
            </p>
          </div>
          <a
            href="/rss.xml"
            className="inline-flex w-fit items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-sm font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
          >
            <Rss className="h-4 w-4" aria-hidden="true" />
            RSS Feed
          </a>
        </div>

        <div className="mt-10 grid grid-cols-1 gap-6 md:grid-cols-2">
          {BLOG_POSTS.map((post) => (
            <article
              key={post.slug}
              className="flex flex-col rounded-xl border border-[var(--border)] bg-[var(--card)] p-6 transition-colors hover:border-[var(--primary)]/60"
            >
              <div className="flex flex-wrap items-center gap-3 text-xs text-[var(--muted-foreground)]">
                <span
                  className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 font-medium text-[var(--primary)]"
                  style={{ fontFamily: "var(--font-mono)" }}
                >
                  {post.category}
                </span>
                <span className="inline-flex items-center gap-1">
                  <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                  {post.publishedAt}
                </span>
                <span className="inline-flex items-center gap-1 tabular-nums">
                  <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                  {post.readingTimeMinutes} min read
                </span>
              </div>

              <h2 className="mt-4 text-xl font-semibold leading-snug text-[var(--foreground)]">
                <Link to={post.path} className="hover:text-[var(--primary)] transition-colors">
                  {post.title}
                </Link>
              </h2>

              <p className="mt-3 flex-1 text-sm leading-relaxed text-[var(--muted-foreground)]">
                {post.excerpt}
              </p>

              <div className="mt-5 flex flex-wrap gap-1.5">
                {post.tags.map((tag) => (
                  <span
                    key={tag}
                    className="rounded bg-[var(--background)] px-2 py-0.5 text-xs text-[var(--muted-foreground)]"
                    style={{ fontFamily: "var(--font-mono)" }}
                  >
                    #{tag}
                  </span>
                ))}
              </div>

              <div className="mt-5 border-t border-[var(--hairline)] pt-4">
                <Link
                  to={post.path}
                  className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--primary)] hover:underline"
                >
                  Read deep-dive
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </Link>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section className="border-t border-[var(--border)] bg-[var(--card)]/40 py-14">
        <div className="mx-auto max-w-4xl px-4 sm:px-6">
          <h2 className="text-2xl font-semibold tracking-tight text-[var(--foreground)]">
            About This Engineering Blog
          </h2>
          <div className="mt-8 space-y-8">
            {BLOG_INDEX_GEO_QA.map((item) => (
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
              Try the architecture live in your own workspace
            </h2>
            <p className="mt-2 text-sm text-[var(--muted-foreground)] sm:text-base">
              Test queries with the free SQL Safety Checker, visualize schemas offline, or launch a
              free DataSpeakAI workspace in minutes.
            </p>
          </div>
          <div className="mt-5 flex shrink-0 flex-wrap gap-3 sm:mt-0">
            {isExternalSignup ? (
              <a
                href={signupHref}
                className="inline-flex items-center gap-2 rounded-lg bg-[var(--primary)] px-5 py-2.5 text-sm font-medium text-[var(--primary-foreground)] hover:opacity-90"
              >
                Start Free
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </a>
            ) : (
              <Link
                to={signupHref}
                className="inline-flex items-center gap-2 rounded-lg bg-[var(--primary)] px-5 py-2.5 text-sm font-medium text-[var(--primary-foreground)] hover:opacity-90"
              >
                Start Free
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            )}
            <Link
              to="/tools"
              className="inline-flex items-center rounded-lg border border-[var(--border)] px-4 py-2.5 text-sm font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
            >
              Free Tools
            </Link>
          </div>
        </div>
      </section>
    </MarketingLayout>
  );
}
