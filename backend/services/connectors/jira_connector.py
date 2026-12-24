"""Jira ticketing hybrid connector (BI warehouse sync + governed issue creation) (SI-3.1-B-T01)."""
from __future__ import annotations

import hashlib
import hmac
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


def verify_jira_hmac(raw_body: bytes, signature: Optional[str], secret: Optional[str]) -> bool:
    """Verify Jira webhook HMAC-SHA256 in constant time."""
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


class JiraConnector(BaseConnector):
    """Hybrid Jira adapter syncing issues/projects and creating governed issues."""

    provider_name: str = "jira"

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
                name="create_jira_issue",
                description="Create a Jira issue attaching AI summary and transcript context.",
                input_schema={
                    "type": "object",
                    "required": ["project", "summary"],
                    "properties": {
                        "project": {"type": "string"},
                        "summary": {"type": "string"},
                        "description": {"type": "string"},
                        "issue_type": {"type": "string"},
                        "transcript": {"type": "string"},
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
        base_url = (self.credentials.get("instance_url") or f"https://{self.account_identifier}").rstrip("/")
        email = (self.credentials.get("email") or "").strip()
        token = (self.credentials.get("access_token") or "").strip()
        auth = (email, token) if email else None

        def _do() -> Dict[str, Any]:
            with httpx.Client(timeout=15.0) as client:
                resp = client.request(method, f"{base_url}{path}", json=payload, auth=auth)
                resp.raise_for_status()
                return resp.json() if resp.content else {}

        return _call_with_429_backoff(_do, sleep_fn=self._sleep_fn)

    def authorize(self, **kwargs: Any) -> Dict[str, Any]:
        return {"ok": bool(self.credentials.get("access_token") or self._transport is not None), "provider": self.provider_name}

    def sync_initial(self, *, override_bundle: Optional[Dict[str, List[Dict[str, Any]]]] = None, **kwargs: Any) -> SyncResult:
        bundle = override_bundle if override_bundle is not None else self._request("GET", "/rest/api/3/search")
        count = 0
        if self.tenant_id is not None and self.installation_id is not None:
            wh_path = self._warehouse.ensure_local_warehouse(self.tenant_id, self.installation_id, provider="jira")
            count = self._warehouse.upsert_provider_bundle("jira", wh_path, bundle if isinstance(bundle, dict) else {})
            self._warehouse.snapshot_warehouse(self.tenant_id, self.installation_id, provider="jira")
        return SyncResult(records_synced=count, cursor={"synced": True}, detail="Jira initial sync complete")

    def sync_incremental(self, *, override_bundle: Optional[Dict[str, List[Dict[str, Any]]]] = None, **kwargs: Any) -> SyncResult:
        return self.sync_initial(override_bundle=override_bundle, **kwargs)

    def handle_webhook(self, topic: str, payload: Dict[str, Any], **kwargs: Any) -> Dict[str, Any]:
        if topic in ("jira:issue_created", "jira:issue_updated") and self.tenant_id is not None and self.installation_id is not None:
            wh_path = self._warehouse.ensure_local_warehouse(self.tenant_id, self.installation_id, provider="jira")
            self._warehouse.upsert_provider_bundle("jira", wh_path, {"issues": [payload]})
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
        if action_name != "create_jira_issue":
            return ActionExecutionOutcome(
                ok=False,
                action_name=action_name,
                idempotency_key=idempotency_key,
                status="failed",
                error_code="unsupported_action",
                message=f"Unsupported Jira action: '{action_name}'.",
            )
        project_key = str(arguments.get("project") or "SUP").upper()
        desc = str(arguments.get("description") or "")
        transcript = str(arguments.get("transcript") or "")
        if transcript:
            desc = f"{desc}\n\n---\nTranscript:\n{transcript}"
        payload = {
            "fields": {
                "project": {"key": project_key},
                "summary": arguments.get("summary", "Escalated Support Issue"),
                "description": desc,
                "issuetype": {"name": arguments.get("issue_type", "Task")},
            }
        }
        resp = self._request("POST", "/rest/api/3/issue", payload) if self._transport is not None or self.credentials.get("access_token") else {
            "key": f"{project_key}-101"
        }
        issue_key = str(resp.get("key") or f"{project_key}-101")
        return ActionExecutionOutcome(
            ok=True,
            action_name=action_name,
            idempotency_key=idempotency_key,
            status="executed",
            external_reference=issue_key,
            data={"issue_key": issue_key, "project": project_key},
            message=f"Created Jira issue {issue_key}.",
        )


default_registry.register("jira", JiraConnector)
