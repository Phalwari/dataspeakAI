"""One-off data remediation for the 2026-12-10 production QA findings.

The code fixes for those findings only change new data. This script brings
rows that already exist in line with them. It is idempotent and defaults to a
dry run that only reports what it would change.

Usage (from backend/):
    venv/Scripts/python.exe scripts/remediate_qa_2026_12_10.py            # dry run
    venv/Scripts/python.exe scripts/remediate_qa_2026_12_10.py --apply
    venv/Scripts/python.exe scripts/remediate_qa_2026_12_10.py --apply --dismiss-gap-ids 12,13,14

Steps (all tenants, or one with --tenant-id):
  1. Glossary SQL: PostgreSQL ``ROUND(x, n)`` -> ``ROUND(CAST(x AS NUMERIC), n)``
     (H6); seeded "EU SLA Breach Rate" renamed to "EU SLA Breach Count" (L11).
  2. Saved analyses whose ``parameters_json`` holds results instead of a
     definition get the seeded definition back (M8).
  3. ``SourceDependency`` table/column re-derived from each definition's SQL
     instead of by position (M7).
  4. Metadata catalog synced for every relational connection (H4, H7).
  5. Cached CSV Analytics results cleared so they are recomputed (H1).
  6. Internal ids ("Tenant #21") scrubbed from stored AI insights (H7).
  7. Knowledge gaps listed with --dismiss-gap-ids are dismissed (H3).

Nothing here prints row values, SQL results, secrets or chat text; knowledge
gap questions are already PII-masked at capture and are shown truncated so an
operator can pick the false positives.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List, Optional

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import models  # noqa: E402
from database import SessionLocal  # noqa: E402
from scripts.ce_demo_data.rich_modules import (  # noqa: E402
    RELATIONAL_DB_TYPES,
    _analysis_specs,
    _ensure_metric_registry,
    _glossary_specs,
    _pg_numeric_round,
    _sql_table_column_refs,
)

SEED_SLUGS = ("cloudpulse", "northstar", "medvista")
OLD_TERM, NEW_TERM = "EU SLA Breach Rate", "EU SLA Breach Count"
INSIGHT_TEXT_FIELDS = ("title", "summary", "description", "narrative", "recommendation", "details")


def _slug_for(tenant: models.Tenant) -> Optional[str]:
    name = (getattr(tenant, "name", "") or "").lower().replace(" ", "")
    return next((s for s in SEED_SLUGS if s in name), None)


def _db_type(conn: Optional[models.DatabaseConnection]) -> str:
    return str(getattr(conn, "db_type", "") or "sqlite").lower()


def _log(changes: List[str], msg: str) -> None:
    changes.append(msg)
    print(f"  - {msg}")


def fix_glossary(db, tenant, slug, conns: Dict[int, models.DatabaseConnection], changes: List[str]) -> None:
    terms = db.query(models.GlossaryTerm).filter(models.GlossaryTerm.tenant_id == tenant.id).all()
    by_name = {t.term: t for t in terms}
    if OLD_TERM in by_name and NEW_TERM not in by_name:
        by_name[OLD_TERM].term = NEW_TERM
        by_name[NEW_TERM] = by_name.pop(OLD_TERM)
        _log(changes, f"glossary: renamed '{OLD_TERM}' -> '{NEW_TERM}'")
    for term in by_name.values():
        db_type = _db_type(conns.get(term.connection_id))
        spec_sql = None
        if slug:
            specs = {s["term"]: s for s in _glossary_specs(slug, db_type, {})}
            spec_sql = (specs.get(term.term) or {}).get("sql_expression")
        new_sql = spec_sql or (_pg_numeric_round(term.sql_expression, db_type) if term.sql_expression else None)
        if new_sql and new_sql != term.sql_expression:
            term.sql_expression = new_sql
            _log(changes, f"glossary: updated SQL for '{term.term}' (id {term.id})")


def fix_saved_analyses(db, tenant, slug, conns, changes: List[str]) -> None:
    if not slug:
        return
    analyses = db.query(models.SavedAnalysis).filter(models.SavedAnalysis.tenant_id == tenant.id).all()
    for analysis in analyses:
        params = analysis.parameters_json if isinstance(analysis.parameters_json, dict) else {}
        if params.get("sql") or params.get("metrics") or params.get("target_ref"):
            continue
        conn = conns.get(analysis.source_id)
        db_type = _db_type(conn)
        specs = {s["title"]: s for s in _analysis_specs(slug, {}, db_type)}
        spec = specs.get(analysis.title)
        if spec is None:
            continue
        analysis.parameters_json = {**spec["parameters_json"], "database_id": analysis.source_id}
        if analysis.source_id:
            _ensure_metric_registry(db, analysis.source_id, [spec])
        _log(changes, f"saved analysis: restored definition for '{analysis.title}' (id {analysis.id})")


def fix_source_dependencies(db, tenant, conns, changes: List[str]) -> None:
    deps = db.query(models.SourceDependency).filter(models.SourceDependency.tenant_id == tenant.id).all()
    for dep in deps:
        db_type = _db_type(conns.get(dep.connection_id))
        refs = []
        if dep.dependent_type == "metric_definition":
            term = db.get(models.GlossaryTerm, dep.dependent_id)
            if term is not None and term.tenant_id == tenant.id:
                refs = _sql_table_column_refs(term.sql_expression, db_type)
        elif dep.dependent_type == "saved_analysis":
            analysis = db.get(models.SavedAnalysis, dep.dependent_id)
            params = analysis.parameters_json if analysis is not None and isinstance(analysis.parameters_json, dict) else {}
            if params.get("sql"):
                refs = _sql_table_column_refs(params["sql"], db_type)
            else:
                for metric in params.get("metrics") or []:
                    ref = str((metric or {}).get("target_ref") or "")
                    if "." in ref:
                        tbl, col = ref.split(".", 1)
                        refs.append((tbl, None if col in ("*", "") else col))
        if not refs:
            continue
        table, column = refs[0]
        if (dep.table_name, dep.column_name) != (table, column):
            _log(changes, f"dependency: '{dep.dependent_name}' {dep.table_name}.{dep.column_name} -> {table}.{column}")
            dep.table_name, dep.column_name = table, column


def fix_csv_caches(db, tenant, changes: List[str], apply: bool) -> None:
    datasets = db.query(models.Dataset).filter(
        models.Dataset.tenant_id == tenant.id,
        models.Dataset.ml_insights_cache.isnot(None),
    ).all()
    for ds in datasets:
        _log(changes, f"csv analytics: clear cached results for dataset {ds.id}")
        ds.ml_insights_cache = None
        ds.ml_insights_cached_at = None
        if apply:
            from services.redis_service import cache_clear_pattern, cache_delete, make_cache_key

            cache_delete(make_cache_key("ml", str(tenant.id), str(ds.id)))
            cache_clear_pattern(f"quick:{tenant.id}:{ds.id}:*")


def fix_ai_insights(db, tenant, changes: List[str]) -> None:
    from services.insights_engine import normalize_insight_category, scrub_internal_ids

    rows = db.query(models.GeneratedInsight).filter(models.GeneratedInsight.tenant_id == tenant.id).all()
    for row in rows:
        changed = False
        for field in INSIGHT_TEXT_FIELDS:
            value = getattr(row, field, None)
            if isinstance(value, str):
                scrubbed = scrub_internal_ids(value)
                if scrubbed != value:
                    setattr(row, field, scrubbed)
                    changed = True
        category = getattr(row, "category", None)
        if category is not None and normalize_insight_category(category) != category:
            row.category = normalize_insight_category(category)
            changed = True
        if changed:
            _log(changes, f"ai insight: scrubbed internal ids / category on insight {row.id}")


def list_or_dismiss_gaps(db, tenant, gap_ids: List[int], changes: List[str]) -> None:
    gaps = (
        db.query(models.KnowledgeGap)
        .filter(models.KnowledgeGap.tenant_id == tenant.id, models.KnowledgeGap.status == "open")
        .order_by(models.KnowledgeGap.id)
        .all()
    )
    for gap in gaps:
        if gap.id in gap_ids:
            gap.status = "dismissed"
            _log(changes, f"knowledge gap: dismissed {gap.id}")
        elif gap.capture_reason == "unverified":
            question = (gap.scrubbed_question or "")[:80]
            print(f"  · open unverified gap {gap.id} [{gap.source_channel}]: {question}")


def sync_catalogs(conns: Dict[int, models.DatabaseConnection], changes: List[str], apply: bool) -> None:
    from services.erd_service import sync_catalog_for_connection_best_effort

    for conn in conns.values():
        if _db_type(conn) not in RELATIONAL_DB_TYPES:
            continue
        if not apply:
            _log(changes, f"catalog: would sync connection {conn.id} ({conn.db_type})")
            continue
        ok = sync_catalog_for_connection_best_effort(conn.id)
        _log(changes, f"catalog: sync connection {conn.id} ({conn.db_type}) -> {'ok' if ok else 'FAILED'}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write changes (default is a dry run)")
    parser.add_argument("--tenant-id", type=int, help="limit to one tenant")
    parser.add_argument("--dismiss-gap-ids", default="", help="comma-separated knowledge gap ids to dismiss")
    parser.add_argument("--skip-catalog", action="store_true", help="do not connect to customer databases")
    args = parser.parse_args()
    gap_ids = [int(x) for x in args.dismiss_gap_ids.split(",") if x.strip()]

    db = SessionLocal()
    total = 0
    try:
        tenants = db.query(models.Tenant)
        if args.tenant_id:
            tenants = tenants.filter(models.Tenant.id == args.tenant_id)
        for tenant in tenants.order_by(models.Tenant.id).all():
            slug = _slug_for(tenant)
            conns = {
                c.id: c
                for c in db.query(models.DatabaseConnection).filter(models.DatabaseConnection.tenant_id == tenant.id).all()
            }
            print(f"Tenant {tenant.id} ({slug or 'custom'})")
            changes: List[str] = []
            fix_glossary(db, tenant, slug, conns, changes)
            fix_saved_analyses(db, tenant, slug, conns, changes)
            db.flush()
            fix_source_dependencies(db, tenant, conns, changes)
            fix_csv_caches(db, tenant, changes, args.apply)
            fix_ai_insights(db, tenant, changes)
            list_or_dismiss_gaps(db, tenant, gap_ids, changes)
            if args.apply:
                db.commit()
            else:
                db.rollback()
            if not args.skip_catalog:
                sync_catalogs(conns, changes, args.apply)
            total += len(changes)
        print(f"{'Applied' if args.apply else 'Dry run:'} {total} change(s).")
        return 0
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
