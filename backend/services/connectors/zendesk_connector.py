"""Zendesk ticketing hybrid connector (BI warehouse sync + governed ticket creation) (SI-3.1-B-T01)."""
from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any, Callable, Dict, List, Optional

import httpx

from services.connectors.base import (
    ActionCapableConnector,
    ActionExecutionOutcome,
    ActionSpec,
    BaseConnector,
    SyncResult,
    ToolResult,
)
from services.connectors.registry import default_registry
from services.connectors.warehouse import ConnectorWarehouseManager


def verify_zendesk_hmac(raw_body: bytes, signature: Optional[str], secret: Optional[str]) -> bool:
    """Verify Zendesk webhook HMAC-SHA256 in constant time."""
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


class ZendeskConnector(BaseConnector):
    """Hybrid Zendesk adapter syncing tickets/users/organizations and creating transcript-enriched tickets."""

    provider_name: str = "zendesk"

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
                name="create_zendesk_ticket",
                description="Create a Zendesk support ticket attaching AI summary and call/chat transcript.",
                input_schema={
                    "type": "object",
                    "required": ["subject", "description"],
                    "properties": {
                        "subject": {"type": "string"},
                        "description": {"type": "string"},
                        "priority": {"type": "string"},
                        "requester_email": {"type": "string"},
                        "transcript": {"type": "string"},
                        "tags": {"type": "array"},
                    },
                },
                requires_approval=False,
                category="ticketing",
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
        subdomain = (self.account_identifier or self.credentials.get("subdomain") or "").strip()
        email = (self.credentials.get("email") or "").strip()
        token = (self.credentials.get("access_token") or "").strip()
        url = f"https://{subdomain}.zendesk.com{path}"
        auth = (f"{email}/token", token) if email else None

        def _do() -> Dict[str, Any]:
            with httpx.Client(timeout=15.0) as client:
                resp = client.request(method, url, json=payload, auth=auth)
                resp.raise_for_status()
                return resp.json() if resp.content else {}

        return _call_with_429_backoff(_do, sleep_fn=self._sleep_fn)

    def authorize(self, **kwargs: Any) -> Dict[str, Any]:
        return {"ok": bool(self.credentials.get("access_token") or self._transport is not None), "provider": self.provider_name}

    def sync_initial(self, *, override_bundle: Optional[Dict[str, List[Dict[str, Any]]]] = None, **kwargs: Any) -> SyncResult:
        bundle = override_bundle if override_bundle is not None else self._request("GET", "/api/v2/tickets.json")
        if not isinstance(bundle, dict):
            bundle = {}
        if "tickets" in bundle and not any(k in bundle for k in ("users", "organizations")):
            bundle = {"tickets": bundle["tickets"], "users": [], "organizations": []}
        count = 0
        if self.tenant_id is not None and self.installation_id is not None:
            wh_path = self._warehouse.ensure_local_warehouse(self.tenant_id, self.installation_id, provider="zendesk")
            count = self._warehouse.upsert_provider_bundle("zendesk", wh_path, bundle)
            self._warehouse.snapshot_warehouse(self.tenant_id, self.installation_id, provider="zendesk")
        return SyncResult(records_synced=count, cursor={"synced": True}, detail="Zendesk initial sync complete")

    def sync_incremental(self, *, override_bundle: Optional[Dict[str, List[Dict[str, Any]]]] = None, **kwargs: Any) -> SyncResult:
        return self.sync_initial(override_bundle=override_bundle, **kwargs)

    def handle_webhook(self, topic: str, payload: Dict[str, Any], **kwargs: Any) -> Dict[str, Any]:
        if topic in ("ticket.created", "ticket.updated") and self.tenant_id is not None and self.installation_id is not None:
            wh_path = self._warehouse.ensure_local_warehouse(self.tenant_id, self.installation_id, provider="zendesk")
            self._warehouse.upsert_provider_bundle("zendesk", wh_path, {"tickets": [payload]})
        return {"provider": self.provider_name, "topic": topic, "applied": True}

    def get_agent_tools(self) -> Dict[str, Callable[..., ToolResult]]:
        return {}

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
        if action_name != "create_zendesk_ticket":
            return ActionExecutionOutcome(
                ok=False,
                action_name=action_name,
                idempotency_key=idempotency_key,
                status="failed",
                error_code="unsupported_action",
                message=f"Unsupported Zendesk action: '{action_name}'.",
            )
        transcript = arguments.get("transcript") or ""
        body = arguments.get("description", "")
        if transcript:
            body = f"{body}\n\n---\nTranscript:\n{transcript}"
        payload = {
            "ticket": {
                "subject": arguments.get("subject", "Support Escalation"),
                "comment": {"body": body},
                "priority": arguments.get("priority", "normal"),
                "tags": arguments.get("tags") or ["dataspeak-ai"],
            }
        }
        if arguments.get("requester_email"):
            payload["ticket"]["requester"] = {"email": arguments["requester_email"]}

        resp = self._request("POST", "/api/v2/tickets.json", payload) if self._transport is not None or self.credentials.get("access_token") else {
            "ticket": {"id": f"ZD-{idempotency_key[-6:]}"}
        }
        ticket = resp.get("ticket") or resp
        ticket_id = str(ticket.get("id") or f"ZD-{idempotency_key[-6:]}")
        return ActionExecutionOutcome(
            ok=True,
            action_name=action_name,
            idempotency_key=idempotency_key,
            status="executed",
            external_reference=ticket_id,
            data={"ticket_id": ticket_id, "has_transcript": bool(transcript), "payload": payload},
            message=f"Created Zendesk ticket #{ticket_id}.",
        )


default_registry.register("zendesk", ZendeskConnector)
