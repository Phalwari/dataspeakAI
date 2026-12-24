"""WhatsApp Business Cloud API Adapter for DataSpeakAI (SI-4.1-C-T01..T03).

Covers:
- Meta webhook GET challenge verification (hub.mode=subscribe + constant-time verify_token)
- Constant-time X-Hub-Signature-256 HMAC-SHA256 POST verification
- Restart-safe wamid deduplication via channel_webhook_events
- Strict public WidgetKey policy (publish_to_widgets == True documents ONLY)
- Mobile-concise PII-masked responses + GovernedActionEngine tool hook (channel="whatsapp")
- 2-way human agent escalation reply delivery from VoiceSupportPage.tsx
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.orm import Session

import models
from services.action_engine import ActionEngineError, GovernedActionEngine
from services.channels.base import (
    ChannelError,
    decrypt_channel_secret,
    ensure_channels_enabled_and_tenant_active,
    mask_text,
    record_or_check_webhook_event,
)

logger = logging.getLogger(__name__)

META_GRAPH_API_VERSION = "v20.0"
MAX_WHATSAPP_REPLY_LEN = 1000

WhatsAppTransport = Callable[[str, Dict[str, Any], Optional[str]], Dict[str, Any]]
_whatsapp_transport: Optional[WhatsAppTransport] = None


def set_whatsapp_transport(transport: Optional[WhatsAppTransport]) -> None:
    global _whatsapp_transport
    _whatsapp_transport = transport


def reset_whatsapp_transport() -> None:
    global _whatsapp_transport
    _whatsapp_transport = None


def _default_whatsapp_transport(url: str, payload: Dict[str, Any], bot_token: Optional[str]) -> Dict[str, Any]:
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
            return {"ok": 200 <= resp.status < 300, "status": resp.status}


def verify_whatsapp_signature(
    app_secret: str,
    raw_body: bytes,
    signature_header: Optional[str],
) -> bool:
    """Verify Meta X-Hub-Signature-256 HMAC-SHA256 in constant time."""
    if not app_secret or not signature_header:
        return False
    sig = signature_header.strip()
    if not sig.startswith("sha256="):
        return False
    digest = hmac.new(
        app_secret.encode("utf-8"),
        raw_body or b"",
        hashlib.sha256,
    ).hexdigest()
    expected = f"sha256={digest}"
    return hmac.compare_digest(expected, sig)


def verify_meta_challenge(
    db: Session,
    *,
    hub_mode: Optional[str],
    hub_verify_token: Optional[str],
    hub_challenge: Optional[str],
) -> str:
    """Validate Meta WhatsApp webhook subscription challenge (GET)."""
    if hub_mode != "subscribe" or not hub_verify_token or hub_challenge is None:
        raise ChannelError(403, "invalid_verify_challenge", "Invalid Meta webhook verification challenge.")

    installations = (
        db.query(models.ChannelInstallation)
        .filter(
            models.ChannelInstallation.provider == "whatsapp",
            models.ChannelInstallation.enabled.is_(True),
        )
        .all()
    )
    for inst in installations:
        stored = inst.verify_token or ""
        if stored and hmac.compare_digest(stored, hub_verify_token):
            return str(hub_challenge)
    raise ChannelError(403, "invalid_verify_token", "WhatsApp verify token did not match any active installation.")


def send_whatsapp_text(
    installation: models.ChannelInstallation,
    *,
    to_wa_id: str,
    text: str,
) -> Dict[str, Any]:
    phone_number_id = (installation.workspace_id or "").strip()
    if not phone_number_id:
        return {"ok": False, "error": "missing_phone_number_id"}
    url = f"https://graph.facebook.com/{META_GRAPH_API_VERSION}/{phone_number_id}/messages"
    body = {
        "messaging_product": "whatsapp",
        "to": str(to_wa_id),
        "type": "text",
        "text": {"body": mask_text(text)[:MAX_WHATSAPP_REPLY_LEN]},
    }
    bot_token = decrypt_channel_secret(installation.encrypted_bot_token)
    transport = _whatsapp_transport or _default_whatsapp_transport
    try:
        resp = transport(url, body, bot_token)
        ok = bool(resp.get("ok", True)) if isinstance(resp, dict) else True
        return {"ok": ok, "response": resp}
    except Exception as exc:
        logger.warning("WhatsApp outbound send failed (installation_id=%s): %s", installation.id, exc)
        return {"ok": False, "error": str(exc)}


def _search_public_widget_docs(
    db: Session,
    *,
    tenant_id: int,
    widget_key_id: Optional[int],
    query: str,
) -> List[Dict[str, Any]]:
    """Retrieve ONLY documents explicitly published to the WhatsApp WidgetKey (WidgetKeyDocument)."""
    if not widget_key_id:
        return []
    q_terms = {t.lower() for t in (query or "").split() if len(t) >= 3}
    docs = (
        db.query(models.Document)
        .join(models.WidgetKeyDocument, models.WidgetKeyDocument.document_id == models.Document.id)
        .filter(
            models.Document.tenant_id == tenant_id,
            models.Document.is_deleted.is_(False),
            models.WidgetKeyDocument.widget_key_id == widget_key_id,
        )
        .order_by(models.Document.id.desc())
        .limit(20)
        .all()
    )
    matches: List[Dict[str, Any]] = []
    for doc in docs:
        name = getattr(doc, "name", None) or f"Doc #{doc.id}"
        haystack = name.lower()
        if not q_terms or any(term in haystack for term in q_terms):
            matches.append({"document_id": doc.id, "filename": name})
    return matches[:3]


def _extract_whatsapp_messages(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for msg in value.get("messages") or []:
                out.append(msg)
    return out


def handle_whatsapp_webhook(
    db: Session,
    *,
    installation: models.ChannelInstallation,
    payload: Dict[str, Any],
    raw_body: bytes,
    signature_header: Optional[str],
    action_engine: Optional[GovernedActionEngine] = None,
) -> Dict[str, Any]:
    """Verify HMAC, deduplicate wamid, isolate public docs, and respond over WhatsApp."""
    app_secret = decrypt_channel_secret(installation.encrypted_signing_secret) or ""
    if not verify_whatsapp_signature(app_secret, raw_body, signature_header):
        raise ChannelError(401, "invalid_whatsapp_signature", "Invalid X-Hub-Signature-256 header.")

    ensure_channels_enabled_and_tenant_active(db, installation.tenant_id)

    # Verify default WidgetKey belongs to this tenant when configured
    widget_key: Optional[models.WidgetKey] = None
    if installation.default_widget_key_id:
        widget_key = (
            db.query(models.WidgetKey)
            .filter(
                models.WidgetKey.id == installation.default_widget_key_id,
                models.WidgetKey.tenant_id == installation.tenant_id,
                models.WidgetKey.enabled.is_(True),
            )
            .first()
        )
        if widget_key is None:
            raise ChannelError(403, "widget_key_invalid", "Configured WhatsApp WidgetKey is inactive or missing.")

    messages = _extract_whatsapp_messages(payload)
    processed = 0
    deduplicated = 0
    replies: List[Dict[str, Any]] = []

    for msg in messages:
        wamid = str(msg.get("id") or "").strip()
        from_wa_id = str(msg.get("from") or "").strip()
        text_body = str((msg.get("text") or {}).get("body") or "").strip()
        if wamid and not record_or_check_webhook_event(
            db,
            tenant_id=installation.tenant_id,
            provider="whatsapp",
            external_event_id=wamid,
        ):
            deduplicated += 1
            continue

        # Escalate explicit human-agent requests into SupportEscalation
        if "human" in text_body.lower() or "agent" in text_body.lower() or "escalate" in text_body.lower():
            esc = models.SupportEscalation(
                tenant_id=installation.tenant_id,
                channel="whatsapp",
                external_thread_id=f"wa:{installation.id}:{from_wa_id}",
                status="open",
                summary_text=mask_text(f"WhatsApp escalation from {from_wa_id}: {text_body}")[:500],
            )
            db.add(esc)
            db.flush()
            db.add(
                models.SupportEscalationMessage(
                    escalation_id=esc.id,
                    tenant_id=installation.tenant_id,
                    sender_role="visitor",
                    content_masked=mask_text(text_body)[:2000],
                )
            )
            db.commit()
            reply_text = f"I've connected you to our support team (ticket #{esc.id}). An agent will reply here shortly."
            send_whatsapp_text(installation, to_wa_id=from_wa_id, text=reply_text)
            replies.append({"wamid": wamid, "to": from_wa_id, "escalation_id": esc.id, "reply": reply_text})
            processed += 1
            continue

        # Optional structured governed action request embedded in interactive/action payload
        action_req = msg.get("action_request")
        if isinstance(action_req, dict) and action_req.get("action_name"):
            engine = action_engine or GovernedActionEngine()
            try:
                action_res = engine.execute(
                    db,
                    tenant_id=installation.tenant_id,
                    action_name=str(action_req["action_name"]),
                    arguments=dict(action_req.get("arguments") or {}),
                    idempotency_key=str(action_req.get("idempotency_key") or wamid),
                    channel="whatsapp",
                )
                status = action_res.get("status", "processed")
                reply_text = f"Your request ({action_req['action_name']}) status is: {status}."
            except ActionEngineError as exc:
                reply_text = f"Unable to process that request: {exc.detail}"
            send_whatsapp_text(installation, to_wa_id=from_wa_id, text=reply_text)
            replies.append({"wamid": wamid, "to": from_wa_id, "reply": reply_text})
            processed += 1
            continue

        # Public WidgetKey knowledge search (WidgetKeyDocument allowlist ONLY)
        public_docs = _search_public_widget_docs(
            db,
            tenant_id=installation.tenant_id,
            widget_key_id=widget_key.id if widget_key is not None else None,
            query=text_body,
        )
        if public_docs:
            doc_names = ", ".join(d["filename"] for d in public_docs)
            reply_text = mask_text(f"Here is what I found in our public help center: {doc_names}.")
        else:
            reply_text = "I couldn't find that in our public help center. Reply 'human' to reach support."

        send_whatsapp_text(installation, to_wa_id=from_wa_id, text=reply_text[:MAX_WHATSAPP_REPLY_LEN])
        replies.append(
            {
                "wamid": wamid,
                "to": from_wa_id,
                "reply": reply_text[:MAX_WHATSAPP_REPLY_LEN],
                "sources": public_docs,
            }
        )
        processed += 1

    return {
        "ok": True,
        "processed": processed,
        "deduplicated": deduplicated > 0,
        "deduplicated_count": deduplicated,
        "replies": replies,
    }


def deliver_escalation_reply(
    db: Session,
    escalation: models.SupportEscalation,
    message: models.SupportEscalationMessage,
) -> Dict[str, Any]:
    """Deliver a human agent reply from VoiceSupportPage back to the WhatsApp thread."""
    if escalation.channel != "whatsapp":
        return {"delivered": False, "reason": "not_whatsapp_channel"}
    thread_ref = (escalation.external_thread_id or "").strip()
    if not thread_ref.startswith("wa:"):
        return {"delivered": False, "reason": "missing_external_thread_id"}
    parts = thread_ref.split(":", 2)
    if len(parts) != 3:
        return {"delivered": False, "reason": "malformed_external_thread_id"}
    try:
        installation_id = int(parts[1])
    except ValueError:
        return {"delivered": False, "reason": "invalid_installation_id"}
    customer_wa_id = parts[2]

    installation = (
        db.query(models.ChannelInstallation)
        .filter(
            models.ChannelInstallation.id == installation_id,
            models.ChannelInstallation.tenant_id == escalation.tenant_id,
            models.ChannelInstallation.provider == "whatsapp",
            models.ChannelInstallation.enabled.is_(True),
        )
        .first()
    )
    if installation is None:
        return {"delivered": False, "reason": "installation_not_found"}

    res = send_whatsapp_text(
        installation,
        to_wa_id=customer_wa_id,
        text=message.content_masked,
    )
    return {
        "delivered": bool(res.get("ok")),
        "provider": "whatsapp",
        "to": customer_wa_id,
        "error": res.get("error"),
    }
