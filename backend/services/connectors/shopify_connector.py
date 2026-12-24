"""Shopify connector adapter (OAuth 2.0, Custom App Token, GraphQL sync, webhooks, tools) (FE-3)."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import httpx
from sqlalchemy.orm import Session

import models
from services.connectors.base import ActionExecutionOutcome, ActionSpec, BaseConnector, SyncResult, ToolResult
from services.connectors.registry import default_registry
from services.connectors.warehouse import ConnectorWarehouseManager
from services.crypto_service import decrypt_secret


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


def load_northstar_fixture() -> Dict[str, Any]:
    """Load the deterministic $0 NorthStar Shopify fixture JSON."""
    repo_root = Path(__file__).resolve().parents[3]
    fixture_path = repo_root / "tests" / "fixtures" / "shopify" / "northstar_store.json"
    return json.loads(fixture_path.read_text(encoding="utf-8"))


class NorthStarFixtureTransport:
    """Offline GraphQL transport backed by tests/fixtures/shopify/northstar_store.json."""

    def __init__(self, fixture: Optional[Dict[str, Any]] = None) -> None:
        self.fixture = fixture if fixture is not None else load_northstar_fixture()

    def __call__(self, shop_domain: str, query: str, variables: Dict[str, Any]) -> Dict[str, Any]:
        if "shop {" in query:
            return {"data": {"shop": self.fixture.get("shop", {"name": shop_domain, "myshopifyDomain": shop_domain})}}
        return {"data": {"bundle": self.fixture}}


def _build_live_graphql_sync_bundle(connector: "ShopifyConnector", since_iso: Optional[str]) -> tuple[Dict[str, list[Dict[str, Any]]], Dict[str, Any]]:
    """Fetch paginated orders, products, and customers from Shopify Admin GraphQL API."""
    query_filter = f"updated_at:>={since_iso}" if since_iso else None
    gql = """
    query SyncOrders($cursor: String, $q: String) {
      orders(first: 50, after: $cursor, query: $q, sortKey: UPDATED_AT) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id
          name
          createdAt
          updatedAt
          displayFinancialStatus
          displayFulfillmentStatus
          totalPriceSet { shopMoney { amount currencyCode } }
          customer { id email phone firstName lastName createdAt updatedAt defaultAddress { address1 city province } }
          lineItems(first: 50) {
            nodes {
              id
              title
              quantity
              originalUnitPriceSet { shopMoney { amount } }
              product { id title productType status updatedAt }
              variant { id sku title price inventoryItem { id } }
            }
          }
          fulfillments(first: 5) {
            trackingInfo(first: 1) { url }
            estimatedDeliveryAt
          }
        }
      }
    }
    """
    bundle: Dict[str, list[Dict[str, Any]]] = {
        "customers": [],
        "products": [],
        "product_variants": [],
        "inventory_levels": [],
        "orders": [],
        "order_line_items": [],
        "refunds": [],
    }
    cursor: Optional[str] = None
    max_updated = since_iso
    while True:
        resp = connector._run_graphql(gql, {"cursor": cursor, "q": query_filter})
        if "bundle" in (resp.get("data") or {}):
            raw_bundle = resp["data"]["bundle"]
            for k in bundle:
                bundle[k] = list(raw_bundle.get(k, []))
            return bundle, {"updated_at": datetime.now(timezone.utc).isoformat()}

        orders_conn = ((resp.get("data") or {}).get("orders")) or {}
        for node in orders_conn.get("nodes", []):
            o_id = node["id"]
            o_upd = node.get("updatedAt")
            if o_upd and (not max_updated or o_upd > max_updated):
                max_updated = o_upd
            cust = node.get("customer")
            if cust and cust.get("id"):
                addr = cust.get("defaultAddress") or {}
                addr_str = ", ".join(p for p in [addr.get("address1"), addr.get("city"), addr.get("province")] if p)
                bundle["customers"].append(
                    {
                        "id": cust["id"],
                        "email": cust.get("email"),
                        "phone": cust.get("phone"),
                        "shipping_address": addr_str or None,
                        "first_name": cust.get("firstName"),
                        "last_name": cust.get("lastName"),
                        "created_at": cust.get("createdAt"),
                        "updated_at": cust.get("updatedAt"),
                    }
                )
            money = ((node.get("totalPriceSet") or {}).get("shopMoney")) or {}
            fulfillments = node.get("fulfillments") or []
            tracking_url = None
            eta = None
            if fulfillments:
                tinfo = fulfillments[0].get("trackingInfo") or []
                if tinfo:
                    tracking_url = tinfo[0].get("url")
                eta = fulfillments[0].get("estimatedDeliveryAt")
            bundle["orders"].append(
                {
                    "id": o_id,
                    "order_number": str(node.get("name") or o_id).lstrip("#"),
                    "customer_id": cust.get("id") if cust else None,
                    "total_amount": float(money.get("amount") or 0.0),
                    "currency": money.get("currencyCode") or "USD",
                    "order_status": (node.get("displayFinancialStatus") or "open").lower(),
                    "fulfillment_status": (node.get("displayFulfillmentStatus") or "unfulfilled").lower(),
                    "tracking_url": tracking_url,
                    "estimated_delivery": eta,
                    "order_date": node.get("createdAt"),
                    "updated_at": o_upd,
                }
            )
            for li in ((node.get("lineItems") or {}).get("nodes")) or []:
                prod = li.get("product") or {}
                var = li.get("variant") or {}
                if prod.get("id"):
                    bundle["products"].append(
                        {
                            "id": prod["id"],
                            "title": prod.get("title") or li.get("title") or "Product",
                            "category": prod.get("productType"),
                            "status": prod.get("status") or "ACTIVE",
                            "updated_at": prod.get("updatedAt"),
                        }
                    )
                if var.get("id") and prod.get("id"):
                    bundle["product_variants"].append(
                        {
                            "id": var["id"],
                            "product_id": prod["id"],
                            "sku": var.get("sku"),
                            "title": var.get("title"),
                            "price": float(var.get("price") or 0.0),
                            "inventory_item_id": (var.get("inventoryItem") or {}).get("id"),
                        }
                    )
                unit_p = float((((li.get("originalUnitPriceSet") or {}).get("shopMoney")) or {}).get("amount") or 0.0)
                qty = int(li.get("quantity") or 1)
                bundle["order_line_items"].append(
                    {
                        "id": li["id"],
                        "order_id": o_id,
                        "product_id": prod.get("id"),
                        "variant_id": var.get("id"),
                        "title": li.get("title"),
                        "category": prod.get("productType"),
                        "quantity": qty,
                        "unit_price": unit_p,
                        "line_total": round(unit_p * qty, 2),
                    }
                )
        page_info = orders_conn.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")
    return bundle, {"updated_at": max_updated or datetime.now(timezone.utc).isoformat()}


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
        import time as _time
        with httpx.Client(timeout=15.0) as client:
            for attempt in range(3):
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
                if resp.status_code == 429 and attempt < 2:
                    retry_after = float(resp.headers.get("Retry-After") or "1")
                    _time.sleep(min(retry_after, 5.0))
                    continue
                resp.raise_for_status()
                payload = resp.json()
                if payload.get("errors"):
                    raise RuntimeError(f"Shopify GraphQL errors: {payload['errors']}")
                return payload
        raise RuntimeError("Shopify GraphQL rate-limited after retries.")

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

    def sync_initial(
        self,
        *,
        override_bundle: Optional[Dict[str, list[Dict[str, Any]]]] = None,
        **kwargs: Any,
    ) -> SyncResult:
        if self.tenant_id is None or self.installation_id is None:
            raise ValueError("tenant_id and installation_id are required for sync.")
        wh_path = self.warehouse_manager.ensure_local_warehouse(
            self.tenant_id, self.installation_id, self.provider_name
        )
        if override_bundle is not None:
            bundle = override_bundle
            next_cursor = {"updated_at": datetime.now(timezone.utc).isoformat()}
        else:
            bundle, next_cursor = _build_live_graphql_sync_bundle(self, since_iso=None)
        records = self.warehouse_manager.upsert_bundle(wh_path, bundle)
        self.warehouse_manager.snapshot_warehouse(self.tenant_id, self.installation_id, self.provider_name)
        return SyncResult(records_synced=records, cursor=next_cursor, detail="initial_sync_complete")

    def sync_incremental(
        self,
        *,
        cursor: Optional[Dict[str, Any]] = None,
        override_bundle: Optional[Dict[str, list[Dict[str, Any]]]] = None,
        **kwargs: Any,
    ) -> SyncResult:
        if self.tenant_id is None or self.installation_id is None:
            raise ValueError("tenant_id and installation_id are required for sync.")
        wh_path = self.warehouse_manager.ensure_local_warehouse(
            self.tenant_id, self.installation_id, self.provider_name
        )
        if override_bundle is not None:
            bundle = override_bundle
            next_cursor = {"updated_at": datetime.now(timezone.utc).isoformat()}
        else:
            since_iso = (cursor or {}).get("updated_at")
            bundle, next_cursor = _build_live_graphql_sync_bundle(self, since_iso=since_iso)
        records = self.warehouse_manager.upsert_bundle(wh_path, bundle)
        self.warehouse_manager.snapshot_warehouse(self.tenant_id, self.installation_id, self.provider_name)
        return SyncResult(records_synced=records, cursor=next_cursor, detail="incremental_sync_complete")

    def handle_webhook(self, topic: str, payload: Dict[str, Any], **kwargs: Any) -> Dict[str, Any]:
        if self.tenant_id is None or self.installation_id is None:
            raise ValueError("tenant_id and installation_id are required for webhook handling.")
        wh_path = self.warehouse_manager.ensure_local_warehouse(
            self.tenant_id, self.installation_id, self.provider_name
        )
        t = (topic or "").strip().lower()
        bundle: Dict[str, list[Dict[str, Any]]] = {
            "customers": [],
            "products": [],
            "product_variants": [],
            "inventory_levels": [],
            "orders": [],
            "order_line_items": [],
            "refunds": [],
        }

        if t in ("orders/create", "orders/updated"):
            o_gid = f"gid://shopify/Order/{payload.get('id')}"
            cust = payload.get("customer") or {}
            cust_gid = f"gid://shopify/Customer/{cust['id']}" if cust.get("id") else None
            if cust_gid:
                bundle["customers"].append(
                    {
                        "id": cust_gid,
                        "email": cust.get("email"),
                        "phone": cust.get("phone"),
                        "first_name": cust.get("first_name"),
                        "last_name": cust.get("last_name"),
                        "created_at": cust.get("created_at"),
                        "updated_at": cust.get("updated_at"),
                    }
                )
            bundle["orders"].append(
                {
                    "id": o_gid,
                    "order_number": str(payload.get("order_number") or payload.get("name") or payload.get("id")).lstrip("#"),
                    "customer_id": cust_gid,
                    "total_amount": float(payload.get("total_price") or 0.0),
                    "currency": payload.get("currency") or "USD",
                    "order_status": (payload.get("financial_status") or "open").lower(),
                    "fulfillment_status": (payload.get("fulfillment_status") or "unfulfilled").lower(),
                    "order_date": payload.get("created_at"),
                    "updated_at": payload.get("updated_at"),
                }
            )
            records = self.warehouse_manager.upsert_bundle(wh_path, bundle)
            self.warehouse_manager.snapshot_warehouse(self.tenant_id, self.installation_id, self.provider_name)
            return {"topic": t, "handled": True, "records_synced": records}

        if t in ("products/create", "products/update"):
            p_gid = f"gid://shopify/Product/{payload.get('id')}"
            bundle["products"].append(
                {
                    "id": p_gid,
                    "title": payload.get("title") or "Product",
                    "category": payload.get("product_type"),
                    "status": (payload.get("status") or "active").upper(),
                    "updated_at": payload.get("updated_at"),
                }
            )
            for v in payload.get("variants") or []:
                bundle["product_variants"].append(
                    {
                        "id": f"gid://shopify/ProductVariant/{v.get('id')}",
                        "product_id": p_gid,
                        "sku": v.get("sku"),
                        "title": v.get("title"),
                        "price": float(v.get("price") or 0.0),
                        "inventory_item_id": f"gid://shopify/InventoryItem/{v.get('inventory_item_id')}" if v.get("inventory_item_id") else None,
                    }
                )
            records = self.warehouse_manager.upsert_bundle(wh_path, bundle)
            self.warehouse_manager.snapshot_warehouse(self.tenant_id, self.installation_id, self.provider_name)
            return {"topic": t, "handled": True, "records_synced": records}

        if t == "inventory_levels/update":
            inv_item_id = payload.get("inventory_item_id")
            avail = int(payload.get("available") or 0)
            updated_at = payload.get("updated_at")
            if inv_item_id:
                import sqlite3
                from contextlib import closing
                with closing(sqlite3.connect(wh_path)) as conn:
                    row = conn.execute(
                        "SELECT id FROM product_variants WHERE inventory_item_id = ? OR inventory_item_id = ?",
                        (str(inv_item_id), f"gid://shopify/InventoryItem/{inv_item_id}"),
                    ).fetchone()
                    existing_lvl = None
                    if row:
                        existing_lvl = conn.execute(
                            "SELECT id FROM inventory_levels WHERE variant_id = ? LIMIT 1",
                            (row[0],),
                        ).fetchone()
                if row:
                    raw_inv_id = str(inv_item_id)
                    lvl_id = existing_lvl[0] if existing_lvl else (
                        raw_inv_id if raw_inv_id.startswith("gid://") else f"gid://shopify/InventoryLevel/{raw_inv_id}"
                    )
                    bundle["inventory_levels"].append(
                        {
                            "id": lvl_id,
                            "variant_id": row[0],
                            "location_name": str(payload.get("location_id") or "Default"),
                            "available": avail,
                            "updated_at": updated_at,
                        }
                    )
            records = self.warehouse_manager.upsert_bundle(wh_path, bundle)
            self.warehouse_manager.snapshot_warehouse(self.tenant_id, self.installation_id, self.provider_name)
            return {"topic": t, "handled": True, "records_synced": records}

        return {"topic": t, "handled": False, "records_synced": 0}

    def get_agent_tools(self) -> Dict[str, Callable[..., ToolResult]]:
        UNIFORM_LOOKUP_FAILURE = (
            "I couldn't verify an order with that order number and email or phone number. "
            "Please double-check your details and try again."
        )

        def _digits_only(val: Optional[str]) -> str:
            return re.sub(r"\D", "", val or "")

        def lookup_order(
            order_number: str,
            verifier: Optional[str] = None,
            verified_caller_phone: Optional[str] = None,
        ) -> ToolResult:
            if self.tenant_id is None or self.installation_id is None:
                return ToolResult(ok=False, message=UNIFORM_LOOKUP_FAILURE, error_code="verification_failed")

            norm_order = str(order_number or "").strip().lstrip("#")
            if not norm_order:
                return ToolResult(ok=False, message=UNIFORM_LOOKUP_FAILURE, error_code="verification_failed")

            wh_path = self.warehouse_manager.ensure_local_warehouse(
                self.tenant_id, self.installation_id, self.provider_name
            )
            import sqlite3
            from contextlib import closing

            with closing(sqlite3.connect(wh_path)) as conn:
                conn.row_factory = sqlite3.Row
                order_row = conn.execute(
                    """
                    SELECT o.id, o.order_number, o.order_status, o.fulfillment_status,
                           o.tracking_url, o.estimated_delivery,
                           c.email AS customer_email, c.phone AS customer_phone
                    FROM orders o
                    LEFT JOIN customers c ON o.customer_id = c.id
                    WHERE o.order_number = ?
                    LIMIT 1
                    """,
                    (norm_order,),
                ).fetchone()
                if not order_row:
                    return ToolResult(ok=False, message=UNIFORM_LOOKUP_FAILURE, error_code="verification_failed")

                cust_email = (order_row["customer_email"] or "").strip().lower()
                cust_phone_digits = _digits_only(order_row["customer_phone"])
                cust_last4 = cust_phone_digits[-4:] if len(cust_phone_digits) >= 4 else ""

                verified = False
                if verified_caller_phone:
                    caller_digits = _digits_only(verified_caller_phone)
                    if cust_phone_digits and caller_digits and caller_digits.endswith(cust_last4) and len(cust_last4) == 4:
                        verified = True
                if not verified and verifier:
                    v_clean = verifier.strip()
                    if "@" in v_clean:
                        if cust_email and v_clean.lower() == cust_email:
                            verified = True
                    else:
                        v_digits = _digits_only(v_clean)
                        if len(v_digits) >= 4 and cust_last4 and v_digits[-4:] == cust_last4:
                            verified = True

                if not verified:
                    return ToolResult(ok=False, message=UNIFORM_LOOKUP_FAILURE, error_code="verification_failed")

                items_rows = conn.execute(
                    "SELECT title, quantity FROM order_line_items WHERE order_id = ?",
                    (order_row["id"],),
                ).fetchall()

            items = [{"title": r["title"], "quantity": int(r["quantity"] or 1)} for r in items_rows]
            eta = order_row["estimated_delivery"]
            tracking = order_row["tracking_url"]
            status_str = order_row["order_status"] or "unknown"
            fulfillment_str = order_row["fulfillment_status"] or "unfulfilled"

            parts = [f"Order #{order_row['order_number']} is currently {status_str} ({fulfillment_str})."]
            if items:
                item_list = ", ".join(f"{it['quantity']}x {it['title']}" for it in items)
                parts.append(f"Items: {item_list}.")
            if eta:
                parts.append(f"Estimated delivery: {eta}.")
            if tracking:
                parts.append(f"Tracking: {tracking}")

            return ToolResult(
                ok=True,
                data={
                    "order_number": order_row["order_number"],
                    "order_status": status_str,
                    "fulfillment_status": fulfillment_str,
                    "estimated_delivery": eta,
                    "tracking_url": tracking,
                    "items": items,
                },
                message=" ".join(parts),
            )

        def check_product_stock(query: str) -> ToolResult:
            if self.tenant_id is None or self.installation_id is None:
                return ToolResult(ok=False, message="No product catalog is connected.", error_code="no_catalog")
            q_clean = (query or "").strip()
            if not q_clean:
                return ToolResult(ok=False, message="Please specify a product name to check stock.", error_code="empty_query")

            wh_path = self.warehouse_manager.ensure_local_warehouse(
                self.tenant_id, self.installation_id, self.provider_name
            )
            import sqlite3
            from contextlib import closing

            terms = [t for t in re.findall(r"[a-zA-Z0-9]+", q_clean.lower()) if len(t) >= 2]
            if not terms:
                terms = [q_clean.lower()]

            with closing(sqlite3.connect(wh_path)) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    """
                    SELECT p.title AS product_title,
                           pv.title AS variant_title,
                           pv.sku AS sku,
                           COALESCE(SUM(il.available), 0) AS available
                    FROM products p
                    JOIN product_variants pv ON pv.product_id = p.id
                    LEFT JOIN inventory_levels il ON il.variant_id = pv.id
                    GROUP BY p.id, pv.id
                    """
                ).fetchall()

            matches = []
            for r in rows:
                haystack = f"{r['product_title']} {r['variant_title'] or ''} {r['sku'] or ''}".lower()
                if all(t in haystack for t in terms) or q_clean.lower() in haystack:
                    avail = int(r["available"] or 0)
                    matches.append(
                        {
                            "product_title": r["product_title"],
                            "variant_title": r["variant_title"],
                            "sku": r["sku"],
                            "available": avail,
                            "in_stock": avail > 0,
                        }
                    )

            if not matches:
                return ToolResult(
                    ok=False,
                    data={"matches": []},
                    message=f"I couldn't find any products matching '{q_clean}'.",
                    error_code="not_found",
                )

            summary = "; ".join(
                f"{m['product_title']} ({m['variant_title'] or 'Default'}): "
                f"{'In stock (' + str(m['available']) + ' available)' if m['in_stock'] else 'Out of stock'}"
                for m in matches[:5]
            )
            return ToolResult(ok=True, data={"matches": matches}, message=summary)

        return {"lookup_order": lookup_order, "check_product_stock": check_product_stock}

    @classmethod
    def static_action_specs(cls) -> list[ActionSpec]:
        return [
            ActionSpec(
                name="initiate_shopify_return",
                description="Initiate a Shopify order return (auto under $50, HITL approval at/above $50).",
                input_schema={
                    "type": "object",
                    "required": ["order_number", "amount_usd"],
                    "properties": {
                        "order_number": {"type": "string"},
                        "amount_usd": {"type": "number"},
                        "reason": {"type": "string"},
                    },
                },
                requires_approval=True,
                max_auto_amount_usd=50.0,
                category="write",
            )
        ]

    def list_action_specs(self) -> list[ActionSpec]:
        return self.static_action_specs()

    def execute_action(
        self,
        action_name: str,
        arguments: Dict[str, Any],
        *,
        idempotency_key: str,
        action_transport: Optional[Callable[[str, Dict[str, Any]], Dict[str, Any]]] = None,
        **kwargs: Any,
    ) -> ActionExecutionOutcome:
        if action_name != "initiate_shopify_return":
            return ActionExecutionOutcome(
                ok=False,
                action_name=action_name,
                idempotency_key=idempotency_key,
                status="failed",
                error_code="unsupported_action",
                message=f"Unsupported Shopify action: '{action_name}'.",
            )
        order_number = str(arguments.get("order_number") or "").lstrip("#")
        amount_usd = float(arguments.get("amount_usd") or 0.0)
        reason = str(arguments.get("reason") or "customer_request")
        payload = {
            "order_number": order_number,
            "amount_usd": amount_usd,
            "reason": reason,
            "idempotency_key": idempotency_key,
        }
        if action_transport is not None:
            resp = action_transport(action_name, payload)
        else:
            return ActionExecutionOutcome(
                ok=False,
                action_name=action_name,
                idempotency_key=idempotency_key,
                status="failed",
                error_code="not_configured",
                message="Shopify Admin return transport is not configured; refusing to fabricate a return.",
            )
        ref = str(resp.get("return_id") or f"RET-{order_number}")
        return ActionExecutionOutcome(
            ok=True,
            action_name=action_name,
            idempotency_key=idempotency_key,
            status="executed",
            external_reference=ref,
            data={"return_id": ref, "order_number": order_number, "amount_usd": amount_usd, "reason": reason},
            message=f"Initiated Shopify return {ref} for order #{order_number} (${amount_usd:.2f}).",
        )

    def health_check(self) -> Dict[str, Any]:
        return {"provider": self.provider_name, "shop_domain": self.shop_domain, "configured": bool(self.access_token)}


default_registry.register("shopify", ShopifyConnector)


def sync_connector_installation(
    db: Session,
    installation_id: int,
    *,
    sync_type: str = "incremental",
    override_bundle: Optional[Dict[str, list[Dict[str, Any]]]] = None,
    graphql_transport: Optional[Callable[[str, str, Dict[str, Any]], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Execute an initial or incremental connector sync and persist ConnectorSyncRun."""
    inst = db.query(models.ConnectorInstallation).filter(models.ConnectorInstallation.id == installation_id).first()
    if inst is None:
        return {"status": "failed", "error": "Installation not found", "records_synced": 0}

    tenant = db.query(models.Tenant).filter(models.Tenant.id == inst.tenant_id).first()
    if tenant is not None and tenant.status == "suspended":
        run = models.ConnectorSyncRun(
            installation_id=inst.id,
            tenant_id=inst.tenant_id,
            sync_type=sync_type,
            status="skipped",
            records_synced=0,
            error_detail="Tenant suspended",
            finished_at=datetime.now(timezone.utc),
        )
        db.add(run)
        db.commit()
        return {"status": "skipped", "run_id": run.id, "records_synced": 0}

    if not is_shopify_enabled() or inst.status != "active":
        run = models.ConnectorSyncRun(
            installation_id=inst.id,
            tenant_id=inst.tenant_id,
            sync_type=sync_type,
            status="skipped",
            records_synced=0,
            error_detail="Connector disabled or inactive",
            finished_at=datetime.now(timezone.utc),
        )
        db.add(run)
        db.commit()
        return {"status": "skipped", "run_id": run.id, "records_synced": 0}

    run = models.ConnectorSyncRun(
        installation_id=inst.id,
        tenant_id=inst.tenant_id,
        sync_type=sync_type,
        status="running",
        records_synced=0,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    access_token = None
    if inst.encrypted_credentials:
        try:
            access_token = json.loads(decrypt_secret(inst.encrypted_credentials)).get("access_token")
        except Exception:
            access_token = None

    transport = graphql_transport
    if transport is None and override_bundle is None and os.getenv("SHOPIFY_FIXTURE_MODE", "").strip().lower() in ("1", "true", "yes"):
        transport = NorthStarFixtureTransport()

    connector = ShopifyConnector(
        shop_domain=inst.external_account_id,
        access_token=access_token,
        graphql_transport=transport,
        tenant_id=inst.tenant_id,
        installation_id=inst.id,
    )

    try:
        if sync_type == "initial":
            res = connector.sync_initial(override_bundle=override_bundle)
        else:
            res = connector.sync_incremental(cursor=inst.cursor_json, override_bundle=override_bundle)

        now_ts = datetime.now(timezone.utc)
        inst.cursor_json = res.cursor or inst.cursor_json
        inst.last_sync_at = now_ts
        run.status = "succeeded"
        run.records_synced = res.records_synced
        run.finished_at = now_ts
        db.commit()

        connector.warehouse_manager.register_database_connection(
            db,
            tenant_id=inst.tenant_id,
            installation=inst,
            shop_domain=inst.external_account_id,
        )
        return {"status": "succeeded", "run_id": run.id, "records_synced": res.records_synced}
    except Exception as exc:
        run.status = "failed"
        run.error_detail = str(exc)[:500]
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        return {"status": "failed", "run_id": run.id, "records_synced": 0, "error": run.error_detail}
