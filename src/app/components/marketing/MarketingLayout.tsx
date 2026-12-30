import { useEffect, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router";
import { ChevronRight, Database, Menu, X } from "lucide-react";
import { getAppHref } from "../../config/domains";
import {
  captureFirstTouchFromWindow,
  maybeInjectCloudflareBeacon,
  trackMarketingEvent,
} from "../../utils/attribution";

export interface BreadcrumbEntry {
  name: string;
  path: string;
}

interface MarketingLayoutProps {
  breadcrumbs: readonly BreadcrumbEntry[];
  children: ReactNode;
}

const TOP_NAV_LINKS = [
  { label: "Platform", to: "/" },
  { label: "Pricing", to: "/pricing" },
  { label: "Security", to: "/security" },
  { label: "Compare", to: "/alternatives" },
  { label: "Free Tools", to: "/tools" },
  { label: "Blog", to: "/blog" },
] as const;

function AppAuthLink({
  to,
  className,
  children,
}: {
  to: "/login" | "/signup";
  className?: string;
  children: ReactNode;
}) {
  const href = getAppHref(to);
  const syncHref = (el: HTMLAnchorElement) => {
    const fresh = getAppHref(to);
    if (fresh.startsWith("http://") || fresh.startsWith("https://")) {
      el.href = fresh;
    }
  };
  const handleClick = (e: React.MouseEvent<HTMLAnchorElement>) => {
    syncHref(e.currentTarget);
    if (to === "/signup") {
      trackMarketingEvent("cta_click", { target: "signup" });
    }
  };
  if (href.startsWith("http://") || href.startsWith("https://")) {
    return (
      <a
        href={href}
        className={className}
        onPointerDown={(e) => syncHref(e.currentTarget)}
        onClick={handleClick}
      >
        {children}
      </a>
    );
  }
  return (
    <Link to={href} className={className} onClick={handleClick}>
      {children}
    </Link>
  );
}

export function MarketingLayout({ breadcrumbs, children }: MarketingLayoutProps) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [, setAttributionVersion] = useState(0);
  const location = useLocation();

  useEffect(() => {
    captureFirstTouchFromWindow();
    setAttributionVersion((v) => v + 1);
    maybeInjectCloudflareBeacon();
    trackMarketingEvent("pageview");
  }, [location.pathname]);

  return (
    <div
      className="min-h-screen flex flex-col bg-[var(--background)] text-[var(--foreground)]"
      style={{ fontFamily: "var(--font-sans)" }}
    >
      <header className="sticky top-0 z-40 border-b border-[var(--border)] bg-[var(--card)]/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <Link
            to="/"
            className="flex items-center gap-2.5 text-[var(--foreground)] no-underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] rounded-md"
          >
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[var(--primary)] text-[var(--primary-foreground)]">
              <Database className="h-4 w-4" aria-hidden="true" />
            </span>
            <span className="text-base font-semibold tracking-tight">DataSpeakAI</span>
          </Link>

          <nav className="hidden md:flex items-center gap-6" aria-label="Primary marketing navigation">
            {TOP_NAV_LINKS.map((item) => (
              <Link
                key={item.to}
                to={item.to}
                className="text-sm font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] rounded-sm"
              >
                {item.label}
              </Link>
            ))}
          </nav>

          <div className="hidden md:flex items-center gap-3">
            <AppAuthLink
              to="/login"
              className="rounded-lg px-3 py-2 text-sm font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              Sign In
            </AppAuthLink>
            <AppAuthLink
              to="/signup"
              className="rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              Start Free
            </AppAuthLink>
          </div>

          <button
            type="button"
            className="inline-flex md:hidden items-center justify-center rounded-lg border border-[var(--border)] p-2 text-[var(--foreground)] hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            aria-expanded={mobileOpen}
            aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
            onClick={() => setMobileOpen((prev) => !prev)}
          >
            {mobileOpen ? <X className="h-5 w-5" aria-hidden="true" /> : <Menu className="h-5 w-5" aria-hidden="true" />}
          </button>
        </div>

        {mobileOpen && (
          <div className="border-t border-[var(--border)] bg-[var(--card)] px-4 py-4 md:hidden">
            <nav className="flex flex-col gap-3" aria-label="Mobile marketing navigation">
              {TOP_NAV_LINKS.map((item) => (
                <Link
                  key={item.to}
                  to={item.to}
                  onClick={() => setMobileOpen(false)}
                  className="rounded-md px-2 py-1.5 text-sm font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  {item.label}
                </Link>
              ))}
              <div className="mt-2 flex flex-col gap-2 border-t border-[var(--border)] pt-3">
                <AppAuthLink
                  to="/login"
                  className="rounded-lg border border-[var(--border)] px-4 py-2 text-center text-sm font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  Sign In
                </AppAuthLink>
                <AppAuthLink
                  to="/signup"
                  className="rounded-lg bg-[var(--primary)] px-4 py-2 text-center text-sm font-medium text-[var(--primary-foreground)] hover:opacity-90"
                >
                  Start Free
                </AppAuthLink>
              </div>
            </nav>
          </div>
        )}
      </header>

      {breadcrumbs.length > 0 && (
        <div className="border-b border-[var(--hairline)] bg-[var(--background)]">
          <nav
            aria-label="Breadcrumb"
            className="mx-auto flex max-w-6xl flex-wrap items-center gap-1.5 px-4 py-2.5 text-xs text-[var(--muted-foreground)] sm:px-6"
          >
            {breadcrumbs.map((crumb, index) => {
              const isLast = index === breadcrumbs.length - 1;
              return (
                <span key={crumb.path} className="inline-flex items-center gap-1.5">
                  {index > 0 && <ChevronRight className="h-3.5 w-3.5 text-[var(--muted-foreground)]" aria-hidden="true" />}
                  {isLast ? (
                    <span aria-current="page" className="font-medium text-[var(--foreground)]">
                      {crumb.name}
                    </span>
                  ) : (
                    <Link
                      to={crumb.path}
                      className="transition-colors hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] rounded-sm"
                    >
                      {crumb.name}
                    </Link>
                  )}
                </span>
              );
            })}
          </nav>
        </div>
      )}

      <main className="flex-1">{children}</main>

      <footer className="border-t border-[var(--border)] bg-[var(--card)]">
        <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
          <div className="grid grid-cols-1 gap-8 sm:grid-cols-2 lg:grid-cols-5">
            <div className="lg:col-span-1">
              <Link to="/" className="inline-flex items-center gap-2 text-[var(--foreground)] no-underline">
                <span className="flex h-7 w-7 items-center justify-center rounded-md bg-[var(--primary)] text-[var(--primary-foreground)]">
                  <Database className="h-3.5 w-3.5" aria-hidden="true" />
                </span>
                <span className="text-sm font-semibold">DataSpeakAI</span>
              </Link>
              <p className="mt-3 text-xs leading-relaxed text-[var(--muted-foreground)]">
                Conversational Business Intelligence uniting read-only NL-to-SQL and Hybrid RAG with verifiable citations.
              </p>
            </div>

            <nav aria-label="Product" className="flex flex-col gap-2 text-sm">
              <span
                className="mb-1 text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground)]"
                style={{ fontFamily: "var(--font-mono)" }}
              >
                Product
              </span>
              <Link to="/" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                Platform
              </Link>
              <Link to="/pricing" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                Pricing
              </Link>
              <Link to="/security" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                Security Architecture
              </Link>
              <Link to="/tools" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                Free Tools
              </Link>
              <Link to="/tools/sql-safety-checker" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                SQL Safety Checker
              </Link>
              <Link to="/tools/sql-to-erd" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                SQL-to-ERD Visualizer
              </Link>
              <Link to="/blog" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                Engineering Blog
              </Link>
              <a href="/rss.xml" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                RSS Feed
              </a>
            </nav>

            <nav aria-label="Use Cases" className="flex flex-col gap-2 text-sm">
              <span
                className="mb-1 text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground)]"
                style={{ fontFamily: "var(--font-mono)" }}
              >
                Use Cases
              </span>
              <Link to="/chat-with-postgresql" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                Chat with PostgreSQL &amp; MySQL
              </Link>
              <Link to="/sql-and-pdf-chatbot" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                SQL &amp; PDF Hybrid Chatbot
              </Link>
            </nav>

            <nav aria-label="Compare" className="flex flex-col gap-2 text-sm">
              <span
                className="mb-1 text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground)]"
                style={{ fontFamily: "var(--font-mono)" }}
              >
                Compare
              </span>
              <Link to="/alternatives" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                All Comparisons
              </Link>
              <Link to="/alternatives/julius-ai" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                vs. Julius AI
              </Link>
              <Link to="/alternatives/chatbase" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                vs. Chatbase
              </Link>
              <Link to="/alternatives/draxlr-blazesql" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                vs. BlazeSQL &amp; Draxlr
              </Link>
            </nav>

            <nav aria-label="Account" className="flex flex-col gap-2 text-sm">
              <span
                className="mb-1 text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground)]"
                style={{ fontFamily: "var(--font-mono)" }}
              >
                Account
              </span>
              <AppAuthLink to="/login" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                Sign In
              </AppAuthLink>
              <AppAuthLink to="/signup" className="text-[var(--foreground)] hover:text-[var(--primary)]">
                Start Free
              </AppAuthLink>
              <a
                href="https://github.com/Phalwari/dataspeakAI"
                target="_blank"
                rel="noopener noreferrer"
                className="text-[var(--foreground)] hover:text-[var(--primary)]"
              >
                GitHub
              </a>
            </nav>
          </div>

          <div
            className="mt-10 flex flex-col gap-2 border-t border-[var(--border)] pt-6 text-xs text-[var(--muted-foreground)] sm:flex-row sm:items-center sm:justify-between"
            style={{ fontFamily: "var(--font-mono)" }}
          >
            <span>© {new Date().getFullYear()} DATASPEAKAI</span>
            <span>CANONICAL: HTTPS://WWW.DATASPEAK.LIVE</span>
          </div>
        </div>
      </footer>
    </div>
  );
}
