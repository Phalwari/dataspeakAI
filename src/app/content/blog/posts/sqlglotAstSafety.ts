import type { BlogPost } from "../types";

export const SQLGLOT_AST_SAFETY_POST: BlogPost = {
  slug: "sqlglot-ast-sql-injection-prevention",
  path: "/blog/sqlglot-ast-sql-injection-prevention",
  title: "Stopping SQL Injection & Destructive Queries in AI Text-to-SQL Using sqlglot AST Validation",
  shortTitle: "sqlglot AST SQL Safety",
  metaTitle: "Stopping AI SQL Injection with sqlglot AST — DataSpeakAI",
  metaDescription:
    "How DataSpeakAI stops destructive queries and SQL injection in AI Text-to-SQL using sqlglot AST validation, comment stripping, and fail-closed guardrails.",
  excerpt:
    "Why regex blocklists fail against LLM-generated SQL, and how DataSpeakAI parses every query into a dialect-aware sqlglot abstract syntax tree before execution.",
  publishedAt: "2026-12-23",
  updatedAt: "2026-12-23",
  readingTimeMinutes: 7,
  category: "Security Engineering",
  tags: ["sqlglot", "nl-to-sql", "security", "postgresql", "ast"],
  author: {
    name: "DataSpeakAI Engineering Team",
    role: "Core Engine & Security",
    url: "https://www.dataspeak.live/security",
    sameAs: ["https://github.com/Phalwari/dataspeakAI"],
  },
  sections: [
    {
      id: "why-regex-fails",
      heading: "Why regex blocklists break on LLM-generated SQL",
      paragraphs: [
        "Most early text-to-SQL prototypes guard production databases with a regular expression checking for keywords like DROP, DELETE, or UPDATE. That approach breaks immediately in two opposite directions: it blocks legitimate analytic queries containing a column named updated_at or deleted_flag, while allowing crafted prompts to bypass checks using inline comments, nested CTEs, dialect quoting, or stacked semicolons.",
        "When a natural-language model generates SQL directly from user input, prompt injection is indistinguishable from normal business language. Security cannot depend on the LLM obeying a system prompt; the execution boundary itself has to prove mathematically that the parsed statement tree is strictly read-only.",
      ],
    },
    {
      id: "comment-stripping-and-semicolons",
      heading: "Comment stripping and multi-statement rejection",
      paragraphs: [
        "Before handing text to sqlglot, validate_read_only_sql in backend/services/sql_engine.py strips inline (--) and block (/* ... */) comments. This prevents comment-hiding tricks where a semicolon or destructive keyword is visually obscured inside comment syntax that one dialect ignores and another parses differently.",
        "Next, we count semicolons on the cleaned string. Only an optional single trailing semicolon is permitted; any internal semicolon rejects the query immediately as a stacked multi-statement payload.",
      ],
      code: {
        language: "python",
        filename: "backend/services/sql_engine.py",
        snippet: `def validate_read_only_sql(sql_query: str, dialect: Optional[str] = None) -> Tuple[bool, str]:
    clean_sql = re.sub(r'--.*$', ' ', sql_query, flags=re.MULTILINE)
    clean_sql = re.sub(r'/\\*.*?\\*/', ' ', clean_sql, flags=re.DOTALL).strip()

    semicolon_count = clean_sql.count(';')
    if semicolon_count > 1 or (semicolon_count == 1 and not clean_sql.endswith(';')):
        return False, "Multiple SQL statements separated by semicolons are strictly forbidden."`,
      },
    },
    {
      id: "ast-root-and-walk",
      heading: "Root statement whitelisting and full AST traversal",
      paragraphs: [
        "After parsing the cleaned query with the target dialect grammar (postgres, mysql, or sqlite), we require the root AST node to be an instance of exp.Select or exp.Union (which covers top-level WITH common table expressions). Any SELECT INTO clause is explicitly denied because it creates a new table on disk.",
        "Finally, we walk every descendant node in the parsed syntax tree and fail closed if any forbidden expression appears anywhere in a subquery, CTE, or scalar expression—blocking exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Alter, exp.Create, exp.Merge, and exp.Command.",
      ],
      code: {
        language: "python",
        filename: "backend/services/sql_engine.py",
        snippet: `FORBIDDEN_EXPRESSIONS = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Merge,
    exp.Command,
)
for node in root_stmt.walk():
    if isinstance(node, FORBIDDEN_EXPRESSIONS):
        return False, f"Forbidden write/admin expression detected: {type(node).__name__}"`,
      },
    },
    {
      id: "stateless-public-inspector",
      heading: "Exposing the exact guardrail as a stateless public micro-tool",
      paragraphs: [
        "To let engineers verify this behavior without creating an account, DataSpeakAI wraps validate_read_only_sql inside POST /api/public/tools/sql-safety-check (backend/routers/public_tools.py). The endpoint enforces an 8,192-character payload cap and a bounded 20-requests-per-minute per-IP sliding window, while opening zero database connections.",
        "In addition to blocking unsafe statements, the AST inspector surfaces advisory warnings for SELECT * wildcard projections, missing LIMIT clauses, and inline comments so teams can audit LLM query hygiene before shipping to production.",
      ],
    },
  ],
  geoQaBlocks: [
    {
      question: "How does DataSpeakAI prevent SQL injection in AI-generated Text-to-SQL queries?",
      answer:
        "DataSpeakAI stops SQL injection and destructive writes by enforcing fail-closed abstract syntax tree validation in backend/services/sql_engine.py before any generated query reaches a database connection. Every query first has inline and block comments stripped so stacked semicolons cannot hide inside annotations. It then checks semicolon positions carefully to reject multi-statement payloads outright. Next, sqlglot parses the SQL using the target dialect grammar for PostgreSQL, MySQL, or SQLite and verifies that the root statement is strictly a SELECT or UNION, blocking SELECT INTO operations automatically. Finally, a recursive AST walk rejects any embedded Insert, Update, Delete, Drop, Alter, Create, Merge, or Command node regardless of capitalization, whitespace, or subquery nesting. Malformed syntax always fails closed instead of falling through, ensuring that untrusted natural-language prompts never mutate schemas, alter privileges, drop data, or execute administrative statements against connected customer databases.",
    },
    {
      question: "Can developers test sqlglot AST read-only validation without connecting a live database?",
      answer:
        "Yes, developers can inspect any PostgreSQL, MySQL, or SQLite query immediately using DataSpeakAI's Free SQL Read-Only Safety Checker at /tools/sql-safety-checker without creating an account or entering live database credentials. The browser interface posts the query text directly to POST /api/public/tools/sql-safety-check, a stateless FastAPI endpoint that invokes the exact same validate_read_only_sql guardrail used in production. No database driver is imported, no connection pool is touched, and no submitted SQL text is ever executed or persisted to disk. The endpoint caps inputs at 8,192 characters and enforces a bounded twenty-requests-per-minute IP rate limit to prevent abuse. It returns a structured JSON risk report detailing read-only status, detected statement types, physical referenced tables excluding CTE aliases, exact blocked reasons, and advisory warnings for SELECT * wildcards, inline SQL comments, stacked semicolons, and missing LIMIT clauses during pull-request, CI, or architecture reviews.",
    },
  ],
  relatedLinks: [
    {
      label: "Free SQL Read-Only Safety Checker",
      to: "/tools/sql-safety-checker",
      description: "Test live queries against DataSpeakAI's stateless sqlglot AST validator.",
    },
    {
      label: "Security Architecture",
      to: "/security",
      description: "Review tenant isolation, Fernet encryption, HMAC widgets, and citation grounding.",
    },
    {
      label: "Chat with PostgreSQL & MySQL",
      to: "/chat-with-postgresql",
      description: "See how AST safety pairs with auto schema introspection and governed joins.",
    },
  ],
};
