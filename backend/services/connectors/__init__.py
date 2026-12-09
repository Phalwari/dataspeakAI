"""Pluggable external SaaS connectors package (FE-3)."""
from services.connectors.base import BaseConnector, SyncResult, ToolResult
from services.connectors.registry import ConnectorRegistry, default_registry

__all__ = [
    "BaseConnector",
    "SyncResult",
    "ToolResult",
    "ConnectorRegistry",
    "default_registry",
]
