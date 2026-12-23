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

    auth_row.code_used_at = now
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
