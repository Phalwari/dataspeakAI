"""
File Insights Router for CSV & Excel Dataset ML Analysis.
Provides AutoML pipeline execution, quick statistics, SSE streaming, and dataset chat.
Strictly enforces tenant isolation.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
import asyncio
import json
import math
import os
import jwt
from typing import List, Dict, Any, Optional
from pydantic import BaseModel

import models
import auth
from database import get_db
from dependencies import get_current_user
from services.redis_service import cache_get, cache_set, make_cache_key
from services.storage import storage_service
from services.tabular_reader import TabularReadError, read_tabular_file


def run_full_pipeline(*args, **kwargs):
    """Lazy wrapper keeping scikit-learn out of steady-state API imports."""
    from services.automl_service import run_full_pipeline as _run_full_pipeline

    return _run_full_pipeline(*args, **kwargs)

router = APIRouter(prefix="/api/file-insights", tags=["File Insights"])


def _materialize_dataset_or_404(dataset: models.Dataset, detail: str = "Dataset file not found on disk.") -> str:
    local_path = storage_service.materialize_dataset_file(dataset.file_path)
    if not local_path or not os.path.exists(local_path):
        raise HTTPException(status_code=404, detail=detail)
    return local_path


def _parse_dataset_id(file_id: str) -> int:
    try:
        return int(file_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid dataset ID format; expected integer ID.")


def _get_dataset_with_tenant(db: Session, file_id: str, tenant_id: int) -> models.Dataset:
    dataset_id = _parse_dataset_id(file_id)
    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id,
        models.Dataset.tenant_id == tenant_id
    ).first()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    return dataset


def _sanitize_json_payload(obj: Any) -> Any:
    """Recursively convert NaN/Inf floats to None and normalize non-JSON objects."""
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else obj
    if isinstance(obj, dict):
        return {str(k): _sanitize_json_payload(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_json_payload(v) for v in obj]
    return obj


def _ml_cache_key(
    tenant_id: int,
    dataset_id: int,
    target_column: Optional[str] = None,
    problem_type: Optional[str] = None,
) -> tuple[str, bool]:
    is_default = not (target_column and target_column.strip()) and (
        not problem_type or problem_type.strip().lower() == "auto"
    )
    if is_default:
        return make_cache_key("ml", str(tenant_id), str(dataset_id)), True
    return (
        make_cache_key(
            "ml",
            str(tenant_id),
            str(dataset_id),
            (target_column or "auto").strip(),
            (problem_type or "auto").strip().lower(),
        ),
        False,
    )


@router.get("/ml-analysis/{file_id}")
async def get_ml_analysis(
    file_id: str,
    template_type: Optional[str] = None,
    refresh: bool = False,
    target_column: Optional[str] = Query(None),
    problem_type: Optional[str] = Query(None),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Run or fetch cached AutoML pipeline results for a dataset."""
    dataset = _get_dataset_with_tenant(db, file_id, current_user.tenant_id)

    # Check L1 Cache
    redis_key, is_default_target = _ml_cache_key(
        current_user.tenant_id, dataset.id, target_column, problem_type
    )
    if not refresh:
        redis_cached = cache_get(redis_key)
        if redis_cached:
            if not template_type or redis_cached.get("template_type") == template_type:
                return {**redis_cached, "cached": True, "cache_source": "redis"}

    # Check L2 Cache (DB) - 24 hours expiry (only for default target/problem_type)
    use_cache = False
    if is_default_target and not refresh and dataset.ml_insights_cache and dataset.ml_insights_cached_at:
        age = datetime.utcnow() - dataset.ml_insights_cached_at
        if age < timedelta(hours=24):
            use_cache = True
            if template_type and dataset.ml_insights_cache.get("template_type") != template_type:
                use_cache = False

    if use_cache:
        cache_set(redis_key, dataset.ml_insights_cache, ttl_seconds=86400)
        return dataset.ml_insights_cache

    local_path = _materialize_dataset_or_404(dataset, "Underlying dataset file not found on disk.")

    pipeline_results = await asyncio.to_thread(
        run_full_pipeline,
        local_path,
        dataset.file_type,
        template_type,
        target_column,
        problem_type,
    )

    if not pipeline_results.get("success"):
        raise HTTPException(
            status_code=500,
            detail=f"AutoML pipeline failed: {pipeline_results.get('error', 'Unknown error')}"
        )

    try:
        pipeline_results["template_type"] = template_type
        clean_json_str = json.dumps(pipeline_results, default=str)
        clean_json_obj = json.loads(clean_json_str)

        cache_set(redis_key, clean_json_obj, ttl_seconds=86400)
        if is_default_target:
            dataset.ml_insights_cache = clean_json_obj
            dataset.ml_insights_cached_at = datetime.utcnow()
            db.commit()
        return clean_json_obj
    except Exception as e:
        db.rollback()
        print(f"Failed to cache AutoML results: {e}")

    return pipeline_results


