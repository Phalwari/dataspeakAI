"""
backend/services/erd_service.py
-------------------------------
Core service for Entity-Relationship Diagram (ERD) generation, schema reflection,
relational constraint parsing, catalog synchronization, and inferred relationship detection.
"""
import os
import re
import time
import socket
import logging
import ipaddress
from typing import Dict, List, Optional, Tuple, Set, Any
from datetime import datetime, timezone

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

import models
from crypto import decrypt_password

logger = logging.getLogger("dataspeak.erd_service")

ERD_MAX_TABLES = int(os.getenv("ERD_MAX_TABLES", "300"))
ERD_REFRESH_COOLDOWN_SECONDS = int(os.getenv("ERD_REFRESH_COOLDOWN_SECONDS", "30"))
ALLOW_PRIVATE_DB_HOSTS = os.getenv("ALLOW_PRIVATE_DB_HOSTS", "false").lower() in ("true", "1", "yes")

# In-memory cooldown tracker: (tenant_id, database_id) -> timestamp
_refresh_cooldowns: Dict[Tuple[int, int], float] = {}


def check_refresh_cooldown(tenant_id: int, database_id: int) -> Optional[int]:
    """Returns seconds remaining if cooldown is active, else None."""
    now = time.time()
    last = _refresh_cooldowns.get((tenant_id, database_id))
    if last is not None:
        elapsed = now - last
        if elapsed < ERD_REFRESH_COOLDOWN_SECONDS:
            return max(1, int(ERD_REFRESH_COOLDOWN_SECONDS - elapsed))
    return None


def record_refresh_cooldown(tenant_id: int, database_id: int) -> None:
    _refresh_cooldowns[(tenant_id, database_id)] = time.time()


def clear_cooldowns_for_testing() -> None:
    _refresh_cooldowns.clear()


# ── Host & Path Security Validation (D5) ───────────────────────────────────────

def validate_db_host_security(
    host: Optional[str],
    allow_private: bool = False,
    port: Optional[int] = None,
    database: Optional[str] = None,
) -> None:
    """
    Rejects loopback (127.0.0.1, localhost, ::1), link-local (169.254.0.0/16), and private ranges
    unless allow_private is True (or exact tuple matches ALLOWED_INTERNAL_DB_TARGETS).
    """
    if not host:
        return
    h = host.strip().lower()
    unbracketed = h.strip("[]")

    if h in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or unbracketed in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        if not allow_private:
            raise ValueError("Connection to localhost/loopback is not permitted for ERD")
        return

    # Try IP parsing directly
    try:
        ip = ipaddress.ip_address(unbracketed)
    except ValueError:
        # Try DNS resolution
        try:
            resolved_ip_str = socket.gethostbyname(unbracketed)
            ip = ipaddress.ip_address(resolved_ip_str)
        except Exception:
            return

    from services.connection_factory import DatabaseConnectionFactory
    allowed_internal = DatabaseConnectionFactory.is_allowed_internal_db_target(host, port, database)
    if not allow_private:
        if ip.is_loopback:
            raise ValueError(f"Connection to loopback IP ({ip}) is not permitted for ERD")
        if ip.is_link_local:
            raise ValueError(f"Connection to link-local IP ({ip}) is not permitted for ERD")
        if ip.is_private and not allowed_internal:
            raise ValueError(f"Connection to private network IP ({ip}) is not permitted for ERD")
        if ip.is_reserved or ip.is_multicast:
            raise ValueError(f"Connection to reserved/multicast IP ({ip}) is not permitted for ERD")


def validate_sqlite_path_security(path: Optional[str]) -> None:
    """
    Validates SQLite path: must not be empty, must not contain '..', and must exist.
    """
    if not path:
        raise ValueError("SQLite database path cannot be empty")
    cleaned = path.strip().strip('"\'').replace("\\", "/")
    if ".." in cleaned:
        raise ValueError("Directory traversal ('..') is strictly prohibited in SQLite database paths")
    if cleaned != ":memory:" and not os.path.exists(cleaned):
        raise ValueError(f"SQLite database file not found at path")


