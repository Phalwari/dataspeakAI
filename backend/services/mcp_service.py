"""SI-1.1-A: OAuth 2.1 PKCE, scoped mcp_live_... token lifecycle, and governed MCP tools."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

import models

MCP_SCOPES: Tuple[str, ...] = (
    "mcp:sql:read",
    "mcp:rag:read",
    "mcp:glossary:read",
    "mcp:insights:read",
)
_MCP_SCOPE_SET = set(MCP_SCOPES)


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def hash_mcp_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _validate_scopes(scopes: List[str]) -> List[str]:
    if not scopes:
        raise ValueError("At least one MCP scope is required.")
    deduped: List[str] = []
    for scope in scopes:
        clean = (scope or "").strip()
        if clean not in _MCP_SCOPE_SET:
            raise ValueError(f"Unsupported MCP scope: {clean!r}")
        if clean not in deduped:
            deduped.append(clean)
    return deduped


def _generate_raw_token() -> Tuple[str, str, str]:
    raw = f"mcp_live_{secrets.token_urlsafe(32)}"
    prefix = raw[:16]
    digest = hash_mcp_token(raw)
    return raw, prefix, digest


def issue_mcp_token(
    db: Session,
    *,
    tenant_id: int,
    user_id: int,
    name: str,
    scopes: List[str],
    expires_in_days: int = 30,
    code_challenge: Optional[str] = None,
    code_challenge_method: Optional[str] = None,
) -> Tuple[models.McpAccessToken, str]:
    """Create a scoped mcp_live_... access token storing only its SHA-256 hash."""
    clean_scopes = _validate_scopes(scopes)
    if code_challenge is not None:
        method = (code_challenge_method or "S256").upper()
        if method != "S256":
            raise ValueError("Only PKCE code_challenge_method='S256' is supported.")
        code_challenge_method = method

    raw, prefix, digest = _generate_raw_token()
    now = _utc_now_naive()
    expires_at = now + timedelta(days=max(1, int(expires_in_days)))

    row = models.McpAccessToken(
        tenant_id=tenant_id,
        user_id=user_id,
        name=(name or "").strip()[:120] or "MCP Token",
        token_prefix=prefix,
        token_hash=digest,
        scopes_json=clean_scopes,
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method,
        expires_at=expires_at,
        created_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, raw


def _pkce_s256_digest(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def exchange_pkce_code(
    db: Session,
    *,
    token_id: int,
    code_verifier: str,
) -> Tuple[models.McpAccessToken, str]:
    """Exchange a single-use PKCE S256 authorization record for a fresh mcp_live_... token."""
    auth_row = (
        db.query(models.McpAccessToken)
        .filter(models.McpAccessToken.id == token_id)
        .first()
    )
    if auth_row is None or auth_row.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Invalid or revoked authorization code.")
    if not auth_row.code_challenge or (auth_row.code_challenge_method or "").upper() != "S256":
        raise HTTPException(status_code=401, detail="Authorization record does not support PKCE S256.")
    if auth_row.code_used_at is not None:
        raise HTTPException(status_code=401, detail="Authorization code has already been exchanged.")

    now = _utc_now_naive()
    if auth_row.expires_at is not None and auth_row.expires_at <= now:
        raise HTTPException(status_code=401, detail="Authorization code has expired.")

    if not code_verifier:
        raise HTTPException(status_code=401, detail="Missing PKCE code_verifier.")
    try:
        computed = _pkce_s256_digest(code_verifier)
    except UnicodeEncodeError as exc:
        raise HTTPException(status_code=401, detail="Invalid PKCE code_verifier encoding.") from exc
    if not hmac.compare_digest(computed, auth_row.code_challenge):
        raise HTTPException(status_code=401, detail="PKCE code_verifier mismatch.")

    # Atomic single-use CAS update prevents concurrent PKCE code replay races
    updated = (
        db.query(models.McpAccessToken)
        .filter(
            models.McpAccessToken.id == auth_row.id,
            models.McpAccessToken.code_used_at.is_(None),
            models.McpAccessToken.revoked_at.is_(None),
        )
        .update({"code_used_at": now}, synchronize_session=False)
    )
    if updated != 1:
        db.rollback()
        raise HTTPException(status_code=401, detail="Authorization code has already been exchanged.")
    raw, prefix, digest = _generate_raw_token()
    access_row = models.McpAccessToken(
        tenant_id=auth_row.tenant_id,
        user_id=auth_row.user_id,
        name=auth_row.name,
        token_prefix=prefix,
        token_hash=digest,
        scopes_json=list(auth_row.scopes_json or []),
        expires_at=now + timedelta(days=30),
        created_at=now,
    )
    db.add(access_row)
    db.commit()
    db.refresh(access_row)
    return access_row, raw


def authenticate_mcp_token(
    db: Session,
    raw_token: str,
    required_scope: Optional[str] = None,
) -> models.McpAccessToken:
    """Validate an incoming mcp_live_... token and optional required RBAC scope."""
    clean = (raw_token or "").strip()
    if not clean.startswith("mcp_live_"):
        raise HTTPException(status_code=401, detail="Invalid MCP token format.")

    digest = hash_mcp_token(clean)
    row = (
        db.query(models.McpAccessToken)
        .filter(models.McpAccessToken.token_hash == digest)
        .first()
    )
    if row is None or not hmac.compare_digest(row.token_hash, digest):
        raise HTTPException(status_code=401, detail="Invalid MCP access token.")
    if row.revoked_at is not None:
        raise HTTPException(status_code=401, detail="MCP access token has been revoked.")

    now = _utc_now_naive()
    expires_at = row.expires_at
    if expires_at is not None:
        if expires_at.tzinfo is not None:
            expires_cmp = expires_at.astimezone(timezone.utc).replace(tzinfo=None)
        else:
            expires_cmp = expires_at
        if expires_cmp <= now:
            raise HTTPException(status_code=401, detail="MCP access token has expired.")

    if required_scope is not None:
        granted = set(row.scopes_json or [])
        if required_scope not in granted:
            raise HTTPException(
                status_code=403,
                detail=f"Missing required MCP scope: {required_scope}",
            )

    row.last_used_at = now
    db.commit()
    return row


def rotate_mcp_token(
    db: Session,
    *,
    tenant_id: int,
    token_id: int,
) -> Tuple[models.McpAccessToken, str]:
    """Revoke the existing token atomically and issue a replacement with identical scopes."""
    existing = (
        db.query(models.McpAccessToken)
        .filter(
            models.McpAccessToken.id == token_id,
            models.McpAccessToken.tenant_id == tenant_id,
        )
        .first()
    )
    if existing is None:
        raise HTTPException(status_code=404, detail="MCP token not found.")

    now = _utc_now_naive()
    existing.revoked_at = now
    raw, prefix, digest = _generate_raw_token()
    replacement = models.McpAccessToken(
        tenant_id=existing.tenant_id,
        user_id=existing.user_id,
        name=existing.name,
        token_prefix=prefix,
        token_hash=digest,
        scopes_json=list(existing.scopes_json or []),
        expires_at=now + timedelta(days=30),
        created_at=now,
    )
    db.add(replacement)
    db.commit()
    db.refresh(replacement)
    return replacement, raw


def revoke_mcp_token(
    db: Session,
    *,
    tenant_id: int,
    token_id: int,
) -> models.McpAccessToken:
    """Revoke an existing MCP access token owned by tenant_id."""
    existing = (
        db.query(models.McpAccessToken)
        .filter(
            models.McpAccessToken.id == token_id,
            models.McpAccessToken.tenant_id == tenant_id,
        )
        .first()
    )
    if existing is None:
        raise HTTPException(status_code=404, detail="MCP token not found.")

    if existing.revoked_at is None:
        existing.revoked_at = _utc_now_naive()
        db.commit()
        db.refresh(existing)
    return existing


MCP_TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "query_governed_sql",
        "required_scope": "mcp:sql:read",
        "description": "Execute a read-only governed SQL query against an authorized database connection.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "database_id": {"type": "integer"},
                "sql": {"type": "string"},
            },
            "required": ["database_id", "sql"],
        },
    },
    {
        "name": "search_hybrid_rag",
        "required_scope": "mcp:rag:read",
        "description": "Search tenant knowledge base documents via Hybrid RAG with PII masking.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "top_k": {"type": "integer", "default": 5},
            },
            "required": ["query"],
        },
    },
    {
        "name": "list_business_glossary",
        "required_scope": "mcp:glossary:read",
        "description": "List approved business glossary terms and metric definitions.",
        "inputSchema": {
            "type": "object",
            "properties": {"status": {"type": "string"}},
        },
    },
    {
        "name": "get_kpi_insights",
        "required_scope": "mcp:insights:read",
        "description": "Retrieve KPI definitions and summary metadata for authorized databases.",
        "inputSchema": {
            "type": "object",
            "properties": {"database_id": {"type": "integer"}},
        },
    },
]

_TOOL_BY_NAME: Dict[str, Dict[str, Any]] = {t["name"]: t for t in MCP_TOOL_DEFINITIONS}


def list_mcp_tools(scopes: List[str]) -> List[Dict[str, Any]]:
    granted = set(scopes or [])
    return [
        {
            "name": tool["name"],
            "description": tool["description"],
            "inputSchema": tool["inputSchema"],
        }
        for tool in MCP_TOOL_DEFINITIONS
        if tool["required_scope"] in granted
    ]


def record_mcp_audit(
    db: Session,
    *,
    tenant_id: int,
    user_id: Optional[int],
    action: str,
    target_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    try:
        db.add(
            models.AuditLog(
                tenant_id=tenant_id,
                user_id=user_id,
                action=action,
                target_type="mcp_tool",
                target_id=target_id,
                details=details or {},
            )
        )
        db.commit()
    except Exception:
        db.rollback()


def _mask_nested(obj: Any, pii_redaction_rules: Optional[Dict[str, Any]] = None) -> Any:
    """Recursively mask PII strings inside tool output payloads before MCP egress."""
    from services import pii_service

    if isinstance(obj, dict):
        return pii_service.mask_for_llm_egress(
            [obj], columns=list(obj.keys()), pii_redaction_rules=pii_redaction_rules
        )[0]
    if isinstance(obj, list):
        return [_mask_nested(item, pii_redaction_rules=pii_redaction_rules) for item in obj]
    if isinstance(obj, str):
        masked = pii_service.mask_for_llm_egress(
            [{"text": obj}], columns=["text"], pii_redaction_rules=pii_redaction_rules
        )
        return masked[0]["text"] if masked else obj
    return obj


def _check_database_access(db: Session, user: models.User, tenant_id: int, database_id: int) -> models.DatabaseConnection:
    import auth

    conn = (
        db.query(models.DatabaseConnection)
        .filter(
            models.DatabaseConnection.id == database_id,
            models.DatabaseConnection.tenant_id == tenant_id,
        )
        .first()
    )
    if conn is None:
        raise HTTPException(status_code=403, detail="Database connection not found or unauthorized.")

    if not auth._is_db_admin_user(user):
        has_access = (
            db.query(models.UserDatabaseAccess)
            .filter(
                models.UserDatabaseAccess.user_id == user.id,
                models.UserDatabaseAccess.database_id == database_id,
            )
            .first()
        )
        if has_access is None:
            raise HTTPException(status_code=403, detail="User lacks access to the requested database.")
    return conn


def execute_mcp_tool(
    db: Session,
    *,
    token: models.McpAccessToken,
    tool_name: str,
    arguments: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Execute one governed read-only MCP tool with RBAC, quota, PII masking, and AuditLog."""
    args = arguments or {}
    tool_def = _TOOL_BY_NAME.get(tool_name)
    if tool_def is None:
        record_mcp_audit(
            db,
            tenant_id=token.tenant_id,
            user_id=token.user_id,
            action="mcp.tool.denied",
            target_id=tool_name,
            details={"reason": "unknown_tool"},
        )
        raise HTTPException(status_code=404, detail=f"Unknown MCP tool: {tool_name}")

    tenant = db.query(models.Tenant).filter(models.Tenant.id == token.tenant_id).first()
    if tenant is None or (tenant.status or "").lower() == "suspended":
        record_mcp_audit(
            db,
            tenant_id=token.tenant_id,
            user_id=token.user_id,
            action="mcp.tool.denied",
            target_id=tool_name,
            details={"reason": "tenant_suspended"},
        )
        raise HTTPException(status_code=403, detail="Tenant account is suspended.")

    required_scope = tool_def["required_scope"]
    if required_scope not in set(token.scopes_json or []):
        record_mcp_audit(
            db,
            tenant_id=token.tenant_id,
            user_id=token.user_id,
            action="mcp.tool.denied",
            target_id=tool_name,
            details={"reason": "missing_scope", "required_scope": required_scope},
        )
        raise HTTPException(status_code=403, detail=f"Missing required MCP scope: {required_scope}")

    user = db.query(models.User).filter(models.User.id == token.user_id).first()
    if user is None or not user.is_active or user.tenant_id != token.tenant_id:
        record_mcp_audit(
            db,
            tenant_id=token.tenant_id,
            user_id=token.user_id,
            action="mcp.tool.denied",
            target_id=tool_name,
            details={"reason": "invalid_user"},
        )
        raise HTTPException(status_code=403, detail="MCP token owner is inactive or unauthorized.")

    # Reserve monthly quota before executing any tool work
    from services import usage_ledger_service

    request_id = f"mcp-{token.id}-{secrets.token_hex(8)}"
    try:
        usage_ledger_service.reserve_monthly_quota(
            db,
            token.tenant_id,
            request_id,
            units=1,
            feature=f"mcp:{tool_name}",
            user_id=token.user_id,
        )
    except usage_ledger_service.QuotaExceededError as exc:
        record_mcp_audit(
            db,
            tenant_id=token.tenant_id,
            user_id=token.user_id,
            action="mcp.tool.denied",
            target_id=tool_name,
            details={"reason": "quota_exceeded"},
        )
        raise HTTPException(status_code=429, detail=str(exc)) from exc

    if tool_name == "query_governed_sql":
        sql = str(args.get("sql") or "").strip()
        database_id = args.get("database_id")
        if not sql or database_id is None:
            raise HTTPException(status_code=400, detail="sql and database_id are required.")
        try:
            db_id_int = int(database_id)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="database_id must be an integer.") from exc
        from services import sql_engine

        ok, err_msg = sql_engine.validate_read_only_sql(sql)
        if not ok:
            record_mcp_audit(
                db,
                tenant_id=token.tenant_id,
                user_id=token.user_id,
                action="mcp.tool.denied",
                target_id=tool_name,
                details={"reason": "write_sql_blocked"},
            )
            raise HTTPException(status_code=400, detail=err_msg or "Only read-only SQL is permitted.")

        conn = _check_database_access(db, user, token.tenant_id, db_id_int)
        from services import pii_service
        tenant_pii_rules = pii_service.get_tenant_pii_redaction_rules(db, token.tenant_id)
        result = sql_engine.execute_safe_sql(conn, sql, max_rows=100, db_session=db, current_user=user)
        masked_rows = _mask_nested(result.get("rows") or [], pii_redaction_rules=tenant_pii_rules)
        payload: Dict[str, Any] = {
            "columns": result.get("columns") or [],
            "rows": masked_rows,
            "row_count": len(masked_rows),
        }
    elif tool_name == "search_hybrid_rag":
        query = str(args.get("query") or "").strip()
        if not query:
            raise HTTPException(status_code=400, detail="query is required.")
        try:
            top_k = max(1, min(int(args.get("top_k") or 5), 20))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="top_k must be an integer.") from exc
        from routers.chat import retrieve_rag_chunks

        chunks = retrieve_rag_chunks(
            query=query,
            tenant_id=token.tenant_id,
            db=db,
            top_k=top_k,
            current_user=user,
        ) or []
        sanitized = [
            {
                "content": _mask_nested(ch.get("content") or ""),
                "metadata": _mask_nested(ch.get("metadata") or {}),
                "score": ch.get("score"),
            }
            for ch in chunks
        ]
        payload = {"chunks": sanitized, "count": len(sanitized)}
    elif tool_name == "list_business_glossary":
        q = db.query(models.GlossaryTerm).filter(models.GlossaryTerm.tenant_id == token.tenant_id)
        status_filter = args.get("status")
        if status_filter:
            q = q.filter(models.GlossaryTerm.status == str(status_filter))
        terms = q.order_by(models.GlossaryTerm.term.asc()).limit(200).all()
        raw_terms = [
            {
                "id": t.id,
                "term": t.term,
                "definition": t.definition,
                "status": t.status,
            }
            for t in terms
        ]
        payload = {"terms": _mask_nested(raw_terms), "count": len(raw_terms)}
    else:  # get_kpi_insights
        q = db.query(models.KpiDefinition).filter(models.KpiDefinition.tenant_id == token.tenant_id)
        if args.get("database_id") is not None:
            _check_database_access(db, user, token.tenant_id, int(args["database_id"]))
            q = q.filter(models.KpiDefinition.connection_id == int(args["database_id"]))
        kpis = q.limit(100).all()
        raw_kpis = [
            {
                "id": k.id,
                "kpi_title": getattr(k, "kpi_title", None),
                "aggregation_function": getattr(k, "aggregation_function", None),
                "table_name": getattr(k, "table_name", None),
            }
            for k in kpis
        ]
        payload = {"kpis": _mask_nested(raw_kpis), "count": len(raw_kpis)}

    record_mcp_audit(
        db,
        tenant_id=token.tenant_id,
        user_id=token.user_id,
        action="mcp.tool.executed",
        target_id=tool_name,
        details={"scope": required_scope, "request_id": request_id},
    )
    return payload
