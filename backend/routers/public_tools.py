"""Stateless public developer micro-tool endpoints (SEO-4.1-A).

Zero database connections, zero SQL execution, bounded per-IP rate limiting.
"""

from __future__ import annotations

from collections import deque
import math
import re
import threading
import time
from typing import Deque, Dict, List, Literal, Tuple

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from services.sql_engine import validate_read_only_sql

router = APIRouter(prefix="/api/public/tools", tags=["Public Tools"])

RATE_LIMIT_MAX_REQUESTS = 20
RATE_LIMIT_WINDOW_SECONDS = 60.0
RATE_LIMIT_MAX_TRACKED_IPS = 5000
MAX_SQL_LENGTH = 8192

_COMMENT_INLINE_RE = re.compile(r"--[^\n]*")
_COMMENT_BLOCK_RE = re.compile(r"/\*.*?\*/", re.DOTALL)

_rate_lock = threading.Lock()
_ip_hits: Dict[str, Deque[float]] = {}


class SqlSafetyCheckRequest(BaseModel):
    sql: str = Field(..., min_length=1, max_length=MAX_SQL_LENGTH)
    dialect: Literal["postgres", "mysql", "sqlite"] = "postgres"


class SqlSafetyCheckResponse(BaseModel):
    is_read_only: bool
    dialect: str
    statement_types: List[str]
    referenced_tables: List[str]
    blocked_reasons: List[str]
    warnings: List[str]


def reset_public_tool_rate_limits() -> None:
    """Clear in-memory rate limit state (used by unit tests)."""
    with _rate_lock:
        _ip_hits.clear()


def _extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first_hop = forwarded.split(",", 1)[0].strip()
        if first_hop:
            return first_hop
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _enforce_rate_limit(client_ip: str) -> None:
    now = time.monotonic()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    with _rate_lock:
        if len(_ip_hits) >= RATE_LIMIT_MAX_TRACKED_IPS and client_ip not in _ip_hits:
            stale_ips = [ip for ip, dq in _ip_hits.items() if not dq or dq[-1] <= cutoff]
            for ip in stale_ips:
                _ip_hits.pop(ip, None)
            if len(_ip_hits) >= RATE_LIMIT_MAX_TRACKED_IPS:
                oldest_ip = min(
                    _ip_hits.items(),
                    key=lambda item: item[1][-1] if item[1] else 0.0,
                )[0]
                _ip_hits.pop(oldest_ip, None)

        bucket = _ip_hits.setdefault(client_ip, deque())
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= RATE_LIMIT_MAX_REQUESTS:
            retry_after = max(1, int(math.ceil(RATE_LIMIT_WINDOW_SECONDS - (now - bucket[0]))))
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded (20 requests/minute per IP).",
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)


def _strip_comments(sql: str) -> Tuple[str, bool]:
    has_inline = bool(_COMMENT_INLINE_RE.search(sql))
    has_block = bool(_COMMENT_BLOCK_RE.search(sql))
    cleaned = _COMMENT_INLINE_RE.sub(" ", sql)
    cleaned = _COMMENT_BLOCK_RE.sub(" ", cleaned).strip()
    return cleaned, (has_inline or has_block)


def _statement_type_label(stmt: exp.Expression) -> str:
    if isinstance(stmt, exp.Union):
        return "UNION"
    if isinstance(stmt, exp.Select):
        return "SELECT"
    key = getattr(stmt, "key", None)
    if isinstance(key, str) and key:
        return key.upper()
    return type(stmt).__name__.upper()


def _extract_tables_and_metadata(
    cleaned_sql: str,
    dialect: str,
) -> Tuple[List[str], List[str], bool, bool]:
    """Return (statement_types, referenced_tables, has_select_star, missing_limit)."""
    sql_no_trailing_semi = cleaned_sql.rstrip(";").strip()
    if not sql_no_trailing_semi:
        return [], [], False, False

    try:
        statements = sqlglot.parse(sql_no_trailing_semi, read=dialect)
    except ParseError:
        try:
            statements = sqlglot.parse(sql_no_trailing_semi)
        except Exception:
            return ["UNKNOWN"], [], False, False
    except Exception:
        return ["UNKNOWN"], [], False, False

    valid_stmts = [s for s in statements if s is not None]
    if not valid_stmts:
        return [], [], False, False

    statement_types: List[str] = []
    cte_names = set()
    table_names = set()
    has_select_star = False
    missing_limit = False

    for stmt in valid_stmts:
        statement_types.append(_statement_type_label(stmt))
        for cte in stmt.find_all(exp.CTE):
            if cte.alias_or_name:
                cte_names.add(cte.alias_or_name.lower().strip())
        for table in stmt.find_all(exp.Table):
            raw_name = (table.name or "").strip()
            if not raw_name:
                continue
            if raw_name.lower() in cte_names:
                continue
            if table.db:
                table_names.add(f"{table.db}.{raw_name}")
            else:
                table_names.add(raw_name)

        if isinstance(stmt, exp.Select):
            if any(isinstance(proj, exp.Star) for proj in stmt.expressions):
                has_select_star = True
            if stmt.args.get("limit") is None and stmt.args.get("fetch") is None:
                missing_limit = True
        elif isinstance(stmt, exp.Union):
            if stmt.args.get("limit") is None and stmt.args.get("fetch") is None:
                missing_limit = True

    return statement_types, sorted(table_names), has_select_star, missing_limit


@router.post("/sql-safety-check", response_model=SqlSafetyCheckResponse)
def sql_safety_check(
    payload: SqlSafetyCheckRequest,
    request: Request,
) -> SqlSafetyCheckResponse:
    """Inspect SQL syntax via sqlglot AST without connecting to or executing on any DB."""
    client_ip = _extract_client_ip(request)
    _enforce_rate_limit(client_ip)

    raw_sql = payload.sql
    cleaned_sql, has_comments = _strip_comments(raw_sql)

    is_read_only, reason = validate_read_only_sql(raw_sql, dialect=payload.dialect)
    statement_types, referenced_tables, has_select_star, missing_limit = (
        _extract_tables_and_metadata(cleaned_sql, payload.dialect)
    )

    blocked_reasons: List[str] = []
    if not is_read_only and reason:
        blocked_reasons.append(reason)

    warnings: List[str] = []
    if has_comments:
        warnings.append(
            "SQL comments detected (-- or /* */). Comments are stripped before AST validation to prevent comment-hiding injection tricks."
        )
    semicolon_count = cleaned_sql.count(";")
    if semicolon_count > 1 or (semicolon_count == 1 and not cleaned_sql.endswith(";")) or len(statement_types) > 1:
        warnings.append(
            "Multiple statements or internal semicolons detected. Stacked queries are blocked in read-only execution."
        )
    if has_select_star:
        warnings.append(
            "SELECT * wildcard projection detected. Explicitly list required columns to reduce payload size and accidental PII exposure."
        )
    if is_read_only and missing_limit:
        warnings.append(
            "No LIMIT clause detected. Add an explicit LIMIT to prevent unbounded result sets against large tables."
        )

    return SqlSafetyCheckResponse(
        is_read_only=is_read_only,
        dialect=payload.dialect,
        statement_types=statement_types,
        referenced_tables=referenced_tables,
        blocked_reasons=blocked_reasons,
        warnings=warnings,
    )
