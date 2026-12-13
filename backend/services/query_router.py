import os
import re
from typing import Optional, Dict, Any, List, Set, Tuple, Literal
from sqlalchemy.orm import Session
import models
import auth
from services.connection_factory import DatabaseConnectionFactory

SQL_KEYWORDS = {
    "count", "how many", "total", "sum", "average", "avg", "min", "max", "top", "bottom",
    "group by", "order by", "table", "rows", "records", "database", "sql", "select",
    "highest", "lowest", "trend", "percentage", "rate", "dataset", "column",
    "revenue", "sales", "mrr", "arr",
    "filter", "where", "sort", "limit", "filter those", "show those", "filter by",
    "filter these", "show that", "show these", "top 3", "top 5", "top 10",
    "summarize that", "summarize that in a table", "in a table", "break down",
    "breakdown", "grouped by", "only the", "what about", "how about", "now filter",
    "drill down", "by status", "by category", "by date", "by year", "by month",
    "these records", "those records", "these rows", "those rows", "these results", "those results"
}

RAG_KEYWORDS = {
    "document", "documents", "doc", "docs", "pdf", "file", "policy", "guideline", "guidelines",
    "manual", "contract", "clause", "section", "paragraph", "article", "report", "overview",
    "summarize", "summary", "what does", "according to", "based on", "explain the", "handbook", "procedure",
    "notes", "playbook", "sop", "agreement", "rate table", "rate tables", "faq",
    "reimbursement", "prior auth", "uptime target", "enterprise credit", "penalty tier",
    "approval limits", "disruption", "hipaa", "soc2", "asc 606", "pay multiplier",
    "return window", "operating hours", "support plans", "freight rates", "transit sla",
    "late delivery penalty", "delay penalties", "port disruption", "port delays", "port delay",
    "policy docs", "explain the shortfall"
}

POLICY_RULE_REGEX = re.compile(
    r"\b(within\s+how\s+many|"
    r"how\s+many\s+(?:business\s+)?(?:days|hours|weeks|months)\b.*\b(?:before|under|must|to\s+appeal|processed|excluded|inspected)|"
    r"under\s+(?:asc\s*606|hipaa|soc2|policy|agreement|playbook|sop)|"
    r"must\s+be\s+(?:masked|inspected|approved)|"
    r"who\s+approves|auto-approve|allowed\s+amount|"
    r"uptime\s+target|credit\s+(?:percentage|%)|reimbursement\s+percentage|prior\s+auth\s+threshold|"
    r"pay\s+multiplier|return\s+window|operating\s+hours|support\s+plans|freight\s+rates|"
    r"late\s+delivery\s+penalty|delay\s+penalties|reschedule\b.*\bwithout\s+a\s+fee)\b",
    re.IGNORECASE,
)

CAUSAL_WHY_REGEX = re.compile(
    r"\b(why|root\s+cause|reason\s+for|explain\s+why|explain\s+the\s+shortfall|what\s+caused)\b",
    re.IGNORECASE,
)

CAUSAL_METRIC_REGEX = re.compile(
    r"\b(revenue|sales|orders?|shipments?|mrr|arr|claims?|invoices?|refunds?|breach(?:es|ed)?|"
    r"drop(?:ped)?|shortfall|decline[sd]?|spike[sd]?|increase[sd]?|decrease[sd]?|delay(?:ed|s)?)\b",
    re.IGNORECASE,
)

CAUSAL_DOC_DISRUPTION_REGEX = re.compile(
    r"\b(policy|policies|docs?|documents?|playbook|sop|agreement|schedule|penalty|penalties|"
    r"disruption|memo|sla|credit|port|supplier|carrier|rule|rules|guideline|manual|reason\s+codes?|"
    r"drop(?:ped)?|shortfall|decline[sd]?)\b",
    re.IGNORECASE,
)

CONVERSATIONAL_KEYWORDS = {
    "hello", "hi", "hey", "greetings", "howdy", "good morning", "good afternoon", "good evening",
    "who are you", "what are you", "what can you do", "what do you do", "how can you help",
    "how do you work", "help me", "introduce yourself", "tell me about yourself",
    "what is dataspeak", "what is dataspeakai", "features", "capabilities",
    "how to connect", "how do i connect", "connect postgresql", "connect mysql", "connect sqlite", "connect database",
    "how to upload", "how do i upload", "upload documents", "upload document", "how does rag work",
    "schema visualizer", "embed widget",
}

GREETING_REGEX = re.compile(
    r'^(?:hi|hello|hey|howdy|greetings|good\s+(?:morning|afternoon|evening|day)|sup|yo)(?:\s+there)?[\s,!.:-]*',
    re.IGNORECASE
)