# Explicit SQLAlchemy driver per dialect. SQLAlchemy 2.1 maps a bare
# ``postgresql://`` URL to psycopg 3, which is not installed, so ERD must
# always name the driver (same mapping as DatabaseConnectionFactory).
ERD_DRIVERNAMES = {
    "postgresql": "postgresql+psycopg2",
    "mysql": "mysql+pymysql",
    "mariadb": "mysql+pymysql",
}

_MANAGED_SSL_HOST_SUFFIXES = (".neon.tech", ".supabase.co", ".rds.amazonaws.com")


def default_schema_for(db_conn: Any) -> str:
    """Return the catalog schema name a connection's default namespace is stored under.

    PostgreSQL -> ``public``; MySQL/MariaDB -> the database name; SQLite -> ``main``.
    Shared by the ERD catalog and ``sql_engine.sync_database_catalog`` so both
    read and write the same ``DatabaseSchema`` row.
    """
    db_type = (getattr(db_conn, "db_type", None) or "").lower()
    if db_type in ("postgresql", "postgres"):
        return "public"
    if db_type in ("mysql", "mariadb"):
        return (getattr(db_conn, "database", None) or "").strip() or "public"
    if db_type == "sqlite":
        return "main"
    return (getattr(db_conn, "database", None) or "").strip() or "public"


def build_erd_connection_url(db_conn: models.DatabaseConnection) -> str:
    """
    Constructs a dialect-specific connection URL with decrypted password.

    ERD host / path security validation runs first (clear 400 messages). Network
    URLs are always pinned to the same explicit drivers DatabaseConnectionFactory
    uses (``postgresql+psycopg2``, ``mysql+pymysql``); SSL parameters (e.g. Neon
    ``sslmode=require``) are kept. Raises ValueError (mapped to HTTP 400) when no
    valid URL can be built.
    """
    from sqlalchemy.engine.url import make_url
    from services.connection_factory import DatabaseConnectionFactory

    db_type = (db_conn.db_type or "").lower()
    allow_private = ALLOW_PRIVATE_DB_HOSTS or os.getenv("ALLOW_PRIVATE_DB_HOSTS", "false").lower() in ("true", "1", "yes")

    if db_type not in ("sqlite", "postgresql", "mysql", "mariadb"):
        raise ValueError(f"ERD is supported only for relational databases (got: {db_type})")

    raw_conn_str = getattr(db_conn, "connection_string", None)
    has_conn_str = bool(raw_conn_str and str(raw_conn_str).strip())
    query: Dict[str, Any] = {}

    if has_conn_str:
        decrypted_str = (decrypt_password(str(raw_conn_str)) or str(raw_conn_str)).strip().strip('"\'')
        try:
            url_obj = make_url(decrypted_str)
        except Exception:
            raise ValueError("Invalid database connection string format") from None
        backend = url_obj.get_backend_name().lower()
        if db_type == "sqlite":
            if backend != "sqlite":
                raise ValueError(f"Dialect mismatch: expected sqlite connection string, got {backend}")
            validate_sqlite_path_security(url_obj.database)
            return url_obj.render_as_string(hide_password=False)

        if backend == "sqlite":
            raise ValueError(f"Dialect mismatch: expected {db_type} connection string, got sqlite")
        if db_type == "postgresql" and backend not in ("postgresql", "postgres"):
            raise ValueError(f"Dialect mismatch: expected postgresql connection string, got {backend}")
        if db_type in ("mysql", "mariadb") and backend not in ("mysql", "mariadb"):
            raise ValueError(f"Dialect mismatch: expected {db_type} connection string, got {backend}")

        if not url_obj.host or not str(url_obj.host).strip():
            raise ValueError("Database connection string must include a valid host")

        query = dict(url_obj.query or {})
        forbidden_query_keys = {"host", "hostaddr", "unix_socket", "socket", "socket_path"}
        if any(str(k).lower() in forbidden_query_keys for k in query):
            raise ValueError("Query parameter host/socket overrides are not permitted for ERD")

        if not DatabaseConnectionFactory.is_allowed_internal_db_target(url_obj.host, url_obj.port, url_obj.database, dialect=backend):
            validate_db_host_security(url_obj.host, allow_private=allow_private)
        if db_conn.host and db_conn.host.strip() and db_conn.host.strip() != (url_obj.host or "").strip():
            if not DatabaseConnectionFactory.is_allowed_internal_db_target(db_conn.host, db_conn.port, db_conn.database, dialect=db_type):
                validate_db_host_security(db_conn.host, allow_private=allow_private)
    else:
        if db_type == "sqlite":
            db_path = (db_conn.database if db_conn.database else db_conn.host) or ""
            validate_sqlite_path_security(db_path)
            cleaned = db_path.strip('"\'').replace("\\", "/")
            return f"sqlite:///{cleaned}"
        if not DatabaseConnectionFactory.is_allowed_internal_db_target(db_conn.host, db_conn.port, db_conn.database, dialect=db_type):
            validate_db_host_security(db_conn.host, allow_private=allow_private)

    if not has_conn_str:
        # Assemble from discrete fields with URL.create (handles escaping of
        # special characters in user/password without string formatting).
        raw_password = decrypt_password(db_conn.password) if db_conn.password else None
        host_str = (db_conn.host or "").strip().strip("[]")
        url_obj = URL.create(
            drivername=ERD_DRIVERNAMES[db_type],
            username=db_conn.username or None,
            password=raw_password or None,
            host=host_str or None,
            port=db_conn.port or None,
            database=db_conn.database or None,
        )
        query = {}

    # Always pin the driver: a bare ``postgresql://`` resolves to psycopg 3 on
    # SQLAlchemy 2.1, which is not installed (ERD 502 regression).
    url_obj = url_obj.set(drivername=ERD_DRIVERNAMES[db_type])
    host_lower = (url_obj.host or "").lower()

    if db_type == "postgresql":
        is_local = host_lower in ("localhost", "127.0.0.1", "::1")
        is_internal_target = DatabaseConnectionFactory.is_allowed_internal_db_target(
            url_obj.host, url_obj.port, url_obj.database, dialect="postgresql"
        )
        has_sslmode = "sslmode" in {str(k).lower() for k in query}
        if has_conn_str:
            needs_ssl = not is_local and not is_internal_target
        else:
            needs_ssl = any(h in host_lower for h in _MANAGED_SSL_HOST_SUFFIXES)
        if needs_ssl and not has_sslmode:
            query["sslmode"] = "require"
        url_obj = url_obj.set(query=query)
    else:
        url_obj = url_obj.set(query={
            k: v for k, v in query.items() if str(k).lower() not in {"ssl-mode", "ssl_mode", "sslmode", "ssl"}
        })
    return url_obj.render_as_string(hide_password=False)


