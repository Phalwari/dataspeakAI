"""Deterministic sqlglot AST Row-Level & Column-Level Security compiler (SI-2.2-A).

- Resolves trusted subject attributes strictly from server-side rls_context,
  User.rls_attributes_json, and OIDC/SCIM claims (never LLM prompts or raw query text).
- Injects parameterized literal WHERE predicates onto every protected base table
  reference across main queries, aliases, self-joins, CTEs, derived subqueries,
  and UNION/INTERSECT/EXCEPT branches BEFORE wrap_sql_with_limit() hoists CTEs.
- Enforces ColumnAccessPolicy across SELECT, WHERE, GROUP BY, HAVING, ORDER BY,
  window functions, and SELECT * (expanding wildcards when known_schema is provided,
  failing closed otherwise).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from services.connection_factory import SQLGLOT_WAREHOUSE_DIALECT_MAP


class RlsPolicyViolation(PermissionError):
    """Raised when a Row-Level Security policy cannot be satisfied (fail closed -> HTTP 403)."""


class ClsPolicyViolation(PermissionError):
    """Raised when a query references or leaks a Column-Level Security restricted column (HTTP 403)."""


@dataclass
class RlsRewriteResult:
    sql: str
    injected_predicates: List[str] = field(default_factory=list)
    blocked_columns: List[str] = field(default_factory=list)
    masked_columns: List[str] = field(default_factory=list)
    expanded_wildcards: List[str] = field(default_factory=list)


def _normalize_attr_values(raw: Any) -> List[str]:
    if raw is None:
        return []
    items = raw if isinstance(raw, (list, tuple, set)) else [raw]
    out: List[str] = []
    seen: Set[str] = set()
    for item in items:
        if item is None:
            continue
        val = str(item).strip()
        if val and val not in seen:
            out.append(val)
            seen.add(val)
    return out


def _normalize_role_set(roles: Optional[Sequence[Any]]) -> Set[str]:
    if not roles:
        return set()
    return {str(r).strip().lower() for r in roles if r is not None and str(r).strip()}


def _map_sqlglot_dialect(dialect: Optional[str]) -> Optional[str]:
    d = str(dialect or "").strip().lower()
    if d in SQLGLOT_WAREHOUSE_DIALECT_MAP:
        return SQLGLOT_WAREHOUSE_DIALECT_MAP[d]
    if "postgres" in d:
        return "postgres"
    if "mysql" in d or "mariadb" in d:
        return "mysql"
    if "sqlite" in d:
        return "sqlite"
    return None


def resolve_subject_attributes(
    *,
    user: Any = None,
    oidc_claims: Optional[Dict[str, Any]] = None,
    rls_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, List[str]]:
    """Resolve trusted subject attributes with precedence: rls_context > user + oidc_claims."""
    merged: Dict[str, List[str]] = {}

    user_attrs = getattr(user, "rls_attributes_json", None) if user is not None else None
    if isinstance(user_attrs, dict):
        for k, v in user_attrs.items():
            vals = _normalize_attr_values(v)
            if vals:
                merged[str(k).strip().lower()] = vals

    if isinstance(oidc_claims, dict):
        for k, v in oidc_claims.items():
            vals = _normalize_attr_values(v)
            if not vals:
                continue
            key = str(k).strip().lower()
            existing = merged.get(key, [])
            seen = set(existing)
            combined = list(existing)
            for item in vals:
                if item not in seen:
                    combined.append(item)
                    seen.add(item)
            merged[key] = combined

    if isinstance(rls_context, dict):
        for k, v in rls_context.items():
            vals = _normalize_attr_values(v)
            merged[str(k).strip().lower()] = vals

    return merged


def load_policies_for_database(
    db_session: Any,
    *,
    tenant_id: int,
    database_id: int,
) -> Tuple[List[Any], List[Any]]:
    """Load enabled RowAccessPolicy and ColumnAccessPolicy rows for a tenant database."""
    if db_session is None or not tenant_id or not database_id:
        return [], []
    import models

    rls_rows = (
        db_session.query(models.RowAccessPolicy)
        .filter(
            models.RowAccessPolicy.tenant_id == tenant_id,
            models.RowAccessPolicy.database_id == database_id,
            models.RowAccessPolicy.enabled.is_(True),
        )
        .all()
    )
    cls_rows = (
        db_session.query(models.ColumnAccessPolicy)
        .filter(
            models.ColumnAccessPolicy.tenant_id == tenant_id,
            models.ColumnAccessPolicy.database_id == database_id,
            models.ColumnAccessPolicy.enabled.is_(True),
        )
        .all()
    )
    return list(rls_rows), list(cls_rows)


def _unwrap_table_ref(src: Any) -> Optional[exp.Table]:
    """Unwrap exp.Subquery / exp.Paren wrappers around a base table reference."""
    curr = src
    seen_alias: Optional[exp.TableAlias] = None
    while isinstance(curr, (exp.Subquery, exp.Paren)):
        if isinstance(curr, exp.Subquery) and curr.args.get("alias") is not None and seen_alias is None:
            seen_alias = curr.args.get("alias")
        curr = curr.this
    if isinstance(curr, exp.Table):
        if seen_alias is not None and curr.args.get("alias") is None:
            curr.set("alias", seen_alias.copy())
        return curr
    return None


def _direct_tables_for_select(select_node: exp.Select) -> List[exp.Table]:
    """Collect exp.Table nodes belonging directly to this SELECT's FROM/JOIN clauses (including parenthesized tables)."""
    direct: List[exp.Table] = []
    from_clause = select_node.args.get("from_")
    if from_clause is not None:
        tbl = _unwrap_table_ref(from_clause.this)
        if tbl is not None:
            direct.append(tbl)
    for join_node in select_node.args.get("joins") or []:
        tbl = _unwrap_table_ref(join_node.this)
        if tbl is not None:
            direct.append(tbl)
    return direct


