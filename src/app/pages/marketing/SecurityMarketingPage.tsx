import { Link } from "react-router";
import { Database, FileCheck2, KeyRound, Lock, ShieldAlert, ShieldCheck } from "lucide-react";
import { MarketingLayout } from "../../components/marketing/MarketingLayout";
import { getAppHref } from "../../config/domains";
import { SeoHead } from "../../seo/SeoHead";
import type { GeoQaBlock } from "../../content/comparisons/types";

const SECURITY_PILLARS = [
  {
    icon: ShieldAlert,
    title: "sqlglot AST Read-Only Write Blocking",
    body: "Every LLM-generated query is parsed into an abstract syntax tree via sqlglot before execution. DDL, DML, multi-statement payloads, and disallowed functions fail closed before touching your database driver.",
    detail: "CTE hoisting above LIMIT wrappers • Dialect timeouts • Preview row caps",
  },
  {
    icon: Database,
    title: "Strict Multi-Tenant Isolation",
    body: "Every database connection, document chunk, FAISS vector index, BM25 lexical index, and chat session is scoped by tenant_id. Cross-tenant retrieval is prevented at both the API dependency layer and vector storage boundary.",
    detail: "Scoped ORM queries • Separate tenant indexes • Widget claim isolation",
  },
  {
    icon: KeyRound,
    title: "Fernet Credential Encryption at Rest",
    body: "External PostgreSQL, MySQL, and MariaDB connection passwords and Bring Your Own Key (BYOK) LLM secrets are encrypted symmetrically with Fernet before persistence and never returned in plaintext API responses.",
    detail: "DatabaseConnection encryption • TenantLLMProvider BYOK • No hardcoded secrets",
  },
  {
    icon: Lock,
    title: "Origin-Checked HMAC Widget Sessions",
    body: "Embedded website chatbots use publishable keys (pk_live_...) and never expose private secrets. Visitors obtain a 60-minute HMAC session token only after Origin or Referer matches the key's allowed_origins list.",
    detail: "POST /api/widget/session • 60-min HMAC tokens • Preview sandbox origin isolation",
  },
  {
    icon: FileCheck2,
    title: "Fail-Closed Citation Grounding",
    body: "When retrieved document passages or SQL rows cannot substantiate a claim, DataSpeakAI abstains rather than fabricating metrics. Every grounded answer surfaces inspectable SQL, rows, and document citations.",
    detail: "Source passage verification • SQL evidence explorer • Unverified claim abstention",
  },
  {
    icon: ShieldCheck,
    title: "Enterprise Identity & Governance",
    body: "Pro and Enterprise workspaces support OIDC Single Sign-On, while Enterprise adds automated SCIM 2.0 provisioning, role-based access control (RBAC), personal data (PII) masking, and execution audit logs.",
    detail: "OIDC SSO • SCIM 2.0 • RBAC & audit trail • PII field masking",
  },
] as const;