def create_erd_engine(connection_url: str, db_type: str) -> Engine:
    """Creates a temporary Engine with NullPool and strict 10s connect timeout."""
    connect_args: Dict[str, Any] = {"timeout": 10} if db_type == "sqlite" else {"connect_timeout": 10}
    if db_type in ("mysql", "mariadb"):
        try:
            from sqlalchemy.engine.url import make_url
            u = make_url(connection_url)
            if (u.host or "").lower() not in ("", "localhost", "127.0.0.1", "::1"):
                import certifi
                connect_args["ssl"] = {"ca": certifi.where()}
        except Exception:
            pass
    return create_engine(connection_url, poolclass=NullPool, connect_args=connect_args)


# ── In-Memory Reflected Graph Data Classes ─────────────────────────────────────

class ReflectedColumn:
    def __init__(self, name: str, col_type: str, nullable: bool = True, is_pk: bool = False, is_fk: bool = False, is_unique: bool = False):
        self.name = name
        self.type = col_type
        self.nullable = nullable
        self.is_pk = is_pk
        self.is_fk = is_fk
        self.is_unique = is_unique

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "type": self.type,
            "nullable": self.nullable,
            "is_pk": self.is_pk,
            "is_fk": self.is_fk,
            "is_unique": self.is_unique
        }


