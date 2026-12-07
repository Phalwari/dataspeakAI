"""Remote cloud database loaders for `$0` production demo seeding.

Populates:
- PostgreSQL (Neon free tier): `cloudpulse_billing`, `medvista_clinical_ops`
- MySQL (TiDB Cloud Serverless / Aiven Free MySQL): `northstar_ops`
- MongoDB (MongoDB Atlas M0): `cloudpulse_telemetry`
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

try:
    import certifi
except ImportError:  # pragma: no cover
    certifi = None  # type: ignore[assignment]


_ISO_TS_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)
_MYSQL_STRIP_SSL_PARAMS = {"ssl-mode", "sslmode", "ssl", "tls", "ssl_verify_cert"}


def _default_ca_path() -> Optional[str]:
    if certifi is not None:
        return certifi.where()
    return None


def normalize_cloud_db_url(
    raw_url: str,
    expected_dialect: str,
) -> Tuple[str, Dict[str, Any]]:
    """Normalize a cloud DB URI and return `(normalized_url, connect_args)`."""
    cleaned = (raw_url or "").strip().strip("\"'")
    if not cleaned:
        raise ValueError(f"Database URL for '{expected_dialect}' cannot be empty.")

    dialect = expected_dialect.lower().strip()
    if dialect == "mongodb":
        if not (cleaned.startswith("mongodb://") or cleaned.startswith("mongodb+srv://")):
            raise ValueError("MongoDB URI must start with mongodb:// or mongodb+srv://")
        return cleaned, {}

    url_obj = make_url(cleaned)
    backend = url_obj.get_backend_name().lower()
    query = dict(url_obj.query or {})
    connect_args: Dict[str, Any] = {}

    if dialect == "postgresql":
        if backend not in ("postgresql", "postgres"):
            raise ValueError(f"Expected PostgreSQL URI, got backend '{backend}'.")
        url_obj = url_obj.set(drivername="postgresql+psycopg2")
        host_lower = (url_obj.host or "").lower()
        is_local = host_lower in ("localhost", "127.0.0.1", "::1")
        if not is_local and "sslmode" not in {k.lower() for k in query}:
            query["sslmode"] = "require"
        url_obj = url_obj.set(query=query)
        return url_obj.render_as_string(hide_password=False), connect_args

    if dialect in ("mysql", "mariadb"):
        if backend not in ("mysql", "mariadb"):
            raise ValueError(f"Expected MySQL URI, got backend '{backend}'.")
        url_obj = url_obj.set(drivername="mysql+pymysql")

        ssl_requested = False
        filtered_query: Dict[str, Any] = {}
        for k, v in query.items():
            kl = k.lower()
            if kl in _MYSQL_STRIP_SSL_PARAMS:
                ssl_requested = True
            else:
                filtered_query[k] = v

        host_lower = (url_obj.host or "").lower()
        is_local = host_lower in ("localhost", "127.0.0.1", "::1")
        if (ssl_requested or not is_local) and "ssl_ca" not in {k.lower() for k in filtered_query}:
            ca_path = _default_ca_path()
            if ca_path:
                connect_args["ssl"] = {"ca": ca_path}
            else:
                connect_args["ssl"] = {}

        url_obj = url_obj.set(query=filtered_query)
        return url_obj.render_as_string(hide_password=False), connect_args

    if dialect == "sqlite":
        if backend != "sqlite":
            raise ValueError(f"Expected SQLite URI, got backend '{backend}'.")
        return url_obj.render_as_string(hide_password=False), connect_args

    raise ValueError(f"Unsupported remote dialect '{expected_dialect}'.")


def _topological_sort_tables(
    tables: List[str],
    fk_deps: Dict[str, Set[str]],
) -> List[str]:
    """Order tables so referenced parent tables come before child tables."""
    remaining = set(tables)
    ordered: List[str] = []
    while remaining:
        ready = sorted(t for t in remaining if not (fk_deps.get(t, set()) & remaining - {t}))
        if not ready:
            ready = [sorted(remaining)[0]]
        for t in ready:
            ordered.append(t)
            remaining.remove(t)
    return ordered


def _quote_ident(name: str, dialect: str) -> str:
    if dialect in ("mysql", "mariadb"):
        return f"`{name.replace('`', '``')}`"
    return f'"{name.replace(chr(34), chr(34) * 2)}"'


def _translate_column_type(
    sqlite_type: str,
    dialect: str,
    is_key: bool,
) -> str:
    upper = (sqlite_type or "TEXT").strip().upper()
    if dialect == "postgresql":
        if "INT" in upper:
            return "INTEGER"
        if any(tok in upper for tok in ("REAL", "FLOAT", "DOUBLE", "NUM", "DEC")):
            return "DOUBLE PRECISION"
        return "TEXT"

    if dialect in ("mysql", "mariadb"):
        if "INT" in upper:
            return "INT"
        if any(tok in upper for tok in ("REAL", "FLOAT", "DOUBLE", "NUM", "DEC")):
            return "DOUBLE"
        return "VARCHAR(255)" if is_key else "TEXT"

    return upper


def _read_sqlite_fixture(
    sqlite_path: Path,
) -> Tuple[List[str], Dict[str, List[Dict[str, Any]]], Dict[str, List[Dict[str, Any]]], Dict[str, List[Tuple[str, ...]]]]:
    """Read schema metadata and rows from a deterministic SQLite fixture."""
    conn = sqlite3.connect(str(sqlite_path))
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    try:
        table_rows = cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid"
        ).fetchall()
        raw_tables = [r[0] for r in table_rows]

        columns_by_table: Dict[str, List[Dict[str, Any]]] = {}
        fks_by_table: Dict[str, List[Dict[str, Any]]] = {}
        fk_deps: Dict[str, Set[str]] = {}
        rows_by_table: Dict[str, List[Tuple[str, ...]]] = {}
        col_names_by_table: Dict[str, List[str]] = {}

        for tbl in raw_tables:
            cols = cur.execute(f'PRAGMA table_info("{tbl}")').fetchall()
            fks = cur.execute(f'PRAGMA foreign_key_list("{tbl}")').fetchall()
            col_list = [
                {
                    "name": c[1],
                    "type": c[2] or "TEXT",
                    "notnull": bool(c[3]),
                    "pk": int(c[5]) > 0,
                }
                for c in cols
            ]
            fk_list = [
                {
                    "table": fk[2],
                    "from": fk[3],
                    "to": fk[4],
                }
                for fk in fks
            ]
            columns_by_table[tbl] = col_list
            fks_by_table[tbl] = fk_list
            fk_deps[tbl] = {fk["table"] for fk in fk_list}
            col_names_by_table[tbl] = [c["name"] for c in col_list]

            data = cur.execute(f'SELECT * FROM "{tbl}"').fetchall()
            rows_by_table[tbl] = [tuple(r[c] for c in col_names_by_table[tbl]) for r in data]

        ordered = _topological_sort_tables(raw_tables, fk_deps)
        return ordered, columns_by_table, fks_by_table, {
            tbl: [
                dict(zip(col_names_by_table[tbl], row))
                for row in rows_by_table[tbl]
            ]
            for tbl in ordered
        }
    finally:
        conn.close()


def _build_create_table_sql(
    table_name: str,
    columns: List[Dict[str, Any]],
    fks: List[Dict[str, Any]],
    dialect: str,
) -> str:
    fk_cols = {fk["from"] for fk in fks}
    pk_cols = [c["name"] for c in columns if c["pk"]]
    col_defs: List[str] = []

    for col in columns:
        is_key = col["pk"] or (col["name"] in fk_cols)
        sql_type = _translate_column_type(col["type"], dialect, is_key=is_key)
        parts = [_quote_ident(col["name"], dialect), sql_type]
        if col["notnull"] or col["pk"]:
            parts.append("NOT NULL")
        col_defs.append(" ".join(parts))

    if pk_cols:
        pk_list = ", ".join(_quote_ident(c, dialect) for c in pk_cols)
        col_defs.append(f"PRIMARY KEY ({pk_list})")

    for fk in fks:
        col_defs.append(
            f"FOREIGN KEY ({_quote_ident(fk['from'], dialect)}) "
            f"REFERENCES {_quote_ident(fk['table'], dialect)}({_quote_ident(fk['to'], dialect)})"
        )

    joined = ",\n  ".join(col_defs)
    return f"CREATE TABLE IF NOT EXISTS {_quote_ident(table_name, dialect)} (\n  {joined}\n)"


def populate_remote_relational_db(
    sqlite_path: Path,
    target_url: str,
    dialect: str,
    reset: bool = False,
    batch_size: int = 500,
) -> Dict[str, int]:
    """Create tables and bulk-insert deterministic fixture data into PostgreSQL, MySQL, or SQLite."""
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    norm_url, connect_args = normalize_cloud_db_url(target_url, dialect)
    ordered_tables, cols_by_tbl, fks_by_tbl, rows_by_tbl = _read_sqlite_fixture(sqlite_path)

    engine = create_engine(norm_url, connect_args=connect_args, pool_pre_ping=True)
    inserted_counts: Dict[str, int] = {}
    try:
        with engine.begin() as conn:
            if reset:
                if dialect in ("mysql", "mariadb"):
                    conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
                    for tbl in reversed(ordered_tables):
                        conn.execute(text(f"DROP TABLE IF EXISTS {_quote_ident(tbl, dialect)}"))
                    conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))
                elif dialect == "sqlite":
                    for tbl in reversed(ordered_tables):
                        conn.execute(text(f"DROP TABLE IF EXISTS {_quote_ident(tbl, dialect)}"))
                else:
                    for tbl in reversed(ordered_tables):
                        conn.execute(text(f"DROP TABLE IF EXISTS {_quote_ident(tbl, dialect)} CASCADE"))

            for tbl in ordered_tables:
                ddl = _build_create_table_sql(tbl, cols_by_tbl[tbl], fks_by_tbl[tbl], dialect)
                conn.execute(text(ddl))

                rows = rows_by_tbl.get(tbl, [])
                if not reset:
                    existing = conn.execute(
                        text(f"SELECT COUNT(*) FROM {_quote_ident(tbl, dialect)}")
                    ).scalar()
                    if existing and int(existing) > 0:
                        inserted_counts[tbl] = int(existing)
                        continue

                if rows:
                    col_names = [c["name"] for c in cols_by_tbl[tbl]]
                    cols_sql = ", ".join(_quote_ident(c, dialect) for c in col_names)
                    quoted_tbl = _quote_ident(tbl, dialect)
                    # Cap bind params per multi-row INSERT at 900 (safe on SQLite/Postgres/MySQL)
                    max_rows_per_stmt = max(1, min(batch_size, 900 // max(1, len(col_names))))
                    for i in range(0, len(rows), max_rows_per_stmt):
                        chunk = rows[i : i + max_rows_per_stmt]
                        value_tuples: List[str] = []
                        flat_params: Dict[str, Any] = {}
                        for r_idx, row_dict in enumerate(chunk):
                            row_placeholders = []
                            for c_idx, col_name in enumerate(col_names):
                                param_key = f"r{r_idx}_c{c_idx}"
                                row_placeholders.append(f":{param_key}")
                                flat_params[param_key] = row_dict.get(col_name)
                            value_tuples.append(f"({', '.join(row_placeholders)})")
                        multi_sql = f"INSERT INTO {quoted_tbl} ({cols_sql}) VALUES {', '.join(value_tuples)}"
                        conn.execute(text(multi_sql), flat_params)
                inserted_counts[tbl] = len(rows)
    finally:
        engine.dispose()

    return inserted_counts


def _convert_iso_dates(obj: Any) -> Any:
    """Recursively convert ISO-8601 timestamp strings into UTC-aware datetime objects."""
    if isinstance(obj, dict):
        return {k: _convert_iso_dates(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_convert_iso_dates(v) for v in obj]
    if isinstance(obj, str) and _ISO_TS_RE.match(obj):
        iso_str = obj[:-1] + "+00:00" if obj.endswith("Z") else obj
        return datetime.fromisoformat(iso_str).astimezone(timezone.utc)
    return obj


def populate_remote_mongodb(
    mongo_fixture_path: Path,
    mongo_uri: str,
    db_name: str,
    reset: bool = False,
    batch_size: int = 500,
) -> Dict[str, int]:
    """Populate a remote MongoDB Atlas database from the deterministic JSON fixture."""
    import json
    import pymongo

    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    norm_uri, _ = normalize_cloud_db_url(mongo_uri, "mongodb")
    raw_payload = json.loads(mongo_fixture_path.read_text(encoding="utf-8"))
    if isinstance(raw_payload, dict) and isinstance(raw_payload.get("databases"), dict):
        databases = raw_payload["databases"]
        if db_name in databases and isinstance(databases[db_name], dict):
            raw_collections = databases[db_name]
        elif len(databases) == 1:
            raw_collections = next(iter(databases.values()))
        else:
            raise ValueError(f"Mongo fixture missing database '{db_name}' in 'databases' map.")
    else:
        raw_collections = raw_payload

    if not isinstance(raw_collections, dict):
        raise ValueError("Mongo fixture must resolve to a mapping of collection name -> document list.")

    client = pymongo.MongoClient(norm_uri, serverSelectionTimeoutMS=10000)
    counts: Dict[str, int] = {}
    try:
        mdb = client[db_name]
        for coll_name, docs in raw_collections.items():
            if not isinstance(docs, list):
                raise ValueError(f"Expected list of documents for collection '{coll_name}', got {type(docs).__name__}.")
            coll = mdb[coll_name]
            if reset:
                coll.drop()
            elif coll.count_documents({}) > 0:
                counts[coll_name] = coll.count_documents({})
                continue

            if docs:
                converted = [_convert_iso_dates(dict(doc)) for doc in docs]
                for i in range(0, len(converted), batch_size):
                    coll.insert_many(converted[i : i + batch_size], ordered=False)
            counts[coll_name] = len(docs)
    finally:
        client.close()

    return counts
