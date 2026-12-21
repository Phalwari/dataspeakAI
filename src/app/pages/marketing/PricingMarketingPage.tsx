import { Link } from "react-router";
import { Check, ShieldCheck, X } from "lucide-react";
import { MarketingLayout } from "../../components/marketing/MarketingLayout";
import { getAppHref } from "../../config/domains";
import { SeoHead } from "../../seo/SeoHead";
import type { GeoQaBlock } from "../../content/comparisons/types";

interface PricingTier {
  name: string;
  key: "free" | "pro" | "enterprise";
  price: string;
  cadence: string;
  description: string;
  featured?: boolean;
  ctaLabel: string;
  highlights: readonly string[];
}

export const PRICING_TIERS: readonly PricingTier[] = [
  {
    name: "Starter",
    key: "free",
    price: "$0",
    cadence: "/ month",
    description: "Explore conversational SQL, Hybrid RAG document Q&A, and an embeddable website widget with zero upfront cost.",
    ctaLabel: "Start Free",
    highlights: [
      "500,000 monthly tokens",
      "500 monthly billable units",
      "Up to 2 connected databases",
      "Read-only sqlglot AST safety validation",
      "Hybrid RAG (FAISS + BM25 + reranking)",
      "Embeddable widget with DataSpeakAI attribution",
      "Custom monthly spend budgets",
    ],
  },
  {
    name: "Pro",
    key: "pro",
    price: "$49",
    cadence: "/ month",
    description: "Built for growing analytics and product teams connecting production databases with SSO and scheduled reporting.",
    featured: true,
    ctaLabel: "Start with Pro",
    highlights: [
      "2,500,000 monthly tokens",
      "5,000 monthly billable units",
      "Up to 15 connected databases",
      "OIDC Single Sign-On (SSO)",
      "Scheduled reports & KPI alerts",
      "Widget branding removal (can_remove_branding)",
      "Custom monthly spend budgets",
    ],
  },
  {
    name: "Enterprise",
    key: "enterprise",
    price: "$199",
    cadence: "/ month",
    description: "Full multi-tenant governance, automated SCIM 2.0 provisioning, and expanded capacity across up to 100 databases.",
    ctaLabel: "Launch Enterprise",
    highlights: [
      "10,000,000 monthly tokens",
      "50,000 monthly billable units",
      "Up to 100 connected databases",
      "OIDC SSO & SCIM 2.0 provisioning",
      "Scheduled reports & KPI alerts",
      "Widget branding removal & audit logs",
      "Personal data (PII) masking & custom budgets",
    ],
  },
];

const FEATURE_MATRIX = [
  { label: "Monthly Price (USD)", free: "$0", pro: "$49", enterprise: "$199" },
  { label: "Monthly Tokens", free: "500,000", pro: "2,500,000", enterprise: "10,000,000" },
  { label: "Monthly Billable Units", free: "500", pro: "5,000", enterprise: "50,000" },
  { label: "Connected Databases", free: "2", pro: "15", enterprise: "100" },
  { label: "OIDC SSO", free: false, pro: true, enterprise: true },
  { label: "SCIM 2.0 Provisioning", free: false, pro: false, enterprise: true },
  { label: "Scheduled Reports", free: false, pro: true, enterprise: true },
  { label: "Custom Spend Budgets", free: true, pro: true, enterprise: true },
  { label: "Remove Widget Branding", free: false, pro: true, enterprise: true },
] as const;