class ReflectedTable:
    def __init__(self, name: str, schema: Optional[str] = None, kind: str = "table", columns: Optional[List[ReflectedColumn]] = None):
        self.name = name
        self.schema = schema
        self.kind = kind
        self.columns = columns or []

    @property
    def id(self) -> str:
        return f"{self.schema}.{self.name}" if self.schema else self.name

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "schema": self.schema,
            "kind": self.kind,
            "columns": [c.to_dict() for c in self.columns]
        }


class ReflectedRelationship:
    def __init__(
        self,
        id: str,
        kind: str,
        source_table: str,
        source_columns: List[str],
        target_table: str,
        target_columns: List[str],
        constraint_name: Optional[str] = None,
        source_schema: Optional[str] = None,
        target_schema: Optional[str] = None,
        confidence: Optional[float] = None,
        reason: Optional[str] = None
    ):
        self.id = id
        self.kind = kind
        self.source_table = source_table
        self.source_schema = source_schema
        self.source_columns = source_columns
        self.target_table = target_table
        self.target_schema = target_schema
        self.target_columns = target_columns
        self.constraint_name = constraint_name
        self.confidence = confidence
        self.reason = reason

    def to_dict(self) -> Dict[str, Any]:
        res: Dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "constraint_name": self.constraint_name,
            "source_table": self.source_table,
            "source_columns": self.source_columns,
            "target_table": self.target_table,
            "target_columns": self.target_columns
        }
        if self.confidence is not None:
            res["confidence"] = self.confidence
        if self.reason is not None:
            res["reason"] = self.reason
        return res


class ReflectedSchemaResult:
    def __init__(self):
        self.tables: List[ReflectedTable] = []
        self.relationships: List[ReflectedRelationship] = []
        self.warnings: List[str] = []


# ── Schema Reflection Engine (D3) ─────────────────────────────────────────────

