"""Shopify connector adapter (OAuth 2.0, Custom App Token, GraphQL sync, webhooks, tools) (FE-3)."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from typing import Any, Callable, Dict, Optional

import httpx

from services.connectors.base import BaseConnector, SyncResult, ToolResult
from services.connectors.registry import default_registry
from services.connectors.warehouse import ConnectorWarehouseManager


SHOP_DOMAIN_RE = re.compile(r"^[a-z0-9-]+\.myshopify\.com$")


def normalize_shop_domain(shop: str) -> str:
    cleaned = (shop or "").strip().lower()
    cleaned = re.sub(r"^https?://", "", cleaned).strip("/")
    return cleaned


def validate_shop_domain(shop: str) -> str:
    norm = normalize_shop_domain(shop)
    if not SHOP_DOMAIN_RE.match(norm):
        raise ValueError("Invalid Shopify shop domain; expected '<store>.myshopify.com'.")
    return norm


def is_shopify_enabled() -> bool:
    return os.getenv("CONNECTORS_SHOPIFY_ENABLED", "true").strip().lower() not in ("0", "false", "no", "off")


def verify_shopify_hmac(raw_body: bytes, hmac_header: Optional[str], secret: Optional[str]) -> bool:
    """Verify X-Shopify-Hmac-Sha256 (base64 digest) in constant time."""
    if not hmac_header or not secret:
        return False
    import base64
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode("ascii")
    return hmac.compare_digest(expected, hmac_header.strip())


def verify_shopify_oauth_query_hmac(params: Dict[str, str], hmac_hex: Optional[str], secret: Optional[str]) -> bool:
    """Verify Shopify OAuth callback query HMAC (hex digest) in constant time."""
    if not hmac_hex or not secret:
        return False
    pairs = sorted((k, v) for k, v in params.items() if k not in ("hmac", "signature"))
    message = "&".join(f"{k}={v}" for k, v in pairs).encode("utf-8")
    expected = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, hmac_hex.strip().lower())


class ShopifyConnector(BaseConnector):
    """Shopify Admin GraphQL + Webhook + Dual-Factor Support Tool connector."""

    provider_name = "shopify"

    def __init__(
        self,
        *,
        shop_domain: str = "",
        access_token: Optional[str] = None,
        warehouse_manager: Optional[ConnectorWarehouseManager] = None,
        graphql_transport: Optional[Callable[[str, str, Dict[str, Any]], Dict[str, Any]]] = None,
        tenant_id: Optional[int] = None,
        installation_id: Optional[int] = None,
    ) -> None:
        self.shop_domain = normalize_shop_domain(shop_domain) if shop_domain else ""
        self.access_token = access_token
        self.warehouse_manager = warehouse_manager or ConnectorWarehouseManager()
        self._graphql_transport = graphql_transport
        self.tenant_id = tenant_id
        self.installation_id = installation_id

    def _run_graphql(self, query: str, variables: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        vars_dict = variables or {}
        if self._graphql_transport is not None:
            return self._graphql_transport(self.shop_domain, query, vars_dict)
        if not self.access_token:
            raise ValueError("Missing Shopify access token.")
        api_version = os.getenv("SHOPIFY_API_VERSION", "2025-01").strip() or "2025-01"
        url = f"https://{self.shop_domain}/admin/api/{api_version}/graphql.json"
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                url,
                headers={
                    "X-Shopify-Access-Token": self.access_token,
                    "Content-Type": "application/json",
                },
                json={"query": query, "variables": vars_dict},
            )
            if resp.status_code == 401:
                raise PermissionError("Shopify rejected the access token (401).")
            resp.raise_for_status()
            return resp.json()

    def authorize(self, *, use_fixture: bool = False, **kwargs: Any) -> Dict[str, Any]:
        shop = validate_shop_domain(self.shop_domain)
        if use_fixture and (
            os.getenv("SHOPIFY_FIXTURE_MODE", "").strip().lower() in ("1", "true", "yes")
            or os.getenv("ENVIRONMENT", "development").strip().lower() != "production"
        ):
            return {"shop_domain": shop, "shop_name": f"{shop} (Fixture)"}
        data = self._run_graphql("query { shop { name myshopifyDomain } }")
        shop_info = (data.get("data") or {}).get("shop") or {}
        if not shop_info.get("name"):
            raise PermissionError("Unable to verify Shopify store credentials.")
        return {"shop_domain": shop, "shop_name": shop_info["name"]}

    def sync_initial(self, **kwargs: Any) -> SyncResult:
        return SyncResult(records_synced=0, cursor=None, detail="not_implemented")

    def sync_incremental(self, **kwargs: Any) -> SyncResult:
        return SyncResult(records_synced=0, cursor=None, detail="not_implemented")

    def handle_webhook(self, topic: str, payload: Dict[str, Any], **kwargs: Any) -> Dict[str, Any]:
        return {"topic": topic, "handled": False}

    def get_agent_tools(self) -> Dict[str, Callable[..., ToolResult]]:
        return {}

    def health_check(self) -> Dict[str, Any]:
        return {"provider": self.provider_name, "shop_domain": self.shop_domain, "configured": bool(self.access_token)}


default_registry.register("shopify", ShopifyConnector)
