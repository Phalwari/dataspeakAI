"""Governed Cross-Table Join Service (NR-5.1-B)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from sqlalchemy.orm import Session

import models


class JoinGovernanceError(ValueError):
    """Base error for governed join validation and resolution."""


class JoinAmbiguityError(JoinGovernanceError):
    """Raised when multiple approved join paths exist and no explicit join_path was chosen."""

    def __init__(self, message: str, candidate_paths: list[list[int]]):
        super().__init__(message)
        self.candidate_paths = candidate_paths


class JoinFanOutError(JoinGovernanceError):
    """Raised when a join path introduces unguarded fan-out or ambiguous many-to-many."""


@dataclass(frozen=True)
class ValidatedJoinStep:
    join_id: int
    version: int
    left_table: str
    left_columns: list[str]
    right_table: str
    right_columns: list[str]
    cardinality: str
    direction: str


@dataclass(frozen=True)
class ValidatedJoinPlan:
    steps: list[ValidatedJoinStep]
    requires_pre_aggregation: bool
    has_fan_out_risk: bool


def sync_joins_from_catalog(
    db: Session,
    connection_id: int,
    tenant_id: int,
) -> list[models.ApprovedJoin]:
    """
    Sync catalog TableRelationship records into ApprovedJoin (NR-5.1-B-T01, T02).
    - foreign_key -> status='approved'
    - inferred -> status='pending_review' (never auto-approved)
    """
    schemas = (
        db.query(models.DatabaseSchema)
        .filter(models.DatabaseSchema.connection_id == connection_id)
        .all()
    )
    schema_ids = [s.id for s in schemas]
    if not schema_ids:
        return []

    relationships = (
        db.query(models.TableRelationship)
        .filter(models.TableRelationship.schema_id.in_(schema_ids))
        .all()
    )

    existing = (
        db.query(models.ApprovedJoin)
        .filter(
            models.ApprovedJoin.connection_id == connection_id,
            models.ApprovedJoin.tenant_id == tenant_id,
        )
        .all()
    )
    existing_keys = {
        (
            j.source_table,
            tuple(j.source_columns or []),
            j.target_table,
            tuple(j.target_columns or []),
        )
        for j in existing
    }

    created: list[models.ApprovedJoin] = []
    for rel in relationships:
        src_cols = list(rel.source_columns or [])
        tgt_cols = list(rel.target_columns or [])
        key = (rel.source_table, tuple(src_cols), rel.target_table, tuple(tgt_cols))
        if key in existing_keys:
            continue

        is_fk = (rel.kind or "foreign_key") == "foreign_key"
        join = models.ApprovedJoin(
            tenant_id=tenant_id,
            connection_id=connection_id,
            schema_id=rel.schema_id,
            source_table=rel.source_table,
            source_columns=src_cols,
            target_table=rel.target_table,
            target_columns=tgt_cols,
            cardinality="many_to_one",
            direction="left",
            source_kind="foreign_key" if is_fk else "inferred",
            status="approved" if is_fk else "pending_review",
            version=1,
            constraint_name=rel.constraint_name,
        )
        db.add(join)
        created.append(join)
        existing_keys.add(key)

    if created:
        db.commit()
        for j in created:
            db.refresh(j)
    return created


def resolve_join_paths(
    db: Session,
    connection_id: int,
    tenant_id: int,
    source_table: str,
    target_table: str,
    max_depth: int = 4,
) -> list[list[models.ApprovedJoin]]:
    """Find all simple approved join paths between source_table and target_table (NR-5.1-B-T05)."""
    if source_table == target_table:
        return []

    approved = (
        db.query(models.ApprovedJoin)
        .filter(
            models.ApprovedJoin.connection_id == connection_id,
            models.ApprovedJoin.tenant_id == tenant_id,
            models.ApprovedJoin.status == "approved",
        )
        .all()
    )

    adj: dict[str, list[tuple[str, models.ApprovedJoin]]] = {}
    for j in approved:
        adj.setdefault(j.source_table, []).append((j.target_table, j))
        adj.setdefault(j.target_table, []).append((j.source_table, j))

    results: list[list[models.ApprovedJoin]] = []
    queue: deque[tuple[str, list[models.ApprovedJoin], set[str]]] = deque(
        [(source_table, [], {source_table})]
    )

    while queue:
        curr, path, visited = queue.popleft()
        if len(path) >= max_depth:
            continue
        for nxt, join_obj in adj.get(curr, []):
            if nxt in visited:
                continue
            new_path = path + [join_obj]
            if nxt == target_table:
                results.append(new_path)
            else:
                queue.append((nxt, new_path, visited | {nxt}))

    return results


def _invert_cardinality(cardinality: str) -> str:
    if cardinality == "many_to_one":
        return "one_to_many"
    if cardinality == "one_to_many":
        return "many_to_one"
    return cardinality


def validate_join_path(
    db: Session,
    connection_id: int,
    tenant_id: int,
    source_table: str,
    target_table: str,
    join_path_ids: Sequence[int] | None = None,
) -> ValidatedJoinPlan:
    """
    Validate a cross-table join path (NR-5.1-B-T03, T04, T05):
    - Only status='approved' joins are permitted.
    - If join_path_ids is None, auto-resolves if exactly 1 approved path exists;
      raises JoinAmbiguityError if >1 paths exist; raises JoinGovernanceError if 0.
    - Rejects many_to_many joins deterministically (JoinFanOutError).
    """
    if join_path_ids is None:
        paths = resolve_join_paths(db, connection_id, tenant_id, source_table, target_table)
        if not paths:
            raise JoinGovernanceError(
                f"No approved join path found between '{source_table}' and '{target_table}'."
            )
        if len(paths) > 1:
            raise JoinAmbiguityError(
                f"Multiple approved join paths exist between '{source_table}' and '{target_table}'. "
                "Please specify join_path explicitly.",
                candidate_paths=[[j.id for j in p] for p in paths],
            )
        joins = paths[0]
    else:
        if not join_path_ids:
            raise JoinGovernanceError("join_path cannot be empty for cross-table metrics.")
        rows = (
            db.query(models.ApprovedJoin)
            .filter(
                models.ApprovedJoin.id.in_(list(join_path_ids)),
                models.ApprovedJoin.connection_id == connection_id,
                models.ApprovedJoin.tenant_id == tenant_id,
            )
            .all()
        )
        by_id = {r.id: r for r in rows}
        joins = []
        for jid in join_path_ids:
            if jid not in by_id:
                raise JoinGovernanceError(f"Join {jid} not found for this connection/tenant.")
            j = by_id[jid]
            if j.status != "approved":
                raise JoinGovernanceError(
                    f"Join {jid} ({j.source_table} -> {j.target_table}) has status '{j.status}' and is not approved."
                )
            joins.append(j)

    steps: list[ValidatedJoinStep] = []
    curr_table = source_table
    requires_pre_agg = False

    for j in joins:
        if j.source_table == curr_table:
            left_table, left_cols = j.source_table, list(j.source_columns or [])
            right_table, right_cols = j.target_table, list(j.target_columns or [])
            eff_card = j.cardinality
        elif j.target_table == curr_table:
            left_table, left_cols = j.target_table, list(j.target_columns or [])
            right_table, right_cols = j.source_table, list(j.source_columns or [])
            eff_card = _invert_cardinality(j.cardinality)
        else:
            raise JoinGovernanceError(
                f"Join {j.id} ({j.source_table} <-> {j.target_table}) does not connect from '{curr_table}'."
            )

        if len(left_cols) != len(right_cols) or not left_cols:
            raise JoinGovernanceError(f"Join {j.id} has invalid column mapping.")

        if eff_card == "many_to_many":
            raise JoinFanOutError(
                f"Join {j.id} ({left_table} <-> {right_table}) is many_to_many and is rejected to prevent double counting."
            )
        if eff_card == "one_to_many":
            requires_pre_agg = True

        steps.append(
            ValidatedJoinStep(
                join_id=j.id,
                version=j.version,
                left_table=left_table,
                left_columns=left_cols,
                right_table=right_table,
                right_columns=right_cols,
                cardinality=eff_card,
                direction=j.direction,
            )
        )
        curr_table = right_table

    if curr_table != target_table:
        raise JoinGovernanceError(
            f"Join path ended at '{curr_table}' instead of '{target_table}'."
        )

    return ValidatedJoinPlan(
        steps=steps,
        requires_pre_aggregation=requires_pre_agg,
        has_fan_out_risk=requires_pre_agg,
    )


def get_approved_joins_prompt_context(
    db_session: Optional[Session],
    tenant_id: Optional[int],
    connection_id: Optional[int],
    selected_tables: Optional[list[str]] = None,
) -> str:
    """Format tenant ApprovedJoin policies and 1:N CTE guidance for SQLAgent prompts."""
    if not db_session or not connection_id:
        return ""
    q = db_session.query(models.ApprovedJoin).filter(
        models.ApprovedJoin.connection_id == connection_id,
        models.ApprovedJoin.status == "approved",
    )
    if tenant_id is not None:
        q = q.filter(models.ApprovedJoin.tenant_id == tenant_id)
    joins = q.order_by(models.ApprovedJoin.id.asc()).all()
    if selected_tables is not None:
        selected_lower = {t.lower().strip() for t in selected_tables if t}
        joins = [
            j
            for j in joins
            if (j.source_table or "").lower().strip() in selected_lower
            and (j.target_table or "").lower().strip() in selected_lower
        ]
    if not joins:
        return ""

    lines = [
        "GOVERNED JOIN POLICIES (USE ONLY APPROVED JOIN EDGES):",
    ]
    for j in joins:
        src_cols = ", ".join(j.source_columns or [])
        tgt_cols = ", ".join(j.target_columns or [])
        lines.append(
            f"  - {j.source_table}({src_cols}) <-> {j.target_table}({tgt_cols}) "
            f"[cardinality={j.cardinality}, direction={j.direction}]"
        )
    lines.append(
        "FAN-OUT RULE: When joining a one_to_many parent table to a child table, NEVER compute SUM/AVG on "
        "parent-side columns directly in the joined SELECT; pre-aggregate in a CTE (WITH ... AS (...)) first."
    )
    return "\n".join(lines)


def _load_fk_fallback_edges(
    db_session: Optional[Session],
    connection_id: Optional[int],
) -> list[dict[str, Any]]:
    """Build synthetic join edges from TableRelationship & ColumnMetadata when no ApprovedJoin rows exist."""
    if not db_session or not connection_id:
        return []
    schemas = (
        db_session.query(models.DatabaseSchema)
        .filter(models.DatabaseSchema.connection_id == connection_id)
        .all()
    )
    schema_ids = [s.id for s in schemas]
    if not schema_ids:
        return []

    tbl_rows = (
        db_session.query(models.TableMetadata)
        .filter(models.TableMetadata.schema_id.in_(schema_ids))
        .all()
    )
    unique_cols: set[tuple[str, str]] = set()
    edges: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, tuple[str, ...], str, tuple[str, ...]]] = set()

    for tbl in tbl_rows:
        t_low = tbl.table_name.lower().strip()
        for col in tbl.columns:
            c_low = col.column_name.lower().strip()
            if getattr(col, "is_primary_key", False) or getattr(col, "is_unique", False):
                unique_cols.add((t_low, c_low))
            fk_target = getattr(col, "foreign_key_target", None)
            if fk_target and "." in fk_target:
                ref_tbl, ref_col = [p.strip().lower() for p in fk_target.split(".", 1)]
                card = "one_to_one" if (t_low, c_low) in unique_cols else "one_to_many"
                key = (ref_tbl, (ref_col,), t_low, (c_low,))
                if key not in seen_pairs:
                    seen_pairs.add(key)
                    edges.append({
                        "source_table": ref_tbl,
                        "source_columns": [ref_col],
                        "target_table": t_low,
                        "target_columns": [c_low],
                        "cardinality": card,
                    })

    for rel in (
        db_session.query(models.TableRelationship)
        .filter(models.TableRelationship.schema_id.in_(schema_ids))
        .all()
    ):
        src_t = (rel.source_table or "").lower().strip()
        tgt_t = (rel.target_table or "").lower().strip()
        src_c = [c.lower().strip() for c in (rel.source_columns or [])]
        tgt_c = [c.lower().strip() for c in (rel.target_columns or [])]
        if not src_t or not tgt_t or not src_c or not tgt_c:
            continue
        card = "one_to_one" if len(src_c) == 1 and (src_t, src_c[0]) in unique_cols else "one_to_many"
        key = (tgt_t, tuple(tgt_c), src_t, tuple(src_c))
        if key not in seen_pairs:
            seen_pairs.add(key)
            edges.append({
                "source_table": tgt_t,
                "source_columns": tgt_c,
                "target_table": src_t,
                "target_columns": src_c,
                "cardinality": card,
            })
    return edges


def _is_preaggregated_select(select_node: Any, exp: Any) -> bool:
    """Return True if a SELECT block aggregates or deduplicates its rows."""
    if select_node.args.get("group") is not None:
        return True
    if select_node.args.get("distinct") is not None:
        return True
    for agg_cls in (exp.Sum, exp.Avg, exp.Count, exp.Min, exp.Max):
        for agg_node in select_node.find_all(agg_cls):
            if agg_node.find_ancestor(exp.Select) is select_node:
                return True
    return False


def _resolve_cte_passthrough_tables(parsed_ast: Any, exp: Any) -> tuple[set[str], dict[str, str]]:
    """
    Identify all CTE names and map unaggregated single-table pass-through CTEs
    back to their underlying physical table name.
    """
    cte_nodes = list(parsed_ast.find_all(exp.CTE))
    cte_names: set[str] = {
        cte.alias_or_name.lower().strip()
        for cte in cte_nodes
        if cte.alias_or_name
    }
    raw_source: dict[str, str] = {}
    for cte in cte_nodes:
        c_name = (cte.alias_or_name or "").lower().strip()
        if not c_name:
            continue
        inner = cte.this
        if not isinstance(inner, exp.Select):
            continue
        if inner.args.get("joins"):
            continue
        if _is_preaggregated_select(inner, exp):
            continue
        from_clause = inner.args.get("from_")
        if from_clause and isinstance(from_clause.this, exp.Table):
            src_tbl = from_clause.this.name.lower().strip().split(".")[-1]
            if src_tbl:
                raw_source[c_name] = src_tbl

    resolved: dict[str, str] = {}
    for c_name, src in raw_source.items():
        seen = {c_name}
        cur = src
        while cur in raw_source and cur not in seen:
            seen.add(cur)
            cur = raw_source[cur]
        if cur not in cte_names:
            resolved[c_name] = cur
    return cte_names, resolved


def _edge_matches_all_eq_pairs(
    edge: dict[str, Any],
    eq_pairs: list[tuple[Optional[str], str, Optional[str], str]],
) -> bool:
    """Return True iff every column pair of a (possibly composite) edge is equated in eq_pairs."""
    s_t = edge["source_table"]
    s_cs = edge["source_columns"]
    t_t = edge["target_table"]
    t_cs = edge["target_columns"]
    if not s_cs or not t_cs or len(s_cs) != len(t_cs):
        return False

    matched_pairs: set[tuple[str, str]] = set()
    for l_tbl, l_col, r_tbl, r_col in eq_pairs:
        if l_tbl == s_t and r_tbl == t_t:
            matched_pairs.add((l_col, r_col))
        elif r_tbl == s_t and l_tbl == t_t:
            matched_pairs.add((r_col, l_col))

    required_pairs = set(zip(s_cs, t_cs))
    return required_pairs.issubset(matched_pairs)


def _col_refs_in_fanout(
    agg_node: Any,
    agg_label: str,
    alias_to_table: dict[str, Optional[str]],
    fanout_parent_tables: set[str],
    col_owners: dict[str, set[str]],
    exp: Any,
) -> Optional[str]:
    """Check whether an aggregate node references a fan-out parent column."""
    for col in agg_node.find_all(exp.Column):
        qual = (col.table or "").lower().strip()
        c_name = col.name.lower().strip()
        if qual:
            resolved = alias_to_table.get(qual, qual)
            if resolved and resolved in fanout_parent_tables:
                return (
                    f"1:N fan-out risk: {agg_label}({resolved}.{col.name}) over a direct "
                    "one-to-many join inflates totals. Pre-aggregate the child table in a CTE (WITH ... AS (...)) first."
                )
        else:
            owners = col_owners.get(c_name, set())
            parent_owners = owners & fanout_parent_tables
            if parent_owners or not owners:
                p_label = next(iter(parent_owners), next(iter(fanout_parent_tables)))
                return (
                    f"1:N fan-out risk: unqualified {agg_label}({col.name}) over a direct "
                    f"one-to-many join involving '{p_label}' may inflate totals. Qualify or pre-aggregate in a CTE."
                )
    return None


def validate_sql_joins_ast(
    parsed_ast: Any,
    db_conn: models.DatabaseConnection,
    db_session: Optional[Session],
    tenant_id: Optional[int],
) -> tuple[bool, Optional[str]]:
    """
    Validate SQL JOIN edges and 1:N fan-out safety using Option A:
    - Always block CROSS JOIN / unkeyed joins and many_to_many joins.
    - Enforce ApprovedJoin policies when configured; fall back to declared FK edges when unconfigured.
    - Require all columns of composite foreign keys / approved joins to match in ON predicates.
    - Detect unaggregated CTE pass-throughs, sibling-child M x N fan-out, and SUM/AVG/COUNT inflation on 1:N joins.
    """
    if parsed_ast is None:
        return True, None
    from sqlglot import exp

    if not list(parsed_ast.find_all(exp.Join)):
        return True, None

    cte_names, cte_passthrough_map = _resolve_cte_passthrough_tables(parsed_ast, exp)

    conn_id = getattr(db_conn, "id", None)
    eff_tenant = tenant_id if tenant_id is not None else getattr(db_conn, "tenant_id", None)
    all_policies: list[models.ApprovedJoin] = []
    if db_session and conn_id:
        q = db_session.query(models.ApprovedJoin).filter(models.ApprovedJoin.connection_id == conn_id)
        if eff_tenant is not None:
            q = q.filter(models.ApprovedJoin.tenant_id == eff_tenant)
        all_policies = q.all()

    fk_edges = _load_fk_fallback_edges(db_session, conn_id)
    has_configured_policies = len(all_policies) > 0
    if has_configured_policies:
        blocked_pairs = {
            frozenset(((j.source_table or "").lower().strip(), (j.target_table or "").lower().strip()))
            for j in all_policies
            if str(j.status or "").lower().strip() in ("rejected", "disabled", "blocked")
        }
        approved_edges = [
            {
                "source_table": (j.source_table or "").lower().strip(),
                "source_columns": [c.lower().strip() for c in (j.source_columns or [])],
                "target_table": (j.target_table or "").lower().strip(),
                "target_columns": [c.lower().strip() for c in (j.target_columns or [])],
                "cardinality": str(j.cardinality or "one_to_many").lower().strip(),
            }
            for j in all_policies
            if j.status == "approved"
        ]
        seen_edge_keys = {
            (
                e["source_table"],
                tuple(e["source_columns"]),
                e["target_table"],
                tuple(e["target_columns"]),
            )
            for e in approved_edges
        }
        allowed_edges = list(approved_edges)
        for fk in fk_edges:
            pair = frozenset((fk["source_table"], fk["target_table"]))
            if pair in blocked_pairs:
                continue
            key = (
                fk["source_table"],
                tuple(fk["source_columns"]),
                fk["target_table"],
                tuple(fk["target_columns"]),
            )
            if key not in seen_edge_keys:
                allowed_edges.append(fk)
                seen_edge_keys.add(key)
    else:
        allowed_edges = fk_edges

    def _resolve_table_name(raw_name: str) -> Optional[str]:
        if raw_name in cte_names:
            return cte_passthrough_map.get(raw_name)
        return raw_name

    for select_node in parsed_ast.find_all(exp.Select):
        joins = list(select_node.args.get("joins") or [])
        if not joins:
            continue

        # Map alias -> physical table (None only if pre-aggregated/multi-table CTE or subquery)
        alias_to_table: dict[str, Optional[str]] = {}
        from_clause = select_node.args.get("from_")
        if from_clause and isinstance(from_clause.this, exp.Table):
            t_name = from_clause.this.name.lower().strip().split(".")[-1]
            alias = (from_clause.this.alias or t_name).lower().strip()
            resolved_t = _resolve_table_name(t_name)
            alias_to_table[alias] = resolved_t
            alias_to_table[t_name] = resolved_t
        elif from_clause and isinstance(from_clause.this, exp.Subquery):
            sub_alias = (from_clause.this.alias or "").lower().strip()
            if sub_alias:
                alias_to_table[sub_alias] = None

        for j in joins:
            if isinstance(j.this, exp.Table):
                t_name = j.this.name.lower().strip().split(".")[-1]
                alias = (j.this.alias or t_name).lower().strip()
                resolved_t = _resolve_table_name(t_name)
                alias_to_table[alias] = resolved_t
                alias_to_table[t_name] = resolved_t
            elif isinstance(j.this, exp.Subquery):
                sub_alias = (j.this.alias or "").lower().strip()
                if sub_alias:
                    alias_to_table[sub_alias] = None

        fanout_parent_tables: set[str] = set()
        one_to_many_adj: dict[str, set[str]] = {}
        parent_to_children: dict[str, set[str]] = {}

        for j in joins:
            kind = str(j.kind or "").upper().strip()
            on_expr = j.args.get("on")
            if kind == "CROSS" or on_expr is None:
                return False, "Cartesian / unkeyed / USING JOIN is not permitted; specify an explicit qualified ON equality condition."

            joined_tbl_node = j.this
            if isinstance(joined_tbl_node, exp.Table):
                joined_raw = joined_tbl_node.name.lower().strip().split(".")[-1]
                resolved_joined = _resolve_table_name(joined_raw)
                if resolved_joined is None:
                    continue
                joined_table = resolved_joined
            else:
                continue  # Subquery join (already pre-aggregated or derived)

            eq_pairs: list[tuple[Optional[str], str, Optional[str], str]] = []
            has_derived_ref = False
            for eq in on_expr.find_all(exp.EQ):
                if isinstance(eq.left, exp.Column) and isinstance(eq.right, exp.Column):
                    l_alias = (eq.left.table or "").lower().strip()
                    r_alias = (eq.right.table or "").lower().strip()
                    if (l_alias and alias_to_table.get(l_alias, l_alias) is None) or (
                        r_alias and alias_to_table.get(r_alias, r_alias) is None
                    ):
                        has_derived_ref = True
                    l_tbl = alias_to_table.get(l_alias, l_alias) if l_alias else None
                    r_tbl = alias_to_table.get(r_alias, r_alias) if r_alias else None
                    eq_pairs.append((l_tbl, eq.left.name.lower().strip(), r_tbl, eq.right.name.lower().strip()))

            if has_derived_ref:
                continue
            if not eq_pairs:
                return False, f"JOIN onto '{joined_table}' must include an equality ON predicate."
            if any(lt is None or rt is None for lt, _, rt, _ in eq_pairs):
                return False, f"JOIN ON columns for '{joined_table}' must be table-qualified."

            if not allowed_edges and not has_configured_policies:
                continue

            matched_edge = None
            for edge in allowed_edges:
                if _edge_matches_all_eq_pairs(edge, eq_pairs):
                    matched_edge = (edge["cardinality"], edge["source_table"], edge["target_table"])
                    break

            if not matched_edge:
                return (
                    False,
                    f"JOIN onto '{joined_table}' is not in the approved join policies or declared foreign keys (or is missing composite key columns).",
                )

            card, src_t, tgt_t = matched_edge
            if card == "many_to_many":
                return False, f"JOIN between '{src_t}' and '{tgt_t}' is many_to_many and blocked to prevent fan-out."
            if card == "one_to_many":
                fanout_parent_tables.add(src_t)
                one_to_many_adj.setdefault(tgt_t, set()).add(src_t)
                parent_to_children.setdefault(src_t, set()).add(tgt_t)
            elif card == "many_to_one":
                fanout_parent_tables.add(tgt_t)
                one_to_many_adj.setdefault(src_t, set()).add(tgt_t)
                parent_to_children.setdefault(tgt_t, set()).add(src_t)

        # Propagate transitive 1:N parent risk within the same SELECT block
        changed = True
        while changed:
            changed = False
            for child_t, parents in one_to_many_adj.items():
                if child_t in fanout_parent_tables:
                    for p in parents:
                        if p not in fanout_parent_tables:
                            fanout_parent_tables.add(p)
                            changed = True

        multichild_parents = {p for p, children in parent_to_children.items() if len(children) >= 2}

        if fanout_parent_tables or multichild_parents:
            # Build column -> set(table) map for unqualified column resolution
            col_owners: dict[str, set[str]] = {}
            if db_session and conn_id:
                schemas = db_session.query(models.DatabaseSchema).filter(models.DatabaseSchema.connection_id == conn_id).all()
                s_ids = [s.id for s in schemas]
                if s_ids:
                    physical_tables = {t for t in alias_to_table.values() if t}
                    for t_row in db_session.query(models.TableMetadata).filter(models.TableMetadata.schema_id.in_(s_ids)).all():
                        t_low = t_row.table_name.lower().strip()
                        if t_low in physical_tables:
                            for c_row in t_row.columns:
                                col_owners.setdefault(c_row.column_name.lower().strip(), set()).add(t_low)

            for agg_cls in (exp.Sum, exp.Avg):
                for agg_node in select_node.find_all(agg_cls):
                    if agg_node.find_ancestor(exp.Select) is not select_node:
                        continue
                    if multichild_parents:
                        p_label = next(iter(sorted(multichild_parents)))
                        children_label = ", ".join(sorted(parent_to_children[p_label]))
                        return (
                            False,
                            f"1:N fan-out risk: sibling-child M x N join on '{p_label}' ({children_label}) "
                            f"with {agg_cls.__name__.upper()} inflates totals. Pre-aggregate each child table in separate CTEs first.",
                        )
                    err = _col_refs_in_fanout(
                        agg_node, agg_cls.__name__.upper(), alias_to_table, fanout_parent_tables, col_owners, exp
                    )
                    if err:
                        return False, err

            # Check COUNT(*) / COUNT(parent.col) inflation on 1:N and sibling-child joins
            for cnt_node in select_node.find_all(exp.Count):
                if cnt_node.find_ancestor(exp.Select) is not select_node:
                    continue
                if isinstance(cnt_node.this, exp.Distinct):
                    continue
                if multichild_parents:
                    p_label = next(iter(sorted(multichild_parents)))
                    children_label = ", ".join(sorted(parent_to_children[p_label]))
                    return (
                        False,
                        f"1:N fan-out risk: sibling-child M x N join on '{p_label}' ({children_label}) "
                        "with COUNT inflates counts. Use COUNT(DISTINCT ...) or pre-aggregate each child table in CTEs first.",
                    )
                if cnt_node.this is None or isinstance(cnt_node.this, (exp.Star, exp.Literal)):
                    p_label = next(iter(sorted(fanout_parent_tables)))
                    return (
                        False,
                        f"1:N fan-out risk: COUNT(*) over a direct one-to-many join involving '{p_label}' "
                        "inflates counts. Use COUNT(DISTINCT ...) or pre-aggregate the child table in a CTE first.",
                    )
                err = _col_refs_in_fanout(
                    cnt_node, "COUNT", alias_to_table, fanout_parent_tables, col_owners, exp
                )
                if err:
                    return False, err

    return True, None
