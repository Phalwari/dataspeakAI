"""SI-1.1-B: SSRF-safe external MCP client with strict timeout and response-size caps."""
from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlparse

import httpx
from fastapi import HTTPException

import crypto
import models
from services import oidc_service

MAX_MCP_RESPONSE_BYTES = 262_144  # 256 KB
MAX_MCP_TIMEOUT_SECONDS = 10
_MAX_REDIRECTS = 3


def _build_headers(server: models.McpExternalServer) -> Dict[str, str]:
    headers: Dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if server.auth_header_encrypted:
        raw_auth = crypto.decrypt_password(server.auth_header_encrypted)
        if raw_auth:
            headers["Authorization"] = raw_auth
    return headers


def _effective_timeout(server: models.McpExternalServer) -> float:
    raw = getattr(server, "timeout_seconds", MAX_MCP_TIMEOUT_SECONDS) or MAX_MCP_TIMEOUT_SECONDS
    return float(min(max(int(raw), 1), MAX_MCP_TIMEOUT_SECONDS))


def _same_origin(url_a: str, url_b: str) -> bool:
    pa, pb = urlparse(url_a), urlparse(url_b)
    return (pa.scheme.lower(), pa.hostname, pa.port) == (pb.scheme.lower(), pb.hostname, pb.port)


def _post_jsonrpc_safe(
    server: models.McpExternalServer,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    url = oidc_service.validate_fetch_url(server.endpoint_url)
    headers = _build_headers(server)
    timeout = _effective_timeout(server)
    deadline = time.monotonic() + timeout

    for _ in range(_MAX_REDIRECTS + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return {"ok": False, "error": f"External MCP request timeout after {timeout}s."}
        try:
            with httpx.Client(timeout=remaining, follow_redirects=False) as client:
                with client.stream("POST", url, headers=headers, json=payload) as resp:
                    status = int(resp.status_code)
                    if status in (301, 302, 303, 307, 308):
                        location = resp.headers.get("location") or ""
                        if not location:
                            return {"ok": False, "error": "External MCP server returned empty redirect."}
                        next_url = urljoin(url, location)
                        safe_next = oidc_service.validate_fetch_url(next_url)
                        if not _same_origin(url, safe_next):
                            headers.pop("Authorization", None)
                        url = safe_next
                        continue

                    if status >= 400:
                        return {"ok": False, "error": f"External MCP server returned HTTP {status}."}

                    content_len = resp.headers.get("content-length")
                    if content_len:
                        try:
                            if int(content_len) > MAX_MCP_RESPONSE_BYTES:
                                return {
                                    "ok": False,
                                    "error": f"External MCP response exceeded max size ({MAX_MCP_RESPONSE_BYTES} bytes).",
                                }
                        except ValueError:
                            pass

                    chunks: List[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes():
                        if time.monotonic() > deadline:
                            return {"ok": False, "error": f"External MCP request timeout after {timeout}s."}
                        if not chunk:
                            continue
                        total += len(chunk)
                        if total > MAX_MCP_RESPONSE_BYTES:
                            return {
                                "ok": False,
                                "error": f"External MCP response exceeded max size ({MAX_MCP_RESPONSE_BYTES} bytes).",
                            }
                        chunks.append(chunk)

                    raw_bytes = b"".join(chunks)
                    try:
                        parsed = json.loads(raw_bytes.decode("utf-8"))
                    except Exception:
                        return {"ok": False, "error": "External MCP server returned invalid JSON."}
                    return {"ok": True, "data": parsed}
        except HTTPException:
            raise
        except httpx.TimeoutException:
            return {"ok": False, "error": f"External MCP request timeout after {timeout}s."}
        except Exception as exc:
            return {"ok": False, "error": f"External MCP request failed: {type(exc).__name__}"}

    return {"ok": False, "error": "External MCP server exceeded maximum redirect count."}


class McpClientService:
    """SSRF-guarded JSON-RPC client for tenant-approved external MCP servers."""

    @staticmethod
    def discover_tools(server: models.McpExternalServer) -> List[Dict[str, Any]]:
        resp = _post_jsonrpc_safe(
            server,
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        )
        if not resp.get("ok"):
            return []
        data = resp.get("data") or {}
        result = data.get("result") or {}
        tools = result.get("tools") or []
        return list(tools) if isinstance(tools, list) else []

    @staticmethod
    def invoke_tool(
        server: models.McpExternalServer,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        allowed = set(server.allowed_tools_json or [])
        if allowed and tool_name not in allowed:
            return {"ok": False, "error": f"Tool '{tool_name}' is not approved for this MCP server."}

        resp = _post_jsonrpc_safe(
            server,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments or {}},
            },
        )
        if not resp.get("ok"):
            return resp
        data = resp.get("data") or {}
        if "error" in data and data["error"]:
            return {"ok": False, "error": str(data["error"])}
        return {"ok": True, "result": data.get("result")}
