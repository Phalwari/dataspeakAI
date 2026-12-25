"""SI-1.1-A: Streamable HTTP / JSON-RPC 2.0 MCP Server & tenant admin management routes."""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

import auth
import crypto
import models
import schemas
from database import get_db
from dependencies import get_current_user
from services import mcp_service, oidc_service

router = APIRouter(tags=["MCP Interoperability"])


def _mcp_server_enabled() -> bool:
    return os.getenv("MCP_SERVER_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}


def _require_tenant_admin(user: models.User) -> int:
    if not user.tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context required.")
    if not auth.can_manage_tenant(user):
        raise HTTPException(status_code=403, detail="Administrator role required to manage MCP settings.")
    return int(user.tenant_id)


def _extract_bearer(authorization: Optional[str]) -> str:
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header.")
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(status_code=401, detail="Authorization header must use Bearer scheme.")
    return parts[1].strip()


def _serialize_server(row: models.McpExternalServer) -> schemas.McpExternalServerResponse:
    return schemas.McpExternalServerResponse(
        id=row.id,
        tenant_id=row.tenant_id,
        name=row.name,
        endpoint_url=row.endpoint_url,
        has_auth_header=bool(row.auth_header_encrypted),
        enabled=bool(row.enabled),
        allowed_tools_json=list(row.allowed_tools_json or []),
        timeout_seconds=row.timeout_seconds,
        last_health_check_at=row.last_health_check_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/.well-known/oauth-protected-resource")
def oauth_protected_resource_metadata(request: Request) -> Dict[str, Any]:
    """RFC 9728 OAuth 2.1 protected resource metadata for external MCP hosts."""
    from services.client_ip import resolve_public_base_url

    base = resolve_public_base_url(request)
    return {
        "resource": f"{base}/api/mcp",
        "scopes_supported": list(mcp_service.MCP_SCOPES),
        "bearer_methods_supported": ["header"],
    }


@router.post("/api/mcp")
async def mcp_jsonrpc_endpoint(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Streamable HTTP JSON-RPC 2.0 MCP Server exposing 4 governed read-only tools."""
    if not _mcp_server_enabled():
        raise HTTPException(status_code=503, detail="MCP server is currently disabled.")

    raw_token = _extract_bearer(authorization)
    token = mcp_service.authenticate_mcp_token(db, raw_token)

    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON-RPC payload.") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON-RPC payload must be an object.")

    req_id = body.get("id")
    method = str(body.get("method") or "")
    params = body.get("params") or {}
    if not isinstance(params, dict):
        raise HTTPException(status_code=400, detail="JSON-RPC params must be an object.")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "dataspeak-mcp", "version": "1.0.0"},
                "capabilities": {"tools": {}},
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": mcp_service.list_mcp_tools(token.scopes_json or [])},
        }

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            raise HTTPException(status_code=400, detail="Tool arguments must be an object.")
        result = mcp_service.execute_mcp_tool(
            db,
            token=token,
            tool_name=tool_name,
            arguments=arguments,
        )
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "json", "json": result}],
                "isError": False,
            },
        }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


@router.get("/api/mcp/tokens", response_model=List[schemas.McpTokenResponse])
def list_mcp_tokens(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant_admin(current_user)
    return (
        db.query(models.McpAccessToken)
        .filter(models.McpAccessToken.tenant_id == tenant_id)
        .order_by(models.McpAccessToken.created_at.desc())
        .all()
    )


@router.post("/api/mcp/tokens", response_model=schemas.McpTokenIssuedResponse)
def create_mcp_token(
    payload: schemas.McpTokenCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant_admin(current_user)
    try:
        row, raw = mcp_service.issue_mcp_token(
            db,
            tenant_id=tenant_id,
            user_id=current_user.id,
            name=payload.name,
            scopes=list(payload.scopes),
            expires_in_days=payload.expires_in_days,
            code_challenge=payload.code_challenge,
            code_challenge_method=payload.code_challenge_method,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return schemas.McpTokenIssuedResponse(
        id=row.id,
        tenant_id=row.tenant_id,
        user_id=row.user_id,
        name=row.name,
        token_prefix=row.token_prefix,
        scopes_json=list(row.scopes_json or []),
        last_used_at=row.last_used_at,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        created_at=row.created_at,
        token=raw,
    )


@router.post("/api/mcp/tokens/{token_id}/rotate", response_model=schemas.McpTokenIssuedResponse)
def rotate_mcp_token_endpoint(
    token_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant_admin(current_user)
    row, raw = mcp_service.rotate_mcp_token(db, tenant_id=tenant_id, token_id=token_id)
    return schemas.McpTokenIssuedResponse(
        id=row.id,
        tenant_id=row.tenant_id,
        user_id=row.user_id,
        name=row.name,
        token_prefix=row.token_prefix,
        scopes_json=list(row.scopes_json or []),
        last_used_at=row.last_used_at,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        created_at=row.created_at,
        token=raw,
    )


@router.delete("/api/mcp/tokens/{token_id}", response_model=schemas.McpTokenResponse)
def revoke_mcp_token_endpoint(
    token_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant_admin(current_user)
    return mcp_service.revoke_mcp_token(db, tenant_id=tenant_id, token_id=token_id)


@router.get("/api/mcp/servers", response_model=List[schemas.McpExternalServerResponse])
def list_mcp_servers(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant_admin(current_user)
    rows = (
        db.query(models.McpExternalServer)
        .filter(models.McpExternalServer.tenant_id == tenant_id)
        .order_by(models.McpExternalServer.created_at.desc())
        .all()
    )
    return [_serialize_server(r) for r in rows]


@router.post("/api/mcp/servers", response_model=schemas.McpExternalServerResponse)
def create_mcp_server(
    payload: schemas.McpExternalServerCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant_admin(current_user)
    safe_url = oidc_service.validate_fetch_url(payload.endpoint_url)
    enc_header = crypto.encrypt_password(payload.auth_header.strip()) if payload.auth_header and payload.auth_header.strip() else None

    row = models.McpExternalServer(
        tenant_id=tenant_id,
        name=payload.name.strip()[:120],
        endpoint_url=safe_url,
        auth_header_encrypted=enc_header,
        enabled=bool(payload.enabled),
        allowed_tools_json=list(payload.allowed_tools or []),
        timeout_seconds=min(max(int(payload.timeout_seconds), 1), 10),
        created_by_user_id=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize_server(row)


@router.delete("/api/mcp/servers/{server_id}")
def delete_mcp_server(
    server_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant_admin(current_user)
    row = (
        db.query(models.McpExternalServer)
        .filter(
            models.McpExternalServer.id == server_id,
            models.McpExternalServer.tenant_id == tenant_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="External MCP server not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": server_id}


@router.post("/api/mcp/servers/{server_id}/discover")
def discover_mcp_server_tools(
    server_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = _require_tenant_admin(current_user)
    row = (
        db.query(models.McpExternalServer)
        .filter(
            models.McpExternalServer.id == server_id,
            models.McpExternalServer.tenant_id == tenant_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="External MCP server not found.")
    from services.mcp_client_service import McpClientService

    tools = McpClientService.discover_tools(row)
    from datetime import datetime, timezone

    row.last_health_check_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    return {"server_id": row.id, "tools": tools}
