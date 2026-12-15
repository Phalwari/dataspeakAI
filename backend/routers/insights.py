"""
Database AI Insights Router (6-Layer Relational Analysis Engine)
Generates comprehensive executive playbooks, KPI recipes, smart charts, anomalies,
and multi-table relational insights.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse, HTMLResponse
from sqlalchemy.orm import Session, joinedload, selectinload
from typing import Optional, Dict, Any, List
import json
import html
import logging
import queue
import re
import threading
import time

import models
import schemas
from database import SessionLocal, get_db
from dependencies import get_current_user
from services.db_pipeline_service import (
    db_pipeline_service, _normalize_date_range, InsightConnectionNotFound, InvalidInsightScope,
)
from services.llm_scope import set_llm_scope
from services.insights_action_executor import execute_recommendation_action
from services.insights_engine import INSIGHT_CATEGORIES, insights_engine

router = APIRouter(prefix="/api/insights", tags=["Database Insights"])
logger = logging.getLogger(__name__)


def _record_insight_audit(
    db: Session, *, tenant_id: int, user_id: Optional[int], connection_id: Optional[int],
    action: str, result_status: str, started: float,
    table: Optional[str] = None, date_from: Optional[str] = None,
    date_to: Optional[str] = None, entry: Optional[models.AuditLog] = None,
) -> Optional[models.AuditLog]:
    """Persist a bounded audit envelope without source rows or provider details."""
    if not isinstance(db, Session):
        return None  # Direct offline render tests use a non-database stub.
    safe_table = table if isinstance(table, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", table) else None
    details = {
        "connection_id": connection_id,
        "filters": {"table": safe_table, "date_from": date_from, "date_to": date_to},
        "status": result_status,
        "duration_ms": max(0, int((time.monotonic() - started) * 1000)),
    }
    try:
        audit = entry or models.AuditLog(
            tenant_id=tenant_id, user_id=user_id, action=f"insights.{action}",
        )
        audit.details = details
        db.add(audit)
        db.commit()
        return audit
    except Exception:
        db.rollback()
        logger.error("Insights audit write failed")
        raise HTTPException(status_code=503, detail="Insights audit logging unavailable") from None


def _audit_result_status(result: Dict[str, Any]) -> str:
    summary = result.get("executive_summary") or {}
    return "fallback" if isinstance(summary, dict) and summary.get("source") == "deterministic_fallback" else "success"


def _owned_connection(db: Session, connection_id: int, tenant_id: int) -> models.DatabaseConnection:
    connection = (
        db.query(models.DatabaseConnection)
        .filter(
            models.DatabaseConnection.id == connection_id,
            models.DatabaseConnection.tenant_id == tenant_id,
        )
        .first()
    )
    if not connection:
        raise HTTPException(status_code=404, detail="Database connection not found")
    return connection


def _validated_dates(date_from: Optional[str], date_to: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    try:
        normalized_from, normalized_to, _ = _normalize_date_range(date_from, date_to)
        return normalized_from, normalized_to
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date filter") from None


# ── Phase 3: Dynamic AI Insights & Recommendation Engine ──────────────────

_ROUTE_REMAPS = {
    "/dashboard/analytics": "/dashboard/insights",
    "/dashboard/saved-analyses": "/dashboard/analyses",
    "/dashboard/business-insights": "/dashboard/insights",
}

_VALID_DASHBOARD_ROUTES = {
    "/dashboard",
    "/dashboard/chat",
    "/dashboard/databases",
    "/dashboard/knowledge-base",
    "/dashboard/knowledge",
    "/dashboard/glossary",
    "/dashboard/evidence",
    "/dashboard/analyses",
    "/dashboard/feedback",
    "/dashboard/alerts",
    "/dashboard/monitoring",
    "/dashboard/joins",
    "/dashboard/upload-documents",
    "/dashboard/insights",
    "/dashboard/csv-analytics",
    "/dashboard/ai-insights",
    "/dashboard/ai-credentials",
    "/dashboard/chatbot",
    "/dashboard/widget",
    "/dashboard/voice-support",
    "/dashboard/usage",
    "/dashboard/logs",
    "/dashboard/settings",
}


def _sanitize_action_url(url: Optional[str]) -> Optional[str]:
    if not isinstance(url, str):
        return None
    trimmed = url.strip()
    if not trimmed:
        return None
    path, sep, query = trimmed.partition("?")
    path = _ROUTE_REMAPS.get(path, path)
    if path in _VALID_DASHBOARD_ROUTES or re.fullmatch(r"/dashboard/databases/\d+/erd", path):
        return f"{path}{sep}{query}" if sep else path
    return None


def _serialize_insight(insight: models.GeneratedInsight) -> schemas.GeneratedInsightItem:
    return schemas.GeneratedInsightItem(
        id=insight.id,
        tenant_id=insight.tenant_id,
        database_id=insight.database_id,
        database_name=insight.database.name if insight.database else None,
        title=insight.title,
        category=insight.category,
        severity=insight.severity,
        summary=insight.summary,
        impact_score=insight.impact_score,
        confidence_score=insight.confidence_score,
        status=insight.status,
        created_at=insight.created_at,
        batch_id=insight.batch_id,
        chart_json=insight.chart_json,
        sources_json=insight.sources_json or [],
        evidence_json=insight.evidence_json,
        generation_mode=insight.generation_mode,
        llm_provider=insight.llm_provider,
        helpful_vote=insight.helpful_vote,
        recommendations=[
            schemas.RecommendationItem(
                id=rec.id,
                insight_id=rec.insight_id,
                action_step=rec.action_step,
                priority=rec.priority,
                action_type=rec.action_type,
                action_url=_sanitize_action_url(rec.action_url),
                status=rec.status,
                action_payload_json=rec.action_payload_json,
                executed_resource_type=rec.executed_resource_type,
                executed_resource_id=rec.executed_resource_id,
                executed_resource_url=_sanitize_action_url(rec.executed_resource_url),
                executed_at=rec.executed_at,
            )
            for rec in insight.recommendations
        ],
    )


@router.get("", response_model=schemas.AIInsightsOverviewResponse)
@router.get("/", response_model=schemas.AIInsightsOverviewResponse)
def get_ai_insights(
    database_id: Optional[int] = Query(None, description="Optional database connection filter"),
    include_global: bool = Query(False, description="Include tenant-wide insights when filtering by database_id"),
    category: Optional[str] = Query(None, description="Category filter (All, Revenue, Performance, etc.)"),
    severity: Optional[str] = Query(None, description="Severity filter (critical, warning, alert, opportunity)"),
    status: Optional[str] = Query("active", description="Status filter (active, dismissed, archived, all)"),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Retrieves tenant-wide or database-scoped dynamic AI insights and recommendations.
    If no insights exist yet for the tenant (and no database_id filter is active), triggers initial synthesis.
    """
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="User must belong to a tenant.")

    tenant_id = current_user.tenant_id

    # Verify database ownership if scoped to prevent cross-tenant enumeration or leaks
    if database_id is not None:
        db_conn = db.query(models.DatabaseConnection).filter(
            models.DatabaseConnection.id == database_id,
            models.DatabaseConnection.tenant_id == tenant_id
        ).first()
        if not db_conn:
            raise HTTPException(status_code=404, detail="Database connection not found.")

    # Opportunistically generate initial insights ONLY when unfiltered and tenant has 0 insights of any status
    if database_id is None:
        total_tenant_insights = db.query(models.GeneratedInsight).filter(
            models.GeneratedInsight.tenant_id == tenant_id
        ).count()
        if total_tenant_insights == 0:
            telemetry = insights_engine.collect_tenant_telemetry(tenant_id, None, db)
            if telemetry.get("has_data"):
                insights_engine.refresh_tenant_insights(tenant_id, None, db, user=current_user)

    # Base query for tenant
    base_query = db.query(models.GeneratedInsight).filter(
        models.GeneratedInsight.tenant_id == tenant_id
    )

    if database_id is not None:
        if include_global:
            base_query = base_query.filter(
                (models.GeneratedInsight.database_id == database_id) | (models.GeneratedInsight.database_id.is_(None))
            )
        else:
            base_query = base_query.filter(models.GeneratedInsight.database_id == database_id)

    # Summary metrics across active insights
    active_insights = base_query.filter(models.GeneratedInsight.status == "active").all()
    total_active = len(active_insights)
    critical_count = sum(1 for i in active_insights if i.severity in ("critical", "warning", "alert"))
    opportunities_count = sum(1 for i in active_insights if i.severity == "opportunity")

    # Pending recommendations count
    active_insight_ids = [i.id for i in active_insights]
    pending_actions = 0
    if active_insight_ids:
        pending_actions = db.query(models.Recommendation).filter(
            models.Recommendation.insight_id.in_(active_insight_ids),
            models.Recommendation.status == "pending"
        ).count()

    summary_stats = schemas.AIInsightsSummaryStats(
        total_insights=total_active,
        critical_count=critical_count,
        opportunities_count=opportunities_count,
        pending_actions_count=pending_actions,
    )

    # Filtered query
    filtered_query = db.query(models.GeneratedInsight).filter(
        models.GeneratedInsight.tenant_id == tenant_id
    )
    if database_id is not None:
        if include_global:
            filtered_query = filtered_query.filter(
                (models.GeneratedInsight.database_id == database_id) | (models.GeneratedInsight.database_id.is_(None))
            )
        else:
            filtered_query = filtered_query.filter(models.GeneratedInsight.database_id == database_id)

    if status and status.lower() != "all":
        filtered_query = filtered_query.filter(models.GeneratedInsight.status == status.lower())

    if category and category.lower() != "all":
        filtered_query = filtered_query.filter(models.GeneratedInsight.category.ilike(f"%{category}%"))

    if severity and severity.lower() != "all":
        filtered_query = filtered_query.filter(models.GeneratedInsight.severity == severity.lower())

    insights_records = (
        filtered_query
        .options(
            joinedload(models.GeneratedInsight.database),
            selectinload(models.GeneratedInsight.recommendations)
        )
        .order_by(models.GeneratedInsight.created_at.desc())
        .all()
    )

    # Check if tenant has any connected databases or query logs
    has_sources = (
        db.query(models.DatabaseConnection).filter(models.DatabaseConnection.tenant_id == tenant_id).count() > 0 or
        db.query(models.QueryLog).filter(models.QueryLog.tenant_id == tenant_id).count() > 0 or
        db.query(models.Document).filter(models.Document.tenant_id == tenant_id).count() > 0
    )

    return schemas.AIInsightsOverviewResponse(
        summary=summary_stats,
        insights=[_serialize_insight(i) for i in insights_records],
        available_categories=["All", *INSIGHT_CATEGORIES],
        has_connected_sources=has_sources,
    )