export const PRICING_GEO_QA: readonly GeoQaBlock[] = [
  {
    question: "How does DataSpeakAI meter tokens and billable units across plans?",
    answer:
      "DataSpeakAI tracks workspace usage through a reconciled usage ledger with atomic quota reservations rather than opaque seat multipliers. Every plan defines two predictable monthly ceilings drawn directly from the platform catalog: monthly tokens and monthly billable units. The Starter plan provides 500,000 monthly tokens, 500 billable units, and up to 2 database connections at zero cost so teams can validate real schemas before upgrading. Moving to Pro unlocks 2,500,000 tokens, 5,000 billable units, and 15 database connections for $49 per month, while Enterprise expands to 10,000,000 tokens, 50,000 billable units, and 100 databases for $199 per month. Because reservations settle against actual provider usage, analysts and administrators always see transparent consumption across SQL synthesis, Hybrid RAG retrieval, and widget conversations inside the Usage dashboard. Flat tier boundaries keep team collaboration predictable without forcing a ten-times jump just to invite colleagues.",
  },
  {
    question: "Can teams bring their own LLM API keys (BYOK) on DataSpeakAI?",
    answer:
      "Yes. DataSpeakAI supports Bring Your Own Key (BYOK) credentials at both the organization and personal workspace levels through the AI Credentials console. Administrators can store encrypted provider keys for supported LLM backends and switch cleanly between system-managed routing and organization-owned keys without altering database connections, glossary terms, or widget embed scripts. Keys are encrypted symmetrically at rest using Fernet before persistence and never exposed in client-side responses, logs, or browser storage. Using BYOK is especially useful for teams operating under existing cloud commitments or strict vendor-data agreements that require inference traffic to flow directly through their own provider billing account. Even when a workspace routes prompts through its own LLM key, DataSpeakAI continues enforcing the exact same read-only sqlglot AST validation, multi-tenant isolation boundaries, fail-closed citation grounding checks, and execution audit logging across internal chat, insights dashboards, and standalone website widgets.",
  },
  {
    question: "What happens when a workspace approaches its monthly spend budget?",
    answer:
      "Every DataSpeakAI tier includes custom monthly spend budgets so teams never wake up to surprise AI bills. Workspace administrators configure budget thresholds inside the Billing console alongside their active subscription plan. As measured spend accumulates in the usage ledger, the platform reconciles reservations against those configured limits in real time. When a tenant with a hard monthly budget and reject enforcement exceeds its ceiling, DataSpeakAI fails closed with a structured budget-exceeded error instead of silently running uncapped inference jobs. Teams can upgrade from Starter to Pro or Enterprise at any time, adjust their budget cap, or cancel with default end-of-period access so active analysts never lose mid-month reporting unexpectedly. This combination of predictable flat monthly plans, transparent token ledgers, and hard budget guardrails gives finance and engineering owners direct cost control over conversational analytics and customer-facing widget traffic.",
  },
];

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

