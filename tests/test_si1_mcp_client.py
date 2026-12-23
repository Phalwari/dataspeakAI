"""SI-1.1-B-T01..T02: SSRF-safe McpClientService & HybridAgentOrchestrator external MCP hook."""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import crypto
import models
from database import Base


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = SessionLocal()
    t1 = models.Tenant(id=1, name="CloudPulse", status="active")
    t2 = models.Tenant(id=2, name="OtherCorp", status="active")
    session.add_all([t1, t2])
    session.commit()
    yield session
    session.close()
    engine.dispose()


def _make_server(tenant_id: int = 1, url: str = "https://mcp.example.com/api/mcp", auth_header: str | None = "Bearer secret"):
    return models.McpExternalServer(
        id=1,
        tenant_id=tenant_id,
        name="Example MCP",
        endpoint_url=url,
        auth_header_encrypted=crypto.encrypt_password(auth_header) if auth_header else None,
        enabled=True,
        allowed_tools_json=["lookup_ticket"],
        timeout_seconds=10,
    )


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1:8000/mcp",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.5/mcp",
        "file:///etc/passwd",
    ],
)
def test_mcp_client_blocks_ssrf_urls(bad_url):
    from services.mcp_client_service import McpClientService

    srv = _make_server(url=bad_url)
    with patch("httpx.Client") as mock_client:
        with pytest.raises(HTTPException) as exc:
            McpClientService.discover_tools(srv)
        assert exc.value.status_code in (400, 422)
        mock_client.assert_not_called()


def test_mcp_client_blocks_redirect_to_metadata_ip():
    from services.mcp_client_service import McpClientService

    srv = _make_server(url="https://mcp.example.com/api/mcp")
    fake_resp = MagicMock()
    fake_resp.status_code = 302
    fake_resp.headers = {"location": "http://169.254.169.254/latest/meta-data"}
    fake_resp.iter_bytes.return_value = []

    with (
        patch("services.oidc_service.validate_fetch_url") as mock_validate,
        patch("httpx.Client") as mock_client_cls,
    ):
        mock_validate.side_effect = lambda u: (
            (_ for _ in ()).throw(HTTPException(status_code=400, detail="SSRF blocked"))
            if "169.254.169.254" in u
            else u
        )
        ctx = mock_client_cls.return_value.__enter__.return_value
        ctx.stream.return_value.__enter__.return_value = fake_resp

        with pytest.raises(HTTPException) as exc:
            McpClientService.invoke_tool(srv, "lookup_ticket", {"id": "T-1"})
        assert exc.value.status_code in (400, 422)


def test_mcp_client_enforces_response_size_cap_and_timeout():
    from services.mcp_client_service import MAX_MCP_RESPONSE_BYTES, McpClientService

    srv = _make_server()
    oversized_chunk = b"x" * (MAX_MCP_RESPONSE_BYTES + 1024)
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.headers = {}
    fake_resp.iter_bytes.return_value = [oversized_chunk]

    with (
        patch("services.oidc_service.validate_fetch_url", side_effect=lambda u: u),
        patch("httpx.Client") as mock_client_cls,
    ):
        ctx = mock_client_cls.return_value.__enter__.return_value
        ctx.stream.return_value.__enter__.return_value = fake_resp
        res = McpClientService.invoke_tool(srv, "lookup_ticket", {"id": "T-1"})
        assert res["ok"] is False
        assert "size" in res["error"].lower()

    # Timeout handled cleanly
    import httpx

    with (
        patch("services.oidc_service.validate_fetch_url", side_effect=lambda u: u),
        patch("httpx.Client") as mock_client_cls,
    ):
        ctx = mock_client_cls.return_value.__enter__.return_value
        ctx.stream.side_effect = httpx.TimeoutException("timed out")
        res_to = McpClientService.invoke_tool(srv, "lookup_ticket", {"id": "T-1"})
        assert res_to["ok"] is False
        assert "timeout" in res_to["error"].lower()


def test_hybrid_agent_registers_approved_mcp_tools_with_flag_and_tenant_scope(db_session, monkeypatch):
    from services.hybrid_agent_service import HybridAgentOrchestrator

    db_session.add(_make_server(tenant_id=1, url="https://t1.example.com/mcp"))
    db_session.add(
        models.McpExternalServer(
            id=2,
            tenant_id=2,
            name="Other Tenant MCP",
            endpoint_url="https://t2.example.com/mcp",
            enabled=True,
            allowed_tools_json=["secret_tool"],
            timeout_seconds=10,
        )
    )
    db_session.commit()

    orch = HybridAgentOrchestrator()

    monkeypatch.setenv("MCP_CLIENT_TOOLS_ENABLED", "false")
    assert orch.list_external_mcp_tools(db_session, tenant_id=1) == []

    monkeypatch.setenv("MCP_CLIENT_TOOLS_ENABLED", "true")
    tools = orch.list_external_mcp_tools(db_session, tenant_id=1)
    assert len(tools) == 1
    assert tools[0]["server_id"] == 1
    assert tools[0]["tool_name"] == "lookup_ticket"

    with patch("services.mcp_client_service.McpClientService.invoke_tool") as mock_invoke:
        mock_invoke.return_value = {"ok": True, "result": {"status": "open"}}
        out = orch.call_external_mcp_tool(db_session, tenant_id=1, server_id=1, tool_name="lookup_ticket", arguments={"id": "1"})
        assert out["ok"] is True
        # Cross-tenant call denied
        denied = orch.call_external_mcp_tool(db_session, tenant_id=1, server_id=2, tool_name="secret_tool", arguments={})
        assert denied["ok"] is False