def reflect_schema(engine: Engine, schema: Optional[str] = None, inspector_override=None) -> ReflectedSchemaResult:
    """
    Reflects tables, views, columns, PKs, and foreign keys using SQLAlchemy 2.0 bulk methods:
    `get_multi_columns`, `get_multi_pk_constraint`, `get_multi_foreign_keys`.
    Falls back to per-table calls only if NotImplementedError or AttributeError is raised.
    """
    result = ReflectedSchemaResult()
    insp = inspector_override if inspector_override is not None else inspect(engine)

    try:
        table_names = insp.get_table_names(schema=schema) or []
    except Exception as e:
        logger.warning(f"Error inspecting table names: {e}")
        table_names = []

    try:
        view_names = insp.get_view_names(schema=schema) or []
    except Exception:
        view_names = []

    all_entity_names = list(table_names) + list(view_names)
    if not all_entity_names:
        return result

    # 1. Bulk Columns Reflection
    multi_cols: Dict[str, List[Dict[str, Any]]] = {}
    try:
        multi_cols = insp.get_multi_columns(schema=schema)
    except (NotImplementedError, AttributeError, Exception):
        for name in all_entity_names:
            try:
                multi_cols[name] = insp.get_columns(name, schema=schema)
            except Exception:
                multi_cols[name] = []

    # 2. Bulk PK Constraints Reflection (tables only, not views)
    multi_pks: Dict[str, Dict[str, Any]] = {}
    try:
        multi_pks = insp.get_multi_pk_constraint(schema=schema)
    except (NotImplementedError, AttributeError, Exception):
        for name in table_names:
            try:
                multi_pks[name] = insp.get_pk_constraint(name, schema=schema)
            except Exception:
                multi_pks[name] = {}

    # 3. Bulk Foreign Keys Reflection (tables only)
    multi_fks: Dict[str, List[Dict[str, Any]]] = {}
    try:
        multi_fks = insp.get_multi_foreign_keys(schema=schema)
    except (NotImplementedError, AttributeError, Exception):
        for name in table_names:
            try:
                multi_fks[name] = insp.get_foreign_keys(name, schema=schema)
            except Exception:
                multi_fks[name] = []

    # 4. Unique Constraints
    multi_unique: Dict[str, List[Dict[str, Any]]] = {}
    try:
        multi_unique = insp.get_multi_unique_constraints(schema=schema)
    except (NotImplementedError, AttributeError, Exception):
        for name in table_names:
            try:
                multi_unique[name] = insp.get_unique_constraints(name, schema=schema)
            except Exception:
                multi_unique[name] = []

    def _normalize_multi_dict(d: Dict[Any, Any]) -> Dict[str, Any]:
        norm: Dict[str, Any] = {}
        for k, v in d.items():
            if isinstance(k, tuple) and len(k) >= 2:
                norm[k[1]] = v
            else:
                norm[k] = v
        return norm

    multi_cols = _normalize_multi_dict(multi_cols)
    multi_pks = _normalize_multi_dict(multi_pks)
    multi_fks = _normalize_multi_dict(multi_fks)
    multi_unique = _normalize_multi_dict(multi_unique)

    # Dialects like SQLite exclude views from get_multi_columns. Ensure view columns are populated.
    for name in all_entity_names:
        if name not in multi_cols or not multi_cols[name]:
            try:
                entity_cols = insp.get_columns(name, schema=schema)
                if entity_cols:
                    multi_cols[name] = entity_cols
            except Exception:
                pass

    # Index of reflected entity names for dangling FK verification
    # Store both raw names and lowercase names to handle cross-dialect casing
    entity_name_set = set(all_entity_names)
    entity_name_lower = {n.lower(): n for n in all_entity_names}

    # Build ReflectedTable objects
    tables_by_name: Dict[str, ReflectedTable] = {}
    for name in all_entity_names:
        is_view = name in view_names
        kind = "view" if is_view else "table"

        pk_info = multi_pks.get(name) or {}
        pk_cols = set(pk_info.get("constrained_columns") or [])

        # Collect columns with FKs in this table
        table_fks = multi_fks.get(name) or []
        fk_cols = set()
        for fk in table_fks:
            for c in fk.get("constrained_columns") or []:
                fk_cols.add(c)

        # Collect single-column unique constraints
        unique_cols = set()
        for u in multi_unique.get(name) or []:
            u_cols = u.get("column_names") or []
            if len(u_cols) == 1:
                unique_cols.add(u_cols[0])

        col_objs: List[ReflectedColumn] = []
        raw_cols = multi_cols.get(name) or []
        for c_dict in raw_cols:
            c_name = c_dict.get("name", "")
            try:
                type_str = str(c_dict.get("type", "UNKNOWN"))
            except Exception:
                type_str = "UNKNOWN"

            nullable = bool(c_dict.get("nullable", True))
            is_pk = c_name in pk_cols
            is_fk = c_name in fk_cols
            is_unique = (c_name in unique_cols) or bool(c_dict.get("unique", False))

            col_objs.append(ReflectedColumn(
                name=c_name,
                col_type=type_str,
                nullable=nullable,
                is_pk=is_pk,
                is_fk=is_fk,
                is_unique=is_unique
            ))

        refl_table = ReflectedTable(name=name, schema=schema, kind=kind, columns=col_objs)
        tables_by_name[name] = refl_table
        result.tables.append(refl_table)

    # Build ReflectedRelationship objects
    rel_counter = 1
    for src_name in table_names:
        table_fks = multi_fks.get(src_name) or []
        for fk in table_fks:
            target_raw = fk.get("referred_table")
            if not target_raw:
                continue

            # Resolve target table in entity list
            target_table_name = target_raw
            if target_raw not in entity_name_set and target_raw.lower() in entity_name_lower:
                target_table_name = entity_name_lower[target_raw.lower()]

            # Check Dangling FK
            if target_table_name not in entity_name_set:
                c_name = fk.get("name") or f"fk_{src_name}_{target_raw}"
                result.warnings.append(
                    f"Dangling foreign key '{c_name}' in table '{src_name}': referenced target '{target_raw}' does not exist in reflected schema."
                )
                continue

            src_cols = list(fk.get("constrained_columns") or [])
            tgt_cols = list(fk.get("referred_columns") or [])
            ref_schema = fk.get("referred_schema") or schema
            c_name = fk.get("name")

            rel_id = f"rel_{src_name}_{target_table_name}_{rel_counter}"
            rel_counter += 1

            result.relationships.append(ReflectedRelationship(
                id=rel_id,
                kind="foreign_key",
                source_table=src_name,
                source_schema=schema,
                source_columns=src_cols,
                target_table=target_table_name,
                target_schema=ref_schema,
                target_columns=tgt_cols,
                constraint_name=c_name
            ))

    return result


