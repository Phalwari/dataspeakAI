"""Embeddable BI SDK API (SI-6.1-A-T02, SI-6.1-A-T04).

Provides:
- Admin CRUD for ``ek_live_...`` EmbedAnalyticsKey records (/api/embed/keys)
- Server-to-server session exchange (POST /api/embed/sessions) returning a
  short-lived HMAC token with ``typ="embed_bi"`` bound to verified rls_context
- Runtime endpoints (POST /api/embed/kpis, POST /api/embed/ask) enforcing:
  * EMBED_ANALYTICS_SDK_ENABLED feature flag (503 when false)
  * Non-empty allowed_origins_json & strict origin validation (403)
  * Per-key sliding-window rate limit (429 + Retry-After)
  * Fail-closed RLS_CONTEXT_REQUIRED (403) & RLS_POLICY_REQUIRED (403)
  * Fixed least-privilege subject_role="Viewer" in apply_rls_and_cls_ast()
  * Read-only SQL enforcement + PII masking
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any, Deque, Dict, List, Optional, Tuple

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import assert_tenant_active, require_key_manager
from services import audit_service, pii_service
from services.widget_appearance_service import BRANDING_REMOVAL_ERROR, can_remove_branding
from services.rls_cls_service import (
    ClsPolicyViolation,
    RlsPolicyViolation,
    apply_rls_and_cls_ast,
    load_known_schema,
    load_policies_for_database,
)
from services.sql_engine import execute_safe_sql, validate_read_only_sql, wrap_sql_with_limit
from services.widget_session_service import (
    extract_request_origin,
    get_widget_hmac_secret,
    is_origin_allowed,
    normalize_origin,
)

logger = logging.getLogger("dataspeak.embed_analytics")

router = APIRouter(prefix="/api/embed", tags=["embed_analytics"])

EMBED_TOKEN_TYPE = "embed_bi"
EMBED_SESSION_TTL_SECONDS = 1800  # 30 minutes
EMBED_KEY_PREFIX = "ek_live_"
EMBED_SUBJECT_ROLE = "Viewer"

_rate_lock = threading.Lock()
_rate_buckets: Dict[int, Deque[float]] = {}


def _embed_sdk_enabled() -> bool:
    return os.getenv("EMBED_ANALYTICS_SDK_ENABLED", "true").strip().lower() not in (
        "false",
        "0",
        "no",
        "off",
    )


def _require_sdk_enabled() -> None:
    if not _embed_sdk_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Embed analytics SDK is disabled.",
        )


def _hash_embed_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.strip().encode("utf-8")).hexdigest()


def _check_rate_limit(key_id: int, limit_per_min: int) -> Tuple[bool, int]:
    now = time.monotonic()
    cutoff = now - 60.0
    cap = max(1, int(limit_per_min or 60))
    with _rate_lock:
        bucket = _rate_buckets.setdefault(key_id, deque())
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= cap:
            retry_after = max(1, int(60.0 - (now - bucket[0])) + 1)
            return False, retry_after
        bucket.append(now)
    return True, 0


def _enforce_rate_limit(key: models.EmbedAnalyticsKey) -> None:
    allowed, retry_after = _check_rate_limit(key.id, key.rate_limit_per_min)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded for embed key.",
            headers={"Retry-After": str(retry_after)},
        )


def _serialize_key(row: models.EmbedAnalyticsKey, plaintext_key: Optional[str] = None) -> schemas.EmbedKeyResponse:
    return schemas.EmbedKeyResponse(
        id=row.id,
        tenant_id=row.tenant_id,
        name=row.name,
        key_prefix=row.key_prefix,
        embed_key=plaintext_key,
        allowed_origins=list(row.allowed_origins_json or []),
        database_id=row.database_id,
        allowed_dashboard_ids=list(row.allowed_dashboard_ids_json) if row.allowed_dashboard_ids_json is not None else None,
        required_rls_claims=list(row.required_rls_claims_json or []),
        appearance=row.appearance_json,
        enabled=bool(row.enabled),
        rate_limit_per_min=int(row.rate_limit_per_min or 60),
        created_by_user_id=row.created_by_user_id,
        last_used_at=row.last_used_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _normalize_origins_list(origins: List[str]) -> List[str]:
    cleaned: List[str] = []
    for raw in origins:
        norm = normalize_origin(raw)
        if norm and norm != "*" and norm not in cleaned:
            cleaned.append(norm)
    return cleaned


def _validate_required_rls_context(required_claims: List[str], rls_context: Dict[str, Any]) -> None:
    if not required_claims:
        return
    if not isinstance(rls_context, dict):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="RLS_CONTEXT_REQUIRED: rls_context object is required.",
        )
    for claim in required_claims:
        if claim not in rls_context:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"RLS_CONTEXT_REQUIRED: Missing required RLS claim '{claim}'.",
            )
        val = rls_context[claim]
        if val is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"RLS_CONTEXT_REQUIRED: Required RLS claim '{claim}' cannot be null.",
            )
        if isinstance(val, str) and not val.strip():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"RLS_CONTEXT_REQUIRED: Required RLS claim '{claim}' cannot be empty.",
            )
        if isinstance(val, (list, tuple, set)) and len(val) == 0:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"RLS_CONTEXT_REQUIRED: Required RLS claim '{claim}' cannot be empty.",
            )


def _requested_show_branding(appearance_json: Any) -> Optional[bool]:
    """Read branding.show_branding (canonical WidgetAppearance) with flat show_branding fallback."""
    if not isinstance(appearance_json, dict):
        return None
    branding = appearance_json.get("branding")
    if isinstance(branding, dict) and isinstance(branding.get("show_branding"), bool):
        return branding["show_branding"]
    if isinstance(appearance_json.get("show_branding"), bool):
        return appearance_json["show_branding"]
    return None


def effective_show_branding(db: Session, tenant_id: int, appearance_json: Any) -> bool:
    """Return False only when the key requests hiding branding AND the tenant is on a paid plan."""
    if _requested_show_branding(appearance_json) is False and can_remove_branding(db, tenant_id):
        return False
    return True


def _assert_embed_branding_allowed(db: Session, tenant_id: int, appearance_json: Any) -> None:
    if _requested_show_branding(appearance_json) is False and not can_remove_branding(db, tenant_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=BRANDING_REMOVAL_ERROR,
        )


def _create_embed_session_token(
    *,
    key: models.EmbedAnalyticsKey,
    origin: str,
    rls_context: Dict[str, Any],
    show_branding: bool = True,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "typ": EMBED_TOKEN_TYPE,
        "key_id": key.id,
        "tenant_id": key.tenant_id,
        "database_id": key.database_id,
        "allowed_dashboard_ids": key.allowed_dashboard_ids_json,
        "required_rls_claims": list(key.required_rls_claims_json or []),
        "origin": origin,
        "rls_context": rls_context,
        "show_branding": bool(show_branding),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=EMBED_SESSION_TTL_SECONDS)).timestamp()),
    }
    return jwt.encode(payload, get_widget_hmac_secret(), algorithm="HS256")


def _verify_embed_bearer(request: Request, db: Session) -> Tuple[Dict[str, Any], models.EmbedAnalyticsKey]:
    _require_sdk_enabled()
    auth_header = request.headers.get("authorization") or ""
    if not auth_header.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing embed Bearer token.")
    token = auth_header[7:].strip()
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Empty embed Bearer token.")

    try:
        claims = jwt.decode(token, get_widget_hmac_secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired embed session token.")

    # Strict anti-cross-replay check: widget tokens lack typ="embed_bi"
    if not hmac.compare_digest(str(claims.get("typ") or ""), EMBED_TOKEN_TYPE):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid token type for embed endpoint.")

    key_id = claims.get("key_id")
    tenant_id = claims.get("tenant_id")
    key = (
        db.query(models.EmbedAnalyticsKey)
        .filter(
            models.EmbedAnalyticsKey.id == key_id,
            models.EmbedAnalyticsKey.tenant_id == tenant_id,
            models.EmbedAnalyticsKey.enabled.is_(True),
        )
        .first()
    )
    if not key:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Embed key is disabled or revoked.")

    req_origin = extract_request_origin(request)
    if not req_origin or not is_origin_allowed(req_origin, list(key.allowed_origins_json or [])):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Origin not permitted for this embed key.")
    token_origin = normalize_origin(claims.get("origin")) or ""
    if not hmac.compare_digest(normalize_origin(req_origin) or "", token_origin):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Origin mismatch for embed session token.")

    _enforce_rate_limit(key)
    assert_tenant_active(db, key.tenant_id)
    return claims, key


def _assert_rls_policies_present(
    db: Session,
    *,
    tenant_id: int,
    database_id: int,
    required_claims: List[str],
) -> Tuple[List[Any], List[Any]]:
    policies_rls, policies_cls = load_policies_for_database(
        db, tenant_id=tenant_id, database_id=database_id
    )
    if required_claims:
        active_attr_keys = {
            str(p.attribute_key or "").strip().lower()
            for p in policies_rls
            if bool(getattr(p, "enabled", True))
        }
        missing_policy_claims = [c for c in required_claims if c.strip().lower() not in active_attr_keys]
        if missing_policy_claims:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "RLS_POLICY_REQUIRED: No enabled RowAccessPolicy found for required claims: "
                    f"{', '.join(missing_policy_claims)}."
                ),
            )
    return policies_rls, policies_cls


def _execute_governed_embed_sql(
    *,
    db: Session,
    tenant_id: int,
    database_id: int,
    raw_sql: str,
    required_claims: List[str],
    rls_context: Dict[str, Any],
    row_limit: int = 50,
) -> Tuple[List[str], List[Dict[str, Any]], str]:
    db_conn = (
        db.query(models.DatabaseConnection)
        .filter(
            models.DatabaseConnection.id == database_id,
            models.DatabaseConnection.tenant_id == tenant_id,
        )
        .first()
    )
    if not db_conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Configured database connection not found.")

    is_safe, err_msg = validate_read_only_sql(raw_sql, dialect=db_conn.db_type)
    if not is_safe:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"WRITE_BLOCKED: {err_msg}")

    policies_rls, policies_cls = _assert_rls_policies_present(
        db, tenant_id=tenant_id, database_id=database_id, required_claims=required_claims
    )

    # Fail-closed: if key mandates RLS claims, every base table in the SQL AST must have an enabled RowAccessPolicy
    if required_claims:
        import sqlglot
        from sqlglot import exp as _exp

        try:
            parsed = sqlglot.parse_one(raw_sql)
            cte_names = {c.alias_or_name.lower() for c in parsed.find_all(_exp.CTE) if c.alias_or_name}
            base_tables = {
                t.name.lower()
                for t in parsed.find_all(_exp.Table)
                if t.name and t.name.lower() not in cte_names
            }
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid SQL: {exc}")
        required_lower = {c.strip().lower() for c in required_claims if c and c.strip()}
        for tbl in base_tables:
            tbl_attrs = {
                str(p.attribute_key or "").strip().lower()
                for p in policies_rls
                if bool(getattr(p, "enabled", True)) and str(p.table_name or "").strip().lower() == tbl
            }
            if not required_lower.issubset(tbl_attrs):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"RLS_POLICY_REQUIRED: Table '{tbl}' lacks enabled RowAccessPolicy covering all required claims.",
                )

    known_schema = load_known_schema(db, database_id)
    try:
        rewrite = apply_rls_and_cls_ast(
            raw_sql,
            policies_rls=policies_rls,
            policies_cls=policies_cls,
            subject_attributes=rls_context,
            subject_role=EMBED_SUBJECT_ROLE,
            dialect=db_conn.db_type,
            known_schema=known_schema,
        )
    except (RlsPolicyViolation, ClsPolicyViolation) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))

    limited_sql = wrap_sql_with_limit(rewrite.sql, fetch_limit=row_limit, dialect=db_conn.db_type)
    result = execute_safe_sql(
        db_conn,
        limited_sql,
        max_rows=row_limit,
        db_session=db,
        rls_context=rls_context,
        subject_role=EMBED_SUBJECT_ROLE,
        known_schema=known_schema,
    )
    if result.get("error"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(result.get("error")))

    columns = list(result.get("columns") or [])
    raw_rows = list(result.get("rows") or [])
    row_dicts: List[Dict[str, Any]] = [
        dict(row) if isinstance(row, dict) else {col: row[i] for i, col in enumerate(columns)}
        for row in raw_rows
    ]
    pii_cols = pii_service.get_pii_columns_for_database(db, database_id) if hasattr(pii_service, "get_pii_columns_for_database") else set()
    redaction_rules = pii_service.get_tenant_pii_redaction_rules(db, tenant_id) if hasattr(pii_service, "get_tenant_pii_redaction_rules") else None
    masked_rows = pii_service.mask_for_llm_egress(
        row_dicts,
        columns=columns,
        pii_columns=pii_cols,
        pii_redaction_rules=redaction_rules,
    )
    return columns, masked_rows, rewrite.sql


# ---------------------------------------------------------------------------
# Admin CRUD (/api/embed/keys)
# ---------------------------------------------------------------------------

@router.get("/keys", response_model=List[schemas.EmbedKeyResponse])
def list_embed_keys(
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(models.EmbedAnalyticsKey)
        .filter(models.EmbedAnalyticsKey.tenant_id == current_user.tenant_id)
        .order_by(models.EmbedAnalyticsKey.id.desc())
        .all()
    )
    return [_serialize_key(r) for r in rows]


@router.post("/keys", response_model=schemas.EmbedKeyResponse, status_code=status.HTTP_201_CREATED)
def create_embed_key(
    payload: schemas.EmbedKeyCreate,
    request: Request,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db),
):
    origins = _normalize_origins_list(payload.allowed_origins)
    if not origins:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one valid non-wildcard allowed_origins entry is required.",
        )

    if payload.database_id is not None:
        conn = (
            db.query(models.DatabaseConnection)
            .filter(
                models.DatabaseConnection.id == payload.database_id,
                models.DatabaseConnection.tenant_id == current_user.tenant_id,
            )
            .first()
        )
        if not conn:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database connection not found.")

    _assert_embed_branding_allowed(db, current_user.tenant_id, payload.appearance)

    raw_key = f"{EMBED_KEY_PREFIX}{secrets.token_hex(16)}"
    row = models.EmbedAnalyticsKey(
        tenant_id=current_user.tenant_id,
        name=payload.name.strip(),
        key_prefix=raw_key[:16],
        key_hash=_hash_embed_key(raw_key),
        allowed_origins_json=origins,
        database_id=payload.database_id,
        allowed_dashboard_ids_json=payload.allowed_dashboard_ids,
        required_rls_claims_json=[c.strip() for c in payload.required_rls_claims if c and c.strip()],
        appearance_json=payload.appearance,
        enabled=True,
        rate_limit_per_min=payload.rate_limit_per_min,
        created_by_user_id=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    audit_service.record_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="embed_key.created",
        target_type="embed_analytics_key",
        target_id=str(row.id),
        ip_address=request.client.host if request.client else None,
        details={"name": row.name, "key_prefix": row.key_prefix, "allowed_origins": origins},
    )
    return _serialize_key(row, plaintext_key=raw_key)


@router.patch("/keys/{key_id}", response_model=schemas.EmbedKeyResponse)
def update_embed_key(
    key_id: int,
    payload: schemas.EmbedKeyUpdate,
    request: Request,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db),
):
    row = (
        db.query(models.EmbedAnalyticsKey)
        .filter(
            models.EmbedAnalyticsKey.id == key_id,
            models.EmbedAnalyticsKey.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Embed key not found.")

    if payload.name is not None:
        row.name = payload.name.strip()
    if payload.allowed_origins is not None:
        origins = _normalize_origins_list(payload.allowed_origins)
        if not origins:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="allowed_origins must contain at least one valid non-wildcard origin.",
            )
        row.allowed_origins_json = origins
    if payload.database_id is not None:
        conn = (
            db.query(models.DatabaseConnection)
            .filter(
                models.DatabaseConnection.id == payload.database_id,
                models.DatabaseConnection.tenant_id == current_user.tenant_id,
            )
            .first()
        )
        if not conn:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database connection not found.")
        row.database_id = payload.database_id
    if payload.allowed_dashboard_ids is not None:
        row.allowed_dashboard_ids_json = payload.allowed_dashboard_ids
    if payload.required_rls_claims is not None:
        row.required_rls_claims_json = [c.strip() for c in payload.required_rls_claims if c and c.strip()]
    if payload.appearance is not None:
        _assert_embed_branding_allowed(db, current_user.tenant_id, payload.appearance)
        row.appearance_json = payload.appearance
    if payload.enabled is not None:
        row.enabled = payload.enabled
    if payload.rate_limit_per_min is not None:
        row.rate_limit_per_min = payload.rate_limit_per_min

    db.commit()
    db.refresh(row)
    audit_service.record_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="embed_key.updated",
        target_type="embed_analytics_key",
        target_id=str(row.id),
        ip_address=request.client.host if request.client else None,
        details={"enabled": bool(row.enabled), "rate_limit_per_min": row.rate_limit_per_min},
    )
    return _serialize_key(row)


@router.delete("/keys/{key_id}")
def delete_embed_key(
    key_id: int,
    request: Request,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db),
):
    row = (
        db.query(models.EmbedAnalyticsKey)
        .filter(
            models.EmbedAnalyticsKey.id == key_id,
            models.EmbedAnalyticsKey.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Embed key not found.")

    prefix = row.key_prefix
    db.delete(row)
    db.commit()
    audit_service.record_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="embed_key.revoked",
        target_type="embed_analytics_key",
        target_id=str(key_id),
        ip_address=request.client.host if request.client else None,
        details={"key_prefix": prefix},
    )
    return {"deleted": True, "id": key_id}


# ---------------------------------------------------------------------------
# Server-to-Server Session Exchange & Runtime Endpoints
# ---------------------------------------------------------------------------

@router.post("/sessions", response_model=schemas.EmbedSessionResponse)
def create_embed_session(
    payload: schemas.EmbedSessionCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    _require_sdk_enabled()
    raw_key = (request.headers.get("x-embed-key") or payload.embed_key or "").strip()
    if not raw_key or not raw_key.startswith(EMBED_KEY_PREFIX):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or missing embed key.")

    key_hash = _hash_embed_key(raw_key)
    key = (
        db.query(models.EmbedAnalyticsKey)
        .filter(
            models.EmbedAnalyticsKey.key_hash == key_hash,
            models.EmbedAnalyticsKey.enabled.is_(True),
        )
        .first()
    )
    if not key:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or revoked embed key.")

    assert_tenant_active(db, key.tenant_id)

    origin = normalize_origin(payload.origin) or extract_request_origin(request)
    if not is_origin_allowed(origin, list(key.allowed_origins_json or [])):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Origin not permitted for this embed key.")

    _enforce_rate_limit(key)
    _validate_required_rls_context(list(key.required_rls_claims_json or []), payload.rls_context)

    show_branding = effective_show_branding(db, key.tenant_id, key.appearance_json)
    token = _create_embed_session_token(
        key=key,
        origin=origin or "",
        rls_context=dict(payload.rls_context or {}),
        show_branding=show_branding,
    )
    key.last_used_at = datetime.now(timezone.utc)
    db.commit()

    return schemas.EmbedSessionResponse(
        session_token=token,
        expires_in=EMBED_SESSION_TTL_SECONDS,
        token_type="Bearer",
        key_id=key.id,
        database_id=key.database_id,
        appearance=key.appearance_json,
        show_branding=show_branding,
    )


@router.post("/kpis")
def query_embed_kpis(
    payload: schemas.EmbedKpiQueryRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    claims, key = _verify_embed_bearer(request, db)
    tenant_id = int(claims["tenant_id"])
    database_id = claims.get("database_id")
    rls_context = dict(claims.get("rls_context") or {})
    required_claims = list(claims.get("required_rls_claims") or [])
    allowed_ids = claims.get("allowed_dashboard_ids")

    if database_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Embed key has no configured database_id.")

    # Fail closed immediately if required RLS claims lack an enabled RowAccessPolicy on database_id
    _assert_rls_policies_present(
        db, tenant_id=tenant_id, database_id=int(database_id), required_claims=required_claims
    )

    if payload.dashboard_id is not None and allowed_ids is not None:
        if int(payload.dashboard_id) not in {int(x) for x in allowed_ids}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Requested dashboard_id is not permitted for this embed key.")

    q = db.query(models.SavedAnalysis).filter(
        models.SavedAnalysis.tenant_id == tenant_id,
        models.SavedAnalysis.is_archived.is_(False),
    )
    if payload.dashboard_id is not None:
        q = q.filter(models.SavedAnalysis.id == payload.dashboard_id)
    elif allowed_ids is not None and len(allowed_ids) > 0:
        q = q.filter(models.SavedAnalysis.id.in_([int(x) for x in allowed_ids]))
    q = q.filter(models.SavedAnalysis.source_id == int(database_id))
    analyses = q.order_by(models.SavedAnalysis.id.asc()).limit(payload.limit).all()

    kpis: List[Dict[str, Any]] = []
    for item in analyses:
        params = item.parameters_json if isinstance(item.parameters_json, dict) else {}
        sql_text = (params.get("sql") or "").strip()
        if not sql_text:
            continue
        columns, rows, executed_sql = _execute_governed_embed_sql(
            db=db,
            tenant_id=tenant_id,
            database_id=int(database_id),
            raw_sql=sql_text,
            required_claims=required_claims,
            rls_context=rls_context,
            row_limit=1,
        )
        value = None
        if rows and columns:
            first_row = rows[0]
            value = first_row.get("value", first_row.get(columns[0]))
        kpis.append(
            {
                "id": item.id,
                "label": item.title,
                "value": value,
                "unit": params.get("unit"),
                "sql_preview": executed_sql,
            }
        )

    # Fallback to approved GlossaryTerm sql_expression entries when no SavedAnalysis matched
    if not kpis:
        terms = (
            db.query(models.GlossaryTerm)
            .filter(
                models.GlossaryTerm.tenant_id == tenant_id,
                models.GlossaryTerm.status == "approved",
                models.GlossaryTerm.sql_expression.isnot(None),
                or_(
                    models.GlossaryTerm.connection_id == int(database_id),
                    models.GlossaryTerm.connection_id.is_(None),
                ),
            )
            .order_by(models.GlossaryTerm.id.asc())
            .limit(payload.limit)
            .all()
        )
        for term in terms:
            expr = (term.sql_expression or "").strip()
            if not expr:
                continue
            sql_text = expr if expr.upper().startswith("SELECT") else f"SELECT {expr} AS value"
            columns, rows, executed_sql = _execute_governed_embed_sql(
                db=db,
                tenant_id=tenant_id,
                database_id=int(database_id),
                raw_sql=sql_text,
                required_claims=required_claims,
                rls_context=rls_context,
                row_limit=1,
            )
            value = None
            if rows and columns:
                value = rows[0].get("value", rows[0].get(columns[0]))
            kpis.append(
                {
                    "id": term.id,
                    "label": term.term,
                    "value": value,
                    "unit": None,
                    "sql_preview": executed_sql,
                }
            )

    return {
        "kpis": kpis,
        "count": len(kpis),
        "appearance": key.appearance_json,
        "show_branding": effective_show_branding(db, tenant_id, key.appearance_json),
    }


@router.post("/ask")
def ask_embed_question(
    payload: schemas.EmbedAskRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    claims, key = _verify_embed_bearer(request, db)
    tenant_id = int(claims["tenant_id"])
    database_id = claims.get("database_id")
    rls_context = dict(claims.get("rls_context") or {})
    required_claims = list(claims.get("required_rls_claims") or [])

    if database_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Embed key has no configured database_id.")

    # Fail closed immediately if required RLS claims lack an enabled RowAccessPolicy on database_id
    _assert_rls_policies_present(
        db, tenant_id=tenant_id, database_id=int(database_id), required_claims=required_claims
    )

    # Match approved glossary metric scoped to this database_id (never accept raw SQL from browser callers)
    term = (
        db.query(models.GlossaryTerm)
        .filter(
            models.GlossaryTerm.tenant_id == tenant_id,
            models.GlossaryTerm.status == "approved",
            models.GlossaryTerm.term.ilike(f"%{payload.question.strip()}%"),
            or_(
                models.GlossaryTerm.connection_id == int(database_id),
                models.GlossaryTerm.connection_id.is_(None),
            ),
        )
        .first()
    )
    if term and term.sql_expression:
        expr = term.sql_expression.strip()
        sql_text = expr if expr.upper().startswith("SELECT") else f"SELECT {expr} AS value"
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No governed SQL or approved glossary metric matched this question.",
        )

    columns, rows, executed_sql = _execute_governed_embed_sql(
        db=db,
        tenant_id=tenant_id,
        database_id=int(database_id),
        raw_sql=sql_text,
        required_claims=required_claims,
        rls_context=rls_context,
        row_limit=50,
    )
    summary = (
        f"Returned {len(rows)} row(s) scoped to verified RLS context."
        if rows
        else "No matching rows found for your current scope."
    )
    return {
        "question": payload.question,
        "answer": summary,
        "columns": columns,
        "rows": rows,
        "sql_preview": executed_sql,
        "show_branding": effective_show_branding(db, tenant_id, key.appearance_json),
    }
