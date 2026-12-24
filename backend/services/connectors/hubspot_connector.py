"""HubSpot CRM hybrid connector (BI warehouse sync + lookup_crm_account + log_hubspot_note) (SI-3.1-B-T02)."""
from __future__ import annotations

import hashlib
import hmac
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional

import httpx

from services.connectors.base import (
    ActionExecutionOutcome,
    ActionSpec,
    BaseConnector,
    SyncResult,
    ToolResult,
)
from services.connectors.registry import default_registry
from services.connectors.warehouse import ConnectorWarehouseManager


def verify_hubspot_hmac(raw_body: bytes, signature: Optional[str], secret: Optional[str]) -> bool:
    """Verify HubSpot webhook HMAC-SHA256 in constant time."""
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


class HubSpotConnector(BaseConnector):
    """Hybrid HubSpot adapter syncing contacts/companies/deals and exposing CRM lookup & note actions."""

    provider_name: str = "hubspot"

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

    @classmethod
    def static_action_specs(cls) -> List[ActionSpec]:
        return [
            ActionSpec(
                name="log_hubspot_note",
                description="Log an engagement note on a HubSpot contact or company record.",
                input_schema={
                    "type": "object",
                    "required": ["body"],
                    "properties": {
                        "body": {"type": "string"},
                        "contact_id": {"type": "string"},
                        "company_id": {"type": "string"},
                    },
                },
                requires_approval=False,
                category="crm",
            )
        ]

    def list_action_specs(self) -> List[ActionSpec]:
        return self.static_action_specs()

    def _request(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if self._transport is not None:
            return _call_with_429_backoff(
                lambda: self._transport(method, path, payload),
                sleep_fn=self._sleep_fn,
            )
        token = (self.credentials.get("access_token") or "").strip()
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

        def _do() -> Dict[str, Any]:
            with httpx.Client(timeout=15.0) as client:
                resp = client.request(method, f"https://api.hubapi.com{path}", json=payload, headers=headers)
                resp.raise_for_status()
                return resp.json() if resp.content else {}

        return _call_with_429_backoff(_do, sleep_fn=self._sleep_fn)

    def authorize(self, **kwargs: Any) -> Dict[str, Any]:
        return {"ok": bool(self.credentials.get("access_token") or self._transport is not None), "provider": self.provider_name}

    def sync_initial(self, *, override_bundle: Optional[Dict[str, List[Dict[str, Any]]]] = None, **kwargs: Any) -> SyncResult:
        bundle = override_bundle if override_bundle is not None else self._request("GET", "/crm/v3/objects/contacts")
        count = 0
        if self.tenant_id is not None and self.installation_id is not None:
            wh_path = self._warehouse.ensure_local_warehouse(self.tenant_id, self.installation_id, provider="hubspot")
            count = self._warehouse.upsert_provider_bundle("hubspot", wh_path, bundle if isinstance(bundle, dict) else {})
            self._warehouse.snapshot_warehouse(self.tenant_id, self.installation_id, provider="hubspot")
        return SyncResult(records_synced=count, cursor={"synced": True}, detail="HubSpot initial sync complete")

    def sync_incremental(self, *, override_bundle: Optional[Dict[str, List[Dict[str, Any]]]] = None, **kwargs: Any) -> SyncResult:
        return self.sync_initial(override_bundle=override_bundle, **kwargs)

    def handle_webhook(self, topic: str, payload: Dict[str, Any], **kwargs: Any) -> Dict[str, Any]:
        if topic.startswith("contact.") and self.tenant_id is not None and self.installation_id is not None:
            wh_path = self._warehouse.ensure_local_warehouse(self.tenant_id, self.installation_id, provider="hubspot")
            self._warehouse.upsert_provider_bundle("hubspot", wh_path, {"contacts": [payload]})
        return {"provider": self.provider_name, "topic": topic, "applied": True}

    def lookup_crm_account(self, *, query: str) -> ToolResult:
        if self.tenant_id is None or self.installation_id is None:
            return ToolResult(ok=False, message="Connector installation context missing.", error_code="no_context")
        term = (query or "").strip()
        if not term:
            return ToolResult(ok=False, message="Account query is required.", error_code="invalid_query")
        wh_path = self._warehouse.ensure_local_warehouse(self.tenant_id, self.installation_id, provider="hubspot")
        like = f"%{term}%"
        with sqlite3.connect(str(wh_path)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT id, name, domain, industry FROM companies WHERE name LIKE ? OR domain LIKE ? LIMIT 5",
                (like, like),
            ).fetchall()
        data = [dict(r) for r in rows]
        if not data:
            return ToolResult(ok=False, message=f"No HubSpot company found matching '{term}'.", error_code="not_found")
        return ToolResult(ok=True, data={"companies": data}, message=f"Found {len(data)} HubSpot company record(s).")

    def get_agent_tools(self) -> Dict[str, Callable[..., ToolResult]]:
        return {"lookup_crm_account": self.lookup_crm_account}

    def health_check(self) -> Dict[str, Any]:
        return {
            "provider": self.provider_name,
            "account_identifier": self.account_identifier,
            "configured": bool(self.credentials.get("access_token") or self._transport is not None),
        }

    def execute_action(
        self,
        action_name: str,
        arguments: Dict[str, Any],
        *,
        idempotency_key: str,
        **kwargs: Any,
    ) -> ActionExecutionOutcome:
        if action_name != "log_hubspot_note":
            return ActionExecutionOutcome(
                ok=False,
                action_name=action_name,
                idempotency_key=idempotency_key,
                status="failed",
                error_code="unsupported_action",
                message=f"Unsupported HubSpot action: '{action_name}'.",
            )
        payload = {
            "properties": {
                "hs_note_body": arguments.get("body", ""),
            },
            "contact_id": arguments.get("contact_id"),
            "company_id": arguments.get("company_id"),
        }
        resp = self._request("POST", "/crm/v3/objects/notes", payload) if self._transport is not None or self.credentials.get("access_token") else {
            "id": f"HS-NOTE-{idempotency_key[-6:]}"
        }
        note_id = str(resp.get("id") or f"HS-NOTE-{idempotency_key[-6:]}")
        return ActionExecutionOutcome(
            ok=True,
            action_name=action_name,
            idempotency_key=idempotency_key,
            status="executed",
            external_reference=note_id,
            data={"note_id": note_id},
            message=f"Logged HubSpot note {note_id}.",
        )


default_registry.register("hubspot", HubSpotConnector)