def _detect_domain(df, problem_info, template_type=None, chart_df=None):
    try:
        from services.automl_service import (
            deep_profile, ai_domain_strategy, ai_chart_planner,
            compute_chart_data, compute_kpis
        )
        profile = deep_profile(df)
        strategy = ai_domain_strategy(profile)
        chart_specs = ai_chart_planner(profile, strategy)
        data_for_charts = chart_df if chart_df is not None else df
        charts = compute_chart_data(data_for_charts, chart_specs, profile)
        kpis = compute_kpis(df, strategy, profile)
        return {
            "charts": charts,
            "key_metrics": kpis,
            "detected_domain": strategy.get("domain", "general")
        }
    except Exception as e:
        print(f"[_detect_domain] Fallback: {e}")
        return {"charts": [], "key_metrics": [], "detected_domain": "general"}


@router.get("/quick-stats/{file_id}")
async def get_quick_stats(
    file_id: str,
    template_type: Optional[str] = None,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Compute and return pure-pandas quick statistical profile, key KPIs, charts, and recommendations (< 2s)."""
    dataset = _get_dataset_with_tenant(db, file_id, current_user.tenant_id)

    redis_key = f"quick:v2:{current_user.tenant_id}:{dataset.id}:{template_type}"
    redis_cached = cache_get(redis_key)
    if redis_cached:
        return {**redis_cached, "cached": True, "cache_source": "redis"}

    local_path = _materialize_dataset_or_404(dataset, "Dataset file not found on disk.")

    try:
        try:
            df = read_tabular_file(local_path, dataset.file_type)
        except TabularReadError as parse_err:
            raise HTTPException(status_code=400, detail=str(parse_err))

        total_rows_full = int(len(df))
        is_sampled = False
        sample_size = total_rows_full
        chart_df = df
        if len(df) > 10000:
            chart_df = df.sample(10000, random_state=42)
            is_sampled = True
            sample_size = 10000

        from services.automl_service import (
            _deterministic_chart_plan,
            _deterministic_domain_strategy,
            _list_available_targets,
            compute_chart_data,
            compute_kpis,
            deep_profile,
        )

        profile = await asyncio.to_thread(deep_profile, df)
        strategy = _deterministic_domain_strategy(profile)
        chart_specs = _deterministic_chart_plan(profile, strategy)
        charts = await asyncio.to_thread(compute_chart_data, chart_df, chart_specs, profile)
        for c in charts:
            if isinstance(c, dict):
                c["is_sampled"] = is_sampled
                c["sample_size"] = sample_size
                c["total_rows"] = total_rows_full

        key_metrics = await asyncio.to_thread(compute_kpis, df, strategy, profile)
        for k in key_metrics:
            if isinstance(k, dict):
                k["is_sampled"] = False

        available_targets = _list_available_targets(df)
        default_target = available_targets[0] if available_targets else None
        problem_info = {
            "problem_type": default_target["problem_type"] if default_target else "clustering",
            "target_column": default_target["column"] if default_target else None,
            "feature_columns": [c for c in df.columns if not default_target or c != default_target["column"]][:15],
            "business_question": strategy.get("primary_question", "General exploration of data"),
        }

        df_stats = {
            "total_rows": total_rows_full,
            "total_columns": int(len(df.columns)),
            "columns": list(df.columns),
            "column_stats": profile.get("columns", {}),
            "correlations": profile.get("correlations", []),
            "sample_rows": profile.get("sample_rows", []),
            "memory_mb": round(float(df.memory_usage().sum()) / 1e6, 2),
            "is_sampled": False,
        }

        def build_recommendations(df_cols):
            cols_lower = [str(c).lower() for c in df_cols]
            templates_kw = {
                "ecommerce":     ["revenue", "sales", "order", "product", "city", "customer", "payment", "price"],
                "manufacturing": ["defect", "machine", "shift", "efficiency", "downtime", "production"],
                "hr":            ["employee", "salary", "department", "attrition", "performance", "hire"],
                "financial":     ["revenue", "profit", "expense", "budget", "cost", "margin"],
                "marketing":     ["campaign", "impression", "click", "ctr", "conversion", "channel"],
                "supply_chain":  ["supplier", "inventory", "lead_time", "quantity", "shipment", "sku"]
            }
            recs = []
            for tmpl, kws in templates_kw.items():
                score = sum(1 for kw in kws if any(kw in c for c in cols_lower))
                pct = round((score / max(1, len(kws))) * 100)
                recs.append({"template": tmpl, "match_score": pct})
            recs.sort(key=lambda x: x["match_score"], reverse=True)
            return recs[:3]

        recs = build_recommendations(list(df.columns))
        detected_domain = template_type or (recs[0]["template"] if recs and recs[0]["match_score"] > 0 else "general")

        numeric_count = sum(1 for c in profile.get("columns", {}).values() if c.get("type") == "numeric")
        cat_count = sum(1 for c in profile.get("columns", {}).values() if c.get("type") == "categorical")
        ml_insights = {
            "executive_summary": (
                f"Loaded {total_rows_full:,} records across {len(df.columns)} columns "
                f"({numeric_count} numeric, {cat_count} categorical). AutoML and AI insights are streaming now."
            ),
            "key_findings": [
                f"Dataset contains {total_rows_full:,} rows and {len(df.columns)} columns.",
                f"Detected {numeric_count} numeric metrics and {cat_count} categorical dimensions.",
            ],
            "insights_full": [
                {
                    "text": f"Instant statistical profile ready across {total_rows_full:,} rows; AutoML training is running in the background.",
                    "severity": "low",
                    "icon_type": "info",
                }
            ],
            "business_recommendations": [],
        }

        result = {
            "success": True,
            "quick_stats": True,
            "df_stats": df_stats,
            "profile": profile,
            "strategy": {**strategy, "domain": detected_domain},
            "problem_info": problem_info,
            "available_targets": available_targets,
            "detected_domain": detected_domain,
            "requested_template": template_type,
            "preprocessing_report": {
                "steps": ["Loaded dataset", "Computed exact KPIs & column profile", "Built deterministic charts"],
                "report": {}
            },
            "automl_results": None,
            "ml_insights": ml_insights,
            "charts": charts,
            "key_metrics": key_metrics,
            "predictions_sample": {
                "predicted": [],
                "actual": []
            },
            "recommended_templates": recs
        }

        clean_result = _sanitize_json_payload(json.loads(json.dumps(result, default=str, allow_nan=True)))
        cache_set(redis_key, clean_result, ttl_seconds=86400)
        return clean_result

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate quick stats: {str(e)}")


@router.get("/stream-ml/{file_id}")
@router.get("/ml-analysis/{file_id}/stream")
async def stream_ml_analysis(
    file_id: str,
    request: Request,
    token: Optional[str] = Query(None),
    refresh: bool = False,
    target_column: Optional[str] = Query(None),
    problem_type: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    """Stream ML analysis progress via Server-Sent Events."""
    user = None
    auth_header = request.headers.get("Authorization")
    raw_token = token
    if not raw_token and auth_header and auth_header.startswith("Bearer "):
        raw_token = auth_header.split(" ")[1]

    payload = None
    if raw_token:
        try:
            payload = jwt.decode(raw_token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
            email = payload.get("sub")
            if email:
                user = db.query(models.User).filter(models.User.email == email).first()
        except Exception:
            user = None

    if not user or payload is None:
        raise HTTPException(status_code=401, detail="Authentication required for SSE stream")

    if not getattr(user, "is_active", True):
        raise HTTPException(status_code=403, detail="User account is inactive or disabled")

    token_version = payload.get("tv")
    user_token_version = getattr(user, "token_version", 1)
    if token_version is not None and token_version != user_token_version:
        raise HTTPException(status_code=401, detail="Session has been revoked. Please log in again.")

    from dependencies import PLATFORM_STAFF_NO_WORKSPACE_DETAIL, assert_tenant_active
    if auth.is_platform_staff(user) and getattr(user, "tenant_id", None) is None:
        raise HTTPException(status_code=403, detail=dict(PLATFORM_STAFF_NO_WORKSPACE_DETAIL))

    # FE-0.1-A-T02: this SSE route decodes its own token, so enforce the kill-switch here too.
    if not auth.is_platform_staff(user):
        assert_tenant_active(db, user.tenant_id)

    dataset = _get_dataset_with_tenant(db, file_id, user.tenant_id)

    async def event_generator():
        try:
            redis_key, is_default_target = _ml_cache_key(
                user.tenant_id, dataset.id, target_column, problem_type
            )
            if not refresh:
                redis_cached = cache_get(redis_key)
                if redis_cached:
                    yield f"data: {json.dumps({'type': 'result', 'data': redis_cached, 'cached': True})}\n\n"
                    return

            if is_default_target and not refresh and dataset.ml_insights_cache and dataset.ml_insights_cached_at:
                age = datetime.utcnow() - dataset.ml_insights_cached_at
                if age < timedelta(hours=24):
                    cache_set(redis_key, dataset.ml_insights_cache, ttl_seconds=86400)
                    yield f"data: {json.dumps({'type': 'result', 'data': dataset.ml_insights_cache, 'cached': True})}\n\n"
                    return

            local_path = storage_service.materialize_dataset_file(dataset.file_path)
            if not local_path or not os.path.exists(local_path):
                yield f"data: {json.dumps({'type': 'error', 'message': 'Underlying dataset file not found on disk.'})}\n\n"
                return

            queue: asyncio.Queue = asyncio.Queue()
            loop = asyncio.get_running_loop()

            def _progress_cb(stage: str, step: int, total: int, message: str) -> None:
                loop.call_soon_threadsafe(
                    queue.put_nowait,
                    {
                        "type": "progress",
                        "stage": stage,
                        "step": step,
                        "total": total,
                        "message": message,
                    },
                )

            pipeline_task = asyncio.create_task(
                asyncio.to_thread(
                    run_full_pipeline,
                    local_path,
                    dataset.file_type,
                    None,
                    target_column,
                    problem_type,
                    _progress_cb,
                )
            )

            while not pipeline_task.done() or not queue.empty():
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=1.0)
                    yield f"data: {json.dumps(event)}\n\n"
                except asyncio.TimeoutError:
                    if not pipeline_task.done():
                        yield ": keepalive\n\n"

            result = await pipeline_task

            if result.get("success"):
                clean_json_obj = _sanitize_json_payload(json.loads(json.dumps(result, default=str, allow_nan=True)))
                cache_set(redis_key, clean_json_obj, ttl_seconds=86400)
                if is_default_target:
                    dataset.ml_insights_cache = clean_json_obj
                    dataset.ml_insights_cached_at = datetime.utcnow()
                    db.commit()
                yield f"data: {json.dumps({'type': 'result', 'data': clean_json_obj, 'cached': False})}\n\n"
            else:
                yield f"data: {json.dumps({'type': 'error', 'message': result.get('error', 'ML Ingestion pipeline failed.')})}\n\n"
        except Exception as e:
            print(f"[ML Stream Error] {e}")
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class DatasetChatRequest(BaseModel):
    message: str
    chat_history: List[Dict[str, str]] = []


@router.post("/chat/{file_id}")
async def chat_with_dataset(
    file_id: str,
    payload: DatasetChatRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Chat with conversational AI about a specific dataset."""
    dataset = _get_dataset_with_tenant(db, file_id, current_user.tenant_id)

    try:
        local_path = _materialize_dataset_or_404(dataset, "Dataset file not found on disk.")
        df = read_tabular_file(local_path, dataset.file_type)

        df_subset = df.head(100) if len(df) > 100 else df
        df_stats_str = (
            f"Columns: {list(df.columns)}\n"
            f"Shape: {df.shape}\n"
            f"Sample Rows:\n{json.dumps(df_subset.head(5).to_dict(orient='records'), indent=2, default=str)}"
        )
    except Exception as e:
        df_stats_str = f"Could not read dataset file content: {str(e)}"

    prompt = f"""You are DataSpeakAI Analyst, an executive AI assistant specialized in analyzing business datasets.
A user is chatting with you about their dataset '{dataset.name}'.

Dataset Summary:
{df_stats_str}

Chat History:
{json.dumps(payload.chat_history, indent=2)}

User Question: {payload.message}

Please analyze the user's question, inspect the dataset details, and provide a clear, concise, and professional answer:
- Answer in simple, direct language.
- Highlight specific insights, percentages, or numbers based on the columns/values.
- Recommend suitable charts if relevant.
- Do not make up facts; if you cannot answer from the dataset details, explain why.

Answer:"""

    try:
        from services.multi_llm import get_intent_llm
        llm = get_intent_llm()
        res = llm.invoke(prompt)
        return {"response": res.content.strip()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI Chat failed: {str(e)}")
