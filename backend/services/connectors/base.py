"""Base connector contract and typed result structures (FE-3)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional


@dataclass
class SyncResult:
    """Outcome returned by initial or incremental connector syncs."""
    records_synced: int
    cursor: Optional[Dict[str, Any]] = None
    detail: Optional[str] = None


@dataclass
class ToolResult:
    """Outcome returned by a connector support tool (Widget / Voice)."""
    ok: bool
    data: Dict[str, Any] = field(default_factory=dict)
    message: str = ""
    error_code: Optional[str] = None


class BaseConnector(ABC):
    """Abstract adapter interface decoupling external SaaS sources from core BI and support."""

    provider_name: str = ""

    @abstractmethod
    def authorize(self, **kwargs: Any) -> Dict[str, Any]:
        """Validate or exchange credentials for this connector installation."""

    @abstractmethod
    def sync_initial(self, **kwargs: Any) -> SyncResult:
        """Perform a full initial sync into the isolated tenant warehouse."""

    @abstractmethod
    def sync_incremental(self, **kwargs: Any) -> SyncResult:
        """Perform a cursor-based incremental sync since the last watermark."""

    @abstractmethod
    def handle_webhook(self, topic: str, payload: Dict[str, Any], **kwargs: Any) -> Dict[str, Any]:
        """Apply a verified webhook event payload."""

    @abstractmethod
    def get_agent_tools(self) -> Dict[str, Callable[..., ToolResult]]:
        """Return safe, parameterized support tools exposed to Widget/Voice."""

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        """Verify connector configuration and credential health."""
