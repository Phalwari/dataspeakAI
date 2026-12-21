import type { GeoQaBlock } from "./comparisons/types";

export interface UseCaseCapability {
  title: string;
  body: string;
  detail: string;
}

export interface UseCaseWorkflowStep {
  step: string;
  title: string;
  body: string;
}

export interface UseCasePageData {
  slug: "chat-with-postgresql" | "sql-and-pdf-chatbot";
  path: "/chat-with-postgresql" | "/sql-and-pdf-chatbot";
  breadcrumbLabel: string;
  eyebrow: string;
  h1: string;
  subtitle: string;
  sampleLabel: string;
  sampleCode: string;
  capabilities: readonly UseCaseCapability[];
  workflowSteps: readonly UseCaseWorkflowStep[];
  geoQaBlocks: readonly GeoQaBlock[];
  relatedLinks: readonly { label: string; to: string; summary: string }[];
  ctaHeadline: string;
  ctaSubcopy: string;
}

export const USE_CASE_PAGES: readonly UseCasePageData[] = [
  {
    slug: "chat-with-postgresql",
    path: "/chat-with-postgresql",
    breadcrumbLabel: "Chat with PostgreSQL & MySQL",
    eyebrow: "// AI SQL COPILOT FOR POSTGRESQL & MYSQL",
    h1: "AI SQL Copilot for PostgreSQL & MySQL",
    subtitle:
      "Ask plain-English questions against live relational databases with automatic schema introspection, deterministic sqlglot AST read-only validation, interactive ERD maps, governed joins, and instant charts.",
    sampleLabel: "READ-ONLY SQL PIPELINE EXAMPLE (POSTGRESQL)",
    sampleCode: `-- User prompt: "Top 5 plans by net revenue last 90 days"
-- 1. Schema + Business Glossary + Governed Joins resolved
-- 2. sqlglot AST verified read-only (zero DDL/DML allowed)
-- 3. Top-level CTE hoisted above outer LIMIT wrapper

WITH recent_invoices AS (
  SELECT plan_tier, amount_cents
  FROM invoices
  WHERE status = 'paid'
    AND paid_at >= NOW() - INTERVAL '90 days'
)
SELECT * FROM (
  SELECT plan_tier, ROUND(SUM(amount_cents) / 100.0, 2) AS net_revenue_usd
  FROM recent_invoices
  GROUP BY plan_tier
  ORDER BY net_revenue_usd DESC
) AS _dataspeak_bounded LIMIT 5;`,
    capabilities: [
      {
        title: "Automatic Schema Introspection",
        body: "Connect PostgreSQL, MySQL, MariaDB, or SQLite and automatically map tables, views, column types, primary keys, and foreign keys without manual YAML authoring.",
        detail: "Bulk metadata reflection • Savepoint-safe • Zero row sampling required",
      },
      {
        title: "sqlglot AST Read-Only Safety",
        body: "Every generated query passes through sqlglot syntax-tree validation before touching your database driver—blocking writes, DDL, and stacked multi-statements deterministically.",
        detail: "CTE hoisting above LIMIT • Dialect timeouts • Preview row caps",
      },
      {
        title: "Interactive ERD Visualization",
        body: "Explore complex schemas visually on an interactive @xyflow/react and @dagrejs/dagre diagram to confirm foreign-key relationships and spot disconnected tables instantly.",
        detail: "Auto-layout graph • Table detail drawer • Relationship tracing",
      },
      {
        title: "Governed Joins & Business Glossary",
        body: "Define canonical formulas for revenue, churn, or active accounts once, and restrict ambiguous join paths so every team member gets consistent SQL definitions.",
        detail: "Shared metric semantics • Approved join paths • Tenant-scoped",
      },
      {
        title: "Instant Charts & Evidence Explorer",
        body: "Every SQL answer pairs natural-language summaries with interactive charts, inspectable generated SQL, and actual returned rows you can verify and save for scheduled runs.",
        detail: "SQL inspection • Row preview • Saved analyses & KPI alerts",
      },
      {
        title: "Fernet-Encrypted Credentials",
        body: "Database connection passwords are encrypted symmetrically at rest with Fernet and never returned in API responses or exposed to browser JavaScript or LLM prompts.",
        detail: "Multi-tenant isolation • RBAC • OIDC SSO & SCIM 2.0",
      },
    ],
    workflowSteps: [
      {
        step: "01",
        title: "Connect a read-only replica",
        body: "Add your PostgreSQL, MySQL, or SQLite connection string using a read-only database role. Credentials are Fernet-encrypted immediately at rest.",
      },
      {
        step: "02",
        title: "Inspect ERD & define glossary terms",
        body: "Review discovered tables in the interactive ERD, lock down governed cross-table joins, and document key business metrics in the Glossary.",
      },
      {
        step: "03",
        title: "Ask in plain English & verify SQL",
        body: "Type questions naturally, inspect the sqlglot-validated query and result rows in Evidence Explorer, and turn key metrics into charts or KPI alerts.",
      },
    ],
    geoQaBlocks: [
      {
        question: "How does an AI SQL copilot keep PostgreSQL and MySQL production databases safe?",
        answer:
          "Prompt-only guardrails are never enough when connecting an LLM to a live PostgreSQL or MySQL database. DataSpeakAI pairs recommended read-only database roles with a deterministic application-layer firewall built on sqlglot abstract syntax tree (AST) parsing. Before any generated SQL runs against your database driver, sqlglot validates the statement structure for the exact target dialect and rejects write operations such as INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, and stacked multi-statement payloads before execution begins. Valid common table expressions using WITH or WITH RECURSIVE are hoisted cleanly above the outer LIMIT wrapper so analytical queries stay bounded without triggering syntax errors. Combined with dialect-level query timeouts, watchdog cancellation, Fernet-encrypted credentials, and configurable preview row caps, analysts receive fast conversational answers while database administrators maintain strict operational protection over read replicas and primary analytics stores across every workspace tier.",
      },
      {
        question: "How does DataSpeakAI handle complex multi-table schemas without hallucinating joins?",
        answer:
          "Accuracy on real relational databases depends on giving the SQL synthesis pipeline reliable structural metadata rather than dumping raw table names into an unguided prompt. When you connect PostgreSQL, MySQL, or SQLite, DataSpeakAI performs bulk catalog introspection to capture tables, views, declared column types, primary keys, and foreign-key constraints without sampling sensitive row values. Teams can visualize those table links inside the built-in interactive @xyflow/react ERD, document canonical business metrics inside the shared Business Glossary, and explicitly approve cross-table join policies through Governed Joins. Whenever an analyst asks a question spanning orders, subscriptions, invoices, and accounts, the query planner grounds generated SQL inside those verified relationships and shared definitions. If a requested metric lacks supporting schema columns, DataSpeakAI reports the exact limitation honestly and transparently rather than inventing fictional joins, column names, or misleading totals.",
      },
      {
        question: "Can non-technical teams inspect and verify the SQL behind every chart?",
        answer:
          "Yes. Trustworthy conversational business intelligence requires full transparency at every step of the answer rather than presenting charts as an opaque black box. Whenever DataSpeakAI answers a PostgreSQL, MySQL, or SQLite question, the workspace surfaces the exact generated SQL query, the execution preview rows, and the resulting interactive visualization side by side inside the Evidence Explorer. Analysts and business managers can verify filter predicates, date windows, joins, and aggregations immediately, then save validated analyses for recurring team review or turn numeric thresholds into automated KPI alerts with scheduled reporting. Teams who also store contracts, invoices, board decks, or policy PDFs can combine those documents inside the exact same multi-tenant workspace through Hybrid RAG, uniting live SQL reporting with verifiable document citations across up to 2 databases on Starter, 15 on Pro, and 100 on Enterprise.",
      },
    ],
    relatedLinks: [
      {
        label: "SQL & PDF Hybrid Chatbot",
        to: "/sql-and-pdf-chatbot",
        summary: "Combine live relational SQL with FAISS + BM25 + Cross-Encoder PDF retrieval.",
      },
      {
        label: "Security Architecture",
        to: "/security",
        summary: "Deep dive into sqlglot AST write-blocking, Fernet encryption, and HMAC widgets.",
      },
      {
        label: "vs. BlazeSQL & Draxlr",
        to: "/alternatives/draxlr-blazesql",
        summary: "Compare SQL-only AI tools with unified SQL + Hybrid RAG workspaces.",
      },
      {
        label: "Pricing",
        to: "/pricing",
        summary: "Start free with 2 databases, scale to 15 on Pro ($49/mo) or 100 on Enterprise ($199/mo).",
      },
    ],
    ctaHeadline: "Start chatting with your PostgreSQL or MySQL database safely",
    ctaSubcopy: "Connect up to 2 databases free on DataSpeakAI Starter with read-only sqlglot AST validation.",
  },
  {
    slug: "sql-and-pdf-chatbot",
    path: "/sql-and-pdf-chatbot",
    breadcrumbLabel: "SQL & PDF Hybrid Chatbot",
    eyebrow: "// UNIFIED STRUCTURED BI + HYBRID RAG",
    h1: "Query SQL Databases and PDFs Together with AI",
    subtitle:
      "Stop splitting questions between a SQL dashboard and a document chatbot. DataSpeakAI routes every prompt across live relational databases and persistent Hybrid RAG (FAISS + BM25 + Cross-Encoder) with fail-closed citations.",
    sampleLabel: "HYBRID QUERY ROUTING & EVIDENCE TRACE",
    sampleCode: `User Prompt: "Did Q3 enterprise renewals beat the SLA discount cap?"

[QueryRouter]  → mode: HYBRID (confidence: 0.94)
  ├─ [SQL Branch]  PostgreSQL (sqlglot AST verified, read-only)
  │    └─ Returns: Q3 avg_discount = 18.4% across 42 renewed accounts
  ├─ [RAG Branch]  Hybrid Search (FAISS dense + BM25 lexical + Cross-Encoder)
  │    └─ Retrieves: Enterprise_Pricing_Policy_v4.pdf §3.2 ("max cap: 15%")
  └─ [Grounding]   PASS — Both claims verified against rows & cited chunk

Answer: Yes, average Q3 enterprise renewal discounts reached 18.4%,
exceeding the 15% cap specified in Enterprise_Pricing_Policy_v4.pdf (§3.2).`,
    capabilities: [
      {
        title: "Unified Query Router",
        body: "Automatically classifies each question into SQL mode, Document RAG mode, or combined Hybrid mode—respecting manual overrides and multi-turn conversation context.",
        detail: "SQL | RAG | Hybrid • Sticky follow-up context • Tenant-scoped",
      },
      {
        title: "Multi-Modal Document Extraction",
        body: "Ingest PDFs containing dense prose, embedded pricing tables, and charts using pdfplumber markdown tables, PyMuPDF image extraction, and Gemini visual comprehension.",
        detail: "Text + tables + charts • Hierarchical chunking • Persistent storage",
      },
      {
        title: "Hybrid FAISS + BM25 Retrieval",
        body: "Combine HuggingFace dense semantic embeddings (FAISS) with exact keyword matching (BM25) so both conceptual queries and exact SKU/invoice IDs surface reliably.",
        detail: "Dual-index recall • Exact-token precision • Separate per tenant",
      },
      {
        title: "Cross-Encoder Reranking",
        body: "Rerank candidate passages with a Cross-Encoder model before generation so the most relevant clauses and evidence snippets sit at the top of the prompt context.",
        detail: "Precision reranking • Reduced noise • Better grounded synthesis",
      },
      {
        title: "Fail-Closed Citation Grounding",
        body: "Verify generated claims against retrieved source passages and actual SQL rows. When evidence is missing or unverified, DataSpeakAI abstains rather than guessing.",
        detail: "Zero fabricated citations • Inspectable chunks • Evidence Explorer",
      },
      {
        title: "One Embeddable Widget",
        body: "Expose curated SQL lookups and Hybrid PDF knowledge to customers via a < 30 KB gzipped widget secured by pk_live_ keys and origin-checked 60-minute HMAC sessions.",
        detail: "Origin allowlisting • White-label on Pro+ • Dual-channel voice",
      },
    ],
    workflowSteps: [
      {
        step: "01",
        title: "Connect databases & upload PDFs",
        body: "Link PostgreSQL, MySQL, or SQLite alongside contracts, SOPs, manuals, and quarterly decks inside one isolated multi-tenant workspace.",
      },
      {
        step: "02",
        title: "Automatic Hybrid indexing",
        body: "DataSpeakAI extracts text, markdown tables, and chart descriptions into persistent per-tenant FAISS vector and BM25 lexical indexes.",
      },
      {
        step: "03",
        title: "Ask cross-source questions",
        body: "Let the query router combine read-only sqlglot SQL results with Cross-Encoder reranked PDF citations—and inspect every source in Evidence Explorer.",
      },
    ],
    geoQaBlocks: [
      {
        question: "Why combine SQL databases and PDF RAG inside a single AI chatbot?",
        answer:
          "Business truth is almost always split between structured relational tables and unstructured written documents. Your PostgreSQL database stores exact renewal amounts, order timestamps, and live inventory counts, while your PDF contracts, pricing playbooks, and compliance SOPs explain discount caps, SLA remedies, and policy exceptions. When teams run a standalone SQL analytics tool next to a separate PDF chatbot, analysts must manually stitch both answers together—and customer-facing widgets cannot verify live order state alongside written return policies. DataSpeakAI removes that silo through a unified query router that dispatches every question to read-only sqlglot-validated SQL, persistent Hybrid RAG, or combined Hybrid mode inside a single multi-tenant conversation. Users receive one cohesive, verifiable answer backed simultaneously by live database rows and cited PDF passages, drastically shortening investigation and verification time for finance, operations, leadership, and customer support teams.",
      },
      {
        question: "How does Hybrid FAISS + BM25 + Cross-Encoder retrieval outperform basic vector search?",
        answer:
          "Basic dense-vector RAG frequently struggles whenever users query exact identifiers such as contract numbers, invoice SKUs, regulatory clause codes, or product error strings, because embedding similarity prioritizes broad semantic meaning over literal token matches. DataSpeakAI solves this reliability gap by combining two complementary retrieval indexes per isolated tenant workspace: FAISS dense vectors for conceptual similarity and BM25 lexical search for exact keyword precision. Retrieved candidate passages from both indexes are then scored together by a Cross-Encoder reranking stage that inspects the full query-passage pair jointly before passing top evidence to the LLM. On top of that retrieval stack, multi-modal document extraction preserves markdown tables using pdfplumber, extracts embedded figures with PyMuPDF, and interprets visual charts via Gemini vision, ensuring structured figures trapped inside PDFs remain fully searchable alongside regular business prose and signed policy clauses.",
      },
      {
        question: "What does fail-closed citation grounding do when a PDF or database lacks the answer?",
        answer:
          "Fail-closed citation grounding treats unverified claims as an explicit error condition rather than allowing a helpful-sounding guess. After the LLM drafts a response from SQL result rows and retrieved document chunks, DataSpeakAI checks whether the factual claims align directly with the underlying evidence inside that tenant's isolated workspace. If the retrieved PDF passages are irrelevant, contradictory, or missing entirely—or if a requested SQL metric has no supporting database columns—the system clearly abstains instead of hallucinating numbers, policy limits, or fabricated citations. Every grounded response links back to inspectable source chunks, exact generated SQL, and returned table rows inside the Evidence Explorer. For teams deploying customer-facing chat widgets or internal compliance and finance assistants, that strict abstention guarantee protects brand trust and makes auditing AI outputs fast, transparent, defensible, and repeatable across every operational workflow.",
      },
    ],
    relatedLinks: [
      {
        label: "Chat with PostgreSQL & MySQL",
        to: "/chat-with-postgresql",
        summary: "Explore schema introspection, interactive ERDs, and governed cross-table joins.",
      },
      {
        label: "vs. Chatbase",
        to: "/alternatives/chatbase",
        summary: "See how live SQL + Hybrid RAG compares against document-only website widgets.",
      },
      {
        label: "vs. Julius AI",
        to: "/alternatives/julius-ai",
        summary: "Compare persistent Hybrid RAG and team SQL access without a $450/mo tier jump.",
      },
      {
        label: "Security Architecture",
        to: "/security",
        summary: "Review tenant isolation, Fernet encryption, and origin-checked HMAC widget security.",
      },
    ],
    ctaHeadline: "Unify your SQL tables and PDF knowledge base today",
    ctaSubcopy: "Build a grounded Hybrid RAG + NL-to-SQL workspace free on DataSpeakAI Starter.",
  },
];

export const USE_CASE_BY_SLUG: Record<UseCasePageData["slug"], UseCasePageData> = {
  "chat-with-postgresql": USE_CASE_PAGES[0],
  "sql-and-pdf-chatbot": USE_CASE_PAGES[1],
};