# ── Inferred Relationship Engine ──────────────────────────────────────────────

GENERIC_COLUMN_NAMES = {
    "id", "code", "status", "name", "type", "created_at", "updated_at",
    "key", "value", "state", "description", "paid", "valid", "solid",
    "guid", "uuid", "active", "enabled", "deleted", "is_active"
}


def _get_table_name_variations(table_name: str) -> Set[str]:
    raw = table_name.lower()
    clean = raw.replace("_", "").replace("-", "")
    variations = {raw, clean}

    # Standard English plural suffix rules without over-stripping
    if raw.endswith("ies") and len(raw) > 3:
        sing = raw[:-3] + "y"
        variations.add(sing)
        variations.add(sing.replace("_", "").replace("-", ""))
    elif raw.endswith(("sses", "shes", "ches", "xes", "zes")) and len(raw) > 4:
        sing = raw[:-2]
        variations.add(sing)
        variations.add(sing.replace("_", "").replace("-", ""))
    elif raw.endswith("s") and not raw.endswith(("ss", "us", "is", "as", "os")) and len(raw) > 2:
        sing = raw[:-1]
        variations.add(sing)
        variations.add(sing.replace("_", "").replace("-", ""))

    return variations


def detect_inferred_relationships(
    tables: List[ReflectedTable],
    existing_relationships: List[ReflectedRelationship]
) -> List[ReflectedRelationship]:
    """
    Infers candidate relationships based on naming conventions (e.g. customer_id, customerId -> customers.id).
    Strict constraints:
    - Target table must have a single-column primary key.
    - Column must NOT already be part of a real foreign key in source_table.
    - Match must be unambiguous (exactly 1 candidate target table).
    - Generic names (id, code, status, name, paid, valid, etc.) are ignored.
    """
    inferred: List[ReflectedRelationship] = []

    # Map existing FK covered columns: (source_table, column_name)
    fk_covered: Set[Tuple[str, str]] = set()
    for rel in existing_relationships:
        for c in rel.source_columns:
            fk_covered.add((rel.source_table, c))

    # Index candidate targets by normalized names
    # e.g. "customers" -> target_table, "customer" -> target_table
    target_candidates: Dict[str, List[ReflectedTable]] = {}
    for t in tables:
        if t.kind == "view":
            continue
        pk_cols = [c for c in t.columns if c.is_pk]
        if len(pk_cols) == 1:
            for key in _get_table_name_variations(t.name):
                target_candidates.setdefault(key, [])
                if t not in target_candidates[key]:
                    target_candidates[key].append(t)

    rel_idx = 1
    for src in tables:
        for col in src.columns:
            if col.is_pk or (src.name, col.name) in fk_covered:
                continue

            col_raw = col.name.lower()
            if col_raw in GENERIC_COLUMN_NAMES:
                continue

            # Candidate prefixes e.g. customer_id -> "customer", customerId -> "customer"
            candidate_keys = []
            if col_raw.endswith("_id") and len(col_raw) > 3:
                candidate_keys.append(col_raw[:-3])
            elif col.name.endswith("Id") and len(col.name) > 2 and col.name[:-2].isidentifier():
                candidate_keys.append(col.name[:-2].lower())

            matching_targets: List[ReflectedTable] = []
            for k in candidate_keys:
                clean_k = k.replace("_", "")
                targets = target_candidates.get(k) or target_candidates.get(clean_k) or []
                for tgt in targets:
                    if tgt.name != src.name and tgt not in matching_targets:
                        matching_targets.append(tgt)

            # Require unambiguous single match
            if len(matching_targets) == 1:
                target = matching_targets[0]
                target_pk = [c for c in target.columns if c.is_pk][0]

                inferred.append(ReflectedRelationship(
                    id=f"inferred_{src.name}_{target.name}_{rel_idx}",
                    kind="inferred",
                    source_table=src.name,
                    source_schema=src.schema,
                    source_columns=[col.name],
                    target_table=target.name,
                    target_schema=target.schema,
                    target_columns=[target_pk.name],
                    confidence=0.85,
                    reason=f"Column '{col.name}' matches primary key '{target_pk.name}' of table '{target.name}'"
                ))
                rel_idx += 1

    return inferred


