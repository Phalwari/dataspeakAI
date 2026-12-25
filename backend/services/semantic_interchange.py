"""Open Semantic YAML (osi_v1 / dbt MetricFlow subset) import/export service (SI-6.2-A-T03).

Maps 1:1 to existing ``GlossaryTerm`` and ``ApprovedJoin`` columns for 100% lossless
round-trips using ``yaml.safe_load`` / ``yaml.safe_dump`` exclusively.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Tuple

import yaml
from sqlalchemy.orm import Session

import models

SEMANTIC_YAML_VERSION = "osi_v1"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def export_semantic_yaml(
    db: Session,
    tenant_id: int,
    connection_id: Optional[int] = None,
    actor_user_id: Optional[int] = None,
) -> Tuple[str, str, int, int]:
    """Serialize tenant GlossaryTerm and ApprovedJoin rows to osi_v1 YAML and record audit row."""
    term_q = db.query(models.GlossaryTerm).filter(models.GlossaryTerm.tenant_id == tenant_id)
    join_q = db.query(models.ApprovedJoin).filter(models.ApprovedJoin.tenant_id == tenant_id)
    if connection_id is not None:
        term_q = term_q.filter(models.GlossaryTerm.connection_id == connection_id)
        join_q = join_q.filter(models.ApprovedJoin.connection_id == connection_id)

    terms = term_q.order_by(models.GlossaryTerm.term.asc()).all()
    joins = join_q.order_by(models.ApprovedJoin.source_table.asc(), models.ApprovedJoin.target_table.asc()).all()

    joins_by_conn: Dict[Optional[int], List[Dict[str, Any]]] = {}
    for j in joins:
        joins_by_conn.setdefault(j.connection_id, []).append(
            {
                "source_table": j.source_table,
                "target_table": j.target_table,
                "source_columns": list(j.source_columns or []),
                "target_columns": list(j.target_columns or []),
                "cardinality": j.cardinality,
                "direction": j.direction,
                "status": j.status,
                "source_kind": j.source_kind,
                "constraint_name": j.constraint_name,
                "version": j.version,
                "schema_id": j.schema_id,
            }
        )

    semantic_models: List[Dict[str, Any]] = []
    if joins_by_conn:
        for cid, join_list in joins_by_conn.items():
            semantic_models.append(
                {
                    "name": f"connection_{cid}" if cid is not None else "default",
                    "connection_id": cid,
                    "entities": [],
                    "approved_joins": join_list,
                }
            )
    else:
        semantic_models.append(
            {
                "name": f"connection_{connection_id}" if connection_id is not None else "default",
                "connection_id": connection_id,
                "entities": [],
                "approved_joins": [],
            }
        )

    metrics: List[Dict[str, Any]] = [
        {
            "term": t.term,
            "definition": t.definition,
            "synonyms": list(t.synonyms or []),
            "sql_expression": t.sql_expression,
            "status": t.status,
            "connection_id": t.connection_id,
        }
        for t in terms
    ]

    doc = {
        "version": SEMANTIC_YAML_VERSION,
        "semantic_models": semantic_models,
        "metrics": metrics,
    }
    yaml_text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)
    digest = _sha256(yaml_text)

    audit = models.SemanticPackageExport(
        tenant_id=tenant_id,
        direction="export",
        format=SEMANTIC_YAML_VERSION,
        connection_id=connection_id,
        term_count=len(terms),
        join_count=len(joins),
        sha256_digest=digest,
        actor_user_id=actor_user_id,
    )
    db.add(audit)
    db.commit()
    return yaml_text, digest, len(terms), len(joins)


def import_semantic_yaml(
    db: Session,
    tenant_id: int,
    yaml_content: str,
    connection_id: Optional[int] = None,
    actor_user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Safely parse osi_v1 YAML and idempotently upsert GlossaryTerm and ApprovedJoin rows."""
    try:
        doc = yaml.safe_load(yaml_content)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML syntax: {exc}") from exc

    if not isinstance(doc, dict):
        raise ValueError("Semantic YAML root must be a mapping object.")
    version = str(doc.get("version") or "").strip()
    if version and version != SEMANTIC_YAML_VERSION:
        raise ValueError(f"Unsupported semantic YAML version '{version}'. Expected '{SEMANTIC_YAML_VERSION}'.")

    metrics = doc.get("metrics") or []
    semantic_models = doc.get("semantic_models") or []
    if not isinstance(metrics, list) or not isinstance(semantic_models, list):
        raise ValueError("'metrics' and 'semantic_models' must be lists.")

    created_terms = 0
    updated_terms = 0
    created_joins = 0
    updated_joins = 0

    for item in metrics:
        if not isinstance(item, dict) or not str(item.get("term") or "").strip():
            raise ValueError("Each metric entry must be a mapping with a non-empty 'term'.")
        term_name = str(item["term"]).strip()
        target_conn = connection_id if connection_id is not None else item.get("connection_id")
        existing = (
            db.query(models.GlossaryTerm)
            .filter(
                models.GlossaryTerm.tenant_id == tenant_id,
                models.GlossaryTerm.term == term_name,
                models.GlossaryTerm.connection_id == target_conn,
            )
            .first()
        )
        if existing:
            existing.definition = str(item.get("definition") or "")
            existing.synonyms = list(item.get("synonyms") or [])
            existing.sql_expression = item.get("sql_expression")
            existing.status = str(item.get("status") or "approved")
            updated_terms += 1
        else:
            db.add(
                models.GlossaryTerm(
                    tenant_id=tenant_id,
                    connection_id=target_conn,
                    term=term_name,
                    definition=str(item.get("definition") or ""),
                    synonyms=list(item.get("synonyms") or []),
                    sql_expression=item.get("sql_expression"),
                    status=str(item.get("status") or "approved"),
                    created_by=actor_user_id,
                )
            )
            created_terms += 1

    for model_entry in semantic_models:
        if not isinstance(model_entry, dict):
            raise ValueError("Each semantic_models entry must be a mapping.")
        target_conn = connection_id if connection_id is not None else model_entry.get("connection_id")
        for j in model_entry.get("approved_joins") or []:
            if not isinstance(j, dict):
                raise ValueError("Each approved_joins entry must be a mapping.")
            src_tbl = str(j.get("source_table") or "").strip()
            tgt_tbl = str(j.get("target_table") or "").strip()
            if not src_tbl or not tgt_tbl:
                raise ValueError("approved_joins entries require source_table and target_table.")
            src_cols = list(j.get("source_columns") or [])
            tgt_cols = list(j.get("target_columns") or [])

            candidates = (
                db.query(models.ApprovedJoin)
                .filter(
                    models.ApprovedJoin.tenant_id == tenant_id,
                    models.ApprovedJoin.connection_id == target_conn,
                    models.ApprovedJoin.source_table == src_tbl,
                    models.ApprovedJoin.target_table == tgt_tbl,
                )
                .all()
            )
            existing_join = next(
                (
                    c
                    for c in candidates
                    if list(c.source_columns or []) == src_cols and list(c.target_columns or []) == tgt_cols
                ),
                None,
            )
            if existing_join:
                existing_join.cardinality = str(j.get("cardinality") or "many_to_one")
                existing_join.direction = str(j.get("direction") or "inner")
                existing_join.status = str(j.get("status") or "approved")
                existing_join.source_kind = str(j.get("source_kind") or "manual")
                existing_join.constraint_name = j.get("constraint_name")
                existing_join.version = int(j.get("version") or 1)
                existing_join.schema_id = j.get("schema_id")
                updated_joins += 1
            else:
                db.add(
                    models.ApprovedJoin(
                        tenant_id=tenant_id,
                        connection_id=target_conn,
                        source_table=src_tbl,
                        target_table=tgt_tbl,
                        source_columns=src_cols,
                        target_columns=tgt_cols,
                        cardinality=str(j.get("cardinality") or "many_to_one"),
                        direction=str(j.get("direction") or "inner"),
                        status=str(j.get("status") or "approved"),
                        source_kind=str(j.get("source_kind") or "manual"),
                        constraint_name=j.get("constraint_name"),
                        version=int(j.get("version") or 1),
                        schema_id=j.get("schema_id"),
                    )
                )
                created_joins += 1

    digest = _sha256(yaml_content)
    term_count = created_terms + updated_terms
    join_count = created_joins + updated_joins

    db.add(
        models.SemanticPackageExport(
            tenant_id=tenant_id,
            direction="import",
            format=SEMANTIC_YAML_VERSION,
            connection_id=connection_id,
            term_count=term_count,
            join_count=join_count,
            sha256_digest=digest,
            actor_user_id=actor_user_id,
            metadata_json={
                "created_terms": created_terms,
                "updated_terms": updated_terms,
                "created_joins": created_joins,
                "updated_joins": updated_joins,
            },
        )
    )
    db.commit()

    return {
        "format": SEMANTIC_YAML_VERSION,
        "term_count": term_count,
        "join_count": join_count,
        "created_terms": created_terms,
        "updated_terms": updated_terms,
        "created_joins": created_joins,
        "updated_joins": updated_joins,
        "sha256_digest": digest,
    }