export function PricingMarketingPage() {
  return (
    <MarketingLayout
      breadcrumbs={[
        { name: "Home", path: "/" },
        { name: "Pricing", path: "/pricing" },
      ]}
    >
      <SeoHead path="/pricing" />

      <section className="mx-auto max-w-6xl px-4 pb-12 pt-14 sm:px-6">
        <div className="max-w-3xl">
          <p
            className="text-xs font-semibold uppercase tracking-widest text-[var(--primary)]"
            style={{ fontFamily: "var(--font-mono)" }}
          >
            // TRANSPARENT PLAN CATALOG
          </p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-[var(--foreground)] sm:text-5xl">
            Transparent Pricing for Conversational BI &amp; Hybrid RAG
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[var(--muted-foreground)]">
            Start free with real PostgreSQL, MySQL, and PDF connections. Upgrade when your team needs more databases,
            OIDC SSO, SCIM 2.0 provisioning, or white-label website widgets — with flat monthly pricing synced directly
            to our platform billing catalog.
          </p>
        </div>

        <div className="mt-10 grid grid-cols-1 gap-6 lg:grid-cols-3">
          {PRICING_TIERS.map((tier) => (
            <article
              key={tier.key}
              className={`flex flex-col rounded-2xl border p-6 ${
                tier.featured
                  ? "border-[var(--primary)] bg-[var(--card)] shadow-md ring-1 ring-[var(--primary)]/20"
                  : "border-[var(--border)] bg-[var(--card)] shadow-sm"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-xl font-semibold text-[var(--foreground)]">{tier.name}</h2>
                {tier.featured && (
                  <span
                    className="rounded-full bg-[var(--accent)] px-2.5 py-0.5 text-xs font-semibold text-[var(--accent-foreground)]"
                    style={{ fontFamily: "var(--font-mono)" }}
                  >
                    MOST POPULAR
                  </span>
                )}
              </div>
              <div className="mt-4 flex items-baseline gap-1.5">
                <span className="text-4xl font-semibold tracking-tight text-[var(--foreground)] tabular-nums">
                  {tier.price}
                </span>
                <span className="text-sm text-[var(--muted-foreground)]">{tier.cadence}</span>
              </div>
              <p className="mt-3 text-sm leading-relaxed text-[var(--muted-foreground)]">{tier.description}</p>

              <ul className="mt-6 flex-1 space-y-2.5 text-sm text-[var(--foreground)]">
                {tier.highlights.map((item) => (
                  <li key={item} className="flex items-start gap-2.5">
                    <Check className="mt-0.5 h-4 w-4 shrink-0 text-[var(--primary)]" aria-hidden="true" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>

              <SignupLink
                className={`mt-8 block w-full rounded-lg px-4 py-2.5 text-center text-sm font-semibold transition-opacity hover:opacity-90 ${
                  tier.featured
                    ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                    : "border border-[var(--border)] bg-[var(--secondary)] text-[var(--secondary-foreground)]"
                }`}
              >
                {tier.ctaLabel}
              </SignupLink>
            </article>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
        <h2 className="text-2xl font-semibold tracking-tight text-[var(--foreground)]">
          Side-by-side plan limits and entitlements
        </h2>
        <p className="mt-2 text-sm text-[var(--muted-foreground)]">
          All tiers include read-only <code className="rounded bg-[var(--muted)] px-1.5 py-0.5 text-xs">sqlglot</code>{" "}
          AST validation, multi-tenant isolation, and fail-closed citation grounding. See our{" "}
          <Link to="/security" className="font-medium text-[var(--primary)] underline-offset-4 hover:underline">
            security architecture
          </Link>{" "}
          or compare DataSpeakAI on our{" "}
          <Link to="/alternatives" className="font-medium text-[var(--primary)] underline-offset-4 hover:underline">
            alternatives hub
          </Link>
          .
        </p>

        <div className="mt-6 overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--card)]">
          <table className="w-full min-w-[600px] border-collapse text-left text-sm">
            <thead className="border-b border-[var(--border)] bg-[var(--muted)]">
              <tr>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Capability
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Starter
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Pro
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-[var(--foreground)]">
                  Enterprise
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--hairline)]">
              {FEATURE_MATRIX.map((row) => (
                <tr key={row.label}>
                  <th scope="row" className="px-4 py-3 font-medium text-[var(--foreground)]">
                    {row.label}
                  </th>
                  {(["free", "pro", "enterprise"] as const).map((tierKey) => {
                    const value = row[tierKey];
                    return (
                      <td key={tierKey} className="px-4 py-3 text-[var(--muted-foreground)] tabular-nums">
                        {typeof value === "boolean" ? (
                          value ? (
                            <span className="inline-flex items-center gap-1 text-[var(--success)]">
                              <Check className="h-4 w-4" aria-hidden="true" />
                              <span className="sr-only">Included</span>
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-[var(--muted-foreground)]">
                              <X className="h-4 w-4" aria-hidden="true" />
                              <span className="sr-only">Not included</span>
                            </span>
                          )
                        ) : (
                          <span className="font-medium text-[var(--foreground)]">{value}</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="mx-auto max-w-4xl px-4 py-12 sm:px-6">
        <div className="mb-6 flex items-center gap-2 text-[var(--primary)]">
          <ShieldCheck className="h-5 w-5" aria-hidden="true" />
          <span className="text-xs font-semibold uppercase tracking-widest" style={{ fontFamily: "var(--font-mono)" }}>
            BILLING &amp; USAGE ANSWERS
          </span>
        </div>
        <div className="space-y-8">
          {PRICING_GEO_QA.map((item) => (
            <article key={item.question} className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-6">
              <h2 className="text-xl font-semibold tracking-tight text-[var(--foreground)]">{item.question}</h2>
              <p className="mt-3 text-base leading-relaxed text-[var(--muted-foreground)]">{item.answer}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 pb-16 pt-6 sm:px-6">
        <div className="flex flex-col items-start justify-between gap-6 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-8 sm:flex-row sm:items-center">
          <div>
            <h2 className="text-2xl font-semibold text-[var(--foreground)]">
              Explore your own databases and PDFs on the Starter plan
            </h2>
            <p className="mt-2 text-sm text-[var(--muted-foreground)]">
              Compare use cases:{" "}
              <Link to="/chat-with-postgresql" className="font-medium text-[var(--primary)] hover:underline">
                Chat with PostgreSQL &amp; MySQL
              </Link>{" "}
              and{" "}
              <Link to="/sql-and-pdf-chatbot" className="font-medium text-[var(--primary)] hover:underline">
                SQL &amp; PDF Hybrid Chatbot
              </Link>
              .
            </p>
          </div>
          <SignupLink className="shrink-0 rounded-lg bg-[var(--primary)] px-6 py-3 text-sm font-semibold text-[var(--primary-foreground)] hover:opacity-90">
            Create Free Workspace
          </SignupLink>
        </div>
      </section>
    </MarketingLayout>
  );
}
