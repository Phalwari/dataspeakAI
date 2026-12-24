from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
import os
import sys

# Ensure backend directory is in sys.path
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import auth
import models
import schemas
import logging
from database import get_db
from services.llm_scope import set_llm_scope
from dependencies import assert_query_quota_available, get_current_user
from services import sql_engine
from services.pii_service import (
    extract_pii_output_columns,
    get_pii_columns_for_database,
    mask_for_display,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/query", tags=["query"])


@router.post("", response_model=schemas.NLQueryResponse)
def execute_nl_to_sql_query(
    payload: schemas.NLQueryRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to an active tenant."
        )

    if not auth.can_execute_queries(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your role does not have permission to execute database queries."
        )

    # FE-1 follow-up: platform-operator monthly query limit (no-op without an override)
    assert_query_quota_available(db, current_user.tenant_id)
    # AI Credentials: route this request's LLM calls through the member/organization key choice.
    set_llm_scope(current_user.tenant_id, current_user.id)

    # 1. Verify tenant and UserDatabaseAccess to database connection
    from auth import resolve_accessible_database
    db_conn = resolve_accessible_database(
        db,
        current_user,
        payload.database_id,
        tenant_id=current_user.tenant_id,
    )

    # 2. Generate SQL from Natural Language
    gen_result = sql_engine.generate_sql_from_nl(db_conn, payload.query, db)
    generated_sql = gen_result.get("sql", "")
    explanation = gen_result.get("explanation", "")
    gen_error = gen_result.get("error")

    # Helper for logging
    def log_query(status_str: str, exec_ms: float = 0.0, rows_cnt: int = 0, err_msg: str = None):
        try:
            tokens = max(15, len((payload.query or "").split()) * 2 + len((generated_sql or "").split()) * 2 + 30)
            q_log = models.QueryLog(
                tenant_id=current_user.tenant_id,
                user_id=current_user.id,
                database_id=payload.database_id,
                natural_query=payload.query,
                generated_sql=generated_sql,
                status=status_str,
                execution_time_ms=exec_ms,
                rows_returned=rows_cnt,
                tokens_used=tokens,
                error_message=err_msg
            )
            db.add(q_log)

            # Fine-grained Query Auditing & Safety (Phase 4 - Stage 4B)
            exec_q = models.ExecutedQuery(
                tenant_id=current_user.tenant_id,
                user_id=current_user.id,
                database_id=payload.database_id,
                raw_query=payload.query,
                sql_generated=generated_sql,
                execution_time_ms=exec_ms,
                rows_returned=rows_cnt,
                status=status_str,
                was_successful=(status_str == "success"),
                error_message=err_msg
            )
            db.add(exec_q)
            db.flush()

            safety_log = models.QuerySafetyLog(
                query_id=exec_q.id,
                passed_validation=(status_str == "success"),
                violation_details=err_msg
            )
            db.add(safety_log)

            db.commit()
        except Exception as log_err:
            db.rollback()
            logger.exception(f"[QUERY AUDIT] Failed to persist query execution telemetry: {log_err}")

    if gen_error or not generated_sql:
        log_query(status_str="failed", err_msg=gen_error or "No SQL query generated.")
        return schemas.NLQueryResponse(
            query=payload.query,
            generated_sql=generated_sql,
            explanation=explanation or "Failed to generate SQL query.",
            columns=[],
            rows=[],
            row_count=0,
            execution_time_ms=0.0,
            status="error",
            error_detail=gen_error or "No SQL query generated."
        )

    # 3. Safely Execute SQL (with 1-attempt zero-row filter & runtime error repair)
    try:
        try:
            exec_res, updated_nl = sql_engine.execute_sql_with_zero_row_repair(
                db_conn=db_conn,
                nl_res={"sql": generated_sql, "explanation": explanation, "attempts": 1},
                user_question=payload.query,
                db_session=db,
            )
            generated_sql = updated_nl.get("sql", generated_sql)
            explanation = updated_nl.get("explanation") or explanation
        except Exception as first_exec_err:
            if str(getattr(db_conn, "db_type", "") or "").lower() == "mongodb":
                raise
            from services.sql_agent import SQLAgent

            repaired = SQLAgent(max_attempts=1).run(
                db_conn=db_conn,
                user_question=payload.query,
                db_session=db,
                tenant_id=current_user.tenant_id,
                runtime_error_feedback=f"{first_exec_err}\nPrevious SQL: {generated_sql}",
            )
            repaired_sql = (repaired or {}).get("sql", "")
            if (repaired or {}).get("status") != "success" or not repaired_sql:
                raise first_exec_err
            generated_sql = repaired_sql
            explanation = repaired.get("explanation") or explanation
            exec_res = sql_engine.execute_safe_sql(db_conn, generated_sql, db_session=db, current_user=current_user)
        exec_ms = exec_res.get("execution_time_ms", 0.0)
        row_cnt = exec_res.get("row_count", 0)
        known_pii = get_pii_columns_for_database(db, db_conn.id)
        lineage_pii = extract_pii_output_columns(
            generated_sql,
            known_pii_columns=known_pii,
            dialect=getattr(db_conn, "db_type", None),
        )
        combined_pii = set(known_pii) | set(lineage_pii)
        display_rows = mask_for_display(
            exec_res.get("rows", []),
            columns=exec_res.get("columns", []),
            pii_columns=combined_pii,
            user=current_user,
            db=db,
            tenant_id=current_user.tenant_id,
            database_id=db_conn.id,
        )
        log_query(status_str="success", exec_ms=exec_ms, rows_cnt=row_cnt)
        return schemas.NLQueryResponse(
            query=payload.query,
            generated_sql=generated_sql,
            explanation=explanation,
            columns=exec_res.get("columns", []),
            rows=display_rows,
            row_count=row_cnt,
            execution_time_ms=exec_ms,
            status="success",
            error_detail=None
        )
    except Exception as exec_err:
        log_query(status_str="failed", err_msg=str(exec_err))
        return schemas.NLQueryResponse(
            query=payload.query,
            generated_sql=generated_sql,
            explanation=explanation,
            columns=[],
            rows=[],
            row_count=0,
            execution_time_ms=0.0,
            status="error",
            error_detail=str(exec_err)
        )
