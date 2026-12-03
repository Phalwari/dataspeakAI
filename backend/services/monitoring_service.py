"""Schema & Data-Quality Monitoring Service (NR-5.1-C)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

import models
from services.connection_factory import DatabaseConnectionFactory


def introspect_live_connection(conn: models.DatabaseConnection) -> tuple[Dict[str, Any], Dict[str, Any]]:
    """Introspect live tables, columns, and foreign keys for a DatabaseConnection."""
    url = DatabaseConnectionFactory.get_connection_url(conn)
    if not url:
        raise ValueError("Database connection URL is unavailable or invalid.")

    engine = create_engine(url)
    try:
        inspector = inspect(engine)
        tables_json: Dict[str, Any] = {}
        profile_json: Dict[str, Any] = {}
        for table_name in inspector.get_table_names():
            cols = [
                {
                    "name": col["name"],
                    "type": str(col["type"]),
                    "nullable": bool(col.get("nullable", True)),
                }
                for col in inspector.get_columns(table_name)
            ]
            fks = [
                {
                    "referred_table": fk.get("referred_table"),
                    "constrained_columns": fk.get("constrained_columns", []),
                    "referred_columns": fk.get("referred_columns", []),
                }
                for fk in inspector.get_foreign_keys(table_name)
            ]
            tables_json[table_name] = {"columns": cols, "fks": fks}
            profile_json[table_name] = {"null_rates": {}, "freshness_age_hours": 0.0}
        return tables_json, profile_json
    finally:
        engine.dispose()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _compute_schema_hash(tables_json: Dict[str, Any]) -> str:
    canonical = json.dumps(tables_json, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _is_incompatible_type_change(old_type: str, new_type: str) -> bool:
    o = (old_type or "").lower()
    n = (new_type or "").lower()
    if o == n:
        return False
    numeric = ("int", "integer", "bigint", "smallint", "float", "double", "numeric", "decimal", "real")
    text_like = ("varchar", "text", "char", "string")
    if any(k in o for k in numeric) and any(k in n for k in text_like):
        return True
    if any(k in o for k in text_like) and any(k in n for k in numeric):
        return True
    if "bool" in o and "bool" not in n:
        return True
    if ("date" in o or "time" in o) and not ("date" in n or "time" in n):
        return True
    return True


def record_snapshot(
    db: Session,
    tenant_id: int,
    connection_id: int,
    tables_json: Dict[str, Any],
    profile_json: Optional[Dict[str, Any]] = None,
) -> models.SourceSchemaSnapshot:
    """Persist a new immutable schema/profile snapshot with incremented version."""
    latest = (
        db.query(models.SourceSchemaSnapshot)
        .filter(
            models.SourceSchemaSnapshot.tenant_id == tenant_id,
            models.SourceSchemaSnapshot.connection_id == connection_id,
        )
        .order_by(models.SourceSchemaSnapshot.version.desc())
        .first()
    )
    next_version = (latest.version + 1) if latest else 1
    snap = models.SourceSchemaSnapshot(
        tenant_id=tenant_id,
        connection_id=connection_id,
        version=next_version,
        schema_hash=_compute_schema_hash(tables_json),
        tables_json=tables_json,
        profile_json=profile_json or {},
        collected_at=_utc_now(),
    )
    db.add(snap)
    db.commit()
    db.refresh(snap)
    return snap


def detect_drift_events(
    db: Session,
    tenant_id: int,
    connection_id: int,
    curr: models.SourceSchemaSnapshot,
    prev: Optional[models.SourceSchemaSnapshot] = None,
    null_spike_delta: float = 0.20,
    max_freshness_hours: float = 24.0,
) -> List[models.SchemaDriftEvent]:
    """Compare curr snapshot against prev (and quality rules) and persist SchemaDriftEvent rows."""
    if prev is None:
        prev = (
            db.query(models.SourceSchemaSnapshot)
            .filter(
                models.SourceSchemaSnapshot.tenant_id == tenant_id,
                models.SourceSchemaSnapshot.connection_id == connection_id,
                models.SourceSchemaSnapshot.version < curr.version,
            )
            .order_by(models.SourceSchemaSnapshot.version.desc())
            .first()
        )

    events: List[models.SchemaDriftEvent] = []
    curr_tables = curr.tables_json or {}
    curr_profile = curr.profile_json or {}
    prev_tables = (prev.tables_json or {}) if prev else {}
    prev_profile = (prev.profile_json or {}) if prev else {}

    if prev is not None:
        for table_name, table_info in curr_tables.items():
            curr_cols = {c["name"]: c for c in table_info.get("columns", [])}
            prev_info = prev_tables.get(table_name)
            if prev_info is None:
                continue
            prev_cols = {c["name"]: c for c in prev_info.get("columns", [])}

            # Added columns -> harmless info
            for col_name, col_meta in curr_cols.items():
                if col_name not in prev_cols:
                    events.append(
                        models.SchemaDriftEvent(
                            tenant_id=tenant_id,
                            connection_id=connection_id,
                            snapshot_id=curr.id,
                            previous_snapshot_id=prev.id,
                            event_type="column_added",
                            severity="info",
                            target_table=table_name,
                            target_column=col_name,
                            summary=f"Column '{col_name}' ({col_meta.get('type', 'unknown')}) added to '{table_name}'.",
                            measurements_json={"new_type": col_meta.get("type")},
                        )
                    )

            # Removed columns -> breaking
            for col_name, col_meta in prev_cols.items():
                if col_name not in curr_cols:
                    events.append(
                        models.SchemaDriftEvent(
                            tenant_id=tenant_id,
                            connection_id=connection_id,
                            snapshot_id=curr.id,
                            previous_snapshot_id=prev.id,
                            event_type="column_removed",
                            severity="breaking",
                            target_table=table_name,
                            target_column=col_name,
                            summary=f"Column '{col_name}' was removed from '{table_name}'.",
                            measurements_json={"previous_type": col_meta.get("type")},
                        )
                    )

            # Type changes
            for col_name, col_meta in curr_cols.items():
                if col_name in prev_cols:
                    old_t = str(prev_cols[col_name].get("type", ""))
                    new_t = str(col_meta.get("type", ""))
                    if old_t.lower() != new_t.lower():
                        incompatible = _is_incompatible_type_change(old_t, new_t)
                        events.append(
                            models.SchemaDriftEvent(
                                tenant_id=tenant_id,
                                connection_id=connection_id,
                                snapshot_id=curr.id,
                                previous_snapshot_id=prev.id,
                                event_type="type_changed",
                                severity="breaking" if incompatible else "warning",
                                target_table=table_name,
                                target_column=col_name,
                                summary=f"Column '{table_name}.{col_name}' type changed from {old_t} to {new_t}.",
                                measurements_json={"old_type": old_t, "new_type": new_t, "incompatible": incompatible},
                            )
                        )

            # Relationship / FK changes
            prev_fks = sorted(json.dumps(fk, sort_keys=True) for fk in prev_info.get("fks", []))
            curr_fks = sorted(json.dumps(fk, sort_keys=True) for fk in table_info.get("fks", []))
            if prev_fks != curr_fks:
                events.append(
                    models.SchemaDriftEvent(
                        tenant_id=tenant_id,
                        connection_id=connection_id,
                        snapshot_id=curr.id,
                        previous_snapshot_id=prev.id,
                        event_type="relationship_changed",
                        severity="breaking",
                        target_table=table_name,
                        target_column=None,
                        summary=f"Foreign key relationships changed on '{table_name}'.",
                        measurements_json={"previous_fks": prev_info.get("fks", []), "current_fks": table_info.get("fks", [])},
                    )
                )

    # Profile checks: null spikes & freshness gaps
    for table_name, prof in curr_profile.items():
        prev_prof = prev_profile.get(table_name, {})
        curr_nulls = prof.get("null_rates", {})
        prev_nulls = prev_prof.get("null_rates", {})
        for col_name, rate in curr_nulls.items():
            prev_rate = float(prev_nulls.get(col_name, 0.0))
            if float(rate) - prev_rate >= null_spike_delta:
                events.append(
                    models.SchemaDriftEvent(
                        tenant_id=tenant_id,
                        connection_id=connection_id,
                        snapshot_id=curr.id,
                        previous_snapshot_id=prev.id if prev else None,
                        event_type="null_spike",
                        severity="warning",
                        target_table=table_name,
                        target_column=col_name,
                        summary=f"Null rate spike on '{table_name}.{col_name}': {prev_rate:.1%} -> {float(rate):.1%}.",
                        measurements_json={"previous_null_rate": prev_rate, "current_null_rate": float(rate)},
                    )
                )

        age_hours = prof.get("freshness_age_hours")
        if age_hours is not None and float(age_hours) > max_freshness_hours:
            events.append(
                models.SchemaDriftEvent(
                    tenant_id=tenant_id,
                    connection_id=connection_id,
                    snapshot_id=curr.id,
                    previous_snapshot_id=prev.id if prev else None,
                    event_type="freshness_gap",
                    severity="warning",
                    target_table=table_name,
                    target_column=None,
                    summary=f"Freshness gap on '{table_name}': {float(age_hours):.1f}h > {max_freshness_hours:.1f}h.",
                    measurements_json={"freshness_age_hours": float(age_hours), "threshold_hours": max_freshness_hours},
                )
            )

    # Configured QualityRule checks
    rules = (
        db.query(models.QualityRule)
        .filter(
            models.QualityRule.tenant_id == tenant_id,
            models.QualityRule.connection_id == connection_id,
            models.QualityRule.is_enabled == True,
        )
        .all()
    )
    for rule in rules:
        prof = curr_profile.get(rule.table_name, {})
        breached = False
        measured: Optional[float] = None
        if rule.rule_type == "max_null_rate" and rule.column_name:
            val = prof.get("null_rates", {}).get(rule.column_name)
            if val is not None and float(val) > rule.threshold:
                breached = True
                measured = float(val)
        elif rule.rule_type == "max_freshness_hours":
            val = prof.get("freshness_age_hours")
            if val is not None and float(val) > rule.threshold:
                breached = True
                measured = float(val)
        elif rule.rule_type == "min_row_count":
            val = prof.get("row_count")
            if val is not None and float(val) < rule.threshold:
                breached = True
                measured = float(val)

        if breached:
            events.append(
                models.SchemaDriftEvent(
                    tenant_id=tenant_id,
                    connection_id=connection_id,
                    snapshot_id=curr.id,
                    previous_snapshot_id=prev.id if prev else None,
                    event_type="quality_rule_breach",
                    severity="warning",
                    target_table=rule.table_name,
                    target_column=rule.column_name,
                    summary=f"Quality rule '{rule.rule_type}' breached on '{rule.table_name}' (measured={measured}, threshold={rule.threshold}).",
                    measurements_json={"rule_id": rule.id, "rule_type": rule.rule_type, "measured": measured, "threshold": rule.threshold},
                )
            )

    for ev in events:
        db.add(ev)
    db.commit()
    for ev in events:
        db.refresh(ev)
    return events


def evaluate_impact(
    db: Session,
    tenant_id: int,
    connection_id: int,
    events: List[models.SchemaDriftEvent],
) -> List[models.SourceDependency]:
    """Mark affected SourceDependency rows stale/invalid based on drift events."""
    deps = (
        db.query(models.SourceDependency)
        .filter(
            models.SourceDependency.tenant_id == tenant_id,
            models.SourceDependency.connection_id == connection_id,
        )
        .all()
    )
    affected: List[models.SourceDependency] = []
    for ev in events:
        if ev.severity == "info":
            # Harmless additions do not invalidate dependents
            continue
        new_health = "invalid" if ev.severity == "breaking" else "stale"
        for dep in deps:
            if dep.table_name != ev.target_table:
                continue
            if ev.target_column and dep.column_name and dep.column_name != ev.target_column:
                continue
            if dep.health_status != "invalid" or new_health == "invalid":
                dep.health_status = new_health
                dep.status_reason = ev.summary
                affected.append(dep)
    db.commit()
    return affected


def preview_repair(
    db: Session,
    tenant_id: int,
    event_id: int,
    new_column_name: str,
) -> Dict[str, Any]:
    """Preview which dependencies would be updated by a column mapping repair."""
    ev = (
        db.query(models.SchemaDriftEvent)
        .filter(models.SchemaDriftEvent.id == event_id, models.SchemaDriftEvent.tenant_id == tenant_id)
        .first()
    )
    if not ev:
        raise ValueError("Drift event not found")

    deps = (
        db.query(models.SourceDependency)
        .filter(
            models.SourceDependency.tenant_id == tenant_id,
            models.SourceDependency.connection_id == ev.connection_id,
            models.SourceDependency.table_name == ev.target_table,
            models.SourceDependency.column_name == ev.target_column,
        )
        .all()
    )
    return {
        "event_id": ev.id,
        "table_name": ev.target_table,
        "old_column": ev.target_column,
        "new_column": new_column_name,
        "affected_dependents": [
            {
                "id": d.id,
                "dependent_type": d.dependent_type,
                "dependent_id": d.dependent_id,
                "dependent_name": d.dependent_name,
                "current_health": d.health_status,
            }
            for d in deps
        ],
    }


def apply_repair(
    db: Session,
    tenant_id: int,
    event_id: int,
    user_id: int,
    new_column_name: str,
) -> models.SchemaDriftEvent:
    """Apply a reviewed column mapping repair and record audit metadata."""
    ev = (
        db.query(models.SchemaDriftEvent)
        .filter(models.SchemaDriftEvent.id == event_id, models.SchemaDriftEvent.tenant_id == tenant_id)
        .first()
    )
    if not ev:
        raise ValueError("Drift event not found")

    deps = (
        db.query(models.SourceDependency)
        .filter(
            models.SourceDependency.tenant_id == tenant_id,
            models.SourceDependency.connection_id == ev.connection_id,
            models.SourceDependency.table_name == ev.target_table,
            models.SourceDependency.column_name == ev.target_column,
        )
        .all()
    )
    for dep in deps:
        dep.column_name = new_column_name
        dep.status_reason = f"Repaired mapping: {ev.target_column} -> {new_column_name}; awaiting revalidation"

    ev.status = "repaired"
    ev.repair_mapping_json = {"old_column": ev.target_column, "new_column": new_column_name}
    ev.repaired_by_user_id = user_id
    ev.repaired_at = _utc_now()
    db.commit()
    db.refresh(ev)
    return ev


def revalidate_dependents(
    db: Session,
    tenant_id: int,
    connection_id: int,
) -> Dict[str, Any]:
    """Revalidate all SourceDependency rows against the latest SourceSchemaSnapshot."""
    latest = (
        db.query(models.SourceSchemaSnapshot)
        .filter(
            models.SourceSchemaSnapshot.tenant_id == tenant_id,
            models.SourceSchemaSnapshot.connection_id == connection_id,
        )
        .order_by(models.SourceSchemaSnapshot.version.desc())
        .first()
    )
    if not latest:
        raise ValueError("No schema snapshot found for connection")

    tables = latest.tables_json or {}
    deps = (
        db.query(models.SourceDependency)
        .filter(
            models.SourceDependency.tenant_id == tenant_id,
            models.SourceDependency.connection_id == connection_id,
        )
        .all()
    )

    healthy_count = 0
    invalid_count = 0
    for dep in deps:
        t_info = tables.get(dep.table_name)
        if not t_info:
            dep.health_status = "invalid"
            dep.status_reason = f"Table '{dep.table_name}' missing in snapshot v{latest.version}"
            invalid_count += 1
            continue
        if dep.column_name:
            cols = {c["name"] for c in t_info.get("columns", [])}
            if dep.column_name not in cols:
                dep.health_status = "invalid"
                dep.status_reason = f"Column '{dep.table_name}.{dep.column_name}' missing in snapshot v{latest.version}"
                invalid_count += 1
                continue
        dep.health_status = "healthy"
        dep.status_reason = None
        dep.last_validated_snapshot_id = latest.id
        healthy_count += 1

    db.commit()
    return {
        "snapshot_id": latest.id,
        "snapshot_version": latest.version,
        "healthy_count": healthy_count,
        "invalid_count": invalid_count,
    }
