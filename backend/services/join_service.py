"""Governed Cross-Table Join Service (NR-5.1-B)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Sequence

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
