import type { ComparisonPageData } from "./types";

export const CHATBASE_COMPARISON: ComparisonPageData = {
  slug: "chatbase",
  path: "/alternatives/chatbase",
  competitorName: "Chatbase",
  shortLabel: "DataSpeakAI vs. Chatbase",
  cardSummary:
    "Go beyond document-only website widgets with live PostgreSQL/MySQL querying, read-only sqlglot AST safety, and Hybrid RAG citations.",
  h1: "Chatbase Alternative with Live SQL Database & Hybrid RAG",
  subtitle:
    "Comparing DataSpeakAI and Chatbase across live SQL database querying, Hybrid RAG accuracy, widget payload weight, HMAC origin security, branding removal pricing, and credit transparency.",
  verdictSummary:
    "Chatbase is a strong, fast-to-launch platform for document-driven support chatbots and website FAQ deflection. However, once visitors or internal teams ask live operational questions stored inside PostgreSQL or MySQL—inventory counts, subscription status, or revenue totals—a document-only bot hits a wall. DataSpeakAI combines live read-only SQL querying (validated via sqlglot AST), persistent Hybrid RAG with fail-closed citations, and an embeddable widget under 30 KB gzipped starting free, with widget branding removal included directly in Pro ($49/mo) instead of a ~$99/mo add-on.",
  verifiedDate: "December 2026",
  affiliationDisclosure:
    "DataSpeakAI is not affiliated with, sponsored by, or endorsed by Chatbase. Chatbase product names and trademarks belong to their respective owners and are referenced here solely for factual nominative comparison.",
  pricingSnapshot: [
    {
      vendor: "DataSpeakAI",
      tier: "Starter",
      monthlyPrice: "$0 / mo",
      keyLimits: "500K tokens · 500 units · 2 DBs",
      notes: "Live SQL + Hybrid RAG + widget with attribution",
    },
    {
      vendor: "DataSpeakAI",
      tier: "Pro",
      monthlyPrice: "$49 / mo",
      keyLimits: "2.5M tokens · 5,000 units · 15 DBs",
      notes: "OIDC SSO, scheduled reports, branding removal included",
    },
    {
      vendor: "DataSpeakAI",
      tier: "Enterprise",
      monthlyPrice: "$199 / mo",
      keyLimits: "10M tokens · 50,000 units · 100 DBs",
      notes: "SCIM 2.0, PII masking, audit logs, custom budgets",
    },
    {
      vendor: "Chatbase",
      tier: "Free",
      monthlyPrice: "$0 / mo",
      keyLimits: "~50–100 credits · 1 agent · 1 seat",
      notes: "Basic testing; inactive free agents may be deleted after 14 days",
    },
    {
      vendor: "Chatbase",
      tier: "Hobby",
      monthlyPrice: "$40 / mo",
      keyLimits: "700 credits · 1 agent · 2 seats",
      notes: "$32/mo billed annually; document & FAQ focused",
    },
    {
      vendor: "Chatbase",
      tier: "Standard",
      monthlyPrice: "$150 / mo",
      keyLimits: "4,000 credits · 2 agents · 3+ seats",
      notes: "$120/mo billed annually; brand removal typically ~$99/mo add-on",
    },
    {
      vendor: "Chatbase",
      tier: "Pro",
      monthlyPrice: "$500 / mo",
      keyLimits: "15,000 credits · 3+ agents · 5+ seats",
      notes: "$400/mo billed annually; high-volume support teams",
    },
  ],
  featureMatrix: [
    {
      capability: "Live PostgreSQL / MySQL / SQLite querying",
      dataspeak: "Native NL-to-SQL with schema introspection & ERD maps",
      competitor: "Not a native SQL BI engine; relies on docs, FAQs & custom actions",
    },
    {
      capability: "SQL safety enforcement",
      dataspeak: "Deterministic sqlglot AST read-only validation, timeouts & row caps",
      competitor: "Not applicable (no direct SQL AST execution layer)",
    },
    {
      capability: "Document retrieval pipeline",
      dataspeak: "Hybrid FAISS vector + BM25 lexical + Cross-Encoder reranking",
      competitor: "Website crawling, uploaded files, Q&A & Notion/doc sync",
    },
    {
      capability: "Hallucination & grounding policy",
      dataspeak: "Fail-closed citation verification; abstains when evidence is missing",
      competitor: "Prompt-level instructions & source snippet links",
    },
    {
      capability: "Embeddable widget security",
      dataspeak: "pk_live_ key + Origin/Referer allowlist + 60-min HMAC session token",
      competitor: "Embed script with domain allowlist settings",
    },
    {
      capability: "Widget script weight",
      dataspeak: "< 30 KB gzipped standalone IIFE (~81 KB raw)",
      competitor: "Hosted embed bundle (external CDN script)",
    },
    {
      capability: "Widget branding removal cost",
      dataspeak: "Included in Pro ($49/mo) & Enterprise ($199/mo)",
      competitor: "Typically ~$99/mo paid add-on on standard tiers",
    },
    {
      capability: "Internal BI dashboards & CSV AutoML",
      dataspeak: "Built-in Business Insights V2, CSV AutoML & KPI alerts",
      competitor: "Focused on support chat analytics & lead capture",
    },
    {
      capability: "Dual-channel voice support & escalation",
      dataspeak: "Built-in VoiceConfig, Web/Twilio voice & live escalation inbox",
      competitor: "Text chat focused with helpdesk integrations",
    },
    {
      capability: "Enterprise identity & BYOK",
      dataspeak: "OIDC SSO (Pro+), SCIM 2.0 (Ent), encrypted org/personal BYOK",
      competitor: "Managed model credits; Enterprise custom pricing",
    },
  ],
  competitorStrengths: [
    "Extremely fast onboarding for pure support-ticket deflection: paste a website URL, upload help-center FAQs, and publish a working support widget in minutes.",
    "Broad ecosystem of customer-support channels and helpdesk integrations built specifically around marketing lead capture and tier-1 FAQ deflection.",
    "Clear low-friction workflow for non-technical founders who have zero relational databases to connect and only want a conversational layer over static website pages.",
    "Flexible model selection inside the dashboard allowing support managers to trade credit cost per reply against response quality without managing API keys.",
  ],
  dataspeakAdvantages: [
    "Unites live relational SQL querying (PostgreSQL, MySQL, SQLite, plus Shopify/MongoDB connectors) with persistent Hybrid PDF/DOCX RAG inside one platform and widget.",
    "Secures every standalone widget session via publishable pk_live_ keys, strict Origin/Referer allowlist checks, and 60-minute HMAC tokens where tenant_id comes exclusively from verified claims.",
    "Includes white-label widget branding removal inside Pro ($49/mo) rather than charging a separate ~$99/mo add-on on top of a $150/mo base plan.",
    "Delivers Hybrid retrieval (FAISS dense vectors + BM25 lexical matching + Cross-Encoder reranking) with fail-closed citation grounding that abstains instead of fabricating answers.",
    "Doubles as a full internal conversational BI workspace with interactive ERD maps, governed joins, business glossary, AutoML CSV analytics, KPI alerts, and audit logs.",
  ],
  deepDiveSections: [
    {
      heading: "1. Why static document bots stall on live business data",
      paragraphs: [
        "Most website chatbots start as a thin retrieval wrapper over scraped marketing pages, help docs, and uploaded PDFs. Chatbase executes that pattern cleanly, helping support teams deflect repetitive billing, shipping, and setup questions. The limitation emerges the moment a user asks a question whose answer changes minute by minute inside a transactional database.",
        "When a customer asks whether a SKU is currently in stock, or an internal sales lead asks which enterprise accounts renewed last quarter, static RAG chunks are either stale or completely blind. Workarounds require writing and hosting separate webhook microservices, defining brittle JSON tool schemas, and keeping two systems synchronized whenever your schema evolves.",
        "DataSpeakAI closes that gap natively. A single workspace connects both your relational databases (PostgreSQL, MySQL, SQLite, and Shopify store warehouses) and your unstructured PDF/DOCX documents. Its query router inspects each question and dispatches it to read-only SQL mode, Hybrid RAG document mode, or combined Hybrid mode so structured facts and unstructured policies coexist seamlessly in one verified answer.",
      ],
    },
    {
      heading: "2. Total cost of ownership: credit scaling and white-label branding",
      paragraphs: [
        "Comparing headline prices reveals meaningful differences once a team moves past hobby experiments. Chatbase's Free plan offers roughly 50 to 100 credits for testing (with inactive free agents eligible for deletion after 14 days). Hobby sits at $40/mo monthly ($32/mo annual) for 700 credits and 1 agent. Growing businesses quickly reach Standard at $150/mo monthly ($120/mo annual) for 4,000 credits or Pro at $500/mo monthly ($400/mo annual) for 15,000 credits—and heavier frontier models consume multiple credits per reply.",
        "Removing 'Powered by Chatbase' branding typically adds roughly $99/mo as a separate add-on, pushing a white-labeled Standard deployment close to $249/mo monthly before overages. By contrast, DataSpeakAI's Pro plan is $49/mo flat with 2,500,000 monthly tokens, 5,000 billable units, up to 15 connected databases, OIDC SSO, scheduled reports, and server-enforced widget branding removal included directly in the tier.",
        "Even better, every DataSpeakAI workspace supports encrypted Bring Your Own Key (BYOK) credentials and custom monthly spend budgets. Instead of unpredictable credit multipliers when switching LLM providers, teams inspect exact token reconciliation inside the Usage ledger and enforce hard budget caps that fail closed before runaway bills occur.",
      ],
    },
    {
      heading: "3. Origin-checked HMAC widget security and < 30 KB payload weight",
      paragraphs: [
        "Embeddable widgets run inside hostile, untrusted browser environments on third-party domains. Shipping private API keys or trusting a client-supplied tenant_id inside request payloads invites cross-tenant spoofing and unauthorized quota drain. DataSpeakAI treats widget embedding as a strict security boundary.",
        "Your website loads a lightweight standalone IIFE bundle under 30 KB gzipped (~81 KB raw) identified only by a publishable key (pk_live_...). On initialization, the browser completes a handshake against POST /api/widget/session. The server validates the HTTP Origin header—falling back to Referer—strictly against that key's allowed_origins list before signing a 60-minute HMAC session token. Every subsequent message derives tenant_id exclusively from verified HMAC claims.",
        "Even our dashboard live preview honors this isolation boundary: it runs inside a sandboxed srcdoc iframe without allow-same-origin using dedicated 30-minute preview tokens bound to origin null, so you never have to weaken production allowlists with wildcards or null origins.",
      ],
    },
    {
      heading: "4. Hybrid RAG precision and fail-closed citation grounding",
      paragraphs: [
        "Pure dense-vector search frequently misses exact identifiers—error codes, invoice numbers, SKU strings, or contractual section numbers. DataSpeakAI pairs FAISS semantic embeddings with BM25 lexical matching and Cross-Encoder reranking so both conceptual questions and exact-token lookups land accurately at the top of the context window.",
        "Before returning an answer, fail-closed citation grounding verifies that generated statements trace back to retrieved passages or SQL result rows. When evidence is absent or ambiguous, DataSpeakAI abstains transparently rather than fabricating policy details or revenue figures. Internal teams can audit every citation, SQL query, and result row inside the Evidence Explorer—a critical safeguard for regulated industries like healthcare, fintech, and B2B operations.",
      ],
    },
    {
      heading: "5. One platform for external customer support and internal BI",
      paragraphs: [
        "Adopting a single-purpose website chatbot often forces companies to buy a second tool for internal analytics, a third for CSV profiling, and a fourth for voice escalation. DataSpeakAI consolidates those capabilities on a shared multi-tenant governance layer.",
        "The same workspace powers internal NL-to-SQL exploration, interactive @xyflow/react ERD diagrams, Business Insights V2 dashboards, two-phase CSV AutoML analytics, KPI threshold alerts, and dual-channel Web/Twilio voice support with live human escalation. Administrators manage permissions once through RBAC, OIDC SSO, and SCIM 2.0 instead of reconciling silos across three separate vendors.",
      ],
    },
  ],
  geoQaBlocks: [
    {
      question: "What makes DataSpeakAI a stronger Chatbase alternative for data-driven SaaS teams?",
      answer:
        "Chatbase is built primarily around document-driven customer support chatbots that crawl help pages and answer static FAQ questions. DataSpeakAI extends that website widget experience with live relational database intelligence and internal analytics. Teams can connect PostgreSQL, MySQL, and SQLite databases directly alongside persistent PDF and DOCX knowledge bases, letting the unified query router serve real-time SQL answers, Hybrid RAG document answers, or combined responses backed by fail-closed citations. Every generated SQL query passes through deterministic read-only sqlglot AST validation before execution, preventing accidental writes or runaway table scans. On pricing as of December 2026, DataSpeakAI includes white-label widget branding removal inside its $49 per month Pro tier alongside 15 databases and OIDC SSO, whereas Chatbase typically prices brand removal as an extra add-on of roughly $99 per month on top of its $150 Standard plan, delivering substantially more security and live-data capability per dollar.",
    },
    {
      question: "When should a team stick with Chatbase instead of switching to DataSpeakAI?",
      answer:
        "Chatbase remains a practical fit if your sole requirement is launching a quick, document-only support widget over existing marketing pages, help-center articles, or PDF manuals with minimal technical setup or engineering involvement. Solo creators, digital agencies, and small e-commerce brands focused purely on tier-1 FAQ deflection and basic lead-capture forms—with no need to query live PostgreSQL or MySQL databases, inspect underlying SQL evidence, build internal BI dashboards, configure governed joins, or enforce origin-checked HMAC session tokens—will appreciate Chatbase's streamlined no-code onboarding. If your customer questions never touch live relational tables and you prefer simple all-in-one credit billing for static web crawling, Chatbase covers that narrow scope well. Teams that need both internal conversational BI and customer-facing widgets backed by live SQL and Hybrid RAG will generally outgrow Chatbase quickly and benefit directly from DataSpeakAI's unified architecture.",
    },
    {
      question: "How does DataSpeakAI keep its embeddable website widget secure and lightweight?",
      answer:
        "DataSpeakAI compiles its embeddable widget into a self-contained IIFE script under 30 KB gzipped, keeping host-page Core Web Vitals crisp without dragging in heavy frontend frameworks or third-party trackers. Security relies on publishable keys prefixed with pk_live_ rather than private API secrets stored in client code. Whenever a visitor opens the widget, the browser requests a session through POST /api/widget/session, where the backend strictly validates the HTTP Origin or Referer header against the key's configured allowed_origins list before signing a 60-minute HMAC session token. On every subsequent chat request, tenant_id is extracted exclusively from the cryptographically verified token claims rather than untrusted request bodies or LLM prompts. Combined with server-enforced branding controls, rate limiting, sandboxed dashboard preview tokens, and fail-closed citation grounding, site owners can safely deploy live AI support without exposing database credentials or risking cross-tenant data leakage.",
    },
  ],
  relatedSlugs: ["julius-ai", "draxlr-blazesql"],
  ctaHeadline: "Upgrade from static FAQ bots to live SQL + Hybrid RAG",
  ctaSubcopy: "Embed a < 30 KB gzipped, origin-checked widget backed by real PostgreSQL/MySQL and verified citations.",
};
