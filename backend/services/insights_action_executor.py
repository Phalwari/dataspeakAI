"""
One-click Action Executor for AI Insights Decision Hub recommendations.
Supports idempotent execution of:
  - create_alert: creates approved GlossaryTerm + AlertRule + initial evaluation
  - save_analysis: creates SavedAnalysis + initial AnalysisRun snapshot
  - resolve_knowledge_gap: RBAC-guarded synchronous FAQ resolution via knowledge_gap_service
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

import auth
import models
import schemas
from services.alert_service import evaluate_alert_rule
from services.analysis_scheduler import build_analysis_snapshot
from services.knowledge_gap_service import GapAlreadyClosed, resolve_gap_to_kb
from services.sql_engine import validate_read_only_sql

logger = logging.getLogger(__name__)

_VALID_COMPARISON_OPS = {"gt", "gte", "lt", "lte", "eq"}
_VALID_CADENCES = {"hourly", "daily", "weekly", "monthly"}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _owned_connection_or_404(
    db: Session,
    connection_id: Optional[int],
    tenant_id: int,
) -> Optional[models.DatabaseConnection]:
    if connection_id is None:
        return None
    conn = (
        db.query(models.DatabaseConnection)
        .filter(
            models.DatabaseConnection.id == connection_id,
            models.DatabaseConnection.tenant_id == tenant_id,
        )
        .first()
    )
    if not conn:
        raise HTTPException(status_code=404, detail="Database connection not found.")
    return conn


def _validate_sql_or_400(sql_text: str, dialect: Optional[str]) -> str:
    ok, reason = validate_read_only_sql(sql_text, dialect=dialect)
    if not ok:
        raise HTTPException(status_code=400, detail=f"Invalid read-only SQL: {reason}")
    return sql_text.strip()


def _execute_create_alert(
    db: Session,
    current_user: models.User,
    insight: models.GeneratedInsight,
    rec: models.Recommendation,
    payload: Dict[str, Any],
    overrides: schemas.RecommendationExecuteRequest,
    now: datetime,
) -> tuple[str, int, str]:
    tenant_id = current_user.tenant_id
    connection_id = payload.get("connection_id") or insight.database_id
    conn = _owned_connection_or_404(db, connection_id, tenant_id)
    dialect = conn.db_type if conn else None

    title = (overrides.title or payload.get("title") or rec.action_step or insight.title).strip()[:200]
    raw_sql = payload.get("glossary_sql")
    if not isinstance(raw_sql, str) or not raw_sql.strip():
        raise HTTPException(
            status_code=400,
            detail="create_alert requires a valid non-empty glossary_sql.",
        )
    glossary_sql = _validate_sql_or_400(raw_sql, dialect)

    comparison_op = (overrides.comparison_op or payload.get("comparison_op") or "gt").lower()
    if comparison_op not in _VALID_COMPARISON_OPS:
        comparison_op = "gt"

    cadence = (overrides.cadence or payload.get("cadence") or "daily").lower()
    if cadence not in _VALID_CADENCES:
        cadence = "daily"

    threshold_value = overrides.threshold_value
    if threshold_value is None:
        raw_thresh = payload.get("threshold_value")
        if isinstance(raw_thresh, bool) or not isinstance(raw_thresh, (int, float)):
            raise HTTPException(
                status_code=400,
                detail="create_alert requires a numeric threshold_value.",
            )
        threshold_value = float(raw_thresh)

    term = models.GlossaryTerm(
        tenant_id=tenant_id,
        connection_id=conn.id if conn else None,
        term=title[:150],
        definition=(insight.summary or rec.action_step or title)[:1000],
        synonyms=[],
        sql_expression=glossary_sql,
        status="approved",
        created_by=current_user.id,
        approved_by=current_user.id,
        approved_at=now,
    )
    db.add(term)
    db.flush()

    rule = models.AlertRule(
        tenant_id=tenant_id,
        created_by_user_id=current_user.id,
        glossary_term_id=term.id,
        connection_id=conn.id if conn else None,
        name=title,
        description=insight.summary,
        rule_type="threshold",
        comparison_op=comparison_op,
        threshold_value=threshold_value,
        cadence=cadence,
        status="active",
    )
    db.add(rule)
    db.flush()

    try:
        evaluate_alert_rule(db, rule, preview_only=False)
    except Exception as exc:
        logger.warning("Initial alert evaluation skipped (%s)", type(exc).__name__)

    return "alert_rule", rule.id, "/dashboard/alerts"


def _execute_save_analysis(
    db: Session,
    current_user: models.User,
    insight: models.GeneratedInsight,
    rec: models.Recommendation,
    payload: Dict[str, Any],
    overrides: schemas.RecommendationExecuteRequest,
    now: datetime,
) -> tuple[str, int, str]:
    tenant_id = current_user.tenant_id
    connection_id = payload.get("connection_id") or insight.database_id
    conn = _owned_connection_or_404(db, connection_id, tenant_id)
    dialect = conn.db_type if conn else None

    title = (overrides.title or payload.get("title") or rec.action_step or insight.title).strip()[:200]
    analysis_type = payload.get("analysis_type") or "query_template"
    definition_json = payload.get("definition_json")
    if not isinstance(definition_json, dict):
        definition_json = {}
    else:
        definition_json = dict(definition_json)

    raw_sql = definition_json.get("sql")
    if isinstance(raw_sql, str) and raw_sql.strip():
        definition_json["sql"] = _validate_sql_or_400(raw_sql, dialect)

    analysis = models.SavedAnalysis(
        tenant_id=tenant_id,
        owner_id=current_user.id,
        title=title,
        description=insight.summary,
        analysis_type=analysis_type,
        source_id=conn.id if conn else None,
        parameters_json=definition_json,
        version=1,
        visibility="shared",
    )
    db.add(analysis)
    db.flush()

    snapshot, failure_reason = build_analysis_snapshot(db, analysis, now)
    run = models.AnalysisRun(
        analysis_id=analysis.id,
        schedule_id=None,
        tenant_id=tenant_id,
        run_key=f"insight-rec-{rec.id}-{uuid.uuid4().hex}",
        status="failed" if snapshot.get("completeness") == "failed" else "completed",
        snapshot_json=snapshot,
        failure_reason=failure_reason,
        started_at=now,
        completed_at=now,
        expires_at=now + timedelta(days=90),
    )
    db.add(run)
    db.flush()

    return "saved_analysis", analysis.id, "/dashboard/analyses"


def _execute_resolve_knowledge_gap(
    db: Session,
    current_user: models.User,
    payload: Dict[str, Any],
    overrides: schemas.RecommendationExecuteRequest,
) -> tuple[str, int, str]:
    if not auth.can_manage_sources(current_user):
        raise HTTPException(
            status_code=403,
            detail="Only admins or source managers can resolve knowledge gaps.",
        )

    gap_id = payload.get("gap_id")
    if not gap_id:
        raise HTTPException(status_code=400, detail="Recommendation is missing gap_id.")

    gap = (
        db.query(models.KnowledgeGap)
        .filter(
            models.KnowledgeGap.id == gap_id,
            models.KnowledgeGap.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not gap:
        raise HTTPException(status_code=404, detail="Knowledge gap not found.")

    answer_markdown = (overrides.answer_markdown or payload.get("draft_answer") or "").strip()
    if not answer_markdown:
        raise HTTPException(
            status_code=400,
            detail="answer_markdown is required to resolve a knowledge gap.",
        )

    visibility = (overrides.visibility or payload.get("visibility") or gap.visibility or "internal").lower()
    if visibility not in {"public", "internal"}:
        raise HTTPException(status_code=400, detail="visibility must be 'public' or 'internal'.")

    try:
        resolve_gap_to_kb(
            db,
            gap,
            answer_markdown,
            visibility,
            current_user,
            question_override=overrides.question_override,
        )
    except GapAlreadyClosed as exc:
        raise HTTPException(status_code=409, detail=f"Knowledge gap already {exc.status}.") from None

    return "knowledge_gap", gap.id, "/dashboard/knowledge-base"


def execute_recommendation_action(
    db: Session,
    current_user: models.User,
    recommendation_id: int,
    overrides: schemas.RecommendationExecuteRequest,
) -> schemas.RecommendationExecuteResponse:
    """Execute a recommendation's one-click action idempotently within the caller's tenant."""
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="User must belong to a tenant.")

    rec = (
        db.query(models.Recommendation)
        .join(models.GeneratedInsight)
        .filter(
            models.Recommendation.id == recommendation_id,
            models.GeneratedInsight.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found.")

    payload: Dict[str, Any] = rec.action_payload_json if isinstance(rec.action_payload_json, dict) else {}
    payload_kind = str(payload.get("action_kind") or "").strip().lower()
    override_kind = str(overrides.action_kind or "").strip().lower()
    if override_kind and payload_kind and override_kind != payload_kind:
        raise HTTPException(
            status_code=400,
            detail=f"action_kind override '{override_kind}' does not match recommendation action_kind '{payload_kind}'.",
        )
    action_kind = override_kind or payload_kind

    if rec.status == "completed" and rec.executed_resource_type and rec.executed_resource_url:
        return schemas.RecommendationExecuteResponse(
            recommendation_id=rec.id,
            status=rec.status,
            action_kind=action_kind or rec.executed_resource_type,
            executed_resource_type=rec.executed_resource_type,
            executed_resource_id=rec.executed_resource_id,
            executed_resource_url=rec.executed_resource_url,
            executed_at=rec.executed_at,
            already_executed=True,
            message="Recommendation already executed.",
        )

    now = _utc_now()
    insight = rec.insight

    if action_kind == "create_alert":
        res_type, res_id, res_url = _execute_create_alert(
            db, current_user, insight, rec, payload, overrides, now
        )
    elif action_kind == "save_analysis":
        res_type, res_id, res_url = _execute_save_analysis(
            db, current_user, insight, rec, payload, overrides, now
        )
    elif action_kind == "resolve_knowledge_gap":
        res_type, res_id, res_url = _execute_resolve_knowledge_gap(
            db, current_user, payload, overrides
        )
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported or non-executable action_kind: '{action_kind or 'unknown'}'.",
        )

    rec.status = "completed"
    rec.executed_resource_type = res_type
    rec.executed_resource_id = res_id
    rec.executed_resource_url = res_url
    rec.executed_at = now
    db.add(
        models.AuditLog(
            tenant_id=current_user.tenant_id,
            user_id=current_user.id,
            actor_email=getattr(current_user, "email", None),
            action=f"insight_execute:{action_kind}",
            target_type=res_type,
            target_id=str(res_id),
            details={
                "status": "success",
                "recommendation_id": rec.id,
                "insight_id": insight.id if insight else None,
                "resource_url": res_url,
            },
        )
    )
    db.commit()
    db.refresh(rec)

    return schemas.RecommendationExecuteResponse(
        recommendation_id=rec.id,
        status=rec.status,
        action_kind=action_kind,
        executed_resource_type=res_type,
        executed_resource_id=res_id,
        executed_resource_url=res_url,
        executed_at=rec.executed_at,
        already_executed=False,
        message="Action executed successfully.",
    )
