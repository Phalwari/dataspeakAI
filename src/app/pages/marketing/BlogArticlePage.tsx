import { Link } from "react-router";
import { ArrowLeft, ArrowRight, Calendar, Clock, User } from "lucide-react";
import { MarketingLayout } from "../../components/marketing/MarketingLayout";
import { getAppHref } from "../../config/domains";
import { getBlogPostBySlug, type BlogPost } from "../../content/blog";
import { SeoHead } from "../../seo/SeoHead";

interface BlogArticlePageProps {
  post: BlogPost;
}

export function BlogArticlePage({ post }: BlogArticlePageProps) {
  const signupHref = getAppHref("/signup");
  const isExternalSignup = signupHref.startsWith("http://") || signupHref.startsWith("https://");

  return (
    <MarketingLayout
      breadcrumbs={[
        { name: "Home", path: "/" },
        { name: "Blog", path: "/blog" },
        { name: post.shortTitle, path: post.path },
      ]}
    >
      <SeoHead path={post.path} />

      <article className="mx-auto max-w-6xl px-4 pb-16 pt-12 sm:px-6">
        <div className="max-w-3xl">
          <Link
            to="/blog"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            All Engineering Articles
          </Link>

          <div className="mt-5 flex flex-wrap items-center gap-3 text-xs text-[var(--muted-foreground)]">
            <span
              className="rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 font-medium text-[var(--primary)]"
              style={{ fontFamily: "var(--font-mono)" }}
            >
              {post.category}
            </span>
            <span className="inline-flex items-center gap-1">
              <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
              Published {post.publishedAt}
            </span>
            <span className="inline-flex items-center gap-1 tabular-nums">
              <Clock className="h-3.5 w-3.5" aria-hidden="true" />
              {post.readingTimeMinutes} min read
            </span>
          </div>

          <h1 className="mt-4 text-3xl font-semibold leading-tight tracking-tight text-[var(--foreground)] sm:text-4xl">
            {post.title}
          </h1>

          <p className="mt-4 text-base leading-relaxed text-[var(--muted-foreground)] sm:text-lg">
            {post.excerpt}
          </p>

          <div className="mt-6 flex items-center gap-3 border-y border-[var(--hairline)] py-3 text-sm">
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--primary)]/10 text-[var(--primary)]">
              <User className="h-4 w-4" aria-hidden="true" />
            </span>
            <div>
              <a
                href={post.author.sameAs[0] ?? post.author.url}
                target="_blank"
                rel="noopener noreferrer"
                className="font-medium text-[var(--foreground)] hover:text-[var(--primary)]"
              >
                {post.author.name}
              </a>
              <p className="text-xs text-[var(--muted-foreground)]">
                {post.author.role} · Updated {post.updatedAt}
              </p>
            </div>
          </div>
        </div>

        <div className="mt-10 grid grid-cols-1 gap-10 lg:grid-cols-12">
          <aside className="order-2 lg:order-2 lg:col-span-4">
            <div className="sticky top-20 space-y-6">
              <nav
                aria-label="Table of contents"
                className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-5"
              >
                <span
                  className="text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground)]"
                  style={{ fontFamily: "var(--font-mono)" }}
                >
                  On This Page
                </span>
                <ul className="mt-3 space-y-2 text-sm">
                  {post.sections.map((section) => (
                    <li key={section.id}>
                      <a
                        href={`#${section.id}`}
                        className="text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
                      >
                        {section.heading}
                      </a>
                    </li>
                  ))}
                  <li>
                    <a
                      href="#key-questions"
                      className="text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
                    >
                      Key Technical Questions
                    </a>
                  </li>
                </ul>
              </nav>

              <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-5">
                <p className="text-sm font-semibold text-[var(--foreground)]">
                  Explore DataSpeakAI Free
                </p>
                <p className="mt-1.5 text-xs leading-relaxed text-[var(--muted-foreground)]">
                  Query PostgreSQL, MySQL, and PDF documents with read-only sqlglot safety and
                  verifiable citations.
                </p>
                <div className="mt-4">
                  {isExternalSignup ? (
                    <a
                      href={signupHref}
                      className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)] hover:opacity-90"
                    >
                      Start Free Workspace
                      <ArrowRight className="h-4 w-4" aria-hidden="true" />
                    </a>
                  ) : (
                    <Link
                      to={signupHref}
                      className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)] hover:opacity-90"
                    >
                      Start Free Workspace
                      <ArrowRight className="h-4 w-4" aria-hidden="true" />
                    </Link>
                  )}
                </div>
              </div>
            </div>
          </aside>

          <div className="order-1 space-y-10 lg:order-1 lg:col-span-8">
            {post.sections.map((section) => (
              <section key={section.id} id={section.id} className="scroll-mt-24 space-y-4">
                <h2 className="text-2xl font-semibold tracking-tight text-[var(--foreground)]">
                  {section.heading}
                </h2>
                {section.paragraphs.map((paragraph, idx) => (
                  <p
                    key={idx}
                    className="text-base leading-relaxed text-[var(--muted-foreground)]"
                  >
                    {paragraph}
                  </p>
                ))}
                {section.code && (
                  <div className="overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)]">
                    <div
                      className="flex items-center justify-between border-b border-[var(--border)] bg-[var(--background)] px-4 py-2 text-xs text-[var(--muted-foreground)]"
                      style={{ fontFamily: "var(--font-mono)" }}
                    >
                      <span>{section.code.filename}</span>
                      <span className="uppercase">{section.code.language}</span>
                    </div>
                    <pre
                      className="overflow-x-auto p-4 text-xs leading-relaxed text-[var(--foreground)] sm:text-sm"
                      style={{ fontFamily: "var(--font-mono)" }}
                    >
                      <code>{section.code.snippet}</code>
                    </pre>
                  </div>
                )}
              </section>
            ))}

            <section id="key-questions" className="scroll-mt-24 border-t border-[var(--border)] pt-10">
              <h2 className="text-2xl font-semibold tracking-tight text-[var(--foreground)]">
                Key Technical Questions
              </h2>
              <div className="mt-6 space-y-8">
                {post.geoQaBlocks.map((qa) => (
                  <div key={qa.question} className="space-y-2">
                    <h3 className="text-lg font-medium text-[var(--foreground)]">{qa.question}</h3>
                    <p className="text-sm leading-relaxed text-[var(--muted-foreground)] sm:text-base">
                      {qa.answer}
                    </p>
                  </div>
                ))}
              </div>
            </section>

            <section className="border-t border-[var(--border)] pt-10">
              <h2 className="text-xl font-semibold text-[var(--foreground)]">Related Resources</h2>
              <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
                {post.relatedLinks.map((link) => (
                  <Link
                    key={link.to}
                    to={link.to}
                    className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4 transition-colors hover:border-[var(--primary)]"
                  >
                    <div className="text-sm font-semibold text-[var(--foreground)]">{link.label}</div>
                    <p className="mt-1.5 text-xs leading-relaxed text-[var(--muted-foreground)]">
                      {link.description}
                    </p>
                  </Link>
                ))}
              </div>
            </section>
          </div>
        </div>
      </article>
    </MarketingLayout>
  );
}

function makePostPage(slug: string) {
  const post = getBlogPostBySlug(slug);
  if (!post) {
    throw new Error(`Missing blog post definition for slug: ${slug}`);
  }
  return function BoundBlogPostPage() {
    return <BlogArticlePage post={post} />;
  };
}

export const SqlglotAstBlogPostPage = makePostPage("sqlglot-ast-sql-injection-prevention");
export const HybridRagBlogPostPage = makePostPage("hybrid-faiss-bm25-rrf-cross-encoder-rag");
export const LightweightWidgetBlogPostPage = makePostPage(
  "lightweight-embeddable-ai-chatbot-widget-origin-hmac"
);
export const CitationGroundingBlogPostPage = makePostPage(
  "fail-closed-citation-grounding-sql-rag"
);
