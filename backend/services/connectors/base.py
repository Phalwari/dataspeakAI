"""Base connector contract and typed result structures (FE-3 / SI-0 v2 mixins)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Protocol, runtime_checkable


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


@dataclass
class ActionSpec:
    """Declarative specification for a governed mutating connector action (SI-0 v2)."""
    name: str
    description: str
    input_schema: Dict[str, Any]
    requires_approval: bool = True
    max_auto_amount_usd: Optional[float] = None
    category: str = "write"


@dataclass
class ActionExecutionOutcome:
    """Outcome returned by a governed connector write action (SI-0 v2)."""
    ok: bool
    action_name: str
    idempotency_key: str
    status: str = "executed"
    external_reference: Optional[str] = None
    data: Dict[str, Any] = field(default_factory=dict)
    message: str = ""
    error_code: Optional[str] = None


@dataclass
class KnowledgeDeltaResult:
    """Outcome returned by an incremental knowledge/ACL sync pass (SI-0 v2)."""
    documents_upserted: int
    documents_deleted: int = 0
    cursor: Optional[Dict[str, Any]] = None
    acl_principals_synced: int = 0
    detail: Optional[str] = None


@dataclass
class CostEstimateResult:
    """Pre-flight query cost estimate returned by cloud warehouse connectors (SI-0 v2)."""
    estimated_bytes_scanned: Optional[int] = None
    estimated_cost_usd: Optional[float] = None
    dialect: str = ""
    within_cap: bool = True
    explain_summary: Optional[str] = None
    detail: Optional[str] = None


@runtime_checkable
class ActionCapableConnector(Protocol):
    """Optional mixin for connectors exposing governed mutating actions (SI-3)."""

    def list_action_specs(self) -> List[ActionSpec]:
        """Return declarative action specs eligible for GovernedActionEngine."""
        ...

    def execute_action(
        self,
        action_name: str,
        arguments: Dict[str, Any],
        *,
        idempotency_key: str,
        **kwargs: Any,
    ) -> ActionExecutionOutcome:
        """Execute a policy-approved action with strict idempotency."""
        ...


@runtime_checkable
class KnowledgeSyncCapableConnector(Protocol):
    """Optional mixin for live knowledge sync and source ACL mirroring (SI-5)."""

    def sync_knowledge_delta(
        self,
        *,
        cursor: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> KnowledgeDeltaResult:
        """Fetch and apply document additions, updates, and deletions since cursor."""
        ...

    def list_acl_principals(self, **kwargs: Any) -> List[str]:
        """List normalized user/group ACL principals from the source repository."""
        ...


@runtime_checkable
class WarehouseCostEstimator(Protocol):
    """Optional mixin for pre-flight warehouse EXPLAIN / dry-run cost estimation (SI-2)."""

    def estimate_query_cost(
        self,
        sql_query: str,
        *,
        dialect: str = "",
        max_bytes_cap: Optional[int] = None,
        **kwargs: Any,
    ) -> CostEstimateResult:
        """Estimate bytes scanned and cost before executing an analytical SQL query."""
        ...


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
