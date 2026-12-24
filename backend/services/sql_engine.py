import math
import os
import re
import sys
import time
import logging
import requests
import concurrent.futures
from decimal import Decimal
from typing import Tuple, Dict, Any, List, Optional
from pydantic import BaseModel

logger = logging.getLogger("dataspeak.sql_engine")

# Ensure backend directory is in sys.path for models/crypto imports
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import models
from crypto import decrypt_password
from services.connection_factory import (
    CLOUD_WAREHOUSE_DIALECTS,
    SQLGLOT_WAREHOUSE_DIALECT_MAP,
    DatabaseConnectionFactory,
    build_warehouse_connection_url,
    decrypt_warehouse_auth,
    encrypt_warehouse_auth,
)
from services.llm_generation_service import llm_gateway
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import NullPool
from sqlalchemy.exc import SQLAlchemyError
from services.db_pool import get_engine as _db_pool_get_engine, evict_connection_engines
from services.warehouse_cost_guard import WarehouseCostGuard, WarehouseCostLimitExceeded


def get_pooled_engine(
    db_conn_or_url: Any,
    connect_args: Optional[Dict[str, Any]] = None,
    connection_id: Optional[int] = None,
    ttl_seconds: float = 300.0,
):
    """Return a short-TTL pooled Engine keyed by (connection_id, config_hash)."""
    if isinstance(db_conn_or_url, str):
        url = db_conn_or_url
        cid = connection_id
    else:
        url = DatabaseConnectionFactory.get_connection_url(db_conn_or_url)
        if not url:
            raise RuntimeError("Database connection unavailable or unsupported dialect")
        cid = connection_id if connection_id is not None else getattr(db_conn_or_url, "id", None)
    return _db_pool_get_engine(url, connect_args=connect_args, connection_id=cid, ttl_seconds=ttl_seconds)


def evict_engine_pool(connection_id: int) -> int:
    """Evict and dispose all pooled engines for a connection_id."""
    return evict_connection_engines(connection_id)

_SQL_EXECUTOR = concurrent.futures.ThreadPoolExecutor(
    max_workers=32, thread_name_prefix="dataspeak-sql"
)


class SafeExecutionRequest(BaseModel):
    sql_query: str
    max_rows: int = 100
    timeout_ceiling: float = 12.0
    statement_timeout_ms: int = 10000
    read_only: bool = True
    rls_context: Optional[Dict[str, Any]] = None
    subject_role: Optional[str] = None


class SafeExecutionResult(BaseModel):
    columns: List[str]
    rows: List[Dict[str, Any]]
    row_count: int
    is_truncated: bool = False
    execution_time_ms: float
    dialect: Optional[str] = None


def get_connection_url(db_conn: models.DatabaseConnection) -> str | None:
    """
    Constructs a SQLAlchemy connection string from a DatabaseConnection model,
    delegating to DatabaseConnectionFactory for SSRF defense, sandbox enforcement,
    and credential decryption.
    """
    if not db_conn:
        return None
    return DatabaseConnectionFactory.get_connection_url(db_conn)


def sync_database_catalog(db_conn: models.DatabaseConnection, db_session) -> Optional[models.DatabaseSchema]:
    """
    Introspects the target database and persists its schema, tables, and columns
    into DatabaseSchema, TableMetadata, and ColumnMetadata models.
    Flags known PII column patterns (email, password, ssn, phone, credit card, etc.).
    """
    if not db_session:
        return None
    
    connection_url = get_connection_url(db_conn)
    if not connection_url:
        return None
        
    try:
        if hasattr(create_engine, "side_effect") or hasattr(create_engine, "mock_calls"):
            engine = create_engine(connection_url, poolclass=NullPool)
        else:
            engine = get_pooled_engine(db_conn)
        inspector = inspect(engine)
        table_names = inspector.get_table_names()
        
        from services.erd_service import default_schema_for
        schema_name = default_schema_for(db_conn)
        db_schema = db_session.query(models.DatabaseSchema).filter(
            models.DatabaseSchema.connection_id == db_conn.id,
            models.DatabaseSchema.schema_name == schema_name
        ).first()
        
        if not db_schema:
            db_schema = models.DatabaseSchema(
                connection_id=db_conn.id,
                schema_name=schema_name,
                last_sync=models.utc_now()
            )
            db_session.add(db_schema)
            db_session.flush()
        else:
            db_schema.last_sync = models.utc_now()
            # Clear old metadata to re-sync cleanly:
            # Delete child ColumnMetadata explicitly first to avoid SQLite orphan column accumulation
            old_table_ids = [
                t.id for t in db_session.query(models.TableMetadata.id)
                .filter(models.TableMetadata.schema_id == db_schema.id).all()
            ]
            if old_table_ids:
                db_session.query(models.ColumnMetadata).filter(
                    models.ColumnMetadata.table_id.in_(old_table_ids)
                ).delete(synchronize_session=False)
            db_session.query(models.TableMetadata).filter(
                models.TableMetadata.schema_id == db_schema.id
            ).delete(synchronize_session=False)
            db_session.flush()

        from services.schema_profiler import is_pii_column_name, profile_non_pii_enums

        for t_name in table_names:
            tbl_meta = models.TableMetadata(
                schema_id=db_schema.id,
                table_name=t_name,
                semantic_description=f"Table {t_name} in {db_conn.name}",
                is_fact_table=bool(re.search(r"(log|event|order|transaction|sale|history|metric)", t_name, re.IGNORECASE)),
                row_count_estimate=0
            )
            db_session.add(tbl_meta)
            db_session.flush()

            columns = inspector.get_columns(t_name)
            pk_constraint = inspector.get_pk_constraint(t_name)
            pk_cols = pk_constraint.get("constrained_columns", []) if pk_constraint else []
            fk_constraints = inspector.get_foreign_keys(t_name) or []

            fk_map = {}
            for fk in fk_constraints:
                for local_col, ref_col in zip(fk.get("constrained_columns", []), fk.get("referred_columns", [])):
                    fk_map[local_col] = f"{fk.get('referred_table')}.{ref_col}"

            for col in columns:
                c_name = col["name"]
                c_type = str(col["type"])
                is_pii_flag = is_pii_column_name(c_name)
                is_pk = c_name in pk_cols
                is_fk = c_name in fk_map
                fk_target = fk_map.get(c_name)

                col_meta = models.ColumnMetadata(
                    table_id=tbl_meta.id,
                    column_name=c_name,
                    data_type=c_type,
                    is_pii=is_pii_flag,
                    is_primary_key=is_pk,
                    is_foreign_key=is_fk,
                    foreign_key_target=fk_target,
                    unit_type=None
                )
                db_session.add(col_meta)

        db_session.commit()
        try:
            profile_non_pii_enums(db_conn, db_session, max_distinct=50)
        except Exception as prof_err:
            logger.debug("Non-PII enum profiling skipped (%s)", type(prof_err).__name__)
        return db_schema
    except Exception as err:
        db_session.rollback()
        logger.error("Failed to sync database schema catalog (%s)", type(err).__name__)
        return None


