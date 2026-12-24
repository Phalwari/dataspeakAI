"""Slack App Adapter for DataSpeakAI (SI-4.1-A-T02..T04).

Covers:
- Constant-time X-Slack-Signature HMAC-SHA256 verification + <= 300s replay guard
- Async Celery dispatch (< 3s ack) with synchronous inline fallback for offline tests
- Block Kit formatters for BI answers, SavedAnalysis digests, AlertRule anomalies, and HITL approvals
- Interactive block_actions: approve_action, reject_action, claim_escalation
- Injectable outbound transport for $0 offline CI testing
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.orm import Session

import models
from services.action_engine import GovernedActionEngine
from services.channels.base import (
    ChannelError,
    claim_or_reply_escalation,
    decrypt_channel_secret,
    ensure_channels_enabled_and_tenant_active,
    mask_text,
    record_or_check_webhook_event,
    register_outbound_notification_hook,
    resolve_bound_user,
    resolve_channel_approval,
    run_governed_channel_bi,
)

logger = logging.getLogger(__name__)

SLACK_MAX_TIMESTAMP_AGE_SECONDS = 300
SlackTransport = Callable[[str, Dict[str, Any], Optional[str]], Dict[str, Any]]
SlackAsyncDispatcher = Callable[[Callable[[], Dict[str, Any]]], Optional[Dict[str, Any]]]

_slack_transport: Optional[SlackTransport] = None
_slack_async_dispatcher: Optional[SlackAsyncDispatcher] = None


def _default_slack_transport(url: str, payload: Dict[str, Any], bot_token: Optional[str]) -> Dict[str, Any]:
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if bot_token:
        headers["Authorization"] = f"Bearer {bot_token}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
        raw = resp.read().decode("utf-8", errors="replace")
        try:
            return json.loads(raw)
        except Exception:
            return {"ok": 200 <= resp.status < 300, "status": resp.status, "raw": raw[:200]}


def set_slack_transport(transport: Optional[SlackTransport]) -> None:
    global _slack_transport
    _slack_transport = transport


def reset_slack_transport() -> None:
    global _slack_transport
    _slack_transport = None


def set_slack_async_dispatcher(dispatcher: Optional[SlackAsyncDispatcher]) -> None:
    global _slack_async_dispatcher
    _slack_async_dispatcher = dispatcher


def send_slack_message(
    installation: models.ChannelInstallation,
    *,
    channel: Optional[str] = None,
    payload: Dict[str, Any],
    response_url: Optional[str] = None,
) -> Dict[str, Any]:
    transport = _slack_transport or _default_slack_transport
    target_url = response_url or "https://slack.com/api/chat.postMessage"
    body = dict(payload)
    if not response_url:
        body.setdefault("channel", channel or installation.default_channel_id or "")
    bot_token = decrypt_channel_secret(installation.encrypted_bot_token)
    try:
        return transport(target_url, body, bot_token)
    except Exception as exc:
        logger.warning("Slack outbound delivery failed (installation_id=%s): %s", installation.id, exc)
        return {"ok": False, "error": str(exc)}


def verify_slack_signature(
    signing_secret: str,
    timestamp: Optional[str],
    raw_body: bytes,
    signature: Optional[str],
    *,
    now: Optional[float] = None,
    max_age_seconds: int = SLACK_MAX_TIMESTAMP_AGE_SECONDS,
) -> bool:
    """Verify Slack X-Slack-Signature HMAC-SHA256 with replay timestamp check."""
    if not signing_secret or not timestamp or not signature:
        return False
    try:
        ts_int = int(str(timestamp).strip())
    except (TypeError, ValueError):
        return False
    current_ts = time.time() if now is None else float(now)
    if abs(current_ts - ts_int) > max_age_seconds:
        return False
    basestring = f"v0:{ts_int}:".encode("utf-8") + (raw_body or b"")
    digest = hmac.new(
        signing_secret.encode("utf-8"),
        basestring,
        hashlib.sha256,
    ).hexdigest()
    expected = f"v0={digest}"
    return hmac.compare_digest(expected, signature.strip())


def format_bi_block_kit(question: str, result: Dict[str, Any]) -> Dict[str, Any]:
    answer = mask_text(str(result.get("answer") or "No answer generated."))
    citations = result.get("citations") or []
    cite_parts: List[str] = []
    for c in citations[:5]:
        label = c.get("filename") or c.get("source") or c.get("title")
        if label:
            cite_parts.append(str(label))
    blocks: List[Dict[str, Any]] = [
        {"type": "header", "text": {"type": "plain_text", "text": "DataSpeakAI — Governed BI"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*Q:* {mask_text(question)[:300]}"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": answer[:2900]}},
    ]
    ctx_elements: List[Dict[str, Any]] = []
    if cite_parts:
        ctx_elements.append({"type": "mrkdwn", "text": f"*Sources:* {', '.join(cite_parts)}"})
    if result.get("rls_enforced"):
        ctx_elements.append({"type": "mrkdwn", "text": "RLS/CLS & PII guard active"})
    if ctx_elements:
        blocks.append({"type": "context", "elements": ctx_elements})
    return {"text": answer[:300], "blocks": blocks}


def format_digest_block_kit(analysis_title: str, snapshot: Dict[str, Any]) -> Dict[str, Any]:
    summary = mask_text(str(snapshot.get("summary") or snapshot.get("completeness") or "Digest ready."))
    blocks: List[Dict[str, Any]] = [
        {"type": "header", "text": {"type": "plain_text", "text": f"Scheduled Digest: {analysis_title}"[:150]}},
        {"type": "section", "text": {"type": "mrkdwn", "text": summary[:2900]}},
    ]
    return {"text": f"Scheduled Digest: {analysis_title}", "blocks": blocks}


def format_alert_block_kit(rule_name: str, event: models.AlertEvent) -> Dict[str, Any]:
    summary = mask_text(str(event.summary or event.title or "Anomaly detected."))
    severity = (event.severity or "medium").upper()
    blocks: List[Dict[str, Any]] = [
        {"type": "header", "text": {"type": "plain_text", "text": f"[{severity}] Alert: {rule_name}"[:150]}},
        {"type": "section", "text": {"type": "mrkdwn", "text": summary[:2900]}},
    ]
    return {"text": f"[{severity}] {rule_name}", "blocks": blocks}


def format_hitl_approval_block_kit(approval: models.ActionApprovalRequest) -> Dict[str, Any]:
    amount_text = f"${approval.amount_usd:,.2f}" if approval.amount_usd is not None else "n/a"
    blocks: List[Dict[str, Any]] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": f"Approval Required: {approval.action_name}"[:150]},
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"*Provider:* `{approval.provider}`  |  *Amount:* {amount_text}  |  "
                    f"*Channel:* `{approval.channel or 'unknown'}`\n"
                    f"*Request ID:* `{approval.id}`"
                ),
            },
        },
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "style": "primary",
                    "text": {"type": "plain_text", "text": "Approve"},
                    "action_id": "approve_action",
                    "value": str(approval.id),
                },
                {
                    "type": "button",
                    "style": "danger",
                    "text": {"type": "plain_text", "text": "Reject"},
                    "action_id": "reject_action",
                    "value": str(approval.id),
                },
            ],
        },
    ]
    if approval.escalation_id:
        blocks[-1]["elements"].append(
            {
                "type": "button",
                "text": {"type": "plain_text", "text": "Claim Escalation"},
                "action_id": "claim_escalation",
                "value": str(approval.escalation_id),
            }
        )
    return {"text": f"Approval required for {approval.action_name}", "blocks": blocks}


def _dispatch_slack_turn(
    fn: Callable[[], Dict[str, Any]],
) -> Dict[str, Any]:
    if _slack_async_dispatcher is not None:
        dispatched = _slack_async_dispatcher(fn)
        return dispatched if dispatched is not None else {"ok": True, "accepted": True, "queued": True}
    return fn()


def handle_slack_event(
    db: Session,
    *,
    installation: models.ChannelInstallation,
    payload: Dict[str, Any],
    raw_body: bytes,
    timestamp: Optional[str],
    signature: Optional[str],
    now: Optional[float] = None,
    bi_runner: Optional[Callable[..., Dict[str, Any]]] = None,
    sql_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Process a verified Slack Events API or /dataspeak slash-command payload."""
    signing_secret = decrypt_channel_secret(installation.encrypted_signing_secret) or ""
    if not verify_slack_signature(signing_secret, timestamp, raw_body, signature, now=now):
        raise ChannelError(401, "invalid_slack_signature", "Invalid or expired Slack signature.")

    if payload.get("type") == "url_verification":
        return {"challenge": payload.get("challenge", "")}

    ensure_channels_enabled_and_tenant_active(db, installation.tenant_id)

    event_id = payload.get("event_id")
    if event_id and not record_or_check_webhook_event(
        db,
        tenant_id=installation.tenant_id,
        provider="slack",
        external_event_id=str(event_id),
    ):
        return {"ok": True, "deduplicated": True}

    event = payload.get("event") or {}
    # Slash command format (/dataspeak) or Events API format (app_mention / message)
    external_user_id = str(event.get("user") or payload.get("user_id") or "").strip()
    verified_email = event.get("user_email") or payload.get("user_email")
    question = str(event.get("text") or payload.get("text") or "").strip()
    target_channel = event.get("channel") or payload.get("channel_id") or installation.default_channel_id
    response_url = payload.get("response_url")

    user = resolve_bound_user(
        db,
        installation=installation,
        external_user_id=external_user_id,
        verified_email=verified_email,
    )

    def _run_turn() -> Dict[str, Any]:
        bi_res = run_governed_channel_bi(
            db,
            user=user,
            question=question,
            sql_override=sql_override,
            bi_runner=bi_runner,
        )
        block_kit = format_bi_block_kit(question, bi_res)
        if _slack_transport is not None or response_url or target_channel:
            send_slack_message(
                installation,
                channel=target_channel,
                payload=block_kit,
                response_url=response_url,
            )
        return {
            "ok": True,
            "user_id": user.id,
            "rls_enforced": bi_res.get("rls_enforced", True),
            "result": bi_res,
            "slack_message": block_kit,
        }

    return _dispatch_slack_turn(_run_turn)