# ── Catalog Synchronization Engine (D1 / D2) ───────────────────────────────────

def sync_schema_catalog(
    db: Session,
    db_conn: models.DatabaseConnection,
    schema_name: Optional[str],
    reflected: ReflectedSchemaResult
) -> models.DatabaseSchema:
    """
    Atomically syncs the reflected graph into database_schemas, table_metadata,
    column_metadata, and table_relationships models within a single database transaction.
    """
    target_schema_name = schema_name or default_schema_for(db_conn)

    # 1. Load or initialize DatabaseSchema record
    db_schema = db.query(models.DatabaseSchema).filter(
        models.DatabaseSchema.connection_id == db_conn.id,
        models.DatabaseSchema.schema_name == target_schema_name
    ).first()

    now_time = datetime.now(timezone.utc)

    if not db_schema:
        db_schema = models.DatabaseSchema(
            connection_id=db_conn.id,
            schema_name=target_schema_name,
            last_sync=now_time
        )
        db.add(db_schema)
        db.flush()
    else:
        db_schema.last_sync = now_time
        # Clean existing children in strict cascade order: ColumnMetadata, TableRelationship, then TableMetadata
        old_table_ids = [
            t.id for t in db.query(models.TableMetadata.id)
            .filter(models.TableMetadata.schema_id == db_schema.id).all()
        ]
        if old_table_ids:
            db.query(models.ColumnMetadata).filter(
                models.ColumnMetadata.table_id.in_(old_table_ids)
            ).delete(synchronize_session=False)

        db.query(models.TableRelationship).filter(
            models.TableRelationship.schema_id == db_schema.id
        ).delete(synchronize_session=False)

        db.query(models.TableMetadata).filter(
            models.TableMetadata.schema_id == db_schema.id
        ).delete(synchronize_session=False)

        db.flush()

    # 2. Persist TableMetadata & ColumnMetadata
    pii_patterns = re.compile(r"(email|password|secret|ssn|token|phone|credit|card|cvv|hash|salary|auth)", re.IGNORECASE)

    table_id_map: Dict[str, int] = {}
    for tbl in reflected.tables:
        tbl_meta = models.TableMetadata(
            schema_id=db_schema.id,
            table_name=tbl.name,
            kind=tbl.kind,
            semantic_description=f"{tbl.kind.capitalize()} {tbl.name} in {db_conn.name}",
            is_fact_table=bool(re.search(r"(log|event|order|transaction|sale|history|metric)", tbl.name, re.IGNORECASE)),
            row_count_estimate=0
        )
        db.add(tbl_meta)
        db.flush()
        table_id_map[tbl.name] = tbl_meta.id

        for col in tbl.columns:
            is_pii = bool(pii_patterns.search(col.name))
            col_meta = models.ColumnMetadata(
                table_id=tbl_meta.id,
                column_name=col.name,
                data_type=col.type,
                is_pii=is_pii,
                is_primary_key=col.is_pk,
                is_foreign_key=col.is_fk,
                is_nullable=col.nullable,
                is_unique=col.is_unique,
                foreign_key_target=None
            )
            db.add(col_meta)

    # 3. Persist TableRelationship records (foreign_key kind only in catalog)
    for rel in reflected.relationships:
        if rel.kind == "foreign_key":
            rel_rec = models.TableRelationship(
                schema_id=db_schema.id,
                kind="foreign_key",
                constraint_name=rel.constraint_name,
                source_table=rel.source_table,
                source_schema=rel.source_schema,
                source_columns=rel.source_columns,
                target_table=rel.target_table,
                target_schema=rel.target_schema,
                target_columns=rel.target_columns
            )
            db.add(rel_rec)

    db.commit()
    db.refresh(db_schema)
    return db_schema


