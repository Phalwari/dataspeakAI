"""Normalized relational metadata discovery; catalog objects contain no row data."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import bindparam, inspect, text
from sqlalchemy.engine.reflection import ObjectKind
from sqlalchemy.exc import SQLAlchemyError

from services.insights.budget import savepoint_guard


@dataclass(frozen=True)
class ForeignKey:
    columns: tuple[str, ...]
    referred_table: str
    referred_columns: tuple[str, ...]
    referred_schema: str | None = None


@dataclass(frozen=True)
class Column:
    name: str
    declared_type: str
    nullable: bool
    primary_key_position: int = 0


@dataclass(frozen=True)
class Table:
    name: str
    kind: str
    columns: tuple[Column, ...]
    primary_key: tuple[str, ...]
    foreign_keys: tuple[ForeignKey, ...]
    row_estimate: int | None = None


@dataclass(frozen=True)
class Catalog:
    dialect: str
    schema: str | None
    tables: tuple[Table, ...]
    version: str
    truncated: bool = False
    skipped_tables: int = 0

    def table(self, name: str) -> Table | None:
        return next((table for table in self.tables if table.name == name), None)


def _catalog_digest(dialect: str, schema: str | None, tables: tuple[Table, ...]) -> str:
    payload = {
        "dialect": dialect,
        "schema": schema,
        "tables": [
            {
                "name": table.name,
                "kind": table.kind,
                "columns": [
                    (column.name, column.declared_type, column.nullable, column.primary_key_position)
                    for column in table.columns
                ],
                "primary_key": table.primary_key,
                "foreign_keys": [
                    (fk.columns, fk.referred_schema, fk.referred_table, fk.referred_columns)
                    for fk in table.foreign_keys
                ],
            }
            for table in tables
        ],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _row_estimate(bind: Any, dialect: str, schema: str | None, table_name: str) -> int | None:
    """Read an engine-maintained estimate when available; never count an entire table."""
    if dialect == "postgresql":
        statement = text(
            "SELECT c.reltuples::bigint "
            "FROM pg_class AS c JOIN pg_namespace AS n ON n.oid = c.relnamespace "
            "WHERE n.nspname = COALESCE(:schema_name, current_schema()) "
            "AND c.relname = :table_name AND c.relkind IN ('r', 'p', 'm')"
        )
        params = {"schema_name": schema, "table_name": table_name}
    elif dialect in {"mysql", "mariadb"}:
        statement = text(
            "SELECT table_rows FROM information_schema.tables "
            "WHERE table_schema = COALESCE(:schema_name, DATABASE()) "
            "AND table_name = :table_name AND table_type = 'BASE TABLE'"
        )
        params = {"schema_name": schema, "table_name": table_name}
    else:
        # SQLite exposes no safe low-cost row estimate through its catalog.
        return None
    try:
        value = bind.execute(statement, params).scalar_one_or_none()
        if value is None:
            return None
        estimate = int(value)
        return estimate if estimate >= 0 else None
    except (SQLAlchemyError, TypeError, ValueError, OverflowError):
        return None


def _bulk_row_estimates(bind: Any, dialect: str, schema: str | None) -> dict[str, int]:
    """One catalog query for every table's engine-maintained row estimate."""
    if dialect == "postgresql":
        statement = text(
            "SELECT c.relname, c.reltuples::bigint "
            "FROM pg_class AS c JOIN pg_namespace AS n ON n.oid = c.relnamespace "
            "WHERE n.nspname = COALESCE(:schema_name, current_schema()) AND c.relkind IN ('r', 'p', 'm')"
        )
    elif dialect in {"mysql", "mariadb"}:
        statement = text(
            "SELECT table_name, table_rows FROM information_schema.tables "
            "WHERE table_schema = COALESCE(:schema_name, DATABASE()) AND table_type = 'BASE TABLE'"
        )
    else:
        return {}
    try:
        with savepoint_guard(bind):
            rows = bind.execute(statement, {"schema_name": schema}).all()
    except (SQLAlchemyError, TypeError, ValueError):
        return {}
    estimates: dict[str, int] = {}
    for name, value in rows:
        try:
            estimate = int(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if estimate >= 0:  # Postgres reports -1 for tables never analysed.
            estimates[str(name)] = estimate
    return estimates


def _information_schema_columns(
    bind: Any, dialect: str, schema: str | None, names: list[str],
) -> dict[str, list[dict[str, Any]]]:
    """Column names and types from information_schema, which any reader may query.

    Some read-only roles cannot read the system tables SQLAlchemy joins for
    reflection (a public Postgres server denies pg_collation), so every table
    looks unreadable; information_schema still lists the columns they can select.
    """
    if dialect == "postgresql":
        current = "current_schema()"
    elif dialect in {"mysql", "mariadb"}:
        current = "DATABASE()"
    else:
        return {}
    statement = text(
        "SELECT table_name, column_name, data_type, is_nullable FROM information_schema.columns "
        f"WHERE table_schema = COALESCE(:schema_name, {current}) AND table_name IN :names "
        "ORDER BY table_name, ordinal_position"
    ).bindparams(bindparam("names", expanding=True))
    try:
        with savepoint_guard(bind):
            rows = bind.execute(statement, {"schema_name": schema, "names": names}).all()
    except SQLAlchemyError:
        return {}
    columns: dict[str, list[dict[str, Any]]] = {}
    for table_name, column_name, data_type, is_nullable in rows:
        columns.setdefault(str(table_name), []).append({
            "name": str(column_name),
            "type": str(data_type or "UNKNOWN").upper(),
            "nullable": str(is_nullable).upper() != "NO",
        })
    return columns


def _bulk_reflect(inspector: Any, bind: Any, method: str, schema: str | None, names: list[str]) -> dict[str, Any] | None:
    """get_multi_* for the chosen tables in one call, or None when the role cannot read it."""
    try:
        with savepoint_guard(bind):
            found = getattr(inspector, method)(schema=schema, filter_names=names, kind=ObjectKind.ANY)
    except Exception:
        return None
    return {str(key[1] if isinstance(key, tuple) else key): value for key, value in found.items()}


def discover_sql_catalog(
    bind: Any,
    *,
    schema: str | None = None,
    max_tables: int = 100,
) -> Catalog:
    """Discover tables, views, declared types, PKs and FKs without selecting row values.

    Metadata is read in bulk (a handful of queries, not several per table), and each
    read runs in its own savepoint so one refused query cannot abort the rest.
    """
    if max_tables < 1:
        raise ValueError("max_tables must be positive")
    inspector = inspect(bind)
    dialect = str(inspector.bind.dialect.name).lower()
    table_names = set(inspector.get_table_names(schema=schema))
    try:
        view_names = set(inspector.get_view_names(schema=schema))
    except (NotImplementedError, AttributeError):
        view_names = set()
    all_names = sorted(table_names | view_names, key=lambda value: (value.casefold(), value))
    truncated = len(all_names) > max_tables
    estimates = _bulk_row_estimates(bind, dialect, schema)
    if truncated:
        # Too many objects: keep base tables over views, then the largest tables,
        # instead of whichever names come first alphabetically.
        ranked = sorted(
            all_names,
            key=lambda value: (value in view_names, -estimates.get(value, 0), value.casefold(), value),
        )
        selected = sorted(ranked[:max_tables], key=lambda value: (value.casefold(), value))
    else:
        selected = all_names

    bulk_columns = _bulk_reflect(inspector, bind, "get_multi_columns", schema, selected)
    if bulk_columns is None:
        bulk_columns = _information_schema_columns(bind, dialect, schema, selected) or None
    bulk_pks = _bulk_reflect(inspector, bind, "get_multi_pk_constraint", schema, selected) or {}
    bulk_fks = _bulk_reflect(inspector, bind, "get_multi_foreign_keys", schema, selected) or {}

    tables: list[Table] = []
    skipped = 0
    for name in selected:
        raw_columns = (bulk_columns or {}).get(name)
        if not raw_columns:
            try:
                with savepoint_guard(bind):
                    raw_columns = inspector.get_columns(name, schema=schema)
            except Exception:
                raw_columns = None
        if not raw_columns:
            # One unreadable table (missing storage engine, revoked grant) must not
            # make the whole catalog unusable; it is skipped without driver text.
            skipped += 1
            continue
        pk_info = bulk_pks.get(name) or {}
        pk_names = tuple(pk_info.get("constrained_columns") or ())
        pk_positions = {column_name: index + 1 for index, column_name in enumerate(pk_names)}
        columns = tuple(
            Column(
                name=str(item["name"]),
                declared_type=str(item.get("type") or "UNKNOWN"),
                nullable=bool(item.get("nullable", True)),
                primary_key_position=pk_positions.get(str(item["name"]), 0),
            )
            for item in raw_columns
        )
        foreign_keys: list[ForeignKey] = []
        for item in bulk_fks.get(name) or ():
            local = tuple(str(value) for value in (item.get("constrained_columns") or ()))
            remote = tuple(str(value) for value in (item.get("referred_columns") or ()))
            remote_table = item.get("referred_table")
            if local and remote and remote_table and len(local) == len(remote):
                foreign_keys.append(ForeignKey(
                    columns=local,
                    referred_table=str(remote_table),
                    referred_columns=remote,
                    referred_schema=item.get("referred_schema"),
                ))
        tables.append(Table(
            name=str(name),
            kind="view" if name in view_names else "table",
            columns=columns,
            primary_key=pk_names,
            foreign_keys=tuple(foreign_keys),
            row_estimate=estimates.get(str(name)) if estimates else _row_estimate(bind, dialect, schema, str(name)),
        ))

    normalized_tables = tuple(tables)
    return Catalog(
        dialect=dialect,
        schema=schema,
        tables=normalized_tables,
        version=_catalog_digest(dialect, schema, normalized_tables),
        truncated=truncated,
        skipped_tables=skipped,
    )