@router.post("/refresh", response_model=schemas.AIInsightsRefreshResponse)
def refresh_ai_insights(
    database_id: Optional[int] = Query(None, description="Optional database connection filter"),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Triggers fresh synthesis of AI business insights and recommendations using Google Gemini 2.5 Flash
    (or deterministic fallback) based on real telemetry.
    """
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="User must belong to a tenant.")

    started = time.monotonic()

    try:
        # Verify ownership before touching a connection cache.
        if database_id is not None:
            _owned_connection(db, database_id, current_user.tenant_id)
            db_pipeline_service.invalidate_connection_cache(
                db=db, tenant_id=current_user.tenant_id, connection_id=database_id,
            )

        refreshed = insights_engine.refresh_tenant_insights(
            tenant_id=current_user.tenant_id,
            database_id=database_id,
            db=db,
            user=current_user,
        )
    except Exception:
        _record_insight_audit(
            db, tenant_id=current_user.tenant_id, user_id=getattr(current_user, "id", None),
            connection_id=database_id, action="refresh", result_status="error", started=started,
        )
        raise
    _record_insight_audit(
        db, tenant_id=current_user.tenant_id, user_id=getattr(current_user, "id", None),
        connection_id=database_id, action="refresh", result_status="success", started=started,
    )

    return schemas.AIInsightsRefreshResponse(
        message="AI insights and recommendations successfully synthesized.",
        refreshed_count=len(refreshed),
        insights=[_serialize_insight(i) for i in refreshed],
    )


@router.get("/refresh/stream")
def stream_refresh_ai_insights(
    database_id: Optional[int] = Query(None, description="Optional database connection filter"),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """SSE streaming endpoint for Decision Hub multi-source refresh progress."""
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="User must belong to a tenant.")

    if database_id is not None:
        _owned_connection(db, database_id, current_user.tenant_id)
        db_pipeline_service.invalidate_connection_cache(
            db=db, tenant_id=current_user.tenant_id, connection_id=database_id,
        )

    started = time.monotonic()
    tenant_id = current_user.tenant_id
    user_id = getattr(current_user, "id", None)
    bind = db.get_bind()

    def event_generator():
        ev_queue: queue.Queue = queue.Queue()
        sentinel = object()
        result_holder: Dict[str, Any] = {}

        def progress_cb(stage: str, message: str) -> None:
            ev_queue.put({"stage": stage, "message": message})

        def worker() -> None:
            worker_db = Session(bind=bind) if bind is not None else SessionLocal()
            try:
                set_llm_scope(tenant_id, user_id)
                worker_user = (
                    worker_db.query(models.User).filter(models.User.id == user_id).first()
                    if user_id is not None
                    else None
                )
                refreshed = insights_engine.refresh_tenant_insights(
                    tenant_id=tenant_id,
                    database_id=database_id,
                    db=worker_db,
                    user=worker_user,
                    progress_cb=progress_cb,
                )
                result_holder["insights"] = [
                    _serialize_insight(i).model_dump(mode="json") for i in refreshed
                ]
            except Exception as exc:
                logger.error("Insights refresh stream failed (%s)", type(exc).__name__)
                result_holder["error"] = "Insights refresh stream failed"
            finally:
                try:
                    worker_db.close()
                except Exception:
                    pass
                ev_queue.put(sentinel)

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        result_status = "error"
        try:
            while True:
                item = ev_queue.get()
                if item is sentinel:
                    break
                yield f"data: {json.dumps(item)}\n\n"

            if "error" in result_holder:
                yield f"data: {json.dumps({'stage': 'error', 'message': result_holder['error']})}\n\n"
            else:
                serialized = result_holder.get("insights") or []
                result_status = "success"
                payload = {
                    "stage": "complete",
                    "message": "AI insights and recommendations successfully synthesized.",
                    "refreshed_count": len(serialized),
                    "insights": serialized,
                }
                yield f"data: {json.dumps(payload)}\n\n"
        finally:
            audit_db = Session(bind=bind) if bind is not None else SessionLocal()
            try:
                _record_insight_audit(
                    audit_db, tenant_id=tenant_id, user_id=user_id,
                    connection_id=database_id, action="refresh", result_status=result_status, started=started,
                )
            except Exception:
                logger.warning("SSE refresh audit write skipped")
            finally:
                try:
                    audit_db.close()
                except Exception:
                    pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/recommendations/{recommendation_id}/execute", response_model=schemas.RecommendationExecuteResponse)
def execute_recommendation(
    recommendation_id: int,
    payload: Optional[schemas.RecommendationExecuteRequest] = None,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Idempotently executes a one-click recommendation action within the caller's tenant."""
    return execute_recommendation_action(
        db,
        current_user,
        recommendation_id,
        payload or schemas.RecommendationExecuteRequest(),
    )


@router.post("/{insight_id}/feedback", response_model=schemas.GeneratedInsightItem)
def submit_insight_feedback(
    insight_id: int,
    payload: schemas.InsightFeedbackRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Records helpfulness vote (-1, 0, 1) on a generated insight."""
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="User must belong to a tenant.")

    insight = (
        db.query(models.GeneratedInsight)
        .filter(
            models.GeneratedInsight.id == insight_id,
            models.GeneratedInsight.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not insight:
        raise HTTPException(status_code=404, detail="Insight not found.")

    insight.helpful_vote = payload.helpful_vote
    db.commit()
    db.refresh(insight)
    return _serialize_insight(insight)


@router.put("/recommendations/{recommendation_id}/status", response_model=schemas.RecommendationItem)
def update_recommendation_status(
    recommendation_id: int,
    payload: schemas.RecommendationStatusUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Updates a recommendation's status (pending vs completed).
    Ensures strict tenant ownership verification via join with GeneratedInsight.
    """
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="User must belong to a tenant.")

    rec = (
        db.query(models.Recommendation)
        .join(models.GeneratedInsight)
        .filter(
            models.Recommendation.id == recommendation_id,
            models.GeneratedInsight.tenant_id == current_user.tenant_id
        )
        .first()
    )
    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found.")

    valid_statuses = {"pending", "completed"}
    if payload.status.lower() not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of {valid_statuses}")

    rec.status = payload.status.lower()
    db.commit()
    db.refresh(rec)

    return schemas.RecommendationItem.model_validate(rec)


@router.put("/{insight_id}/status", response_model=schemas.GeneratedInsightItem)
def update_insight_status(
    insight_id: int,
    payload: schemas.GeneratedInsightStatusUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Updates an insight's status (active vs dismissed vs actioned).
    Ensures strict tenant ownership verification.
    """
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="User must belong to a tenant.")

    insight = db.query(models.GeneratedInsight).filter(
        models.GeneratedInsight.id == insight_id,
        models.GeneratedInsight.tenant_id == current_user.tenant_id
    ).first()
    if not insight:
        raise HTTPException(status_code=404, detail="Insight not found.")

    valid_statuses = {"active", "dismissed", "actioned"}
    if payload.status.lower() not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of {valid_statuses}")

    insight.status = payload.status.lower()
    db.commit()
    db.refresh(insight)

    return _serialize_insight(insight)


# ── Existing Database AI Insights Endpoints ────────────────────────────────


@router.get("/generate/{connection_id}")
def generate_database_insights(
    connection_id: int,
    table: Optional[str] = Query(None, description="Filter insights to a specific table"),
    refresh: bool = Query(False, description="Bypass cache and force re-generation"),
    date_from: Optional[str] = Query(None, description="Start date (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(None, description="End date (YYYY-MM-DD)"),
    filter_column: Optional[str] = Query(None, description="Validated dimension filter column"),
    filter_value: Optional[str] = Query(None, description="Exact dimension filter value"),
    filters: Optional[str] = Query(
        None,
        max_length=8000,
        description='JSON list of dimension filters, e.g. [{"column": "orders.region", "value": "EMEA"}]',
    ),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Generate 6-Layer Enterprise Database AI Insights for a connected database.
    Produces executive summary, KPI metrics, charts, anomaly flags, and strategic playbook.
    Accepts one legacy ``filter_column``/``filter_value`` pair and/or a ``filters`` JSON list.
    """
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="User must belong to a tenant.")

    parsed_filters = None
    if isinstance(filters, str) and filters.strip():
        try:
            parsed_filters = json.loads(filters)
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="filters must be a JSON list of {column, value} objects") from None
        if not isinstance(parsed_filters, list):
            raise HTTPException(status_code=422, detail="filters must be a JSON list of {column, value} objects")

    date_from, date_to = _validated_dates(date_from, date_to)
    started = time.monotonic()
    set_llm_scope(current_user.tenant_id, current_user.id)
    try:
        result = db_pipeline_service.run_db_pipeline(
            db=db,
            connection_id=connection_id,
            tenant_id=current_user.tenant_id,
            user_id=current_user.id,
            selected_table=table,
            date_from=date_from,
            date_to=date_to,
            filter_column=filter_column,
            filter_value=filter_value,
            filters=parsed_filters,
            force_refresh=refresh,
        )
    except ValueError as error:
        _record_insight_audit(
            db, tenant_id=current_user.tenant_id, user_id=current_user.id,
            connection_id=connection_id, action="generate", result_status="error",
            started=started, table=table, date_from=date_from, date_to=date_to,
        )
        if isinstance(error, InvalidInsightScope):
            raise HTTPException(status_code=422, detail=str(error)) from None
        if isinstance(error, InsightConnectionNotFound):
            raise HTTPException(status_code=404, detail="Database connection not found") from None
        # Any other ValueError comes from the source database or its driver; never echo it.
        logger.warning("Insights request rejected (%s)", type(error).__name__)
        raise HTTPException(
            status_code=422,
            detail="Insights could not be generated for this connection. Check its settings and try Refresh.",
        ) from None
    except Exception:
        _record_insight_audit(
            db, tenant_id=current_user.tenant_id, user_id=current_user.id,
            connection_id=connection_id, action="generate", result_status="error",
            started=started, table=table, date_from=date_from, date_to=date_to,
        )
        logger.exception("Database insights generation failed")
        raise HTTPException(status_code=500, detail="Failed to generate database insights")
    _record_insight_audit(
        db, tenant_id=current_user.tenant_id, user_id=current_user.id,
        connection_id=connection_id, action="generate", result_status=_audit_result_status(result),
        started=started, table=table, date_from=date_from, date_to=date_to,
    )
    return result


