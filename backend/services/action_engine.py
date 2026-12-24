"""Governed Action Engine with idempotency, policy checks, HITL approvals, and Option A thread notifications (SI-3)."""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from services.audit_service import record_audit_event
from services.connectors.base import ActionCapableConnector, ActionExecutionOutcome, ActionSpec
from services.connectors.registry import default_registry
from services.crypto_service import decrypt_secret
from services.oidc_service import validate_fetch_url
from services.pii_service import mask_pii_text

_READONLY_BI_MARKERS = ("internal_bi_db", "bi_warehouse", "analytics_db")
_SQL_WRITE_ACTION_RE = re.compile(
    r"^(drop_|delete_table|alter_|truncate_|insert_sql|update_sql|execute_ddl)",
    re.IGNORECASE,
)

_resolution_hooks: List[Callable[[Dict[str, Any]], None]] = []


class ActionEngineError(Exception):
    """Structured error raised by GovernedActionEngine and mapped to HTTP status codes."""

    def __init__(self, status_code: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail


def is_governed_actions_enabled() -> bool:
    return os.getenv("GOVERNED_ACTIONS_ENABLED", "true").strip().lower() not in ("0", "false", "no", "off")


def register_resolution_hook(hook: Callable[[Dict[str, Any]], None]) -> None:
    """Register an in-process callback invoked after an approval is executed or rejected (used by SI-4)."""
    if hook not in _resolution_hooks:
        _resolution_hooks.append(hook)


def clear_resolution_hooks() -> None:
    _resolution_hooks.clear()


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _canonical_payload_hash(
    arguments: Dict[str, Any],
    *,
    action_name: str = "",
    provider: str = "",
    installation_id: Optional[int] = None,
) -> str:
    canonical = json.dumps(
        {
            "action_name": action_name,
            "provider": provider,
            "installation_id": installation_id,
            "arguments": arguments,
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def sign_webhook_payload(raw_body: bytes, secret: str) -> str:
    """Return X-DataSpeak-Signature-256 header value (sha256=<hex>)."""
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _default_webhook_transport(url: str, raw_body: bytes, headers: Dict[str, str]) -> Dict[str, Any]:
    with httpx.Client(timeout=10.0) as client:
        resp = client.post(url, content=raw_body, headers=headers)
        resp.raise_for_status()
        try:
            return resp.json() if resp.content else {"status_code": resp.status_code}
        except ValueError:
            return {"status_code": resp.status_code, "text": resp.text[:500]}


def get_builtin_action_specs() -> List[Dict[str, Any]]:
    """Return built-in governed webhook action specs (e.g. MedVista clinic reschedule)."""
    schema = {
        "type": "object",
        "required": ["appointment_id", "new_slot"],
        "properties": {
            "appointment_id": {"type": "string"},
            "new_slot": {"type": "string"},
            "patient_note": {"type": "string"},
        },
    }
    return [
        {
            "provider": "webhook",
            "spec": ActionSpec(
                name="reschedule_appointment",
                description="Send an HMAC-signed appointment reschedule webhook to the configured clinic endpoint.",
                input_schema=schema,
                requires_approval=True,
                category="webhook",
            ),
        },
        {
            "provider": "webhook",
            "spec": ActionSpec(
                name="reschedule_appointment_webhook",
                description="Alias for reschedule_appointment signed webhook action.",
                input_schema=schema,
                requires_approval=True,
                category="webhook",
            ),
        },
    ]


def list_all_action_specs() -> List[Dict[str, Any]]:
    """Collect declarative action specs from registered ActionCapableConnectors and built-ins."""
    # Ensure all built-in connector modules are imported in a fresh process
    try:
        from services.connectors import (  # noqa: F401
            hubspot_connector,
            jira_connector,
            salesforce_connector,
            shopify_connector,
            zendesk_connector,
        )
    except Exception:
        pass

    items: List[Dict[str, Any]] = []
    seen = set()

    for provider in default_registry.list_providers():
        cls = default_registry.get(provider)
        if not issubclass(cls, ActionCapableConnector):
            continue
        specs: List[ActionSpec] = []
        if hasattr(cls, "static_action_specs"):
            specs = cls.static_action_specs()
        else:
            try:
                instance = cls()
                specs = instance.list_action_specs()
            except TypeError:
                continue
        for sp in specs:
            if sp.name in seen:
                continue
            seen.add(sp.name)
            items.append(
                {
                    "name": sp.name,
                    "provider": provider,
                    "description": sp.description,
                    "input_schema": sp.input_schema,
                    "requires_approval": sp.requires_approval,
                    "max_auto_amount_usd": sp.max_auto_amount_usd,
                    "category": sp.category,
                }
            )

    for entry in get_builtin_action_specs():
        sp = entry["spec"]
        if sp.name in seen:
            continue
        seen.add(sp.name)
        items.append(
            {
                "name": sp.name,
                "provider": entry["provider"],
                "description": sp.description,
                "input_schema": sp.input_schema,
                "requires_approval": sp.requires_approval,
                "max_auto_amount_usd": sp.max_auto_amount_usd,
                "category": sp.category,
            }
        )
    return items


def validate_arguments_strict(arguments: Any, schema: Dict[str, Any]) -> None:
    """Strict JSON-Schema subset validator rejecting bool-as-number and string-as-number coercion."""
    if not isinstance(arguments, dict):
        raise ActionEngineError(422, "schema_invalid", "Action arguments must be a JSON object.")

    required = schema.get("required") or []
    for field_name in required:
        if field_name not in arguments or arguments[field_name] is None:
            raise ActionEngineError(422, "schema_invalid", f"Missing required field '{field_name}'.")

    properties = schema.get("properties") or {}
    for key, prop in properties.items():
        if key not in arguments or arguments[key] is None:
            continue
        val = arguments[key]
        expected_type = prop.get("type")
        if expected_type == "string":
            if not isinstance(val, str):
                raise ActionEngineError(422, "schema_invalid", f"Field '{key}' must be a string.")
            if key in required and not val.strip():
                raise ActionEngineError(422, "schema_invalid", f"Required field '{key}' cannot be blank.")
        elif expected_type == "number":
            # Reject bool explicitly because bool is a subclass of int in Python
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ActionEngineError(422, "schema_invalid", f"Field '{key}' must be a number.")
            if not math.isfinite(float(val)):
                raise ActionEngineError(422, "schema_invalid", f"Field '{key}' must be a finite number.")
            if key == "amount_usd" and float(val) < 0:
                raise ActionEngineError(422, "schema_invalid", "Field 'amount_usd' must be non-negative.")
        elif expected_type == "integer":
            if isinstance(val, bool) or not isinstance(val, int):
                raise ActionEngineError(422, "schema_invalid", f"Field '{key}' must be an integer.")
        elif expected_type == "boolean":
            if not isinstance(val, bool):
                raise ActionEngineError(422, "schema_invalid", f"Field '{key}' must be a boolean.")
        elif expected_type == "array":
            if not isinstance(val, list):
                raise ActionEngineError(422, "schema_invalid", f"Field '{key}' must be an array.")
        elif expected_type == "object":
            if not isinstance(val, dict):
                raise ActionEngineError(422, "schema_invalid", f"Field '{key}' must be an object.")


def _extract_amount_usd(arguments: Dict[str, Any]) -> Optional[float]:
    raw = arguments.get("amount_usd")
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    return None


def _build_default_connector(inst: models.ConnectorInstallation, db: Session) -> Any:
    cls = default_registry.get(inst.provider)
    if inst.provider == "shopify":
        token = decrypt_secret(inst.encrypted_credentials) if inst.encrypted_credentials else None
        return cls(
            shop_domain=inst.external_account_id or "",
            access_token=token,
            tenant_id=inst.tenant_id,
            installation_id=inst.id,
        )
    raw_creds: Dict[str, Any] = {}
    if inst.encrypted_credentials:
        decrypted = decrypt_secret(inst.encrypted_credentials)
        raw_creds = json.loads(decrypted) if decrypted.strip().startswith("{") else {"access_token": decrypted}
    return cls(
        tenant_id=inst.tenant_id,
        installation_id=inst.id,
        account_identifier=inst.external_account_id or "",
        credentials=raw_creds,
    )


class GovernedActionEngine:
    """Single mandatory choke point governing mutating third-party connector & webhook actions."""

    def __init__(
        self,
        *,
        webhook_transport: Optional[Callable[[str, bytes, Dict[str, str]], Dict[str, Any]]] = None,
        connector_factory: Optional[Callable[[models.ConnectorInstallation, Session], Any]] = None,
    ) -> None:
        self._webhook_transport = webhook_transport or _default_webhook_transport
        self._connector_factory = connector_factory or _build_default_connector
        self._extra_specs: Dict[str, Tuple[str, ActionSpec]] = {}

    def register_action_spec(self, spec: ActionSpec, *, provider: str) -> None:
        self._extra_specs[spec.name] = (provider.strip().lower(), spec)

    def _resolve_spec(self, action_name: str) -> Tuple[str, ActionSpec]:
        if action_name in self._extra_specs:
            return self._extra_specs[action_name]
        for entry in get_builtin_action_specs():
            if entry["spec"].name == action_name:
                return entry["provider"], entry["spec"]
        for item in list_all_action_specs():
            if item["name"] == action_name:
                return (
                    item["provider"],
                    ActionSpec(
                        name=item["name"],
                        description=item["description"],
                        input_schema=item["input_schema"],
                        requires_approval=item["requires_approval"],
                        max_auto_amount_usd=item["max_auto_amount_usd"],
                        category=item["category"],
                    ),
                )
        raise ActionEngineError(404, "unknown_action", f"Unknown governed action '{action_name}'.")

    def _resolve_installation(
        self,
        db: Session,
        *,
        tenant_id: int,
        provider: str,
        installation_id: Optional[int],
    ) -> Optional[models.ConnectorInstallation]:
        if provider == "webhook":
            return None
        if installation_id is not None:
            inst = (
                db.query(models.ConnectorInstallation)
                .filter(
                    models.ConnectorInstallation.id == installation_id,
                    models.ConnectorInstallation.tenant_id == tenant_id,
                    models.ConnectorInstallation.provider == provider,
                    models.ConnectorInstallation.status == "active",
                )
                .first()
            )
            if inst is None:
                raise ActionEngineError(404, "installation_not_found", "Active connector installation not found for tenant/provider.")
            return inst
        return (
            db.query(models.ConnectorInstallation)
            .filter(
                models.ConnectorInstallation.tenant_id == tenant_id,
                models.ConnectorInstallation.provider == provider,
                models.ConnectorInstallation.status == "active",
            )
            .order_by(models.ConnectorInstallation.updated_at.desc(), models.ConnectorInstallation.id.desc())
            .first()
        )

    def _dispatch_upstream(
        self,
        db: Session,
        *,
        tenant_id: int,
        provider: str,
        action_name: str,
        arguments: Dict[str, Any],
        idempotency_key: str,
        installation_id: Optional[int],
        policy: Optional[models.ActionPolicy],
    ) -> ActionExecutionOutcome:
        if provider == "webhook":
            if policy is None or not policy.webhook_url:
                raise ActionEngineError(422, "webhook_not_configured", f"Webhook URL is not configured for '{action_name}'.")
            try:
                validate_fetch_url(policy.webhook_url)
            except Exception as exc:
                raise ActionEngineError(403, "ssrf_blocked", f"Webhook URL blocked by SSRF policy: {exc}") from exc

            if not policy.encrypted_webhook_secret:
                raise ActionEngineError(
                    422,
                    "webhook_secret_missing",
                    f"Webhook signing secret must be configured for '{action_name}'.",
                )
            secret = decrypt_secret(policy.encrypted_webhook_secret)
            raw_body = json.dumps(
                {
                    "action_name": action_name,
                    "idempotency_key": idempotency_key,
                    "tenant_id": tenant_id,
                    "arguments": arguments,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            headers = {
                "Content-Type": "application/json",
                "X-Idempotency-Key": idempotency_key,
                "X-DataSpeak-Signature-256": sign_webhook_payload(raw_body, secret),
            }
            resp_data = self._webhook_transport(policy.webhook_url, raw_body, headers)
            return ActionExecutionOutcome(
                ok=True,
                action_name=action_name,
                idempotency_key=idempotency_key,
                status="executed",
                external_reference=str(resp_data.get("reference") or f"wh-{idempotency_key}"),
                data={"response": resp_data, "signature_header_present": True},
                message=f"Signed webhook '{action_name}' delivered.",
            )

        inst = self._resolve_installation(db, tenant_id=tenant_id, provider=provider, installation_id=installation_id)
        if inst is None and self._connector_factory is _build_default_connector:
            raise ActionEngineError(
                422,
                "connector_not_installed",
                f"No active '{provider}' connector installation found for this tenant.",
            )
        connector = self._connector_factory(inst, db)
        outcome = connector.execute_action(action_name, arguments, idempotency_key=idempotency_key)
        return outcome

    def _notify_threads(
        self,
        db: Session,
        *,
        approval: models.ActionApprovalRequest,
        decision: str,
        external_reference: Optional[str] = None,
        decision_reason: Optional[str] = None,
    ) -> None:
        summary_parts = [f"Action `{approval.action_name}` has been **{decision}**."]
        if external_reference:
            summary_parts.append(f"Reference: `{external_reference}`.")
        if decision_reason:
            summary_parts.append(f"Note: {decision_reason}")
        message_text = " ".join(summary_parts)

        if approval.conversation_id is not None:
            conv = db.query(models.Conversation).filter_by(
                id=approval.conversation_id,
                tenant_id=approval.tenant_id,
            ).first()
            if conv is not None:
                db.add(
                    models.Message(
                        conversation_id=conv.id,
                        sender_role="assistant",
                        content=message_text,
                    )
                )

        if approval.escalation_id is not None:
            esc = db.query(models.SupportEscalation).filter_by(
                id=approval.escalation_id,
                tenant_id=approval.tenant_id,
            ).first()
            if esc is not None:
                masked_text = mask_pii_text(message_text)
                if isinstance(masked_text, tuple):
                    masked_text = masked_text[0]
                db.add(
                    models.SupportEscalationMessage(
                        escalation_id=esc.id,
                        tenant_id=approval.tenant_id,
                        sender_role="system",
                        content_masked=str(masked_text),
                    )
                )

        db.commit()

        payload = {
            "tenant_id": approval.tenant_id,
            "approval_request_id": approval.id,
            "action_name": approval.action_name,
            "provider": approval.provider,
            "decision": decision,
            "external_reference": external_reference,
            "decision_reason": decision_reason,
            "conversation_id": approval.conversation_id,
            "escalation_id": approval.escalation_id,
        }
        for hook in list(_resolution_hooks):
            try:
                hook(payload)
            except Exception:
                pass

    def execute(
        self,
        db: Session,
        *,
        tenant_id: int,
        action_name: str,
        arguments: Dict[str, Any],
        idempotency_key: str,
        channel: str,
        actor_user_id: Optional[int] = None,
        actor_email: Optional[str] = None,
        installation_id: Optional[int] = None,
        confidence_score: Optional[float] = None,
        transcript_excerpt: Optional[str] = None,
        conversation_id: Optional[int] = None,
        escalation_id: Optional[int] = None,
        target: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not is_governed_actions_enabled():
            raise ActionEngineError(503, "actions_disabled", "Governed actions are temporarily disabled.")

        # 1. Read-only BI invariant guard (must run before spec lookup)
        low_target = (target or "").strip().lower()
        low_action = (action_name or "").strip().lower()
        if any(m in low_target for m in _READONLY_BI_MARKERS) or _SQL_WRITE_ACTION_RE.search(low_action):
            record_audit_event(
                db,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                actor_email=actor_email,
                action="action_blocked_readonly_invariant",
                target_type="action",
                target_id=action_name,
                details={"target": target, "channel": channel},
            )
            raise ActionEngineError(
                403,
                "readonly_bi_invariant",
                "Internal BI databases are strictly read-only; write/DDL actions are forbidden.",
            )

        # 2. Resolve spec & strict JSON-Schema validation
        provider, spec = self._resolve_spec(action_name)
        validate_arguments_strict(arguments, spec.input_schema)

        # 3. Idempotency deduplication
        payload_hash = _canonical_payload_hash(
            arguments,
            action_name=action_name,
            provider=provider,
            installation_id=installation_id,
        )
        existing = (
            db.query(models.ActionExecutionLedger)
            .filter(
                models.ActionExecutionLedger.tenant_id == tenant_id,
                models.ActionExecutionLedger.idempotency_key == idempotency_key,
            )
            .first()
        )
        if existing is not None:
            if existing.payload_hash != payload_hash:
                raise ActionEngineError(
                    409,
                    "idempotency_payload_mismatch",
                    "Idempotency key was already used with different action, installation, or arguments.",
                )
            linked_approval = None
            if existing.status == "pending_approval":
                linked_approval = (
                    db.query(models.ActionApprovalRequest.id)
                    .filter_by(ledger_id=existing.id, tenant_id=tenant_id)
                    .first()
                )
            return {
                "ok": existing.status in ("executed", "pending_approval"),
                "status": existing.status,
                "action_name": existing.action_name,
                "provider": existing.provider,
                "idempotency_key": existing.idempotency_key,
                "replayed_cached": True,
                "external_reference": existing.external_reference,
                "approval_request_id": linked_approval[0] if linked_approval else None,
                "ledger_id": existing.id,
                "data": existing.result_json or {},
                "message": "Cached outcome returned for duplicate idempotency_key.",
            }

        # 4. Validate installation ownership when explicitly passed
        resolved_inst = self._resolve_installation(
            db,
            tenant_id=tenant_id,
            provider=provider,
            installation_id=installation_id,
        )
        resolved_inst_id = resolved_inst.id if resolved_inst is not None else None

        # 5. Policy & channel checks
        policy = (
            db.query(models.ActionPolicy)
            .filter(
                models.ActionPolicy.tenant_id == tenant_id,
                models.ActionPolicy.action_name == action_name,
            )
            .first()
        )
        mode = policy.mode if policy is not None else ("require_human_approval" if spec.requires_approval else "auto_execute")
        if (policy is not None and not policy.enabled) or mode == "deny":
            record_audit_event(
                db,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                actor_email=actor_email,
                action="action_denied_by_policy",
                target_type="action",
                target_id=action_name,
                details={"channel": channel, "mode": mode},
            )
            raise ActionEngineError(403, "action_denied", f"Action '{action_name}' is denied by tenant policy.")

        if policy is not None and policy.allowed_channels_json:
            allowed_ch = {str(c).strip().lower() for c in policy.allowed_channels_json}
            if channel.strip().lower() not in allowed_ch:
                raise ActionEngineError(
                    403,
                    "channel_not_allowed",
                    f"Channel '{channel}' is not allowed for action '{action_name}'.",
                )

        # 6. Threshold evaluation
        amount_usd = _extract_amount_usd(arguments)
        needs_hitl = mode == "require_human_approval"
        if mode == "auto_execute":
            cap = policy.max_auto_amount if (policy is not None and policy.max_auto_amount is not None) else spec.max_auto_amount_usd
            if cap is not None and amount_usd is not None and amount_usd >= cap:
                needs_hitl = True
            if (
                policy is not None
                and policy.min_confidence is not None
                and confidence_score is not None
                and confidence_score < policy.min_confidence
            ):
                needs_hitl = True

        # 7. Pause in HITL queue vs immediate auto-execute
        if needs_hitl:
            ledger = models.ActionExecutionLedger(
                tenant_id=tenant_id,
                installation_id=resolved_inst_id,
                idempotency_key=idempotency_key,
                action_name=action_name,
                provider=provider,
                payload_hash=payload_hash,
                status="pending_approval",
                channel=channel,
                actor_user_id=actor_user_id,
                conversation_id=conversation_id,
                escalation_id=escalation_id,
            )
            db.add(ledger)
            db.flush()

            approval = models.ActionApprovalRequest(
                tenant_id=tenant_id,
                ledger_id=ledger.id,
                installation_id=resolved_inst_id,
                action_name=action_name,
                provider=provider,
                arguments_json=arguments,
                amount_usd=amount_usd,
                confidence_score=confidence_score,
                channel=channel,
                transcript_excerpt=transcript_excerpt,
                conversation_id=conversation_id,
                escalation_id=escalation_id,
                status="pending",
            )
            db.add(approval)
            db.flush()

            record_audit_event(
                db,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                actor_email=actor_email,
                action="action_approval_requested",
                target_type="action_approval_request",
                target_id=str(approval.id),
                details={"action_name": action_name, "amount_usd": amount_usd, "channel": channel},
                commit=False,
            )
            db.commit()
            db.refresh(approval)
            return {
                "ok": True,
                "status": "pending_approval",
                "action_name": action_name,
                "provider": provider,
                "idempotency_key": idempotency_key,
                "replayed_cached": False,
                "external_reference": None,
                "approval_request_id": approval.id,
                "ledger_id": ledger.id,
                "data": {"amount_usd": amount_usd},
                "message": "Action paused for human approval.",
            }

        # Auto-execute once
        ledger = models.ActionExecutionLedger(
            tenant_id=tenant_id,
            installation_id=resolved_inst_id,
            idempotency_key=idempotency_key,
            action_name=action_name,
            provider=provider,
            payload_hash=payload_hash,
            status="executed",
            channel=channel,
            actor_user_id=actor_user_id,
            conversation_id=conversation_id,
            escalation_id=escalation_id,
        )
        db.add(ledger)
        db.flush()

        try:
            outcome = self._dispatch_upstream(
                db,
                tenant_id=tenant_id,
                provider=provider,
                action_name=action_name,
                arguments=arguments,
                idempotency_key=idempotency_key,
                installation_id=resolved_inst_id,
                policy=policy,
            )
        except ActionEngineError:
            db.rollback()
            raise
        except Exception as exc:
            ledger.status = "failed"
            ledger.result_json = {"error": str(exc)}
            record_audit_event(
                db,
                tenant_id=tenant_id,
                actor_user_id=approver.id,
                actor_email=approver.email,
                action="action_retry_failed",
                target_type="action_approval_request",
                target_id=str(approval.id),
                details={"action_name": approval.action_name, "error": str(exc)},
                commit=False,
            )
            db.commit()
            return {
                "ok": False,
                "status": "failed",
                "action_name": action_name,
                "provider": provider,
                "idempotency_key": idempotency_key,
                "replayed_cached": False,
                "ledger_id": ledger.id,
                "data": {"error": str(exc)},
                "message": str(exc),
            }

        ledger.status = "executed" if outcome.ok else "failed"
        ledger.external_reference = outcome.external_reference
        ledger.result_json = outcome.data
        record_audit_event(
            db,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            action="action_executed",
            target_type="action_execution_ledger",
            target_id=str(ledger.id),
            details={"action_name": action_name, "external_reference": outcome.external_reference, "channel": channel},
            commit=False,
        )
        db.commit()
        return {
            "ok": outcome.ok,
            "status": ledger.status,
            "action_name": action_name,
            "provider": provider,
            "idempotency_key": idempotency_key,
            "replayed_cached": False,
            "external_reference": outcome.external_reference,
            "ledger_id": ledger.id,
            "data": outcome.data,
            "message": outcome.message,
        }

    def approve_request(
        self,
        db: Session,
        *,
        tenant_id: int,
        approval_id: int,
        approver: models.User,
        decision_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        approval = (
            db.query(models.ActionApprovalRequest)
            .filter(
                models.ActionApprovalRequest.id == approval_id,
                models.ActionApprovalRequest.tenant_id == tenant_id,
            )
            .first()
        )
        if approval is None:
            raise ActionEngineError(404, "approval_not_found", "Approval request not found.")

        ledger = db.query(models.ActionExecutionLedger).filter_by(id=approval.ledger_id).first()
        if approval.status == "approved" and ledger is not None and ledger.status == "executed":
            return {
                "ok": True,
                "status": "executed",
                "action_name": approval.action_name,
                "provider": approval.provider,
                "idempotency_key": ledger.idempotency_key,
                "replayed_cached": True,
                "external_reference": ledger.external_reference,
                "approval_request_id": approval.id,
                "ledger_id": ledger.id,
                "data": ledger.result_json or {},
                "message": "Approval already executed; cached result returned.",
            }
        if approval.status != "pending":
            raise ActionEngineError(409, "invalid_approval_state", f"Cannot approve request in status '{approval.status}'.")

        policy = (
            db.query(models.ActionPolicy)
            .filter(
                models.ActionPolicy.tenant_id == tenant_id,
                models.ActionPolicy.action_name == approval.action_name,
            )
            .first()
        )

        # Atomic CAS claim to prevent concurrent double-approval execution
        claimed = (
            db.query(models.ActionApprovalRequest)
            .filter(
                models.ActionApprovalRequest.id == approval.id,
                models.ActionApprovalRequest.tenant_id == tenant_id,
                models.ActionApprovalRequest.status == "pending",
            )
            .update(
                {
                    models.ActionApprovalRequest.status: "approved",
                    models.ActionApprovalRequest.approver_id: approver.id,
                    models.ActionApprovalRequest.decision_reason: decision_reason,
                    models.ActionApprovalRequest.decided_at: _utc_now_naive(),
                },
                synchronize_session="fetch",
            )
        )
        if claimed != 1:
            db.rollback()
            raise ActionEngineError(409, "invalid_approval_state", "Approval request was already claimed or decided.")
        db.commit()
        db.refresh(approval)

        try:
            outcome = self._dispatch_upstream(
                db,
                tenant_id=tenant_id,
                provider=approval.provider,
                action_name=approval.action_name,
                arguments=approval.arguments_json,
                idempotency_key=ledger.idempotency_key,
                installation_id=approval.installation_id,
                policy=policy,
            )
        except Exception as exc:
            ledger.status = "failed"
            ledger.result_json = {"error": str(exc)}
            record_audit_event(
                db,
                tenant_id=tenant_id,
                actor_user_id=approver.id,
                actor_email=approver.email,
                action="action_approved_failed",
                target_type="action_approval_request",
                target_id=str(approval.id),
                details={"action_name": approval.action_name, "error": str(exc)},
                commit=False,
            )
            db.commit()
            return {
                "ok": False,
                "status": "failed",
                "action_name": approval.action_name,
                "provider": approval.provider,
                "idempotency_key": ledger.idempotency_key,
                "replayed_cached": False,
                "approval_request_id": approval.id,
                "ledger_id": ledger.id,
                "data": {"error": str(exc)},
                "message": f"Approved, but upstream execution failed: {exc}",
            }

        ledger.status = "executed" if outcome.ok else "failed"
        ledger.external_reference = outcome.external_reference
        ledger.result_json = outcome.data
        record_audit_event(
            db,
            tenant_id=tenant_id,
            actor_user_id=approver.id,
            actor_email=approver.email,
            action="action_approved_executed",
            target_type="action_approval_request",
            target_id=str(approval.id),
            details={"action_name": approval.action_name, "external_reference": outcome.external_reference},
            commit=False,
        )
        db.commit()

        if ledger.status == "executed":
            self._notify_threads(
                db,
                approval=approval,
                decision="approved",
                external_reference=outcome.external_reference,
                decision_reason=decision_reason,
            )

        return {
            "ok": outcome.ok,
            "status": ledger.status,
            "action_name": approval.action_name,
            "provider": approval.provider,
            "idempotency_key": ledger.idempotency_key,
            "replayed_cached": False,
            "external_reference": outcome.external_reference,
            "approval_request_id": approval.id,
            "ledger_id": ledger.id,
            "data": outcome.data,
            "message": outcome.message,
        }

    def retry_failed_request(
        self,
        db: Session,
        *,
        tenant_id: int,
        approval_id: int,
        approver: models.User,
    ) -> Dict[str, Any]:
        approval = (
            db.query(models.ActionApprovalRequest)
            .filter(
                models.ActionApprovalRequest.id == approval_id,
                models.ActionApprovalRequest.tenant_id == tenant_id,
            )
            .first()
        )
        if approval is None:
            raise ActionEngineError(404, "approval_not_found", "Approval request not found.")
        ledger = db.query(models.ActionExecutionLedger).filter_by(id=approval.ledger_id).first()
        if approval.status != "approved" or ledger is None or ledger.status != "failed":
            raise ActionEngineError(
                409,
                "retry_not_allowed",
                "Retry is only allowed for approved requests whose ledger status is 'failed'.",
            )

        policy = (
            db.query(models.ActionPolicy)
            .filter(
                models.ActionPolicy.tenant_id == tenant_id,
                models.ActionPolicy.action_name == approval.action_name,
            )
            .first()
        )
        try:
            outcome = self._dispatch_upstream(
                db,
                tenant_id=tenant_id,
                provider=approval.provider,
                action_name=approval.action_name,
                arguments=approval.arguments_json,
                idempotency_key=ledger.idempotency_key,
                installation_id=approval.installation_id,
                policy=policy,
            )
        except Exception as exc:
            ledger.status = "failed"
            ledger.result_json = {"error": str(exc)}
            record_audit_event(
                db,
                tenant_id=tenant_id,
                actor_user_id=approver.id,
                actor_email=approver.email,
                action="action_retry_failed",
                target_type="action_approval_request",
                target_id=str(approval.id),
                details={"action_name": approval.action_name, "error": str(exc)},
                commit=False,
            )
            db.commit()
            return {
                "ok": False,
                "status": "failed",
                "action_name": approval.action_name,
                "provider": approval.provider,
                "idempotency_key": ledger.idempotency_key,
                "replayed_cached": False,
                "approval_request_id": approval.id,
                "ledger_id": ledger.id,
                "data": {"error": str(exc)},
                "message": f"Retry failed: {exc}",
            }

        ledger.status = "executed" if outcome.ok else "failed"
        ledger.external_reference = outcome.external_reference
        ledger.result_json = outcome.data
        record_audit_event(
            db,
            tenant_id=tenant_id,
            actor_user_id=approver.id,
            actor_email=approver.email,
            action="action_retry_executed",
            target_type="action_approval_request",
            target_id=str(approval.id),
            details={"action_name": approval.action_name, "external_reference": outcome.external_reference},
            commit=False,
        )
        db.commit()

        if ledger.status == "executed":
            self._notify_threads(
                db,
                approval=approval,
                decision="approved",
                external_reference=outcome.external_reference,
                decision_reason=approval.decision_reason,
            )

        return {
            "ok": outcome.ok,
            "status": ledger.status,
            "action_name": approval.action_name,
            "provider": approval.provider,
            "idempotency_key": ledger.idempotency_key,
            "replayed_cached": False,
            "external_reference": outcome.external_reference,
            "approval_request_id": approval.id,
            "ledger_id": ledger.id,
            "data": outcome.data,
            "message": outcome.message,
        }

    def reject_request(
        self,
        db: Session,
        *,
        tenant_id: int,
        approval_id: int,
        approver: models.User,
        decision_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        approval = (
            db.query(models.ActionApprovalRequest)
            .filter(
                models.ActionApprovalRequest.id == approval_id,
                models.ActionApprovalRequest.tenant_id == tenant_id,
            )
            .first()
        )
        if approval is None:
            raise ActionEngineError(404, "approval_not_found", "Approval request not found.")
        if approval.status != "pending":
            raise ActionEngineError(409, "invalid_approval_state", f"Cannot reject request in status '{approval.status}'.")

        ledger = db.query(models.ActionExecutionLedger).filter_by(id=approval.ledger_id).first()
        approval.status = "rejected"
        approval.approver_id = approver.id
        approval.decision_reason = decision_reason
        approval.decided_at = _utc_now_naive()
        if ledger is not None:
            ledger.status = "rejected"

        record_audit_event(
            db,
            tenant_id=tenant_id,
            actor_user_id=approver.id,
            actor_email=approver.email,
            action="action_rejected",
            target_type="action_approval_request",
            target_id=str(approval.id),
            details={"action_name": approval.action_name, "decision_reason": decision_reason},
            commit=False,
        )
        db.commit()

        self._notify_threads(
            db,
            approval=approval,
            decision="rejected",
            decision_reason=decision_reason,
        )

        return {
            "ok": True,
            "status": "rejected",
            "action_name": approval.action_name,
            "provider": approval.provider,
            "idempotency_key": ledger.idempotency_key if ledger is not None else "",
            "replayed_cached": False,
            "approval_request_id": approval.id,
            "ledger_id": ledger.id if ledger is not None else None,
            "data": {},
            "message": "Action request rejected; zero upstream calls made.",
        }