export const SECURITY_GEO_QA: readonly GeoQaBlock[] = [
  {
    question: "How does DataSpeakAI stop AI-generated SQL from modifying or deleting production data?",
    answer:
      "DataSpeakAI enforces fail-closed read-only SQL execution using sqlglot abstract syntax tree (AST) validation before any generated query reaches a customer database. Rather than relying on brittle keyword regexes or trusting LLM system prompts, the SQL engine parses the query into structured syntax nodes for the exact target dialect across PostgreSQL, MySQL, MariaDB, and SQLite. Only safe read-only statements are permitted; destructive statements such as DROP, DELETE, UPDATE, INSERT, ALTER, TRUNCATE, GRANT, REVOKE, and stacked multi-statement payloads are blocked outright before opening a cursor. Top-level WITH and WITH RECURSIVE common table expressions are hoisted cleanly above the outer LIMIT wrapper so valid analytics queries stay bounded without dialect syntax failures. Combined with dialect-level query timeouts, watchdog cancellation, and configurable preview row caps, teams can connect analytical replicas or production schemas knowing the execution boundary strictly prevents unintended writes or runaway full-table scans.",
  },
  {
    question: "How does the embeddable chatbot widget prevent unauthorized sites and tenant spoofing?",
    answer:
      "Standalone DataSpeakAI widgets never ship private API keys or raw tenant identifiers inside browser JavaScript. Host websites embed a lightweight script under 30 KB gzipped using a publishable key prefixed with pk_live_, which can only request a visitor session through the public session handshake endpoint. On each handshake, the backend strictly checks the HTTP Origin header, falling back to Referer, against that key's configured allowed_origins list before signing a 60-minute HMAC session token. During every subsequent widget chat request, the server extracts tenant_id strictly from the cryptographically verified HMAC token claims and ignores any client-supplied tenant field or prompt injection attempting to switch workspaces. Dashboard live previews run inside a sandboxed srcdoc iframe without allow-same-origin using separate 30-minute preview tokens bound strictly to origin null, ensuring production domain allowlists never require wildcard entries or relaxed cross-origin rules.",
  },
  {
    question: "How does DataSpeakAI protect sensitive business documents and prevent hallucinated answers?",
    answer:
      "Document security and answer reliability operate together inside DataSpeakAI's multi-tenant Hybrid RAG pipeline. Uploaded PDFs, CSVs, Excel workbooks, and operational notes are indexed per tenant using separate FAISS vector and BM25 lexical structures paired with Cross-Encoder reranking, ensuring semantic and keyword searches never cross workspace boundaries. Before delivering a factual answer, fail-closed citation grounding verifies that generated claims align directly with the retrieved passages or actual SQL result rows. When supporting evidence is missing, contradictory, or fails verification, the response abstains clearly instead of inventing numbers, policy limits, or fabricated references. Analysts can inspect the exact generated SQL, returned table rows, and cited document chunks inside the Evidence Explorer. Paired with Fernet encryption for stored database credentials, OIDC SSO, SCIM 2.0 provisioning, role-based access control, and PII masking, DataSpeakAI provides auditable guardrails for regulated operational teams.",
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

export function SecurityMarketingPage() {
  return (
    <MarketingLayout
      breadcrumbs={[
        { name: "Home", path: "/" },
        { name: "Security", path: "/security" },
      ]}
    >
      <SeoHead path="/security" />

      <section className="mx-auto max-w-6xl px-4 pb-12 pt-14 sm:px-6">
        <div className="max-w-3xl">
          <p
            className="text-xs font-semibold uppercase tracking-widest text-[var(--primary)]"
            style={{ fontFamily: "var(--font-mono)" }}
          >
            // READ-ONLY AI SQL SECURITY ARCHITECTURE
          </p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-[var(--foreground)] sm:text-5xl">
            Read-Only AI SQL Security &amp; Multi-Tenant Architecture
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[var(--muted-foreground)]">
            Every layer of DataSpeakAI is engineered to fail closed: deterministic{" "}
            <code className="rounded bg-[var(--muted)] px-1.5 py-0.5 text-sm">sqlglot</code> AST validation, strict
            tenant scoping, Fernet-encrypted credentials, origin-checked HMAC widget sessions, and verifiable citation
            grounding.
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <SignupLink className="rounded-lg bg-[var(--primary)] px-5 py-2.5 text-sm font-semibold text-[var(--primary-foreground)] hover:opacity-90">
              Start Free Workspace
            </SignupLink>
            <Link
              to="/pricing"
              className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-5 py-2.5 text-sm font-semibold text-[var(--foreground)] hover:bg-[var(--muted)]"
            >
              View Plan Governance
            </Link>
          </div>
        </div>

        <div className="mt-12 grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
          {SECURITY_PILLARS.map((pillar) => {
            const Icon = pillar.icon;
            return (
              <article
                key={pillar.title}
                className="flex flex-col rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 shadow-sm"
              >
                <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-[var(--accent)] text-[var(--accent-foreground)]">
                  <Icon className="h-5 w-5" aria-hidden="true" />
                </span>
                <h2 className="mt-4 text-lg font-semibold text-[var(--foreground)]">{pillar.title}</h2>
                <p className="mt-2 flex-1 text-sm leading-relaxed text-[var(--muted-foreground)]">{pillar.body}</p>
                <p
                  className="mt-4 border-t border-[var(--hairline)] pt-3 text-xs text-[var(--muted-foreground)]"
                  style={{ fontFamily: "var(--font-mono)" }}
                >
                  {pillar.detail}
                </p>
              </article>
            );
          })}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 sm:p-8">
          <h2 className="text-xl font-semibold text-[var(--foreground)]">
            Request-to-answer defense-in-depth pipeline
          </h2>
          <p className="mt-2 text-sm text-[var(--muted-foreground)]">
            How every natural-language question flows through deterministic safety checks before returning insights:
          </p>
          <pre
            className="mt-5 overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--background)] p-4 text-xs leading-relaxed text-[var(--foreground)]"
            style={{ fontFamily: "var(--font-mono)" }}
          >
{`1. Authenticate Request  → JWT (dashboard) or Origin-Checked HMAC Session (widget)
2. Resolve Tenant Scope  → tenant_id extracted strictly from verified claims
3. Route Query Mode      → SQL | Hybrid RAG | Combined (sqlglot + FAISS/BM25)
4. Validate SQL via AST  → sqlglot parse → read-only check → CTE hoist → LIMIT cap
5. Execute Safely        → Parameterized driver + dialect timeout + watchdog guard
6. Ground Final Answer   → Verify claims against returned rows & source chunks
7. Audit & Mask PII      → Log execution metadata, mask sensitive fields by policy`}
          </pre>
        </div>
      </section>

      <section className="mx-auto max-w-4xl px-4 py-12 sm:px-6">
        <div className="space-y-8">
          {SECURITY_GEO_QA.map((item) => (
            <article key={item.question} className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-6">
              <h2 className="text-xl font-semibold tracking-tight text-[var(--foreground)]">{item.question}</h2>
              <p className="mt-3 text-base leading-relaxed text-[var(--muted-foreground)]">{item.answer}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 pb-16 pt-4 sm:px-6">
        <div className="flex flex-col items-start justify-between gap-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-8 sm:flex-row sm:items-center">
          <div>
            <h2 className="text-2xl font-semibold text-[var(--foreground)]">
              Put read-only AI analytics in front of your real schema
            </h2>
            <p className="mt-2 text-sm text-[var(--muted-foreground)]">
              Read more:{" "}
              <Link to="/chat-with-postgresql" className="font-medium text-[var(--primary)] hover:underline">
                Chat with PostgreSQL &amp; MySQL
              </Link>{" "}
              ·{" "}
              <Link to="/sql-and-pdf-chatbot" className="font-medium text-[var(--primary)] hover:underline">
                SQL &amp; PDF Hybrid Chatbot
              </Link>{" "}
              ·{" "}
              <Link to="/alternatives" className="font-medium text-[var(--primary)] hover:underline">
                Compare Alternatives
              </Link>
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