def handle_slack_interaction(
    db: Session,
    *,
    installation: models.ChannelInstallation,
    payload: Dict[str, Any],
    raw_body: bytes,
    timestamp: Optional[str],
    signature: Optional[str],
    now: Optional[float] = None,
    engine: Optional[GovernedActionEngine] = None,
) -> Dict[str, Any]:
    """Handle interactive Slack Block Kit button clicks (Approve / Reject / Claim Escalation)."""
    signing_secret = decrypt_channel_secret(installation.encrypted_signing_secret) or ""
    if not verify_slack_signature(signing_secret, timestamp, raw_body, signature, now=now):
        raise ChannelError(401, "invalid_slack_signature", "Invalid or expired Slack signature.")

    ensure_channels_enabled_and_tenant_active(db, installation.tenant_id)

    user_info = payload.get("user") or {}
    external_user_id = str(user_info.get("id") or "").strip()
    verified_email = user_info.get("email")
    user = resolve_bound_user(
        db,
        installation=installation,
        external_user_id=external_user_id,
        verified_email=verified_email,
    )

    actions = payload.get("actions") or []
    if not actions:
        raise ChannelError(400, "missing_action", "Slack interaction payload contains no actions.")
    action = actions[0]
    action_id = str(action.get("action_id") or "")
    value = str(action.get("value") or "")

    if action_id in ("approve_action", "reject_action"):
        decision = "approve" if action_id == "approve_action" else "reject"
        try:
            approval_id = int(value)
        except ValueError as exc:
            raise ChannelError(400, "invalid_approval_id", "Invalid approval request ID.") from exc
        res = resolve_channel_approval(
            db,
            user=user,
            approval_id=approval_id,
            decision=decision,
            decision_reason=f"Resolved via Slack by {user.email}",
            engine=engine,
        )
        return {"ok": True, "action_id": action_id, "result": res}

    if action_id == "claim_escalation":
        try:
            escalation_id = int(value)
        except ValueError as exc:
            raise ChannelError(400, "invalid_escalation_id", "Invalid escalation ID.") from exc
        res = claim_or_reply_escalation(
            db,
            user=user,
            escalation_id=escalation_id,
            action="claim",
        )
        return {"ok": True, "action_id": action_id, "result": res}

    raise ChannelError(400, "unsupported_action", f"Unsupported Slack action_id: {action_id}")