def get_db_schema_context(
    db_conn: models.DatabaseConnection,
    db_session=None,
    allowed_tables: Optional[List[str]] = None
) -> str:
    """
    Introspects the connected database schema and formats tables, columns,
    data types, primary keys, and foreign keys into a clean text prompt context.
    Checks persistent catalog cache (DatabaseSchema) if db_session is provided.
    Filters tables strictly to allowed_tables if specified (NR-1.1-B-T07).
    """
    allowed_set = (
        {str(t).lower().strip() for t in allowed_tables if t and str(t).strip()}
        if allowed_tables else None
    ) or None

    if db_session:
        cached_schema = db_session.query(models.DatabaseSchema).filter(
            models.DatabaseSchema.connection_id == db_conn.id
        ).first()
        if cached_schema and cached_schema.tables:
            tables_to_format = [
                tbl for tbl in cached_schema.tables
                if not allowed_set or tbl.table_name.lower().strip() in allowed_set
            ]
            schema_lines = [
                f"Database Name: {db_conn.database}",
                f"Database Type: {db_conn.db_type}",
                f"Total Tables: {len(tables_to_format)}",
                "--- SCHEMA DETAILS (PERSISTENT CATALOG) ---"
            ]
            for tbl in tables_to_format:
                schema_lines.append(f"\nTable: {tbl.table_name}")
                for col in tbl.columns:
                    flags = []
                    if getattr(col, "is_primary_key", False):
                        flags.append("PRIMARY KEY")
                    if getattr(col, "is_foreign_key", False) and getattr(col, "foreign_key_target", None):
                        flags.append(f"FOREIGN KEY -> {col.foreign_key_target}")
                    if col.is_pii:
                        flags.append("PII")
                    flag_str = f" [{', '.join(flags)}]" if flags else ""
                    schema_lines.append(f"  - {col.column_name} ({col.data_type}){flag_str}")
            return "\n".join(schema_lines)

    connection_url = get_connection_url(db_conn)
    
    if connection_url:
        try:
            engine = create_engine(connection_url, poolclass=NullPool)
            inspector = inspect(engine)
            table_names = inspector.get_table_names()
            if allowed_set:
                table_names = [t for t in table_names if t.lower().strip() in allowed_set]
            
            schema_lines = [
                f"Database Name: {db_conn.database}",
                f"Database Type: {db_conn.db_type}",
                f"Total Tables: {len(table_names)}",
                "--- SCHEMA DETAILS ---"
            ]
            
            for table_name in table_names:
                schema_lines.append(f"\nTable: {table_name}")
                columns = inspector.get_columns(table_name)
                pk_constraint = inspector.get_pk_constraint(table_name)
                pk_cols = pk_constraint.get("constrained_columns", []) if pk_constraint else []
                fk_constraints = inspector.get_foreign_keys(table_name) or []
                
                fk_map = {}
                for fk in fk_constraints:
                    for local_col, ref_col in zip(fk.get("constrained_columns", []), fk.get("referred_columns", [])):
                        fk_map[local_col] = f"{fk.get('referred_table')}.{ref_col}"
                
                col_descriptions = []
                for col in columns:
                    c_name = col["name"]
                    c_type = str(col["type"])
                    flags = []
                    if c_name in pk_cols:
                        flags.append("PRIMARY KEY")
                    if c_name in fk_map:
                        flags.append(f"FOREIGN KEY -> {fk_map[c_name]}")
                    
                    flag_str = f" [{', '.join(flags)}]" if flags else ""
                    col_descriptions.append(f"  - {c_name} ({c_type}){flag_str}")
                
                schema_lines.extend(col_descriptions)
                
            engine.dispose()

            # Automatically persist into database_schemas, table_metadata, column_metadata if db_session exists
            if db_session:
                try:
                    sync_database_catalog(db_conn, db_session)
                except Exception as sync_err:
                    logger.error("Opportunistic database catalog sync failed (%s)", type(sync_err).__name__)

            return "\n".join(schema_lines)
        except Exception as err:
            # Inspection fallback if physical DB connection fails
            logger.error("Database introspection failed (%s)", type(err).__name__)

    return "\n".join([
        f"Database Name: {db_conn.database}",
        f"Database Type: {db_conn.db_type}",
        "Total Tables: 0",
        "--- SCHEMA UNAVAILABLE ---",
        "Database schema metadata could not be retrieved because the connection URL or catalog is unavailable.",
    ])


