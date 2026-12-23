"""SI-0.1-A-T03 Contract compatibility tests for BaseConnector v2 protocol mixins."""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from services.connectors.base import (
    ActionCapableConnector,
    ActionExecutionOutcome,
    ActionSpec,
    BaseConnector,
    CostEstimateResult,
    KnowledgeDeltaResult,
    KnowledgeSyncCapableConnector,
    SyncResult,
    ToolResult,
    WarehouseCostEstimator,
)
from services.connectors.registry import ConnectorRegistry, default_registry
from services.connectors import shopify_connector as _shopify_mod  # ensure registration
from services.connectors.shopify_connector import ShopifyConnector


class _LegacyMockBase(BaseConnector):
    provider_name = "mock_v2"

    def authorize(self, **kwargs: Any) -> Dict[str, Any]:
        return {"ok": True}

    def sync_initial(self, **kwargs: Any) -> SyncResult:
        return SyncResult(records_synced=0)

    def sync_incremental(self, **kwargs: Any) -> SyncResult:
        return SyncResult(records_synced=0, cursor={"seq": 1})

    def handle_webhook(self, topic: str, payload: Dict[str, Any], **kwargs: Any) -> Dict[str, Any]:
        return {"topic": topic, "handled": True}

    def get_agent_tools(self) -> Dict[str, Callable[..., ToolResult]]:
        return {}

    def health_check(self) -> Dict[str, Any]:
        return {"ok": True, "provider": self.provider_name}


class _MockActionConnector(_LegacyMockBase):
    provider_name = "mock_action"

    def list_action_specs(self) -> List[ActionSpec]:
        return [
            ActionSpec(
                name="initiate_refund",
                description="Issue a customer refund",
                input_schema={"type": "object", "properties": {"amount": {"type": "number"}}},
                requires_approval=True,
                max_auto_amount_usd=50.0,
            )
        ]

    def execute_action(
        self,
        action_name: str,
        arguments: Dict[str, Any],
        *,
        idempotency_key: str,
        **kwargs: Any,
    ) -> ActionExecutionOutcome:
        return ActionExecutionOutcome(
            ok=True,
            action_name=action_name,
            idempotency_key=idempotency_key,
            status="executed",
            external_reference="ref-001",
            data={"arguments": arguments},
        )


class _MockKnowledgeConnector(_LegacyMockBase):
    provider_name = "mock_knowledge"

    def sync_knowledge_delta(
        self,
        *,
        cursor: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> KnowledgeDeltaResult:
        return KnowledgeDeltaResult(
            documents_upserted=3,
            documents_deleted=1,
            cursor={"delta_token": "tok-2"},
            acl_principals_synced=2,
        )

    def list_acl_principals(self, **kwargs: Any) -> List[str]:
        return ["group:engineering", "group:executive"]


class _MockWarehouseConnector(_LegacyMockBase):
    provider_name = "mock_warehouse"

    def estimate_query_cost(
        self,
        sql_query: str,
        *,
        dialect: str = "",
        max_bytes_cap: Optional[int] = None,
        **kwargs: Any,
    ) -> CostEstimateResult:
        est_bytes = 5_000_000 if "LIMIT" in sql_query.upper() else 80_000_000_000
        within = max_bytes_cap is None or est_bytes <= max_bytes_cap
        return CostEstimateResult(
            estimated_bytes_scanned=est_bytes,
            estimated_cost_usd=round((est_bytes / 1_000_000_000) * 0.005, 4),
            dialect=dialect or "snowflake",
            within_cap=within,
            explain_summary="mock dry-run",
        )


class _MockFullV2Connector(_MockActionConnector, _MockKnowledgeConnector, _MockWarehouseConnector):
    provider_name = "mock_full_v2"


def test_shopify_remains_legacy_v1_in_global_registry():
    assert _shopify_mod is not None
    assert "shopify" in default_registry.list_providers()
    shopify_cls = default_registry.get("shopify")
    assert shopify_cls is ShopifyConnector
    assert issubclass(shopify_cls, BaseConnector)

    instance = ShopifyConnector.__new__(ShopifyConnector)
    assert not isinstance(instance, ActionCapableConnector)
    assert not isinstance(instance, KnowledgeSyncCapableConnector)
    assert not isinstance(instance, WarehouseCostEstimator)


def test_registry_supports_action_capable_v2_connector():
    reg = ConnectorRegistry()
    reg.register("mock_action", _MockActionConnector)
    conn = reg.get("mock_action")()
    assert conn.health_check()["ok"] is True
    assert isinstance(conn, ActionCapableConnector)
    assert not isinstance(conn, KnowledgeSyncCapableConnector)
    assert not isinstance(conn, WarehouseCostEstimator)

    specs = conn.list_action_specs()
    assert len(specs) == 1
    assert specs[0].name == "initiate_refund"
    assert specs[0].max_auto_amount_usd == 50.0

    outcome = conn.execute_action("initiate_refund", {"amount": 25.0}, idempotency_key="idem-1")
    assert outcome.ok is True
    assert outcome.idempotency_key == "idem-1"
    assert outcome.external_reference == "ref-001"


def test_registry_supports_knowledge_sync_v2_connector():
    reg = ConnectorRegistry()
    reg.register("mock_knowledge", _MockKnowledgeConnector)
    conn = reg.get("mock_knowledge")()
    assert isinstance(conn, KnowledgeSyncCapableConnector)
    delta = conn.sync_knowledge_delta(cursor={"delta_token": "tok-1"})
    assert delta.documents_upserted == 3
    assert delta.documents_deleted == 1
    assert delta.cursor == {"delta_token": "tok-2"}
    assert conn.list_acl_principals() == ["group:engineering", "group:executive"]


def test_registry_supports_warehouse_cost_estimator_v2_connector():
    reg = ConnectorRegistry()
    reg.register("mock_warehouse", _MockWarehouseConnector)
    conn = reg.get("mock_warehouse")()
    assert isinstance(conn, WarehouseCostEstimator)

    safe = conn.estimate_query_cost("SELECT * FROM fct_arr LIMIT 10", dialect="snowflake", max_bytes_cap=1_000_000_000)
    assert safe.within_cap is True
    assert safe.dialect == "snowflake"

    over = conn.estimate_query_cost("SELECT * FROM fct_arr", dialect="bigquery", max_bytes_cap=1_000_000_000)
    assert over.within_cap is False
    assert over.estimated_bytes_scanned == 80_000_000_000


def test_registry_supports_combined_all_mixins_v2_connector():
    reg = ConnectorRegistry()
    reg.register("shopify", ShopifyConnector)
    reg.register("mock_full_v2", _MockFullV2Connector)
    assert set(reg.list_providers()) == {"shopify", "mock_full_v2"}

    conn = reg.get("mock_full_v2")()
    assert isinstance(conn, BaseConnector)
    assert isinstance(conn, ActionCapableConnector)
    assert isinstance(conn, KnowledgeSyncCapableConnector)
    assert isinstance(conn, WarehouseCostEstimator)
    assert conn.health_check()["ok"] is True