@router.post("/pipeline/{connection_id}")
def run_database_pipeline_post(
    connection_id: int,
    payload: Dict[str, Any] = {},
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """POST alias for running the 6-layer database analysis pipeline."""
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="User must belong to a tenant.")

    table = payload.get("table")
    refresh = payload.get("refresh", False)
    date_from = payload.get("date_from")
    date_to = payload.get("date_to")
    filter_column = payload.get("filter_column")
    filter_value = payload.get("filter_value")
    date_from, date_to = _validated_dates(date_from, date_to)
    started = time.monotonic()
    set_llm_scope(current_user.tenant_id, current_user.id)

    try:
        result = db_pipeline_service.run_db_pipeline(
            db=db,
            connection_id=connection_id,
            tenant_id=current_user.tenant_id,
            user_id=current_user.id,
            selected_table=table,
            date_from=date_from,
            date_to=date_to,
            filter_column=filter_column,
            filter_value=filter_value,
            force_refresh=refresh,
        )
    except ValueError as error:
        _record_insight_audit(
            db, tenant_id=current_user.tenant_id, user_id=current_user.id,
            connection_id=connection_id, action="pipeline", result_status="error",
            started=started, table=table, date_from=date_from, date_to=date_to,
        )
        if isinstance(error, InvalidInsightScope):
            raise HTTPException(status_code=422, detail=str(error)) from None
        if isinstance(error, InsightConnectionNotFound):
            raise HTTPException(status_code=404, detail="Database connection not found") from None
        # Any other ValueError comes from the source database or its driver; never echo it.
        logger.warning("Insights request rejected (%s)", type(error).__name__)
        raise HTTPException(
            status_code=422,
            detail="Insights could not be generated for this connection. Check its settings and try Refresh.",
        ) from None
    except Exception:
        _record_insight_audit(
            db, tenant_id=current_user.tenant_id, user_id=current_user.id,
            connection_id=connection_id, action="pipeline", result_status="error",
            started=started, table=table, date_from=date_from, date_to=date_to,
        )
        logger.exception("Database pipeline execution failed")
        raise HTTPException(status_code=500, detail="Database pipeline execution failed")
    _record_insight_audit(
        db, tenant_id=current_user.tenant_id, user_id=current_user.id,
        connection_id=connection_id, action="pipeline", result_status=_audit_result_status(result),
        started=started, table=table, date_from=date_from, date_to=date_to,
    )
    return result