def load_erd_from_catalog(
    db: Session,
    db_conn: models.DatabaseConnection,
    schema_name: Optional[str]
) -> Optional[Dict[str, Any]]:
    """
    Loads ERD data directly from cached catalog tables (DatabaseSchema, TableMetadata,
    ColumnMetadata, TableRelationship). Returns None if not cached.
    """
    target_schema_name = schema_name or default_schema_for(db_conn)

    db_schema = db.query(models.DatabaseSchema).filter(
        models.DatabaseSchema.connection_id == db_conn.id,
        models.DatabaseSchema.schema_name == target_schema_name
    ).first()

    if not db_schema:
        return None

    tables_out: List[Dict[str, Any]] = []
    for tbl in sorted(db_schema.tables, key=lambda t: t.table_name):
        cols_out: List[Dict[str, Any]] = []
        for c in tbl.columns:
            cols_out.append({
                "name": c.column_name,
                "type": c.data_type,
                "nullable": c.is_nullable if c.is_nullable is not None else True,
                "is_pk": bool(c.is_primary_key),
                "is_fk": bool(c.is_foreign_key),
                "is_unique": bool(c.is_unique)
            })

        table_id = (
            f"{db_schema.schema_name}.{tbl.table_name}"
            if db_schema.schema_name and db_schema.schema_name not in ("public", default_schema_for(db_conn))
            else tbl.table_name
        )
        tables_out.append({
            "id": table_id,
            "name": tbl.table_name,
            "schema": db_schema.schema_name,
            "kind": getattr(tbl, "kind", "table") or "table",
            "columns": cols_out
        })

    relationships_out: List[Dict[str, Any]] = []
    rel_rows = db.query(models.TableRelationship).filter(
        models.TableRelationship.schema_id == db_schema.id
    ).all()

    for idx, r in enumerate(rel_rows, 1):
        relationships_out.append({
            "id": f"rel_{r.source_table}_{r.target_table}_{idx}",
            "kind": r.kind,
            "constraint_name": r.constraint_name,
            "source_table": r.source_table,
            "source_columns": r.source_columns or [],
            "target_table": r.target_table,
            "target_columns": r.target_columns or []
        })

    return {
        "database_id": db_conn.id,
        "dialect": (db_conn.db_type or "sqlite").lower(),
        "schema": db_schema.schema_name,
        "last_sync": db_schema.last_sync,
        "source": "catalog",
        "tables": tables_out,
        "relationships": relationships_out,
        "warnings": []
    }


def sync_catalog_for_connection_best_effort(connection_id: int, bind: Any = None) -> bool:
    """Reflect a relational connection and persist it into the metadata catalog.

    Intended to run as a background task right after a connection is added so
    ERD / schema lookups hit a warm catalog row under ``default_schema_for``.
    Best-effort: never raises, logs only exception class names, and always
    disposes the temporary NullPool engine. Returns True on success.
    """
    from sqlalchemy.orm import sessionmaker

    try:
        if bind is None:
            from database import SessionLocal
            session = SessionLocal()
        else:
            session = sessionmaker(bind=bind, autoflush=False, autocommit=False)()
    except Exception as exc:
        logger.warning("Background catalog sync could not open a session (%s)", type(exc).__name__)
        return False

    engine = None
    try:
        db_conn = session.get(models.DatabaseConnection, connection_id)
        if db_conn is None:
            return False
        db_type = (db_conn.db_type or "").lower()
        if db_type not in ("sqlite", "postgresql", "mysql", "mariadb"):
            return False
        conn_url = build_erd_connection_url(db_conn)
        engine = create_erd_engine(conn_url, db_type)
        reflected = reflect_schema(engine, schema=None)
        sync_schema_catalog(session, db_conn, None, reflected)
        return True
    except Exception as exc:
        logger.warning("Background catalog sync failed for a connection (%s)", type(exc).__name__)
        try:
            session.rollback()
        except Exception:
            pass
        return False
    finally:
        if engine is not None:
            try:
                engine.dispose()
            except Exception:
                pass
        try:
            session.close()
        except Exception:
            pass