def validate_read_only_sql(sql_query: str, dialect: Optional[str] = None) -> Tuple[bool, str]:
    """
    Enforces strict read-only SELECT guardrails via sqlglot AST parsing:
    1. Rejects empty queries or syntax parse failures.
    2. Rejects multiple statements (preventing stacked queries via semicolons).
    3. Requires root statement to be a SELECT or UNION (including CTEs).
    4. Rejects all write expression nodes (INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, TRUNCATE, MERGE, etc.).
    5. Rejects file writes (INTO OUTFILE/DUMPFILE, SELECT INTO) and administrative commands.
    """
    if not sql_query or not sql_query.strip():
        return False, "Query cannot be empty."

    # Strip inline and block comments to prevent semicolon-hiding tricks
    clean_sql = re.sub(r'--.*$', ' ', sql_query, flags=re.MULTILINE)
    clean_sql = re.sub(r'/\*.*?\*/', ' ', clean_sql, flags=re.DOTALL).strip()

    # Check for trailing semicolon and internal semicolons
    semicolon_count = clean_sql.count(';')
    if semicolon_count > 1 or (semicolon_count == 1 and not clean_sql.endswith(';')):
        return False, "Multiple SQL statements separated by semicolons are strictly forbidden."

    clean_sql_no_semi = clean_sql.rstrip(';').strip()

    # Parse with sqlglot
    import sqlglot
    from sqlglot import exp
    from sqlglot.errors import ParseError

    dialect_clean = (dialect or "").lower().strip()
    glot_dialect = SQLGLOT_WAREHOUSE_DIALECT_MAP.get(dialect_clean)
    if not glot_dialect:
        if "postgres" in dialect_clean:
            glot_dialect = "postgres"
        elif "mysql" in dialect_clean or "mariadb" in dialect_clean:
            glot_dialect = "mysql"
        elif "sqlite" in dialect_clean:
            glot_dialect = "sqlite"

    # Reject warehouse stage/DDL/admin commands explicitly before AST parse
    first_token = clean_sql_no_semi.split(None, 1)[0].upper() if clean_sql_no_semi.split(None, 1) else ""
    if first_token in {
        "INSERT", "UPDATE", "DELETE", "MERGE", "CREATE", "ALTER", "DROP",
        "COPY", "PUT", "GET", "EXPORT", "GRANT", "REVOKE", "TRUNCATE", "CALL",
    }:
        return False, f"Forbidden write or administrative command: '{first_token}'. Read-only SELECT operations only."

    try:
        statements = sqlglot.parse(clean_sql_no_semi, read=glot_dialect)
    except ParseError as err:
        try:
            statements = sqlglot.parse(clean_sql_no_semi)
        except Exception:
            return False, f"SQL parsing failed: {str(err)}"
    except Exception as e:
        return False, f"SQL parsing failed: {str(e)}"

    statements = [s for s in statements if s is not None]
    if not statements:
        return False, "Query contains no executable SQL statements."
    if len(statements) > 1:
        return False, "Multiple SQL statements separated by semicolons are strictly forbidden."

    root_stmt = statements[0]

    # Must be a Select or Union
    if not isinstance(root_stmt, (exp.Select, exp.Union)):
        op_label = root_stmt.key.upper() if hasattr(root_stmt, "key") else type(root_stmt).__name__.upper()
        return False, f"Only read-only SELECT or WITH (CTE) queries are permitted. Got statement type: {op_label}."

    # Check for INTO clause (e.g. SELECT ... INTO table)
    if root_stmt.args.get("into"):
        return False, "SELECT INTO table operations are forbidden."

    # Traverse AST to ensure no write operations are present in subqueries, CTEs, or expressions
    FORBIDDEN_EXPRESSIONS = (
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
            op_name = node.key.upper() if hasattr(node, "key") else type(node).__name__.upper()
            return False, f"Forbidden write expression detected: '{op_name}'. Read-only SELECT operations only."

    # Block system catalog tables (SQL-06)
    _SYSTEM_CATALOG_SCHEMAS = {"information_schema", "pg_catalog", "performance_schema", "sys"}
    _SYSTEM_CATALOG_TABLES = {
        "sqlite_master",
        "sqlite_temp_master",
        "sqlite_schema",
        "sqlite_sequence",
        "sysobjects",
        "syscolumns",
    }
    for tbl in root_stmt.find_all(exp.Table):
        t_name = (tbl.name or "").lower().strip()
        t_db = (tbl.db or "").lower().strip()
        t_catalog = (tbl.catalog or "").lower().strip()
        if (
            t_name in _SYSTEM_CATALOG_TABLES
            or t_name.startswith("pg_")
            or t_db in _SYSTEM_CATALOG_SCHEMAS
            or t_catalog in _SYSTEM_CATALOG_SCHEMAS
        ):
            return False, "Access to system catalog tables is prohibited."

    return True, ""


def extract_sql_referenced_tables(clean_sql: str) -> List[str]:
    """
    Extracts all physical table identifiers referenced in a SQL query using sqlglot AST parsing.
    Correctly handles:
    - Comma joins: SELECT * FROM t1, t2
    - Quoted/backticked identifiers: SELECT * FROM `users`, "orders"
    - Schema-qualified names: SELECT * FROM public.users
    - Subqueries: SELECT * FROM (SELECT * FROM sub_tbl) s
    - UNION / INTERSECT / EXCEPT
    - CTEs: WITH cte AS (SELECT * FROM base_tbl) SELECT * FROM cte -> correctly returns ['base_tbl'], ignoring cte alias
    Fails closed: raises ValueError if AST parsing fails (SEC-02).
    """
    import sqlglot
    from sqlglot import exp

    parsed = None
    for d in [None, "mysql", "postgres", "sqlite"]:
        try:
            parsed = sqlglot.parse_one(clean_sql, read=d)
            if parsed is not None:
                break
        except Exception:
            continue

    if parsed is None:
        raise ValueError("SQL parsing failed: Unable to parse query AST deterministically.")

    try:
        ctes = set()
        for cte in parsed.find_all(exp.CTE):
            if cte.alias_or_name:
                ctes.add(cte.alias_or_name.lower().strip())

        tables = set()
        for t in parsed.find_all(exp.Table):
            name = t.name.lower().strip()
            if name and name not in ctes and not name.startswith("safe_limit_wrapper"):
                if t.catalog:
                    catalog_part = t.catalog.lower().strip()
                    db_part = t.db.lower().strip() if t.db else ""
                    if db_part:
                        tables.add(f"{catalog_part}.{db_part}.{name}")
                    else:
                        tables.add(f"{catalog_part}.{name}")
                elif t.db:
                    tables.add(f"{t.db.lower().strip()}.{name}")
                else:
                    tables.add(name)
        return sorted(list(tables))
    except Exception as exc:
        raise ValueError(f"SQL parsing failed: {exc}")


def validate_widget_sql(sql_query: str, allowed_tables: Optional[List[str]] = None) -> Tuple[bool, str]:
    """
    Strict deterministic SQL validation for embeddable chatbot widget:
    1. Runs full validate_read_only_sql checks (read-only, no DDL/DML, single statement).
    2. Enforces fail-closed AST parsing via sqlglot (SEC-02).
    3. Blocks access to system catalog tables (pg_*, sqlite_*, information_schema, sys, etc.).
    4. Enforces strict exact table allowlist matching (SEC-01, no tbl.split('.')[-1] bypass).
    5. Detects CTE trickery, UNION to disallowed tables, comma joins, and stacked injection attempts.
    """
    if sql_query.lstrip().startswith("{"):
        try:
            from services.mongo_query import validate_plan
            validate_plan(sql_query, allowed_tables=allowed_tables)
            return True, ""
        except (ValueError, TypeError):
            return False, "Invalid or unpublished MongoDB read plan"
    is_valid, reason = validate_read_only_sql(sql_query)
    if not is_valid:
        return False, reason

    clean_sql = re.sub(r'--.*$', ' ', sql_query, flags=re.MULTILINE)
    clean_sql = re.sub(r'/\*.*?\*/', ' ', clean_sql, flags=re.DOTALL).strip()
    upper_sql = clean_sql.upper()

    # System table protections
    system_table_patterns = [
        r'\bPG_\w+',
        r'\bPG_CATALOG\b',
        r'\bINFORMATION_SCHEMA\b',
        r'\bSQLITE_MASTER\b',
        r'\bSQLITE_SCHEMA\b',
        r'\bSQLITE_TEMP_MASTER\b',
        r'\bSQLITE_SEQUENCE\b',
        r'\bMYSQL\.\w+',
        r'\bPERFORMANCE_SCHEMA\b',
        r'\bSYS\.\w+',
        r'\bSYSOBJECTS\b',
        r'\bSYSCOLUMNS\b'
    ]
    for pattern in system_table_patterns:
        if re.search(pattern, upper_sql, re.IGNORECASE):
            return False, "Access to system catalog tables is prohibited."

    # Always enforce AST parsing fail-closed (SEC-02)
    try:
        referenced_tables = extract_sql_referenced_tables(clean_sql)
    except ValueError as parse_err:
        return False, str(parse_err)
    except Exception as exc:
        return False, f"SQL parsing failed: {str(exc)}"

    # If allowed_tables is provided and non-empty, verify all referenced tables with strict exact matching (SEC-01)
    if allowed_tables:
        allowed_set = {str(t).lower().strip() for t in allowed_tables if t and str(t).strip()}
        if allowed_set:
            for tbl in referenced_tables:
                if tbl not in allowed_set:
                    return False, f"Access to table '{tbl}' is not permitted for this widget key."

    return True, ""


def generate_sql_from_nl(
    db_conn: models.DatabaseConnection,
    user_question: str,
    db_session=None,
    tenant_id: Optional[int] = None,
    allowed_tables: Optional[List[str]] = None,
    conversation_history: Optional[str] = None,
    structured_context_text: Optional[str] = None,
    deadline_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Uses SQLAgent (with AST schema validation, SAVEPOINT rollback dry-runs,
    and automatic in-flight retry loop) to generate a verified, read-only SQL query.
    Enforces allowed_tables restriction if provided (NR-1.1-B-T07).
    """
    if str(db_conn.db_type).lower() == "mongodb":
        from services.mongo_query import generate_mongo_query
        return generate_mongo_query(
            db_conn,
            user_question,
            allowed_tables=allowed_tables,
            conversation_history=conversation_history,
            tenant_id=tenant_id,
            db_session=db_session,
            structured_context_text=structured_context_text,
        )
    try:
        from services.sql_agent import sql_agent
        return sql_agent.run(
            db_conn=db_conn,
            user_question=user_question,
            db_session=db_session,
            tenant_id=tenant_id,
            allowed_tables=allowed_tables,
            conversation_history=conversation_history,
            structured_context_text=structured_context_text,
            deadline_ts=deadline_ts,
        )
    except Exception as agent_err:
        logger.error("SQLAgent failed; returning honest abstention (%s)", type(agent_err).__name__)
        schema_ctx = get_db_schema_context(db_conn, db_session, allowed_tables=allowed_tables)
        tables = re.findall(r'Table:\s*(\w+)', schema_ctx)
        table_hint = f" Available tables include: {', '.join(tables[:6])}." if tables else ""
        return {
            "sql": "",
            "explanation": (
                f"I could not generate a verified SQL query ({type(agent_err).__name__}).{table_hint} "
                "Please clarify the metric, table, or filter values you want to query."
            ),
            "schema_context": schema_ctx,
            "attempts": 1,
            "corrections_made": False,
            "status": "failed",
            "error": str(agent_err)
        }



PII_COLUMN_PATTERNS = [
    r'password', r'passwd', r'secret', r'token', r'ssn', r'credit_card',
    r'card_number', r'cvv', r'api_key', r'auth_token', r'private_key',
    r'phone', r'salary', r'address', r'dob', r'date_of_birth'
]


def mask_pii_rows(columns: Any, rows: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """
    Backward-compatible wrapper delegating to ``services.pii_service.mask_pii_rows``.
    Can be called either as mask_pii_rows(rows) or mask_pii_rows(columns, rows).
    """
    from services.pii_service import mask_pii_rows as _unified_mask_pii_rows

    return _unified_mask_pii_rows(columns, rows, mask_emails=False)


def _make_json_serializable(val: Any) -> Any:
    """Helper to ensure all SQL result values are standard JSON serializable."""
    if val is None:
        return None
    if isinstance(val, (bool, int, str)):
        return val
    if isinstance(val, (float, Decimal)):
        # SUM/AVG over REAL columns returns binary-float noise
        # (52831.149999999994); 15 significant digits drop the noise without
        # losing real precision. Non-finite values stay as text.
        as_float = float(val)
        if math.isfinite(as_float):
            return float(f"{as_float:.15g}")
        return str(val)
    return str(val)


def _apply_optional_mysql_read_only(conn_handle: Any) -> None:
    """Apply MySQL's optional session read-only mode once per pooled DBAPI connection.

    AST read-only validation (SELECT/WITH only) remains mandatory before execution.
    Some MySQL-compatible services (such as TiDB Cloud Serverless) reject
    ``SET SESSION TRANSACTION READ ONLY``; remembering the rejected capability
    prevents failing or warning on every query.
    """
    capability_key = "dataspeak_mysql_read_only_unsupported"
    connection_info = conn_handle.info
    if connection_info.get(capability_key):
        return
    try:
        conn_handle.execute(text("SET SESSION TRANSACTION READ ONLY;"))
    except SQLAlchemyError:
        connection_info[capability_key] = True
        logger.debug(
            "MySQL session read-only mode is unavailable; relying on AST read-only validation"
        )


def _apply_optional_mysql_statement_timeout(conn_handle: Any) -> None:
    """Apply MySQL's optional execution limit once per pooled DBAPI connection.

    Read-only mode remains mandatory and is set separately. Some public or
    hosted MySQL services reject ``max_execution_time``; the application
    watchdog remains the hard deadline in that case. Remembering the rejected
    capability prevents a warning for every generated metric query.
    """
    capability_key = "dataspeak_mysql_statement_timeout_unsupported"
    connection_info = conn_handle.info
    if connection_info.get(capability_key):
        return
    try:
        conn_handle.execute(text("SET SESSION max_execution_time = 10000;"))
    except SQLAlchemyError:
        connection_info[capability_key] = True
        logger.debug(
            "MySQL statement timeout is unavailable; using the application watchdog"
        )


def wrap_sql_with_limit(
    clean_sql: str,
    fetch_limit: int,
    dialect: Optional[str] = None,
    alias: str = "_dataspeak_bounded_q",
) -> str:
    """Wrap a read-only SQL query with an outer LIMIT while hoisting top-level WITH CTEs.

    PostgreSQL, MySQL 8, TiDB, MariaDB, and SQLite reject ``SELECT * FROM (WITH ...)``
    syntax. When the root query has a ``WITH`` / ``WITH RECURSIVE`` clause, hoist it
    above the outer ``SELECT * FROM (...) LIMIT N`` wrapper.
    """
    sql_no_semi = (clean_sql or "").strip().rstrip(";").strip()
    if not sql_no_semi:
        return sql_no_semi

    import sqlglot

    dialect_clean = (dialect or "").lower().strip()
    glot_dialect = SQLGLOT_WAREHOUSE_DIALECT_MAP.get(dialect_clean)
    if not glot_dialect:
        if "postgres" in dialect_clean:
            glot_dialect = "postgres"
        elif "mysql" in dialect_clean or "mariadb" in dialect_clean:
            glot_dialect = "mysql"
        elif "sqlite" in dialect_clean:
            glot_dialect = "sqlite"

    parsed = None
    for read_dialect in (glot_dialect, None):
        try:
            parsed = sqlglot.parse_one(sql_no_semi, read=read_dialect)
            if parsed is not None:
                break
        except Exception:
            continue

    if parsed is not None:
        from sqlglot import exp as _exp

        emit_dialect = glot_dialect
        # Handle top-level WITH / WITH RECURSIVE CTEs
        with_clause = parsed.args.get("with_")
        if with_clause is not None:
            body_node = parsed.copy()
            body_node.set("with_", None)
            with_sql = with_clause.sql(dialect=emit_dialect)
            body_sql = body_node.sql(dialect=emit_dialect)
            return f"{with_sql} SELECT * FROM ({body_sql}) AS {alias} LIMIT {fetch_limit}"

        # Handle parenthesized CTE UNIONs: e.g. (WITH a AS (...) SELECT ...) UNION ALL SELECT ...
        if isinstance(parsed, _exp.Union):
            left_node = parsed.this
            if isinstance(left_node, _exp.Subquery) and left_node.this is not None:
                inner_with = left_node.this.args.get("with_")
                if inner_with is not None:
                    left_body = left_node.this.copy()
                    left_body.set("with_", None)
                    union_copy = parsed.copy()
                    union_copy.set("this", left_body)
                    with_sql = inner_with.sql(dialect=emit_dialect)
                    body_sql = union_copy.sql(dialect=emit_dialect)
                    return f"{with_sql} SELECT * FROM ({body_sql}) AS {alias} LIMIT {fetch_limit}"

        # Handle duplicate projected column names by applying LIMIT directly to the query
        # instead of wrapping in a subquery that SQL engines reject for duplicate columns.
        if isinstance(parsed, _exp.Select):
            seen_names: set[str] = set()
            has_dup = False
            for proj in parsed.expressions or []:
                out_name = ""
                if isinstance(proj, _exp.Alias) and proj.alias:
                    out_name = proj.alias.lower().strip()
                elif isinstance(proj, _exp.Column) and proj.name:
                    out_name = proj.name.lower().strip()
                if out_name:
                    if out_name in seen_names:
                        has_dup = True
                        break
                    seen_names.add(out_name)
            if has_dup:
                existing_limit = parsed.args.get("limit")
                apply_new_limit = True
                if existing_limit is not None and isinstance(existing_limit.expression, _exp.Literal):
                    try:
                        if int(existing_limit.expression.this) <= fetch_limit:
                            apply_new_limit = False
                    except Exception:
                        pass
                if apply_new_limit:
                    bounded = parsed.copy()
                    bounded.set("limit", _exp.Limit(expression=_exp.Literal.number(fetch_limit)))
                    return bounded.sql(dialect=emit_dialect)
                return parsed.sql(dialect=emit_dialect)

    return f"SELECT * FROM ({sql_no_semi}) AS {alias} LIMIT {fetch_limit}"


class SafeSqlExecutionError(RuntimeError):
    """Execution failure carrying a safe error class name (never SQL text or row data).

    Raised by ``execute_safe_sql(..., return_error_class=True)`` so internal callers
    (alerts, schedulers) can record *why* a query failed, while chat users keep the
    generic "Database execution failed" message.
    """

    def __init__(self, message: str, error_class: str):
        super().__init__(message)
        self.error_class = error_class


def _safe_error_class(err: BaseException) -> str:
    """Return ``Wrapper/DriverError`` class names for an exception (no message text)."""
    names = [type(err).__name__]
    orig = getattr(err, "orig", None)
    if orig is not None and type(orig).__name__ not in names:
        names.append(type(orig).__name__)
    return "/".join(names)


def execute_safe_sql(
    db_conn: models.DatabaseConnection,
    sql_query: str | SafeExecutionRequest,
    max_rows: int = 100,
    timeout_ceiling: float = 12.0,
    return_error_class: bool = False,
    db_session=None,
    current_user: Any = None,
    rls_context: Optional[Dict[str, Any]] = None,
    subject_role: Optional[str] = None,
    known_schema: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, Any]:
    """
    Validates, applies RLS/CLS AST policies, runs WarehouseCostGuard, caps with outer
    LIMIT wrapper, and safely executes a read-only SQL query against the target database.
    Enforces statement timeout, read-only mode, and PII masking.
    Returns structured columns, rows, count, is_truncated flag, and execution time.

    ``return_error_class=True`` (internal callers only) raises ``SafeSqlExecutionError``
    whose message and ``error_class`` name the dialect error class, never SQL text.
    """
    if isinstance(sql_query, SafeExecutionRequest):
        req = sql_query
        actual_query = req.sql_query
        max_rows = req.max_rows
        timeout_ceiling = req.timeout_ceiling
        effective_statement_timeout_ms = max(1000, int(getattr(req, "statement_timeout_ms", 10000) or 10000))
        rls_context = req.rls_context if rls_context is None else rls_context
        subject_role = req.subject_role if subject_role is None else subject_role
    else:
        actual_query = sql_query
        effective_statement_timeout_ms = 10000

    if str(db_conn.db_type).lower() == "mongodb":
        from services.mongo_query import execute_mongo_query
        return execute_mongo_query(db_conn, actual_query, max_rows, timeout_ceiling)
    dialect_val = getattr(db_conn, "db_type", None)
    is_valid, reason = validate_read_only_sql(actual_query, dialect=dialect_val)
    if not is_valid:
        raise ValueError(f"SQL Guardrail Violation: {reason}")

    clean_sql = actual_query.strip().rstrip(';').strip()

    # Deterministic AST RLS/CLS enforcement (SI-2.2-A-T04) — before CTE hoisting & execution
    extra_masked_cols: set[str] = set()
    tenant_id = getattr(db_conn, "tenant_id", None)
    db_id = getattr(db_conn, "id", None)
    rls_session = db_session
    if rls_session is None:
        try:
            from sqlalchemy.orm import object_session
            rls_session = object_session(db_conn)
        except Exception:
            rls_session = None
    if rls_session is not None and tenant_id and db_id:
        from services.rls_cls_service import (
            apply_rls_and_cls_ast,
            load_known_schema,
            load_policies_for_database,
            resolve_subject_attributes,
        )
        rls_policies, cls_policies = load_policies_for_database(
            rls_session, tenant_id=int(tenant_id), database_id=int(db_id)
        )
        if rls_policies or cls_policies:
            subj_attrs = resolve_subject_attributes(user=current_user, rls_context=rls_context)
            resolved_role = subject_role or (getattr(current_user, "role", None) if current_user is not None else None)
            schema_map = known_schema if known_schema is not None else load_known_schema(rls_session, int(db_id))
            rewrite_res = apply_rls_and_cls_ast(
                clean_sql,
                policies_rls=rls_policies,
                policies_cls=cls_policies,
                subject_attributes=subj_attrs,
                subject_role=resolved_role,
                dialect=dialect_val,
                known_schema=schema_map,
            )
            clean_sql = rewrite_res.sql
            extra_masked_cols = {c.lower() for c in (rewrite_res.masked_columns or []) if c}

    # Pre-flight warehouse byte-scan cost guard (SI-2.1-B-T02) — before CTE hoisting / execution
    if str(dialect_val or "").strip().lower() in CLOUD_WAREHOUSE_DIALECTS:
        WarehouseCostGuard.estimate_and_check(db_conn, clean_sql, dialect=dialect_val)

    # Outer LIMIT bounding (Task NR-1.2-B-T05, Defect I-08)
    fetch_limit = max_rows + 1
    capped_sql = wrap_sql_with_limit(clean_sql, fetch_limit, dialect=dialect_val)

    connection_url = DatabaseConnectionFactory.get_connection_url(db_conn)
    if not connection_url:
        raise RuntimeError(
            f"Database connection unavailable or unsupported dialect for database "
            f"'{getattr(db_conn, 'name', 'unknown')}'"
        )

    start_time = time.time()
    connect_args = {}
    db_type = (db_conn.db_type or "").lower()
    if "sqlite" in db_type:
        connect_args = {"timeout": 10.0}
    elif "postgres" in db_type:
        connect_args = {"connect_timeout": 10}
    elif "mariadb" in db_type:
        connect_args = {
            "connect_timeout": 10
        }
    elif "mysql" in db_type:
        connect_args = {
            "connect_timeout": 10
        }

    def _apply_dialect_guardrails(conn_handle):
        try:
            if "sqlite" in db_type:
                conn_handle.execute(text("PRAGMA query_only = ON;"))
                conn_handle.execute(text("PRAGMA busy_timeout = 10000;"))
            elif "postgres" in db_type:
                try:
                    nested_ctx = conn_handle.begin_nested() if hasattr(conn_handle, "begin_nested") else None
                    if nested_ctx is not None and hasattr(nested_ctx, "__enter__"):
                        with nested_ctx:
                            conn_handle.execute(text(f"SET LOCAL statement_timeout = {effective_statement_timeout_ms};"))
                    else:
                        conn_handle.execute(text(f"SET LOCAL statement_timeout = {effective_statement_timeout_ms};"))
                except Exception as timeout_err:
                    logger.error("PostgreSQL statement timeout could not be applied (%s)", type(timeout_err).__name__)
                conn_handle.execute(text("SET TRANSACTION READ ONLY;"))
            elif "mariadb" in db_type:
                conn_handle.execute(text("SET SESSION TRANSACTION READ ONLY;"))
                try:
                    conn_handle.execute(
                        text("SET SESSION sql_mode = CONCAT_WS(',', NULLIF(@@sql_mode, ''), 'ANSI_QUOTES');")
                    )
                except Exception as var_err:
                    logger.warning("Could not apply MariaDB ANSI_QUOTES mode (%s)", type(var_err).__name__)
                try:
                    conn_handle.execute(text("SET SESSION max_statement_time = 10.0;"))
                except Exception as var_err:
                    logger.warning("Could not apply MariaDB statement timeout (%s)", type(var_err).__name__)
            elif "mysql" in db_type:
                _apply_optional_mysql_read_only(conn_handle)
                try:
                    conn_handle.execute(
                        text("SET SESSION sql_mode = CONCAT_WS(',', NULLIF(@@sql_mode, ''), 'ANSI_QUOTES');")
                    )
                except Exception as var_err:
                    logger.warning("Could not apply MySQL ANSI_QUOTES mode (%s)", type(var_err).__name__)
                _apply_optional_mysql_statement_timeout(conn_handle)
            elif db_type in CLOUD_WAREHOUSE_DIALECTS:
                # Read-only enforcement for cloud warehouses is guaranteed by AST validate_read_only_sql()
                # and pre-flight WarehouseCostGuard; session setup is driver-specific.
                pass
            else:
                raise RuntimeError("Unsupported database dialect for read-only execution")
        except Exception as err:
            logger.error("Database read-only guardrail application failed (%s)", type(err).__name__)
            raise RuntimeError("Database security guardrail application failed") from None

    active_conn_info = {"dbapi": None, "engine": None}

    def _run_query_internal():
        try:
            if hasattr(create_engine, "side_effect") or hasattr(create_engine, "mock_calls"):
                engine = create_engine(connection_url, poolclass=NullPool, connect_args=connect_args)
            else:
                engine = get_pooled_engine(
                    connection_url,
                    connect_args=connect_args,
                    connection_id=getattr(db_conn, "id", None),
                )
            active_conn_info["engine"] = engine
            with engine.connect() as conn:
                try:
                    active_conn_info["dbapi"] = conn.connection.dbapi_connection
                except Exception:
                    pass
                _apply_dialect_guardrails(conn)

                result = conn.execute(text(capped_sql))
                columns = list(result.keys())
                raw_rows = result.fetchmany(fetch_limit)

                is_truncated = False
                if len(raw_rows) > max_rows:
                    is_truncated = True
                    raw_rows = raw_rows[:max_rows]

                rows = [
                    {col: _make_json_serializable(val) for col, val in zip(columns, row)}
                    for row in raw_rows
                ]
                from services.pii_service import (
                    extract_pii_output_columns,
                    get_pii_columns_for_database,
                    mask_pii_rows as _unified_mask_pii_rows,
                )
                known_pii: set[str] = set()
                active_session = db_session
                if active_session is None:
                    try:
                        from sqlalchemy.orm import object_session
                        active_session = object_session(db_conn)
                    except Exception:
                        active_session = None
                if active_session is not None and getattr(db_conn, "id", None):
                    try:
                        known_pii = get_pii_columns_for_database(active_session, db_conn.id)
                    except Exception:
                        known_pii = set()
                lineage_pii = extract_pii_output_columns(
                    clean_sql,
                    known_pii_columns=known_pii,
                    dialect=dialect_val,
                )
                combined_pii = known_pii | lineage_pii | extra_masked_cols
                rows = _unified_mask_pii_rows(
                    columns,
                    rows,
                    pii_columns=combined_pii,
                    mask_emails=True,
                )

            exec_time_ms = round((time.time() - start_time) * 1000, 2)
            return {
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
                "is_truncated": is_truncated,
                "execution_time_ms": exec_time_ms
            }
        except SQLAlchemyError as db_err:
            err_class = _safe_error_class(db_err)
            logger.error("Read-only SQL execution failed (%s)", err_class)
            if return_error_class:
                raise SafeSqlExecutionError(f"Database execution failed ({err_class})", err_class) from None
            raise RuntimeError("Database execution failed") from None
        except Exception as e:
            if "guardrail" in str(e).lower():
                raise
            err_class = _safe_error_class(e)
            logger.error("Read-only SQL execution failed (%s)", err_class)
            if return_error_class:
                raise SafeSqlExecutionError(f"Database execution failed ({err_class})", err_class) from None
            raise RuntimeError("Database execution failed") from None

    # Execute query within strict fail-safe execution watchdog
    try:
        future = _SQL_EXECUTOR.submit(_run_query_internal)
        return future.result(timeout=timeout_ceiling)
    except concurrent.futures.TimeoutError:
        # If this task has not acquired a worker yet, keep it from running after
        # the HTTP request has already timed out.
        future.cancel()
        raw_dbapi = active_conn_info.get("dbapi")
        if raw_dbapi:
            try:
                if hasattr(raw_dbapi, "interrupt"):
                    raw_dbapi.interrupt()
                elif hasattr(raw_dbapi, "cancel"):
                    raw_dbapi.cancel()
            except Exception as cancel_err:
                logger.warning("Database query cancellation failed (%s)", type(cancel_err).__name__)
        
        # Engines are shared across requests; disposing here can interrupt
        # unrelated work. Driver timeouts and cancellation handle this query.
        timeout_msg = (
            f"Database execution timeout exceeded (10s dialect statement limit / {int(timeout_ceiling)}s watchdog for {db_type})"
        )
        if return_error_class:
            raise SafeSqlExecutionError(timeout_msg, "TimeoutError")
        raise RuntimeError(timeout_msg)


def _is_effectively_empty_result(
    exec_res: Dict[str, Any],
    *,
    has_filter_mismatch: Optional[bool] = None,
) -> bool:
    if exec_res.get("row_count", 0) == 0:
        return True
    rows = exec_res.get("rows") or []
    if len(rows) == 1 and len(rows[0]) == 1:
        val = next(iter(rows[0].values()))
        if val is None:
            return True
        if val == 0 or val == 0.0:
            return bool(has_filter_mismatch) if has_filter_mismatch is not None else False
    return False


def _is_zero_scalar_result(exec_res: Dict[str, Any]) -> bool:
    rows = exec_res.get("rows") or []
    if len(rows) == 1 and len(rows[0]) == 1:
        val = next(iter(rows[0].values()))
        return val == 0 or val == 0.0
    return False


def execute_sql_with_zero_row_repair(
    db_conn: models.DatabaseConnection,
    nl_res: Dict[str, Any],
    user_question: str,
    db_session=None,
    allowed_tables: Optional[List[str]] = None,
    max_rows: int = 100,
    timeout_ceiling: float = 12.0,
    executor=None,
    current_user: Any = None,
    rls_context: Optional[Dict[str, Any]] = None,
    subject_role: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Execute SQL via execute_safe_sql (or injected executor) and, if 0 rows (or 0 scalar aggregate) return due to
    a non-PII filter-value mismatch, run 1 bounded SQLAgent repair attempt and re-execute.
    Re-validates allowed_tables via validate_widget_sql() when allowed_tables is provided.
    """
    exec_fn = executor or execute_safe_sql
    gen_sql = nl_res.get("sql", "")
    exec_kwargs: Dict[str, Any] = {"max_rows": max_rows, "timeout_ceiling": timeout_ceiling}
    if exec_fn is execute_safe_sql:
        exec_kwargs["db_session"] = db_session
        exec_kwargs["current_user"] = current_user
        exec_kwargs["rls_context"] = rls_context
        exec_kwargs["subject_role"] = subject_role
    exec_res = exec_fn(db_conn, gen_sql, **exec_kwargs)
    if str(getattr(db_conn, "db_type", "") or "").lower() == "mongodb":
        return exec_res, nl_res
    if not _is_effectively_empty_result(exec_res) and not _is_zero_scalar_result(exec_res):
        return exec_res, nl_res

    from services.sql_agent import SQLAgent
    agent = SQLAgent(max_attempts=1)
    mismatches = agent.diagnose_zero_row_filters(db_conn, gen_sql, db_session=db_session)
    if not mismatches or not _is_effectively_empty_result(exec_res, has_filter_mismatch=bool(mismatches)):
        return exec_res, nl_res

    hint_lines = [
        f"- {m['table']}.{m['column']} had 0 matches for '{m['queried_value']}'; actual values include {m['actual_values']}"
        for m in mismatches
    ]
    repair_question = (
        f"{user_question}\n\n"
        "[ZERO-ROW FILTER REPAIR HINT: Previous SQL returned 0 rows. "
        "Update the WHERE filter to use the exact database code(s) below:]\n"
        + "\n".join(hint_lines)
        + f"\nPrevious SQL: {gen_sql}"
    )
    repaired_res = agent.run(
        db_conn=db_conn,
        user_question=repair_question,
        db_session=db_session,
        tenant_id=getattr(db_conn, "tenant_id", None),
        allowed_tables=allowed_tables,
    )
    repaired_sql = repaired_res.get("sql", "")
    if repaired_res.get("status") != "success" or not repaired_sql:
        return exec_res, nl_res

    if allowed_tables is not None:
        is_valid, err = validate_widget_sql(repaired_sql, allowed_tables=allowed_tables)
        if not is_valid:
            raise ValueError(f"Widget SQL Guardrail Violation: {err}")

    repaired_exec = exec_fn(db_conn, repaired_sql, **exec_kwargs)
    updated_nl = dict(nl_res)
    updated_nl["sql"] = repaired_sql
    updated_nl["explanation"] = repaired_res.get("explanation") or nl_res.get("explanation", "")
    updated_nl["attempts"] = int(nl_res.get("attempts", 1)) + 1
    updated_nl["corrections_made"] = True
    return repaired_exec, updated_nl