@router.get("/pipeline/{connection_id}/stream")
def stream_database_pipeline(
    connection_id: int,
    table: Optional[str] = Query(None),
    refresh: bool = Query(False),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    filter_column: Optional[str] = Query(None),
    filter_value: Optional[str] = Query(None),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """SSE streaming endpoint for 6-layer pipeline progress animation."""
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="Unauthorized")

    # Resolve tenant ownership before the generator can read the Redis or DB cache.
    _owned_connection(db, connection_id, current_user.tenant_id)
    date_from, date_to = _validated_dates(date_from, date_to)
    started = time.monotonic()
    audit_entry = _record_insight_audit(
        db, tenant_id=current_user.tenant_id, user_id=current_user.id,
        connection_id=connection_id, action="stream", result_status="in_progress",
        started=started, table=table, date_from=date_from, date_to=date_to,
    )

    def event_generator():
        result_status = "error"
        set_llm_scope(current_user.tenant_id, current_user.id)
        try:
            gen = db_pipeline_service.run_db_pipeline_stream(
                db=db, connection_id=connection_id, tenant_id=current_user.tenant_id,
                user_id=current_user.id, selected_table=table,
                date_from=date_from, date_to=date_to, force_refresh=refresh,
                filter_column=filter_column, filter_value=filter_value,
            )
            for event in gen:
                if event.get("type") == "result":
                    result_status = _audit_result_status(event.get("data") or {})
                elif event.get("type") == "error":
                    result_status = "error"
                yield f"data: {json.dumps(event)}\n\n"
        except Exception:
            logger.error("Insights stream failed")
            yield f"data: {json.dumps({'type': 'error', 'message': 'Insights stream failed'})}\n\n"
        finally:
            _record_insight_audit(
                db, tenant_id=current_user.tenant_id, user_id=current_user.id,
                connection_id=connection_id, action="stream", result_status=result_status,
                started=started, table=table, date_from=date_from, date_to=date_to,
                entry=audit_entry,
            )

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/export/{connection_id}", response_class=HTMLResponse)
def export_insights(
    connection_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Export cached or freshly generated business insights as an HTML report."""
    connection = _owned_connection(db, connection_id, current_user.tenant_id)
    started = time.monotonic()
    set_llm_scope(current_user.tenant_id, current_user.id)

    try:
        insights_data = db_pipeline_service.run_db_pipeline(
            db=db,
            connection_id=connection_id,
            tenant_id=current_user.tenant_id,
            user_id=current_user.id,
            force_refresh=False
        )
    except Exception:
        _record_insight_audit(
            db, tenant_id=current_user.tenant_id, user_id=current_user.id,
            connection_id=connection_id, action="export", result_status="error", started=started,
        )
        logger.exception("Insights export generation failed")
        raise HTTPException(status_code=500, detail="Failed to generate insights for export")

    def esc(value: Any) -> str:
        return html.escape("" if value is None else str(value), quote=True)

    summary_data = insights_data.get("executive_summary") or insights_data.get("business_summary") or {}
    if not isinstance(summary_data, dict):
        summary_data = {}
    summary_text = summary_data.get("executive_summary")
    summary_source = summary_data.get("source")
    summary_heading = (
        "Auto-generated summary (AI unavailable)" if summary_source == "deterministic_fallback"
        else "AI Executive Summary" if summary_source == "llm" else "Executive Summary"
    )
    summary_html = (
        f'<div class="section-title">{esc(summary_heading)}</div><div class="card">{esc(summary_text)}</div>'
        if summary_text else ""
    )

    business_name = connection.name or connection.database or connection.db_type.capitalize()
    observations = insights_data.get("observations", [])
    # V2 does not compute anomalies; omit the section rather than claim a clean check.
    anomalies_checked = "anomalies" in insights_data
    anomalies = insights_data.get("anomalies", []) or []
    recommendations = insights_data.get("insights", []) or insights_data.get("recommendations", [])

    metrics_html = ""
    key_metrics = insights_data.get("key_metrics", [])
    if not key_metrics and "business_summary" in insights_data:
        key_metrics = insights_data["business_summary"].get("key_metrics", [])

    headline_metrics = [m for m in key_metrics if m.get("tier") == "headline"]
    if headline_metrics:
        key_metrics = headline_metrics
    for m in key_metrics:
        metric_value = m.get("value")
        if m.get("status") in ("unavailable", "error") or metric_value is None:
            metric_value = "N/A"
        metrics_html += f"""
        <div class="metric-card">
            <div class="metric-title">{esc(m.get('label', 'Metric'))}</div>
            <div class="metric-value">{esc(metric_value)}</div>
            <div class="metric-desc">{esc(m.get('description', ''))}</div>
        </div>
        """

    obs_html = ""
    for o in observations:
        obs_html += f"""
        <div class="card obs-card">
            <strong>Observation:</strong> {esc(o)}
        </div>
        """
    if not observations:
        obs_html = "<p>No general observations compiled.</p>"

    anom_html = ""
    for a in anomalies:
        anom_html += f"""
        <div class="card anom-card">
            <strong>Anomaly in {esc(a.get('field', 'Field'))}:</strong> Value {esc(a.get('value', 'N/A'))} deviates by {esc(a.get('deviation', 'N/A'))} (Reason: {esc(a.get('reason', 'N/A'))})
        </div>
        """
    if not anomalies:
        anom_html = (
            "<div class='card clean-card'>✓ No anomalies detected in current tables.</div>"
            if anomalies_checked else "<p>Anomaly detection is not part of this report.</p>"
        )

    rec_html = ""
    for r in recommendations:
        if isinstance(r, str):
            rec_html += f'<div class="card rec-card"><p>{esc(r)}</p></div>'
            continue
        if not isinstance(r, dict):
            continue
        impact = esc(str(r.get('impact', 'LOW')).upper())
        impact_class = esc(f"badge-{impact.lower()}")
        rec_html += f"""
        <div class="card rec-card">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                <strong style="font-size: 16px;">{esc(r.get('title', 'Recommendation'))}</strong>
                <span class="badge {impact_class}">{impact}</span>
            </div>
            <p>{esc(r.get('description', ''))}</p>
            <p style="font-style: italic; font-size: 13px; color: #555;">Suggested Action: {esc(r.get('suggested_action', ''))}</p>
        </div>
        """
    if not recommendations:
        rec_html = "<p>No recommendations available.</p>"

    html_content = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
    <title>DataSpeakAI Insights Report - {esc(business_name)}</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            color: #333;
            background-color: #f8fafc;
            margin: 0;
            padding: 40px;
            line-height: 1.6;
        }}
        .container {{
            max-width: 900px;
            margin: 0 auto;
            background: #fff;
            padding: 40px;
            border-radius: 12px;
            box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1);
        }}
        .header {{
            border-bottom: 2px solid #e2e8f0;
            padding-bottom: 24px;
            margin-bottom: 30px;
        }}
        .header h1 {{ margin: 0; font-size: 28px; color: #1e293b; }}
        .header p {{ margin: 8px 0 0 0; color: #64748b; font-size: 14px; }}
        .section-title {{
            font-size: 20px;
            color: #1e293b;
            border-bottom: 1px solid #e2e8f0;
            padding-bottom: 8px;
            margin-top: 40px;
            margin-bottom: 20px;
        }}
        .grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }}
        .metric-card {{
            background: #f1f5f9;
            border-radius: 8px;
            padding: 20px;
            border: 1px solid #e2e8f0;
        }}
        .metric-title {{ font-size: 14px; color: #64748b; text-transform: uppercase; font-weight: 600; margin-bottom: 8px; }}
        .metric-value {{ font-size: 28px; font-weight: bold; color: #0f172a; margin-bottom: 4px; }}
        .metric-desc {{ font-size: 12px; color: #94a3b8; }}
        .card {{
            background: #fff;
            border: 1px solid #e2e8f0;
            border-radius: 8px;
            padding: 16px;
            margin-bottom: 12px;
        }}
        .obs-card {{ border-left: 4px solid #3b82f6; }}
        .anom-card {{ border-left: 4px solid #ef4444; background: #fff5f5; }}
        .rec-card {{ border-left: 4px solid #10b981; }}
        .clean-card {{ border-left: 4px solid #10b981; color: #065f46; font-weight: 500; background: #f0fdf4; }}
        .badge {{ padding: 4px 8px; border-radius: 4px; font-size: 11px; font-weight: bold; }}
        .badge-high {{ background: #fee2e2; color: #991b1b; }}
        .badge-medium {{ background: #fef3c7; color: #92400e; }}
        .badge-low {{ background: #e0e7ff; color: #3730a3; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>DataSpeakAI Intelligence Report</h1>
            <p>Database: <strong>{esc(business_name)}</strong> | Type: {esc(connection.db_type.upper())} | Status: {esc(connection.status.upper())}</p>
        </div>
        {summary_html}
        <div class="section-title">Key Executive Performance Metrics</div>
        <div class="grid">{metrics_html}</div>
        <div class="section-title">Strategic Observations & Insights</div>
        <div>{obs_html}</div>
        <div class="section-title">Statistical Anomaly Detections</div>
        <div>{anom_html}</div>
        <div class="section-title">AI Prescriptive Action Playbook</div>
        <div>{rec_html}</div>
    </div>
</body>
</html>"""
    _record_insight_audit(
        db, tenant_id=current_user.tenant_id, user_id=current_user.id,
        connection_id=connection_id, action="export", result_status=_audit_result_status(insights_data),
        started=started,
    )
    return HTMLResponse(content=html_content)