PLATFORM_HELP_REGEX = re.compile(
    r'\b(what\s+can\s+you\s+do|who\s+are\s+you|'
    r'how\s+(?:do\s+i|can\s+i|to)\s+(?:connect|upload|embed|configure|export|share)\s+(?:a\s+|an\s+|the\s+|my\s+)?(?:database|db|postgresql|mysql|sqlite|mongodb|document|documents|pdf|widget|chatbot|api\s+key|erd)|'
    r'how\s+does\s+(?:dataspeak|dataspeakai|rag|the\s+erd|the\s+widget|the\s+chatbot)\s+work|'
    r'what\s+is\s+(?:dataspeak|dataspeakai|rag|an\s+erd|the\s+widget)|'
    r'can\s+i\s+(?:connect|upload|embed)\s+(?:a\s+|an\s+|the\s+|my\s+)?(?:database|db|document|documents|pdf|widget)|'
    r'tell\s+me\s+about\s+(?:dataspeak|dataspeakai|yourself|your\s+features|your\s+capabilities|the\s+erd|the\s+widget)|'
    r'platform\s+help|what\s+are\s+your\s+capabilities|help\s+me\s+get\s+started)\b',
    re.IGNORECASE
)

ANAPHORA_PATTERNS = re.compile(
    r'\b(filter\s+(?:those|these|by|them)|show\s+(?:those|these|that|the\s+top|me\s+more)|'
    r'summarize\s+(?:that|those|these)|in\s+a\s+table|what\s+about|how\s+about|'
    r'now\s+(?:only|filter|show)|only\s+the|top\s+\d+|bottom\s+\d+|drill\s+down|'
    r'more\s+details|tell\s+me\s+more|'
    r'sort\s+by|order\s+by|group(?:ed)?\s+by|break\s+(?:(?:that|it|this|them)\s+)?down(?:\s+by)?|'
    r'breakdown\s+by|split\s+(?:(?:that|it|this|them)\s+)?by)\b',
    re.IGNORECASE
)

class QueryRouteDecision:
    def __init__(
        self,
        route_type: str,
        confidence: float,
        reasoning: str,
        database_id: Optional[int] = None,
        execution_mode: Literal["fast_path", "agentic_react"] = "fast_path",
    ):
        self.route_type = route_type # "rag" | "sql" | "hybrid" | "conversational"
        self.confidence = confidence
        self.reasoning = reasoning
        self.database_id = database_id
        self.execution_mode: Literal["fast_path", "agentic_react"] = execution_mode

    def to_dict(self) -> Dict[str, Any]:
        return {
            "route_type": self.route_type,
            "confidence": self.confidence,
            "reasoning": self.reasoning,
            "database_id": self.database_id,
            "execution_mode": self.execution_mode,
        }


def _finalize_route_decision(
    decision: QueryRouteDecision,
    deep_analysis: bool = False,
) -> QueryRouteDecision:
    """Apply calibrated execution_mode escalation while keeping conversational on fast_path."""
    if decision.route_type == "conversational":
        decision.execution_mode = "fast_path"
    elif decision.route_type == "hybrid" or deep_analysis:
        decision.execution_mode = "agentic_react"
    return decision


_GENERIC_CONNECTION_TOKENS = {"demo", "data", "database", "db"}


def _connection_match_score(
    conn: models.DatabaseConnection,
    query: str,
    ignored_tokens: Optional[Set[str]] = None,
    ignored_db_types: Optional[Set[str]] = None,
) -> int:
    """Score explicit source references without relying on the full display name."""
    q_lower = query.lower()
    q_tokens = set(re.findall(r"[a-z0-9]+", q_lower))
    ignored = _GENERIC_CONNECTION_TOKENS | (ignored_tokens or set())
    name_tokens = [t for t in re.findall(r"[a-z0-9]+", (conn.name or "").lower()) if t not in ignored]
    db_tokens = [t for t in re.findall(r"[a-z0-9]+", (conn.database or "").lower()) if t not in ignored]
    db_type = str(conn.db_type or "").lower()

    score = sum(3 for token in set(name_tokens + db_tokens) if len(token) > 2 and token in q_tokens)
    type_aliases = {
        "postgresql": {"postgresql", "postgres", "pgsql"},
        "mysql": {"mysql", "mariadb"},
        "mariadb": {"mysql", "mariadb"},
        "mongodb": {"mongodb", "mongo"},
        "sqlite": {"sqlite"},
    }
    if db_type not in (ignored_db_types or set()) and q_tokens.intersection(type_aliases.get(db_type, {db_type})):
        score += 6
    return score


def find_explicit_database_matches(
    query: str,
    connections: List[models.DatabaseConnection]
) -> List[models.DatabaseConnection]:
    shared_tokens: Set[str] = set()
    shared_db_types: Set[str] = set()
    if len(connections) > 1:
        token_counts: Dict[str, int] = {}
        db_type_counts: Dict[str, int] = {}
        for conn in connections:
            conn_tokens = {
                t
                for t in re.findall(r"[a-z0-9]+", f"{conn.name or ''} {conn.database or ''}".lower())
                if t not in _GENERIC_CONNECTION_TOKENS and len(t) > 2
            }
            for token in conn_tokens:
                token_counts[token] = token_counts.get(token, 0) + 1

            canonical_type = str(conn.db_type or "").lower()
            if canonical_type == "mariadb":
                canonical_type = "mysql"
            if canonical_type:
                db_type_counts[canonical_type] = db_type_counts.get(canonical_type, 0) + 1

        shared_tokens = {token for token, count in token_counts.items() if count > 1}
        shared_db_types = {dt for dt, count in db_type_counts.items() if count > 1}
        if "mysql" in shared_db_types:
            shared_db_types.add("mariadb")

    scored = [
        (conn, _connection_match_score(conn, query, ignored_tokens=shared_tokens, ignored_db_types=shared_db_types))
        for conn in connections
    ]
    return [conn for conn, score in sorted(scored, key=lambda item: item[1], reverse=True) if score > 0]


