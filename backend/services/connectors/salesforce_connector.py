"""Salesforce CRM hybrid connector (BI warehouse sync + read-only lookup_crm_account) (SI-3.1-B-T02)."""
from __future__ import annotations

import hashlib
import hmac
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional

import httpx

from services.connectors.base import BaseConnector, SyncResult, ToolResult
from services.connectors.registry import default_registry
from services.connectors.warehouse import ConnectorWarehouseManager


def verify_salesforce_hmac(raw_body: bytes, signature: Optional[str], secret: Optional[str]) -> bool:
    """Verify Salesforce webhook HMAC-SHA256 in constant time."""
    if not signature or not secret:
        return False
    cleaned = signature.strip()
    if cleaned.startswith("sha256="):
        cleaned = cleaned[7:]
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, cleaned.lower())


def _call_with_429_backoff(
    fn: Callable[[], Dict[str, Any]],
    *,
    max_attempts: int = 3,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Dict[str, Any]:
    last_exc: Optional[Exception] = None
    for attempt in range(max_attempts):
        try:
            return fn()
        except httpx.HTTPStatusError as exc:
            last_exc = exc
            if exc.response is not None and exc.response.status_code == 429 and attempt < max_attempts - 1:
                retry_after = exc.response.headers.get("Retry-After", "1")
                try:
                    delay = max(0.0, min(float(retry_after), 30.0))
                except ValueError:
                    delay = 1.0
                sleep_fn(delay)
                continue
            raise
    assert last_exc is not None
    raise last_exc


class SalesforceConnector(BaseConnector):
    """Hybrid Salesforce adapter syncing accounts/contacts/opportunities/cases and exposing account lookup."""

    provider_name: str = "salesforce"

    def __init__(
        self,
        *,
        tenant_id: Optional[int] = None,
        installation_id: Optional[int] = None,
        account_identifier: str = "",
        credentials: Optional[Dict[str, Any]] = None,
        transport: Optional[Callable[[str, str, Optional[Dict[str, Any]]], Dict[str, Any]]] = None,
        warehouse: Optional[ConnectorWarehouseManager] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.tenant_id = tenant_id
        self.installation_id = installation_id
        self.account_identifier = account_identifier
        self.credentials = credentials or {}
        self._transport = transport
        self._warehouse = warehouse or ConnectorWarehouseManager()
        self._sleep_fn = sleep_fn

    def _request(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if self._transport is not None:
            return _call_with_429_backoff(
                lambda: self._transport(method, path, payload),
                sleep_fn=self._sleep_fn,
            )
        base_url = (self.credentials.get("instance_url") or f"https://{self.account_identifier}").rstrip("/")
        token = (self.credentials.get("access_token") or "").strip()
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

        def _do() -> Dict[str, Any]:
            with httpx.Client(timeout=15.0) as client:
                resp = client.request(method, f"{base_url}{path}", json=payload, headers=headers)
                resp.raise_for_status()
                return resp.json() if resp.content else {}

        return _call_with_429_backoff(_do, sleep_fn=self._sleep_fn)

    def authorize(self, **kwargs: Any) -> Dict[str, Any]:
        return {"ok": bool(self.credentials.get("access_token") or self._transport is not None), "provider": self.provider_name}

    def sync_initial(self, *, override_bundle: Optional[Dict[str, List[Dict[str, Any]]]] = None, **kwargs: Any) -> SyncResult:
        bundle = override_bundle if override_bundle is not None else self._request("GET", "/services/data/v59.0/sobjects/Account")
        count = 0
        if self.tenant_id is not None and self.installation_id is not None:
            wh_path = self._warehouse.ensure_local_warehouse(self.tenant_id, self.installation_id, provider="salesforce")
            count = self._warehouse.upsert_provider_bundle("salesforce", wh_path, bundle if isinstance(bundle, dict) else {})
            self._warehouse.snapshot_warehouse(self.tenant_id, self.installation_id, provider="salesforce")
        return SyncResult(records_synced=count, cursor={"synced": True}, detail="Salesforce initial sync complete")

    def sync_incremental(self, *, override_bundle: Optional[Dict[str, List[Dict[str, Any]]]] = None, **kwargs: Any) -> SyncResult:
        return self.sync_initial(override_bundle=override_bundle, **kwargs)

    def handle_webhook(self, topic: str, payload: Dict[str, Any], **kwargs: Any) -> Dict[str, Any]:
        if topic in ("account.updated", "account.created") and self.tenant_id is not None and self.installation_id is not None:
            wh_path = self._warehouse.ensure_local_warehouse(self.tenant_id, self.installation_id, provider="salesforce")
            self._warehouse.upsert_provider_bundle("salesforce", wh_path, {"accounts": [payload]})
        return {"provider": self.provider_name, "topic": topic, "applied": True}

    def lookup_crm_account(self, *, query: str) -> ToolResult:
        if self.tenant_id is None or self.installation_id is None:
            return ToolResult(ok=False, message="Connector installation context missing.", error_code="no_context")
        term = (query or "").strip()
        if not term:
            return ToolResult(ok=False, message="Account query is required.", error_code="invalid_query")
        wh_path = self._warehouse.ensure_local_warehouse(self.tenant_id, self.installation_id, provider="salesforce")
        like = f"%{term}%"
        with sqlite3.connect(str(wh_path)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT id, name, domain, industry, annual_revenue FROM accounts WHERE name LIKE ? OR domain LIKE ? LIMIT 5",
                (like, like),
            ).fetchall()
        data = [dict(r) for r in rows]
        if not data:
            return ToolResult(ok=False, message=f"No Salesforce account found matching '{term}'.", error_code="not_found")
        return ToolResult(ok=True, data={"accounts": data}, message=f"Found {len(data)} Salesforce account record(s).")

    def get_agent_tools(self) -> Dict[str, Callable[..., ToolResult]]:
        return {"lookup_crm_account": self.lookup_crm_account}

    def health_check(self) -> Dict[str, Any]:
        return {
            "provider": self.provider_name,
            "account_identifier": self.account_identifier,
            "configured": bool(self.credentials.get("access_token") or self._transport is not None),
        }


default_registry.register("salesforce", SalesforceConnector)