def load_known_schema(db_session: Any, database_id: int) -> Optional[Dict[str, List[str]]]:
    """Load table -> column list map from persistent DatabaseSchema catalog."""
    if db_session is None or not database_id:
        return None
    import models
    try:
        cached = (
            db_session.query(models.DatabaseSchema)
            .filter(models.DatabaseSchema.connection_id == int(database_id))
            .first()
        )
        if cached and cached.tables:
            return {
                t.table_name: [c.column_name for c in t.columns]
                for t in cached.tables
            }
    except Exception:
        return None
    return None


def _build_predicate_ast(
    table_ref: exp.Table,
    column_name: str,
    operator: str,
    values: List[str],
) -> exp.Expression:
    alias = (table_ref.alias_or_name or table_ref.name or "").strip()
    col_expr = exp.column(column_name, table=alias) if alias else exp.column(column_name)
    literals = [exp.Literal.string(v) for v in values]
    op_norm = (operator or "in").strip().lower()
    if op_norm == "eq" or len(literals) == 1:
        return exp.EQ(this=col_expr, expression=literals[0])
    return exp.In(this=col_expr, expressions=literals)


def _and_where(select_node: exp.Select, predicate: exp.Expression) -> None:
    existing_where = select_node.args.get("where")
    if existing_where is None:
        select_node.set("where", exp.Where(this=predicate))
    else:
        combined = exp.And(
            this=exp.Paren(this=existing_where.this.copy()),
            expression=exp.Paren(this=predicate),
        )
        select_node.set("where", exp.Where(this=combined))