def _get_catalog_table_and_column_names(
    conn: models.DatabaseConnection,
    db: Session,
) -> Tuple[Set[str], Set[str]]:
    """Read table and column names from persisted catalog, lazy-syncing once if empty."""
    tables: Set[str] = set()
    columns: Set[str] = set()
    if str(getattr(conn, "db_type", "") or "").lower() == "mongodb":
        try:
            from services.mongo_query import get_cached_mongo_catalog
            cat = get_cached_mongo_catalog(conn)
        except ImportError:
            from services.mongo_query import open_database, discover_catalog
            client, mongo_db = open_database(conn)
            try:
                cat = discover_catalog(mongo_db)
            finally:
                client.close()
        for coll_name, coll_info in (cat or {}).items():
            tables.add(str(coll_name).lower().strip())
            for col_name in (coll_info or {}).get("columns", {}):
                columns.add(str(col_name).lower().strip())
        return tables, columns

    def _read_relational_catalog() -> Tuple[Set[str], Set[str]]:
        t_set: Set[str] = set()
        c_set: Set[str] = set()
        schemas = (
            db.query(models.DatabaseSchema)
            .filter(models.DatabaseSchema.connection_id == conn.id)
            .all()
        )
        schema_ids = [s.id for s in schemas]
        if not schema_ids:
            return t_set, c_set
        tbl_rows = (
            db.query(models.TableMetadata)
            .filter(models.TableMetadata.schema_id.in_(schema_ids))
            .all()
        )
        tbl_ids = [t.id for t in tbl_rows]
        for t in tbl_rows:
            if t.table_name:
                t_set.add(t.table_name.lower().strip())
        if tbl_ids:
            col_rows = (
                db.query(models.ColumnMetadata.column_name)
                .filter(models.ColumnMetadata.table_id.in_(tbl_ids))
                .all()
            )
            for (c_name,) in col_rows:
                if c_name:
                    c_set.add(c_name.lower().strip())
        return t_set, c_set

    tables, columns = _read_relational_catalog()
    if not tables:
        try:
            from services.sql_engine import sync_database_catalog
            sync_database_catalog(conn, db)
            tables, columns = _read_relational_catalog()
        except Exception:
            pass
    return tables, columns


def _get_router_accessible_databases(
    db: Session,
    current_user: Any,
    tenant_id: int,
    allowed_database_ids: Optional[List[int]] = None,
) -> List[models.DatabaseConnection]:
    if allowed_database_ids is not None:
        if not allowed_database_ids:
            return []
        return (
            db.query(models.DatabaseConnection)
            .filter(
                models.DatabaseConnection.tenant_id == tenant_id,
                models.DatabaseConnection.id.in_(allowed_database_ids),
            )
            .order_by(models.DatabaseConnection.id.asc())
            .all()
        )
    if current_user is None:
        return (
            db.query(models.DatabaseConnection)
            .filter(models.DatabaseConnection.tenant_id == tenant_id)
            .order_by(models.DatabaseConnection.id.asc())
            .all()
        )
    if not auth.can_execute_queries(current_user):
        return []
    return auth.get_accessible_databases(db, current_user, tenant_id)


def auto_select_database(
    query: str,
    tenant_id: int,
    db: Session,
    fallback_database_id: Optional[int] = None,
    current_user: Any = None,
    allowed_database_ids: Optional[List[int]] = None,
) -> Optional[models.DatabaseConnection]:
    """
    Intelligently select the best matching database connection for the tenant (Option C).
    Inspects connection names and cached catalog table/column/collection names against keywords in the query.
    Falls back to prior active database connection if available for multi-turn continuity.
    """
    connections = _get_router_accessible_databases(
        db, current_user, tenant_id, allowed_database_ids=allowed_database_ids
    )

    if not connections:
        return None

    if len(connections) == 1:
        return connections[0]

    # 1. Match explicit connection labels and dialect aliases.
    explicit_matches = find_explicit_database_matches(query, connections)
    if explicit_matches:
        return explicit_matches[0]

    q_lower = query.lower()
    q_tokens = set(re.findall(r"[a-z0-9_]+", q_lower))

    # 2. Match by cached catalog table/collection & column/field names (zero live NullPool reflection)
    best_conn = None
    best_score = 0

    for conn in connections:
        try:
            tables, columns = _get_catalog_table_and_column_names(conn, db)
            score = 0
            for t in tables:
                t_spaced = t.replace("_", " ")
                if t in q_lower or t_spaced in q_lower:
                    score += 3
                elif t.endswith("s") and len(t) > 3 and (
                    t[:-1] in q_lower or t_spaced[:-1] in q_lower
                ):
                    score += 2
                else:
                    t_parts = {p for p in t.split("_") if len(p) > 2}
                    score += len(t_parts & q_tokens)
            for c in columns:
                c_spaced = c.replace("_", " ")
                if len(c) > 2 and (c in q_lower or c_spaced in q_lower):
                    score += 1
            if score > best_score:
                best_score = score
                best_conn = conn
        except Exception:
            continue

    if best_conn and best_score > 0:
        return best_conn

    # 3. Prefer prior active database if valid for tenant (Anaphora continuity)
    if fallback_database_id:
        prior_conn = next((c for c in connections if c.id == fallback_database_id), None)
        if prior_conn:
            return prior_conn

    return connections[0]