def deliver_digest_to_channels(
    db: Session,
    *,
    tenant_id: int,
    analysis_title: str,
    snapshot: Dict[str, Any],
) -> int:
    """Best-effort delivery of a ScheduledAnalysis digest to enabled Slack installations."""
    if _slack_transport is None:
        return 0
    installations = (
        db.query(models.ChannelInstallation)
        .filter(
            models.ChannelInstallation.tenant_id == tenant_id,
            models.ChannelInstallation.provider == "slack",
            models.ChannelInstallation.enabled.is_(True),
        )
        .all()
    )
    sent = 0
    payload = format_digest_block_kit(analysis_title, snapshot)
    for inst in installations:
        if not inst.default_channel_id:
            continue
        res = send_slack_message(inst, channel=inst.default_channel_id, payload=payload)
        if res.get("ok"):
            sent += 1
    return sent


def deliver_alert_to_channels(
    db: Session,
    *,
    tenant_id: int,
    rule_name: str,
    event: models.AlertEvent,
) -> int:
    """Best-effort delivery of an AlertRule anomaly event to enabled Slack installations."""
    if _slack_transport is None:
        return 0
    installations = (
        db.query(models.ChannelInstallation)
        .filter(
            models.ChannelInstallation.tenant_id == tenant_id,
            models.ChannelInstallation.provider == "slack",
            models.ChannelInstallation.enabled.is_(True),
        )
        .all()
    )
    sent = 0
    payload = format_alert_block_kit(rule_name, event)
    for inst in installations:
        if not inst.default_channel_id:
            continue
        res = send_slack_message(inst, channel=inst.default_channel_id, payload=payload)
        if res.get("ok"):
            sent += 1
    return sent


def _slack_resolution_hook(payload: Dict[str, Any]) -> None:
    if _slack_transport is None:
        return
    try:
        from database import SessionLocal

        db = SessionLocal()
        try:
            installations = (
                db.query(models.ChannelInstallation)
                .filter(
                    models.ChannelInstallation.tenant_id == payload.get("tenant_id"),
                    models.ChannelInstallation.provider == "slack",
                    models.ChannelInstallation.enabled.is_(True),
                )
                .all()
            )
            text = (
                f"Action `{payload.get('action_name')}` was *{payload.get('decision')}*"
                + (f" (ref: `{payload.get('external_reference')}`)" if payload.get("external_reference") else "")
                + "."
            )
            for inst in installations:
                if inst.default_channel_id:
                    send_slack_message(inst, channel=inst.default_channel_id, payload={"text": text})
        finally:
            db.close()
    except Exception as exc:
        logger.warning("Slack resolution hook failed: %s", exc)


register_outbound_notification_hook(_slack_resolution_hook)