def apply_rls_and_cls_ast(
    sql_query: str,
    *,
    policies_rls: Sequence[Any],
    policies_cls: Sequence[Any],
    subject_attributes: Optional[Dict[str, Any]] = None,
    subject_role: Optional[str] = None,
    dialect: Optional[str] = None,
    known_schema: Optional[Dict[str, List[str]]] = None,
) -> RlsRewriteResult:
    """Compile and enforce enabled RLS/CLS policies directly onto the sqlglot AST."""
    active_rls = [p for p in (policies_rls or []) if getattr(p, "enabled", True)]
    active_cls = [p for p in (policies_cls or []) if getattr(p, "enabled", True)]
    if not active_rls and not active_cls:
        return RlsRewriteResult(sql=sql_query)

    role_norm = str(subject_role or "").strip().lower()
    attrs_norm: Dict[str, List[str]] = {
        str(k).strip().lower(): _normalize_attr_values(v)
        for k, v in (subject_attributes or {}).items()
    }
    mode = os.getenv("RLS_CLS_ENFORCEMENT_MODE", "enforce").strip().lower()
    if mode not in ("enforce", "fail_closed"):
        mode = "enforce"

    glot_dialect = _map_sqlglot_dialect(dialect)
    cleaned = (sql_query or "").strip().rstrip(";").strip()
    if not cleaned:
        raise RlsPolicyViolation("Empty SQL query rejected by RLS/CLS guard.")

    try:
        statements = [s for s in sqlglot.parse(cleaned, read=glot_dialect) if s is not None]
    except ParseError as exc:
        try:
            statements = [s for s in sqlglot.parse(cleaned) if s is not None]
        except Exception:
            raise RlsPolicyViolation(f"Unparseable SQL rejected by RLS/CLS guard: {exc}") from None

    if len(statements) != 1:
        raise RlsPolicyViolation("Multi-statement SQL is strictly prohibited under active RLS/CLS policies.")

    root = statements[0]

    # Index policies by lowercase table name
    rls_by_table: Dict[str, List[Any]] = {}
    for p in active_rls:
        t_key = str(getattr(p, "table_name", "") or "").strip().lower()
        if t_key:
            rls_by_table.setdefault(t_key, []).append(p)

    deny_cls_by_table: Dict[str, Set[str]] = {}
    mask_cls_by_table: Dict[str, Set[str]] = {}
    for p in active_cls:
        allowed = _normalize_role_set(getattr(p, "allowed_roles_json", None))
        if role_norm and role_norm in allowed:
            continue
        t_key = str(getattr(p, "table_name", "") or "").strip().lower()
        c_key = str(getattr(p, "column_name", "") or "").strip().lower()
        action = str(getattr(p, "action", "deny") or "deny").strip().lower()
        if not t_key or not c_key:
            continue
        if action == "mask":
            mask_cls_by_table.setdefault(t_key, set()).add(c_key)
        else:
            deny_cls_by_table.setdefault(t_key, set()).add(c_key)

    schema_norm: Dict[str, List[str]] = {
        str(t).strip().lower(): list(cols)
        for t, cols in (known_schema or {}).items()
    }

    injected_predicates: List[str] = []
    blocked_columns: List[str] = []
    masked_columns: List[str] = []
    expanded_wildcards: List[str] = []

    # Collect CTE names mapped to their definition nodes so CTE-shadowing never hides real base tables
    # Inside a CTE's own body, a reference to its own name refers to the real base table (non-recursive).
    with_clause = root.args.get("with_")
    cte_nodes_by_name: Dict[str, exp.CTE] = {}
    if with_clause is not None:
        for cte in with_clause.expressions:
            cname = str(cte.alias_or_name or "").strip().lower()
            if cname:
                cte_nodes_by_name[cname] = cte

    def _is_cte_definition_self_ref(tbl_node: exp.Table, t_key: str) -> bool:
        """True if tbl_node is inside the defining body of the CTE with the same name."""
        cte_def = cte_nodes_by_name.get(t_key)
        if cte_def is None:
            return False
        curr = tbl_node.parent
        while curr is not None:
            if curr is cte_def:
                return True
            curr = curr.parent
        return False

    # Pass 1: inject RLS predicates onto every real base table (note: _and_where copies
    # nested WHERE subqueries, so scope maps for CLS are collected in Pass 2 AFTER mutations).
    for select_node in list(root.find_all(exp.Select)):
        for tbl_node in _direct_tables_for_select(select_node):
            t_key = str(tbl_node.name or "").strip().lower()
            is_real_base_table = (t_key not in cte_nodes_by_name) or _is_cte_definition_self_ref(tbl_node, t_key)
            if not is_real_base_table:
                continue
            for policy in rls_by_table.get(t_key, []):
                bypass_roles = _normalize_role_set(getattr(policy, "bypass_roles_json", None))
                if role_norm and role_norm in bypass_roles:
                    continue
                attr_key = str(getattr(policy, "attribute_key", "") or "").strip().lower()
                values = attrs_norm.get(attr_key, [])
                if not values:
                    raise RlsPolicyViolation(
                        f"Missing required RLS attribute '{attr_key}' for table '{t_key}'."
                    )
                pred_ast = _build_predicate_ast(
                    tbl_node,
                    str(getattr(policy, "column_name")),
                    str(getattr(policy, "operator", "in")),
                    values,
                )
                _and_where(select_node, pred_ast)
                injected_predicates.append(pred_ast.sql(dialect=glot_dialect))

    # Pass 2: collect fresh per-SELECT scope info after all _and_where() mutations
    all_selects = list(root.find_all(exp.Select))
    select_scopes: Dict[int, Tuple[Dict[str, str], Set[str], List[Tuple[exp.Table, str, str]]]] = {}
    for select_node in all_selects:
        alias_to_table: Dict[str, str] = {}
        active_table_keys: Set[str] = set()
        base_table_entries: List[Tuple[exp.Table, str, str]] = []
        for tbl_node in _direct_tables_for_select(select_node):
            t_key = str(tbl_node.name or "").strip().lower()
            alias_key = str(tbl_node.alias_or_name or t_key).strip().lower()
            is_real_base_table = (t_key not in cte_nodes_by_name) or _is_cte_definition_self_ref(tbl_node, t_key)
            if not is_real_base_table:
                continue
            active_table_keys.add(t_key)
            alias_to_table[alias_key] = t_key
            base_table_entries.append((tbl_node, t_key, alias_key))
        select_scopes[id(select_node)] = (alias_to_table, active_table_keys, base_table_entries)

    # Pass 3: enforce CLS wildcards & correlated-aware column checks
    for select_node in all_selects:
        alias_to_table, active_table_keys, base_table_entries = select_scopes[id(select_node)]

        # Collect enclosing scopes for correlated subquery column resolution
        enclosing_alias_maps: List[Dict[str, str]] = [alias_to_table]
        anc = select_node.parent
        while anc is not None:
            if isinstance(anc, exp.Select) and id(anc) in select_scopes:
                enclosing_alias_maps.append(select_scopes[id(anc)][0])
            anc = anc.parent

        restricted_in_select: Set[str] = set()
        masked_in_select: Set[str] = set()
        for t_key in active_table_keys:
            restricted_in_select |= deny_cls_by_table.get(t_key, set())
            masked_in_select |= mask_cls_by_table.get(t_key, set())

        if masked_in_select:
            for col_name in sorted(masked_in_select):
                if col_name not in masked_columns:
                    masked_columns.append(col_name)

        # 2. Enforce CLS across wildcards (SELECT * / alias.*), preserving aliases and self-joins
        if restricted_in_select:
            new_expressions: List[exp.Expression] = []
            modified_select = False
            for proj in list(select_node.expressions):
                is_bare_star = isinstance(proj, exp.Star)
                is_table_star = isinstance(proj, exp.Column) and isinstance(proj.this, exp.Star)
                if is_bare_star or is_table_star:
                    star_alias = str(proj.table).strip().lower() if is_table_star else ""
                    targets = (
                        [e for e in base_table_entries if e[2] == star_alias]
                        if is_table_star and star_alias in alias_to_table
                        else list(base_table_entries)
                    )
                    expanded_any = False
                    for tbl_node, t_key, alias_key in targets:
                        cols = schema_norm.get(t_key)
                        if not cols:
                            raise ClsPolicyViolation(
                                f"SELECT * denied on CLS-protected table '{t_key}' without known schema."
                            )
                        denied = deny_cls_by_table.get(t_key, set())
                        allowed_cols = [c for c in cols if c.lower() not in denied]
                        if not allowed_cols:
                            raise ClsPolicyViolation(
                                f"No authorized columns remain for SELECT * on table '{t_key}'."
                            )
                        qual = tbl_node.alias_or_name if len(targets) > 1 or is_table_star else None
                        for col_name in allowed_cols:
                            new_expressions.append(exp.column(col_name, table=qual))
                        expanded_wildcards.append(f"{alias_key}.* -> {', '.join(allowed_cols)}")
                        expanded_any = True
                    if expanded_any:
                        modified_select = True
                        continue
                new_expressions.append(proj)
            if modified_select:
                select_node.set("expressions", new_expressions)

        # 3. Block restricted columns referenced anywhere inside this SELECT's clauses (including correlated outer refs)
        has_any_deny = bool(deny_cls_by_table)
        if has_any_deny:
            for col_node in select_node.find_all(exp.Column):
                c_name = str(col_node.name or "").strip().lower()
                if not c_name or c_name == "*":
                    continue
                parent_sel = col_node.find_ancestor(exp.Select)
                if parent_sel is not None and parent_sel is not select_node:
                    continue
                t_qual = str(col_node.table or "").strip().lower()
                if t_qual:
                    for amap in enclosing_alias_maps:
                        if t_qual in amap:
                            resolved_t = amap[t_qual]
                            if c_name in deny_cls_by_table.get(resolved_t, set()):
                                blocked_columns.append(c_name)
                                raise ClsPolicyViolation(
                                    f"Access denied to restricted column '{resolved_t}.{c_name}'."
                                )
                            break
                elif c_name in restricted_in_select:
                    blocked_columns.append(c_name)
                    raise ClsPolicyViolation(
                        f"Access denied to restricted column '{c_name}'."
                    )

    rewritten_sql = root.sql(dialect=glot_dialect)
    return RlsRewriteResult(
        sql=rewritten_sql,
        injected_predicates=injected_predicates,
        blocked_columns=blocked_columns,
        masked_columns=masked_columns,
        expanded_wildcards=expanded_wildcards,
    )