def classify_query_route(
    query: str,
    tenant_id: int,
    db: Session,
    source_preference: Optional[str] = "auto",
    explicit_database_id: Optional[int] = None,
    prior_database_id: Optional[int] = None,
    structured_context: Optional[Dict[str, Any]] = None,
    deep_analysis: bool = False,
    current_user: Any = None,
    allow_llm_fallback: bool = True,
    allowed_database_ids: Optional[List[int]] = None,
) -> QueryRouteDecision:
    """
    Classifies whether the user query should route to Conversational (platform help/greetings),
    RAG (document search), SQL (relational database), or Hybrid retrieval.
    """
    if (
        prior_database_id is None
        and isinstance(structured_context, dict)
        and structured_context.get("database_id") is not None
    ):
        try:
            prior_database_id = int(structured_context["database_id"])
        except (TypeError, ValueError):
            pass

    # 1. User manual override
    if source_preference == "conversational":
        return _finalize_route_decision(
            QueryRouteDecision("conversational", 1.0, "Manual user preference: Conversational"),
            deep_analysis=deep_analysis,
        )

    if source_preference == "documents":
        return _finalize_route_decision(
            QueryRouteDecision("rag", 1.0, "Manual user preference: Documents (RAG)"),
            deep_analysis=deep_analysis,
        )

    sticky_rag_mode = (
        source_preference == "auto"
        and explicit_database_id is None
        and isinstance(structured_context, dict)
        and structured_context.get("source_mode") == "rag"
    )

    if source_preference == "database":
        db_conn = None
        accessible_conns = _get_router_accessible_databases(
            db, current_user, tenant_id, allowed_database_ids=allowed_database_ids
        )
        if explicit_database_id:
            db_conn = next((c for c in accessible_conns if c.id == explicit_database_id), None)
        if not db_conn:
            db_conn = auto_select_database(
                query,
                tenant_id,
                db,
                fallback_database_id=prior_database_id,
                current_user=current_user,
                allowed_database_ids=allowed_database_ids,
            )
        return _finalize_route_decision(
            QueryRouteDecision(
                "sql", 1.0, "Manual user preference: Database (SQL)",
                database_id=db_conn.id if db_conn else None
            ),
            deep_analysis=deep_analysis,
        )

    # 2. Fast Conversational Heuristics (Greetings & Platform Help)
    q_lower = query.lower().strip()
    greeting_match = GREETING_REGEX.match(q_lower)
    is_greeting = bool(greeting_match)
    if is_greeting:
        q_without_greeting = q_lower[greeting_match.end():].strip()
        if q_without_greeting:
            q_lower = q_without_greeting
            is_greeting_only = False
        else:
            is_greeting_only = True
    else:
        is_greeting_only = False
    is_platform_help = bool(PLATFORM_HELP_REGEX.search(q_lower))
    conv_score = sum(1 for kw in CONVERSATIONAL_KEYWORDS if re.search(r'\b' + re.escape(kw) + r'\b', q_lower))
    sql_score = sum(1 for kw in SQL_KEYWORDS if re.search(r'\b' + re.escape(kw) + r'\b', q_lower))
    rag_score = sum(1 for kw in RAG_KEYWORDS if re.search(r'\b' + re.escape(kw) + r'\b', q_lower))
    is_policy_rule_query = bool(POLICY_RULE_REGEX.search(q_lower))
    if is_policy_rule_query:
        rag_score += 3

    # Check for operational data queries (requesting specific calculations, metrics, or table data rows)
    has_raw_count_or_agg = bool(re.search(
        r'\b(how\s+many|count|sum|avg|average|min|maximum|max\s+(?:of|is|across|in|from)|'
        r'total\s+(?:sales|revenue|users|orders|count|records|amount|refunds|payments|mrr|billed|paid|overtime)|'
        r'how\s+much\s+(?:was|is|revenue|billed|refunded|paid|spent|earned|in\b)|'
        r'what\s+(?:was|is)\b.*\b(?:revenue|sales|mrr|arr|total\s+paid|billed|refunds?)\b|'
        r'top\s+\d+|bottom\s+\d+|select\s+.+\s+from|from\s+the\s+table|show\s+me\s+the\s+(?:top|all|table)|'
        r'list\s+(?:all|how\s+many)\s+\w+|'
        r'break\s+(?:(?:that|it|this|them)\s+)?down\s+by|break\s+down(?:\s+(?:that|it|this|them|[\w-]+)){0,5}\s+by|breakdown\s+by|group(?:ed)?\s+by|split\s+(?:(?:that|it|this|them)\s+)?by|'
        r'in\s+the\s+database|logged\s+in\b)\b',
        q_lower
    ))
    is_normative_time_question = bool(re.search(
        r'\b(?:within\s+how\s+many|how\s+many\s+(?:business\s+)?(?:days|hours|weeks|months)\b.*\b(?:before|under|must|to\s+appeal|processed|excluded|inspected))\b',
        q_lower
    ))
    has_operational_data_intent = has_raw_count_or_agg and not is_normative_time_question

    # If platform help (e.g. "How do I connect a PostgreSQL database?", "How do I upload a document?", "What can you do?")
    # and no operational calculation is requested, route immediately to conversational
    if is_platform_help and not has_operational_data_intent:
        return _finalize_route_decision(
            QueryRouteDecision("conversational", 0.95, "Conversational intent matched (platform capability help)."),
            deep_analysis=deep_analysis,
        )

    # If greeting-only (e.g. "Hello", "Hi there") and no explicit operational calculation, route immediately to conversational
    if is_greeting_only and not has_operational_data_intent:
        return _finalize_route_decision(
            QueryRouteDecision("conversational", 0.95, "Conversational intent matched (greeting)."),
            deep_analysis=deep_analysis,
        )

    if conv_score >= 2 and not has_operational_data_intent:
        return _finalize_route_decision(
            QueryRouteDecision("conversational", 0.90, "Conversational intent matched (platform capability inquiry)."),
            deep_analysis=deep_analysis,
        )

    # 2.5 Multi-Turn Anaphora & Context Continuity (R2)
    # If the user is in an active database conversation turn and follows up with anaphoric
    # references or filter/drilldown keywords without explicit document keywords, maintain SQL route.
    explicit_source_reference = bool(re.search(
        r"\b(postgresql|postgres|pgsql|mysql|mariadb|mongodb|mongo|sqlite|collection)\b",
        q_lower
    ))
    if prior_database_id and not (is_greeting_only or is_platform_help) and not explicit_source_reference:
        explicit_doc_terms = (
            "document", "documents", "doc", "docs", "pdf", "file", "contract",
            "manual", "handbook", "policy", "policies", "sla", "playbook", "sop",
            "faq", "guideline", "guidelines", "agreement", "report", "rules",
        )
        has_explicit_doc_keyword = any(
            re.search(rf"\b{re.escape(k)}\b", q_lower) for k in explicit_doc_terms
        )
        if not has_explicit_doc_keyword and not is_policy_rule_query:
            if ANAPHORA_PATTERNS.search(q_lower) or (sql_score >= 1 and rag_score <= 1):
                accessible_conns = _get_router_accessible_databases(
                    db, current_user, tenant_id, allowed_database_ids=allowed_database_ids
                )
                prior_conn = next((c for c in accessible_conns if c.id == prior_database_id), None)
                if prior_conn:
                    return _finalize_route_decision(
                        QueryRouteDecision(
                            "sql", 0.90,
                            f"Anaphoric follow-up resolving to prior active database '{prior_conn.name}'",
                            database_id=prior_conn.id
                        ),
                        deep_analysis=deep_analysis,
                    )

    # Check available tenant assets
    doc_count = db.query(models.Document).filter(
        models.Document.tenant_id == tenant_id,
        models.Document.status == "Completed",
        models.Document.is_deleted == False,  # noqa: E712
    ).count()

    db_connections = _get_router_accessible_databases(
        db, current_user, tenant_id, allowed_database_ids=allowed_database_ids
    )

    # If neither exists: route to conversational to avoid "no chunks found" dead-end
    if doc_count == 0 and len(db_connections) == 0:
        return _finalize_route_decision(
            QueryRouteDecision("conversational", 0.95, "No documents or databases configured for tenant; routing to platform assistant."),
            deep_analysis=deep_analysis,
        )

    # If tenant has only docs and no DBs
    if doc_count > 0 and len(db_connections) == 0:
        if is_greeting_only or is_platform_help or conv_score >= 1:
            return _finalize_route_decision(
                QueryRouteDecision("conversational", 0.95, "Conversational intent matched."),
                deep_analysis=deep_analysis,
            )
        return _finalize_route_decision(
            QueryRouteDecision("rag", 0.95, "Tenant has only indexed documents available."),
            deep_analysis=deep_analysis,
        )

    explicit_matches = find_explicit_database_matches(query, db_connections)
    if len(explicit_matches) > 1:
        return _finalize_route_decision(
            QueryRouteDecision(
                "hybrid",
                0.95,
                "Multiple explicit database sources require source-specific execution",
                database_id=None,
                execution_mode="agentic_react",
            ),
            deep_analysis=deep_analysis,
        )

    cached_catalog_by_id: Dict[int, Tuple[Set[str], Set[str]]] = {}
    if len(db_connections) > 1:
        table_freq: Dict[str, int] = {}
        for conn in db_connections:
            try:
                t_set, c_set = _get_catalog_table_and_column_names(conn, db)
            except Exception:
                t_set, c_set = set(), set()
            cached_catalog_by_id[conn.id] = (t_set, c_set)
            for tbl in t_set:
                table_freq[tbl] = table_freq.get(tbl, 0) + 1
        catalog_matched_dbs = [
            conn
            for conn in db_connections
            if any(
                re.search(rf"\b{re.escape(t)}\b", q_lower)
                for t in cached_catalog_by_id.get(conn.id, (set(), set()))[0]
                if table_freq.get(t, 0) == 1 and len(t) > 2
            )
        ]
        if len(catalog_matched_dbs) > 1:
            return _finalize_route_decision(
                QueryRouteDecision(
                    "hybrid",
                    0.95,
                    "Multiple database catalogs matched in query",
                    database_id=None,
                    execution_mode="agentic_react",
                ),
                deep_analysis=deep_analysis,
            )

    selected_db = auto_select_database(
        query,
        tenant_id,
        db,
        fallback_database_id=prior_database_id,
        current_user=current_user,
        allowed_database_ids=allowed_database_ids,
    )
    catalog_exact_table_hit = False
    if selected_db:
        try:
            catalog_entry = cached_catalog_by_id.get(selected_db.id)
            if catalog_entry is None:
                catalog_entry = _get_catalog_table_and_column_names(selected_db, db)
            tables, columns = catalog_entry
            catalog_col_hit = False
            for table in tables:
                t_pat = re.escape(table).replace(r"\_", r"[_\s]+")
                if re.search(rf"\b{t_pat}\b", q_lower):
                    sql_score += 2
                    catalog_exact_table_hit = True
                elif table.endswith("s") and len(table) > 3:
                    sing_pat = re.escape(table[:-1]).replace(r"\_", r"[_\s]+")
                    if re.search(rf"\b{sing_pat}\b", q_lower):
                        sql_score += 1
                        catalog_col_hit = True
            for col in columns:
                if len(col) > 2:
                    c_pat = re.escape(col).replace(r"\_", r"[_\s]+")
                    if re.search(rf"\b{c_pat}\b", q_lower):
                        catalog_col_hit = True
                        break
            if not is_normative_time_question and (catalog_exact_table_hit or catalog_col_hit):
                has_agg_cue = bool(re.search(
                    r"\b(total|how\s+many|how\s+much|count|sum|avg|average|min|max|maximum|"
                    r"against|logged\s+in|list\s+all|actual|"
                    r"break\s+(?:(?:that|it|this|them)\s+)?down(?:\s+by)?|breakdown\s+by|group(?:ed)?\s+by|split\s+(?:(?:that|it|this|them)\s+)?by)\b",
                    q_lower,
                ))
                has_which_table_cue = catalog_exact_table_hit and bool(re.search(r"\bwhich\b", q_lower))
                if (has_agg_cue or has_which_table_cue) and not is_policy_rule_query:
                    has_operational_data_intent = True
                elif has_agg_cue and re.search(r"\b(total|how\s+many|against|in\s+the\s+database)\b", q_lower):
                    has_operational_data_intent = True
        except Exception:
            pass

    has_document_intent = rag_score > 0 or is_policy_rule_query or any(
        marker in q_lower
        for marker in (
            "policy", "manual", "document", "according to", "based on",
            "playbook", "sop", "agreement", "rate table", "reimbursement schedule",
            "sla policy", "transit sla", "qualify for", "prior auth",
            "penalty tier", "approval limits",
        )
    )
    if (
        selected_db
        and catalog_exact_table_hit
        and has_document_intent
        and not is_policy_rule_query
        and not is_normative_time_question
    ):
        has_operational_data_intent = True

    # If tenant has only DBs and no docs
    if len(db_connections) > 0 and doc_count == 0:
        if is_greeting_only or is_platform_help or conv_score >= 1:
            return _finalize_route_decision(
                QueryRouteDecision("conversational", 0.95, "Conversational intent matched."),
                deep_analysis=deep_analysis,
            )
        if sticky_rag_mode and sql_score == 0 and not has_operational_data_intent:
            return _finalize_route_decision(
                QueryRouteDecision("rag", 0.78, "Continuing structured context mode: Documents (RAG)"),
                deep_analysis=deep_analysis,
            )
        if selected_db and has_operational_data_intent and has_document_intent:
            return _finalize_route_decision(
                QueryRouteDecision(
                    "hybrid", 0.92,
                    "Deterministic mixed data and document intent",
                    database_id=selected_db.id,
                    execution_mode="agentic_react",
                ),
                deep_analysis=deep_analysis,
            )
        return _finalize_route_decision(
            QueryRouteDecision(
                "sql", 0.95, "Tenant has only connected databases available.",
                database_id=selected_db.id if selected_db else None
            ),
            deep_analysis=deep_analysis,
        )

    # Causal "why" / root-cause escalation when tenant has both docs and DBs
    if doc_count > 0 and len(db_connections) > 0:
        has_causal_why = bool(CAUSAL_WHY_REGEX.search(q_lower))
        has_causal_metric = bool(CAUSAL_METRIC_REGEX.search(q_lower))
        has_causal_doc_or_disruption = bool(CAUSAL_DOC_DISRUPTION_REGEX.search(q_lower)) or has_document_intent
        if has_causal_why and has_causal_metric and has_causal_doc_or_disruption:
            return _finalize_route_decision(
                QueryRouteDecision(
                    "hybrid",
                    0.93,
                    "Causal root-cause query spanning operational metrics and documents",
                    database_id=selected_db.id if selected_db else None,
                    execution_mode="agentic_react",
                ),
                deep_analysis=deep_analysis,
            )

    # Provider-independent routing guardrails. A provider outage must not turn
    # an operational database question into a document-only search.
    if selected_db and has_operational_data_intent and has_document_intent:
        return _finalize_route_decision(
            QueryRouteDecision(
                "hybrid", 0.92,
                "Deterministic mixed data and document intent",
                database_id=selected_db.id,
                execution_mode="agentic_react",
            ),
            deep_analysis=deep_analysis,
        )

    if selected_db and has_operational_data_intent and not has_document_intent:
        return _finalize_route_decision(
            QueryRouteDecision(
                "sql", 0.92,
                "Deterministic operational database intent",
                database_id=selected_db.id
            ),
            deep_analysis=deep_analysis,
        )

    if is_policy_rule_query and not has_operational_data_intent:
        return _finalize_route_decision(
            QueryRouteDecision("rag", 0.90, "Policy rule query matched (RAG)"),
            deep_analysis=deep_analysis,
        )

    # Preserve RAG continuity on anaphoric follow-ups ("that credit again", "it", "that policy")
    # unless the user explicitly asks for SQL/aggregation/table operations.
    if sticky_rag_mode and not is_platform_help and not is_greeting_only:
        q_low = (query or "").lower()
        has_anaphora = bool(
            re.search(
                r"\b(?:that|those|it|this|again|same|the\s+credit|that\s+policy|that\s+tier|earlier)\b",
                q_low,
            )
        )
        has_explicit_sql_cmd = bool(
            re.search(
                r"\b(?:how\s+many|count\b|sum\b|group\s+by|break\s+down|filter\s+to|list\s+all|top\s+\d+|query\s+the|select\b|switch\s+to)\b",
                q_low,
            )
        )
        if has_anaphora and not has_explicit_sql_cmd and not find_explicit_database_matches(query, db_connections):
            return _finalize_route_decision(
                QueryRouteDecision("rag", 0.86, "Continuing RAG context on anaphoric follow-up"),
                deep_analysis=deep_analysis,
            )

    if sql_score >= 2 and (rag_score == 0 or sql_score >= rag_score * 2):
        return _finalize_route_decision(
            QueryRouteDecision("sql", 0.85, f"SQL heuristic matched (score: {sql_score}, rag: {rag_score})", database_id=selected_db.id if selected_db else None),
            deep_analysis=deep_analysis,
        )

    if rag_score >= 2 and (sql_score == 0 or rag_score >= sql_score * 2):
        return _finalize_route_decision(
            QueryRouteDecision("rag", 0.85, f"RAG heuristic matched (score: {rag_score}, sql: {sql_score})"),
            deep_analysis=deep_analysis,
        )

    if sticky_rag_mode and sql_score == 0 and not has_operational_data_intent and not is_platform_help and not is_greeting_only:
        return _finalize_route_decision(
            QueryRouteDecision("rag", 0.78, "Continuing structured context mode: Documents (RAG)"),
            deep_analysis=deep_analysis,
        )

    # 3. LLM Intent Classifier Fallback
    has_llm_env = any(
        os.getenv(k)
        for k in (
            "GEMINI_API_KEY",
            "GEMINI_API_KEYS",
            "GROQ_API_KEY",
            "GROQ_API_KEYS",
            "CLOUDFLARE_AI_API_TOKEN",
            "CF_API_TOKEN",
            "OPENROUTER_API_KEY",
            "SAMBANOVA_API_KEY",
            "MISTRAL_API_KEY",
            "OPENAI_API_KEY",
        )
    ) or bool(os.getenv("AZURE_OPENAI_API_KEY") and os.getenv("AZURE_OPENAI_ENDPOINT"))
    if not has_llm_env:
        try:
            q_cred = db.query(models.TenantLLMProvider.id).filter(
                models.TenantLLMProvider.tenant_id == tenant_id,
                models.TenantLLMProvider.enabled == True,  # noqa: E712
            )
            if current_user is not None and getattr(current_user, "id", None) is not None:
                from sqlalchemy import or_
                q_cred = q_cred.filter(
                    or_(
                        models.TenantLLMProvider.user_id.is_(None),
                        models.TenantLLMProvider.user_id == int(current_user.id),
                    )
                )
            else:
                q_cred = q_cred.filter(models.TenantLLMProvider.user_id.is_(None))
            has_llm_env = q_cred.first() is not None
        except Exception:
            pass
    if allow_llm_fallback and has_llm_env:
        try:
            import hashlib
            import json as _json
            from services.llm_cache_service import llm_cache
            from services.llm_metrics import llm_metrics

            allowed_fp = (
                ",".join(str(x) for x in sorted(allowed_database_ids))
                if allowed_database_ids is not None
                else "all"
            )
            ctx_fp = "none"
            if isinstance(structured_context, dict) and structured_context:
                ctx_digest = hashlib.sha256(
                    _json.dumps(structured_context, sort_keys=True, default=str).encode("utf-8")
                ).hexdigest()[:12]
                ctx_fp = ctx_digest
            schema_fp = (
                f"db:{selected_db.id if selected_db else 'none'}"
                f":allowed:{allowed_fp}"
                f":docs:{doc_count}"
                f":prior:{prior_database_id if prior_database_id is not None else 'none'}"
                f":ctx:{ctx_fp}"
            )
            cached_decision = llm_cache.get_route_decision(tenant_id, schema_fp, query)
            if cached_decision:
                llm_metrics.record_cache_hit("intent_routing")
                raw_decision = cached_decision
            else:
                llm_metrics.record_cache_miss("intent_routing")
                prompt = (
                    "You are an intent classification engine for a hybrid SaaS platform.\n"
                    "Determine whether the user query is best answered by:\n"
                    "- 'CONVERSATIONAL': greetings, general platform help, capabilities of DataSpeakAI (how to connect databases, upload documents, ERD visualizer, widget customization, security), or general conversation.\n"
                    "- 'SQL': querying structured relational database tables (numerical aggregates, filters, transactional records, counting, lists of users/orders/products).\n"
                    "- 'RAG': searching unstructured knowledge base documents (PDFs, policies, explanations, summaries, text passages, contracts, reports).\n"
                    "- 'HYBRID': requiring both structured SQL data and document context.\n\n"
                    f"User Query: {query}\n\n"
                    "Respond with EXACTLY one word: 'CONVERSATIONAL', 'SQL', 'RAG', or 'HYBRID'."
                )
                raw_decision = ""
                from services.llm_generation_service import llm_gateway
                raw = llm_gateway.generate_sync(
                    prompt=prompt,
                    tenant_id=tenant_id,
                    purpose="intent_classification",
                    user=current_user,
                )
                if raw and not raw.startswith("Sorry, all AI providers"):
                    raw_decision = raw.strip().upper()
                    for label in ("CONVERSATIONAL", "SQL", "RAG", "HYBRID"):
                        if label in raw_decision:
                            llm_cache.set_route_decision(tenant_id, schema_fp, query, label)
                            break

            if "CONVERSATIONAL" in raw_decision:
                return _finalize_route_decision(
                    QueryRouteDecision("conversational", 0.9, "LLM classifier routed to Conversational"),
                    deep_analysis=deep_analysis,
                )
            elif "SQL" in raw_decision:
                return _finalize_route_decision(
                    QueryRouteDecision("sql", 0.9, "LLM classifier routed to SQL", database_id=selected_db.id if selected_db else None),
                    deep_analysis=deep_analysis,
                )
            elif "RAG" in raw_decision:
                return _finalize_route_decision(
                    QueryRouteDecision("rag", 0.9, "LLM classifier routed to RAG"),
                    deep_analysis=deep_analysis,
                )
            elif "HYBRID" in raw_decision:
                return _finalize_route_decision(
                    QueryRouteDecision(
                        "hybrid", 0.85, "LLM classifier routed to Hybrid",
                        database_id=selected_db.id if selected_db else None,
                        execution_mode="agentic_react",
                    ),
                    deep_analysis=deep_analysis,
                )
        except Exception as e:
            print(f"LLM classifier exception: {e}")

    # Default fallback based on highest score or honest low-confidence fallback
    if (is_platform_help or is_greeting_only or (conv_score > 0 and conv_score >= sql_score and conv_score >= rag_score)) and not has_operational_data_intent:
        return _finalize_route_decision(
            QueryRouteDecision("conversational", 0.85, "Heuristic matched Conversational intent"),
            deep_analysis=deep_analysis,
        )
    if sql_score > rag_score:
        return _finalize_route_decision(
            QueryRouteDecision("sql", 0.7, "Heuristic majority to SQL", database_id=selected_db.id if selected_db else None),
            deep_analysis=deep_analysis,
        )
    if rag_score > sql_score:
        return _finalize_route_decision(
            QueryRouteDecision("rag", 0.7, "Heuristic majority to RAG"),
            deep_analysis=deep_analysis,
        )
    # Tie (including 0 == 0): only escalate to hybrid when operational data intent is also present
    if doc_count > 0 and len(db_connections) > 0 and sql_score > 0 and rag_score > 0 and has_operational_data_intent:
        return _finalize_route_decision(
            QueryRouteDecision(
                "hybrid",
                0.55,
                f"Equal SQL/RAG heuristic scores ({sql_score} == {rag_score}); escalating to Hybrid",
                database_id=selected_db.id if selected_db else None,
                execution_mode="agentic_react",
            ),
            deep_analysis=deep_analysis,
        )
    if rag_score >= sql_score and rag_score > 0 and doc_count > 0:
        return _finalize_route_decision(
            QueryRouteDecision("rag", 0.65, "Heuristic tie/lean to RAG"),
            deep_analysis=deep_analysis,
        )
    return _finalize_route_decision(
        QueryRouteDecision(
            "rag" if doc_count > 0 else "conversational",
            0.4,
            "Low-confidence fallback (no decisive routing signal)",
        ),
        deep_analysis=deep_analysis,
    )
